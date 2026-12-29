/* Pet Manager Card v2 — Home Assistant Lovelace dashboard for pet care & walks.
 *
 * - Auto-localized (FR / EN) from hass.language
 * - Full paginated history via pet_manager.get_events (fallback to sensor attribute)
 * - Inline SVG weight trend sparkline
 * - Interactive local Leaflet 1.9.4 walk map via pet_manager.get_walk_track
 * - Copyable & printable Veterinary Summary via pet_manager.export_summary
 */
const PM_VERSION = "0.14.0";
const PAGE_SIZE = 30;
const LEAFLET_JS_URL = "/pet_manager/vendor/leaflet.js";
const LEAFLET_CSS_URL = "/pet_manager/vendor/leaflet.css";

const LOG_TYPES = {
  weight: { service: "log_weight", field: "weight_kg", unit: "kg", step: "0.1", max: "200" },
  meal: { service: "log_meal", field: "amount_g", unit: "g", step: "1", max: "5000" },
  water: { service: "log_water", field: "amount_ml", unit: "ml", step: "1", max: "10000" },
};

const TYPE_ICONS = {
  weight: "⚖️",
  meal: "🍽️",
  water: "💧",
  health_event: "🩺",
  walk: "🐾",
  pee: "💦",
  poop: "💩",
};

const I18N = {
  fr: {
    locale: "fr-FR",
    pet_id_required: "pet_id est obligatoire (ex. pet_id: my_pet)",
    missing_entities: (pet) =>
      `Aucune entité Pet Manager trouvée pour pet_id « ${pet} ». Vérifiez l'identifiant dans la configuration de la carte.`,
    types: {
      weight: "Poids",
      meal: "Repas",
      water: "Eau",
      health_event: "Soin",
      walk: "Promenade",
      pee: "Pipi",
      poop: "Caca",
    },
    species: { dog: "Chien", cat: "Chat", other: "Animal" },
    categories: [
      ["vaccine", "Vaccin"],
      ["medication", "Médicament"],
      ["deworming", "Vermifuge"],
      ["antiparasitic", "Antiparasitaire"],
      ["vet_visit", "Vétérinaire"],
      ["examination", "Examen"],
      ["other", "Autre"],
    ],
    born_on: "Né(e) le",
    pet_profile: "Profil animal",
    stat_weight: "Poids (kg)",
    stat_meals: "Repas aujourd'hui",
    stat_walks: "Promenades aujourd'hui",
    stat_care: "Soins à suivre",
    weight_trend: "Évolution du poids",
    health_reminders: "🩺 Santé et rappels",
    add_btn: "+ Ajouter",
    overdue_alert: (n) => `⚠ ${n} soin(s) en retard`,
    no_care: "✓ Aucun rappel de soin à venir",
    care_done_btn: "✓ Fait",
    care_done_title: "Marquer comme fait",
    every_n_days: (n) => `Tous les ${n} jours`,
    walk_heading: "🐕 Promenade",
    walk_active_pill: "En cours",
    walk_idle_pill: "À l'arrêt",
    walk_active_label: "Promenade en cours",
    walk_idle_label: "Aucune promenade active",
    since: "Depuis",
    last_potty_line: (pee, poop) => `Dernier pipi ${pee} · dernier caca ${poop}`,
    start_walk: "▶ Démarrer",
    end_walk: "■ Terminer la promenade",
    map_btn: "🗺️ Carte",
    quick_actions: "Actions rapides",
    new_measure: "Nouvelle mesure",
    new_care: "Nouveau soin",
    edit_event: "Modifier l'événement",
    type_label: "Type",
    quantity_label: "Quantité",
    value_label: "Valeur",
    category_label: "Catégorie",
    title_label: "Intitulé",
    due_date_label: "Échéance",
    repeat_label: "Répéter tous les (jours)",
    repeat_placeholder: "Ex. 90",
    details_label: "Détails",
    note_label: "Note",
    save_btn: "Enregistrer",
    save_care_btn: "Enregistrer le soin",
    cancel_btn: "Annuler",
    close_btn: "Fermer",
    connected_devices: (n) => `Équipements connectés (${n})`,
    no_devices: "Aucun équipement associé.",
    unavailable: "Indisponible",
    journal_heading: "Journal d'activité",
    entries_count: (n) => `${n} entrée(s)`,
    search_placeholder: "Rechercher dans le journal…",
    filter_all: "Tout",
    filter_care: "Soins",
    filter_walks: "Promenades",
    no_filter_results: "Aucun résultat pour ce filtre.",
    no_activity: "Aucune activité enregistrée pour le moment.",
    show_more: (n) => `Afficher plus (${n} restante(s))`,
    due_prefix: "échéance",
    profile_mgmt: "Gestion du profil",
    edit_profile: "Modifier le profil",
    delete_profile: "Supprimer le profil",
    name_label: "Nom",
    species_label: "Espèce",
    breed_label: "Race",
    birth_date_label: "Date de naissance",
    current_weight_label: "Poids actuel (kg)",
    photo_label: "Photo",
    vet_summary_btn: "📋 Résumé véto",
    vet_summary_title: "Résumé vétérinaire",
    copy_btn: "📋 Copier",
    print_btn: "🖨️ Imprimer",
    copied_toast: "Résumé copié dans le presse-papiers",
    copy_err: "Impossible de copier",
    summary_err: "Impossible de générer le résumé",
    walk_map_title: "Carte de la promenade",
    map_no_gps: "Aucune coordonnée GPS enregistrée pour cette promenade.",
    map_load_err: "Impossible de charger la carte",
    map_start: "Départ",
    map_end: "Arrivée",
    map_live: "En direct",
    map_pet: "Collier",
    confirm_end_walk: "Terminer cette promenade ?",
    confirm_delete_event: "Supprimer définitivement cet événement ?",
    confirm_delete_profile: "Supprimer ce profil et tout son historique ? Cette action est irréversible.",
    toast_walk_started: "Promenade démarrée",
    toast_walk_ended: "Promenade terminée",
    toast_pee: "Pipi enregistré",
    toast_poop: "Caca enregistré",
    toast_care_done: "Soin marqué comme fait",
    toast_deleted: "Événement supprimé",
    toast_saved: "Mesure enregistrée",
    toast_care_saved: "Soin enregistré",
    toast_edited: "Événement modifié",
    toast_profile_updated: "Profil mis à jour",
    err_start: "Impossible de démarrer",
    err_end: "Impossible de terminer",
    err_log: "Enregistrement impossible",
    err_care_done: "Impossible de valider le soin",
    err_delete: "Suppression impossible",
    err_save: "Impossible d'enregistrer",
    err_save_care: "Impossible d'enregistrer le soin",
    err_edit: "Modification impossible",
    err_profile: "Impossible de modifier le profil",
    err_invalid_qty: "Quantité invalide.",
    err_invalid_val: "Valeur invalide.",
    err_invalid_repeat: "Récurrence invalide.",
    err_not_image: "Le fichier doit être une image.",
    ago_min: (m) => `il y a ${m} min`,
    ago_h: (h, m) => `il y a ${h} h ${String(m).padStart(2, "0")}`,
    ago_d: (d) => `il y a ${d} j`,
    csv_headers: [
      "Date", "Type", "Intitulé", "Valeur", "Unité", "Échéance", "Fait",
      "Durée (min)", "Distance (m)", "Pipi", "Caca", "Note",
    ],
    yes: "oui",
    no: "non",
    edit_aria: "Modifier",
    delete_aria: "Supprimer",
    map_aria: "Voir la carte",
  },
  en: {
    locale: "en-US",
    pet_id_required: "pet_id is required (e.g. pet_id: my_pet)",
    missing_entities: (pet) =>
      `No Pet Manager entities found for pet_id "${pet}". Check the identifier in the card configuration.`,
    types: {
      weight: "Weight",
      meal: "Meal",
      water: "Water",
      health_event: "Care",
      walk: "Walk",
      pee: "Pee",
      poop: "Poop",
    },
    species: { dog: "Dog", cat: "Cat", other: "Pet" },
    categories: [
      ["vaccine", "Vaccine"],
      ["medication", "Medication"],
      ["deworming", "Deworming"],
      ["antiparasitic", "Antiparasitic"],
      ["vet_visit", "Vet visit"],
      ["examination", "Examination"],
      ["other", "Other"],
    ],
    born_on: "Born",
    pet_profile: "Pet profile",
    stat_weight: "Weight (kg)",
    stat_meals: "Meals today",
    stat_walks: "Walks today",
    stat_care: "Pending care",
    weight_trend: "Weight trend",
    health_reminders: "🩺 Health & reminders",
    add_btn: "+ Add",
    overdue_alert: (n) => `⚠ ${n} overdue care item(s)`,
    no_care: "✓ No upcoming care reminders",
    care_done_btn: "✓ Done",
    care_done_title: "Mark as done",
    every_n_days: (n) => `Every ${n} days`,
    walk_heading: "🐕 Walk",
    walk_active_pill: "In progress",
    walk_idle_pill: "Idle",
    walk_active_label: "Walk in progress",
    walk_idle_label: "No active walk",
    since: "Since",
    last_potty_line: (pee, poop) => `Last pee ${pee} · last poop ${poop}`,
    start_walk: "▶ Start",
    end_walk: "■ End walk",
    map_btn: "🗺️ Map",
    quick_actions: "Quick actions",
    new_measure: "New measurement",
    new_care: "New care event",
    edit_event: "Edit event",
    type_label: "Type",
    quantity_label: "Amount",
    value_label: "Value",
    category_label: "Category",
    title_label: "Title",
    due_date_label: "Due date",
    repeat_label: "Repeat every (days)",
    repeat_placeholder: "e.g. 90",
    details_label: "Details",
    note_label: "Note",
    save_btn: "Save",
    save_care_btn: "Save care",
    cancel_btn: "Cancel",
    close_btn: "Close",
    connected_devices: (n) => `Connected devices (${n})`,
    no_devices: "No linked devices.",
    unavailable: "Unavailable",
    journal_heading: "Activity journal",
    entries_count: (n) => `${n} entry(ies)`,
    search_placeholder: "Search journal…",
    filter_all: "All",
    filter_care: "Care",
    filter_walks: "Walks",
    no_filter_results: "No entries match this filter.",
    no_activity: "No activity recorded yet.",
    show_more: (n) => `Show more (${n} remaining)`,
    due_prefix: "due",
    profile_mgmt: "Profile management",
    edit_profile: "Edit profile",
    delete_profile: "Delete profile",
    name_label: "Name",
    species_label: "Species",
    breed_label: "Breed",
    birth_date_label: "Date of birth",
    current_weight_label: "Current weight (kg)",
    photo_label: "Photo",
    vet_summary_btn: "📋 Vet summary",
    vet_summary_title: "Veterinary summary",
    copy_btn: "📋 Copy",
    print_btn: "🖨️ Print",
    copied_toast: "Summary copied to clipboard",
    copy_err: "Unable to copy",
    summary_err: "Unable to generate summary",
    walk_map_title: "Walk map",
    map_no_gps: "No GPS coordinates were recorded for this walk.",
    map_load_err: "Unable to load map",
    map_start: "Start",
    map_end: "Finish",
    map_live: "Live",
    map_pet: "Collar",
    confirm_end_walk: "End this walk?",
    confirm_delete_event: "Permanently delete this event?",
    confirm_delete_profile: "Delete this profile and its entire history? This cannot be undone.",
    toast_walk_started: "Walk started",
    toast_walk_ended: "Walk ended",
    toast_pee: "Pee logged",
    toast_poop: "Poop logged",
    toast_care_done: "Care marked as done",
    toast_deleted: "Event deleted",
    toast_saved: "Measurement saved",
    toast_care_saved: "Care saved",
    toast_edited: "Event updated",
    toast_profile_updated: "Profile updated",
    err_start: "Unable to start walk",
    err_end: "Unable to end walk",
    err_log: "Unable to log",
    err_care_done: "Unable to complete care",
    err_delete: "Unable to delete",
    err_save: "Unable to save",
    err_save_care: "Unable to save care",
    err_edit: "Unable to update",
    err_profile: "Unable to update profile",
    err_invalid_qty: "Invalid amount.",
    err_invalid_val: "Invalid value.",
    err_invalid_repeat: "Invalid repeat interval.",
    err_not_image: "File must be an image.",
    ago_min: (m) => `${m} min ago`,
    ago_h: (h, m) => `${h}h ${String(m).padStart(2, "0")}m ago`,
    ago_d: (d) => `${d}d ago`,
    csv_headers: [
      "Date", "Type", "Title", "Value", "Unit", "Due date", "Done",
      "Duration (min)", "Distance (m)", "Pee", "Poop", "Note",
    ],
    yes: "yes",
    no: "no",
    edit_aria: "Edit",
    delete_aria: "Delete",
    map_aria: "View map",
  },
};

let _leafletPromise = null;
function loadLeaflet() {
  if (window.L) return Promise.resolve(window.L);
  if (_leafletPromise) return _leafletPromise;
  _leafletPromise = new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[src="${LEAFLET_JS_URL}"]`);
    if (existing) {
      existing.addEventListener("load", () => resolve(window.L), { once: true });
      existing.addEventListener("error", () => reject(new Error("Leaflet load error")), { once: true });
      return;
    }
    const script = document.createElement("script");
    script.src = LEAFLET_JS_URL;
    script.async = true;
    script.onload = () => (window.L ? resolve(window.L) : reject(new Error("Leaflet unavailable")));
    script.onerror = () => reject(new Error("Leaflet script failed to load"));
    document.head.appendChild(script);
  });
  return _leafletPromise;
}

class PetManagerCard extends HTMLElement {
  setConfig(config) {
    if (!config || !config.pet_id) throw new Error("pet_id is required (e.g. pet_id: my_pet)");
    this.config = { ...config };
    this._sig = null;
    this._eventsSig = null;
    this._fetchedRecords = null;
    this._limit = PAGE_SIZE;
    if (this._built) this._update();
  }

  _lang() {
    const raw = (this._hass?.language || navigator.language || "en").toLowerCase();
    return raw.startsWith("fr") ? "fr" : "en";
  }

  _t() {
    return I18N[this._lang()] || I18N.en;
  }

  set hass(value) {
    this._hass = value;
    const lang = this._lang();
    if (!this._built || this._builtLang !== lang) {
      this._destroyMap();
      this._build(lang);
      this._sig = null;
    }
    const found = this._collect();
    const sig = [found.profile, found.events, found.walk, found.photo, ...found.shared];
    if (this._sig && sig.length === this._sig.length && sig.every((s, i) => s === this._sig[i])) {
      return;
    }
    const eventsChanged = found.events !== this._eventsSig;
    this._sig = sig;
    this._eventsSig = found.events;
    this._found = found;
    this._update();
    if (eventsChanged && found.events) {
      this._fetchFullEvents();
    }
  }

  get hass() {
    return this._hass;
  }
  getCardSize() {
    return 10;
  }
  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }
  static getStubConfig() {
    return { pet_id: "my_pet" };
  }
  static getConfigForm() {
    return {
      schema: [
        { name: "pet_id", required: true, selector: { text: {} } },
        { name: "title", selector: { text: {} } },
      ],
    };
  }

  connectedCallback() {
    if (!this._timer) this._timer = setInterval(() => this._tickWalk(), 30000);
  }
  disconnectedCallback() {
    clearInterval(this._timer);
    this._timer = null;
    this._destroyMap();
  }

  /* ---------- Utilities ---------- */
  esc(value) {
    return String(value ?? "").replace(
      /[&<>"']/g,
      (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]
    );
  }
  parseDate(value) {
    if (!value) return null;
    const d = /^\d{4}-\d{2}-\d{2}$/.test(String(value))
      ? new Date(value + "T00:00:00")
      : new Date(value);
    return Number.isNaN(d.getTime()) ? null : d;
  }
  date(value, options = {}) {
    if (!value) return "—";
    const d = this.parseDate(value);
    return d ? d.toLocaleDateString(this._t().locale, options) : String(value);
  }
  dateTime(value) {
    return this.date(value, {
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }
  distance(meters) {
    const m = Number(meters) || 0;
    return m >= 1000
      ? `${(m / 1000).toLocaleString(this._t().locale, { maximumFractionDigits: 2 })} km`
      : `${Math.round(m)} m`;
  }
  ago(value) {
    const t = this._t();
    const d = this.parseDate(value);
    if (!d) return "—";
    const min = Math.max(0, Math.floor((Date.now() - d.getTime()) / 60000));
    if (min < 60) return t.ago_min(min);
    const h = Math.floor(min / 60);
    return h < 48 ? t.ago_h(h, min % 60) : t.ago_d(Math.floor(h / 24));
  }
  duration(seconds) {
    const s = Math.max(0, Math.round(Number(seconds) || 0));
    if (s < 60) return s ? `${s} s` : "< 1 min";
    const m = Math.round(s / 60);
    return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}`;
  }
  toast(message) {
    this.dispatchEvent(
      new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true })
    );
  }
  call(service, data = {}) {
    return this._hass.callService("pet_manager", service, {
      pet_id: this.config.pet_id,
      ...data,
    });
  }
  async callWithResponse(service, data = {}) {
    const res = await this._hass.callWS({
      type: "call_service",
      domain: "pet_manager",
      service,
      service_data: { pet_id: this.config.pet_id, ...data },
      return_response: true,
    });
    return res?.response || res;
  }
  async run(button, action, errorPrefix, success) {
    if (button) button.disabled = true;
    try {
      await action();
      if (success) this.toast(success);
      return true;
    } catch (err) {
      this.toast(`${errorPrefix}: ${err?.message || err}`);
      return false;
    } finally {
      if (button && button.isConnected) button.disabled = false;
    }
  }
  async photo(file) {
    if (!file) return undefined;
    if (!file.type.startsWith("image/")) throw new Error(this._t().err_not_image);
    const img = new Image();
    const url = URL.createObjectURL(file);
    try {
      img.src = url;
      await img.decode();
      const scale = Math.min(1, 640 / Math.max(img.width, img.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(img.width * scale);
      canvas.height = Math.round(img.height * scale);
      canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
      return canvas.toDataURL("image/jpeg", 0.78);
    } finally {
      URL.revokeObjectURL(url);
    }
  }
  $(id) {
    return this.shadowRoot.getElementById(id);
  }

  /* ---------- Entity Discovery & Full History Fetch ---------- */
  _collect() {
    const pet = this.config.pet_id;
    const all = this._hass.states;
    const cfg = this.config;
    let profile = cfg.profile_entity ? all[cfg.profile_entity] : null;
    let events = cfg.events_entity ? all[cfg.events_entity] : null;
    let walk = cfg.walk_entity ? all[cfg.walk_entity] : null;
    let photo = cfg.photo_entity ? all[cfg.photo_entity] : null;
    const shared = [];
    const sharedIds =
      Array.isArray(cfg.shared_entities) && cfg.shared_entities.length
        ? cfg.shared_entities
        : null;
    for (const id in all) {
      const s = all[id];
      const a = s.attributes || {};
      if (a.pet_id === pet) {
        if (!photo && id.startsWith("image.")) photo = s;
        else if (!profile && "species" in a) profile = s;
        else if (!events && Array.isArray(a.records)) events = s;
        else if (!walk && "walk_active" in a) walk = s;
      } else if (!sharedIds && a.pet_manager_pet_id === pet && a.source_entity) {
        shared.push(s);
      }
    }
    if (!walk) {
      walk = all[`sensor.${pet}_current_walk`] || all[`sensor.${pet}_promenade_en_cours`] || null;
    }
    if (sharedIds) sharedIds.forEach((id) => all[id] && shared.push(all[id]));
    return { profile, events, walk, photo, shared };
  }

  async _fetchFullEvents() {
    if (!this._hass?.callWS || !this.config?.pet_id) return;
    const token = ++this._fetchSeq || (this._fetchSeq = 1);
    try {
      const res = await this.callWithResponse("get_events", { limit: 1000 });
      if (token !== this._fetchSeq) return;
      if (Array.isArray(res?.events)) {
        this._fetchedRecords = res.events;
        this._update();
      }
    } catch (_err) {
      // Fallback gracefully to sensor attribute records
    }
  }

  _walkInfo() {
    const w = this._found?.walk;
    const a = w?.attributes || {};
    const active =
      a.walk_active !== undefined
        ? Boolean(a.walk_active)
        : w?.state === "active" || w?.state === "En cours";
    const events = Array.isArray(a.events) ? a.events : [];
    return {
      active,
      startedAt: a.started_at || null,
      pee: events.filter((x) => x.type === "pee").length,
      poop: events.filter((x) => x.type === "poop").length,
      gps: events.filter((x) => x.latitude != null).length,
      distance: Number(a.distance_m) || 0,
    };
  }

  /* ---------- Build Static DOM Shell ---------- */
  _build(lang) {
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    const t = I18N[lang] || I18N.en;
    this._builtLang = lang;
    this.shadowRoot.innerHTML = `
      <link rel="stylesheet" href="${LEAFLET_CSS_URL}">
      <style>
        :host{display:block;color:var(--primary-text-color)}
        *{box-sizing:border-box}
        ha-card{padding:16px;overflow:hidden}
        button{font:inherit;cursor:pointer;color:inherit}
        button:disabled{opacity:.42;cursor:not-allowed}
        .hero{display:flex;align-items:center;gap:14px;padding:18px;margin:-16px -16px 16px;background:linear-gradient(135deg,#0b7f92,#5445c9);color:#fff}
        .hero .muted,.hero .sub{color:#ffffffe0}.hero .pill{background:#ffffff33;color:#fff;font-size:12.5px;font-weight:600}
        .avatar{width:82px;height:82px;flex:0 0 82px;border-radius:50%;object-fit:cover;background:var(--secondary-background-color);border:3px solid #ffffffb0;box-shadow:0 4px 16px #0002;display:grid;place-items:center;font-size:30px}
        h2{font-size:23px;line-height:1.2;margin:0 0 5px}
        .muted,small{color:var(--secondary-text-color)}
        .sub{font-size:13px}
        .pill{display:inline-flex;align-items:center;margin-top:7px;padding:4px 9px;border-radius:20px;background:var(--secondary-background-color);font-size:11px;white-space:nowrap}
        .pill.on{background:color-mix(in srgb,var(--warning-color,#e6a23c) 25%,transparent);color:var(--primary-text-color);font-weight:700}
        .stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-bottom:6px}
        .stat{padding:12px;border-radius:16px;background:var(--secondary-background-color);min-width:0}
        .stat .value{font-size:20px;font-weight:750;line-height:1.2;overflow-wrap:anywhere}
        .stat small{display:block;font-size:12.5px;margin-top:4px}
        .sparkline-box{margin-top:10px;padding:10px 12px;border:1px solid var(--divider-color);border-radius:13px;background:var(--secondary-background-color)}
        .sparkline-head{display:flex;justify-content:space-between;align-items:center;font-size:12px;margin-bottom:4px}
        .sparkline-svg{width:100%;height:70px;display:block}
        .sparkline-foot{display:flex;justify-content:space-between;font-size:11px;color:var(--secondary-text-color);margin-top:2px}
        .section{margin-top:20px}
        .section-head{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px;flex-wrap:wrap}
        .section-head-actions{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
        .section h3{font-size:16px;margin:0;font-weight:750}
        .panel{padding:14px;border:0;border-radius:18px;background:var(--secondary-background-color)}
        .walk-status{display:flex;align-items:center;gap:8px;font-size:13px;font-weight:700;margin-bottom:12px;flex-wrap:wrap}
        .walk-status small{font-weight:500;width:100%;padding-left:17px}
        .status-dot{width:9px;height:9px;border-radius:50%;background:var(--success-color,#43a047);flex:0 0 9px}
        .status-dot.active{background:var(--warning-color,#e6a23c);box-shadow:0 0 0 4px color-mix(in srgb,var(--warning-color,#e6a23c) 18%,transparent);animation:pulse 1.6s infinite}
        @keyframes pulse{50%{box-shadow:0 0 0 7px transparent}}
        .walk-actions{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
        .walk-bottom{display:flex;gap:8px;margin-top:8px}
        .walk-bottom .btn{flex:1}
        .btn{min-height:46px;padding:8px;border:1px solid var(--divider-color);border-radius:14px;background:var(--card-background-color);font-size:14px;font-weight:650}
        .btn.primary{background:#0b7a8c;color:#fff;border-color:transparent}
        .alert{padding:10px 12px;border-radius:10px;background:var(--error-color);color:#fff}
        .care-row{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:9px 0;font-size:14px}
        .care-row+.care-row{border-top:1px solid var(--divider-color)}
        .care-row b{white-space:nowrap}
        .care-row.late span:first-child{color:var(--error-color,#db4437)}
        .care-side{display:flex;align-items:center;gap:8px}
        .care-side .small-btn{padding:3px 8px;font-size:11px}
        .empty-care{font-size:13px;color:var(--success-color,var(--primary-text-color))}
        .actions{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}
        .action{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:5px;min-height:78px;border:0;border-radius:18px;background:var(--secondary-background-color);font-weight:650;font-size:13px}
        .action span{font-size:25px}
        .action.selected{background:var(--primary-color);color:var(--text-primary-color);border-color:transparent}
        .small-btn{min-height:36px;padding:7px 12px;border:1px solid var(--divider-color);border-radius:12px;background:var(--secondary-background-color);font-size:12px}
        .danger{color:var(--error-color)}
        .toolbar{display:flex;flex-wrap:wrap;gap:7px;margin-top:9px}
        .filters{display:flex;gap:7px;flex-wrap:wrap;margin:8px 0}
        input,select,textarea{width:100%;min-width:0;padding:9px 10px;border:1px solid var(--divider-color);border-radius:9px;background:var(--secondary-background-color);color:var(--primary-text-color);font:inherit}
        .filters input{flex:1;min-width:130px;width:auto}
        .filters select{max-width:155px;width:auto}
        .event{display:flex;align-items:center;gap:10px;padding:11px 0;border-bottom:1px solid var(--divider-color)}
        .event-icon{width:40px;height:40px;flex:0 0 40px;border-radius:13px;font-size:18px;background:var(--secondary-background-color);display:grid;place-items:center}
        .event-main{flex:1;min-width:0}
        .event-main b{font-size:14.5px}
        .event-main small{display:block;font-size:12.5px;margin-top:3px}
        .event-main strong{display:block;font-size:13.5px;margin-top:4px}
        .event-main p{font-size:12px;color:var(--secondary-text-color);margin:4px 0 0;overflow-wrap:anywhere}
        .event-actions{display:flex;gap:4px}
        .event-actions button{width:32px;height:32px;border:0;border-radius:8px;background:var(--secondary-background-color)}
        .event-actions .delete{color:var(--error-color)}
        form,.modal-panel{padding:12px;margin-top:10px;border:1px solid var(--divider-color);border-radius:12px;background:var(--card-background-color)}
        form[hidden],[hidden]{display:none!important}
        .modal-head{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px}
        .walk-map-canvas{width:100%;height:300px;border-radius:10px;overflow:hidden;border:1px solid var(--divider-color);background:var(--secondary-background-color);z-index:1}
        .pm-marker{font-size:20px;line-height:24px;text-align:center;text-shadow:0 1px 3px rgba(0,0,0,.5)}
        .summary-pre{max-height:320px;overflow:auto;padding:10px;border-radius:8px;background:var(--secondary-background-color);font-family:monospace;font-size:12px;white-space:pre-wrap;margin:8px 0 0}
        .form-title{font-weight:700;font-size:13px;margin-bottom:4px}
        .form-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
        label{display:flex;flex-direction:column;gap:5px;font-size:12px;margin:6px 0}
        label.full{grid-column:1/-1}
        textarea{resize:vertical;min-height:65px}
        .form-actions{display:flex;gap:7px;margin-top:8px}
        .form-actions .submit{padding:9px 14px;border:0;border-radius:9px;background:var(--primary-color);color:var(--text-primary-color)}
        .devices{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:9px}
        .device{padding:10px;border-radius:10px;background:var(--secondary-background-color);font-size:12px;min-width:0}
        .device span,.device b{display:block;overflow-wrap:anywhere}
        .device b{margin-top:4px}
        .empty{padding:16px;text-align:center;color:var(--secondary-text-color);font-size:13px}
        .warn{padding:12px;border-radius:10px;background:color-mix(in srgb,var(--warning-color,#e6a23c) 18%,transparent);font-size:13px;margin-bottom:10px}
        details summary{cursor:pointer;font-weight:650;font-size:14px;padding:4px 0}
        details{margin-top:15px}
        .panel.walking{background:linear-gradient(135deg,#0b7f92,#5445c9);color:#fff}
        .panel.walking .btn{background:#fff;color:#4338a8;border-color:transparent}
        .panel.walking small,.panel.walking .muted{color:#ffffffe0}
        .panel.walking .status-dot.active{background:#fff;box-shadow:0 0 0 4px #ffffff44}
        #more{width:100%;margin-top:10px}
        @media(max-width:430px){
          .stats{grid-template-columns:repeat(2,minmax(0,1fr))}
          .actions{grid-template-columns:repeat(2,minmax(0,1fr))}
          .hero{gap:10px}.avatar{width:62px;height:62px;flex-basis:62px}
          .form-grid,.devices{grid-template-columns:1fr}
        }
      </style>
      <ha-card>
        <div id="missing" class="warn" hidden></div>
        <header class="hero" id="hero"></header>
        <div class="stats" id="stats"></div>
        <div id="weight-sparkline" class="sparkline-box" hidden></div>

        <section class="section">
          <div class="section-head"><h3>${t.health_reminders}</h3><button class="small-btn" data-action="open-care">${t.add_btn}</button></div>
          <div class="panel" id="care"></div>
        </section>

        <section class="section">
          <div class="section-head"><h3>${t.walk_heading}</h3><span class="pill" id="walk-pill"></span></div>
          <div class="panel">
            <div class="walk-status" id="walk-status"></div>
            <div class="walk-actions">
              <button class="btn primary" data-action="walk-start" id="walk-start">${t.start_walk}</button>
              <button class="btn" data-action="walk-pee" id="walk-pee">💦 ${t.types.pee}</button>
              <button class="btn" data-action="walk-poop" id="walk-poop">💩 ${t.types.poop}</button>
            </div>
            <div class="walk-bottom">
              <button class="btn primary" data-action="walk-end" id="walk-end">${t.end_walk}</button>
              <button class="btn" data-action="open-map" data-id="" id="walk-map-btn">${t.map_btn}</button>
            </div>
          </div>
          <div id="map-panel" class="modal-panel" hidden>
            <div class="modal-head">
              <strong id="map-title">${t.walk_map_title}</strong>
              <button class="small-btn" data-action="close-map">✕ ${t.close_btn}</button>
            </div>
            <div id="map-meta" class="muted" style="font-size:12px;margin-bottom:8px"></div>
            <div id="walk-map-canvas" class="walk-map-canvas"></div>
            <div id="map-empty" class="empty" hidden>${t.map_no_gps}</div>
          </div>
        </section>

        <section class="section">
          <div class="section-head"><h3>${t.quick_actions}</h3></div>
          <div class="actions">
            <button class="action" data-action="open-log" data-kind="weight"><span>⚖️</span>${t.types.weight}</button>
            <button class="action" data-action="open-log" data-kind="meal"><span>🍽️</span>${t.types.meal}</button>
            <button class="action" data-action="open-log" data-kind="water"><span>💧</span>${t.types.water}</button>
            <button class="action" data-action="open-care"><span>🩺</span>${t.types.health_event}</button>
          </div>
          <form id="log-form" hidden>
            <div class="form-title" id="log-title"></div>
            <div class="form-grid">
              <label>${t.type_label}<select name="kind"><option value="weight">${t.types.weight}</option><option value="meal">${t.types.meal}</option><option value="water">${t.types.water}</option></select></label>
              <label><span id="log-unit">${t.quantity_label}</span><input name="value" type="number" inputmode="decimal" min="0" step="0.1" required></label>
              <label class="full">${t.note_label}<input name="note" autocomplete="off"></label>
            </div>
            <div class="form-actions"><button type="submit" class="submit">${t.save_btn}</button><button type="button" class="small-btn" data-action="close" data-target="log-form">${t.cancel_btn}</button></div>
          </form>
          <form id="health-form" hidden>
            <div class="form-title">${t.new_care}</div>
            <div class="form-grid">
              <label>${t.category_label}<select name="category">${t.categories.map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}</select></label>
              <label>${t.title_label}<input name="title" required autocomplete="off"></label>
              <label>${t.due_date_label}<input name="due_date" type="date"></label>
              <label>${t.repeat_label}<input name="repeat_days" type="number" inputmode="numeric" min="1" max="3650" step="1" placeholder="${t.repeat_placeholder}"></label>
              <label class="full">${t.details_label}<textarea name="description"></textarea></label>
            </div>
            <div class="form-actions"><button type="submit" class="submit">${t.save_care_btn}</button><button type="button" class="small-btn" data-action="close" data-target="health-form">${t.cancel_btn}</button></div>
          </form>
        </section>

        <details id="devices-details"><summary id="devices-summary">${t.connected_devices(0)}</summary><div class="devices" id="devices"></div></details>

        <section class="section">
          <div class="section-head">
            <h3>${t.journal_heading}</h3>
            <div class="section-head-actions">
              <span class="muted" style="font-size:11px" id="count"></span>
              <button class="small-btn" data-action="vet-summary">${t.vet_summary_btn}</button>
              <button class="small-btn" data-action="export">⇩ CSV</button>
            </div>
          </div>
          <div id="summary-panel" class="modal-panel" hidden>
            <div class="modal-head">
              <strong>${t.vet_summary_title}</strong>
              <div class="section-head-actions">
                <button class="small-btn" data-action="copy-summary">${t.copy_btn}</button>
                <button class="small-btn" data-action="print-summary">${t.print_btn}</button>
                <button class="small-btn" data-action="close-summary">✕</button>
              </div>
            </div>
            <pre id="summary-text" class="summary-pre"></pre>
          </div>
          <div class="filters">
            <input id="search" type="search" placeholder="${t.search_placeholder}">
            <select id="filter">
              <option value="all">${t.filter_all}</option>
              <option value="weight">${t.types.weight}</option>
              <option value="meal">${t.types.meal}</option>
              <option value="water">${t.types.water}</option>
              <option value="health_event">${t.filter_care}</option>
              <option value="walk">${t.filter_walks}</option>
              <option value="pee">${t.types.pee}</option>
              <option value="poop">${t.types.poop}</option>
            </select>
          </div>
          <form id="edit-form" hidden>
            <div class="form-title">${t.edit_event}</div>
            <input type="hidden" name="event_id">
            <div class="form-grid">
              <label id="edit-title-label">${t.title_label}<input name="title" autocomplete="off"></label>
              <label id="edit-value-label"><span id="edit-value-unit">${t.value_label}</span><input name="value" type="number" inputmode="decimal" min="0" step="any"></label>
              <label id="edit-due-label">${t.due_date_label}<input name="due_date" type="date"></label>
              <label id="edit-repeat-label">${t.repeat_label}<input name="repeat_days" type="number" inputmode="numeric" min="0" max="3650" step="1"></label>
              <label class="full">${t.note_label}<textarea name="note"></textarea></label>
            </div>
            <div class="form-actions"><button type="submit" class="submit">${t.save_btn}</button><button type="button" class="small-btn" data-action="close" data-target="edit-form">${t.cancel_btn}</button></div>
          </form>
          <div id="events"></div>
          <button class="small-btn" id="more" data-action="more" hidden></button>
        </section>

        <details><summary>${t.profile_mgmt}</summary>
          <div class="toolbar"><button class="small-btn" data-action="open-profile">${t.edit_profile}</button><button class="small-btn danger" data-action="delete-profile">${t.delete_profile}</button></div>
          <form id="profile-form" hidden>
            <div class="form-grid">
              <label>${t.name_label}<input name="name" required></label>
              <label>${t.species_label}<select name="species"><option value="dog">${t.species.dog}</option><option value="cat">${t.species.cat}</option><option value="other">${t.species.other}</option></select></label>
              <label>${t.breed_label}<input name="breed"></label>
              <label>${t.birth_date_label}<input name="birth_date" type="date"></label>
              <label>${t.current_weight_label}<input name="weight_kg" type="number" inputmode="decimal" min="0" max="200" step="0.1"></label>
              <label>${t.photo_label}<input name="photo" type="file" accept="image/*"></label>
            </div>
            <div class="form-actions"><button type="submit" class="submit">${t.save_btn}</button><button type="button" class="small-btn" data-action="close" data-target="profile-form">${t.cancel_btn}</button></div>
          </form>
        </details>
      </ha-card>`;

    const root = this.shadowRoot;
    root.addEventListener("click", (ev) => this._onClick(ev));
    root.addEventListener("submit", (ev) => this._onSubmit(ev));
    this.$("search").addEventListener("input", () => this._filterEvents());
    this.$("filter").addEventListener("change", () => this._filterEvents());
    this.$("log-form").elements.kind.addEventListener("change", (ev) =>
      this._setLogKind(ev.target.value)
    );
    this._built = true;
  }

  /* ---------- Dynamic Rendering ---------- */
  _update() {
    if (!this._hass || !this._built) return;
    if (!this._found) this._found = this._collect();
    const t = this._t();
    const e = this.esc.bind(this);
    const pet = this.config.pet_id;
    const { profile, events, shared } = this._found;
    const p = profile?.attributes || {};
    const fallbackRecords = Array.isArray(events?.attributes?.records)
      ? events.attributes.records
      : [];
    const records = Array.isArray(this._fetchedRecords)
      ? this._fetchedRecords
      : fallbackRecords;
    this._records = records;

    const missing = this.$("missing");
    missing.hidden = Boolean(profile && events);
    missing.textContent = t.missing_entities(pet);

    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const isToday = (r) => {
      const d = this.parseDate(r.created_at);
      return d && d >= today;
    };
    const byDate = (a, b) =>
      (this.parseDate(b.created_at) || 0) - (this.parseDate(a.created_at) || 0);

    const care = records
      .filter((r) => r.type === "health_event" && r.due_date && !r.completed)
      .sort((a, b) => String(a.due_date).localeCompare(String(b.due_date)));
    const overdue = care.filter((r) => (this.parseDate(r.due_date) || today) < today);
    const upcoming = care.filter((r) => (this.parseDate(r.due_date) || today) >= today);
    const weights = records
      .filter((r) => r.type === "weight" && Number.isFinite(Number(r.value)))
      .sort(byDate);
    const weight = weights.length ? weights[0].value : p.weight_kg;

    // Header
    const species = t.species[p.species] || t.species.other;
    const photoState = this._found.photo;
    const photoUrl =
      (photoState &&
        photoState.state !== "unknown" &&
        photoState.state !== "unavailable" &&
        photoState.attributes?.entity_picture) ||
      p.photo ||
      "";
    this.$("hero").innerHTML =
      (photoUrl
        ? `<img class="avatar" src="${e(photoUrl)}" alt="${e(p.name || pet)}">`
        : `<div class="avatar">🐾</div>`) +
      `<div><h2>${e(p.name || profile?.state || pet)}</h2><div class="sub muted">${species}${p.breed ? " · " + e(p.breed) : ""}</div>` +
      `<span class="pill">${p.birth_date ? `${t.born_on} ${e(this.date(p.birth_date))}` : t.pet_profile}</span></div>`;

    // Stats
    const stat = (value, label) =>
      `<div class="stat"><div class="value">${e(value)}</div><small>${label}</small></div>`;
    this.$("stats").innerHTML =
      stat(weight ?? "—", t.stat_weight) +
      stat(records.filter((r) => r.type === "meal" && isToday(r)).length, t.stat_meals) +
      stat(records.filter((r) => r.type === "walk" && isToday(r)).length, t.stat_walks) +
      (() => {
        // Dernier repas et temps de promenade : deux réponses utiles à toute la famille.
        const meal = records.filter((r) => r.type === "meal").sort(byDate)[0];
        const w = this._walkInfo();
        const start = w.active ? this.parseDate(w.startedAt) : null;
        const seconds =
          records.filter((r) => r.type === "walk" && isToday(r)).reduce((n, r) => n + (Number(r.duration_seconds) || 0), 0) +
          (start ? (Date.now() - Math.max(start.getTime(), today.getTime())) / 1000 : 0);
        const fr = t.locale?.startsWith("fr");
        return (
          stat(meal ? this.ago(meal.created_at) : "—", fr ? "dernier repas" : "last meal") +
          stat(seconds ? this.duration(seconds) : "0 min", fr ? "de promenade aujourd'hui" : "walked today")
        );
      })() +
      stat(care.length, t.stat_care);

    // Inline SVG weight trend sparkline
    this._renderWeightSparkline(weights);

    // Care reminders
    const careRow = (r, late) =>
      `<div class="care-row${late ? " late" : ""}"><span>${late ? "⚠" : "🩺"} ${e(r.title || t.types.health_event)}` +
      `${r.repeat_days ? ` <small class="muted" title="${e(t.every_n_days(r.repeat_days))}">🔁 ${e(r.repeat_days)} d</small>` : ""}</span>` +
      `<span class="care-side"><b>${e(this.date(r.due_date))}</b><button class="small-btn" data-action="care-done" data-id="${e(r.id)}" title="${e(t.care_done_title)}">${t.care_done_btn}</button></span></div>`;
    this.$("care").innerHTML =
      overdue.length || upcoming.length
        ? (overdue.length ? `<div class="alert"><b>${t.overdue_alert(overdue.length)}</b></div>` : "") +
          overdue.slice(0, 3).map((r) => careRow(r, true)).join("") +
          upcoming.slice(0, 3).map((r) => careRow(r, false)).join("")
        : `<div class="empty-care">${t.no_care}</div>`;

    // Walk panel
    this._renderWalk();

    // Linked devices
    this.$("devices-summary").textContent = t.connected_devices(shared.length);
    this.$("devices").innerHTML = shared.length
      ? shared
          .map((s) => {
            const a = s.attributes || {};
            const label = a.source_friendly_name || a.friendly_name || a.source_entity || s.entity_id;
            const value = ["unknown", "unavailable"].includes(s.state)
              ? t.unavailable
              : `${s.state} ${a.unit_of_measurement || ""}`;
            return `<div class="device"><span>${e(label)}</span><b>${e(value)}</b></div>`;
          })
          .join("")
      : `<p class="empty">${t.no_devices}</p>`;

    // Activity journal
    this._renderEvents(records.slice().sort(byDate));
  }

  _renderWeightSparkline(weightsDesc) {
    const box = this.$("weight-sparkline");
    if (!weightsDesc || weightsDesc.length < 2) {
      box.hidden = true;
      return;
    }
    const t = this._t();
    const pts = weightsDesc.slice(0, 30).reverse();
    const vals = pts.map((r) => Number(r.value));
    const min = Math.min(...vals);
    const max = Math.max(...vals);
    const span = max - min || 1;
    const w = 280;
    const h = 64;
    const padX = 8;
    const padY = 8;
    const coords = pts.map((r, i) => {
      const x = padX + (i / (pts.length - 1)) * (w - padX * 2);
      const y = h - padY - ((Number(r.value) - min) / span) * (h - padY * 2);
      return [Number(x.toFixed(1)), Number(y.toFixed(1))];
    });
    const linePoints = coords.map(([x, y]) => `${x},${y}`).join(" ");
    const areaPath =
      `M ${coords[0][0]},${h - padY} ` +
      coords.map(([x, y]) => `L ${x},${y}`).join(" ") +
      ` L ${coords[coords.length - 1][0]},${h - padY} Z`;
    const delta = vals[vals.length - 1] - vals[0];
    const deltaSign = delta > 0 ? "+" : "";
    const deltaTxt = `${delta > 0 ? "↗" : delta < 0 ? "↘" : "→"} ${deltaSign}${delta.toFixed(1)} kg`;
    const circles = coords
      .map(
        ([x, y], i) =>
          `<circle cx="${x}" cy="${y}" r="${i === coords.length - 1 ? 3.5 : 2}" fill="var(--primary-color)"/>`
      )
      .join("");

    box.hidden = false;
    box.innerHTML =
      `<div class="sparkline-head"><strong>⚖️ ${t.weight_trend}</strong><span class="muted">${this.esc(deltaTxt)}</span></div>` +
      `<svg class="sparkline-svg" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-label="${this.esc(t.weight_trend)}">` +
      `<path d="${areaPath}" fill="var(--primary-color)" fill-opacity="0.14"/>` +
      `<polyline fill="none" stroke="var(--primary-color)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" points="${linePoints}"/>` +
      circles +
      `</svg>` +
      `<div class="sparkline-foot"><span>${this.esc(this.date(pts[0].created_at))} · min ${min.toFixed(1)} kg</span>` +
      `<span>max ${max.toFixed(1)} kg · ${this.esc(this.date(pts[pts.length - 1].created_at))}</span></div>`;
  }

  _renderWalk() {
    const t = this._t();
    const w = this._walkInfo();
    const pill = this.$("walk-pill");
    pill.textContent = w.active ? t.walk_active_pill : t.walk_idle_pill;
    pill.classList.toggle("on", w.active);
    let detail = "";
    if (w.active) {
      const start = this.parseDate(w.startedAt);
      const elapsed = start ? (Date.now() - start.getTime()) / 1000 : 0;
      detail =
        `<small>${t.since} ${start ? start.toLocaleTimeString(t.locale, { hour: "2-digit", minute: "2-digit" }) : "—"} · ` +
        `<span id="walk-elapsed">${this.duration(elapsed)}</span>${w.distance ? ` · 📏 ${this.distance(w.distance)}` : ""} · 💦 ${w.pee} · 💩 ${w.poop}${w.gps ? ` · 📍 ${w.gps}` : ""}</small>`;
    } else {
      const last = (kind) => {
        const all = [];
        (this._records || []).forEach((r) => {
          if (r.type === "walk") (r.events || []).forEach((x) => all.push(x));
        });
        const found = all
          .filter((x) => x.type === kind && x.created_at)
          .sort((a, b) => (this.parseDate(b.created_at) || 0) - (this.parseDate(a.created_at) || 0))[0];
        return found ? this.ago(found.created_at) : "—";
      };
      detail = `<small>${t.last_potty_line(last("pee"), last("poop"))}</small>`;
    }
    this.$("walk-status").closest(".panel")?.classList.toggle("walking", Boolean(w.active));
    this.$("walk-status").innerHTML =
      `<span class="status-dot ${w.active ? "active" : ""}"></span>` +
      `${w.active ? t.walk_active_label : t.walk_idle_label}${detail}`;
    if (!this._pending) {
      this.$("walk-start").disabled = w.active;
      this.$("walk-pee").disabled = !w.active;
      this.$("walk-poop").disabled = !w.active;
      this.$("walk-end").disabled = !w.active;
      this.$("walk-end").hidden = !w.active;
    }
  }

  _tickWalk() {
    const el = this.shadowRoot?.getElementById("walk-elapsed");
    const start = this.parseDate(this._walkInfo().startedAt);
    if (el && start) el.textContent = this.duration((Date.now() - start.getTime()) / 1000);
  }

  _recordValue(r) {
    const e = this.esc.bind(this);
    if (r.type === "walk") {
      const parts = [this.duration(r.duration_seconds)];
      if (r.distance_m) parts.push(`📏 ${this.distance(r.distance_m)}`);
      if (r.pee_count) parts.push(`💦 ${r.pee_count}`);
      if (r.poop_count) parts.push(`💩 ${r.poop_count}`);
      return `<strong>${e(parts.join(" · "))}</strong>`;
    }
    if (r._fromWalk && r.latitude != null) {
      return `<strong>📍 ${Number(r.latitude).toFixed(4)}, ${Number(r.longitude).toFixed(4)}</strong>`;
    }
    if (r.value !== undefined && r.value !== null) {
      return `<strong>${e(r.value)} ${e(r.unit || "")}</strong>`;
    }
    return "";
  }

  _buildFilteredRecords(sorted, type) {
    if (type === "pee" || type === "poop") {
      const flattened = [];
      for (const r of sorted) {
        if (r.type === type) {
          flattened.push(r);
        } else if (r.type === "walk" && Array.isArray(r.events)) {
          for (const ev of r.events) {
            if (ev.type === type) {
              flattened.push({
                ...ev,
                _fromWalk: true,
                _parentWalkId: r.id,
              });
            }
          }
        }
      }
      return flattened.sort(
        (a, b) => (this.parseDate(b.created_at) || 0) - (this.parseDate(a.created_at) || 0)
      );
    }
    return type === "all" ? sorted : sorted.filter((r) => r.type === type);
  }

  _renderEvents(sorted) {
    const t = this._t();
    const e = this.esc.bind(this);
    this.$("count").textContent = t.entries_count(sorted.length);
    this._sorted = sorted;
    const term = this.$("search").value.trim().toLocaleLowerCase(t.locale);
    const type = this.$("filter").value;
    const base = this._buildFilteredRecords(sorted, type);
    const matching = base.filter((r) => {
      if (!term) return true;
      const text = [
        r.title,
        t.types[r.type],
        r.note,
        r.description,
        r.value,
        this.dateTime(r.created_at),
      ]
        .join(" ")
        .toLocaleLowerCase(t.locale);
      return text.includes(term);
    });
    const visible = matching.slice(0, this._limit);
    this.$("events").innerHTML = visible.length
      ? visible
          .map((r) => {
            const label = r.title || t.types[r.type] || r.type || "Event";
            const note = r.note || r.description;
            const mapId = r.type === "walk" ? r.id : r._fromWalk ? r._parentWalkId : null;
            const mapBtn = mapId
              ? `<button data-action="open-map" data-id="${e(mapId)}" aria-label="${e(t.map_aria)}" title="${e(t.map_aria)}">🗺️</button>`
              : "";
            const editDel = r._fromWalk
              ? ""
              : `<button data-action="edit" data-id="${e(r.id)}" aria-label="${e(t.edit_aria)}">✎</button>` +
                `<button class="delete" data-action="delete" data-id="${e(r.id)}" aria-label="${e(t.delete_aria)}">×</button>`;
            return (
              `<article class="event" data-type="${e(r.type)}">` +
              `<div class="event-icon">${TYPE_ICONS[r.type] || "•"}</div>` +
              `<div class="event-main"><b>${e(label)}</b><small>${e(this.dateTime(r.created_at))}${r.due_date ? ` · ${t.due_prefix} ` + e(this.date(r.due_date)) : ""}</small>` +
              `${this._recordValue(r)}${note ? `<p>${e(note)}</p>` : ""}</div>` +
              `<div class="event-actions">${mapBtn}${editDel}</div></article>`
            );
          })
          .join("")
      : `<p class="empty">${sorted.length ? t.no_filter_results : t.no_activity}</p>`;
    const more = this.$("more");
    more.hidden = matching.length <= visible.length;
    more.textContent = t.show_more(matching.length - visible.length);
  }

  /* ---------- Walk Map (Local Leaflet 1.9.4) ---------- */
  _destroyMap(keepLive = false) {
    if (!keepLive) clearTimeout(this._liveTimer);
    if (this._map) {
      try {
        this._map.remove();
      } catch (_err) {
        // Ignore cleanup errors
      }
      this._map = null;
    }
  }

  async _openWalkMap(eventId, live = false) {
    const t = this._t();
    const panel = this.$("map-panel");
    const canvas = this.$("walk-map-canvas");
    const empty = this.$("map-empty");
    const meta = this.$("map-meta");
    clearTimeout(this._liveTimer);
    // Suivi en direct : on garde le cadrage choisi et on s'arrête si le plan a été fermé.
    if (live && (panel.hidden || !this.isConnected)) return;
    const view = live && this._map ? { center: this._map.getCenter(), zoom: this._map.getZoom() } : null;
    panel.hidden = false;
    empty.hidden = true;
    canvas.hidden = false;
    if (!live) meta.textContent = "…";
    if (!live) setTimeout(() => panel.scrollIntoView({ block: "nearest", behavior: "smooth" }), 0);

    try {
      const payload = eventId ? { event_id: eventId } : {};
      const [L, data] = await Promise.all([
        loadLeaflet(),
        this.callWithResponse("get_walk_track", payload),
      ]);

      const track = Array.isArray(data?.track) ? data.track : [];
      const petTrack = Array.isArray(data?.pet_track) ? data.pet_track : [];
      const pet = data?.active ? data.pet_position : null;
      if (live && panel.hidden) return;
      if (data?.active) this._liveTimer = setTimeout(() => this._openWalkMap(eventId, true), 15000);
      const potty = Array.isArray(data?.potty_events) ? data.potty_events : [];
      const parts = [];
      if (data?.started_at) parts.push(this.dateTime(data.started_at));
      if (data?.duration_seconds) parts.push(this.duration(data.duration_seconds));
      if (data?.distance_m) parts.push(`📏 ${this.distance(data.distance_m)}`);
      if (pet?.battery) parts.push(`🔋 ${pet.battery} %`);
      if (data?.active) parts.push(`🔴 ${t.map_live}`);
      meta.textContent = parts.join(" · ");

      this._destroyMap(true);
      if (!track.length && !potty.length && !pet) {
        canvas.hidden = true;
        empty.hidden = false;
        return;
      }

      const map = L.map(canvas, { zoomControl: true });
      this._map = map;
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        // Sans en-tête Referer, OpenStreetMap renvoie une image « Access blocked ».
        referrerPolicy: "strict-origin-when-cross-origin",
        attribution: "&copy; OpenStreetMap",
      }).addTo(map);

      const boundsPoints = [];
      if (petTrack.length >= 2) {
        L.polyline(petTrack, { color: "#ff8f00", weight: 3, opacity: 0.8, dashArray: "4 7" }).addTo(map);
      }
      if (pet) {
        const at = [pet.latitude, pet.longitude];
        boundsPoints.push(at);
        L.marker(at, {
          zIndexOffset: 1000,
          icon: L.divIcon({ className: "pm-marker", html: "🐾", iconSize: [28, 28], iconAnchor: [14, 14] }),
        })
          .bindPopup(`<b>${this.esc(t.map_pet)}</b><br>${this.esc(this.dateTime(pet.updated_at))}`)
          .addTo(map);
      }
      if (track.length >= 2) {
        L.polyline(track, { color: "#6d4aff", weight: 4, opacity: 0.85 }).addTo(map);
        L.circleMarker(track[0], { radius: 6, color: "#43a047", fillOpacity: 0.9 })
          .bindPopup(t.map_start)
          .addTo(map);
        L.circleMarker(track[track.length - 1], { radius: 6, color: "#e53935", fillOpacity: 0.9 })
          .bindPopup(t.map_end)
          .addTo(map);
        track.forEach((pt) => boundsPoints.push(pt));
      } else if (track.length === 1) {
        L.circleMarker(track[0], { radius: 7, color: "#6d4aff", fillOpacity: 0.9 }).addTo(map);
        boundsPoints.push(track[0]);
      }

      for (const ev of potty) {
        const pt = [ev.latitude, ev.longitude];
        boundsPoints.push(pt);
        const icon = L.divIcon({
          className: "pm-marker",
          html: ev.type === "pee" ? "💧" : "💩",
          iconSize: [24, 24],
          iconAnchor: [12, 12],
        });
        const label = ev.type === "pee" ? t.types.pee : t.types.poop;
        const popup = `<b>${this.esc(label)}</b><br>${this.esc(this.dateTime(ev.created_at))}${ev.note ? `<br>${this.esc(ev.note)}` : ""}`;
        L.marker(pt, { icon }).bindPopup(popup).addTo(map);
      }

      if (view) {
        map.setView(view.center, view.zoom);
      } else if (boundsPoints.length === 1) {
        map.setView(boundsPoints[0], 16);
      } else {
        map.fitBounds(L.latLngBounds(boundsPoints), { padding: [24, 24], maxZoom: 17 });
      }
      setTimeout(() => map.invalidateSize(), 120);
    } catch (err) {
      if (live && this._map) {
        // Coupure passagère : on garde le plan affiché et on réessaie.
        this._liveTimer = setTimeout(() => this._openWalkMap(eventId, true), 15000);
        return;
      }
      this._destroyMap();
      canvas.hidden = true;
      empty.hidden = false;
      empty.textContent = `${t.map_load_err}: ${err?.message || err}`;
    }
  }

  /* ---------- Veterinary Summary & CSV Export ---------- */
  async _openVetSummary(btn) {
    const t = this._t();
    await this.run(
      btn,
      async () => {
        const res = await this.callWithResponse("export_summary", { days: 30 });
        this._summaryMarkdown = res?.markdown || "";
        this.$("summary-text").textContent = this._summaryMarkdown;
        const panel = this.$("summary-panel");
        panel.hidden = false;
        setTimeout(() => panel.scrollIntoView({ block: "nearest", behavior: "smooth" }), 0);
      },
      t.summary_err
    );
  }

  async _copySummary() {
    const t = this._t();
    if (!this._summaryMarkdown) return;
    try {
      await navigator.clipboard.writeText(this._summaryMarkdown);
      this.toast(t.copied_toast);
    } catch (err) {
      this.toast(`${t.copy_err}: ${err?.message || err}`);
    }
  }

  _printSummary() {
    if (!this._summaryMarkdown) return;
    const t = this._t();
    const win = window.open("", "_blank", "width=760,height=900");
    if (!win) return;
    win.document.write(
      `<!doctype html><html><head><meta charset="utf-8"><title>${this.esc(t.vet_summary_title)}</title>` +
        `<style>body{font-family:system-ui,sans-serif;max-width:720px;margin:24px auto;line-height:1.5;color:#111}pre{white-space:pre-wrap;font-family:inherit;font-size:14px}</style>` +
        `</head><body><pre>${this.esc(this._summaryMarkdown)}</pre></body></html>`
    );
    win.document.close();
    win.focus();
    win.print();
  }

  _exportCsv() {
    const t = this._t();
    const cell = (v) => {
      let s = String(v ?? "").replace(/[\r\n]+/g, " ");
      if (/^[=+\-@]/.test(s)) s = `'${s}`;
      return /[;"]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const rows = [t.csv_headers];
    (this._sorted || []).forEach((r) =>
      rows.push([
        this.dateTime(r.created_at),
        t.types[r.type] || r.type,
        r.title,
        typeof r.value === "number" && this._lang() === "fr"
          ? String(r.value).replace(".", ",")
          : r.value,
        r.unit,
        r.due_date ? this.date(r.due_date) : "",
        r.type === "health_event" ? (r.completed ? t.yes : t.no) : "",
        r.duration_seconds ? Math.round(r.duration_seconds / 60) : "",
        r.distance_m,
        r.pee_count,
        r.poop_count,
        [r.description, r.note].filter(Boolean).join(" · "),
      ])
    );
    const blob = new Blob(["\ufeff" + rows.map((r) => r.map(cell).join(";")).join("\r\n")], {
      type: "text/csv;charset=utf-8",
    });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `pet-journal-${this.config.pet_id}.csv`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  }

  _filterEvents() {
    this._limit = PAGE_SIZE;
    if (this._sorted) this._renderEvents(this._sorted);
  }

  /* ---------- Forms ---------- */
  _show(id) {
    const sibling = { "log-form": "health-form", "health-form": "log-form" }[id];
    if (sibling) this.$(sibling).hidden = true;
    const form = this.$(id);
    form.hidden = false;
    setTimeout(() => form.scrollIntoView({ block: "nearest", behavior: "smooth" }), 0);
    return form;
  }

  _setLogKind(kind) {
    const t = this._t();
    const cfg = LOG_TYPES[kind] || LOG_TYPES.weight;
    const f = this.$("log-form");
    f.elements.kind.value = kind;
    f.elements.value.step = cfg.step;
    f.elements.value.max = cfg.max;
    this.$("log-unit").textContent = `${t.quantity_label} (${cfg.unit})`;
    this.$("log-title").textContent = `${t.new_measure} · ${t.types[kind]}`;
    this.shadowRoot
      .querySelectorAll('[data-action="open-log"]')
      .forEach((b) => b.classList.toggle("selected", b.dataset.kind === kind && !f.hidden));
  }

  _openEdit(record) {
    const t = this._t();
    const f = this.$("edit-form");
    const el = f.elements;
    const isCare = record.type === "health_event";
    el.event_id.value = record.id;

    // Only expose/send title for health_event records (never pollute other records).
    this.$("edit-title-label").hidden = !isCare;
    el.title.value = isCare ? record.title || "" : "";

    el.note.value = record.note || "";
    const hasValue = record.value !== undefined && record.value !== null;
    this.$("edit-value-label").hidden = !hasValue;
    el.value.value = hasValue ? record.value : "";
    this.$("edit-value-unit").textContent = `${t.value_label}${record.unit ? " (" + record.unit + ")" : ""}`;

    this.$("edit-due-label").hidden = !isCare;
    this.$("edit-repeat-label").hidden = !isCare;
    el.due_date.value = isCare ? String(record.due_date || "").slice(0, 10) : "";
    el.repeat_days.value = isCare && record.repeat_days ? record.repeat_days : "";
    this._show("edit-form");
    (isCare ? el.title : hasValue ? el.value : el.note).focus();
  }

  _openProfile() {
    const p = this._found?.profile?.attributes || {};
    const el = this.$("profile-form").elements;
    el.name.value = p.name || this._found?.profile?.state || this.config.pet_id;
    el.species.value = p.species || "dog";
    el.breed.value = p.breed || "";
    el.birth_date.value = p.birth_date || "";
    el.weight_kg.value = p.weight_kg ?? "";
    el.photo.value = "";
    this._show("profile-form");
  }

  async _walkCall(service, data, errorPrefix, success) {
    this._pending = true;
    ["walk-start", "walk-pee", "walk-poop", "walk-end"].forEach((id) => {
      this.$(id).disabled = true;
    });
    try {
      await this.run(null, () => this.call(service, data), errorPrefix, success);
    } finally {
      this._pending = false;
      this._renderWalk();
    }
  }

  async _onClick(ev) {
    const btn = ev.target.closest("[data-action]");
    if (!btn || btn.disabled) return;
    const t = this._t();
    switch (btn.dataset.action) {
      case "close": {
        const f = this.$(btn.dataset.target);
        f.reset();
        f.hidden = true;
        if (btn.dataset.target === "log-form") this._setLogKind(f.elements.kind.value);
        break;
      }
      case "open-log": {
        const f = this._show("log-form");
        this._setLogKind(btn.dataset.kind);
        f.elements.value.focus();
        break;
      }
      case "open-care": {
        const f = this._show("health-form");
        this._setLogKind(this.$("log-form").elements.kind.value);
        f.elements.title.focus();
        break;
      }
      case "open-profile":
        this._openProfile();
        break;
      case "open-map":
        await this._openWalkMap(btn.dataset.id || "");
        break;
      case "close-map":
        this._destroyMap();
        this.$("map-panel").hidden = true;
        break;
      case "vet-summary":
        await this._openVetSummary(btn);
        break;
      case "copy-summary":
        await this._copySummary();
        break;
      case "print-summary":
        this._printSummary();
        break;
      case "close-summary":
        this.$("summary-panel").hidden = true;
        break;
      case "export":
        this._exportCsv();
        break;
      case "more":
        this._limit += PAGE_SIZE;
        this._renderEvents(this._sorted || []);
        break;
      case "walk-start":
        await this._walkCall("start_walk", {}, t.err_start, t.toast_walk_started);
        break;
      case "walk-pee":
        await this._walkCall("log_potty", { potty_type: "pee" }, t.err_log, t.toast_pee);
        break;
      case "walk-poop":
        await this._walkCall("log_potty", { potty_type: "poop" }, t.err_log, t.toast_poop);
        break;
      case "walk-end":
        if (confirm(t.confirm_end_walk)) {
          await this._walkCall("end_walk", {}, t.err_end, t.toast_walk_ended);
        }
        break;
      case "care-done":
        await this.run(
          btn,
          () => this.call("complete_care", { event_id: btn.dataset.id }),
          t.err_care_done,
          t.toast_care_done
        );
        break;
      case "edit": {
        const r = (this._records || []).find((x) => x.id === btn.dataset.id);
        if (r) this._openEdit(r);
        break;
      }
      case "delete":
        if (confirm(t.confirm_delete_event)) {
          await this.run(
            btn,
            () => this.call("delete_event", { event_id: btn.dataset.id }),
            t.err_delete,
            t.toast_deleted
          );
        }
        break;
      case "delete-profile":
        if (confirm(t.confirm_delete_profile)) {
          await this.run(btn, () => this.call("delete_profile"), t.err_delete);
        }
        break;
    }
  }

  async _onSubmit(ev) {
    ev.preventDefault();
    const t = this._t();
    const f = ev.target;
    const d = new FormData(f);
    const submit = f.querySelector('[type="submit"]');
    let ok = false;

    if (f.id === "log-form") {
      const cfg = LOG_TYPES[d.get("kind")] || LOG_TYPES.weight;
      const value = Number(d.get("value"));
      if (!Number.isFinite(value) || value < 0) {
        this.toast(t.err_invalid_qty);
        return;
      }
      ok = await this.run(
        submit,
        () => this.call(cfg.service, { [cfg.field]: value, note: d.get("note") || "" }),
        t.err_save,
        t.toast_saved
      );
    } else if (f.id === "health-form") {
      const data = {
        category: d.get("category"),
        title: String(d.get("title")).trim(),
        description: d.get("description") || "",
      };
      if (d.get("due_date")) data.due_date = d.get("due_date");
      const repeat = Number(d.get("repeat_days"));
      if (d.get("repeat_days") !== "" && Number.isInteger(repeat) && repeat > 0) {
        data.repeat_days = repeat;
      }
      ok = await this.run(
        submit,
        () => this.call("add_health_event", data),
        t.err_save_care,
        t.toast_care_saved
      );
    } else if (f.id === "edit-form") {
      const data = { event_id: d.get("event_id"), note: d.get("note") || "" };
      if (!this.$("edit-title-label").hidden) {
        data.title = String(d.get("title")).trim();
      }
      if (!this.$("edit-value-label").hidden) {
        const v = Number(d.get("value"));
        if (d.get("value") === "" || !Number.isFinite(v) || v < 0) {
          this.toast(t.err_invalid_val);
          return;
        }
        data.value = v;
      }
      if (!this.$("edit-due-label").hidden) {
        // Always send due_date (empty string clears an existing due date)
        data.due_date = String(d.get("due_date") || "");
      }
      if (!this.$("edit-repeat-label").hidden) {
        const repeat = d.get("repeat_days") === "" ? 0 : Number(d.get("repeat_days"));
        if (!Number.isInteger(repeat) || repeat < 0) {
          this.toast(t.err_invalid_repeat);
          return;
        }
        data.repeat_days = repeat;
      }
      ok = await this.run(
        submit,
        () => this.call("edit_event", data),
        t.err_edit,
        t.toast_edited
      );
    } else if (f.id === "profile-form") {
      ok = await this.run(
        submit,
        async () => {
          const payload = {
            name: String(d.get("name")).trim(),
            species: d.get("species"),
            breed: d.get("breed") || "",
          };
          if (d.get("birth_date")) payload.birth_date = d.get("birth_date");
          if (d.get("weight_kg") !== "") payload.weight_kg = Number(d.get("weight_kg"));
          const file = f.elements.photo.files[0];
          if (file) payload.photo = await this.photo(file);
          await this.call("update_profile", payload);
        },
        t.err_profile,
        t.toast_profile_updated
      );
    }
    if (ok) {
      f.reset();
      f.hidden = true;
      if (f.id === "log-form") this._setLogKind("weight");
    }
  }
}

if (!customElements.get("pet-manager-card")) {
  customElements.define("pet-manager-card", PetManagerCard);
}
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "pet-manager-card")) {
  window.customCards.push({
    type: "pet-manager-card",
    name: "Pet Manager",
    description: "Pet care dashboard: weight sparkline, health reminders, walks map, and journal.",
    preview: false,
  });
}
console.info(
  `%c PET-MANAGER-CARD %c v${PM_VERSION} `,
  "background:#6d4aff;color:#fff;border-radius:3px 0 0 3px",
  "background:#333;color:#fff;border-radius:0 3px 3px 0"
);
