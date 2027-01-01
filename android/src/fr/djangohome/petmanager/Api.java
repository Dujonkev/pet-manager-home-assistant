package fr.djangohome.petmanager;

import android.content.SharedPreferences;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

/** Accès à Home Assistant hors de l'écran principal : widgets et suivi de promenade. */
final class Api {

    private static final int MAX_BYTES = 8_000_000;
    private final String url, token;

    Api(SharedPreferences prefs) throws Exception {
        String u = prefs.getString("url", "").trim();
        while (u.endsWith("/")) u = u.substring(0, u.length() - 1);
        url = u;
        token = MainActivity.decryptToken(prefs.getString("token_enc", "")).trim();
    }

    boolean ready() { return url.startsWith("https://") && !token.isEmpty(); }

    String text(String method, String path, JSONObject body) throws Exception {
        return new String(call(method, path, body), StandardCharsets.UTF_8);
    }

    byte[] call(String method, String path, JSONObject body) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url + path).openConnection();
        try {
            c.setRequestMethod(method);
            c.setConnectTimeout(10_000);
            c.setReadTimeout(20_000);
            // Le jeton ne suit jamais une redirection vers un autre site.
            c.setInstanceFollowRedirects(false);
            c.setRequestProperty("Authorization", "Bearer " + token);
            c.setRequestProperty("Content-Type", "application/json");
            if (body != null) {
                c.setDoOutput(true);
                try (OutputStream os = c.getOutputStream()) { os.write(body.toString().getBytes(StandardCharsets.UTF_8)); }
            }
            int code = c.getResponseCode();
            byte[] data = readBytes(code >= 400 ? c.getErrorStream() : c.getInputStream());
            if (code >= 300) {
                String msg = "";
                try { msg = new JSONObject(new String(data, StandardCharsets.UTF_8)).optString("message"); } catch (Exception ignored) { }
                throw new MainActivity.HttpException(code, msg.isEmpty() ? "HTTP " + code : msg);
            }
            return data;
        } finally { c.disconnect(); }
    }

    private static byte[] readBytes(InputStream in) throws Exception {
        if (in == null) return new byte[0];
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        try (InputStream s = in) {
            byte[] buf = new byte[8192];
            int n;
            while ((n = s.read(buf)) > 0) {
                out.write(buf, 0, n);
                if (out.size() > MAX_BYTES) throw new java.io.IOException("Réponse trop longue de Home Assistant.");
            }
        }
        return out.toByteArray();
    }
}
