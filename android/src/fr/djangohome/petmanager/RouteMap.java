package fr.djangohome.petmanager;

import android.annotation.SuppressLint;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.ColorMatrix;
import android.graphics.ColorMatrixColorFilter;
import android.graphics.DashPathEffect;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.util.LruCache;
import android.view.MotionEvent;
import android.view.ScaleGestureDetector;
import android.view.View;

import org.json.JSONArray;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Plan d'un trajet : tracé GPS et repères, cadrés automatiquement.
 * Le fond vient d'OpenStreetMap (rues) ou des photos aériennes de l'IGN (satellite, France) et reste
 * en cache 30 jours ; sans réseau, le tracé seul s'affiche.
 */
@SuppressLint("ViewConstructor")
final class RouteMap extends View {

    static final class Pin {
        final double lat, lon;
        final String label;

        Pin(double lat, double lon, String label) { this.lat = lat; this.lon = lon; this.label = label; }
    }

    /** Zone de Home Assistant : un cercle, avec son nom. */
    static final class Zone {
        final double lat, lon, radius;
        final String name;
        final boolean home;

        Zone(double lat, double lon, double radius, String name, boolean home) {
            this.lat = lat; this.lon = lon; this.radius = radius; this.name = name; this.home = home;
        }
    }

    /** Fonds de carte. */
    static final int NONE = 0, STREETS = 1, SATELLITE = 2;

    static String tiles = "https://tile.openstreetmap.org";
    static String photos = "https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0"
            + "&LAYER=ORTHOIMAGERY.ORTHOPHOTOS&STYLE=normal&FORMAT=image/jpeg&TILEMATRIXSET=PM";
    /** Préfixe des photos aériennes dans le cache. */
    private static final String PHOTO = "ign/";
    private static final long KEEP_MS = 30L * 24 * 3600 * 1000;
    private static final int MAX_FILES = 900;
    private static final ExecutorService LOADER = Executors.newFixedThreadPool(2);
    private static final LruCache<String, Bitmap> MEMORY = new LruCache<>(80);
    private static final Set<String> LOADING = new HashSet<>();

    private final Kit k;
    private int background;
    private final List<double[]> track = new ArrayList<>();
    private final List<Pin> pins = new ArrayList<>();
    private final Set<String> failed = new HashSet<>();
    private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final Paint tilePaint = new Paint(Paint.FILTER_BITMAP_FLAG);
    private final Paint tilePaintPlain = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final int height;

    // Suivi en direct : téléphone, animal, trajet du collier et cadrage au doigt.
    private final List<double[]> petTrack = new ArrayList<>();
    private final List<Zone> zones = new ArrayList<>();
    private double[] me, pet;
    private float petAccuracy;
    private float meAccuracy;
    private String petLabel = "🐾";
    private Bitmap petPhoto;
    private int battery = -1;
    private boolean live, whole, fullScreen, frameMe = true;
    private boolean manual;
    private double camX, camY, camWorld, drawnWorld;
    private float padTop, padBottom;
    private ScaleGestureDetector pinch;
    private float touchX, touchY;
    private Runnable onManual;
    private boolean streetsUsed;

    RouteMap(Kit k, JSONArray points, List<Pin> pins, int heightDp, int background) {
        super(k.a);
        this.k = k;
        this.background = background;
        this.height = heightDp;
        for (int i = 0; points != null && i < points.length(); i++) {
            JSONArray pt = points.optJSONArray(i);
            if (pt == null) continue;
            double lat = pt.optDouble(0), lon = pt.optDouble(1);
            if (valid(lat, lon)) track.add(new double[]{lat, lon});
        }
        for (Pin pin : pins) if (valid(pin.lat, pin.lon)) this.pins.add(pin);
        if (k.dark) {
            // Carte assombrie : couleurs inversées et adoucies.
            tilePaint.setColorFilter(new ColorMatrixColorFilter(new ColorMatrix(new float[]{
                    -0.25f, -0.45f, -0.10f, 0, 232, -0.25f, -0.45f, -0.10f, 0, 236, -0.25f, -0.45f, -0.10f, 0, 246, 0, 0, 0, 1, 0})));
        }
        setContentDescription("Plan du trajet, " + this.pins.size() + " repère(s)");
    }

    /** Hors promenade, la carte se cadre sur l'animal : le téléphone peut être loin. */
    void frameMe(boolean frame) { frameMe = frame; }

    /** Batterie du collier en %, affichée sur la bulle de l'animal ; -1 si inconnue. */
    void setBattery(int percent) {
        if (battery == percent) return;
        battery = percent;
        invalidate();
    }

    /** Hauteur prise en bas par les panneaux posés sur la carte. */
    void bottomSpace(float bottom) {
        if (padBottom == bottom) return;
        padBottom = bottom;
        invalidate();
    }

    void setBackgroundLayer(int layer) {
        if (background == layer) return;
        background = layer;
        failed.clear();
        invalidate();
    }

    void setZones(List<Zone> list) {
        zones.clear();
        for (Zone z : list) if (valid(z.lat, z.lon)) zones.add(z);
        invalidate();
    }

    private static boolean valid(double lat, double lon) {
        return !Double.isNaN(lat) && !Double.isNaN(lon) && Math.abs(lat) <= 85 && Math.abs(lon) <= 180;
    }

    boolean isEmpty() { return track.isEmpty() && pins.isEmpty() && me == null && pet == null && zones.isEmpty(); }

    private static void read(JSONArray points, List<double[]> into) {
        into.clear();
        for (int i = 0; points != null && i < points.length(); i++) {
            JSONArray pt = points.optJSONArray(i);
            if (pt != null && valid(pt.optDouble(0), pt.optDouble(1))) into.add(new double[]{pt.optDouble(0), pt.optDouble(1)});
        }
    }

    /** Met à jour le plan en direct. Chaque position peut être null. */
    void live(JSONArray points, List<Pin> newPins, JSONArray petPoints, double[] phone, float accuracy, double[] animal, float animalAccuracy, String label, Bitmap photo) {
        live = true;
        read(points, track);
        read(petPoints, petTrack);
        pins.clear();
        for (Pin pin : newPins) if (valid(pin.lat, pin.lon)) pins.add(pin);
        me = phone;
        meAccuracy = accuracy;
        pet = animal;
        petAccuracy = animalAccuracy;
        petLabel = label;
        petPhoto = photo;
        setContentDescription("Carte en direct" + (me != null ? ", ta position" : "") + (pet != null ? ", position du collier" : ""));
        invalidate();
    }

    /** Plein écran : déplacement et zoom au doigt, avec la place des panneaux posés dessus. */
    void fullScreen(float top, float bottom, Runnable whenMoved) {
        fullScreen = true;
        padTop = top;
        padBottom = bottom;
        onManual = whenMoved;
        pinch = new ScaleGestureDetector(getContext(), new ScaleGestureDetector.SimpleOnScaleGestureListener() {
            @Override public boolean onScale(ScaleGestureDetector d) {
                takeCamera();
                double before = camWorld, max = k.dp(256) * Math.pow(2, 19), min = k.dp(256) * 4.0;
                camWorld = Math.max(min, Math.min(max, camWorld * d.getScaleFactor()));
                // Le point sous les doigts ne bouge pas.
                double fx = d.getFocusX() - getWidth() / 2.0, fy = d.getFocusY() - getHeight() / 2.0;
                camX += fx / before - fx / camWorld;
                camY += fy / before - fy / camWorld;
                invalidate();
                return true;
            }
        });
    }

    /** Revient au cadrage automatique : téléphone et animal, ou tout le trajet. */
    void recenter(boolean everything) {
        whole = everything;
        manual = false;
        invalidate();
    }

    private void takeCamera() {
        if (manual) return;
        manual = true;
        camWorld = drawnWorld;
        if (onManual != null) onManual.run();
    }

    @SuppressLint("ClickableViewAccessibility")
    @Override public boolean onTouchEvent(MotionEvent e) {
        if (!fullScreen || drawnWorld == 0) return super.onTouchEvent(e);
        pinch.onTouchEvent(e);
        float x = 0, y = 0;
        int n = 0;
        for (int i = 0; i < e.getPointerCount(); i++) {
            if (e.getActionMasked() == MotionEvent.ACTION_POINTER_UP && i == e.getActionIndex()) continue;
            x += e.getX(i);
            y += e.getY(i);
            n++;
        }
        x /= n;
        y /= n;
        if (e.getActionMasked() == MotionEvent.ACTION_MOVE && (manual || Math.hypot(x - touchX, y - touchY) > k.dp(6))) {
            takeCamera();
            camX -= (x - touchX) / camWorld;
            camY -= (y - touchY) / camWorld;
            touchX = x;
            touchY = y;
            invalidate();
        } else if (e.getActionMasked() != MotionEvent.ACTION_MOVE) {
            touchX = x;
            touchY = y;
        }
        return true;
    }

    @Override protected void onMeasure(int w, int h) {
        setMeasuredDimension(MeasureSpec.getSize(w), height > 0 ? k.dp(height) : MeasureSpec.getSize(h));
    }

    /** Position dans un monde carré de côté 1 (projection Mercator). */
    private static double worldX(double lon) { return (lon + 180) / 360; }

    private static double worldY(double lat) {
        double s = Math.sin(Math.toRadians(lat));
        return 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI);
    }

    @Override protected void onDraw(Canvas c) {
        if (!fullScreen) {
            Path shape = new Path();
            shape.addRoundRect(0, 0, getWidth(), getHeight(), k.dp(18), k.dp(18), Path.Direction.CW);
            c.clipPath(shape);
        }
        c.drawColor(k.surface2);
        if (isEmpty()) return;
        double x0 = 1, x1 = 0, y0 = 1, y1 = 0;
        List<double[]> all = new ArrayList<>();
        if (me != null && (frameMe || whole || pet == null)) all.add(me);
        if (pet != null) all.add(pet);
        if (!live || whole || all.isEmpty()) {
            all.addAll(track);
            for (Pin pin : pins) all.add(new double[]{pin.lat, pin.lon});
            // « Tout voir » : les zones entières. Sans rien d'autre à montrer, elles servent aussi de repère.
            if (live && (whole || all.isEmpty())) {
                for (Zone z : zones) {
                    double dLat = z.radius / 111_320, dLon = dLat / Math.cos(Math.toRadians(z.lat));
                    all.add(new double[]{z.lat - dLat, z.lon - dLon});
                    all.add(new double[]{z.lat + dLat, z.lon + dLon});
                }
            }
        }
        for (double[] pt : all) {
            double x = worldX(pt[1]), y = worldY(pt[0]);
            x0 = Math.min(x0, x); x1 = Math.max(x1, x);
            y0 = Math.min(y0, y); y1 = Math.max(y1, y);
        }
        float pad = k.dp(34);
        double tile = k.dp(256);
        double free = Math.max(k.dp(60), getHeight() - 2 * pad - padTop - padBottom);
        double fit = Math.min((getWidth() - 2 * pad) / Math.max(x1 - x0, 1e-9), free / Math.max(y1 - y0, 1e-9));
        double world = Math.min(fit, tile * Math.pow(2, background == SATELLITE ? 17.5 : 17));
        double ox = (x0 + x1) / 2 * world - getWidth() / 2.0, oy = (y0 + y1) / 2 * world - (getHeight() + padTop - padBottom) / 2.0;
        if (manual) {
            world = camWorld;
            ox = camX * world - getWidth() / 2.0;
            oy = camY * world - getHeight() / 2.0;
        } else {
            camX = (ox + getWidth() / 2.0) / world;
            camY = (oy + getHeight() / 2.0) / world;
        }
        drawnWorld = world;

        if (background != NONE) drawTiles(c, world, ox, oy, tile);
        for (Zone z : zones) drawZone(c, z, world, ox, oy);
        zoneLabels(c, world, ox, oy);

        if (petTrack.size() > 1) {
            p.setStyle(Paint.Style.STROKE);
            p.setStrokeCap(Paint.Cap.ROUND);
            p.setStrokeWidth(k.dp(3));
            p.setColor(k.warn);
            p.setPathEffect(new DashPathEffect(new float[]{k.dp(3), k.dp(7)}, 0));
            c.drawPath(line(petTrack, pet, world, ox, oy), p);
            p.setPathEffect(null);
            p.setStyle(Paint.Style.FILL);
        }
        if (track.size() > 1 || track.size() == 1 && me != null) {
            Path path = line(track, me, world, ox, oy);
            p.setStyle(Paint.Style.STROKE);
            p.setStrokeJoin(Paint.Join.ROUND);
            p.setStrokeCap(Paint.Cap.ROUND);
            p.setStrokeWidth(k.dp(8));
            p.setColor(k.dark ? 0xCC000000 : 0xE6FFFFFF);
            c.drawPath(path, p);
            p.setStrokeWidth(k.dp(4.5f));
            p.setColor(k.accent);
            c.drawPath(path, p);
            p.setStyle(Paint.Style.FILL);
            dot(c, track.get(0), world, ox, oy, k.good);
            if (!live) dot(c, track.get(track.size() - 1), world, ox, oy, k.bad);
        }
        p.setTextAlign(Paint.Align.CENTER);
        for (Pin pin : pins) {
            float x = (float) (worldX(pin.lon) * world - ox), y = (float) (worldY(pin.lat) * world - oy);
            p.setColor(k.accent);
            c.drawCircle(x, y, k.dp(14), p);
            p.setColor(k.surface);
            c.drawCircle(x, y, k.dp(12), p);
            p.setColor(k.text);
            p.setFakeBoldText(true);
            p.setTextSize(k.dp(13));
            c.drawText(pin.label, x, y - (p.ascent() + p.descent()) / 2, p);
            p.setFakeBoldText(false);
        }
        if (me != null) drawMe(c, world, ox, oy);
        if (pet != null) drawPet(c, world, ox, oy);
        if (background != NONE) {
            String credit = background == SATELLITE ? "© IGN" + (streetsUsed ? " · © OpenStreetMap" : "") : "© OpenStreetMap";
            p.setTextSize(k.dp(10));
            p.setTextAlign(Paint.Align.LEFT);
            float w = p.measureText(credit);
            p.setColor(Kit.alpha(k.surface, 0xCC));
            float base = getHeight() - padBottom;
            // En plein écran, à gauche : les boutons flottants occupent la droite.
            float left = fullScreen ? k.dp(12) : getWidth() - w - k.dp(10);
            c.drawRect(left, base - k.dp(17), left + w + k.dp(10), base, p);
            p.setColor(k.muted);
            c.drawText(credit, left + k.dp(5), base - k.dp(5), p);
        }
    }

    private static Path line(List<double[]> points, double[] end, double world, double ox, double oy) {
        Path path = new Path();
        for (int i = 0; i < points.size(); i++) {
            float x = (float) (worldX(points.get(i)[1]) * world - ox), y = (float) (worldY(points.get(i)[0]) * world - oy);
            if (i == 0) path.moveTo(x, y); else path.lineTo(x, y);
        }
        if (end != null) path.lineTo((float) (worldX(end[1]) * world - ox), (float) (worldY(end[0]) * world - oy));
        return path;
    }

    private int zoneColor(Zone z) { return background == SATELLITE ? z.home ? 0xFF4DE38A : 0xFF4FD8FF : z.home ? k.good : k.accent; }

    private float radius(double meters, double lat, double world) {
        return (float) (meters * world / (40_075_017 * Math.cos(Math.toRadians(lat))));
    }

    private void drawZone(Canvas c, Zone z, double world, double ox, double oy) {
        float x = (float) (worldX(z.lon) * world - ox), y = (float) (worldY(z.lat) * world - oy), r = Math.max(k.dp(5), radius(z.radius, z.lat, world));
        if (x + r < 0 || y + r < 0 || x - r > getWidth() || y - r > getHeight()) return;
        int color = zoneColor(z);
        p.setStyle(Paint.Style.FILL);
        p.setColor(Kit.alpha(color, 0x38));
        c.drawCircle(x, y, r, p);
        p.setStyle(Paint.Style.STROKE);
        if (background == SATELLITE) {
            // Liseré sombre : le cercle reste lisible sur une photo claire.
            p.setStrokeWidth(k.dp(4.5f));
            p.setColor(0x80000000);
            c.drawCircle(x, y, r, p);
        }
        p.setStrokeWidth(k.dp(2.5f));
        p.setColor(color);
        c.drawCircle(x, y, r, p);
        p.setStyle(Paint.Style.FILL);
    }

    /** Noms au-dessus des cercles, sans chevauchement : la maison d'abord, puis les plus grands. */
    private void zoneLabels(Canvas c, double world, double ox, double oy) {
        if (height > 0 && height < 150) return;
        List<Zone> order = new ArrayList<>(zones);
        order.sort((a, b) -> a.home != b.home ? a.home ? -1 : 1 : Double.compare(b.radius, a.radius));
        List<RectF> taken = new ArrayList<>();
        if (pet != null) {
            float px = (float) (worldX(pet[1]) * world - ox), py = (float) (worldY(pet[0]) * world - oy), b = k.dp(fullScreen ? 24 : 19);
            taken.add(new RectF(px - b, py - 2 * b - k.dp(battery >= 0 ? 23 : 9), px + b, py));
        }
        p.setStyle(Paint.Style.FILL);
        p.setTextAlign(Paint.Align.CENTER);
        p.setFakeBoldText(true);
        p.setTextSize(k.dp(12));
        for (Zone z : order) {
            float x = (float) (worldX(z.lon) * world - ox), y = (float) (worldY(z.lat) * world - oy), r = Math.max(k.dp(5), radius(z.radius, z.lat, world));
            float half = p.measureText(z.name) / 2 + k.dp(9), top = y - r - k.dp(28);
            RectF box = new RectF(x - half, top, x + half, top + k.dp(23));
            if (box.right < 0 || box.left > getWidth() || box.bottom < 0 || box.top > getHeight()) continue;
            // Place prise (bulle de l'animal, autre nom) : on essaie sous le cercle.
            if (!free(taken, box)) box.offset(0, 2 * r + k.dp(33));
            if (!free(taken, box)) continue;
            taken.add(box);
            p.setColor(background == SATELLITE ? 0xD9101820 : Kit.alpha(k.surface, 0xE6));
            c.drawRoundRect(box, k.dp(12), k.dp(12), p);
            p.setColor(background == SATELLITE ? 0xFFFFFFFF : k.text);
            c.drawText(z.name, x, box.centerY() - (p.ascent() + p.descent()) / 2, p);
        }
        p.setFakeBoldText(false);
    }

    private static boolean free(List<RectF> taken, RectF box) {
        for (RectF t : taken) if (RectF.intersects(t, box)) return false;
        return true;
    }

    /** Point bleu du téléphone, avec le cercle de précision. */
    private void drawMe(Canvas c, double world, double ox, double oy) {
        float x = (float) (worldX(me[1]) * world - ox), y = (float) (worldY(me[0]) * world - oy);
        float r = (float) (meAccuracy * world / (40_075_017 * Math.cos(Math.toRadians(me[0]))));
        p.setStyle(Paint.Style.FILL);
        if (r > k.dp(12)) {
            p.setColor(0x332979FF);
            c.drawCircle(x, y, r, p);
        }
        p.setColor(0x40000000);
        c.drawCircle(x, y + k.dp(1), k.dp(12), p);
        p.setColor(0xFFFFFFFF);
        c.drawCircle(x, y, k.dp(11), p);
        p.setColor(0xFF2979FF);
        c.drawCircle(x, y, k.dp(8), p);
    }

    /** Photo de l'animal (ou son émoji) dans une bulle posée sur sa position. */
    private void drawPet(Canvas c, double world, double ox, double oy) {
        float x = (float) (worldX(pet[1]) * world - ox), y = (float) (worldY(pet[0]) * world - oy);
        float r = k.dp(fullScreen ? 24 : 19), cy = y - r - k.dp(9);
        float around = radius(petAccuracy, pet[0], world);
        p.setStyle(Paint.Style.FILL);
        if (around > k.dp(14)) {
            p.setColor(Kit.alpha(k.warn, 0x33));
            c.drawCircle(x, y, around, p);
        }
        Path tip = new Path();
        tip.moveTo(x - k.dp(8), cy + r - k.dp(4));
        tip.lineTo(x + k.dp(8), cy + r - k.dp(4));
        tip.lineTo(x, y);
        tip.close();
        p.setStyle(Paint.Style.FILL);
        p.setColor(k.warn);
        c.drawPath(tip, p);
        c.drawCircle(x, cy, r, p);
        p.setColor(k.surface);
        c.drawCircle(x, cy, r - k.dp(3), p);
        if (petPhoto != null) {
            float in = r - k.dp(3);
            c.drawBitmap(petPhoto, null, new RectF(x - in, cy - in, x + in, cy + in), tilePaintPlain);
        } else {
            p.setColor(0xFF000000);
            p.setTextAlign(Paint.Align.CENTER);
            p.setTextSize(r);
            c.drawText(petLabel, x, cy - (p.ascent() + p.descent()) / 2, p);
        }
        if (battery >= 0) drawBattery(c, x, cy - r - k.dp(3));
    }

    /** Étiquette « 95 % » avec une petite pile, à cheval sur le haut de la bulle. */
    private void drawBattery(Canvas c, float x, float y) {
        int color = battery <= 15 ? k.bad : battery <= 35 ? k.warn : k.good;
        String label = battery + " %";
        p.setTextSize(k.dp(12));
        p.setFakeBoldText(true);
        p.setTextAlign(Paint.Align.LEFT);
        float cell = k.dp(16), h = k.dp(10), gap = k.dp(5), wide = cell + gap + p.measureText(label);
        float left = x - wide / 2, half = k.dp(10.5f);
        RectF box = new RectF(left - k.dp(8), y - half, left + wide + k.dp(8), y + half);
        p.setStyle(Paint.Style.FILL);
        p.setColor(k.surface);
        c.drawRoundRect(box, half, half, p);
        p.setStyle(Paint.Style.STROKE);
        p.setStrokeWidth(k.dp(1.5f));
        p.setColor(color);
        c.drawRoundRect(box, half, half, p);
        c.drawRoundRect(new RectF(left, y - h / 2, left + cell - k.dp(2), y + h / 2), k.dp(2), k.dp(2), p);
        p.setStyle(Paint.Style.FILL);
        c.drawRect(left + cell - k.dp(1), y - k.dp(2), left + cell + k.dp(1), y + k.dp(2), p);
        float full = cell - k.dp(6);
        c.drawRect(left + k.dp(2), y - h / 2 + k.dp(2), left + k.dp(2) + Math.max(k.dp(1), full * Math.min(battery, 100) / 100f), y + h / 2 - k.dp(2), p);
        p.setColor(k.text);
        c.drawText(label, left + cell + gap, y - (p.ascent() + p.descent()) / 2, p);
        p.setFakeBoldText(false);
    }

    private void dot(Canvas c, double[] pt, double world, double ox, double oy, int color) {
        float x = (float) (worldX(pt[1]) * world - ox), y = (float) (worldY(pt[0]) * world - oy);
        p.setColor(k.surface);
        c.drawCircle(x, y, k.dp(8), p);
        p.setColor(color);
        c.drawCircle(x, y, k.dp(5.5f), p);
    }

    private void drawTiles(Canvas c, double world, double ox, double oy, double tile) {
        // Un niveau de plus que l'échelle : image nette sur les écrans denses.
        boolean photo = background == SATELLITE;
        streetsUsed = false;
        int z = (int) Math.max(2, Math.min(photo ? 19 : 18, Math.round(Math.log(world / tile) / Math.log(2)) + 1));
        int count = 1 << z;
        double size = world / count;
        RectF dst = new RectF();
        for (int ty = (int) Math.max(0, Math.floor(oy / size)); ty < count && ty * size - oy < getHeight(); ty++) {
            for (int tx = (int) Math.max(0, Math.floor(ox / size)); tx < count && tx * size - ox < getWidth(); tx++) {
                String street = z + "/" + tx + "/" + ty, key = photo ? PHOTO + street : street;
                // Hors de France, l'IGN n'a pas de photo : les rues prennent la place.
                boolean fallback = photo && failed.contains(key) && z <= 18;
                if (fallback) { key = street; streetsUsed = true; }
                Bitmap b = MEMORY.get(key);
                if (b == null) { load(key); continue; }
                float left = (float) (tx * size - ox), top = (float) (ty * size - oy);
                dst.set(left, top, left + (float) size + 1, top + (float) size + 1);
                c.drawBitmap(b, null, dst, photo && !fallback ? tilePaintPlain : tilePaint);
            }
        }
    }

    private void load(String key) {
        if (failed.contains(key)) return;
        synchronized (LOADING) {
            if (!LOADING.add(key)) { postInvalidateDelayed(400); return; }
        }
        File dir = new File(k.a.getCacheDir(), "tiles");
        String agent = k.a.getPackageName() + " (+https://github.com/Dujonkev)";
        LOADER.execute(() -> {
            Bitmap b = null;
            try { b = fetch(dir, key, agent); } catch (Exception ignored) { }
            final Bitmap got = b;
            synchronized (LOADING) { LOADING.remove(key); }
            if (got != null) MEMORY.put(key, got);
            post(() -> {
                if (got == null) failed.add(key);
                invalidate();
            });
        });
    }

    private static Bitmap fetch(File dir, String key, String agent) throws Exception {
        boolean photo = key.startsWith(PHOTO);
        File file = new File(dir, key.replace('/', '_') + (photo ? ".jpg" : ".png"));
        boolean fresh = file.exists() && System.currentTimeMillis() - file.lastModified() < KEEP_MS;
        byte[] bytes = null;
        if (!fresh) {
            HttpURLConnection c = (HttpURLConnection) new URL(photo ? photoUrl(key) : tiles + "/" + key + ".png").openConnection();
            try {
                c.setConnectTimeout(8_000);
                c.setReadTimeout(10_000);
                c.setRequestProperty("User-Agent", agent);
                if (c.getResponseCode() == 200) bytes = readAll(c.getInputStream());
            } catch (java.io.IOException e) {
                bytes = null;
            } finally { c.disconnect(); }
            if (bytes != null) {
                //noinspection ResultOfMethodCallIgnored
                dir.mkdirs();
                trim(dir);
                try (FileOutputStream out = new FileOutputStream(file)) { out.write(bytes); }
            }
        }
        if (bytes == null) {
            if (!file.exists()) return null;
            bytes = readAll(new FileInputStream(file));
        }
        return BitmapFactory.decodeByteArray(bytes, 0, bytes.length);
    }

    private static String photoUrl(String key) {
        String[] q = key.substring(PHOTO.length()).split("/");
        return photos + "&TILEMATRIX=" + q[0] + "&TILECOL=" + q[1] + "&TILEROW=" + q[2];
    }

    private static synchronized void trim(File dir) {
        File[] files = dir.listFiles();
        if (files == null || files.length < MAX_FILES) return;
        java.util.Arrays.sort(files, (a, b) -> Long.compare(a.lastModified(), b.lastModified()));
        //noinspection ResultOfMethodCallIgnored
        for (int i = 0; i < files.length / 3; i++) files[i].delete();
    }

    private static byte[] readAll(InputStream in) throws java.io.IOException {
        try (InputStream i = in) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = i.read(buf)) > 0) out.write(buf, 0, n);
            return out.toByteArray();
        }
    }
}
