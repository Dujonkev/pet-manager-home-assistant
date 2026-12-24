package fr.djangohome.petmanager;

import android.Manifest;
import android.app.Notification;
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
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;
import android.os.SystemClock;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.IOException;
import java.time.Instant;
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
    private long lastGps, lastKept, lastSent;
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

    private void refreshNotification() {
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null && petId != null) nm.notify(NOTIFICATION, notification(petId));
    }
}
