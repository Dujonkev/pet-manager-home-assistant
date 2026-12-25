package fr.djangohome.petmanager;

import android.app.Dialog;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.hardware.GeomagneticField;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.os.Bundle;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.view.Window;
import android.view.WindowManager;
import android.widget.LinearLayout;
import android.widget.TextView;

/** Écran « Retrouver » : une flèche vers le collier, la distance et ses commandes. */
final class Finder implements SensorEventListener, LocationListener {

    private final Kit k;
    private final String name;
    private final Dialog dialog;
    private final Arrow arrow;
    private final TextView status, distance, hint;
    /** Boutons du collier, remplis par l'écran principal. */
    final LinearLayout controls;
    private Location me;
    private double[] pet;
    private float petAccuracy, turn;
    private String seen = "";
    private boolean compass, blurred, running;
    private double headX, headY;

    Finder(Kit k, String name, Runnable onClose) {
        this.k = k;
        this.name = name;
        dialog = new Dialog(k.a, k.dark ? android.R.style.Theme_Material_NoActionBar : android.R.style.Theme_Material_Light_NoActionBar);
        LinearLayout root = k.vertical();
        root.setBackgroundColor(k.bg);

        LinearLayout top = k.horizontal();
        top.setPadding(k.dp(6), k.dp(8), k.dp(16), k.dp(8));
        top.addView(k.iconButton(R.drawable.ic_close, "Fermer", k.text, dialog::dismiss));
        LinearLayout who = k.vertical();
        who.setPadding(k.dp(4), 0, 0, 0);
        who.addView(k.text("Retrouver " + name, 19, k.text, true));
        status = k.text("", 13.5f, k.muted, false);
        who.addView(status);
        top.addView(who, Kit.weight());
        root.addView(top, Kit.fill());

        arrow = new Arrow(k.a);
        root.addView(arrow, new LinearLayout.LayoutParams(Kit.FILL, 0, 1));
        distance = k.digits("", 60, k.text);
        distance.setGravity(Gravity.CENTER);
        root.addView(distance, Kit.fill());
        hint = k.text("", 16, k.muted, false);
        hint.setGravity(Gravity.CENTER);
        hint.setMinLines(2);
        hint.setPadding(k.dp(24), k.dp(4), k.dp(24), k.dp(12));
        root.addView(hint, Kit.fill());
        controls = k.vertical();
        controls.setPadding(k.dp(16), 0, k.dp(16), k.dp(16));
        root.addView(controls, Kit.fill());

        dialog.setContentView(root);
        Window w = dialog.getWindow();
        if (w != null) {
            w.setLayout(WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.MATCH_PARENT);
            w.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            k.edgeToEdge(w, root);
        }
        dialog.setOnDismissListener(d -> { pause(); onClose.run(); });
    }

    Dialog dialog() { return dialog; }

    void show() {
        dialog.show();
        resume();
        draw();
    }

    void close() { dialog.dismiss(); }

    /** GPS et boussole ne marchent que tant que cet écran est visible. */
    void resume() {
        if (running) return;
        running = true;
        SensorManager sm = (SensorManager) k.a.getSystemService(Context.SENSOR_SERVICE);
        Sensor s = sm == null ? null : sm.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR);
        if (s != null) sm.registerListener(this, s, SensorManager.SENSOR_DELAY_UI);
        if (!WalkService.allowed(k.a)) return;
        LocationManager lm = (LocationManager) k.a.getSystemService(Context.LOCATION_SERVICE);
        for (String provider : new String[]{LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER}) {
            try {
                if (lm.getAllProviders().contains(provider)) lm.requestLocationUpdates(provider, 1_000, 0, this, Looper.getMainLooper());
            } catch (SecurityException ignored) { }  // position approximative seulement : le GPS est refusé
        }
    }

    void pause() {
        if (!running) return;
        running = false;
        SensorManager sm = (SensorManager) k.a.getSystemService(Context.SENSOR_SERVICE);
        if (sm != null) sm.unregisterListener(this);
        ((LocationManager) k.a.getSystemService(Context.LOCATION_SERVICE)).removeUpdates(this);
    }

    void collar(double[] at, float accuracy, String when, int battery) {
        pet = at;
        petAccuracy = accuracy;
        seen = at == null ? "Position du collier inconnue" : "Collier vu " + when
                + (accuracy > 0 ? " · à " + Math.round(accuracy) + " m près" : "") + (battery >= 0 ? " · 🔋 " + battery + " %" : "");
        draw();
    }

    void phone(Location l) {
        me = l;
        draw();
    }

    private void draw() {
        status.setText(seen);
        if (pet == null || me == null) {
            arrow.set(0, false, false);
            distance.setText("—");
            hint.setText(pet == null ? "Le collier n'a pas encore donné sa position." : WalkService.allowed(k.a)
                    ? "Recherche de ta position…" : "Autorise la position du téléphone dans les réglages d'Android pour voir la direction.");
            return;
        }
        float[] r = new float[2];
        Location.distanceBetween(me.getLatitude(), me.getLongitude(), pet[0], pet[1], r);
        distance.setText(MainActivity.formatDistance(r[0]));
        // Plus près que la précision des deux GPS, une flèche indiquerait n'importe quoi.
        boolean near = r[0] <= Math.max(10, petAccuracy + (me.hasAccuracy() ? me.getAccuracy() : 0));
        boolean oriented = compass || me.hasBearing() && me.getSpeed() > 0.7f;
        float heading = compass ? heading() : me.getBearing();
        turn = oriented ? angle(r[1] - heading) : angle(r[1]);
        arrow.set(turn, !near, near);
        if (near) hint.setText(name + " est tout près. Fais sonner le collier et écoute.");
        else if (!oriented) hint.setText("Vers " + cardinal(r[1]) + ". Le haut de l'écran est le nord.");
        else hint.setText(side(turn) + (blurred ? "\nBoussole imprécise : fais un 8 avec le téléphone." : ""));
    }

    static float angle(float a) {
        a = a % 360;
        return a > 180 ? a - 360 : a <= -180 ? a + 360 : a;
    }

    static String side(float turn) {
        float a = Math.abs(turn);
        if (a <= 20) return "Tout droit";
        if (a >= 150) return "Derrière toi";
        return (a <= 65 ? "Devant, vers la " : "Sur ta ") + (turn > 0 ? "droite" : "gauche");
    }

    static String cardinal(float bearing) {
        String[] all = {"le nord", "le nord-est", "l'est", "le sud-est", "le sud", "le sud-ouest", "l'ouest", "le nord-ouest"};
        return all[Math.round(((bearing % 360) + 360) % 360 / 45) % 8];
    }

    private float heading() {
        float h = (float) Math.toDegrees(Math.atan2(headY, headX));
        // La boussole vise le nord magnétique, la carte le nord géographique.
        return h + new GeomagneticField((float) me.getLatitude(), (float) me.getLongitude(), (float) me.getAltitude(), System.currentTimeMillis()).getDeclination();
    }

    @Override
    public void onSensorChanged(SensorEvent e) {
        float[] flat = new float[9], m = new float[9], o = new float[3];
        SensorManager.getRotationMatrixFromVector(flat, e.values);
        // Téléphone tenu debout : la direction est celle de son dos, pas de son bord haut.
        boolean upright = flat[8] < 0.6f;
        if (upright) SensorManager.remapCoordinateSystem(flat, SensorManager.AXIS_X, SensorManager.AXIS_Z, m);
        SensorManager.getOrientation(upright ? m : flat, o);
        double keep = compass ? 0.85 : 0;
        headX = keep * headX + (1 - keep) * Math.cos(o[0]);
        headY = keep * headY + (1 - keep) * Math.sin(o[0]);
        compass = true;
        draw();
    }

    @Override public void onAccuracyChanged(Sensor s, int accuracy) { blurred = accuracy <= SensorManager.SENSOR_STATUS_ACCURACY_LOW; }

    @Override
    public void onLocationChanged(Location l) {
        // Le réseau ne remplace pas un point GPS récent.
        if (me != null && LocationManager.GPS_PROVIDER.equals(me.getProvider()) && !LocationManager.GPS_PROVIDER.equals(l.getProvider())
                && l.getTime() - me.getTime() < 20_000) return;
        phone(l);
    }

    @Override public void onProviderEnabled(String p) { }
    @Override public void onProviderDisabled(String p) { }
    @Override @SuppressWarnings("deprecation") public void onStatusChanged(String p, int s, Bundle b) { }

    /** Grande flèche dans un cercle ; un point au centre quand l'animal est tout près. */
    private final class Arrow extends View {
        private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        private float degrees;
        private boolean visible, near;

        Arrow(Context c) { super(c); }

        void set(float degrees, boolean visible, boolean near) {
            this.degrees = degrees;
            this.visible = visible;
            this.near = near;
            setContentDescription(near ? "Tout près" : visible ? side(degrees) : "Direction inconnue");
            invalidate();
        }

        @Override
        protected void onDraw(Canvas c) {
            float x = getWidth() / 2f, y = getHeight() / 2f, r = Math.min(Math.min(x, y) - k.dp(12), k.dp(150));
            if (r <= 0) return;
            p.setStyle(Paint.Style.FILL);
            p.setColor(near ? Kit.alpha(k.good, 0x33) : k.surface);
            c.drawCircle(x, y, r, p);
            p.setStyle(Paint.Style.STROKE);
            p.setStrokeWidth(k.dp(3));
            p.setColor(near ? k.good : k.line);
            c.drawCircle(x, y, r, p);
            p.setStyle(Paint.Style.FILL);
            if (near) {
                p.setColor(k.good);
                c.drawCircle(x, y, r * 0.3f, p);
            } else if (visible) {
                c.save();
                c.rotate(degrees, x, y);
                Path a = new Path();
                a.moveTo(x, y - r * 0.72f);
                a.lineTo(x + r * 0.46f, y + r * 0.52f);
                a.lineTo(x, y + r * 0.28f);
                a.lineTo(x - r * 0.46f, y + r * 0.52f);
                a.close();
                p.setColor(k.accent);
                c.drawPath(a, p);
                c.restore();
            }
        }
    }
}
