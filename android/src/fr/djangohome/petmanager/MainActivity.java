package fr.djangohome.petmanager;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.DatePickerDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Matrix;
import android.graphics.Typeface;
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
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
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
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/**
 * Pet Manager pour Android : pilote l'intégration Home Assistant « pet_manager »
 * (promenades, distance, besoins géolocalisés avec le GPS du téléphone, poids, repas,
 * eau, soins récurrents et file d'attente hors ligne).
 */
public class MainActivity extends Activity {

    private static final String TAG = "PetManager";

    // Palette sombre proche de Home Assistant
    private static final int BG = Color.parseColor("#0B0F14");
    private static final int CARD = Color.parseColor("#161B22");
    private static final int CARD_2 = Color.parseColor("#1F2630");
    private static final int TEXT = Color.parseColor("#E6EDF3");
    private static final int MUTED = Color.parseColor("#8B949E");
    private static final int PRIMARY = Color.parseColor("#6EA8FE");
    private static final int ON_PRIMARY = Color.parseColor("#0B0F14");
    private static final int WARNING = Color.parseColor("#E6A23C");
    private static final int ERROR = Color.parseColor("#EF5350");
    private static final int SUCCESS = Color.parseColor("#4CAF50");

    private static final String DEFAULT_URL = "";
    private static final String KEY_ALIAS = "pet_manager_token_v1";
    private static final String PREF_TOKEN_LEGACY = "token";
    private static final String PREF_TOKEN_ENC = "token_enc";
    private static final String PREF_PET_CACHE = "cached_pet_entities";
    private static final String PREF_OFFLINE_QUEUE = "offline_queue";

    private static final int REQ_LOCATION = 42;
    private static final int REQ_PHOTO = 43;
    private static final long REFRESH_MS = 20_000;
    private static final Locale FR = Locale.FRANCE;

    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final Object queueLock = new Object();

    private SharedPreferences prefs;
    private LinearLayout content;
    private TextView statusLine;
    private TextView walkTimer;
    private final List<Pet> pets = new ArrayList<>();
    private String lastSignature = "";
    private boolean busy = false;
    private boolean resumed = false;
    private Runnable pendingLocationAction;
    // Photos des animaux : URL -> image déjà chargée (null = échec, on n'insiste pas).
    private final Map<String, Bitmap> photos = new HashMap<>();
    private final Set<String> photosLoading = new HashSet<>();
    private final Map<String, Long> photoVersion = new HashMap<>();
    private String photoPetId;

    static class Pet {
        String id, name, species, breed, photo = "";
        String profileEntityId, walkEntityId;
        JSONArray records = new JSONArray();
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
        super.onCreate(state);
        prefs = getSharedPreferences("pet_manager", MODE_PRIVATE);
        getWindow().setStatusBarColor(BG);
        getWindow().setNavigationBarColor(BG);

        FrameLayout frame = new FrameLayout(this);
        frame.setBackgroundColor(BG);
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        LinearLayout page = vertical();
        page.setPadding(dp(16), dp(20), dp(16), dp(32));
        scroll.addView(page);
        frame.addView(scroll);
        setContentView(frame);

        // En-tête
        LinearLayout header = horizontal();
        header.setGravity(Gravity.CENTER_VERTICAL);
        TextView title = text("🐾 Pet Manager", 22, TEXT, true);
        header.addView(title, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        header.addView(iconButton("⟳", v -> refresh(true)));
        header.addView(iconButton("⚙", v -> showSettings(false)));
        page.addView(header);

        statusLine = text("", 13, MUTED, false);
        statusLine.setPadding(0, dp(6), 0, dp(6));
        page.addView(statusLine);

        content = vertical();
        page.addView(content);

        if (url().isEmpty() || token().isEmpty()) {
            showSettings(true);
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        resumed = true;
        if (!url().isEmpty() && !token().isEmpty()) refresh(false);
        ui.postDelayed(autoRefresh, REFRESH_MS);
        ui.post(ticker);
    }

    @Override
    protected void onPause() {
        super.onPause();
        resumed = false;
        ui.removeCallbacks(autoRefresh);
        ui.removeCallbacks(ticker);
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        io.shutdownNow();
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
            ui.postDelayed(this, 1000);
        }
    };

    // ------------------------------------------------------------------ sécurité (Keystore AES/GCM)

    private SecretKey getOrCreateSecretKey() throws Exception {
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

    private String encryptToken(String plain) throws Exception {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, getOrCreateSecretKey());
        byte[] iv = cipher.getIV();
        byte[] encrypted = cipher.doFinal(plain.getBytes(StandardCharsets.UTF_8));
        return Base64.encodeToString(iv, Base64.NO_WRAP)
                + ":"
                + Base64.encodeToString(encrypted, Base64.NO_WRAP);
    }

    private String decryptToken(String encoded) throws Exception {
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

    // ------------------------------------------------------------------ réseau ciblé

    private String http(String method, String path, JSONObject body) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url() + path).openConnection();
        c.setRequestMethod(method);
        c.setConnectTimeout(10_000);
        c.setReadTimeout(20_000);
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
            if (code >= 400) {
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
        byte[] buf = new byte[8192];
        int n;
        while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
        in.close();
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
            p.records = fetchEvents(p.id);
        }
        return result;
    }

    private List<Pet> fetchPetsTargeted(List<Pet> index) throws Exception {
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
            p.records = fetchEvents(p.id);
            result.add(p);
        }
        Collections.sort(result, (x, y) -> x.name.compareToIgnoreCase(y.name));
        return result;
    }

    private JSONArray fetchEvents(String petId) throws Exception {
        JSONObject req = new JSONObject()
                .put("pet_id", petId)
                .put("limit", 100);
        String raw = http("POST", "/api/services/pet_manager/get_events?return_response", req);
        JSONObject json = new JSONObject(raw);
        JSONObject resp = json.optJSONObject("service_response");
        if (resp != null && resp.optJSONArray("events") != null) {
            return resp.optJSONArray("events");
        }
        JSONArray direct = json.optJSONArray("events");
        return direct != null ? direct : new JSONArray();
    }

    private static void applyProfileState(Pet p, JSONObject stateObj) {
        JSONObject a = stateObj.optJSONObject("attributes");
        p.name = stateObj.optString("state", p.id);
        if (p.name.isEmpty() || "unknown".equals(p.name)) p.name = p.id;
        if (a != null) {
            p.species = a.optString("species", "");
            p.breed = a.isNull("breed") ? "" : a.optString("breed", "");
            p.photo = a.isNull("photo") ? "" : a.optString("photo", "").trim();
        } else {
            p.species = "";
            p.breed = "";
            p.photo = "";
        }
    }

    private static void applyWalkState(Pet p, JSONObject stateObj) {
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

    private void refresh(boolean manual) {
        if (url().isEmpty() || token().isEmpty()) return;
        if (manual) setStatus("Actualisation…", MUTED);
        io.execute(() -> {
            int flushed = flushOfflineQueueLocked();
            try {
                List<Pet> cached = loadCachedPetIndex();
                List<Pet> found = (manual || cached.isEmpty())
                        ? discoverPets()
                        : fetchPetsTargeted(cached);
                ui.post(() -> {
                    pets.clear();
                    pets.addAll(found);
                    if (flushed > 0) {
                        toast(flushed + " action(s) hors ligne synchronisée(s)");
                    }
                    if (pets.isEmpty()) {
                        setStatus("Aucun animal Pet Manager trouvé dans Home Assistant.", WARNING);
                    } else {
                        String qSuffix = queueSize() > 0 ? " · ⏳ " + queueSize() + " en attente" : "";
                        setStatus("À jour · " + ZonedDateTime.now().format(DateTimeFormatter.ofPattern("HH:mm:ss")) + qSuffix, MUTED);
                    }
                    render(manual || flushed > 0);
                });
            } catch (Exception e) {
                ui.post(() -> {
                    setStatus("Connexion impossible : " + e.getMessage(), ERROR);
                    render(true);
                });
            }
        });
    }

    private void callService(String service, JSONObject data, String success) {
        Pet p = current();
        if (p == null) return;
        busy = true;
        setStatus("Envoi…", MUTED);
        io.execute(() -> {
            try {
                data.put("pet_id", p.id);
                http("POST", "/api/services/pet_manager/" + service, data);
                ui.post(() -> {
                    busy = false;
                    toast(success);
                    refresh(false);
                });
            } catch (IOException networkErr) {
                if (isQueueableWalkAction(service)) {
                    int total = enqueueOfflineAction(service, data, success);
                    ui.post(() -> {
                        busy = false;
                        setStatus("Hors ligne · " + total + " action(s) en file d'attente", WARNING);
                        toast("Hors ligne : action mise en file d'attente (" + total + ")");
                        render(true);
                    });
                } else {
                    ui.post(() -> {
                        busy = false;
                        setStatus("Réseau indisponible : " + networkErr.getMessage(), ERROR);
                        toast("Réseau indisponible");
                        render(true);
                    });
                }
            } catch (Exception e) {
                ui.post(() -> {
                    busy = false;
                    setStatus(e.getMessage(), ERROR);
                    toast(e.getMessage());
                    render(true);
                });
            }
        });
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
        sb.append('#').append(queueSize());
        for (Pet p : pets) {
            sb.append('|').append(p.id).append(p.name).append(p.photo).append(p.walkActive).append(p.walkStartedAt)
              .append(Math.round(p.walkDistanceM))
              .append(p.walkEvents.length()).append(p.records.toString().hashCode());
        }
        sb.append(photoVersion);
        sb.append(LocalDate.now());
        return sb.toString();
    }

    private void render(boolean force) {
        String sig = signature();
        if (!force && sig.equals(lastSignature)) return;
        lastSignature = sig;
        content.removeAllViews();
        walkTimer = null;

        int pendingOffline = queueSize();
        if (pendingOffline > 0) {
            LinearLayout banner = card();
            banner.setBackground(round(CARD_2, 14));
            LinearLayout row = horizontal();
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.addView(
                    text("⏳ " + pendingOffline + " action(s) en attente de réseau", 13, WARNING, true),
                    new LinearLayout.LayoutParams(0, -2, 1));
            Button retry = smallActionButton("↻ Envoyer", v -> refresh(false));
            row.addView(retry);
            banner.addView(row);
            content.addView(banner);
            space(10);
        }

        Pet p = current();
        if (p == null) return;

        // Choix de l'animal
        if (pets.size() > 1) {
            HorizontalScrollView hs = new HorizontalScrollView(this);
            hs.setHorizontalScrollBarEnabled(false);
            LinearLayout row = horizontal();
            for (Pet other : pets) {
                boolean sel = other.id.equals(p.id);
                Button b = pill(emoji(other.species) + " " + other.name, sel);
                b.setOnClickListener(v -> {
                    prefs.edit().putString("pet", other.id).apply();
                    render(true);
                });
                LinearLayout.LayoutParams lp = wrap();
                lp.rightMargin = dp(8);
                row.addView(b, lp);
            }
            hs.addView(row);
            content.addView(hs);
            space(10);
        }

        // Profil
        LinearLayout hero = card();
        LinearLayout heroRow = horizontal();
        heroRow.setGravity(Gravity.CENTER_VERTICAL);
        View avatar = avatar(p, 72);
        avatar.setOnClickListener(v -> photoMenu(p));
        heroRow.addView(avatar);
        LinearLayout heroText = vertical();
        heroText.setPadding(dp(14), 0, 0, 0);
        heroText.addView(text(p.name, 24, TEXT, true));
        String sub = speciesLabel(p.species) + (p.breed.isEmpty() ? "" : " · " + p.breed);
        heroText.addView(text(sub, 14, MUTED, false));
        heroRow.addView(heroText, new LinearLayout.LayoutParams(0, -2, 1));
        hero.addView(heroRow);
        content.addView(hero);
        space(10);

        // Statistiques du jour
        LocalDate today = LocalDate.now();
        int meals = 0, walks = 0;
        String weight = "—";
        String latestWeightAt = "";
        List<JSONObject> care = new ArrayList<>();
        for (int i = 0; i < p.records.length(); i++) {
            JSONObject r = p.records.optJSONObject(i);
            if (r == null) continue;
            String type = r.optString("type");
            LocalDate d = localDate(r.optString("created_at"));
            if ("meal".equals(type) && today.equals(d)) meals++;
            if ("walk".equals(type) && today.equals(d)) walks++;
            if ("weight".equals(type) && r.has("value") && r.optString("created_at").compareTo(latestWeightAt) >= 0) {
                latestWeightAt = r.optString("created_at");
                weight = number(r.optDouble("value"));
            }
            if ("health_event".equals(type) && !r.optString("due_date").isEmpty() && !r.optBoolean("completed")) {
                care.add(r);
            }
        }
        Collections.sort(care, (x, y) -> x.optString("due_date").compareTo(y.optString("due_date")));
        LinearLayout stats1 = horizontal();
        stats1.addView(stat(weight, "Poids (kg)"), weight());
        stats1.addView(gap());
        stats1.addView(stat(String.valueOf(meals), "Repas aujourd'hui"), weight());
        LinearLayout stats2 = horizontal();
        stats2.addView(stat(String.valueOf(walks), "Promenades aujourd'hui"), weight());
        stats2.addView(gap());
        stats2.addView(stat(String.valueOf(care.size()), "Soins à suivre"), weight());
        content.addView(stats1);
        space(8);
        content.addView(stats2);
        space(14);

        // Promenade
        LinearLayout walk = card();
        LinearLayout walkHead = horizontal();
        walkHead.setGravity(Gravity.CENTER_VERTICAL);
        walkHead.addView(text("🐕 Promenade", 17, TEXT, true), new LinearLayout.LayoutParams(0, -2, 1));
        TextView badge = text(p.walkActive ? "En cours" : "À l'arrêt", 12, p.walkActive ? ON_PRIMARY : TEXT, true);
        badge.setPadding(dp(10), dp(4), dp(10), dp(4));
        badge.setBackground(round(p.walkActive ? WARNING : CARD_2, 20));
        walkHead.addView(badge);
        walk.addView(walkHead);
        space(walk, 8);

        if (!p.hasWalkSensor) {
            walk.addView(text("Mets à jour l'intégration Pet Manager (0.8.0 ou plus) pour piloter les promenades depuis l'appli.", 13, WARNING, false));
        } else if (p.walkActive) {
            int pee = 0, poop = 0, gps = 0;
            for (int i = 0; i < p.walkEvents.length(); i++) {
                JSONObject e = p.walkEvents.optJSONObject(i);
                if (e == null) continue;
                if ("pee".equals(e.optString("type"))) pee++;
                if ("poop".equals(e.optString("type"))) poop++;
                if (e.has("latitude")) gps++;
            }
            walkTimer = text(formatElapsed(p.walkStartedAt), 40, TEXT, true);
            walkTimer.setGravity(Gravity.CENTER);
            walk.addView(walkTimer, matchWrap());
            String distStr = p.walkDistanceM > 0 ? "   ·   📏 " + formatDistance(p.walkDistanceM) : "";
            TextView info = text(
                    "Départ " + time(p.walkStartedAt) + distStr + "   ·   💦 " + pee + "   ·   💩 " + poop
                            + (gps > 0 ? "   ·   📍 " + gps : ""),
                    14, MUTED, false);
            info.setGravity(Gravity.CENTER);
            walk.addView(info, matchWrap());
            space(walk, 12);
            LinearLayout potty = horizontal();
            Button peeBtn = bigButton("💦  Pipi", false);
            peeBtn.setOnClickListener(v -> logPotty("pee"));
            Button poopBtn = bigButton("💩  Caca", false);
            poopBtn.setOnClickListener(v -> logPotty("poop"));
            potty.addView(peeBtn, weight());
            potty.addView(gap());
            potty.addView(poopBtn, weight());
            walk.addView(potty);
            space(walk, 10);
            Button end = bigButton("■  Terminer la promenade", true);
            end.setOnClickListener(v -> new AlertDialog.Builder(this)
                    .setTitle("Terminer la promenade ?")
                    .setPositiveButton("Terminer", (d, w) -> callService("end_walk", new JSONObject(), "Promenade terminée"))
                    .setNegativeButton("Annuler", null)
                    .show());
            walk.addView(end, matchWrap());
        } else {
            walk.addView(text("Aucune promenade en cours.", 14, MUTED, false));
            space(walk, 12);
            Button start = bigButton("▶  Démarrer la promenade", true);
            start.setOnClickListener(v -> callService("start_walk", new JSONObject(), "Promenade démarrée"));
            walk.addView(start, matchWrap());
        }
        content.addView(walk);
        space(14);

        // Actions rapides
        content.addView(sectionTitle("Actions rapides"));
        LinearLayout actions = horizontal();
        actions.addView(action("⚖️", "Poids", v -> numberDialog("Poids", "kg", "log_weight", "weight_kg", true)), weight());
        actions.addView(gap());
        actions.addView(action("🍽️", "Repas", v -> numberDialog("Repas", "g", "log_meal", "amount_g", false)), weight());
        actions.addView(gap());
        actions.addView(action("💧", "Eau", v -> numberDialog("Eau", "ml", "log_water", "amount_ml", false)), weight());
        actions.addView(gap());
        actions.addView(action("🩺", "Soin", v -> careDialog()), weight());
        content.addView(actions);
        space(14);

        // Soins (avec bouton « ✓ Fait » et badge récurrence)
        content.addView(sectionTitle("🩺 Santé et rappels"));
        LinearLayout careCard = card();
        if (care.isEmpty()) {
            careCard.addView(text("✓ Aucun rappel de soin à venir", 14, SUCCESS, false));
        } else {
            for (int i = 0; i < Math.min(5, care.size()); i++) {
                JSONObject r = care.get(i);
                LocalDate due = parseDay(r.optString("due_date"));
                boolean late = due != null && due.isBefore(today);
                int repeatDays = r.optInt("repeat_days", 0);
                LinearLayout row = horizontal();
                row.setGravity(Gravity.CENTER_VERTICAL);
                row.setPadding(0, dp(6), 0, dp(6));

                LinearLayout infoCol = vertical();
                String careTitle = (late ? "⚠ " : "") + r.optString("title", "Soin")
                        + (repeatDays > 0 ? "  🔁 " + repeatDays + " j" : "");
                infoCol.addView(text(careTitle, 14, late ? ERROR : TEXT, late));
                infoCol.addView(text(
                        due == null ? r.optString("due_date") : due.format(DateTimeFormatter.ofPattern("d MMM yyyy", FR)),
                        12, late ? ERROR : MUTED, false));
                row.addView(infoCol, new LinearLayout.LayoutParams(0, -2, 1));

                final String eventId = r.optString("id");
                Button doneBtn = smallActionButton("✓ Fait", v -> {
                    try {
                        callService("complete_care", new JSONObject().put("event_id", eventId), "Soin marqué comme fait");
                    } catch (Exception e) {
                        toast(e.getMessage());
                    }
                });
                row.addView(doneBtn);
                careCard.addView(row);
            }
        }
        content.addView(careCard);
        space(14);

        // Journal
        content.addView(sectionTitle("Journal d'activité"));
        LinearLayout journal = card();
        List<JSONObject> sorted = new ArrayList<>();
        for (int i = 0; i < p.records.length(); i++) {
            JSONObject r = p.records.optJSONObject(i);
            if (r != null) sorted.add(r);
        }
        Collections.sort(sorted, (x, y) -> y.optString("created_at").compareTo(x.optString("created_at")));
        if (sorted.isEmpty()) journal.addView(text("Aucune activité enregistrée.", 14, MUTED, false));
        for (int i = 0; i < Math.min(25, sorted.size()); i++) journal.addView(journalRow(sorted.get(i), i > 0));
        if (!sorted.isEmpty()) {
            space(journal, 6);
            journal.addView(text("Appui long sur une ligne pour la supprimer.", 11, MUTED, false));
        }
        content.addView(journal);
    }

    private View journalRow(JSONObject r, boolean divider) {
        LinearLayout row = horizontal();
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(0, dp(9), 0, dp(9));
        String type = r.optString("type");
        TextView icon = text(typeIcon(type), 20, TEXT, false);
        icon.setGravity(Gravity.CENTER);
        icon.setBackground(round(CARD_2, 10));
        row.addView(icon, new LinearLayout.LayoutParams(dp(38), dp(38)));
        LinearLayout main = vertical();
        main.setPadding(dp(12), 0, 0, 0);
        String label = r.optString("title", "");
        if (label.isEmpty()) label = typeLabel(type);
        main.addView(text(label, 15, TEXT, true));
        main.addView(text(dateTime(r.optString("created_at")), 12, MUTED, false));
        String value = recordValue(r);
        if (!value.isEmpty()) main.addView(text(value, 14, TEXT, false));
        String note = r.optString("note", "");
        if (note.isEmpty()) note = r.optString("description", "");
        if (!note.isEmpty()) main.addView(text(note, 13, MUTED, false));
        row.addView(main, new LinearLayout.LayoutParams(0, -2, 1));
        row.setOnLongClickListener(v -> {
            new AlertDialog.Builder(this)
                    .setTitle("Supprimer cet événement ?")
                    .setMessage(typeLabel(type) + " · " + dateTime(r.optString("created_at")))
                    .setPositiveButton("Supprimer", (d, w) -> {
                        try {
                            callService("delete_event", new JSONObject().put("event_id", r.optString("id")), "Événement supprimé");
                        } catch (Exception ignored) { }
                    })
                    .setNegativeButton("Annuler", null)
                    .show();
            return true;
        });
        if (!divider) return row;
        LinearLayout wrap = vertical();
        View line = new View(this);
        line.setBackgroundColor(CARD_2);
        wrap.addView(line, new LinearLayout.LayoutParams(-1, dp(1)));
        wrap.addView(row);
        return wrap;
    }

    private String recordValue(JSONObject r) {
        String type = r.optString("type");
        if ("walk".equals(type)) {
            StringBuilder sb = new StringBuilder(duration(r.optLong("duration_seconds")));
            double distM = r.optDouble("distance_m", 0);
            if (distM > 0) sb.append(" · 📏 ").append(formatDistance(distM));
            if (r.optInt("pee_count") > 0) sb.append(" · 💦 ").append(r.optInt("pee_count"));
            if (r.optInt("poop_count") > 0) sb.append(" · 💩 ").append(r.optInt("poop_count"));
            return sb.toString();
        }
        if (r.has("value") && !r.isNull("value")) return number(r.optDouble("value")) + " " + r.optString("unit", "");
        return "";
    }

    // ------------------------------------------------------------------ actions

    private void logPotty(String type) {
        if (busy) return;
        String label = "pee".equals(type) ? "Pipi enregistré" : "Caca enregistré";
        withLocation(loc -> {
            try {
                JSONObject data = new JSONObject().put("potty_type", type);
                if (loc != null) {
                    data.put("latitude", loc.getLatitude());
                    data.put("longitude", loc.getLongitude());
                    if (loc.hasAccuracy()) data.put("gps_accuracy", Math.round(loc.getAccuracy()));
                    data.put("source", "Téléphone (" + Build.MODEL + ")");
                }
                callService("log_potty", data, label + (loc != null ? " 📍" : " (sans position du téléphone)"));
            } catch (Exception e) {
                toast(e.getMessage());
            }
        });
    }

    private void numberDialog(String title, String unit, String service, String field, boolean decimal) {
        LinearLayout box = vertical();
        box.setPadding(dp(20), dp(8), dp(20), 0);
        EditText value = input("Quantité (" + unit + ")");
        value.setInputType(InputType.TYPE_CLASS_NUMBER | (decimal ? InputType.TYPE_NUMBER_FLAG_DECIMAL : 0));
        EditText note = input("Note (facultatif)");
        box.addView(value);
        box.addView(note);
        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle(title)
                .setView(box)
                .setPositiveButton("Enregistrer", null)
                .setNegativeButton("Annuler", null)
                .create();
        dialog.setOnShowListener(d -> {
            value.requestFocus();
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
                double n;
                try { n = Double.parseDouble(value.getText().toString().replace(',', '.')); }
                catch (Exception e) { value.setError("Nombre invalide"); return; }
                if (n < 0) { value.setError("Nombre invalide"); return; }
                try {
                    callService(service, new JSONObject().put(field, n).put("note", note.getText().toString().trim()), title + " enregistré");
                    dialog.dismiss();
                } catch (Exception e) { toast(e.getMessage()); }
            });
        });
        dialog.show();
    }

    private void careDialog() {
        final String[] keys = {"vaccine", "medication", "deworming", "antiparasitic", "vet_visit", "examination", "other"};
        final String[] labels = {"Vaccin", "Médicament", "Vermifuge", "Antiparasitaire", "Vétérinaire", "Examen", "Autre"};
        LinearLayout box = vertical();
        box.setPadding(dp(20), dp(8), dp(20), 0);
        Spinner category = new Spinner(this);
        category.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item, labels));
        EditText title = input("Intitulé (ex. Vermifuge)");
        final String[] due = {null};
        Button date = new Button(this);
        date.setText("Choisir une échéance");
        date.setAllCaps(false);
        date.setOnClickListener(v -> {
            Calendar c = Calendar.getInstance();
            new DatePickerDialog(this, (picker, y, m, d) -> {
                due[0] = String.format(Locale.ROOT, "%04d-%02d-%02d", y, m + 1, d);
                date.setText("Échéance : " + LocalDate.of(y, m + 1, d).format(DateTimeFormatter.ofPattern("d MMMM yyyy", FR)));
            }, c.get(Calendar.YEAR), c.get(Calendar.MONTH), c.get(Calendar.DAY_OF_MONTH)).show();
        });
        EditText repeatField = input("Répéter tous les (jours, ex. 90)");
        repeatField.setInputType(InputType.TYPE_CLASS_NUMBER);
        EditText details = input("Détails (facultatif)");
        box.addView(category);
        box.addView(title);
        box.addView(date);
        box.addView(repeatField);
        box.addView(details);
        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle("Nouveau soin")
                .setView(box)
                .setPositiveButton("Enregistrer", null)
                .setNegativeButton("Annuler", null)
                .create();
        dialog.setOnShowListener(d -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String t = title.getText().toString().trim();
            if (t.isEmpty()) { title.setError("Obligatoire"); return; }
            String repeatStr = repeatField.getText().toString().trim();
            Integer repeatDays = null;
            if (!repeatStr.isEmpty()) {
                try {
                    int val = Integer.parseInt(repeatStr);
                    if (val < 1 || val > 3650) {
                        repeatField.setError("Entre 1 et 3650 jours");
                        return;
                    }
                    repeatDays = val;
                } catch (Exception e) {
                    repeatField.setError("Nombre entier invalide");
                    return;
                }
            }
            try {
                JSONObject data = new JSONObject()
                        .put("category", keys[category.getSelectedItemPosition()])
                        .put("title", t)
                        .put("description", details.getText().toString().trim());
                if (due[0] != null) data.put("due_date", due[0]);
                if (repeatDays != null) data.put("repeat_days", repeatDays.intValue());
                callService("add_health_event", data, "Soin enregistré");
                dialog.dismiss();
            } catch (Exception e) { toast(e.getMessage()); }
        }));
        dialog.show();
    }

    private void showSettings(boolean firstRun) {
        LinearLayout box = vertical();
        box.setPadding(dp(20), dp(8), dp(20), 0);
        TextView help = new TextView(this);
        help.setText("Adresse HTTPS de ton Home Assistant et jeton d'accès longue durée.\n\n"
                + "Pour créer le jeton : Home Assistant → ton profil (en bas à gauche) → onglet Sécurité → "
                + "Jetons d'accès longue durée → Créer un jeton, puis copie-le ici.");
        help.setTextSize(13);
        EditText urlField = input("https://home.example.com");
        urlField.setInputType(InputType.TYPE_TEXT_VARIATION_URI);
        urlField.setText(prefs.getString("url", DEFAULT_URL));
        EditText tokenField = input("Jeton d'accès longue durée");
        tokenField.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        tokenField.setText(token());
        box.addView(help);
        box.addView(urlField);
        box.addView(tokenField);
        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle(firstRun ? "Bienvenue dans Pet Manager" : "Réglages")
                .setView(box)
                .setCancelable(!firstRun)
                .setPositiveButton("Enregistrer", null)
                .create();
        if (!firstRun) dialog.setButton(AlertDialog.BUTTON_NEGATIVE, "Annuler", (d, w) -> { });
        dialog.setOnShowListener(d -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String u = urlField.getText().toString().trim();
            String t = tokenField.getText().toString().trim();
            if (!u.startsWith("https://")) { urlField.setError("Doit commencer par https://"); return; }
            if (t.isEmpty()) { tokenField.setError("Obligatoire"); return; }
            prefs.edit().putString("url", u).remove(PREF_PET_CACHE).apply();
            saveToken(t);
            dialog.dismiss();
            lastSignature = "";
            refresh(true);
        }));
        dialog.show();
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
        setStatus("📍 Localisation…", MUTED);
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
        boolean granted = false;
        for (int r : results) granted |= r == PackageManager.PERMISSION_GRANTED;
        if (!granted) prefs.edit().putBoolean("location_refused", true).apply();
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
            TextView t = text(emoji(p.species), size / 2, TEXT, false);
            t.setGravity(Gravity.CENTER);
            v = t;
            if (!u.isEmpty() && !photos.containsKey(u)) loadPhoto(u);
        }
        GradientDrawable circle = new GradientDrawable();
        circle.setShape(GradientDrawable.OVAL);
        circle.setColor(CARD_2);
        v.setBackground(circle);
        v.setClipToOutline(true);
        v.setLayoutParams(new LinearLayout.LayoutParams(dp(size), dp(size)));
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
                    c.setConnectTimeout(10_000);
                    c.setReadTimeout(20_000);
                    // Le jeton ne part que vers Home Assistant, jamais vers un autre site.
                    if (u.startsWith(url() + "/")) c.setRequestProperty("Authorization", "Bearer " + token());
                    if (c.getResponseCode() >= 400) throw new Exception("HTTP " + c.getResponseCode());
                    ByteArrayOutputStream out = new ByteArrayOutputStream();
                    try (InputStream in = c.getInputStream()) {
                        byte[] buf = new byte[8192];
                        int n;
                        while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
                    }
                    c.disconnect();
                    bytes = out.toByteArray();
                }
                bmp = decodeScaled(bytes, dp(144));
            } catch (Exception ignored) { }
            Bitmap result = bmp;
            ui.post(() -> {
                photosLoading.remove(u);
                photos.put(u, result);
                if (result != null) render(true);
            });
        });
    }

    private static Bitmap decodeScaled(byte[] bytes, int target) {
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
        List<String> labels = new ArrayList<>();
        labels.add(p.photo.isEmpty() ? "Ajouter une photo" : "Changer la photo");
        if (!p.photo.isEmpty()) labels.add("Retirer la photo");
        new AlertDialog.Builder(this)
                .setTitle("Photo de " + p.name)
                .setItems(labels.toArray(new String[0]), (d, which) -> {
                    if (which == 0) pickPhoto(p);
                    else new AlertDialog.Builder(this)
                            .setTitle("Retirer la photo de " + p.name + " ?")
                            .setPositiveButton("Retirer", (d2, w) -> sendPhoto(p.id, ""))
                            .setNegativeButton("Annuler", null)
                            .show();
                })
                .setNegativeButton("Annuler", null)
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
        setStatus("Préparation de la photo…", MUTED);
        io.execute(() -> {
            try {
                String jpeg = prepareJpeg(uri);
                ui.post(() -> sendPhoto(petId, jpeg));
            } catch (Exception e) {
                ui.post(() -> {
                    setStatus("Photo illisible : " + e.getMessage(), ERROR);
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
        setStatus("Envoi de la photo…", MUTED);
        io.execute(() -> {
            try {
                http("POST", "/api/services/pet_manager/update_profile",
                        new JSONObject().put("pet_id", petId).put("photo", photo));
                ui.post(() -> {
                    busy = false;
                    // Même adresse /local/... après le changement : on force le rechargement.
                    photoVersion.put(petId, System.currentTimeMillis());
                    toast(photo.isEmpty() ? "Photo retirée" : "Photo enregistrée");
                    refresh(false);
                });
            } catch (Exception e) {
                ui.post(() -> {
                    busy = false;
                    setStatus(e.getMessage(), ERROR);
                    toast(e.getMessage());
                });
            }
        });
    }

    // ------------------------------------------------------------------ formats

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

    private static String formatDistance(double meters) {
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

    private static String typeIcon(String type) {
        switch (type) {
            case "weight": return "⚖️";
            case "meal": return "🍽️";
            case "water": return "💧";
            case "health_event": return "🩺";
            case "walk": return "🐾";
            case "pee": return "💦";
            case "poop": return "💩";
            default: return "•";
        }
    }

    private static String emoji(String species) {
        return "cat".equals(species) ? "🐱" : "dog".equals(species) ? "🐶" : "🐾";
    }

    private static String speciesLabel(String species) {
        return "cat".equals(species) ? "Chat" : "dog".equals(species) ? "Chien" : "Animal";
    }

    // ------------------------------------------------------------------ vues

    private int dp(int v) {
        return Math.round(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics()));
    }

    private LinearLayout vertical() {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.VERTICAL);
        return l;
    }

    private LinearLayout horizontal() {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.HORIZONTAL);
        return l;
    }

    private LinearLayout.LayoutParams weight() { return new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1); }
    private LinearLayout.LayoutParams wrap() { return new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT); }
    private LinearLayout.LayoutParams matchWrap() { return new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT); }

    private View gap() {
        View v = new View(this);
        v.setLayoutParams(new LinearLayout.LayoutParams(dp(8), 1));
        return v;
    }

    private void space(int height) { space(content, height); }

    private void space(LinearLayout parent, int height) {
        View v = new View(this);
        parent.addView(v, new LinearLayout.LayoutParams(1, dp(height)));
    }

    private GradientDrawable round(int color, int radius) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(color);
        g.setCornerRadius(dp(radius));
        return g;
    }

    private TextView text(String s, int sp, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        t.setTextColor(color);
        if (bold) t.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        return t;
    }

    private TextView sectionTitle(String s) {
        TextView t = text(s, 16, TEXT, true);
        t.setPadding(dp(4), 0, 0, dp(8));
        return t;
    }

    private LinearLayout card() {
        LinearLayout c = vertical();
        c.setPadding(dp(16), dp(14), dp(16), dp(14));
        c.setBackground(round(CARD, 18));
        return c;
    }

    private View stat(String value, String label) {
        LinearLayout c = vertical();
        c.setPadding(dp(14), dp(12), dp(14), dp(12));
        c.setBackground(round(CARD, 14));
        c.addView(text(value, 22, TEXT, true));
        c.addView(text(label, 12, MUTED, false));
        return c;
    }

    private Button bigButton(String label, boolean primary) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 17);
        b.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        b.setTextColor(primary ? ON_PRIMARY : TEXT);
        b.setBackground(round(primary ? PRIMARY : CARD_2, 14));
        b.setMinHeight(dp(58));
        b.setStateListAnimator(null);
        return b;
    }

    private Button smallActionButton(String label, View.OnClickListener click) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        b.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        b.setTextColor(TEXT);
        b.setBackground(round(CARD_2, 10));
        b.setPadding(dp(10), dp(4), dp(10), dp(4));
        b.setMinHeight(dp(34));
        b.setMinimumHeight(dp(34));
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        b.setStateListAnimator(null);
        b.setOnClickListener(click);
        return b;
    }

    private Button pill(String label, boolean selected) {
        Button b = new Button(this);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        b.setTextColor(selected ? ON_PRIMARY : TEXT);
        b.setBackground(round(selected ? PRIMARY : CARD, 22));
        b.setPadding(dp(18), 0, dp(18), 0);
        b.setMinHeight(dp(44));
        b.setStateListAnimator(null);
        return b;
    }

    private View action(String icon, String label, View.OnClickListener click) {
        LinearLayout c = vertical();
        c.setGravity(Gravity.CENTER);
        c.setPadding(0, dp(12), 0, dp(12));
        c.setBackground(round(CARD, 14));
        TextView i = text(icon, 24, TEXT, false);
        i.setGravity(Gravity.CENTER);
        TextView l = text(label, 13, TEXT, true);
        l.setGravity(Gravity.CENTER);
        c.addView(i, matchWrap());
        c.addView(l, matchWrap());
        c.setClickable(true);
        c.setOnClickListener(click);
        return c;
    }

    private TextView iconButton(String label, View.OnClickListener click) {
        TextView t = text(label, 22, TEXT, false);
        t.setPadding(dp(12), dp(4), dp(12), dp(4));
        t.setOnClickListener(click);
        return t;
    }

    private EditText input(String hint) {
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setSingleLine(true);
        return e;
    }

    private void setStatus(String message, int color) {
        statusLine.setText(message);
        statusLine.setTextColor(color);
        statusLine.setVisibility(TextUtils.isEmpty(message) ? View.GONE : View.VISIBLE);
    }

    private void toast(String message) {
        Toast.makeText(this, message, Toast.LENGTH_SHORT).show();
    }
}
