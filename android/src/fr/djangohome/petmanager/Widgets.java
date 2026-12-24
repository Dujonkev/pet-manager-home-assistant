package fr.djangohome.petmanager;

import android.app.PendingIntent;
import android.app.job.JobInfo;
import android.app.job.JobScheduler;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.os.Build;
import android.os.SystemClock;
import android.view.View;
import android.widget.RemoteViews;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.time.Instant;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;

/**
 * Widgets de l'écran d'accueil. Ils affichent une petite copie chiffrée des dernières données,
 * écrite par l'appli à chaque actualisation et par {@link WidgetSync} quand l'appli est fermée.
 */
public final class Widgets {

    /** Grand widget : un animal, ses derniers besoins et les boutons. */
    public static final class PetCard extends Provider { }

    /** Prochains soins de tous les animaux. */
    public static final class Care extends Provider { }

    /** Bouton « Sortir ». */
    public static final class Quick extends Provider { }

    static final Class<?>[] ALL = {PetCard.class, Care.class, Quick.class};
    static final String[] NAMES = {"Mon animal", "Prochains soins", "Bouton promenade"};
    private static final String KEY = "widget_data_enc";
    private static final String REFRESH = "fr.djangohome.petmanager.WIDGET_REFRESH";
    private static final String NEXT = "fr.djangohome.petmanager.WIDGET_NEXT";
    private static final int JOB_PERIODIC = 1, JOB_NOW = 2;
    private static final int PHOTO_PX = 160;
    private static final Locale FR = Locale.FRANCE;

    private Widgets() { }

    abstract static class Provider extends AppWidgetProvider {
        @Override
        public void onReceive(Context c, Intent intent) {
            if (REFRESH.equals(intent.getAction())) syncNow(c);
            else if (NEXT.equals(intent.getAction())) nextPet(c, intent.getIntExtra("id", 0));
            else super.onReceive(c, intent);
        }

        @Override
        public void onUpdate(Context c, AppWidgetManager m, int[] ids) {
            update(c);
            schedule(c);
            syncNow(c);
        }

        @Override
        public void onDeleted(Context c, int[] ids) {
            SharedPreferences.Editor e = prefs(c).edit();
            for (int id : ids) e.remove("widget_pet_" + id);
            e.apply();
        }

        @Override
        public void onDisabled(Context c) {
            JobScheduler js = c.getSystemService(JobScheduler.class);
            if (js != null && !present(c)) js.cancel(JOB_PERIODIC);
        }
    }

    // ------------------------------------------------------------------ données

    static SharedPreferences prefs(Context c) { return c.getSharedPreferences("pet_manager", Context.MODE_PRIVATE); }

    /** Ne garde que ce qu'affichent les widgets : ni trajet, ni position. */
    static JSONObject snapshot(List<MainActivity.Pet> pets) {
        JSONObject out = new JSONObject();
        JSONArray list = new JSONArray(), care = new JSONArray();
        try {
            for (MainActivity.Pet p : pets) {
                boolean walks = p.walkActive || !"cat".equals(p.species) || MainActivity.lastWalk(p) != null;
                JSONObject o = new JSONObject().put("id", p.id).put("name", p.name).put("species", p.species).put("walks", walks)
                        .put("active", p.walkActive).put("started_at", p.walkStartedAt).put("distance", p.walkDistanceM)
                        .put("walk", MainActivity.lastWalk(p)).put("pee", MainActivity.lastPotty(p, "pee")).put("poop", MainActivity.lastPotty(p, "poop"));
                for (JSONObject r : MainActivity.records(p)) {
                    String type = r.optString("type");
                    if (("meal".equals(type) || "water".equals(type)) && !o.has(type)) o.put(type, r.optString("created_at"));
                    if ("weight".equals(type) && !o.has("weight") && r.optDouble("value", 0) > 0) o.put("weight", r.optDouble("value"));
                }
                list.put(o);
                for (JSONObject r : MainActivity.pendingCare(p)) {
                    care.put(new JSONObject().put("pet", p.name).put("pet_id", p.id).put("title", r.optString("title", "Soin")).put("due", r.optString("due_date")));
                }
            }
            out.put("at", Instant.now().toString()).put("pets", list).put("care", care);
        } catch (Exception ignored) { }
        return out;
    }

    static void save(Context c, JSONObject snapshot) {
        try {
            prefs(c).edit().putString(KEY, MainActivity.encryptToken(snapshot.toString())).apply();
        } catch (Exception ignored) { }
        update(c);
    }

    private static JSONObject load(Context c) {
        try {
            return new JSONObject(MainActivity.decryptToken(prefs(c).getString(KEY, "")));
        } catch (Exception e) { return null; }
    }

    private static File photoFile(Context c, String petId) {
        return new File(c.getFilesDir(), "widget_" + Integer.toHexString(petId.hashCode()) + ".png");
    }

    static boolean hasPhoto(Context c, String petId) { return photoFile(c, petId).exists(); }

    /** Garde la photo ronde, déjà réduite, pour l'afficher sans réseau. */
    static void savePhoto(Context c, String petId, Bitmap round) {
        Bitmap small = Bitmap.createScaledBitmap(round, PHOTO_PX, PHOTO_PX, true);
        try (FileOutputStream out = new FileOutputStream(photoFile(c, petId))) {
            small.compress(Bitmap.CompressFormat.PNG, 100, out);
        } catch (Exception ignored) { }
    }

    static void deletePhoto(Context c, String petId) { photoFile(c, petId).delete(); }

    // ------------------------------------------------------------------ actualisation

    private static int[] ids(Context c, Class<?> type) {
        AppWidgetManager m = AppWidgetManager.getInstance(c);
        return m == null ? new int[0] : m.getAppWidgetIds(new ComponentName(c, type));
    }

    static boolean present(Context c) {
        for (Class<?> type : ALL) if (ids(c, type).length > 0) return true;
        return false;
    }

    static boolean configured(Context c) {
        return !prefs(c).getString("url", "").trim().isEmpty() && !prefs(c).getString("token_enc", "").isEmpty();
    }

    private static JobInfo.Builder job(Context c, int id) {
        return new JobInfo.Builder(id, new ComponentName(c, WidgetSync.class)).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY);
    }

    /** Toutes les 15 minutes, le minimum accepté par Android. */
    private static void schedule(Context c) {
        JobScheduler js = c.getSystemService(JobScheduler.class);
        if (js != null && js.getPendingJob(JOB_PERIODIC) == null) js.schedule(job(c, JOB_PERIODIC).setPeriodic(15 * 60_000L).build());
    }

    static void syncNow(Context c) {
        JobScheduler js = c.getSystemService(JobScheduler.class);
        if (js != null && configured(c)) js.schedule(job(c, JOB_NOW).setOverrideDeadline(3_000).build());
    }

    /** Appui sur la photo : animal suivant, retenu pour ce widget seulement. */
    private static void nextPet(Context c, int widgetId) {
        JSONObject s = load(c);
        JSONArray pets = s == null ? null : s.optJSONArray("pets");
        if (pets == null || pets.length() < 2) return;
        String now = pet(c, s, widgetId).optString("id");
        for (int i = 0; i < pets.length(); i++) {
            if (!pets.optJSONObject(i).optString("id").equals(now)) continue;
            prefs(c).edit().putString("widget_pet_" + widgetId, pets.optJSONObject((i + 1) % pets.length()).optString("id")).apply();
            break;
        }
        update(c);
    }

    /** Animal du widget, sinon celui choisi dans l'appli, sinon le premier. */
    private static JSONObject pet(Context c, JSONObject s, int widgetId) {
        JSONArray pets = s == null ? null : s.optJSONArray("pets");
        if (pets == null || pets.length() == 0) return null;
        for (String wanted : new String[]{prefs(c).getString("widget_pet_" + widgetId, ""), prefs(c).getString("pet", "")}) {
            for (int i = 0; i < pets.length(); i++) if (pets.optJSONObject(i).optString("id").equals(wanted)) return pets.optJSONObject(i);
        }
        return pets.optJSONObject(0);
    }

    // ------------------------------------------------------------------ affichage

    static void update(Context c) {
        AppWidgetManager m = AppWidgetManager.getInstance(c);
        if (m == null || !present(c)) return;
        JSONObject s = load(c);
        for (int id : ids(c, PetCard.class)) m.updateAppWidget(id, petCard(c, s, id));
        for (int id : ids(c, Care.class)) m.updateAppWidget(id, care(c, s));
        for (int id : ids(c, Quick.class)) m.updateAppWidget(id, quick(c, s));
    }

    static RemoteViews petCard(Context c, JSONObject s, int widgetId) {
        RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.widget_pet);
        JSONObject p = pet(c, s, widgetId);
        // Numéros distincts par widget, sinon Android confondrait les boutons de deux animaux.
        int code = 1000 + widgetId * 10;
        if (p == null) {
            v.setTextViewText(R.id.name, "Pet Manager");
            v.setTextViewText(R.id.state, configured(c) ? "En attente de Home Assistant" : "À connecter dans l'appli");
            v.setTextViewText(R.id.emoji, "🐾");
            for (int id : new int[]{R.id.c1_value, R.id.c2_value, R.id.c3_value}) v.setTextViewText(id, "—");
            for (int id : new int[]{android.R.id.background, R.id.b1, R.id.b2, R.id.b3}) v.setOnClickPendingIntent(id, command(c, code, "open", null));
            return v;
        }
        String id = p.optString("id");
        boolean walks = p.optBoolean("walks", true);
        OffsetDateTime start = p.optBoolean("active") ? date(p.optString("started_at")) : null;
        boolean on = start != null;
        Bitmap photo = BitmapFactory.decodeFile(photoFile(c, id).getPath());
        if (photo != null) v.setImageViewBitmap(R.id.photo, photo);
        else v.setImageViewResource(R.id.photo, R.drawable.w_photo);
        v.setTextViewText(R.id.emoji, photo != null ? "" : MainActivity.emoji(p.optString("species")));
        v.setTextViewText(R.id.name, p.optString("name"));
        v.setTextViewText(R.id.state, on ? "En promenade · " + MainActivity.formatDistance(p.optDouble("distance", 0)) : updated(s));
        v.setViewVisibility(R.id.chrono, on ? View.VISIBLE : View.GONE);
        long since = on ? Math.max(0, System.currentTimeMillis() - start.toInstant().toEpochMilli()) : 0;
        v.setChronometer(R.id.chrono, SystemClock.elapsedRealtime() - since, null, on);

        if (walks) {
            column(v, R.id.c1_value, R.id.c1_label, when(p, "walk"), "Sortie");
            column(v, R.id.c2_value, R.id.c2_label, when(p, "pee"), "Pipi");
            column(v, R.id.c3_value, R.id.c3_label, when(p, "poop"), "Caca");
            v.setImageViewResource(R.id.b1_icon, on ? R.drawable.ic_stop : R.drawable.ic_directions_walk);
            v.setTextViewText(R.id.b1_label, on ? "Terminer" : "Sortir");
            v.setTextViewText(R.id.b2_label, "💧 Pipi");
            v.setTextViewText(R.id.b3_label, "💩 Caca");
        } else {
            // Un chat d'intérieur : repas, eau et poids à la place des promenades.
            column(v, R.id.c1_value, R.id.c1_label, when(p, "meal"), "Repas");
            column(v, R.id.c2_value, R.id.c2_label, when(p, "water"), "Eau");
            column(v, R.id.c3_value, R.id.c3_label, p.has("weight") ? MainActivity.kilos(p.optDouble("weight")) : "—", "Poids");
            v.setImageViewResource(R.id.b1_icon, R.drawable.ic_restaurant);
            v.setTextViewText(R.id.b1_label, "Repas");
            v.setTextViewText(R.id.b2_label, "💧 Eau");
            v.setTextViewText(R.id.b3_label, "⚖️ Poids");
        }
        v.setOnClickPendingIntent(android.R.id.background, command(c, code, "open", id));
        v.setOnClickPendingIntent(R.id.b1, command(c, code + 1, walks ? on ? "endwalk" : "walk" : "meal", id));
        v.setOnClickPendingIntent(R.id.b2, command(c, code + 2, walks ? "pee" : "water", id));
        v.setOnClickPendingIntent(R.id.b3, command(c, code + 3, walks ? "poop" : "weight", id));
        v.setOnClickPendingIntent(R.id.photo_box, broadcast(c, code + 4, NEXT, widgetId));
        v.setOnClickPendingIntent(R.id.refresh, broadcast(c, code + 5, REFRESH, widgetId));
        return v;
    }

    private static void column(RemoteViews v, int value, int label, String text, String name) {
        v.setTextViewText(value, text);
        v.setTextViewText(label, name);
    }

    static RemoteViews care(Context c, JSONObject s) {
        RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.widget_care);
        List<JSONObject> list = new ArrayList<>();
        JSONArray all = s == null ? null : s.optJSONArray("care");
        for (int i = 0; all != null && i < all.length(); i++) if (day(all.optJSONObject(i).optString("due")) != null) list.add(all.optJSONObject(i));
        Collections.sort(list, (x, y) -> x.optString("due").compareTo(y.optString("due")));
        int late = 0;
        for (JSONObject o : list) if (day(o.optString("due")).isBefore(LocalDate.now())) late++;
        v.setTextViewText(R.id.care_title, late == 0 ? "Soins" : late + " en retard");
        color(c, v, R.id.care_title, late == 0 ? R.color.w_muted : R.color.w_bad);
        int[][] rows = {{R.id.r1, R.id.t1, R.id.d1}, {R.id.r2, R.id.t2, R.id.d2}, {R.id.r3, R.id.t3, R.id.d3}};
        for (int i = 0; i < rows.length; i++) {
            v.setViewVisibility(rows[i][0], i < list.size() ? View.VISIBLE : View.GONE);
            if (i >= list.size()) continue;
            JSONObject o = list.get(i);
            long left = ChronoUnit.DAYS.between(LocalDate.now(), day(o.optString("due")));
            v.setTextViewText(rows[i][1], o.optString("title"));
            v.setTextViewText(rows[i][2], o.optString("pet") + " · " + (left < 0 ? "retard " + -left + " j" : left == 0 ? "aujourd'hui" : left == 1 ? "demain" : "dans " + left + " jours"));
            color(c, v, rows[i][2], left < 0 ? R.color.w_bad : R.color.w_muted);
        }
        v.setViewVisibility(R.id.care_empty, list.isEmpty() ? View.VISIBLE : View.GONE);
        v.setTextViewText(R.id.care_empty, s == null ? "Ouvre l'appli pour charger les soins" : "Tout est à jour ✓");
        v.setOnClickPendingIntent(android.R.id.background, command(c, 1, "care", list.isEmpty() ? null : list.get(0).optString("pet_id")));
        return v;
    }

    /** Couleur qui suit le thème clair ou sombre, même s'il change après coup (Android 12 et plus). */
    private static void color(Context c, RemoteViews v, int id, int res) {
        if (Build.VERSION.SDK_INT >= 31) v.setColor(id, "setTextColor", res);
        else v.setTextColor(id, c.getColor(res));
    }

    /** Animal choisi dans l'appli ; à défaut, le premier qui sort en promenade. */
    static RemoteViews quick(Context c, JSONObject s) {
        RemoteViews v = new RemoteViews(c.getPackageName(), R.layout.widget_quick);
        JSONObject p = pet(c, s, 0);
        JSONArray pets = s == null ? null : s.optJSONArray("pets");
        for (int i = 0; p != null && !p.optBoolean("walks", true) && i < pets.length(); i++)
            if (pets.optJSONObject(i).optBoolean("walks")) p = pets.optJSONObject(i);
        boolean on = p != null && p.optBoolean("active");
        v.setImageViewResource(R.id.quick_icon, on ? R.drawable.ic_stop : R.drawable.ic_directions_walk);
        v.setTextViewText(R.id.quick_label, on ? "Terminer" : "Sortir");
        v.setOnClickPendingIntent(android.R.id.background, command(c, 2, on ? "endwalk" : "walk", p == null ? null : p.optString("id")));
        return v;
    }

    private static PendingIntent command(Context c, int code, String what, String petId) {
        return PendingIntent.getActivity(c, code, MainActivity.commandIntent(c, what, petId), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    private static PendingIntent broadcast(Context c, int code, String action, int widgetId) {
        return PendingIntent.getBroadcast(c, code, new Intent(c, PetCard.class).setAction(action).putExtra("id", widgetId),
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    // ------------------------------------------------------------------ formats

    private static OffsetDateTime date(String v) {
        try { return OffsetDateTime.parse(v); } catch (Exception e) { return null; }
    }

    private static LocalDate day(String v) {
        try { return LocalDate.parse(v.substring(0, 10)); } catch (Exception e) { return null; }
    }

    /** Heure exacte plutôt que « il y a 5 min », qui serait vite faux sur un widget. */
    private static String when(JSONObject p, String key) {
        OffsetDateTime t = date(p.optString(key));
        return t == null ? "—" : moment(t.toInstant());
    }

    private static String moment(Instant t) {
        ZonedDateTime z = t.atZone(ZoneId.systemDefault());
        long days = ChronoUnit.DAYS.between(z.toLocalDate(), LocalDate.now());
        if (days <= 0) return z.format(DateTimeFormatter.ofPattern("HH:mm", FR));
        if (days == 1) return "Hier " + z.format(DateTimeFormatter.ofPattern("HH:mm", FR));
        return z.format(DateTimeFormatter.ofPattern("d MMM", FR));
    }

    private static String updated(JSONObject s) {
        try { return "Mis à jour : " + moment(Instant.parse(s.optString("at"))).toLowerCase(FR); } catch (Exception e) { return ""; }
    }
}
