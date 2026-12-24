package fr.djangohome.petmanager;

import android.app.job.JobParameters;
import android.app.job.JobService;
import android.content.SharedPreferences;
import android.graphics.Bitmap;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

/** Relit les animaux dans Home Assistant pour les widgets, sans ouvrir l'appli. */
public class WidgetSync extends JobService {

    private static final int EVENTS = 120;

    private String url, token;

    @Override
    public boolean onStartJob(JobParameters params) {
        if (!Widgets.present(this) || !Widgets.configured(this)) return false;
        new Thread(() -> {
            try {
                List<MainActivity.Pet> pets = fetch(Widgets.prefs(this));
                // Une action en attente d'envoi est déjà affichée : Home Assistant ne la connaît pas encore.
                boolean waiting = new JSONArray(Widgets.prefs(this).getString("offline_queue", "[]")).length() > 0;
                if (!pets.isEmpty() && !waiting) Widgets.save(this, Widgets.snapshot(pets));
            } catch (Exception e) {
                Widgets.update(this);  // hors ligne : on garde les dernières données, avec leur heure
            }
            jobFinished(params, false);
        }, "widget-sync").start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) { return false; }

    /** Animaux déjà trouvés par l'appli ; elle seule cherche les nouveaux. */
    private List<MainActivity.Pet> fetch(SharedPreferences prefs) throws Exception {
        url = prefs.getString("url", "").trim();
        while (url.endsWith("/")) url = url.substring(0, url.length() - 1);
        token = MainActivity.decryptToken(prefs.getString("token_enc", "")).trim();
        List<MainActivity.Pet> pets = new ArrayList<>();
        if (!url.startsWith("https://") || token.isEmpty()) return pets;
        JSONArray index = new JSONArray(prefs.getString("cached_pet_entities", "[]"));
        for (int i = 0; i < index.length(); i++) {
            JSONObject o = index.getJSONObject(i);
            MainActivity.Pet p = new MainActivity.Pet();
            p.id = o.getString("id");
            MainActivity.applyProfileState(p, new JSONObject(text("GET", "/api/states/" + o.getString("profile_entity_id"), null)));
            String walk = o.optString("walk_entity_id");
            if (!walk.isEmpty()) MainActivity.applyWalkState(p, new JSONObject(text("GET", "/api/states/" + walk, null)));
            JSONObject got = new JSONObject(text("POST", "/api/services/pet_manager/get_events?return_response",
                    new JSONObject().put("pet_id", p.id).put("limit", EVENTS))).optJSONObject("service_response");
            if (got != null && got.optJSONArray("events") != null) p.records = got.optJSONArray("events");
            if (p.photo.startsWith("/") && !Widgets.hasPhoto(this, p.id)) {
                try {
                    Bitmap b = MainActivity.circle(MainActivity.decodeScaled(call("GET", p.photo, null), 160));
                    if (b != null) Widgets.savePhoto(this, p.id, b);
                } catch (Exception ignored) { }  // l'émoji reste affiché
            }
            pets.add(p);
        }
        return pets;
    }

    private String text(String method, String path, JSONObject body) throws Exception {
        return new String(call(method, path, body), StandardCharsets.UTF_8);
    }

    private byte[] call(String method, String path, JSONObject body) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url + path).openConnection();
        try {
            c.setRequestMethod(method);
            c.setConnectTimeout(10_000);
            c.setReadTimeout(20_000);
            c.setRequestProperty("Authorization", "Bearer " + token);
            c.setRequestProperty("Content-Type", "application/json");
            if (body != null) {
                c.setDoOutput(true);
                try (OutputStream os = c.getOutputStream()) { os.write(body.toString().getBytes(StandardCharsets.UTF_8)); }
            }
            if (c.getResponseCode() >= 400) throw new Exception("HTTP " + c.getResponseCode());
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            try (InputStream in = c.getInputStream()) {
                byte[] buf = new byte[8192];
                int n;
                while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            }
            return out.toByteArray();
        } finally { c.disconnect(); }
    }
}
