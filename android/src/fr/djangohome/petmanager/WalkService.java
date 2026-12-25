package fr.djangohome.petmanager;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.media.AudioAttributes;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;
import android.os.SystemClock;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.IOException;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Suit la promenade avec le GPS du téléphone, écran éteint compris, et envoie le trajet à Home Assistant.
 * Lancé uniquement depuis l'appli ouverte, avec une notification visible, et arrêté à la fin de la promenade.
 */
public class WalkService extends Service implements LocationListener {

    private static final String TAG = "PetManager";
    private static final int NOTIFICATION = 2;
    private static final long SEND_MS = 12_000;        // envois groupés
    private static final long HEARTBEAT_MS = 60_000;   // même à l'arrêt : Home Assistant sait que le téléphone suit
    private static final long MAX_MS = 6 * 3600_000L;  // promenade oubliée
    private static final float MAX_ACCURACY_M = 50, STEP_M = 8;
    private static final int MAX_POINTS = 2000;

    /** Alerte d'éloignement : distances proposées en mètres, 0 pour la couper. */
    static final int[] AWAY = {0, 50, 100, 200};
    private static final int AWAY_NOTIFICATION = 3;
    private static final long WATCH_MS = 12_000;
    /** Une position plus ancienne ne dit rien : c'est le téléphone qui s'est éloigné d'elle. */
    private static final long FRESH_MS = 60_000;

    static int away(SharedPreferences prefs) { return prefs.getInt("away_m", 100); }

    /** Animal suivi par ce téléphone ; null quand le service est arrêté. */
    static volatile String petId;
    static volatile Location last;
    /** Tout le trajet depuis le départ a été vu par ce téléphone. */
    static volatile boolean complete;
    static volatile Runnable onMove;
    private static WalkService instance;
    private static final List<double[]> TRAIL = new ArrayList<>();

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final List<JSONObject> waiting = new ArrayList<>();
    private LocationManager lm;
    private PowerManager.WakeLock wake;
    private Location kept;
    private long lastGps, lastKept, lastSent, lastWatch;
    private int farCount;
    private boolean alerted;
    private boolean unsupported;
    private String name = "";
    private long startedAt;
    private float meters;

    // ------------------------------------------------------------------ commandes

    static boolean allowed(Context c) {
        return c.checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
                || c.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED;
    }

    /** À appeler quand l'appli est à l'écran : Android refuse sinon. */
    static void start(Context c, String pet, String name, long startedAt, boolean fresh) {
        if (!allowed(c) || pet.equals(petId)) return;
        try {
            c.startForegroundService(new Intent(c, WalkService.class).putExtra("pet", pet).putExtra("name", name)
                    .putExtra("started", startedAt).putExtra("fresh", fresh));
        } catch (Exception e) { Log.w(TAG, "Suivi de promenade non démarré", e); }
    }

    static void stop(Context c) {
        c.stopService(new Intent(c, WalkService.class));
    }

    /** Envoie ce qui attend, puis rend au fil principal ce qui n'a pas pu partir. */
    static void flush(Leftover then) {
        WalkService s = instance;
        if (s == null) { then.done(new JSONArray()); return; }
        s.io.execute(() -> {
            s.send();
            JSONArray left = new JSONArray();
            synchronized (s.waiting) {
                if (!s.unsupported) for (JSONObject p : s.waiting) left.put(p);
            }
            s.ui.post(() -> then.done(left));
        });
    }

    interface Leftover { void done(JSONArray points); }

    static JSONArray trail() {
        JSONArray out = new JSONArray();
        synchronized (TRAIL) {
            try {
                for (double[] p : TRAIL) out.put(new JSONArray().put(p[0]).put(p[1]));
            } catch (Exception ignored) { }
        }
        return out;
    }

    // ------------------------------------------------------------------ cycle de vie

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override
    public int onStartCommand(Intent intent, int flags, int id) {
        if (intent == null) { stopSelf(); return START_NOT_STICKY; }
        String pet = intent.getStringExtra("pet");
        name = intent.getStringExtra("name");
        startedAt = intent.getLongExtra("started", System.currentTimeMillis());
        try {
            Notification n = notification(pet);
            if (Build.VERSION.SDK_INT >= 29) startForeground(NOTIFICATION, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION);
            else startForeground(NOTIFICATION, n);
        } catch (Exception e) {
            Log.w(TAG, "Suivi de promenade refusé par Android", e);
            stopSelf();
            return START_NOT_STICKY;
        }
        synchronized (TRAIL) { TRAIL.clear(); }
        synchronized (waiting) { waiting.clear(); }
        kept = null;
        last = null;
        meters = 0;
        farCount = 0;
        alerted = false;
        petId = pet;
        complete = intent.getBooleanExtra("fresh", false);
        instance = this;
        listen();
        ui.removeCallbacksAndMessages(null);
        ui.postDelayed(this::stopSelf, MAX_MS);
        return START_NOT_STICKY;
    }

    private void listen() {
        lm = (LocationManager) getSystemService(LOCATION_SERVICE);
        PowerManager pm = (PowerManager) getSystemService(POWER_SERVICE);
        wake = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "petmanager:trajet");
        wake.setReferenceCounted(false);
        lm.removeUpdates(this);
        for (String provider : new String[]{LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER}) {
            try {
                boolean gps = LocationManager.GPS_PROVIDER.equals(provider);
                if (lm.getAllProviders().contains(provider)) lm.requestLocationUpdates(provider, gps ? 5_000 : 15_000, 0, this, Looper.getMainLooper());
            } catch (SecurityException e) { Log.w(TAG, "Position refusée : " + provider); }
        }
    }

    @Override
    public void onDestroy() {
        if (lm != null) lm.removeUpdates(this);
        ui.removeCallbacksAndMessages(null);
        io.shutdown();
        if (wake != null && wake.isHeld()) wake.release();
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null) nm.cancel(AWAY_NOTIFICATION);
        if (instance == this) {
            instance = null;
            petId = null;
            last = null;
        }
        super.onDestroy();
    }

    // ------------------------------------------------------------------ positions

    @Override
    public void onLocationChanged(Location l) {
        long now = SystemClock.elapsedRealtime();
        boolean gps = LocationManager.GPS_PROVIDER.equals(l.getProvider());
        if (gps) lastGps = now;
        // Le réseau ne sert qu'en attendant le GPS, ou quand il décroche.
        else if (lastGps > 0 && now - lastGps < 20_000) return;
        last = l;
        if (!l.hasAccuracy() || l.getAccuracy() <= MAX_ACCURACY_M) {
            float step = kept == null ? Float.MAX_VALUE : kept.distanceTo(l);
            if (step >= STEP_M || now - lastKept >= HEARTBEAT_MS) keep(l, step, now);
        }
        boolean ready;
        synchronized (waiting) { ready = !waiting.isEmpty(); }
        if (ready && !unsupported && now - lastSent >= SEND_MS) {
            lastSent = now;
            wake.acquire(30_000);
            io.execute(() -> {
                try { send(); } finally { if (wake.isHeld()) wake.release(); }
            });
        }
        if (now - lastWatch >= WATCH_MS) {
            lastWatch = now;
            wake.acquire(30_000);
            io.execute(() -> {
                try { watch(); } finally { if (wake.isHeld()) wake.release(); }
            });
        }
        Runnable r = onMove;
        if (r != null) r.run();
    }

    private void keep(Location l, float step, long now) {
        lastKept = now;
        if (step >= STEP_M) {
            if (kept != null) meters += step;
            kept = l;
            synchronized (TRAIL) {
                TRAIL.add(new double[]{l.getLatitude(), l.getLongitude()});
                if (TRAIL.size() > MAX_POINTS) TRAIL.remove(0);
            }
            refreshNotification();
        }
        try {
            JSONObject p = new JSONObject().put("latitude", l.getLatitude()).put("longitude", l.getLongitude())
                    .put("recorded_at", Instant.ofEpochMilli(l.getTime()).toString());
            if (l.hasAccuracy()) p.put("gps_accuracy", Math.round(l.getAccuracy()));
            synchronized (waiting) {
                waiting.add(p);
                if (waiting.size() > MAX_POINTS) waiting.remove(0);
            }
        } catch (Exception ignored) { }
    }

    /** Sur le fil d'arrière-plan. Sans réseau, les positions restent en attente. */
    private void send() {
        SharedPreferences prefs = Widgets.prefs(this);
        String pet = petId;
        List<JSONObject> batch;
        synchronized (waiting) { batch = new ArrayList<>(waiting); }
        if (batch.isEmpty() || unsupported || pet == null) return;
        try {
            // Départ encore en attente d'envoi : Home Assistant ne connaît pas cette promenade.
            if (new JSONArray(prefs.getString("offline_queue", "[]")).length() > 0) return;
            Api api = new Api(prefs);
            try {
                api.call("POST", "/api/services/pet_manager/add_walk_points",
                        new JSONObject().put("pet_id", pet).put("points", new JSONArray(batch)));
                synchronized (waiting) { waiting.removeAll(batch); }
            } catch (MainActivity.HttpException e) {
                if (e.code >= 500 || e.code == 401) return;
                if (walkIsActive(api, prefs, pet)) {
                    unsupported = true;  // intégration trop ancienne : la carte reste utilisable sur le téléphone
                    Log.w(TAG, "Pet Manager 0.12.0 ou plus est nécessaire pour enregistrer le trajet du téléphone");
                } else ui.post(this::stopSelf);  // terminée depuis Home Assistant
            }
        } catch (IOException ignored) {
        } catch (Exception e) { Log.w(TAG, "Trajet non envoyé", e); }
    }

    /** Sur le fil d'arrière-plan : où est le collier par rapport au téléphone, et sonne-t-il ? */
    private void watch() {
        SharedPreferences prefs = Widgets.prefs(this);
        String pet = petId;
        int limit = away(prefs);
        if (pet == null || limit == 0 && !Collar.ringing(pet)) return;
        try {
            JSONObject got = new JSONObject(new Api(prefs).text("POST", "/api/services/pet_manager/get_map?return_response", new JSONObject())).optJSONObject("service_response");
            JSONArray pets = got == null ? null : got.optJSONArray("pets");
            if (Collar.learn(prefs, pets)) ui.post(this::refreshNotification);
            for (int i = 0; limit > 0 && pets != null && i < pets.length(); i++) {
                JSONObject o = pets.optJSONObject(i), at = o == null ? null : o.optJSONObject("position");
                if (at != null && pet.equals(o.optString("pet_id"))) ui.post(() -> { if (pet.equals(petId)) checkDistance(at, limit); });
            }
        } catch (Exception e) { Log.i(TAG, "Collier non consulté : " + e.getMessage()); }
    }

    /** Deux mesures de suite au-delà de la limite, marges d'erreur déduites : un saut du GPS ne suffit pas. */
    private void checkDistance(JSONObject at, int limit) {
        Location here = last;
        if (here == null) return;
        try {
            if (System.currentTimeMillis() - OffsetDateTime.parse(at.optString("updated_at")).toInstant().toEpochMilli() > FRESH_MS) return;
        } catch (Exception e) { return; }
        float[] d = new float[1];
        Location.distanceBetween(here.getLatitude(), here.getLongitude(), at.optDouble("latitude"), at.optDouble("longitude"), d);
        double sure = d[0] - (here.hasAccuracy() ? here.getAccuracy() : 0) - (at.isNull("gps_accuracy") ? 0 : at.optDouble("gps_accuracy", 0));
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (sure > limit) {
            if (++farCount < 2 || alerted) return;
            alerted = true;
            nm.createNotificationChannel(new NotificationChannel("away", "Animal qui s'éloigne", NotificationManager.IMPORTANCE_HIGH));
            Notification.Builder b = new Notification.Builder(this, "away").setSmallIcon(R.drawable.ic_pets).setColor(0xFFC62828)
                    .setContentTitle(name + " s'éloigne").setContentText("À " + MainActivity.formatDistance(d[0]) + " de toi · touche pour le retrouver")
                    .setCategory(Notification.CATEGORY_ALARM).setAutoCancel(true)
                    .setContentIntent(MainActivity.command(this, 5005, "find", petId));
            nm.notify(AWAY_NOTIFICATION, b.build());
            Vibrator v = getSystemService(Vibrator.class);
            if (v != null) v.vibrate(VibrationEffect.createWaveform(new long[]{0, 500, 250, 500, 250, 900}, -1),
                    new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).build());
        } else {
            farCount = 0;
            // Prête pour une autre fois seulement quand il est vraiment revenu.
            if (alerted && d[0] < limit * 0.7) {
                alerted = false;
                nm.cancel(AWAY_NOTIFICATION);
            }
        }
    }

    private static boolean walkIsActive(Api api, SharedPreferences prefs, String pet) throws Exception {
        JSONArray index = new JSONArray(prefs.getString("cached_pet_entities", "[]"));
        for (int i = 0; i < index.length(); i++) {
            JSONObject o = index.getJSONObject(i);
            if (!pet.equals(o.optString("id")) || o.optString("walk_entity_id").isEmpty()) continue;
            JSONObject a = new JSONObject(api.text("GET", "/api/states/" + o.getString("walk_entity_id"), null)).optJSONObject("attributes");
            return a != null && a.optBoolean("walk_active");
        }
        return true;
    }

    @Override public void onProviderEnabled(String p) { }
    @Override public void onProviderDisabled(String p) { }
    @Override @SuppressWarnings("deprecation") public void onStatusChanged(String p, int s, Bundle b) { }

    // ------------------------------------------------------------------ notification

    private Notification notification(String pet) {
        String text = complete && meters > 0 ? MainActivity.formatDistance(meters) + " · touche pour voir la carte" : "Touche pour voir la carte";
        return MainActivity.walkNotification(this, 5000, pet, name, startedAt, "map", text);
    }

    /** Le son du collier a changé : le bouton de la notification aussi. */
    static void redraw() {
        WalkService s = instance;
        if (s != null) s.ui.post(s::refreshNotification);
    }

    private void refreshNotification() {
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null && petId != null) nm.notify(NOTIFICATION, notification(petId));
    }
}
