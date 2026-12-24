package fr.djangohome.petmanager;

import android.app.job.JobParameters;
import android.app.job.JobService;
import android.content.SharedPreferences;
import android.graphics.Bitmap;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/** Relit les animaux dans Home Assistant pour les widgets, sans ouvrir l'appli. */
public class WidgetSync extends JobService {

    private static final int EVENTS = 120;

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
        Api api = new Api(prefs);
        List<MainActivity.Pet> pets = new ArrayList<>();
        if (!api.ready()) return pets;
        JSONArray index = new JSONArray(prefs.getString("cached_pet_entities", "[]"));
        for (int i = 0; i < index.length(); i++) {
            JSONObject o = index.getJSONObject(i);
            MainActivity.Pet p = new MainActivity.Pet();
            p.id = o.getString("id");
            MainActivity.applyProfileState(p, new JSONObject(api.text("GET", "/api/states/" + o.getString("profile_entity_id"), null)));
            String walk = o.optString("walk_entity_id");
            if (!walk.isEmpty()) MainActivity.applyWalkState(p, new JSONObject(api.text("GET", "/api/states/" + walk, null)));
            JSONObject got = new JSONObject(api.text("POST", "/api/services/pet_manager/get_events?return_response",
                    new JSONObject().put("pet_id", p.id).put("limit", EVENTS))).optJSONObject("service_response");
            if (got != null && got.optJSONArray("events") != null) p.records = got.optJSONArray("events");
            if (p.photo.startsWith("/") && !Widgets.hasPhoto(this, p.id)) {
                try {
                    Bitmap b = MainActivity.circle(MainActivity.decodeScaled(api.call("GET", p.photo, null), 160));
                    if (b != null) Widgets.savePhoto(this, p.id, b);
                } catch (Exception ignored) { }  // l'émoji reste affiché
            }
            pets.add(p);
        }
        return pets;
    }
}
