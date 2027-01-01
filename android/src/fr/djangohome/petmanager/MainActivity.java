package fr.djangohome.petmanager;

import android.Manifest;
import android.app.Activity;
import android.app.DatePickerDialog;
import android.app.Dialog;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.pm.ShortcutInfo;
import android.content.pm.ShortcutManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Shader;
import android.graphics.drawable.GradientDrawable;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.media.ExifInterface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.CancellationSignal;
import android.os.Handler;
import android.os.Looper;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.text.InputType;
import android.text.TextUtils;
import android.util.Base64;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.time.Duration;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.Period;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/**
 * Pet Manager pour Android : pilote l'intégration Home Assistant « pet_manager ».
 * Quatre onglets : accueil (promenade, saisies rapides), santé, statistiques et journal.
 */
public class MainActivity extends Activity {

    private static final String TAG = "PetManager";
    private static final String DEFAULT_URL = "";
    private static final String KEY_ALIAS = "pet_manager_token_v1";
    private static final String PREF_TOKEN_LEGACY = "token";
    private static final String PREF_TOKEN_ENC = "token_enc";
    private static final String PREF_PET_CACHE = "cached_pet_entities";
    private static final String PREF_LAST_DATA = "last_data_enc";
    private static final String PREF_OFFLINE_QUEUE = "offline_queue";

    private static final int REQ_LOCATION = 42;
    private static final int REQ_PHOTO = 43;
    private static final int REQ_NOTIFICATIONS = 44;
    private static final long REFRESH_MS = 20_000;
    private static final int FULL_LIMIT = 500;     // premier chargement, puis après chaque saisie
    private static final int RECENT_LIMIT = 30;    // actualisation automatique
    private static final int CACHED_RECORDS = 120; // gardés pour l'ouverture hors ligne
    private static final Locale FR = Locale.FRANCE;

    private static final int HOME = 0, HEALTH = 1, STATS = 2, JOURNAL = 3;
    private static final String[] TABS = {"Accueil", "Santé", "Stats", "Journal"};
    private static final int[] TAB_ICONS = {R.drawable.ic_home, R.drawable.ic_favorite, R.drawable.ic_bar_chart, R.drawable.ic_list_alt};
    private static final String[] CARE_KEYS = {"vaccine", "medication", "deworming", "antiparasitic", "vet_visit", "examination", "other"};
    private static final String[] CARE_LABELS = {"Vaccin", "Médicament", "Vermifuge", "Antiparasitaire", "Vétérinaire", "Examen", "Autre"};
    private static final String[] FILTER_KEYS = {"", "walk", "meal", "water", "weight", "health_event"};
    private static final String[] FILTER_LABELS = {"Tout", "Promenades", "Repas", "Eau", "Poids", "Soins"};

    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final Object queueLock = new Object();

    private SharedPreferences prefs;
    private Kit k;
    private ScrollView scroll;
    private LinearLayout content;
    private LinearLayout navBar;
    private TextView statusLine;
    private TextView walkTimer;
    // Carte de la promenade en cours : petite sur l'accueil, grande en plein écran.
    private static final long TRACK_MS = 10_000, FIND_MS = 4_000;
    private RouteMap smallMap;
    private TextView homePlace;
    private RouteMap bigMap;
    private Dialog mapDialog;
    private TextView mapTimer, mapDistance, mapStatus, mapGap;
    // Son et lumière du collier : l'ordre envoyé s'affiche en attendant que le collier le confirme.
    private Finder finder;
    private static final int LOW_BATTERY = 20;
    private LinearLayout homeCollar, mapCollar;
    private View mapFind;
    private final Map<String, Boolean> collarWanted = new HashMap<>();
    private final Map<String, Long> collarUntil = new HashMap<>();
    private JSONObject liveTrack;
    private String liveTrackPet;
    private boolean trackLoading = false;
    // Position des colliers et zones, même hors promenade.
    private static final long MAP_MS = 30_000;
    private JSONObject mapData;
    private boolean mapLoading = false, mapOutdated = false, mapWalk;
    private long mapAt;
    private final List<Pet> pets = new ArrayList<>();
    private String lastSignature = "";
    private int tab = HOME;
    private int statDays = 7;
    private int filter = 0;
    private int journalLimit = 40;
    private boolean busy = false;
    private boolean resumed = false;
    private boolean fromCache = false;
    private Runnable pendingLocationAction;
    private String pendingCommand;
    private String pendingCommandPet;
    // Photos des animaux : URL -> image déjà chargée (null = échec, on n'insiste pas).
    private final Map<String, Bitmap> photos = new HashMap<>();
    private final Set<String> photosLoading = new HashSet<>();
    private final Map<String, Long> photoVersion = new HashMap<>();
    private final Map<String, Bitmap> widgetPhotos = new HashMap<>();
    private String photoPetId;

    static class Pet {
        String id, name, species, breed, photo = "", birthDate = "";
        String profileEntityId, walkEntityId;
        JSONArray records = new JSONArray();
        int total = -1;
        boolean hasWalkSensor, walkActive;
        String walkStartedAt;
        double walkDistanceM;
        JSONArray walkEvents = new JSONArray();
    }

    static class HttpException extends Exception {
        final int code;

        HttpException(int code, String message) {
            super(message);
            this.code = code;
        }
    }

    // ------------------------------------------------------------------ cycle de vie

    @Override
    protected void onCreate(Bundle state) {
        prefs = getSharedPreferences("pet_manager", MODE_PRIVATE);
        boolean dark = Kit.isDark(this, prefs);
        setTheme(dark ? android.R.style.Theme_Material_NoActionBar : android.R.style.Theme_Material_Light_NoActionBar);
        super.onCreate(state);
        k = new Kit(this, dark);
        if (state != null) {
            tab = state.getInt("tab", HOME);
            statDays = state.getInt("statDays", 7);
            photoPetId = state.getString("photoPetId");
        }

        LinearLayout root = k.vertical();
        root.setBackgroundColor(k.bg);
        LinearLayout header = k.horizontal();
        header.setPadding(k.dp(20), k.dp(8), k.dp(8), k.dp(8));
        LinearLayout titles = k.vertical();
        titles.addView(k.text("Pet Manager", 23, k.text, true));
        statusLine = k.text("", 13, k.muted, false);
        statusLine.setMaxLines(2);
        titles.addView(statusLine);
        header.addView(titles, Kit.weight());
        header.addView(k.iconButton(R.drawable.ic_refresh, "Actualiser", k.text, () -> refresh(true)));
        header.addView(k.iconButton(R.drawable.ic_settings, "Réglages", k.text, () -> showSettings(false)));
        root.addView(header, Kit.fill());

        scroll = new ScrollView(this);
        scroll.setVerticalScrollBarEnabled(false);
        content = k.vertical();
        content.setPadding(k.dp(16), k.dp(4), k.dp(16), k.dp(24));
        scroll.addView(content);
        root.addView(scroll, new LinearLayout.LayoutParams(Kit.FILL, 0, 1));

        navBar = k.horizontal();
        navBar.setPadding(k.dp(8), k.dp(2), k.dp(8), k.dp(2));
        root.addView(k.divider());
        root.addView(navBar, Kit.fill());
        setContentView(root);
        k.edgeToEdge(getWindow(), root);

        // Rouvrir l'appli depuis les applis récentes ne rejoue pas l'ancien ordre.
        if (state == null && (getIntent().getFlags() & Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) == 0) readCommand(getIntent());
        render(true);
        if (url().isEmpty() || token().isEmpty()) showSettings(true);
        else loadLastData();
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        out.putInt("tab", tab);
        out.putInt("statDays", statDays);
        out.putString("photoPetId", photoPetId);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        readCommand(intent);
    }

    @Override
    protected void onResume() {
        super.onResume();
        resumed = true;
        if (!url().isEmpty() && !token().isEmpty()) refresh(false);
        ui.postDelayed(autoRefresh, REFRESH_MS);
        ui.post(ticker);
        WalkService.onMove = this::updateMaps;
        ui.post(trackPoll);
        if (finder != null) finder.resume();
    }

    @Override
    protected void onPause() {
        super.onPause();
        resumed = false;
        ui.removeCallbacks(autoRefresh);
        ui.removeCallbacks(ticker);
        ui.removeCallbacks(trackPoll);
        WalkService.onMove = null;
        if (finder != null) finder.pause();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (finder != null) finder.close();
        if (mapDialog != null) mapDialog.dismiss();
        io.shutdownNow();
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        if (tab != HOME) selectTab(HOME);
        else super.onBackPressed();
    }

    private final Runnable autoRefresh = new Runnable() {
        @Override public void run() {
            if (!resumed) return;
            if (!busy && !url().isEmpty() && !token().isEmpty()) refresh(false);
            ui.postDelayed(this, REFRESH_MS);
        }
    };

    private final Runnable ticker = new Runnable() {
        @Override public void run() {
            if (!resumed) return;
            Pet p = current();
            if (walkTimer != null && p != null && p.walkActive && p.walkStartedAt != null) {
                walkTimer.setText(formatElapsed(p.walkStartedAt));
            }
            if (mapDialog != null && p != null && p.walkActive && p.walkStartedAt != null) mapTimer.setText(formatElapsed(p.walkStartedAt));
            ui.postDelayed(this, 1000);
        }
    };

    private final Runnable trackPoll = new Runnable() {
        @Override public void run() {
            if (!resumed) return;
            loadLiveTrack();
            loadMap(false);
            ui.postDelayed(this, finder != null ? FIND_MS : TRACK_MS);
        }
    };

    // ------------------------------------------------------------------ raccourcis et notification

    /**
     * Ordre reçu d'un raccourci ou de la notification de promenade. La clé tirée au hasard
     * à l'installation empêche une autre appli d'enregistrer quelque chose à notre place.
     */
    private void readCommand(Intent intent) {
        if (intent == null || !commandKey().equals(intent.getStringExtra("key"))) return;
        pendingCommand = intent.getStringExtra("do");
        pendingCommandPet = intent.getStringExtra("pet");
        intent.removeExtra("key");
    }

    private String commandKey() { return commandKey(prefs); }

    private static String commandKey(SharedPreferences prefs) {
        String key = prefs.getString("command_key", "");
        if (key.isEmpty()) {
            key = UUID.randomUUID().toString();
            prefs.edit().putString("command_key", key).apply();
        }
        return key;
    }

    private Intent commandIntent(String what, String petId) { return commandIntent(this, what, petId); }

    /** Ordre signé par la clé de l'installation : raccourcis, notification et widgets. */
    static Intent commandIntent(Context c, String what, String petId) {
        return new Intent(c, MainActivity.class).setAction("fr.djangohome.petmanager." + what)
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP)
                .putExtra("do", what).putExtra("pet", petId).putExtra("key", commandKey(Widgets.prefs(c)));
    }

    private void runPendingCommand() {
        String what = pendingCommand;
        if (what == null || pets.isEmpty()) return;
        pendingCommand = null;
        if (pendingCommandPet != null) {
            for (Pet p : pets) if (p.id.equals(pendingCommandPet)) prefs.edit().putString("pet", p.id).apply();
        }
        tab = HOME;
        render(true);
        Pet p = current();
        if ("walk".equals(what)) {
            if (p.walkActive) toast("Promenade déjà en cours");
            else startWalk();
        } else if ("map".equals(what)) {
            if (p.walkActive) showLiveMap();
        } else if ("find".equals(what)) {
            showFinder();
        } else if ("endwalk".equals(what)) {
            if (p.walkActive) endWalkSheet(p);
            else toast("Aucune promenade en cours");
        } else if ("pee".equals(what) || "poop".equals(what)) logPotty(what);
        else if ("meal".equals(what)) numberSheet(p, "Repas", "g", "log_meal", "amount_g", "meal");
        else if ("water".equals(what)) numberSheet(p, "Eau", "ml", "log_water", "amount_ml", "water");
        else if ("weight".equals(what)) numberSheet(p, "Poids", "kg", "log_weight", "weight_kg", "weight");
        else if ("care".equals(what)) selectTab(HEALTH);
    }

    /** Raccourcis de l'icône (appui long) : promenade, pipi et caca de l'animal choisi. */
    private void updateShortcuts() {
        Pet p = current();
        ShortcutManager sm = getSystemService(ShortcutManager.class);
        if (p == null || sm == null || p.id.equals(prefs.getString("shortcut_pet", ""))) return;
        String[][] all = {{"walk", "Promenade"}, {"pee", "Pipi"}, {"poop", "Caca"}};
        int[] icons = {R.drawable.ic_directions_walk, R.drawable.ic_water_drop, R.drawable.ic_pets};
        List<ShortcutInfo> list = new ArrayList<>();
        for (int i = 0; i < all.length; i++) {
            list.add(new ShortcutInfo.Builder(this, all[i][0]).setShortLabel(all[i][1])
                    .setLongLabel(all[i][1] + " · " + p.name)
                    .setIcon(k.launcherIcon(icons[i], 0xFF0B7A8C))
                    .setIntent(commandIntent(all[i][0], p.id)).setRank(i).build());
        }
        try {
            sm.setDynamicShortcuts(list);
            prefs.edit().putString("shortcut_pet", p.id).apply();
        } catch (Exception e) { Log.w(TAG, "Raccourcis non mis à jour", e); }
    }

    /** Notification pendant une promenade : chrono et boutons Pipi / Caca sans chercher l'appli. */
    private void updateNotification() {
        updateWidgets();
        followWalk();
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm == null) return;
        for (int i = 0; i < pets.size(); i++) {
            Pet p = pets.get(i);
            String tagName = "walk_" + p.id;
            OffsetDateTime start = parseDateTime(p.walkStartedAt);
            if (!p.walkActive || start == null) { nm.cancel(tagName, 1); continue; }
            // Le suivi GPS a déjà sa propre notification, avec les mêmes boutons.
            if (p.id.equals(WalkService.petId)) { nm.cancel(tagName, 1); continue; }
            nm.notify(tagName, 1, walkNotification(this, i * 10, p.id, p.name, start.toInstant().toEpochMilli(), "open",
                    "Touche Pipi ou Caca pour l'enregistrer ici"));
        }
    }

    static Notification walkNotification(Context c, int code, String petId, String name, long start, String touch, String text) {
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        if (nm != null) nm.createNotificationChannel(new NotificationChannel("walk", "Promenade en cours", NotificationManager.IMPORTANCE_LOW));
        Notification.Builder b = new Notification.Builder(c, "walk")
                .setSmallIcon(R.drawable.ic_pets)
                .setColor(0xFF0B7A8C)
                .setContentTitle("Promenade de " + name)
                .setContentText(text)
                .setWhen(start).setShowWhen(true).setUsesChronometer(true)
                .setOngoing(true).setOnlyAlertOnce(true)
                .setTimeoutAfter(6 * 3600_000L)
                .setContentIntent(command(c, code, touch, petId))
                .addAction(new Notification.Action.Builder(null, "💧 Pipi", command(c, code + 1, "pee", petId)).build())
                .addAction(new Notification.Action.Builder(null, "💩 Caca", command(c, code + 2, "poop", petId)).build());
        if (Collar.canRing(c, petId)) b.addAction(Collar.action(c, code, petId, name, start, touch, text));
        return b.build();
    }

    private void updateWidgets() {
        if (pets.isEmpty() || io.isShutdown() || !Widgets.present(this)) return;
        JSONObject snapshot = Widgets.snapshot(pets);
        for (Pet p : pets) {
            if (p.photo.isEmpty()) Widgets.deletePhoto(this, p.id);
            else if (photos.get(photoUrl(p)) != null) keepPhoto(p.id, photos.get(photoUrl(p)));
        }
        Context app = getApplicationContext();
        io.execute(() -> Widgets.save(app, snapshot));
    }

    /** Une seule écriture par image chargée. */
    private void keepPhoto(String petId, Bitmap photo) {
        if (widgetPhotos.put(petId, photo) == photo) return;
        Context app = getApplicationContext();
        io.execute(() -> Widgets.savePhoto(app, petId, photo));
    }

    /** Propose de poser un widget sur l'écran d'accueil, sans passer par le menu du téléphone. */
    private void pinWidget(int index) {
        AppWidgetManager m = getSystemService(AppWidgetManager.class);
        if (m == null || !m.requestPinAppWidget(new ComponentName(this, Widgets.ALL[index]), null, null))
            toast("Appuie longuement sur l'écran d'accueil, puis choisis Widgets");
    }

    static PendingIntent command(Context c, int code, String what, String petId) {
        return PendingIntent.getActivity(c, code, commandIntent(c, what, petId),
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    // ------------------------------------------------------------------ sécurité (Keystore AES/GCM)

    static SecretKey getOrCreateSecretKey() throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        if (ks.containsAlias(KEY_ALIAS)) {
            KeyStore.Entry entry = ks.getEntry(KEY_ALIAS, null);
            if (entry instanceof KeyStore.SecretKeyEntry) {
                return ((KeyStore.SecretKeyEntry) entry).getSecretKey();
            }
        }
        KeyGenerator kg = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        kg.init(new KeyGenParameterSpec.Builder(
                KEY_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build());
        return kg.generateKey();
    }

    static String encryptToken(String plain) throws Exception {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, getOrCreateSecretKey());
        byte[] iv = cipher.getIV();
        byte[] encrypted = cipher.doFinal(plain.getBytes(StandardCharsets.UTF_8));
        return Base64.encodeToString(iv, Base64.NO_WRAP)
                + ":"
                + Base64.encodeToString(encrypted, Base64.NO_WRAP);
    }

    static String decryptToken(String encoded) throws Exception {
        String[] parts = encoded.split(":", 2);
        if (parts.length != 2) return "";
        byte[] iv = Base64.decode(parts[0], Base64.NO_WRAP);
        byte[] cipherBytes = Base64.decode(parts[1], Base64.NO_WRAP);
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, getOrCreateSecretKey(), new GCMParameterSpec(128, iv));
        return new String(cipher.doFinal(cipherBytes), StandardCharsets.UTF_8);
    }

    private void saveToken(String plain) {
        String trimmed = plain == null ? "" : plain.trim();
        if (trimmed.isEmpty()) {
            prefs.edit().remove(PREF_TOKEN_ENC).remove(PREF_TOKEN_LEGACY).apply();
            return;
        }
        try {
            String encrypted = encryptToken(trimmed);
            prefs.edit()
                    .putString(PREF_TOKEN_ENC, encrypted)
                    .remove(PREF_TOKEN_LEGACY)
                    .apply();
        } catch (Exception e) {
            Log.e(TAG, "Keystore encryption failed", e);
            toast("Erreur de chiffrement du jeton");
        }
    }

    private String url() {
        String u = prefs.getString("url", DEFAULT_URL).trim();
        while (u.endsWith("/")) u = u.substring(0, u.length() - 1);
        return u;
    }

    private String token() {
        String encrypted = prefs.getString(PREF_TOKEN_ENC, "");
        if (!encrypted.isEmpty()) {
            try {
                return decryptToken(encrypted).trim();
            } catch (Exception e) {
                Log.w(TAG, "Unable to decrypt stored token", e);
                return "";
            }
        }
        // Migration transparente depuis l'ancien stockage en clair
        String legacy = prefs.getString(PREF_TOKEN_LEGACY, "").trim();
        if (!legacy.isEmpty()) {
            saveToken(legacy);
            return legacy;
        }
        return "";
    }

    // ------------------------------------------------------------------ file hors ligne

    private JSONArray loadQueue() {
        synchronized (queueLock) {
            try {
                return new JSONArray(prefs.getString(PREF_OFFLINE_QUEUE, "[]"));
            } catch (Exception e) {
                return new JSONArray();
            }
        }
    }

    private void saveQueue(JSONArray queue) {
        synchronized (queueLock) {
            prefs.edit().putString(PREF_OFFLINE_QUEUE, queue.toString()).apply();
        }
    }

    private int queueSize() {
        return loadQueue().length();
    }

    private static boolean isQueueableWalkAction(String service) {
        return "start_walk".equals(service)
                || "log_potty".equals(service)
                || "add_walk_points".equals(service)
                || "end_walk".equals(service);
    }

    private int enqueueOfflineAction(String service, JSONObject data, String label) {
        synchronized (queueLock) {
            JSONArray q = loadQueue();
            try {
                JSONObject item = new JSONObject();
                item.put("service", service);
                item.put("data", data);
                item.put("label", label);
                item.put("queued_at", ZonedDateTime.now().toString());
                q.put(item);
                saveQueue(q);
            } catch (Exception e) {
                Log.w(TAG, "Unable to queue offline action", e);
            }
            return q.length();
        }
    }

    private int flushOfflineQueueLocked() {
        JSONArray queue = loadQueue();
        if (queue.length() == 0) return 0;
        JSONArray remaining = new JSONArray();
        int sent = 0;
        boolean networkDown = false;
        for (int i = 0; i < queue.length(); i++) {
            JSONObject item = queue.optJSONObject(i);
            if (item == null) continue;
            if (networkDown) {
                remaining.put(item);
                continue;
            }
            String service = item.optString("service", "");
            JSONObject data = item.optJSONObject("data");
            if (service.isEmpty() || data == null) continue;
            try {
                http("POST", "/api/services/pet_manager/" + service, data);
                sent++;
            } catch (IOException ioErr) {
                networkDown = true;
                remaining.put(item);
            } catch (HttpException httpErr) {
                if (httpErr.code >= 500) {
                    networkDown = true;
                    remaining.put(item);
                } else {
                    Log.w(TAG, "Dropping rejected queued action " + service + ": " + httpErr.getMessage());
                }
            } catch (Exception e) {
                Log.w(TAG, "Dropping malformed queued action", e);
            }
        }
        saveQueue(remaining);
        return sent;
    }

    // ------------------------------------------------------------------ dernières données, pour l'ouverture hors ligne

    private void saveLastData(List<Pet> list) {
        try {
            JSONArray arr = new JSONArray();
            for (Pet p : list) {
                JSONArray recent = new JSONArray();
                for (int i = 0; i < Math.min(CACHED_RECORDS, p.records.length()); i++) recent.put(p.records.opt(i));
                arr.put(new JSONObject().put("id", p.id).put("name", p.name).put("species", p.species)
                        .put("breed", p.breed).put("photo", p.photo).put("birth_date", p.birthDate)
                        .put("profile", p.profileEntityId).put("walk", p.walkEntityId)
                        .put("has_walk", p.hasWalkSensor).put("active", p.walkActive)
                        .put("started_at", p.walkStartedAt).put("distance_m", p.walkDistanceM)
                        .put("events", p.walkEvents).put("records", recent));
            }
            prefs.edit().putString(PREF_LAST_DATA, encryptToken(arr.toString())).apply();
        } catch (Exception e) { Log.w(TAG, "Copie locale non enregistrée", e); }
    }

    private void loadLastData() {
        io.execute(() -> {
            String saved = prefs.getString(PREF_LAST_DATA, "");
            if (saved.isEmpty()) return;
            List<Pet> list = new ArrayList<>();
            try {
                JSONArray arr = new JSONArray(decryptToken(saved));
                for (int i = 0; i < arr.length(); i++) {
                    JSONObject o = arr.getJSONObject(i);
                    Pet p = new Pet();
                    p.id = o.getString("id");
                    p.name = o.optString("name", p.id);
                    p.species = o.optString("species");
                    p.breed = o.optString("breed");
                    p.photo = o.optString("photo");
                    p.birthDate = o.optString("birth_date");
                    p.profileEntityId = o.optString("profile");
                    p.walkEntityId = o.optString("walk");
                    p.hasWalkSensor = o.optBoolean("has_walk");
                    p.walkActive = o.optBoolean("active");
                    p.walkStartedAt = o.isNull("started_at") ? null : o.optString("started_at", null);
                    p.walkDistanceM = o.optDouble("distance_m", 0);
                    if (o.optJSONArray("events") != null) p.walkEvents = o.optJSONArray("events");
                    if (o.optJSONArray("records") != null) p.records = o.optJSONArray("records");
                    list.add(p);
                }
            } catch (Exception e) { return; }
            ui.post(() -> {
                if (!pets.isEmpty()) return;
                fromCache = true;
                pets.addAll(list);
                render(true);
            });
        });
    }

    // ------------------------------------------------------------------ réseau ciblé

    private String http(String method, String path, JSONObject body) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url() + path).openConnection();
        c.setRequestMethod(method);
        c.setConnectTimeout(10_000);
        c.setReadTimeout(20_000);
        // Le jeton ne suit jamais une redirection vers un autre site.
        c.setInstanceFollowRedirects(false);
        c.setRequestProperty("Authorization", "Bearer " + token());
        c.setRequestProperty("Content-Type", "application/json");
        try {
            if (body != null) {
                c.setDoOutput(true);
                try (OutputStream os = c.getOutputStream()) {
                    os.write(body.toString().getBytes(StandardCharsets.UTF_8));
                }
            }
            int code = c.getResponseCode();
            InputStream in = code >= 400 ? c.getErrorStream() : c.getInputStream();
            String response = read(in);
            if (code == 401) {
                throw new HttpException(401, "Jeton refusé par Home Assistant. Vérifie-le dans les réglages.");
            }
            if (code >= 300) {
                String message = response;
                try {
                    message = new JSONObject(response).optString("message", response);
                } catch (Exception ignored) { }
                throw new HttpException(code, message.isEmpty() ? "Erreur HTTP " + code : message);
            }
            return response;
        } finally {
            c.disconnect();
        }
    }

    private static String read(InputStream in) throws IOException {
        if (in == null) return "";
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        try (InputStream s = in) {
            byte[] buf = new byte[8192];
            int n;
            while ((n = s.read(buf)) > 0) {
                out.write(buf, 0, n);
                if (out.size() > 8_000_000) throw new IOException("Réponse trop longue de Home Assistant.");
            }
        }
        return out.toString("UTF-8");
    }

    private List<Pet> loadCachedPetIndex() {
        List<Pet> cached = new ArrayList<>();
        try {
            JSONArray arr = new JSONArray(prefs.getString(PREF_PET_CACHE, "[]"));
            for (int i = 0; i < arr.length(); i++) {
                JSONObject o = arr.optJSONObject(i);
                if (o == null || o.optString("id").isEmpty()) continue;
                Pet p = new Pet();
                p.id = o.optString("id");
                p.profileEntityId = o.optString("profile_entity_id", "");
                p.walkEntityId = o.optString("walk_entity_id", "");
                cached.add(p);
            }
        } catch (Exception ignored) { }
        return cached;
    }

    private void savePetIndex(List<Pet> found) {
        JSONArray arr = new JSONArray();
        for (Pet p : found) {
            try {
                JSONObject o = new JSONObject();
                o.put("id", p.id);
                o.put("profile_entity_id", p.profileEntityId != null ? p.profileEntityId : "");
                o.put("walk_entity_id", p.walkEntityId != null ? p.walkEntityId : "");
                arr.put(o);
            } catch (Exception ignored) { }
        }
        prefs.edit().putString(PREF_PET_CACHE, arr.toString()).apply();
    }

    private List<Pet> discoverPets() throws Exception {
        JSONArray states = new JSONArray(http("GET", "/api/states", null));
        List<Pet> result = parseDiscovery(states);
        savePetIndex(result);
        for (Pet p : result) {
            fetchEvents(p, null);
        }
        return result;
    }

    private List<Pet> fetchPetsTargeted(List<Pet> index, Map<String, Pet> known) throws Exception {
        List<Pet> result = new ArrayList<>();
        for (Pet ref : index) {
            if (ref.profileEntityId == null || ref.profileEntityId.isEmpty()) {
                return discoverPets();
            }
            JSONObject profState;
            try {
                profState = new JSONObject(http("GET", "/api/states/" + ref.profileEntityId, null));
            } catch (HttpException he) {
                if (he.code == 404) return discoverPets();
                throw he;
            }
            Pet p = new Pet();
            p.id = ref.id;
            p.profileEntityId = ref.profileEntityId;
            p.walkEntityId = ref.walkEntityId;
            applyProfileState(p, profState);

            if (p.walkEntityId != null && !p.walkEntityId.isEmpty()) {
                try {
                    JSONObject walkState = new JSONObject(http("GET", "/api/states/" + p.walkEntityId, null));
                    applyWalkState(p, walkState);
                } catch (HttpException he) {
                    if (he.code == 404) return discoverPets();
                    throw he;
                }
            }
            fetchEvents(p, known.get(p.id));
            result.add(p);
        }
        Collections.sort(result, (x, y) -> x.name.compareToIgnoreCase(y.name));
        return result;
    }

    /** Journal complet, ou seulement ses dernières lignes ajoutées à ce qu'on a déjà. */
    private void fetchEvents(Pet p, Pet known) throws Exception {
        if (known != null && known.total >= 0) {
            JSONObject got = events(p.id, RECENT_LIMIT);
            JSONArray fresh = got.optJSONArray("events");
            int total = got.optInt("total", -1);
            if (fresh != null && total == known.total && fresh.length() > 0) {
                // Même nombre de lignes : seules les plus récentes ont pu être modifiées.
                JSONArray merged = new JSONArray(fresh.toString());
                for (int i = fresh.length(); i < known.records.length(); i++) merged.put(known.records.opt(i));
                p.records = merged;
                p.total = total;
                return;
            }
        }
        JSONObject got = events(p.id, FULL_LIMIT);
        JSONArray list = got.optJSONArray("events");
        p.records = list != null ? list : new JSONArray();
        p.total = got.optInt("total", p.records.length());
    }

    private JSONObject events(String petId, int limit) throws Exception {
        JSONObject json = new JSONObject(http("POST", "/api/services/pet_manager/get_events?return_response",
                new JSONObject().put("pet_id", petId).put("limit", limit)));
        JSONObject resp = json.optJSONObject("service_response");
        return resp != null ? resp : json;
    }

    static void applyProfileState(Pet p, JSONObject stateObj) {
        JSONObject a = stateObj.optJSONObject("attributes");
        p.name = stateObj.optString("state", p.id);
        if (p.name.isEmpty() || "unknown".equals(p.name)) p.name = p.id;
        if (a != null) {
            p.species = a.optString("species", "");
            p.breed = a.isNull("breed") ? "" : a.optString("breed", "");
            p.photo = a.isNull("photo") ? "" : a.optString("photo", "").trim();
            p.birthDate = a.isNull("birth_date") ? "" : a.optString("birth_date", "").trim();
        } else {
            p.species = "";
            p.breed = "";
            p.photo = "";
        }
    }

    static void applyWalkState(Pet p, JSONObject stateObj) {
        JSONObject a = stateObj.optJSONObject("attributes");
        if (a == null) return;
        p.hasWalkSensor = true;
        String st = stateObj.optString("state", "");
        p.walkActive = a.has("walk_active")
                ? a.optBoolean("walk_active")
                : ("active".equals(st) || "En cours".equals(st));
        p.walkStartedAt = a.isNull("started_at") ? null : a.optString("started_at", null);
        p.walkDistanceM = a.optDouble("distance_m", 0);
        JSONArray ev = a.optJSONArray("events");
        p.walkEvents = ev != null ? ev : new JSONArray();
    }

    private static List<Pet> parseDiscovery(JSONArray states) {
        List<Pet> result = new ArrayList<>();
        for (int i = 0; i < states.length(); i++) {
            JSONObject obj = states.optJSONObject(i);
            if (obj == null) continue;
            JSONObject a = obj.optJSONObject("attributes");
            if (a == null || !a.has("pet_id") || !a.has("species")) continue;
            Pet p = new Pet();
            p.id = a.optString("pet_id");
            p.profileEntityId = obj.optString("entity_id", "");
            applyProfileState(p, obj);
            result.add(p);
        }
        for (int i = 0; i < states.length(); i++) {
            JSONObject obj = states.optJSONObject(i);
            if (obj == null) continue;
            JSONObject a = obj.optJSONObject("attributes");
            if (a == null || !a.has("pet_id")) continue;
            String pid = a.optString("pet_id");
            for (Pet p : result) {
                if (!p.id.equals(pid)) continue;
                if (a.has("walk_active")) {
                    p.walkEntityId = obj.optString("entity_id", "");
                    applyWalkState(p, obj);
                }
            }
        }
        Collections.sort(result, (x, y) -> x.name.compareToIgnoreCase(y.name));
        return result;
    }

    private void refresh(boolean manual) { refresh(manual, manual); }

    private void refresh(boolean manual, boolean full) {
        if (url().isEmpty() || token().isEmpty()) return;
        if (manual) setStatus("Actualisation…", k.muted);
        Map<String, Pet> known = new HashMap<>();
        if (!full && !fromCache) for (Pet p : pets) known.put(p.id, p);
        if (io.isShutdown()) return;
        io.execute(() -> {
            int flushed = flushOfflineQueueLocked();
            try {
                List<Pet> cached = loadCachedPetIndex();
                List<Pet> found = (manual || cached.isEmpty())
                        ? discoverPets()
                        : fetchPetsTargeted(cached, known);
                saveLastData(found);
                ui.post(() -> {
                    if (isDestroyed()) return;
                    fromCache = false;
                    pets.clear();
                    pets.addAll(found);
                    if (flushed > 0) toast(flushed > 1 ? flushed + " actions hors ligne envoyées" : "Action hors ligne envoyée");
                    if (pets.isEmpty()) setStatus("Aucun animal trouvé dans Home Assistant", k.warn);
                    else setStatus("À jour · " + ZonedDateTime.now().format(DateTimeFormatter.ofPattern("HH:mm")), k.muted);
                    render(manual || flushed > 0);
                    updateShortcuts();
                    updateNotification();
                    runPendingCommand();
                });
            } catch (Exception e) {
                ui.post(() -> {
                    if (isDestroyed()) return;
                    boolean offline = e instanceof IOException;
                    setStatus(offline ? "Hors ligne · dernières données connues" : e.getMessage(), offline ? k.warn : k.bad);
                    render(false);
                    if (offline) runPendingCommand();
                });
            }
        });
    }

    private void callService(String service, JSONObject data, String success) {
        Pet p = current();
        if (p != null) callService(p.id, service, data, success, null);
    }

    private void callService(String petId, String service, JSONObject data, String success, Runnable then) {
        busy = true;
        setStatus("Envoi…", k.muted);
        io.execute(() -> {
            try {
                data.put("pet_id", petId);
                http("POST", "/api/services/pet_manager/" + service, data);
                ui.post(() -> {
                    busy = false;
                    if (isDestroyed()) return;
                    toast(success);
                    if (then != null) then.run();
                    else refresh(false, true);
                });
            } catch (IOException networkErr) {
                boolean queued = isQueueableWalkAction(service);
                int total = queued ? enqueueOfflineAction(service, data, success) : 0;
                ui.post(() -> {
                    busy = false;
                    if (isDestroyed()) return;
                    if (queued) {
                        applyOffline(petId, service, data);
                        saveLastData(pets);
                        setStatus("Hors ligne · " + total + waiting(total), k.warn);
                        toast("Hors ligne : action gardée pour plus tard");
                        render(true);
                        updateNotification();
                        if (then != null) then.run();
                    } else {
                        setStatus("Pas de réseau : rien n'a été enregistré", k.bad);
                        toast("Pas de réseau : réessaie plus tard");
                    }
                });
            } catch (Exception e) {
                ui.post(() -> {
                    busy = false;
                    if (isDestroyed()) return;
                    setStatus(e.getMessage(), k.bad);
                    toast(e.getMessage());
                });
            }
        });
    }

    /** Montre tout de suite l'effet d'une action gardée hors ligne. */
    private void applyOffline(String petId, String service, JSONObject data) {
        for (Pet p : pets) {
            if (!p.id.equals(petId)) continue;
            if ("start_walk".equals(service)) {
                p.walkActive = true;
                p.walkStartedAt = OffsetDateTime.now().toString();
                p.walkDistanceM = 0;
                p.walkEvents = new JSONArray();
            } else if ("end_walk".equals(service)) {
                p.walkActive = false;
            } else if ("log_potty".equals(service)) {
                try {
                    p.walkEvents.put(new JSONObject().put("type", data.optString("potty_type"))
                            .put("created_at", OffsetDateTime.now().toString()));
                } catch (Exception ignored) { }
            }
        }
    }

    // ------------------------------------------------------------------ affichage

    private Pet current() {
        if (pets.isEmpty()) return null;
        String sel = prefs.getString("pet", "");
        for (Pet p : pets) if (p.id.equals(sel)) return p;
        return pets.get(0);
    }

    private String signature() {
        StringBuilder sb = new StringBuilder(prefs.getString("pet", ""));
        sb.append('#').append(queueSize()).append('#').append(tab);
        for (Pet p : pets) {
            sb.append('|').append(p.id).append(p.name).append(p.breed).append(p.birthDate).append(p.photo)
              .append(p.walkActive).append(p.walkStartedAt).append(Math.round(p.walkDistanceM))
              .append(p.walkEvents.length()).append(p.records.toString().hashCode());
        }
        sb.append(photoVersion);
        // « il y a 5 min » reste juste sans tout redessiner à chaque passage.
        sb.append(System.currentTimeMillis() / 60_000);
        return sb.toString();
    }

    private void selectTab(int index) {
        tab = index;
        journalLimit = 40;
        scroll.scrollTo(0, 0);
        render(true);
    }

    private void render(boolean force) {
        String sig = signature();
        if (!force && sig.equals(lastSignature)) return;
        lastSignature = sig;
        int y = scroll.getScrollY();
        content.removeAllViews();
        walkTimer = null;
        homeCollar = null;
        k.nav(navBar, TAB_ICONS, TABS, tab, this::selectTab);

        int waiting = queueSize();
        if (waiting > 0) {
            LinearLayout banner = k.horizontal();
            banner.setPadding(k.dp(14), k.dp(10), k.dp(10), k.dp(10));
            banner.setBackground(k.round(Kit.alpha(k.warn, 0x26), 18));
            LinearLayout col = k.vertical();
            col.addView(k.text(waiting + waiting(waiting) + " de réseau", 14, k.text, true));
            col.addView(k.text("Home Assistant notera l'heure de l'envoi.", 12.5f, k.muted, false));
            banner.addView(col, Kit.weight());
            banner.addView(k.small("Envoyer", k.warn, () -> refresh(false, true)));
            content.addView(banner, Kit.fill());
            space(12);
        }

        Pet p = current();
        if (p == null) {
            boolean ready = !url().isEmpty() && !token().isEmpty();
            content.addView(k.empty(R.drawable.ic_pets, ready ? "Aucun animal pour l'instant" : "Bienvenue",
                    ready ? "Ajoute un animal avec l'intégration Pet Manager dans Home Assistant, puis actualise."
                          : "Connecte l'appli à ton Home Assistant dans les réglages."), Kit.fill());
            return;
        }
        if (pets.size() > 1) {
            content.addView(petPicker(p));
            space(12);
        }
        switch (tab) {
            case HEALTH: renderHealth(p); break;
            case STATS: renderStats(p); break;
            case JOURNAL: renderJournal(p); break;
            default: renderHome(p);
        }
        scroll.post(() -> scroll.scrollTo(0, y));
    }

    private View petPicker(Pet selected) {
        HorizontalScrollView hs = new HorizontalScrollView(this);
        hs.setHorizontalScrollBarEnabled(false);
        LinearLayout row = k.horizontal();
        for (Pet p : pets) {
            boolean on = p.id.equals(selected.id);
            LinearLayout chip = k.horizontal();
            chip.setPadding(k.dp(6), k.dp(6), k.dp(16), k.dp(6));
            chip.setBackground(k.ripple(on ? k.outlined(k.accentSoft, 26, k.accent) : k.dark ? k.round(k.surface, 26)
                    : k.outlined(k.surface, 26, k.line), 26, k.accent));
            chip.addView(avatar(p, 36));
            TextView name = k.text(p.name, 15, k.text, on);
            name.setPadding(k.dp(10), 0, 0, 0);
            chip.addView(name);
            k.tap(chip, p.name, () -> {
                prefs.edit().putString("pet", p.id).apply();
                render(true);
                updateShortcuts();
                updateWidgets();
            });
            chip.setSelected(on);
            LinearLayout.LayoutParams lp = Kit.wrap();
            lp.rightMargin = k.dp(8);
            row.addView(chip, lp);
        }
        hs.addView(row);
        return hs;
    }

    // ------------------------------------------------------------------ onglet Accueil

    private void renderHome(Pet p) {
        LocalDate today = LocalDate.now();
        if (p.walkActive) {
            content.addView(walkCard(p), Kit.fill());
            space(12);
        }
        LinearLayout profile = k.card();
        LinearLayout top = k.horizontal();
        View photo = avatar(p, 84);
        k.tap(photo, "Photo de " + p.name, () -> photoMenu(p));
        top.addView(photo);
        LinearLayout who = k.vertical();
        who.setPadding(k.dp(16), 0, 0, 0);
        who.addView(k.text(p.name, 25, k.text, true));
        String kind = p.breed.isEmpty() ? speciesLabel(p.species) : p.breed;
        String age = age(p.birthDate);
        who.addView(k.text(kind + (age.isEmpty() ? "" : " · " + age), 14.5f, k.muted, false));
        top.addView(who, Kit.weight());
        top.addView(k.iconButton(R.drawable.ic_edit, "Modifier le profil", k.muted, () -> profileSheet(p)));
        profile.addView(top);
        String pee = lastPotty(p, "pee"), poop = lastPotty(p, "poop"), out = lastWalk(p);
        if (pee != null || poop != null || out != null) {
            k.space(profile, 14);
            profile.addView(k.divider());
            k.space(profile, 12);
            profile.addView(k.row(since(out, "Sortie"), since(pee, "Pipi"), since(poop, "Caca")), Kit.fill());
        }
        content.addView(profile, Kit.fill());
        space(12);

        List<JSONObject> care = pendingCare(p);
        int late = 0;
        for (JSONObject r : care) if (isLate(r)) late++;
        if (late > 0) {
            LinearLayout alert = k.horizontal();
            alert.setPadding(k.dp(14), k.dp(12), k.dp(12), k.dp(12));
            alert.setBackground(k.ripple(k.round(Kit.alpha(k.bad, 0x22), 18), 18, k.bad));
            alert.addView(k.icon(R.drawable.ic_warning, 22, k.bad));
            TextView t = k.text(late == 1 ? "1 soin en retard" : late + " soins en retard", 15, k.text, true);
            t.setPadding(k.dp(12), 0, 0, 0);
            alert.addView(t, Kit.weight());
            alert.addView(k.icon(R.drawable.ic_arrow_forward_ios, 15, k.bad));
            k.tap(alert, "Voir les soins en retard", () -> selectTab(HEALTH));
            content.addView(alert, Kit.fill());
            space(12);
        }

        // Un chat sans promenade : la carte passe après les saisies du quotidien.
        boolean walks = p.walkActive || !"cat".equals(p.species) || lastWalk(p) != null;
        if (walks && !p.walkActive) content.addView(walkCard(p), Kit.fill());
        if (!p.walkActive && hasMap(p)) {
            space(12);
            content.addView(mapCard(p), Kit.fill());
        }

        content.addView(k.section("Noter", null, null));
        content.addView(k.row(
                action(R.drawable.ic_restaurant, "Repas", () -> numberSheet(p, "Repas", "g", "log_meal", "amount_g", "meal")),
                action(R.drawable.ic_water_drop, "Eau", () -> numberSheet(p, "Eau", "ml", "log_water", "amount_ml", "water")),
                action(R.drawable.ic_monitor_weight, "Poids", () -> numberSheet(p, "Poids", "kg", "log_weight", "weight_kg", "weight")),
                action(R.drawable.ic_medical_services, "Soin", () -> careSheet(p))), Kit.fill());

        double food = 0, water = 0;
        long seconds = 0;
        int meals = 0, count = 0;
        for (JSONObject r : records(p)) {
            if (!today.equals(localDate(r.optString("created_at")))) continue;
            String type = r.optString("type");
            if ("meal".equals(type)) { meals++; food += r.optDouble("value", 0); }
            if ("water".equals(type)) water += r.optDouble("value", 0);
            if ("walk".equals(type)) { count++; seconds += r.optLong("duration_seconds"); }
        }
        content.addView(k.section("Aujourd'hui", "Statistiques", () -> selectTab(STATS)));
        content.addView(k.row(
                k.stat(R.drawable.ic_directions_walk, count == 0 ? "0" : duration(seconds), count > 1 ? count + " sorties" : count + " sortie", k.accent),
                k.stat(R.drawable.ic_restaurant, number(food) + " g", meals + " repas", k.warn),
                k.stat(R.drawable.ic_water_drop, number(water) + " ml", "d'eau", k.good)), Kit.fill());

        if (!care.isEmpty()) {
            content.addView(k.section("Prochain soin", "Tout voir", () -> selectTab(HEALTH)));
            LinearLayout c = k.card();
            c.addView(careRow(p, care.get(0)));
            content.addView(c, Kit.fill());
        }
        if (!walks) {
            space(16);
            content.addView(walkCard(p), Kit.fill());
        }
    }

    private View since(String when, String label) {
        LinearLayout c = k.vertical();
        c.addView(k.text(when == null ? "—" : ago(when), 15, k.text, true));
        c.addView(k.text(label, 12.5f, k.muted, false));
        return c;
    }

    private View action(int icon, String label, Runnable click) {
        LinearLayout c = k.vertical();
        c.setGravity(Gravity.CENTER);
        c.setPadding(0, k.dp(14), 0, k.dp(12));
        c.setBackground(k.ripple(k.dark ? k.round(k.surface, 20) : k.outlined(k.surface, 20, k.line), 20, k.accent));
        c.addView(k.badge(icon, k.accent));
        TextView t = k.text(label, 13.5f, k.text, true);
        t.setPadding(0, k.dp(8), 0, 0);
        t.setGravity(Gravity.CENTER);
        c.addView(t);
        k.tap(c, "Noter : " + label, click);
        return c;
    }

    private View walkCard(Pet p) {
        if (!p.walkActive) {
            LinearLayout c = k.card();
            LinearLayout head = k.horizontal();
            head.addView(k.badge(R.drawable.ic_directions_walk, k.accent));
            LinearLayout col = k.vertical();
            col.setPadding(k.dp(14), 0, 0, 0);
            col.addView(k.text("Promenade", 17, k.text, true));
            JSONObject last = lastWalkRecord(p);
            col.addView(k.text(last == null ? "Durée, distance et besoins sur la carte"
                    : "Dernière : " + recordValue(last), 13.5f, k.muted, false));
            head.addView(col, Kit.weight());
            c.addView(head);
            k.space(c, 14);
            if (p.hasWalkSensor) c.addView(k.button(R.drawable.ic_play_arrow, "Démarrer la promenade", Kit.PRIMARY, this::startWalk), Kit.fill());
            else c.addView(k.text("Mets à jour l'intégration Pet Manager (0.8.0 ou plus) pour piloter les promenades depuis l'appli.", 13.5f, k.warn, false));
            return c;
        }
        int pee = 0, poop = 0;
        for (int i = 0; i < p.walkEvents.length(); i++) {
            JSONObject e = p.walkEvents.optJSONObject(i);
            if (e == null) continue;
            if ("pee".equals(e.optString("type"))) pee++;
            if ("poop".equals(e.optString("type"))) poop++;
        }
        LinearLayout c = k.heroCard();
        homeMap();
        LinearLayout head = k.horizontal();
        head.addView(k.text("Promenade en cours", 15, k.onHero, true), Kit.weight());
        TextView from = k.text("depuis " + time(p.walkStartedAt), 13.5f, Kit.alpha(k.onHero, 0xD9), false);
        head.addView(from);
        c.addView(head);
        walkTimer = k.digits(formatElapsed(p.walkStartedAt), 52, k.onHero);
        walkTimer.setPadding(0, k.dp(4), 0, k.dp(8));
        c.addView(walkTimer);
        c.addView(k.row(k.figure(formatDistance(p.walkDistanceM), "distance", k.onHero),
                k.figure("💧 " + pee, "pipi", k.onHero), k.figure("💩 " + poop, "caca", k.onHero)), Kit.fill());
        k.space(c, 14);
        c.addView(smallMap, Kit.fill());
        updateMaps();
        k.space(c, 12);
        if (!p.id.equals(WalkService.petId)) {
            // Lancée ailleurs (Home Assistant, autre téléphone) : on ne prend pas la main tout seul.
            c.addView(k.button(R.drawable.ic_location_on, "Suivre avec ce téléphone", Kit.HERO_TONAL, () -> askLocation(() -> {
                if (!WalkService.allowed(this)) { toast("Autorise la position dans les réglages d'Android"); return; }
                track(p, false);
                ui.postDelayed(() -> render(true), 600);
            })), Kit.fill());
            k.space(c, 8);
        }
        c.addView(k.row(k.button(0, "💧  Pipi", Kit.HERO, () -> logPotty("pee")),
                k.button(0, "💩  Caca", Kit.HERO, () -> logPotty("poop"))), Kit.fill());
        k.space(c, 8);
        c.addView(k.row(k.button(R.drawable.ic_map, "Grande carte", Kit.HERO_TONAL, this::showLiveMap),
                k.button(R.drawable.ic_stop, "Terminer", Kit.HERO_TONAL, () -> endWalkSheet(p))), Kit.fill());
        return c;
    }

    /** Petite carte de l'accueil : la même pendant et hors promenade. */
    private RouteMap homeMap() {
        if (smallMap == null) {
            smallMap = new RouteMap(k, null, new ArrayList<>(), 210, layer());
            k.tap(smallMap, "Ouvrir la carte en grand", this::showLiveMap);
        } else if (smallMap.getParent() != null) ((ViewGroup) smallMap.getParent()).removeView(smallMap);
        return smallMap;
    }

    private boolean hasMap(Pet p) { return position(p) != null || mapOutdated && !"cat".equals(p.species); }

    /** Où est l'animal, en dehors des promenades. */
    private View mapCard(Pet p) {
        LinearLayout c = k.card();
        LinearLayout head = k.horizontal();
        head.addView(k.badge(R.drawable.ic_location_on, k.accent));
        LinearLayout col = k.vertical();
        col.setPadding(k.dp(14), 0, 0, 0);
        col.addView(k.text("Carte", 17, k.text, true));
        JSONObject at = position(p);
        homePlace = k.text(at == null ? "Position : mets à jour Pet Manager (0.13.0) dans Home Assistant" : place(at) + " · " + ago(at.optString("updated_at")), 13.5f, k.muted, false);
        col.addView(homePlace);
        head.addView(col, Kit.weight());
        c.addView(head);
        k.space(c, 14);
        c.addView(homeMap(), Kit.fill());
        homeCollar = k.vertical();
        homeCollar.setPadding(0, k.dp(12), 0, 0);
        homeCollar.setVisibility(View.GONE);
        c.addView(homeCollar, Kit.fill());
        if (at != null) {
            k.space(c, 8);
            c.addView(k.button(0, "🧭 Retrouver " + p.name, Kit.TONAL, this::showFinder), Kit.fill());
        }
        updateMaps();
        return c;
    }

    // ------------------------------------------------------------------ onglet Santé

    private void renderHealth(Pet p) {
        LocalDate today = LocalDate.now();
        List<JSONObject> care = pendingCare(p);
        content.addView(k.button(R.drawable.ic_add, "Ajouter un soin", Kit.PRIMARY, () -> careSheet(p)), Kit.fill());

        content.addView(k.section("À faire", null, null));
        if (care.isEmpty()) {
            content.addView(k.empty(R.drawable.ic_check, "Tout est à jour", "Vaccins, vermifuge, rendez-vous : ajoute une échéance pour recevoir un rappel."), Kit.fill());
        } else {
            LinearLayout c = k.card();
            for (int i = 0; i < care.size(); i++) {
                if (i > 0) c.addView(k.divider());
                c.addView(careRow(p, care.get(i)));
            }
            content.addView(c, Kit.fill());
        }

        List<JSONObject> weights = new ArrayList<>();
        for (JSONObject r : records(p)) {
            if ("weight".equals(r.optString("type")) && parseDateTime(r.optString("created_at")) != null && r.optDouble("value", 0) > 0) weights.add(0, r);
        }
        content.addView(k.section("Poids", "Peser", () -> numberSheet(p, "Poids", "kg", "log_weight", "weight_kg", "weight")));
        LinearLayout w = k.card();
        if (weights.isEmpty()) w.addView(k.text("Aucune pesée enregistrée.", 14.5f, k.muted, false));
        else {
            JSONObject last = weights.get(weights.size() - 1);
            LinearLayout head = k.horizontal();
            head.addView(k.digits(kilos(last.optDouble("value")), 28, k.text), Kit.weight());
            if (weights.size() > 1) {
                JSONObject before = weights.get(weights.size() - 2);
                double diff = last.optDouble("value") - before.optDouble("value");
                TextView d = k.text((diff > 0 ? "+" : diff < 0 ? "−" : "±") + kilos(Math.abs(diff)), 14, k.text, true);
                d.setPadding(k.dp(12), k.dp(6), k.dp(12), k.dp(6));
                d.setBackground(k.round(k.surface2, 14));
                head.addView(d);
            }
            w.addView(head);
            w.addView(k.text("Pesée du " + day(last.optString("created_at")), 13.5f, k.muted, false));
            if (weights.size() > 1) {
                long[] t = new long[weights.size()];
                double[] v = new double[weights.size()];
                for (int i = 0; i < t.length; i++) {
                    t[i] = parseDateTime(weights.get(i).optString("created_at")).toInstant().toEpochMilli();
                    v[i] = weights.get(i).optDouble("value");
                }
                k.space(w, 10);
                w.addView(new Charts.Line(k, t, v, day(weights.get(0).optString("created_at")),
                        day(last.optString("created_at")), MainActivity::kilos), Kit.fill());
            }
        }
        content.addView(w, Kit.fill());

        List<JSONObject> done = new ArrayList<>();
        for (JSONObject r : records(p)) {
            if ("health_event".equals(r.optString("type")) && (r.optBoolean("completed") || r.optString("due_date").isEmpty())) done.add(r);
        }
        if (!done.isEmpty()) {
            content.addView(k.section("Historique des soins", null, null));
            LinearLayout c = k.card();
            for (int i = 0; i < Math.min(10, done.size()); i++) {
                if (i > 0) c.addView(k.divider());
                c.addView(journalRow(p, done.get(i), true));
            }
            content.addView(c, Kit.fill());
        }
        content.addView(k.section("Pour le vétérinaire", null, null));
        content.addView(k.button(R.drawable.ic_description, "Partager le carnet de santé", Kit.TONAL, () -> shareReport(p)), Kit.fill());
    }

    private View careRow(Pet p, JSONObject r) {
        LocalDate due = parseDay(r.optString("due_date"));
        long left = due == null ? 0 : ChronoUnit.DAYS.between(LocalDate.now(), due);
        int color = left < 0 ? k.bad : left <= 7 ? k.warn : k.accent;
        LinearLayout row = k.horizontal();
        row.setPadding(0, k.dp(8), 0, k.dp(8));
        row.addView(k.badge(R.drawable.ic_event, color));
        LinearLayout col = k.vertical();
        col.setPadding(k.dp(12), 0, k.dp(8), 0);
        col.addView(k.text(r.optString("title", "Soin"), 15.5f, k.text, true));
        String when = left < -1 ? "En retard de " + -left + " jours" : left == -1 ? "En retard d'un jour" : left == 0 ? "Aujourd'hui"
                : left == 1 ? "Demain" : "Dans " + left + " jours";
        col.addView(k.text(when + (due == null ? "" : " · " + due.format(DateTimeFormatter.ofPattern("d MMM", FR))), 13.5f, left < 0 ? k.bad : k.muted, false));
        int repeat = r.optInt("repeat_days", 0);
        if (repeat > 0) col.addView(k.text("Se répète tous les " + repeat + " jours", 12.5f, k.muted, false));
        row.addView(col, Kit.weight());
        row.addView(k.small("Fait", k.good, () -> {
            try {
                callService("complete_care", new JSONObject().put("event_id", r.optString("id")), "Soin marqué comme fait");
            } catch (Exception e) { toast(e.getMessage()); }
        }));
        k.tap(col, "Détail : " + r.optString("title", "Soin"), () -> eventSheet(p, r));
        return row;
    }

    /** Carnet en français à envoyer au vétérinaire par mail ou message. */
    private void shareReport(Pet p) {
        LocalDate from = LocalDate.now().minusDays(30);
        StringBuilder sb = new StringBuilder("Carnet de santé de ").append(p.name).append('\n');
        sb.append("Édité le ").append(LocalDate.now().format(DateTimeFormatter.ofPattern("d MMMM yyyy", FR))).append("\n\n");
        sb.append("Espèce : ").append(speciesLabel(p.species)).append('\n');
        if (!p.breed.isEmpty()) sb.append("Race : ").append(p.breed).append('\n');
        LocalDate birth = parseDay(p.birthDate);
        if (birth != null) sb.append("Naissance : ").append(birth.format(DateTimeFormatter.ofPattern("dd/MM/yyyy"))).append(" (").append(age(p.birthDate)).append(")\n");

        StringBuilder weights = new StringBuilder(), todo = new StringBuilder(), done = new StringBuilder();
        int nWeights = 0, nDone = 0, walks = 0, pee = 0, poop = 0;
        long seconds = 0;
        double food = 0, water = 0;
        for (JSONObject r : records(p)) {
            String type = r.optString("type");
            LocalDate d = localDate(r.optString("created_at"));
            boolean recent = d != null && !d.isBefore(from);
            if ("weight".equals(type) && nWeights++ < 8) weights.append("- ").append(day(r.optString("created_at"))).append(" : ").append(kilos(r.optDouble("value"))).append('\n');
            if ("meal".equals(type) && recent) food += r.optDouble("value", 0);
            if ("water".equals(type) && recent) water += r.optDouble("value", 0);
            if ("walk".equals(type) && recent) {
                walks++;
                seconds += r.optLong("duration_seconds");
                pee += r.optInt("pee_count");
                poop += r.optInt("poop_count");
            }
            if ("health_event".equals(type)) {
                boolean finished = r.optBoolean("completed") || r.optString("due_date").isEmpty();
                String when = finished ? r.optString("completed_at", "") : r.optString("due_date");
                LocalDate wd = when.isEmpty() ? d : parseDay(when);
                String line = "- " + (wd == null ? "" : wd.format(DateTimeFormatter.ofPattern("dd/MM/yyyy")) + " : ") + r.optString("title", "Soin")
                        + (r.optString("description").isEmpty() ? "" : " (" + r.optString("description") + ")") + '\n';
                if (!finished) todo.append(line);
                else if (nDone++ < 15) done.append(line);
            }
        }
        if (weights.length() > 0) sb.append("\nPoids\n").append(weights);
        if (todo.length() > 0) sb.append("\nSoins prévus\n").append(todo);
        if (done.length() > 0) sb.append("\nSoins faits\n").append(done);
        sb.append("\nSur les 30 derniers jours\n");
        sb.append("- Promenades : ").append(walks);
        if (walks > 0) sb.append(", ").append(duration(seconds / walks)).append(" en moyenne");
        sb.append("\n- Pipi : ").append(pee).append(", caca : ").append(poop).append('\n');
        if (food > 0) sb.append("- Nourriture notée : ").append(number(food / 1000)).append(" kg\n");
        if (water > 0) sb.append("- Eau notée : ").append(number(water / 1000)).append(" l\n");
        Intent i = new Intent(Intent.ACTION_SEND).setType("text/plain")
                .putExtra(Intent.EXTRA_SUBJECT, "Carnet de santé de " + p.name)
                .putExtra(Intent.EXTRA_TEXT, sb.toString().trim());
        startActivity(Intent.createChooser(i, "Partager le carnet"));
    }

    // ------------------------------------------------------------------ onglet Statistiques

    private void renderStats(Pet p) {
        int[] ranges = {7, 30};
        content.addView(k.segmented(new String[]{"7 jours", "30 jours"}, statDays == 7 ? 0 : 1, i -> {
            statDays = ranges[i];
            render(true);
        }), Kit.fill());
        LocalDate today = LocalDate.now();
        int n = statDays;
        double[] minutes = new double[n], food = new double[n], water = new double[n];
        String[] labels = new String[n], names = new String[n];
        for (int i = 0; i < n; i++) {
            LocalDate d = today.minusDays(n - 1 - i);
            labels[i] = n == 7 ? d.format(DateTimeFormatter.ofPattern("EEE", FR)).replace(".", "") : (n - 1 - i) % 7 == 0 ? d.format(DateTimeFormatter.ofPattern("d/MM")) : "";
            names[i] = i == n - 1 ? "aujourd'hui" : d.format(DateTimeFormatter.ofPattern("EEEE d MMMM", FR));
        }
        int walks = 0, pee = 0, poop = 0;
        long seconds = 0, longest = 0;
        double meters = 0, totalFood = 0, totalWater = 0;
        for (JSONObject r : records(p)) {
            LocalDate d = localDate(r.optString("created_at"));
            if (d == null) continue;
            long back = ChronoUnit.DAYS.between(d, today);
            if (back < 0 || back >= n) continue;
            int i = (int) (n - 1 - back);
            String type = r.optString("type");
            if ("walk".equals(type)) {
                long s = r.optLong("duration_seconds");
                walks++;
                seconds += s;
                longest = Math.max(longest, s);
                minutes[i] += s / 60.0;
                meters += r.optDouble("distance_m", 0);
                pee += r.optInt("pee_count");
                poop += r.optInt("poop_count");
            }
            if ("meal".equals(type)) { food[i] += r.optDouble("value", 0); totalFood += r.optDouble("value", 0); }
            if ("water".equals(type)) { water[i] += r.optDouble("value", 0); totalWater += r.optDouble("value", 0); }
        }
        content.addView(k.section("Promenades", null, null));
        LinearLayout c = k.card();
        c.addView(new Charts.Bars(k, minutes, labels, names, k.accent, v -> duration(Math.round(v * 60))), Kit.fill());
        content.addView(c, Kit.fill());
        space(8);
        content.addView(k.row(k.stat(R.drawable.ic_directions_walk, String.valueOf(walks), "sorties", k.accent),
                k.stat(R.drawable.ic_straighten, formatDistance(meters), "parcourus", k.accent)), Kit.fill());
        space(8);
        content.addView(k.row(k.stat(R.drawable.ic_schedule, walks == 0 ? "—" : duration(seconds / walks), "en moyenne", k.accent),
                k.stat(R.drawable.ic_schedule, walks == 0 ? "—" : duration(longest), "la plus longue", k.accent)), Kit.fill());
        space(8);
        LinearLayout potty = k.card();
        potty.addView(k.row(k.figure("💧 " + pee, "pipis notés", k.text), k.figure("💩 " + poop, "cacas notés", k.text)), Kit.fill());
        content.addView(potty, Kit.fill());

        if (totalFood > 0) chartCard("Nourriture", food, labels, names, k.warn, " g");
        if (totalWater > 0) chartCard("Eau", water, labels, names, k.good, " ml");
        if (p.total > p.records.length()) {
            space(10);
            content.addView(k.text("Calculé sur les " + p.records.length() + " dernières lignes du journal.", 12.5f, k.muted, false));
        }
    }

    private void chartCard(String title, double[] values, String[] labels, String[] names, int color, String unit) {
        content.addView(k.section(title, null, null));
        LinearLayout c = k.card();
        c.addView(new Charts.Bars(k, values, labels, names, color, v -> number(v) + unit), Kit.fill());
        content.addView(c, Kit.fill());
    }

    // ------------------------------------------------------------------ onglet Journal

    private void renderJournal(Pet p) {
        content.addView(k.chips(FILTER_LABELS, filter, i -> {
            filter = i;
            journalLimit = 40;
            render(true);
        }));
        List<JSONObject> list = new ArrayList<>();
        for (JSONObject r : records(p)) if (FILTER_KEYS[filter].isEmpty() || FILTER_KEYS[filter].equals(r.optString("type"))) list.add(r);
        if (list.isEmpty()) {
            space(14);
            content.addView(k.empty(R.drawable.ic_list_alt, "Rien à afficher", "Les promenades, repas et soins notés apparaîtront ici."), Kit.fill());
            return;
        }
        LocalDate day = null;
        LinearLayout group = null;
        for (int i = 0; i < Math.min(journalLimit, list.size()); i++) {
            JSONObject r = list.get(i);
            LocalDate d = localDate(r.optString("created_at"));
            if (group == null || (d != null && !d.equals(day))) {
                day = d;
                content.addView(k.section(dayTitle(d), null, null));
                group = k.card();
                group.setPadding(k.dp(16), k.dp(8), k.dp(12), k.dp(8));
                content.addView(group, Kit.fill());
            } else group.addView(k.divider());
            group.addView(journalRow(p, r, false));
        }
        if (list.size() > journalLimit) {
            space(14);
            content.addView(k.button(R.drawable.ic_expand_more, "Afficher plus", Kit.TONAL, () -> { journalLimit += 60; render(true); }), Kit.fill());
        }
    }

    private View journalRow(Pet p, JSONObject r, boolean withDate) {
        String type = r.optString("type");
        LinearLayout row = k.horizontal();
        row.setPadding(0, k.dp(9), 0, k.dp(9));
        row.addView(k.badge(typeIcon(type), typeColor(type)));
        LinearLayout main = k.vertical();
        main.setPadding(k.dp(12), 0, k.dp(8), 0);
        String label = r.optString("title", "");
        main.addView(k.text(label.isEmpty() ? typeLabel(type) : label, 15.5f, k.text, true));
        String value = recordValue(r);
        if (!value.isEmpty()) main.addView(k.text(value, 14, k.text, false));
        String note = note(r);
        if (!note.isEmpty()) {
            TextView t = k.text(note, 13.5f, k.muted, false);
            t.setMaxLines(2);
            t.setEllipsize(TextUtils.TruncateAt.END);
            main.addView(t);
        }
        row.addView(main, Kit.weight());
        String shown = withDate ? day(r.optBoolean("completed") && !r.optString("completed_at").isEmpty() ? r.optString("completed_at") : r.optString("created_at"))
                : time(r.optString("created_at"));
        row.addView(k.digits(shown, 13, k.muted));
        k.tap(row, typeLabel(type) + " " + shown, () -> { if ("walk".equals(type)) walkSheet(p, r); else eventSheet(p, r); });
        return row;
    }

    // ------------------------------------------------------------------ fiches

    private void startWalk() {
        Pet p = current();
        if (busy || p == null) return;
        int battery = battery(position(p));
        if (battery >= 0 && battery <= LOW_BATTERY) {
            Sheet.confirm(k, "Collier presque vide", "Il reste " + battery + " % de batterie au collier de " + p.name
                    + ". Il risque de s'éteindre pendant la promenade.", "Partir quand même", false, () -> prepareWalk(p));
        } else prepareWalk(p);
    }

    private void prepareWalk(Pet p) {
        if (Build.VERSION.SDK_INT >= 33 && !prefs.getBoolean("notif_asked", false)
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            prefs.edit().putBoolean("notif_asked", true).apply();
            // Une seule demande à la fois : Android annule la seconde.
            if (!WalkService.allowed(this) && !prefs.getBoolean("location_refused", false)) {
                pendingLocationAction = () -> beginWalk(p);
                requestPermissions(new String[]{Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION,
                        Manifest.permission.POST_NOTIFICATIONS}, REQ_LOCATION);
                return;
            }
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIFICATIONS);
        }
        askLocation(() -> beginWalk(p));
    }

    private void beginWalk(Pet p) {
        callService(p.id, "start_walk", new JSONObject(), "Bonne promenade !", () -> {
            walkStarted(p.id);
            showLiveMap();
        });
    }

    /** Demande la position une fois ; la suite s'exécute aussi en cas de refus. */
    private void askLocation(Runnable then) {
        if (WalkService.allowed(this) || prefs.getBoolean("location_refused", false)) { then.run(); return; }
        pendingLocationAction = then;
        requestPermissions(new String[]{Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION}, REQ_LOCATION);
    }

    /** La promenade vient d'être lancée depuis ce téléphone : affichage immédiat et suivi GPS. */
    private void walkStarted(String petId) {
        applyOffline(petId, "start_walk", new JSONObject());
        for (Pet p : pets) if (p.id.equals(petId)) track(p, true);
        liveTrack = null;
        render(true);
        refresh(false, true);
    }

    private void track(Pet p, boolean fresh) {
        OffsetDateTime start = parseDateTime(p.walkStartedAt);
        prefs.edit().putString("tracking_pet", p.id).apply();
        WalkService.start(this, p.id, p.name, start == null ? System.currentTimeMillis() : start.toInstant().toEpochMilli(), fresh);
    }

    /** Arrête le suivi quand la promenade est finie, le reprend si Android avait fermé l'appli. */
    private void followWalk() {
        String followed = prefs.getString("tracking_pet", "");
        for (Pet p : pets) {
            if (p.id.equals(followed)) {
                if (!p.walkActive) {
                    prefs.edit().remove("tracking_pet").apply();
                    WalkService.stop(this);
                } else if (resumed && WalkService.petId == null) track(p, false);
            }
        }
        Pet p = current();
        if (mapDialog != null && (p == null || p.walkActive != mapWalk)) mapDialog.dismiss();
        loadLiveTrack();
    }

    private void endWalk(Pet p, String note) {
        busy = true;
        setStatus("Envoi du trajet…", k.muted);
        WalkService.flush(left -> {
            busy = false;
            try {
                JSONObject end = new JSONObject().put("note", note);
                if (left.length() == 0 || !p.id.equals(WalkService.petId)) {
                    callService(p.id, "end_walk", end, "Promenade terminée", null);
                    return;
                }
                // Hors ligne : le trajet doit partir avant la fin de la promenade.
                enqueueOfflineAction("add_walk_points", new JSONObject().put("pet_id", p.id).put("points", left), "Trajet");
                enqueueOfflineAction("end_walk", end.put("pet_id", p.id), "Promenade terminée");
                applyOffline(p.id, "end_walk", end);
                saveLastData(pets);
                toast("Hors ligne : promenade gardée pour plus tard");
                render(true);
                updateNotification();
                refresh(false, true);
            } catch (Exception e) { toast(e.getMessage()); }
        });
    }

    // ------------------------------------------------------------------ carte en direct

    private void loadLiveTrack() {
        Pet p = current();
        if (p == null || !p.walkActive || trackLoading || !resumed || io.isShutdown() || tab != HOME && mapDialog == null && finder == null) return;
        trackLoading = true;
        io.execute(() -> {
            JSONObject got = null;
            try {
                got = new JSONObject(http("POST", "/api/services/pet_manager/get_walk_track?return_response",
                        new JSONObject().put("pet_id", p.id).put("event_id", "active"))).optJSONObject("service_response");
            } catch (Exception e) { Log.w(TAG, "Trajet en direct indisponible : " + e.getMessage()); }
            JSONObject result = got;
            ui.post(() -> {
                trackLoading = false;
                if (isDestroyed() || result == null) return;
                liveTrack = result;
                liveTrackPet = p.id;
                updateMaps();
            });
        });
    }

    /** Colliers et zones. Une intégration plus ancienne ne donne que les zones. */
    private void loadMap(boolean now) {
        long wait = finder != null ? FIND_MS : mapDialog != null && !mapWalk ? TRACK_MS : MAP_MS;
        if (mapLoading || !resumed || io.isShutdown() || url().isEmpty() || token().isEmpty() || tab != HOME && mapDialog == null && finder == null
                || !now && System.currentTimeMillis() - mapAt < wait - 500) return;
        mapLoading = true;
        mapAt = System.currentTimeMillis();
        io.execute(() -> {
            JSONObject got = null;
            boolean old = false;
            try {
                got = new JSONObject(http("POST", "/api/services/pet_manager/get_map?return_response", new JSONObject())).optJSONObject("service_response");
            } catch (HttpException e) {
                old = e.code == 400 || e.code == 404;
            } catch (Exception e) { Log.w(TAG, "Carte indisponible : " + e.getMessage()); }
            if (old) {
                try { got = zonesOnly(new JSONArray(http("GET", "/api/states", null))); }
                catch (Exception e) { Log.w(TAG, "Zones indisponibles : " + e.getMessage()); }
            }
            JSONObject result = got;
            boolean outdated = old;
            ui.post(() -> {
                mapLoading = false;
                if (isDestroyed() || result == null) return;
                Pet p = current();
                boolean before = p != null && hasMap(p);
                mapData = result;
                mapOutdated = outdated;
                if (Collar.learn(prefs, result.optJSONArray("pets"))) WalkService.redraw();
                // Version trop ancienne : les zones bougent rarement, inutile de tout relire souvent.
                if (outdated) mapAt = System.currentTimeMillis() + 10 * 60_000;
                if (p != null && tab == HOME && before != hasMap(p)) render(true);
                updateMaps();
            });
        });
    }

    private static JSONObject zonesOnly(JSONArray states) throws Exception {
        JSONArray zones = new JSONArray();
        for (int i = 0; i < states.length(); i++) {
            JSONObject s = states.optJSONObject(i), a = s == null ? null : s.optJSONObject("attributes");
            if (a == null || !s.optString("entity_id").startsWith("zone.") || !a.has("latitude")) continue;
            zones.put(new JSONObject().put("name", a.optString("friendly_name")).put("latitude", a.optDouble("latitude"))
                    .put("longitude", a.optDouble("longitude")).put("radius", a.optDouble("radius", 0)).put("home", "zone.home".equals(s.optString("entity_id"))));
        }
        return new JSONObject().put("pets", new JSONArray()).put("zones", zones);
    }

    /** Dernière position connue du collier, ou null. */
    private JSONObject position(Pet p) { return onMap(p, "position"); }

    private JSONObject onMap(Pet p, String what) {
        JSONArray list = mapData == null ? null : mapData.optJSONArray("pets");
        for (int i = 0; list != null && i < list.length(); i++) {
            JSONObject o = list.optJSONObject(i);
            if (o != null && p.id.equals(o.optString("pet_id"))) return o.optJSONObject(what);
        }
        return null;
    }

    /** Son et lumière que Home Assistant sait commander ; vide sans collier relié. */
    private JSONObject collarControls(Pet p) {
        JSONObject c = p.walkActive && p.id.equals(liveTrackPet) && liveTrack != null ? liveTrack.optJSONObject("collar") : null;
        if (c == null) c = onMap(p, "collar");
        return c == null ? new JSONObject() : c;
    }

    private boolean collarOn(Pet p, String what) {
        boolean on = collarControls(p).optBoolean(what, false);
        String key = p.id + "/" + what;
        Boolean wanted = collarWanted.get(key);
        if (wanted == null) return on;
        if (wanted != on && System.currentTimeMillis() < collarUntil.get(key)) return wanted;
        collarWanted.remove(key);
        return on;
    }

    /** Batterie du collier en %, ou -1. */
    private static int battery(JSONObject collar) {
        double level = collar == null || collar.isNull("battery") ? -1 : collar.optDouble("battery", -1);
        return level >= 0 ? (int) Math.round(level) : -1;
    }

    /** Boutons du collier ; le suivi en direct n'est proposé que sur l'écran « Retrouver ». Ne redessine que si quelque chose a changé. */
    private void showCollar(LinearLayout box, Pet p, boolean withLive) {
        if (box == null) return;
        JSONObject c = collarControls(p);
        boolean buzzer = c.has("buzzer"), led = c.has("led"), ringing = buzzer && collarOn(p, "buzzer"), lit = led && collarOn(p, "led");
        boolean live = withLive && c.has("live"), following = live && collarOn(p, "live");
        String shown = p.id + buzzer + led + live + ringing + lit + following;
        if (shown.equals(box.getTag())) return;
        box.setTag(shown);
        box.removeAllViews();
        box.setVisibility(buzzer || led || live ? View.VISIBLE : View.GONE);
        List<View> buttons = new ArrayList<>();
        if (buzzer) buttons.add(k.button(0, ringing ? "🔔 Arrêter" : "🔔 Faire sonner", ringing ? Kit.PRIMARY : Kit.TONAL, () -> setCollar(p, "buzzer", !ringing)));
        if (led) buttons.add(k.button(0, lit ? "💡 Éteindre" : "💡 Lumière", lit ? Kit.PRIMARY : Kit.TONAL, () -> setCollar(p, "led", !lit)));
        if (!buttons.isEmpty()) box.addView(k.row(buttons.toArray(new View[0])), Kit.fill());
        if (live) {
            if (!buttons.isEmpty()) k.space(box, 8);
            box.addView(k.button(0, following ? "📡 Arrêter le suivi en direct" : "📡 Suivi en direct", following ? Kit.PRIMARY : Kit.TONAL,
                    () -> setCollar(p, "live", !following)), Kit.fill());
        }
    }

    /** Flèche et distance vers l'animal, avec les commandes du collier. */
    private void showFinder() {
        Pet p = current();
        if (p == null || finder != null || isFinishing() || isDestroyed()) return;
        askLocation(() -> {
            if (finder != null || isFinishing() || isDestroyed()) return;
            finder = new Finder(k, p.name, () -> {
                finder = null;
                Pet now = current();
                if (now != null && !now.walkActive && collarOn(now, "live")) toast("Le suivi en direct reste allumé : il vide le collier plus vite");
            });
            Location known = p.id.equals(WalkService.petId) ? WalkService.last : knownLocation();
            if (known != null) finder.phone(known);
            finder.show();
            updateMaps();
            ui.removeCallbacks(trackPoll);
            ui.post(trackPoll);
        });
    }

    private void setCollar(Pet p, String what, boolean on) {
        String key = p.id + "/" + what;
        collarWanted.put(key, on);
        if ("buzzer".equals(what)) { Collar.ordered(p.id, on); WalkService.redraw(); }
        collarUntil.put(key, System.currentTimeMillis() + Collar.WAIT_MS);
        updateMaps();
        io.execute(() -> {
            String error = null;
            try {
                http("POST", "/api/services/pet_manager/set_collar", new JSONObject().put("pet_id", p.id).put(what, on));
            } catch (IOException e) {
                // Jamais gardé pour plus tard : le collier sonnerait au mauvais moment.
                error = "Pas de réseau : le collier n'a pas reçu l'ordre";
            } catch (HttpException e) {
                error = e.code >= 500 ? "Tractive n'a pas accepté l'ordre, réessaie" : e.getMessage();
            } catch (Exception e) { error = e.getMessage(); }
            String message = error;
            ui.post(() -> {
                if (isDestroyed()) return;
                if (message != null) {
                    collarWanted.remove(key);
                    if ("buzzer".equals(what)) { Collar.ordered(p.id, !on); WalkService.redraw(); }
                    toast(message);
                } else toast("live".equals(what) ? on ? "Suivi en direct demandé" : "Arrêt du suivi demandé" : "buzzer".equals(what) ? on ? "Son demandé au collier" : "Arrêt du son demandé" : on ? "Lumière demandée au collier" : "Extinction demandée");
                updateMaps();
            });
        });
    }

    private List<RouteMap.Zone> zones() {
        List<RouteMap.Zone> out = new ArrayList<>();
        JSONArray list = mapData == null ? null : mapData.optJSONArray("zones");
        for (int i = 0; list != null && i < list.length(); i++) {
            JSONObject z = list.optJSONObject(i);
            if (z != null) out.add(new RouteMap.Zone(z.optDouble("latitude"), z.optDouble("longitude"), z.optDouble("radius", 0), z.optString("name").trim(), z.optBoolean("home")));
        }
        return out;
    }

    private List<RouteMap.Zone> shownZones() { return prefs.getBoolean("map_zones", true) ? zones() : new ArrayList<>(); }

    private int layer() {
        return !prefs.getBoolean("map_tiles", true) ? RouteMap.NONE : prefs.getBoolean("map_satellite", false) ? RouteMap.SATELLITE : RouteMap.STREETS;
    }

    /** « Dans la zone Maison », ou la zone la plus proche. */
    private String place(JSONObject at) {
        RouteMap.Zone in = null, near = null;
        float gap = Float.MAX_VALUE;
        float[] d = new float[1];
        for (RouteMap.Zone z : zones()) {
            Location.distanceBetween(at.optDouble("latitude"), at.optDouble("longitude"), z.lat, z.lon, d);
            if (d[0] <= z.radius && (in == null || z.radius < in.radius)) in = z;
            if (d[0] - z.radius < gap) { gap = (float) (d[0] - z.radius); near = z; }
        }
        return in != null ? "Dans la zone " + in.name : near == null ? "Position du collier" : "Hors zone, à " + formatDistance(gap) + " de " + near.name;
    }

    /** Dernière position déjà connue d'Android : aucun relevé n'est lancé hors promenade. */
    private Location knownLocation() {
        boolean fine = checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED;
        if (!fine && checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) != PackageManager.PERMISSION_GRANTED) return null;
        LocationManager lm = (LocationManager) getSystemService(LOCATION_SERVICE);
        Location best = null;
        for (String name : lm.getProviders(true)) {
            if (!fine && LocationManager.GPS_PROVIDER.equals(name)) continue;
            Location l;
            try { l = lm.getLastKnownLocation(name); } catch (SecurityException e) { continue; }
            if (l != null && System.currentTimeMillis() - l.getTime() < 15 * 60_000 && (best == null || l.getTime() > best.getTime())) best = l;
        }
        return best;
    }

    private void updateMaps() {
        Pet p = current();
        if (p == null) return;
        boolean walk = p.walkActive;
        JSONObject t = walk && p.id.equals(liveTrackPet) ? liveTrack : null;
        boolean here = p.id.equals(WalkService.petId);
        Location loc = here ? WalkService.last : !walk && mapDialog != null ? knownLocation() : null;
        double[] me = loc == null ? null : new double[]{loc.getLatitude(), loc.getLongitude()};
        // Le téléphone connaît tout le trajet s'il a suivi depuis le départ ; sinon Home Assistant.
        JSONArray track = here && WalkService.complete ? WalkService.trail() : t == null ? null : t.optJSONArray("track");
        JSONObject collar = t == null ? null : t.optJSONObject("pet_position");
        if (collar == null) collar = position(p);
        float around = collar == null || collar.isNull("gps_accuracy") ? 0 : (float) collar.optDouble("gps_accuracy", 0);
        List<RouteMap.Zone> zones = shownZones();
        double[] pet = collar == null ? null : new double[]{collar.optDouble("latitude"), collar.optDouble("longitude")};
        List<RouteMap.Pin> pins = pottyPins(t);
        String u = photoUrl(p);
        int battery = battery(collar);
        if (bigMap != null) bigMap.setBattery(battery);
        showCollar(homeCollar, p, false);
        showCollar(mapCollar, p, false);
        if (mapFind != null) mapFind.setVisibility(pet == null ? View.GONE : View.VISIBLE);
        if (finder != null) {
            finder.collar(pet, around, collar == null ? "" : ago(collar.optString("updated_at")), battery);
            showCollar(finder.controls, p, true);
        }
        for (RouteMap m : new RouteMap[]{smallMap, bigMap}) {
            if (m == null) continue;
            m.frameMe(walk);
            m.setBackgroundLayer(layer());
            m.setZones(zones);
            m.live(track, pins, t == null ? null : t.optJSONArray("pet_track"), me,
                    loc != null && loc.hasAccuracy() ? loc.getAccuracy() : 0, pet, around, emoji(p.species), u.isEmpty() ? null : photos.get(u));
        }
        if (!walk && homePlace != null && collar != null) homePlace.setText(place(collar) + " · " + ago(collar.optString("updated_at")));
        if (mapDialog == null) return;
        if (!walk) {
            mapStatus.setText(collar != null ? place(collar) : mapOutdated ? "Mets à jour Pet Manager (0.13.0) dans Home Assistant" : "Position du collier inconnue");
        } else {
        mapDistance.setText(formatDistance(here && WalkService.complete ? length(track) : p.walkDistanceM));
        mapStatus.setText(me != null ? "Position du téléphone" + (loc.hasAccuracy() ? " à " + Math.round(loc.getAccuracy()) + " m près" : "")
                : here ? "Recherche du GPS…" : WalkService.allowed(this) ? "Trajet suivi par Home Assistant" : "Position du téléphone non autorisée");
        }
        if (pet == null) {
            mapGap.setVisibility(View.GONE);
            return;
        }
        StringBuilder sb = new StringBuilder(emoji(p.species)).append(' ').append(p.name);
        if (me != null) {
            float[] gap = new float[1];
            Location.distanceBetween(me[0], me[1], pet[0], pet[1], gap);
            sb.append(" à ").append(formatDistance(gap[0])).append(walk ? "" : " de toi");
        }
        sb.append(" · collier ").append(ago(collar.optString("updated_at")));
        if (!collar.isNull("battery")) sb.append(" · 🔋 ").append(collar.optString("battery")).append(" %");
        mapGap.setText(sb);
        mapGap.setVisibility(View.VISIBLE);
    }

    private static List<RouteMap.Pin> pottyPins(JSONObject track) {
        List<RouteMap.Pin> pins = new ArrayList<>();
        JSONArray potty = track == null ? null : track.optJSONArray("potty_events");
        for (int i = 0; potty != null && i < potty.length(); i++) {
            JSONObject e = potty.optJSONObject(i);
            if (e != null) pins.add(new RouteMap.Pin(e.optDouble("latitude"), e.optDouble("longitude"), "poop".equals(e.optString("type")) ? "💩" : "💧"));
        }
        return pins;
    }

    private static double length(JSONArray track) {
        double total = 0;
        float[] step = new float[1];
        for (int i = 1; track != null && i < track.length(); i++) {
            JSONArray a = track.optJSONArray(i - 1), b = track.optJSONArray(i);
            Location.distanceBetween(a.optDouble(0), a.optDouble(1), b.optDouble(0), b.optDouble(1), step);
            total += step[0];
        }
        return total;
    }

    /** Carte plein écran : collier et zones ; pendant une promenade, le trajet et ses boutons en plus. */
    private void showLiveMap() {
        Pet p = current();
        if (p == null || mapDialog != null || isFinishing() || isDestroyed()) return;
        mapWalk = p.walkActive;
        Dialog d = new Dialog(this, k.dark ? android.R.style.Theme_Material_NoActionBar : android.R.style.Theme_Material_Light_NoActionBar);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(k.bg);
        bigMap = new RouteMap(k, null, new ArrayList<>(), 0, layer());
        root.addView(bigMap, new FrameLayout.LayoutParams(Kit.FILL, Kit.FILL));

        LinearLayout top = k.horizontal();
        top.setPadding(k.dp(6), k.dp(6), k.dp(16), k.dp(6));
        top.setBackground(k.round(k.surface, 24));
        top.setElevation(k.dp(6));
        top.addView(k.iconButton(R.drawable.ic_expand_more, "Réduire la carte", k.text, d::dismiss));
        LinearLayout who = k.vertical();
        who.setPadding(k.dp(4), 0, k.dp(8), 0);
        who.addView(k.text(p.name, 17, k.text, true));
        mapStatus = k.text("", 12.5f, k.muted, false);
        mapStatus.setSingleLine(true);
        mapStatus.setEllipsize(TextUtils.TruncateAt.END);
        who.addView(mapStatus);
        top.addView(who, Kit.weight());
        LinearLayout figures = k.vertical();
        mapTimer = k.digits(mapWalk ? formatElapsed(p.walkStartedAt) : "", 19, k.accent);
        mapTimer.setGravity(Gravity.END);
        mapDistance = k.digits("", 13.5f, k.text);
        mapDistance.setGravity(Gravity.END);
        figures.addView(mapTimer);
        figures.addView(mapDistance);
        if (mapWalk) top.addView(figures);
        FrameLayout.LayoutParams tp = new FrameLayout.LayoutParams(Kit.FILL, Kit.WRAP, Gravity.TOP);
        tp.setMargins(k.dp(12), k.dp(10), k.dp(12), 0);
        root.addView(top, tp);

        LinearLayout bottom = k.vertical();
        LinearLayout views = k.horizontal();
        views.setGravity(Gravity.END);
        LinearLayout layers = k.horizontal();
        layers.setGravity(Gravity.END);
        TextView[] chip = new TextView[2];
        chip[0] = floating(layerLabel(), () -> {
            prefs.edit().putBoolean("map_tiles", true).putBoolean("map_satellite", layer() != RouteMap.SATELLITE).apply();
            chip[0].setText(layerLabel());
            updateMaps();
        });
        chip[1] = floating(zonesLabel(), () -> {
            prefs.edit().putBoolean("map_zones", !prefs.getBoolean("map_zones", true)).apply();
            chip[1].setText(zonesLabel());
            updateMaps();
        });
        LinearLayout find = k.horizontal();
        find.setGravity(Gravity.END);
        find.setPadding(0, 0, 0, k.dp(8));
        find.addView(floating("🧭 Retrouver", this::showFinder));
        mapFind = find;
        bottom.addView(find, Kit.fill());
        layers.addView(chip[0]);
        layers.addView(chip[1]);
        bottom.addView(layers, Kit.fill());
        k.space(bottom, 8);
        views.addView(floating(mapWalk ? "Tout le trajet" : "Tout voir", () -> bigMap.recenter(true)));
        views.addView(floating("Recentrer", () -> bigMap.recenter(false)));
        bottom.addView(views, Kit.fill());
        k.space(bottom, 10);
        LinearLayout panel = k.vertical();
        panel.setPadding(k.dp(14), k.dp(12), k.dp(14), k.dp(14));
        panel.setBackground(k.round(k.surface, 24));
        panel.setElevation(k.dp(6));
        mapGap = k.text("", 14.5f, k.text, true);
        mapGap.setPadding(k.dp(4), 0, 0, k.dp(10));
        mapGap.setVisibility(View.GONE);
        panel.addView(mapGap);
        mapCollar = k.vertical();
        mapCollar.setPadding(0, 0, 0, k.dp(8));
        mapCollar.setVisibility(View.GONE);
        panel.addView(mapCollar, Kit.fill());
        if (!mapWalk) {
            if (p.hasWalkSensor) panel.addView(k.button(R.drawable.ic_play_arrow, "Démarrer la promenade", Kit.PRIMARY, () -> { d.dismiss(); startWalk(); }), Kit.fill());
        } else panel.addView(k.row(k.button(0, "💧 Pipi", Kit.TONAL, () -> logPotty("pee")),
                k.button(0, "💩 Caca", Kit.TONAL, () -> logPotty("poop")),
                k.button(R.drawable.ic_stop, "Fin", Kit.PRIMARY, () -> { Pet now = current(); if (now != null && now.walkActive) endWalkSheet(now); })), Kit.fill());
        bottom.addView(panel, Kit.fill());
        FrameLayout.LayoutParams bp = new FrameLayout.LayoutParams(Kit.FILL, Kit.WRAP, Gravity.BOTTOM);
        bp.setMargins(k.dp(12), 0, k.dp(12), k.dp(12));
        root.addView(bottom, bp);

        bigMap.fullScreen(k.dp(80), k.dp(132), null);
        // Le panneau grandit avec les boutons du collier : le bas de la carte reste visible.
        RouteMap map = bigMap;
        panel.addOnLayoutChangeListener((v, l, t, r, b, ol, ot, or, ob) -> map.bottomSpace(Math.max(k.dp(132), b - t + k.dp(16))));
        d.setContentView(root);
        Window w = d.getWindow();
        if (w != null) {
            w.setLayout(WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.MATCH_PARENT);
            w.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            k.edgeToEdge(w, root);
        }
        d.setOnDismissListener(x -> { mapDialog = null; bigMap = null; mapCollar = null; mapFind = null; });
        mapDialog = d;
        d.show();
        updateMaps();
        loadLiveTrack();
        loadMap(true);
    }

    private String layerLabel() { return layer() == RouteMap.SATELLITE ? "🗺️ Plan" : "🛰️ Satellite"; }

    private String zonesLabel() { return prefs.getBoolean("map_zones", true) ? "✓ Zones" : "Zones"; }

    private TextView floating(String label, Runnable action) {
        TextView t = k.text(label, 14, k.text, true);
        t.setGravity(Gravity.CENTER);
        t.setMinHeight(k.dp(42));
        t.setPadding(k.dp(16), 0, k.dp(16), 0);
        t.setBackground(k.ripple(k.round(k.surface, 21), 21, k.text));
        t.setElevation(k.dp(4));
        k.tap(t, label, action);
        LinearLayout.LayoutParams lp = Kit.wrap();
        lp.leftMargin = k.dp(8);
        lp.bottomMargin = k.dp(2);
        t.setLayoutParams(lp);
        return t;
    }

    private void endWalkSheet(Pet p) {
        Sheet s = new Sheet(k, "Terminer la promenade ?");
        s.body.addView(k.text(formatElapsed(p.walkStartedAt) + " · " + formatDistance(p.walkDistanceM), 16, k.text, true));
        EditText note = k.field(s.body, "Note (facultatif)", null, Sheet.LONG_TEXT);
        s.footer(k.button(0, "Continuer", Kit.TONAL, s.dialog::dismiss),
                k.button(R.drawable.ic_stop, "Terminer", Kit.PRIMARY, () -> {
                    s.dialog.dismiss();
                    endWalk(p, note.getText().toString().trim());
                }));
        s.show();
    }

    private void logPotty(String type) {
        Pet p = current();
        if (busy || p == null) return;
        if (!p.walkActive) {
            Sheet.confirm(k, "pee".equals(type) ? "Noter un pipi ?" : "Noter un caca ?",
                    "Aucune promenade n'est en cours. Une promenade de " + p.name + " va démarrer, et le besoin y sera noté.",
                    "Démarrer et noter", false,
                    () -> callService(p.id, "start_walk", new JSONObject(), "Promenade démarrée", () -> {
                        walkStarted(p.id);
                        sendPotty(p.id, type);
                    }));
            return;
        }
        sendPotty(p.id, type);
    }

    private void sendPotty(String petId, String type) {
        String label = "pee".equals(type) ? "Pipi enregistré" : "Caca enregistré";
        LocationCallback send = loc -> {
            try {
                JSONObject data = new JSONObject().put("potty_type", type);
                if (loc != null) {
                    data.put("latitude", loc.getLatitude());
                    data.put("longitude", loc.getLongitude());
                    if (loc.hasAccuracy()) data.put("gps_accuracy", Math.round(loc.getAccuracy()));
                    data.put("source", "Téléphone (" + Build.MODEL + ")");
                }
                callService(petId, "log_potty", data, label + (loc != null ? " 📍" : " (sans position du téléphone)"), null);
            } catch (Exception e) { toast(e.getMessage()); }
        };
        // Pendant le suivi, la position est déjà connue : pas d'attente du GPS.
        Location now = petId.equals(WalkService.petId) ? WalkService.last : null;
        if (now != null && System.currentTimeMillis() - now.getTime() < 30_000) send.done(now);
        else withLocation(send);
    }

    /** Détail d'une promenade terminée (ou en cours si record est null), avec son plan. */
    private void walkSheet(Pet p, JSONObject record) {
        Sheet s = new Sheet(k, record == null ? "Promenade en cours" : "Promenade");
        if (record != null) {
            s.body.addView(k.text(dateTime(record.optString("started_at", record.optString("created_at"))), 14.5f, k.muted, false));
            k.space(s.body, 10);
        }
        LinearLayout holder = k.vertical();
        TextView wait = k.text("Chargement du trajet…", 14, k.muted, false);
        wait.setGravity(Gravity.CENTER);
        wait.setBackground(k.round(k.surface2, 18));
        holder.addView(wait, new LinearLayout.LayoutParams(Kit.FILL, k.dp(240)));
        s.body.addView(holder, Kit.fill());
        k.space(s.body, 14);
        if (record != null) {
            s.body.addView(k.row(k.figure(duration(record.optLong("duration_seconds")), "durée", k.text),
                    k.figure(formatDistance(record.optDouble("distance_m", 0)), "distance", k.text),
                    k.figure("💧 " + record.optInt("pee_count") + "  💩 " + record.optInt("poop_count"), "besoins", k.text)), Kit.fill());
            String note = note(record);
            if (!note.isEmpty()) {
                k.space(s.body, 12);
                s.body.addView(k.text(note, 15, k.text, false));
            }
            s.footer(k.button(R.drawable.ic_delete, "Supprimer", Kit.DANGER, () -> { s.dialog.dismiss(); deleteEvent(p, record); }),
                    k.button(R.drawable.ic_edit, "Note", Kit.TONAL, () -> { s.dialog.dismiss(); editSheet(p, record); }));
        }
        s.show();
        String id = record == null ? "active" : record.optString("id");
        io.execute(() -> {
            JSONObject got = null;
            try {
                JSONObject json = new JSONObject(http("POST", "/api/services/pet_manager/get_walk_track?return_response",
                        new JSONObject().put("pet_id", p.id).put("event_id", id)));
                got = json.optJSONObject("service_response");
            } catch (Exception e) { Log.w(TAG, "Trajet indisponible", e); }
            JSONObject track = got;
            ui.post(() -> {
                if (!s.dialog.isShowing()) return;
                if (track == null) { wait.setText("Trajet indisponible pour le moment"); return; }
                List<RouteMap.Pin> pins = pottyPins(track);
                RouteMap map = new RouteMap(k, track.optJSONArray("track"), pins, 240, layer());
                if (map.isEmpty()) { wait.setText("Aucune position GPS pour cette promenade"); return; }
                holder.removeAllViews();
                map.setZones(shownZones());
                holder.addView(map, Kit.fill());
            });
        });
    }

    private void eventSheet(Pet p, JSONObject r) {
        String type = r.optString("type");
        Sheet s = new Sheet(k, r.optString("title").isEmpty() ? typeLabel(type) : r.optString("title"));
        String value = recordValue(r);
        if (!value.isEmpty()) s.body.addView(k.digits(value, 28, k.text));
        s.body.addView(k.text("Noté " + dateTime(r.optString("created_at")), 14, k.muted, false));
        if ("health_event".equals(type)) {
            for (int i = 0; i < CARE_KEYS.length; i++) if (CARE_KEYS[i].equals(r.optString("category"))) line(s, "Type", CARE_LABELS[i]);
            if (!r.optString("due_date").isEmpty()) line(s, "Échéance", day(r.optString("due_date")));
            if (r.optInt("repeat_days") > 0) line(s, "Répétition", "tous les " + r.optInt("repeat_days") + " jours");
            line(s, "État", r.optBoolean("completed") ? "Fait" + (r.optString("completed_at").isEmpty() ? "" : " le " + day(r.optString("completed_at")))
                    : r.optString("due_date").isEmpty() ? "Noté" : "À faire");
        }
        if (!note(r).isEmpty()) {
            k.space(s.body, 12);
            s.body.addView(k.text(note(r), 15, k.text, false));
        }
        s.footer(k.button(R.drawable.ic_delete, "Supprimer", Kit.DANGER, () -> { s.dialog.dismiss(); deleteEvent(p, r); }),
                k.button(R.drawable.ic_edit, "Modifier", Kit.TONAL, () -> { s.dialog.dismiss(); editSheet(p, r); }));
        s.show();
    }

    private void line(Sheet s, String label, String value) {
        LinearLayout l = k.horizontal();
        l.setPadding(0, k.dp(10), 0, 0);
        l.addView(k.text(label, 14.5f, k.muted, false), Kit.weight());
        l.addView(k.text(value, 14.5f, k.text, true));
        s.body.addView(l, Kit.fill());
    }

    private void deleteEvent(Pet p, JSONObject r) {
        Sheet.confirm(k, "Supprimer cette ligne ?", typeLabel(r.optString("type")) + " · " + dateTime(r.optString("created_at"))
                + "\nElle sera effacée du journal dans Home Assistant.", "Supprimer", true, () -> {
            try {
                callService(p.id, "delete_event", new JSONObject().put("event_id", r.optString("id")), "Ligne supprimée", null);
            } catch (Exception e) { toast(e.getMessage()); }
        });
    }

    private void editSheet(Pet p, JSONObject r) {
        String type = r.optString("type");
        boolean care = "health_event".equals(type), amount = "weight".equals(type) || "meal".equals(type) || "water".equals(type);
        Sheet s = new Sheet(k, "Modifier");
        EditText title = care ? k.field(s.body, "Intitulé", r.optString("title"), Sheet.TEXT) : null;
        EditText value = amount ? k.field(s.body, typeLabel(type) + " (" + r.optString("unit") + ")", plain(r.optDouble("value", 0)), Sheet.DECIMAL) : null;
        String[] due = {r.optString("due_date")};
        EditText repeat = null;
        if (care) {
            dateField(s, "Échéance", due, LocalDate.now());
            repeat = k.field(s.body, "Répéter tous les … jours (vide = jamais)", r.optInt("repeat_days") > 0 ? "" + r.optInt("repeat_days") : "", Sheet.NUMBER);
        }
        EditText details = care ? k.field(s.body, "Détails", r.optString("description"), Sheet.LONG_TEXT) : null;
        EditText note = k.field(s.body, "Note", r.optString("note"), Sheet.LONG_TEXT);
        EditText repeatField = repeat;
        s.footer(k.button(0, "Annuler", Kit.TONAL, s.dialog::dismiss), k.button(R.drawable.ic_check, "Enregistrer", Kit.PRIMARY, () -> {
            try {
                JSONObject data = new JSONObject().put("event_id", r.optString("id")).put("note", note.getText().toString().trim());
                if (care) {
                    String t = title.getText().toString().trim();
                    if (t.isEmpty()) { title.setError("Obligatoire"); return; }
                    Integer days = days(repeatField);
                    if (days == null) return;
                    data.put("title", t).put("description", details.getText().toString().trim())
                            .put("due_date", due[0]).put("repeat_days", days.intValue());
                }
                if (amount) {
                    Double v = positive(value);
                    if (v == null) return;
                    data.put("value", v.doubleValue());
                }
                callService(p.id, "edit_event", data, "Modification enregistrée", null);
                s.dialog.dismiss();
            } catch (Exception e) { toast(e.getMessage()); }
        }));
        s.show();
    }

    /** Saisie d'une quantité, avec les dernières valeurs proposées d'un appui. */
    private void numberSheet(Pet p, String title, String unit, String service, String field, String type) {
        Sheet s = new Sheet(k, title + " de " + p.name);
        List<Double> recent = new ArrayList<>();
        for (JSONObject r : records(p)) {
            if (!type.equals(r.optString("type")) || r.optDouble("value", 0) <= 0) continue;
            double v = r.optDouble("value");
            if (!recent.contains(v)) recent.add(v);
            if (recent.size() == 4) break;
        }
        EditText value = k.field(s.body, "Quantité (" + unit + ")", null, Sheet.DECIMAL);
        value.setTextSize(24);
        if (!recent.isEmpty()) {
            String[] labels = new String[recent.size()];
            for (int i = 0; i < labels.length; i++) labels[i] = plain(recent.get(i)) + " " + unit;
            k.space(s.body, 10);
            s.body.addView(k.chips(labels, -1, i -> {
                value.setText(plain(recent.get(i)));
                value.setSelection(value.length());
            }));
        }
        EditText note = k.field(s.body, "Note (facultatif)", null, Sheet.TEXT);
        s.footer(k.button(R.drawable.ic_check, "Enregistrer", Kit.PRIMARY, () -> {
            Double n = positive(value);
            if (n == null) return;
            try {
                callService(p.id, service, new JSONObject().put(field, n.doubleValue()).put("note", note.getText().toString().trim()), title + " enregistré", null);
                s.dialog.dismiss();
            } catch (Exception e) { toast(e.getMessage()); }
        }));
        s.show();
        value.requestFocus();
        if (s.dialog.getWindow() != null) s.dialog.getWindow().setSoftInputMode(
                WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE | WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
    }

    private void careSheet(Pet p) {
        Sheet s = new Sheet(k, "Nouveau soin");
        int[] category = {0};
        s.body.addView(k.liveChips(CARE_LABELS, 0, i -> category[0] = i));
        EditText title = k.field(s.body, "Intitulé (vide = le type choisi)", null, Sheet.TEXT);
        String[] due = {""};
        dateField(s, "Échéance", due, LocalDate.now());
        EditText repeat = k.field(s.body, "Répéter tous les … jours (vide = jamais)", null, Sheet.NUMBER);
        EditText details = k.field(s.body, "Détails (facultatif)", null, Sheet.LONG_TEXT);
        s.footer(k.button(R.drawable.ic_check, "Enregistrer", Kit.PRIMARY, () -> {
            String t = title.getText().toString().trim();
            Integer days = days(repeat);
            if (days == null) return;
            if (days > 0 && due[0].isEmpty()) { toast("Choisis une échéance pour un soin répété"); return; }
            try {
                JSONObject data = new JSONObject().put("category", CARE_KEYS[category[0]])
                        .put("title", t.isEmpty() ? CARE_LABELS[category[0]] : t)
                        .put("description", details.getText().toString().trim());
                if (!due[0].isEmpty()) data.put("due_date", due[0]);
                if (days > 0) data.put("repeat_days", days.intValue());
                callService(p.id, "add_health_event", data, "Soin enregistré", null);
                s.dialog.dismiss();
            } catch (Exception e) { toast(e.getMessage()); }
        }));
        s.show();
    }

    private void profileSheet(Pet p) {
        Sheet s = new Sheet(k, "Profil");
        String[] keys = {"dog", "cat", "other"};
        int[] species = {"dog".equals(p.species) ? 0 : "cat".equals(p.species) ? 1 : 2};
        s.body.addView(k.liveSegmented(new String[]{"Chien", "Chat", "Autre"}, species[0], i -> species[0] = i));
        EditText name = k.field(s.body, "Nom", p.name, Sheet.TEXT);
        EditText breed = k.field(s.body, "Race", p.breed, Sheet.TEXT);
        String[] birth = {p.birthDate};
        dateField(s, "Date de naissance", birth, LocalDate.now().minusYears(2));
        s.footer(k.button(0, "Annuler", Kit.TONAL, s.dialog::dismiss), k.button(R.drawable.ic_check, "Enregistrer", Kit.PRIMARY, () -> {
            String n = name.getText().toString().trim();
            if (n.isEmpty()) { name.setError("Obligatoire"); return; }
            try {
                JSONObject data = new JSONObject().put("name", n).put("species", keys[species[0]]).put("breed", breed.getText().toString().trim());
                if (!birth[0].equals(p.birthDate)) data.put("birth_date", birth[0]);
                callService(p.id, "update_profile", data, "Profil enregistré", null);
                s.dialog.dismiss();
            } catch (Exception e) { toast(e.getMessage()); }
        }));
        s.show();
    }

    /** Champ date : holder[0] reçoit « AAAA-MM-JJ », ou une chaîne vide si on l'efface. */
    private void dateField(Sheet s, String label, String[] holder, LocalDate fallback) {
        TextView l = k.text(label, 13, k.muted, true);
        l.setPadding(k.dp(4), k.dp(12), 0, k.dp(6));
        s.body.addView(l);
        LinearLayout row = k.horizontal();
        row.setMinimumHeight(k.dp(52));
        row.setPadding(k.dp(14), 0, k.dp(4), 0);
        row.setBackground(k.ripple(k.outlined(k.surface2, 15, k.line), 15, k.text));
        TextView t = k.text("", 16, k.text, false);
        ImageView clear = k.iconButton(R.drawable.ic_close, "Effacer la date", k.muted, () -> { });
        Runnable show = () -> {
            LocalDate d = parseDay(holder[0]);
            t.setText(d == null ? "Choisir une date" : d.format(DateTimeFormatter.ofPattern("d MMMM yyyy", FR)));
            t.setTextColor(d == null ? k.muted : k.text);
            clear.setVisibility(d == null ? View.GONE : View.VISIBLE);
        };
        clear.setOnClickListener(v -> { holder[0] = ""; show.run(); });
        row.addView(t, Kit.weight());
        row.addView(clear);
        k.tap(row, label, () -> {
            LocalDate d = parseDay(holder[0]);
            if (d == null) d = fallback;
            new DatePickerDialog(this, (picker, y, m, dd) -> {
                holder[0] = String.format(Locale.ROOT, "%04d-%02d-%02d", y, m + 1, dd);
                show.run();
            }, d.getYear(), d.getMonthValue() - 1, d.getDayOfMonth()).show();
        });
        show.run();
        s.body.addView(row, Kit.fill());
    }

    private static Double positive(EditText e) {
        try {
            double v = Double.parseDouble(e.getText().toString().trim().replace(',', '.'));
            if (v > 0) return v;
        } catch (Exception ignored) { }
        e.setError("Nombre invalide");
        return null;
    }

    /** Nombre de jours saisi : 0 si le champ est vide, null (avec une erreur) s'il est faux. */
    private static Integer days(EditText e) {
        String t = e.getText().toString().trim();
        if (t.isEmpty()) return 0;
        try {
            int v = Integer.parseInt(t);
            if (v >= 1 && v <= 3650) return v;
        } catch (Exception ignored) { }
        e.setError("Entre 1 et 3650 jours");
        return null;
    }

    private void showSettings(boolean firstRun) {
        Sheet s = new Sheet(k, firstRun ? "Bienvenue dans Pet Manager" : "Réglages", !firstRun);
        s.body.addView(k.text("Il faut l'adresse HTTPS de ton Home Assistant et un jeton d'accès longue durée.\n"
                + "Pour le créer : Home Assistant → ton profil → Sécurité → Jetons d'accès longue durée.", 14, k.muted, false));
        EditText urlField = k.field(s.body, "Adresse de Home Assistant", prefs.getString("url", DEFAULT_URL),
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        urlField.setHint("https://home.example.com");
        EditText tokenField = k.field(s.body, "Jeton d'accès longue durée", token(),
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        String[] themes = {"auto", "light", "dark"};
        String before = prefs.getString("theme", "auto");
        int[] theme = {"light".equals(before) ? 1 : "dark".equals(before) ? 2 : 0};
        int[] tiles = {layer() == RouteMap.STREETS ? 0 : layer() == RouteMap.SATELLITE ? 1 : 2};
        int[] away = {0};
        if (!firstRun) {
            s.body.addView(k.section("Apparence", null, null));
            s.body.addView(k.liveSegmented(new String[]{"Automatique", "Clair", "Sombre"}, theme[0], i -> theme[0] = i));
            s.body.addView(k.section("Fond de carte", null, null));
            s.body.addView(k.liveSegmented(new String[]{"Rues", "Satellite", "Aucun"}, tiles[0], i -> tiles[0] = i));
            TextView t = k.text("Les rues viennent d'OpenStreetMap, les photos satellite de l'IGN (France). Ces sites voient donc la zone affichée. « Aucun » ne leur demande rien.", 12.5f, k.muted, false);
            t.setPadding(k.dp(4), k.dp(8), 0, 0);
            s.body.addView(t);
            s.body.addView(k.section("Alerte d'éloignement", null, null));
            String[] labels = new String[WalkService.AWAY.length];
            for (int i = 0; i < labels.length; i++) {
                labels[i] = WalkService.AWAY[i] == 0 ? "Non" : WalkService.AWAY[i] + " m";
                if (WalkService.AWAY[i] == WalkService.away(prefs)) away[0] = i;
            }
            s.body.addView(k.liveSegmented(labels, away[0], i -> away[0] = i));
            TextView far = k.text("Pendant une promenade suivie par ce téléphone, il vibre quand l'animal s'éloigne plus que ça. Il faut une position récente du collier.", 12.5f, k.muted, false);
            far.setPadding(k.dp(4), k.dp(8), 0, 0);
            s.body.addView(far);
            s.body.addView(k.section("Widgets de l'écran d'accueil", null, null));
            for (int i = 0; i < Widgets.NAMES.length; i++) {
                int index = i;
                if (i > 0) k.space(s.body, 8);
                s.body.addView(k.button(R.drawable.ic_add, Widgets.NAMES[i], Kit.TONAL, () -> pinWidget(index)), Kit.fill());
            }
        }
        s.footer(k.button(R.drawable.ic_check, firstRun ? "Se connecter" : "Enregistrer", Kit.PRIMARY, () -> {
            String u = urlField.getText().toString().trim();
            String t = tokenField.getText().toString().trim();
            if (!u.startsWith("https://")) { urlField.setError("Doit commencer par https://"); return; }
            if (t.isEmpty()) { tokenField.setError("Obligatoire"); return; }
            boolean moved = !u.equals(prefs.getString("url", DEFAULT_URL));
            SharedPreferences.Editor e = prefs.edit().putString("url", u).putString("theme", themes[theme[0]])
                    .putBoolean("map_tiles", tiles[0] != 2).putBoolean("map_satellite", tiles[0] == 1).remove(PREF_PET_CACHE);
            if (!firstRun) e.putInt("away_m", WalkService.AWAY[away[0]]);
            if (moved) e.remove(PREF_LAST_DATA).remove("widget_data_enc");
            e.apply();
            saveToken(t);
            s.dialog.dismiss();
            if (!themes[theme[0]].equals(before)) { recreate(); return; }
            lastSignature = "";
            refresh(true);
        }));
        s.show();
    }

    // ------------------------------------------------------------------ localisation

    private interface LocationCallback { void done(Location location); }

    private void withLocation(LocationCallback cb) {
        boolean fine = checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED;
        boolean coarse = checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED;
        if (!fine && !coarse) {
            if (prefs.getBoolean("location_refused", false)) { cb.done(null); return; }
            pendingLocationAction = () -> withLocation(cb);
            requestPermissions(new String[]{Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION}, REQ_LOCATION);
            return;
        }
        LocationManager lm = (LocationManager) getSystemService(LOCATION_SERVICE);
        String provider = fine && lm.isProviderEnabled(LocationManager.GPS_PROVIDER) ? LocationManager.GPS_PROVIDER
                : lm.isProviderEnabled(LocationManager.NETWORK_PROVIDER) ? LocationManager.NETWORK_PROVIDER : null;
        if (provider == null) { toast("Localisation désactivée sur le téléphone"); cb.done(null); return; }

        busy = true;
        setStatus("Localisation…", k.muted);
        AtomicBoolean delivered = new AtomicBoolean(false);
        CancellationSignal cancel = new CancellationSignal();
        LocationListener[] listener = new LocationListener[1];
        Runnable fallback = () -> {
            if (delivered.getAndSet(true)) return;
            cancel.cancel();
            if (listener[0] != null) lm.removeUpdates(listener[0]);
            busy = false;
            cb.done(lastKnown(lm));
        };
        ui.postDelayed(fallback, 10_000);
        try {
            if (Build.VERSION.SDK_INT >= 30) {
                lm.getCurrentLocation(provider, cancel, getMainExecutor(), loc -> {
                    if (delivered.getAndSet(true)) return;
                    ui.removeCallbacks(fallback);
                    busy = false;
                    cb.done(loc != null ? loc : lastKnown(lm));
                });
            } else {
                listener[0] = new LocationListener() {
                    @Override public void onLocationChanged(Location loc) {
                        if (delivered.getAndSet(true)) return;
                        ui.removeCallbacks(fallback);
                        busy = false;
                        cb.done(loc);
                    }
                    @Override public void onStatusChanged(String p, int s, Bundle b) { }
                    @Override public void onProviderEnabled(String p) { }
                    @Override public void onProviderDisabled(String p) { }
                };
                lm.requestSingleUpdate(provider, listener[0], Looper.getMainLooper());
            }
        } catch (SecurityException e) {
            ui.removeCallbacks(fallback);
            delivered.set(true);
            busy = false;
            cb.done(null);
        }
    }

    private Location lastKnown(LocationManager lm) {
        Location best = null;
        try {
            for (String p : lm.getProviders(true)) {
                Location l = lm.getLastKnownLocation(p);
                if (l != null && (best == null || l.getTime() > best.getTime())) best = l;
            }
        } catch (SecurityException ignored) { }
        // Une position de plus de 5 minutes n'est pas celle du besoin.
        if (best != null && System.currentTimeMillis() - best.getTime() > 5 * 60_000) return null;
        return best;
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (code != REQ_LOCATION) return;
        boolean granted = WalkService.allowed(this);
        if (!granted && results.length > 0) prefs.edit().putBoolean("location_refused", true).apply();
        Runnable action = pendingLocationAction;
        pendingLocationAction = null;
        if (action != null) action.run();
    }

    // ------------------------------------------------------------------ photo

    /** Adresse complète de la photo (chemin /local/... de Home Assistant, URL ou data:). */
    private String photoUrl(Pet p) {
        if (p.photo.isEmpty()) return "";
        String u = p.photo.startsWith("/") ? url() + p.photo : p.photo;
        Long v = photoVersion.get(p.id);
        if (v != null && !u.startsWith("data:")) u += (u.contains("?") ? "&" : "?") + "v=" + v;
        return u;
    }

    /** Photo ronde de l'animal, ou son émoji tant qu'elle n'est pas chargée. */
    private View avatar(Pet p, int size) {
        String u = photoUrl(p);
        Bitmap bmp = u.isEmpty() ? null : photos.get(u);
        View v;
        if (bmp != null) {
            ImageView img = new ImageView(this);
            img.setImageBitmap(bmp);
            img.setScaleType(ImageView.ScaleType.CENTER_CROP);
            v = img;
        } else {
            TextView t = k.text(emoji(p.species), size / 2f, k.text, false);
            t.setGravity(Gravity.CENTER);
            v = t;
            if (!u.isEmpty() && !photos.containsKey(u)) loadPhoto(u);
        }
        GradientDrawable circle = new GradientDrawable();
        circle.setShape(GradientDrawable.OVAL);
        circle.setColor(k.surface2);
        v.setBackground(circle);
        v.setLayoutParams(new LinearLayout.LayoutParams(k.dp(size), k.dp(size)));
        v.setContentDescription("Photo de " + p.name);
        return v;
    }

    private void loadPhoto(String u) {
        if (!photosLoading.add(u)) return;
        io.execute(() -> {
            Bitmap bmp = null;
            try {
                byte[] bytes;
                if (u.startsWith("data:")) {
                    bytes = Base64.decode(u.substring(u.indexOf(',') + 1), Base64.DEFAULT);
                } else {
                    HttpURLConnection c = (HttpURLConnection) new URL(u).openConnection();
                    try {
                        c.setConnectTimeout(10_000);
                        c.setReadTimeout(20_000);
                        // Le jeton ne part que vers Home Assistant, jamais vers un autre site.
                        if (u.startsWith(url() + "/")) {
                            c.setInstanceFollowRedirects(false);
                            c.setRequestProperty("Authorization", "Bearer " + token());
                        }
                        if (c.getResponseCode() >= 300) throw new Exception("HTTP " + c.getResponseCode());
                        ByteArrayOutputStream out = new ByteArrayOutputStream();
                        try (InputStream in = c.getInputStream()) {
                            byte[] buf = new byte[8192];
                            int n;
                            while ((n = in.read(buf)) > 0) {
                                out.write(buf, 0, n);
                                if (out.size() > 10_000_000) throw new IOException("Photo trop volumineuse.");
                            }
                        }
                        bytes = out.toByteArray();
                    } finally {
                        c.disconnect();
                    }
                }
                bmp = circle(decodeScaled(bytes, k.dp(100)));
            } catch (Exception ignored) { }
            Bitmap result = bmp;
            ui.post(() -> {
                photosLoading.remove(u);
                photos.put(u, result);
                if (result == null) return;
                render(true);
                updateWidgets();
            });
        });
    }

    /** Découpe la photo en rond, centrée. */
    static Bitmap circle(Bitmap b) {
        if (b == null) return null;
        int size = Math.min(b.getWidth(), b.getHeight());
        Bitmap out = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888);
        BitmapShader shader = new BitmapShader(b, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
        Matrix m = new Matrix();
        m.setTranslate((size - b.getWidth()) / 2f, (size - b.getHeight()) / 2f);
        shader.setLocalMatrix(m);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        p.setShader(shader);
        new Canvas(out).drawCircle(size / 2f, size / 2f, size / 2f, p);
        return out;
    }

    static Bitmap decodeScaled(byte[] bytes, int target) {
        BitmapFactory.Options o = new BitmapFactory.Options();
        o.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(bytes, 0, bytes.length, o);
        int sample = 1;
        while (Math.min(o.outWidth, o.outHeight) / (sample * 2) >= target) sample *= 2;
        BitmapFactory.Options d = new BitmapFactory.Options();
        d.inSampleSize = sample;
        return BitmapFactory.decodeByteArray(bytes, 0, bytes.length, d);
    }

    private void photoMenu(Pet p) {
        if (p.photo.isEmpty()) { pickPhoto(p); return; }
        new Sheet(k, "Photo de " + p.name)
                .option(R.drawable.ic_photo_camera, "Changer la photo", "Elle est aussi mise à jour sur la carte Home Assistant", k.accent, () -> pickPhoto(p))
                .option(R.drawable.ic_delete, "Retirer la photo", null, k.bad, () -> Sheet.confirm(k, "Retirer la photo ?",
                        "La photo de " + p.name + " sera aussi retirée de Home Assistant.", "Retirer", true, () -> sendPhoto(p.id, "")))
                .show();
    }

    private void pickPhoto(Pet p) {
        photoPetId = p.id;
        Intent i = new Intent(Intent.ACTION_GET_CONTENT);
        i.setType("image/*");
        i.addCategory(Intent.CATEGORY_OPENABLE);
        try {
            startActivityForResult(Intent.createChooser(i, "Photo de " + p.name), REQ_PHOTO);
        } catch (Exception e) {
            toast("Aucune application pour choisir une photo.");
        }
    }

    @Override
    protected void onActivityResult(int code, int result, Intent data) {
        super.onActivityResult(code, result, data);
        if (code != REQ_PHOTO || result != RESULT_OK || data == null || data.getData() == null || photoPetId == null) return;
        Uri uri = data.getData();
        String petId = photoPetId;
        setStatus("Préparation de la photo…", k.muted);
        io.execute(() -> {
            try {
                String jpeg = prepareJpeg(uri);
                ui.post(() -> sendPhoto(petId, jpeg));
            } catch (Exception e) {
                ui.post(() -> {
                    setStatus("Photo illisible : " + e.getMessage(), k.bad);
                    toast("Photo illisible");
                });
            }
        });
    }

    /** Photo recadrée à 1024 px maximum, remise droite et compressée en JPEG (moins de 2 Mo). */
    private String prepareJpeg(Uri uri) throws Exception {
        byte[] bytes;
        try (InputStream in = getContentResolver().openInputStream(uri)) {
            if (in == null) throw new Exception("fichier introuvable");
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            bytes = out.toByteArray();
        }
        BitmapFactory.Options o = new BitmapFactory.Options();
        o.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(bytes, 0, bytes.length, o);
        if (o.outWidth <= 0) throw new Exception("format non reconnu");
        int sample = 1;
        while (Math.max(o.outWidth, o.outHeight) / (sample * 2) >= 1024) sample *= 2;
        BitmapFactory.Options d = new BitmapFactory.Options();
        d.inSampleSize = sample;
        Bitmap bmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.length, d);
        if (bmp == null) throw new Exception("format non reconnu");

        Matrix m = new Matrix();
        float scale = Math.min(1f, 1024f / Math.max(bmp.getWidth(), bmp.getHeight()));
        m.postScale(scale, scale);
        try (InputStream in = new java.io.ByteArrayInputStream(bytes)) {
            int orientation = new ExifInterface(in).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL);
            if (orientation == ExifInterface.ORIENTATION_ROTATE_90) m.postRotate(90);
            else if (orientation == ExifInterface.ORIENTATION_ROTATE_180) m.postRotate(180);
            else if (orientation == ExifInterface.ORIENTATION_ROTATE_270) m.postRotate(270);
        } catch (Exception ignored) { }
        Bitmap ready = Bitmap.createBitmap(bmp, 0, 0, bmp.getWidth(), bmp.getHeight(), m, true);

        ByteArrayOutputStream jpeg = new ByteArrayOutputStream();
        int quality = 85;
        do {
            jpeg.reset();
            ready.compress(Bitmap.CompressFormat.JPEG, quality, jpeg);
            quality -= 15;
        } while (jpeg.size() > 1_800_000 && quality >= 40);
        return "data:image/jpeg;base64," + Base64.encodeToString(jpeg.toByteArray(), Base64.NO_WRAP);
    }

    private void sendPhoto(String petId, String photo) {
        busy = true;
        setStatus("Envoi de la photo…", k.muted);
        io.execute(() -> {
            try {
                http("POST", "/api/services/pet_manager/update_profile",
                        new JSONObject().put("pet_id", petId).put("photo", photo));
                ui.post(() -> {
                    busy = false;
                    // Même adresse /local/... après le changement : on force le rechargement.
                    photoVersion.put(petId, System.currentTimeMillis());
                    toast(photo.isEmpty() ? "Photo retirée" : "Photo enregistrée");
                    refresh(false, true);
                });
            } catch (Exception e) {
                ui.post(() -> {
                    busy = false;
                    if (isDestroyed()) return;
                    setStatus(e.getMessage(), k.bad);
                    toast(e.getMessage());
                });
            }
        });
    }

    // ------------------------------------------------------------------ lecture du journal

    /** Lignes du journal, de la plus récente à la plus ancienne. */
    static List<JSONObject> records(Pet p) {
        List<JSONObject> list = new ArrayList<>();
        for (int i = 0; i < p.records.length(); i++) {
            JSONObject r = p.records.optJSONObject(i);
            if (r != null) list.add(r);
        }
        Collections.sort(list, (x, y) -> y.optString("created_at").compareTo(x.optString("created_at")));
        return list;
    }

    static List<JSONObject> pendingCare(Pet p) {
        List<JSONObject> care = new ArrayList<>();
        for (JSONObject r : records(p)) {
            if ("health_event".equals(r.optString("type")) && !r.optString("due_date").isEmpty() && !r.optBoolean("completed")) care.add(r);
        }
        Collections.sort(care, (x, y) -> x.optString("due_date").compareTo(y.optString("due_date")));
        return care;
    }

    private static boolean isLate(JSONObject r) {
        LocalDate d = parseDay(r.optString("due_date"));
        return d != null && d.isBefore(LocalDate.now());
    }

    private static JSONObject lastWalkRecord(Pet p) {
        for (JSONObject r : records(p)) if ("walk".equals(r.optString("type"))) return r;
        return null;
    }

    static String lastWalk(Pet p) {
        JSONObject r = lastWalkRecord(p);
        return r == null ? null : r.optString("created_at");
    }

    static String lastPotty(Pet p, String type) {
        String best = null;
        List<JSONArray> lists = new ArrayList<>();
        lists.add(p.walkEvents);
        for (JSONObject r : records(p)) if (r.optJSONArray("events") != null) lists.add(r.optJSONArray("events"));
        for (JSONArray events : lists) {
            for (int i = 0; i < events.length(); i++) {
                JSONObject e = events.optJSONObject(i);
                if (e == null || !type.equals(e.optString("type"))) continue;
                String at = e.optString("created_at");
                if (best == null || at.compareTo(best) > 0) best = at;
            }
        }
        return best;
    }

    private static String note(JSONObject r) {
        String note = r.optString("note", "");
        return note.isEmpty() ? r.optString("description", "") : note;
    }

    private String recordValue(JSONObject r) {
        String type = r.optString("type");
        if ("walk".equals(type)) {
            StringBuilder sb = new StringBuilder(duration(r.optLong("duration_seconds")));
            double distM = r.optDouble("distance_m", 0);
            if (distM > 0) sb.append(" · ").append(formatDistance(distM));
            if (r.optInt("pee_count") > 0) sb.append(" · 💧 ").append(r.optInt("pee_count"));
            if (r.optInt("poop_count") > 0) sb.append(" · 💩 ").append(r.optInt("poop_count"));
            return sb.toString();
        }
        if ("weight".equals(type)) return kilos(r.optDouble("value", 0));
        if (r.has("value") && !r.isNull("value")) return number(r.optDouble("value")) + " " + r.optString("unit", "");
        return "";
    }

    // ------------------------------------------------------------------ formats

    static String kilos(double v) { return String.format(FR, v == Math.rint(v * 10) / 10 ? "%.1f kg" : "%.2f kg", v); }

    /** Nombre à remettre dans un champ de saisie. */
    private static String plain(double v) {
        return v == Math.rint(v) ? String.valueOf((long) v) : String.valueOf(Math.round(v * 100) / 100.0);
    }

    private static String day(String value) {
        LocalDate d = value.length() > 10 ? localDate(value) : parseDay(value);
        return d == null ? "—" : d.format(DateTimeFormatter.ofPattern(d.getYear() == LocalDate.now().getYear() ? "d MMM" : "d MMM yyyy", FR));
    }

    private static String dayTitle(LocalDate d) {
        if (d == null) return "Date inconnue";
        LocalDate now = LocalDate.now();
        if (d.equals(now)) return "Aujourd'hui";
        if (d.equals(now.minusDays(1))) return "Hier";
        String s = d.format(DateTimeFormatter.ofPattern(d.getYear() == now.getYear() ? "EEEE d MMMM" : "EEEE d MMMM yyyy", FR));
        return s.substring(0, 1).toUpperCase(FR) + s.substring(1);
    }

    private static String ago(String value) {
        OffsetDateTime t = parseDateTime(value);
        if (t == null) return "—";
        long m = Math.max(0, Duration.between(t.toInstant(), java.time.Instant.now()).toMinutes());
        if (m < 1) return "à l'instant";
        if (m < 60) return "il y a " + m + " min";
        if (m < 24 * 60) return "il y a " + m / 60 + " h";
        return "il y a " + m / (24 * 60) + " j";
    }

    private static String age(String birth) {
        LocalDate d = birth == null || birth.isEmpty() ? null : parseDay(birth);
        if (d == null || d.isAfter(LocalDate.now())) return "";
        Period p = Period.between(d, LocalDate.now());
        if (p.getYears() >= 2) return p.getYears() + " ans";
        int months = p.getYears() * 12 + p.getMonths();
        return months >= 1 ? months + " mois" : ChronoUnit.DAYS.between(d, LocalDate.now()) + " jours";
    }

    private static OffsetDateTime parseDateTime(String value) {
        try { return OffsetDateTime.parse(value); } catch (Exception e) { return null; }
    }

    private static LocalDate parseDay(String value) {
        try { return LocalDate.parse(value.length() > 10 ? value.substring(0, 10) : value); } catch (Exception e) { return null; }
    }

    private static LocalDate localDate(String value) {
        OffsetDateTime t = parseDateTime(value);
        return t == null ? null : t.atZoneSameInstant(ZoneId.systemDefault()).toLocalDate();
    }

    private static String dateTime(String value) {
        OffsetDateTime t = parseDateTime(value);
        if (t == null) return value;
        return t.atZoneSameInstant(ZoneId.systemDefault()).format(DateTimeFormatter.ofPattern("EEE d MMM · HH:mm", FR));
    }

    private static String time(String value) {
        OffsetDateTime t = parseDateTime(value);
        return t == null ? "—" : t.atZoneSameInstant(ZoneId.systemDefault()).format(DateTimeFormatter.ofPattern("HH:mm", FR));
    }

    private static String formatElapsed(String startedAt) {
        OffsetDateTime t = parseDateTime(startedAt);
        if (t == null) return "—";
        long s = Math.max(0, Duration.between(t.toInstant(), java.time.Instant.now()).getSeconds());
        return s >= 3600 ? String.format(Locale.ROOT, "%d:%02d:%02d", s / 3600, (s % 3600) / 60, s % 60)
                : String.format(Locale.ROOT, "%02d:%02d", s / 60, s % 60);
    }

    static String formatDistance(double meters) {
        if (meters >= 1000.0) {
            return String.format(FR, "%.2f km", meters / 1000.0);
        }
        return Math.round(meters) + " m";
    }

    private static String duration(long seconds) {
        if (seconds < 60) return seconds > 0 ? seconds + " s" : "< 1 min";
        long m = Math.round(seconds / 60.0);
        return m < 60 ? m + " min" : (m / 60) + " h " + String.format(Locale.ROOT, "%02d", m % 60);
    }

    private static String number(double v) {
        return v == Math.rint(v) ? String.valueOf((long) v) : String.format(FR, "%.1f", v);
    }

    private static String typeLabel(String type) {
        switch (type) {
            case "weight": return "Poids";
            case "meal": return "Repas";
            case "water": return "Eau";
            case "health_event": return "Soin";
            case "walk": return "Promenade";
            case "pee": return "Pipi";
            case "poop": return "Caca";
            default: return "Événement";
        }
    }

    private static int typeIcon(String type) {
        switch (type) {
            case "weight": return R.drawable.ic_monitor_weight;
            case "meal": return R.drawable.ic_restaurant;
            case "water": return R.drawable.ic_water_drop;
            case "health_event": return R.drawable.ic_medical_services;
            case "walk": return R.drawable.ic_directions_walk;
            default: return R.drawable.ic_pets;
        }
    }

    private int typeColor(String type) {
        switch (type) {
            case "meal": return k.warn;
            case "water": return k.good;
            case "health_event": return k.bad;
            default: return k.accent;
        }
    }

    static String emoji(String species) {
        return "cat".equals(species) ? "🐱" : "dog".equals(species) ? "🐶" : "🐾";
    }

    private static String speciesLabel(String species) {
        return "cat".equals(species) ? "Chat" : "dog".equals(species) ? "Chien" : "Animal";
    }

    // ------------------------------------------------------------------ messages

    private static String waiting(int n) { return n > 1 ? " actions en attente" : " action en attente"; }

    private void space(int height) { k.space(content, height); }

    private void setStatus(String message, int color) {
        statusLine.setText(message);
        statusLine.setTextColor(color);
        statusLine.setVisibility(TextUtils.isEmpty(message) ? View.GONE : View.VISIBLE);
    }

    /** Peut être appelé depuis n'importe quel fil. */
    private void toast(String message) {
        ui.post(() -> { if (!isDestroyed()) Toast.makeText(this, message, Toast.LENGTH_SHORT).show(); });
    }
}
