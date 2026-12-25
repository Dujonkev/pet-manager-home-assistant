package fr.djangohome.petmanager;

import android.app.Notification;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

/** Son du collier depuis une notification, sans ouvrir l'appli. */
public class Collar extends BroadcastReceiver {

    /** Le collier met quelques secondes à confirmer un ordre : son ancien état ne compte pas avant. */
    static final long WAIT_MS = 45_000;
    private static final Set<String> RINGING = ConcurrentHashMap.newKeySet();
    private static final Map<String, Long> ORDERED = new ConcurrentHashMap<>();

    static boolean canRing(Context c, String pet) { return Widgets.prefs(c).getBoolean("collar_sound_" + pet, false); }

    static boolean ringing(String pet) { return RINGING.contains(pet); }

    /** Ordre envoyé depuis l'appli ou la notification. */
    static void ordered(String pet, boolean on) {
        ORDERED.put(pet, System.currentTimeMillis());
        if (on) RINGING.add(pet); else RINGING.remove(pet);
    }

    /** Retient ce que Home Assistant dit des colliers. Renvoie vrai si une sonnerie a changé. */
    static boolean learn(SharedPreferences prefs, JSONArray pets) {
        boolean changed = false;
        for (int i = 0; pets != null && i < pets.length(); i++) {
            JSONObject o = pets.optJSONObject(i), c = o == null ? null : o.optJSONObject("collar");
            if (c == null) continue;
            String pet = o.optString("pet_id"), key = "collar_sound_" + pet;
            if (prefs.getBoolean(key, false) != c.has("buzzer")) {
                prefs.edit().putBoolean(key, c.has("buzzer")).apply();
                changed = true;
            }
            boolean on = c.optBoolean("buzzer", false);
            Long at = ORDERED.get(pet);
            if (on == ringing(pet) || at != null && System.currentTimeMillis() - at < WAIT_MS) continue;
            if (on) RINGING.add(pet); else RINGING.remove(pet);
            changed = true;
        }
        return changed;
    }

    /** Bouton de notification. Les détails servent à la réafficher avec le bon libellé. */
    static Notification.Action action(Context c, int code, String pet, String name, long start, String touch, String text) {
        boolean on = !ringing(pet);
        Intent i = new Intent(c, Collar.class).putExtra("pet", pet).putExtra("on", on).putExtra("code", code)
                .putExtra("name", name).putExtra("start", start).putExtra("touch", touch).putExtra("text", text);
        return new Notification.Action.Builder(null, on ? "🔔 Sonner" : "🔕 Arrêter", PendingIntent.getBroadcast(c, code + 3, i,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE)).build();
    }

    @Override
    public void onReceive(Context context, Intent i) {
        Context c = context.getApplicationContext();
        String pet = i.getStringExtra("pet");
        if (pet == null) return;
        boolean on = i.getBooleanExtra("on", false);
        PendingResult result = goAsync();
        ordered(pet, on);
        redraw(c, i, pet);
        new Thread(() -> {
            String message = on ? "Son demandé au collier" : "Arrêt du son demandé";
            try {
                new Api(Widgets.prefs(c)).call("POST", "/api/services/pet_manager/set_collar",
                        new JSONObject().put("pet_id", pet).put("buzzer", on));
            } catch (Exception e) {
                Log.w("PetManager", "Son du collier non changé", e);
                message = "Le collier n'a pas reçu l'ordre, réessaie";
                ordered(pet, !on);
            }
            String shown = message;
            new Handler(Looper.getMainLooper()).post(() -> {
                redraw(c, i, pet);
                Toast.makeText(c, shown, Toast.LENGTH_SHORT).show();
                result.finish();
            });
        }).start();
    }

    private static void redraw(Context c, Intent i, String pet) {
        if (pet.equals(WalkService.petId)) { WalkService.redraw(); return; }
        String tag = "walk_" + pet;
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        for (android.service.notification.StatusBarNotification n : nm.getActiveNotifications()) {
            // Fermée entre-temps : la promenade est finie, on ne la fait pas revenir.
            if (tag.equals(n.getTag())) nm.notify(tag, 1, MainActivity.walkNotification(c, i.getIntExtra("code", 0), pet,
                    i.getStringExtra("name"), i.getLongExtra("start", 0), i.getStringExtra("touch"), i.getStringExtra("text")));
        }
    }
}
