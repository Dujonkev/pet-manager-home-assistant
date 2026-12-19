/* Pet Manager card — tableau de bord animalier pour Home Assistant.
 *
 * La structure (styles, formulaires) est construite une seule fois. Lors des
 * mises à jour de Home Assistant, seules les zones dynamiques sont redessinées,
 * et uniquement si l'une des entités de l'animal a changé. Les formulaires
 * ouverts, la recherche et les sections dépliées sont ainsi conservés.
 */
const PM_VERSION = "0.8.0";

const TYPE_LABELS = {weight:"Poids", meal:"Repas", water:"Eau", health_event:"Soin", walk:"Promenade", pee:"Pipi", poop:"Caca"};
const TYPE_ICONS = {weight:"⚖️", meal:"🍽️", water:"💧", health_event:"🩺", walk:"🐾", pee:"💦", poop:"💩"};
const LOG_TYPES = {
  weight: {service:"log_weight", field:"weight_kg", unit:"kg", step:"0.1", max:"200"},
  meal:   {service:"log_meal",   field:"amount_g",  unit:"g",  step:"1",   max:"5000"},
  water:  {service:"log_water",  field:"amount_ml", unit:"ml", step:"1",   max:"10000"},
};
const PAGE_SIZE = 30;

class PetManagerCard extends HTMLElement {
  setConfig(config) {
    if (!config || !config.pet_id) throw new Error("pet_id est obligatoire (ex. pet_id: django)");
    this.config = {...config};
    this._sig = null;
    this._limit = PAGE_SIZE;
    if (this._built) this._update(true);
  }

  set hass(value) {
    this._hass = value;
    if (!this._built) this._build();
    const found = this._collect();
    const sig = [found.profile, found.events, found.walk, ...found.shared];
    if (this._sig && sig.length === this._sig.length && sig.every((s, i) => s === this._sig[i])) return;
    this._sig = sig;
    this._found = found;
    this._update();
  }

  get hass() { return this._hass; }
  getCardSize() { return 10; }
  getGridOptions() { return {columns: 12, min_columns: 6}; }
  static getStubConfig() { return {pet_id: "django"}; }

  connectedCallback() {
    if (!this._timer) this._timer = setInterval(() => this._tickWalk(), 30000);
  }
  disconnectedCallback() {
    clearInterval(this._timer);
    this._timer = null;
  }

  /* ---------- Outils ---------- */
  esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
  }
  parseDate(value) {
    if (!value) return null;
    // Une date seule (AAAA-MM-JJ) est interprétée en heure locale, pas en UTC.
    const d = /^\d{4}-\d{2}-\d{2}$/.test(String(value)) ? new Date(value + "T00:00:00") : new Date(value);
    return Number.isNaN(d.getTime()) ? null : d;
  }
  date(value, options = {}) {
    if (!value) return "—";
    const d = this.parseDate(value);
    return d ? d.toLocaleDateString("fr-FR", options) : String(value);
  }
  dateTime(value) {
    return this.date(value, {day:"2-digit", month:"short", year:"numeric", hour:"2-digit", minute:"2-digit"});
  }
  distance(meters) {
    const m = Number(meters) || 0;
    return m >= 1000 ? `${(m / 1000).toLocaleString("fr-FR", {maximumFractionDigits: 2})} km` : `${Math.round(m)} m`;
  }

  ago(value) {
    const d = this.parseDate(value);
    if (!d) return "—";
    const min = Math.max(0, Math.floor((Date.now() - d.getTime()) / 60000));
    if (min < 60) return `il y a ${min} min`;
    const h = Math.floor(min / 60);
    return h < 48 ? `il y a ${h} h ${String(min % 60).padStart(2, "0")}` : `il y a ${Math.floor(h / 24)} j`;
  }

  duration(seconds) {
    const s = Math.max(0, Math.round(Number(seconds) || 0));
    if (s < 60) return s ? `${s} s` : "< 1 min";
    const m = Math.round(s / 60);
    return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}`;
  }
  toast(message) {
    this.dispatchEvent(new CustomEvent("hass-notification", {detail: {message}, bubbles: true, composed: true}));
  }
  call(service, data = {}) {
    return this._hass.callService("pet_manager", service, {pet_id: this.config.pet_id, ...data});
  }
  async run(button, action, errorPrefix, success) {
    if (button) button.disabled = true;
    try {
      await action();
      if (success) this.toast(success);
      return true;
    } catch (err) {
      this.toast(`${errorPrefix} : ${err?.message || err}`);
      return false;
    } finally {
      if (button && button.isConnected) button.disabled = false;
    }
  }
  async photo(file) {
    if (!file) return undefined;
    if (!file.type.startsWith("image/")) throw new Error("Le fichier doit être une image.");
    const img = new Image(), url = URL.createObjectURL(file);
    try {
      img.src = url; await img.decode();
      const scale = Math.min(1, 640 / Math.max(img.width, img.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(img.width * scale); canvas.height = Math.round(img.height * scale);
      canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
      return canvas.toDataURL("image/jpeg", 0.78);
    } finally { URL.revokeObjectURL(url); }
  }
  $(id) { return this.shadowRoot.getElementById(id); }

  /* ---------- Recherche des entités ---------- */
  _collect() {
    const pet = this.config.pet_id, all = this._hass.states, cfg = this.config;
    let profile = cfg.profile_entity ? all[cfg.profile_entity] : null;
    let events = cfg.events_entity ? all[cfg.events_entity] : null;
    let walk = cfg.walk_entity ? all[cfg.walk_entity] : null;
    const shared = [];
    const sharedIds = Array.isArray(cfg.shared_entities) && cfg.shared_entities.length ? cfg.shared_entities : null;
    for (const id in all) {
      const s = all[id], a = s.attributes || {};
      if (a.pet_id === pet) {
        if (!profile && "species" in a) profile = s;
        else if (!events && Array.isArray(a.records)) events = s;
        else if (!walk && "walk_active" in a) walk = s;
      } else if (!sharedIds && a.pet_manager_pet_id === pet && a.source_entity) {
        shared.push(s);
      }
    }
    // Compatibilité avec les versions précédentes du capteur « Promenade en cours ».
    if (!walk) walk = all[`sensor.${pet}_promenade_en_cours`] || null;
    if (sharedIds) sharedIds.forEach(id => all[id] && shared.push(all[id]));
    return {profile, events, walk, shared};
  }

  _walkInfo() {
    const w = this._found?.walk, a = w?.attributes || {};
    const active = a.walk_active !== undefined ? Boolean(a.walk_active) : w?.state === "En cours";
    const events = Array.isArray(a.events) ? a.events : [];
    return {
      active,
      startedAt: a.started_at || null,
      pee: events.filter(x => x.type === "pee").length,
      poop: events.filter(x => x.type === "poop").length,
      gps: events.filter(x => x.latitude != null).length,
      distance: Number(a.distance_m) || 0,
    };
  }

  /* ---------- Construction initiale (une seule fois) ---------- */
  _build() {
    if (!this.shadowRoot) this.attachShadow({mode: "open"});
    const categories = [["vaccine","Vaccin"],["medication","Médicament"],["deworming","Vermifuge"],["antiparasitic","Antiparasitaire"],["vet_visit","Vétérinaire"],["examination","Examen"],["other","Autre"]];
    this.shadowRoot.innerHTML = `
      <style>
        :host{display:block;color:var(--primary-text-color)}
        *{box-sizing:border-box}
        ha-card{padding:16px;overflow:hidden}
        button{font:inherit;cursor:pointer;color:inherit}
        button:disabled{opacity:.42;cursor:not-allowed}
        .hero{display:flex;align-items:center;gap:14px;padding:18px;margin:-16px -16px 16px;background:linear-gradient(125deg,color-mix(in srgb,var(--primary-color) 20%,var(--card-background-color,#fff)),var(--card-background-color,#fff) 72%);border-bottom:1px solid var(--divider-color)}
        .avatar{width:82px;height:82px;flex:0 0 82px;border-radius:24px;object-fit:cover;background:var(--secondary-background-color);border:2px solid var(--card-background-color);box-shadow:0 4px 16px #0002;display:grid;place-items:center;font-size:30px}
        h2{font-size:22px;line-height:1.2;margin:0 0 5px}
        .muted,small{color:var(--secondary-text-color)}
        .sub{font-size:13px}
        .pill{display:inline-flex;align-items:center;margin-top:7px;padding:4px 9px;border-radius:20px;background:var(--secondary-background-color);font-size:11px;white-space:nowrap}
        .pill.on{background:color-mix(in srgb,var(--warning-color,#e6a23c) 25%,transparent);color:var(--primary-text-color);font-weight:700}
        .stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin-bottom:6px}
        .stat{padding:12px 10px;border-radius:13px;background:var(--secondary-background-color);min-width:0}
        .stat .value{font-size:20px;font-weight:750;line-height:1.2;overflow-wrap:anywhere}
        .stat small{display:block;font-size:11px;margin-top:4px}
        .section{margin-top:20px}
        .section-head{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px}
        .section h3{font-size:15px;margin:0;font-weight:750}
        .panel{padding:14px;border:1px solid var(--divider-color);border-radius:15px;background:var(--secondary-background-color)}
        .walk-status{display:flex;align-items:center;gap:8px;font-size:13px;font-weight:700;margin-bottom:12px;flex-wrap:wrap}
        .walk-status small{font-weight:500;width:100%;padding-left:17px}
        .status-dot{width:9px;height:9px;border-radius:50%;background:var(--success-color,#43a047);flex:0 0 9px}
        .status-dot.active{background:var(--warning-color,#e6a23c);box-shadow:0 0 0 4px color-mix(in srgb,var(--warning-color,#e6a23c) 18%,transparent);animation:pulse 1.6s infinite}
        @keyframes pulse{50%{box-shadow:0 0 0 7px transparent}}
        .walk-actions{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
        .btn{min-height:42px;padding:8px;border:1px solid var(--divider-color);border-radius:10px;background:var(--card-background-color);font-size:13px;font-weight:650}
        .btn.primary{background:var(--primary-color);color:var(--text-primary-color);border-color:transparent}
        .btn.wide{width:100%;margin-top:8px}
        .alert{padding:10px 12px;border-radius:10px;background:var(--error-color);color:#fff}
        .alert small{display:block;color:#fff;margin-top:5px}
        .care-row{display:flex;justify-content:space-between;gap:8px;padding:7px 0;font-size:13px}
        .care-row+.care-row{border-top:1px solid var(--divider-color)}
        .care-row b{white-space:nowrap}
        .care-row.late span:first-child{color:var(--error-color,#db4437)}
        .care-side{display:flex;align-items:center;gap:8px}
        .care-side .small-btn{padding:3px 8px;font-size:11px}
        .walk-last{font-size:12px;margin:-4px 0 10px 17px}
        .empty-care{font-size:13px;color:var(--success-color,var(--primary-text-color))}
        .actions{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}
        .action{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:5px;min-height:68px;border:1px solid var(--divider-color);border-radius:13px;background:var(--secondary-background-color);font-weight:600;font-size:12px}
        .action span{font-size:21px}
        .action.selected{background:var(--primary-color);color:var(--text-primary-color);border-color:transparent}
        .small-btn{padding:8px 11px;border:1px solid var(--divider-color);border-radius:9px;background:var(--secondary-background-color);font-size:12px}
        .danger{color:var(--error-color)}
        .toolbar{display:flex;flex-wrap:wrap;gap:7px;margin-top:9px}
        .filters{display:flex;gap:7px;flex-wrap:wrap;margin:8px 0}
        input,select,textarea{width:100%;min-width:0;padding:9px 10px;border:1px solid var(--divider-color);border-radius:9px;background:var(--secondary-background-color);color:var(--primary-text-color);font:inherit}
        .filters input{flex:1;min-width:130px;width:auto}
        .filters select{max-width:145px;width:auto}
        .event{display:flex;align-items:center;gap:10px;padding:11px 0;border-bottom:1px solid var(--divider-color)}
        .event[hidden]{display:none}
        .event-icon{width:34px;height:34px;flex:0 0 34px;border-radius:11px;background:var(--secondary-background-color);display:grid;place-items:center}
        .event-main{flex:1;min-width:0}
        .event-main b{font-size:13px}
        .event-main small{display:block;font-size:11px;margin-top:3px}
        .event-main strong{display:block;font-size:13px;margin-top:4px}
        .event-main p{font-size:12px;color:var(--secondary-text-color);margin:4px 0 0;overflow-wrap:anywhere}
        .event-actions{display:flex;gap:4px}
        .event-actions button{width:32px;height:32px;border:0;border-radius:8px;background:var(--secondary-background-color)}
        .event-actions .delete{color:var(--error-color)}
        form{padding:12px;margin-top:10px;border:1px solid var(--divider-color);border-radius:12px}
        form[hidden],[hidden]{display:none!important}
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

        <section class="section">
          <div class="section-head"><h3>🩺 Santé et rappels</h3><button class="small-btn" data-action="open-care">+ Ajouter</button></div>
          <div class="panel" id="care"></div>
        </section>

        <section class="section">
          <div class="section-head"><h3>🐕 Promenade</h3><span class="pill" id="walk-pill"></span></div>
          <div class="panel">
            <div class="walk-status" id="walk-status"></div>
            <div class="walk-actions">
              <button class="btn primary" data-action="walk-start" id="walk-start">▶ Démarrer</button>
              <button class="btn" data-action="walk-pee" id="walk-pee">💦 Pipi</button>
              <button class="btn" data-action="walk-poop" id="walk-poop">💩 Caca</button>
            </div>
            <button class="btn primary wide" data-action="walk-end" id="walk-end">■ Terminer la promenade</button>
          </div>
        </section>

        <section class="section">
          <div class="section-head"><h3>Actions rapides</h3></div>
          <div class="actions">
            <button class="action" data-action="open-log" data-kind="weight"><span>⚖️</span>Poids</button>
            <button class="action" data-action="open-log" data-kind="meal"><span>🍽️</span>Repas</button>
            <button class="action" data-action="open-log" data-kind="water"><span>💧</span>Eau</button>
            <button class="action" data-action="open-care"><span>🩺</span>Soin</button>
          </div>
          <form id="log-form" hidden>
            <div class="form-title" id="log-title"></div>
            <div class="form-grid">
              <label>Type<select name="kind"><option value="weight">Poids</option><option value="meal">Repas</option><option value="water">Eau</option></select></label>
              <label><span id="log-unit">Quantité</span><input name="value" type="number" inputmode="decimal" min="0" step="0.1" required></label>
              <label class="full">Note<input name="note" autocomplete="off"></label>
            </div>
            <div class="form-actions"><button type="submit" class="submit">Enregistrer</button><button type="button" class="small-btn" data-action="close" data-target="log-form">Annuler</button></div>
          </form>
          <form id="health-form" hidden>
            <div class="form-title">Nouveau soin</div>
            <div class="form-grid">
              <label>Catégorie<select name="category">${categories.map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}</select></label>
              <label>Intitulé<input name="title" required autocomplete="off"></label>
              <label>Échéance<input name="due_date" type="date"></label>
              <label>Répéter tous les (jours)<input name="repeat_days" type="number" inputmode="numeric" min="1" max="3650" step="1" placeholder="Ex. 90"></label>
              <label class="full">Détails<textarea name="description"></textarea></label>
            </div>
            <div class="form-actions"><button type="submit" class="submit">Enregistrer le soin</button><button type="button" class="small-btn" data-action="close" data-target="health-form">Annuler</button></div>
          </form>
        </section>

        <details id="devices-details"><summary id="devices-summary">Équipements connectés</summary><div class="devices" id="devices"></div></details>

        <section class="section">
          <div class="section-head"><h3>Journal d'activité</h3><span class="muted" style="font-size:11px" id="count"></span><button class="small-btn" data-action="export">⇩ CSV</button></div>
          <div class="filters">
            <input id="search" type="search" placeholder="Rechercher dans le journal…">
            <select id="filter">
              <option value="all">Tout</option><option value="weight">Poids</option><option value="meal">Repas</option><option value="water">Eau</option>
              <option value="health_event">Soins</option><option value="walk">Promenades</option><option value="pee">Pipi</option><option value="poop">Caca</option>
            </select>
          </div>
          <form id="edit-form" hidden>
            <div class="form-title">Modifier l'événement</div>
            <input type="hidden" name="event_id">
            <div class="form-grid">
              <label>Intitulé<input name="title" autocomplete="off"></label>
              <label id="edit-value-label"><span id="edit-value-unit">Valeur</span><input name="value" type="number" inputmode="decimal" min="0" step="any"></label>
              <label id="edit-due-label">Échéance<input name="due_date" type="date"></label>
              <label id="edit-repeat-label">Répéter tous les (jours)<input name="repeat_days" type="number" inputmode="numeric" min="0" max="3650" step="1"></label>
              <label class="full">Note<textarea name="note"></textarea></label>
            </div>
            <div class="form-actions"><button type="submit" class="submit">Enregistrer</button><button type="button" class="small-btn" data-action="close" data-target="edit-form">Annuler</button></div>
          </form>
          <div id="events"></div>
          <button class="small-btn" id="more" data-action="more" hidden>Afficher plus</button>
        </section>

        <details><summary>Gestion du profil</summary>
          <div class="toolbar"><button class="small-btn" data-action="open-profile">Modifier le profil</button><button class="small-btn danger" data-action="delete-profile">Supprimer le profil</button></div>
          <form id="profile-form" hidden>
            <div class="form-grid">
              <label>Nom<input name="name" required></label>
              <label>Espèce<select name="species"><option value="dog">Chien</option><option value="cat">Chat</option><option value="other">Autre</option></select></label>
              <label>Race<input name="breed"></label>
              <label>Date de naissance<input name="birth_date" type="date"></label>
              <label>Poids actuel (kg)<input name="weight_kg" type="number" inputmode="decimal" min="0" max="200" step="0.1"></label>
              <label>Photo<input name="photo" type="file" accept="image/*"></label>
            </div>
            <div class="form-actions"><button type="submit" class="submit">Enregistrer</button><button type="button" class="small-btn" data-action="close" data-target="profile-form">Annuler</button></div>
          </form>
        </details>
      </ha-card>`;

    const root = this.shadowRoot;
    root.addEventListener("click", ev => this._onClick(ev));
    root.addEventListener("submit", ev => this._onSubmit(ev));
    this.$("search").addEventListener("input", () => this._filterEvents());
    this.$("filter").addEventListener("change", () => this._filterEvents());
    this.$("log-form").elements.kind.addEventListener("change", ev => this._setLogKind(ev.target.value));
    this._built = true;
  }

  /* ---------- Mise à jour des zones dynamiques ---------- */
  _update() {
    if (!this._hass || !this._built) return;
    if (!this._found) this._found = this._collect();
    const e = this.esc.bind(this), pet = this.config.pet_id;
    const {profile, events, shared} = this._found;
    const p = profile?.attributes || {};
    const records = Array.isArray(events?.attributes?.records) ? events.attributes.records : [];
    this._records = records;

    const missing = this.$("missing");
    missing.hidden = Boolean(profile && events);
    missing.textContent = `Aucune entité Pet Manager trouvée pour pet_id « ${pet} ». Vérifiez l'identifiant dans la configuration de la carte.`;

    const today = new Date(); today.setHours(0, 0, 0, 0);
    const isToday = r => { const d = this.parseDate(r.created_at); return d && d >= today; };
    const byDate = (a, b) => (this.parseDate(b.created_at) || 0) - (this.parseDate(a.created_at) || 0);

    const care = records.filter(r => r.type === "health_event" && r.due_date && !r.completed)
      .sort((a, b) => String(a.due_date).localeCompare(String(b.due_date)));
    const overdue = care.filter(r => (this.parseDate(r.due_date) || today) < today);
    const upcoming = care.filter(r => (this.parseDate(r.due_date) || today) >= today);
    const weights = records.filter(r => r.type === "weight" && Number.isFinite(Number(r.value))).sort(byDate);
    const weight = weights.length ? weights[0].value : p.weight_kg;

    // En-tête
    const species = p.species === "dog" ? "Chien" : p.species === "cat" ? "Chat" : "Animal";
    this.$("hero").innerHTML =
      (p.photo ? `<img class="avatar" src="${e(p.photo)}" alt="Photo de ${e(p.name || pet)}">` : `<div class="avatar">🐾</div>`) +
      `<div><h2>${e(p.name || profile?.state || pet)}</h2><div class="sub muted">${species}${p.breed ? " · " + e(p.breed) : ""}</div>` +
      `<span class="pill">${p.birth_date ? "Né(e) le " + e(this.date(p.birth_date)) : "Profil animal"}</span></div>`;

    // Statistiques
    const stat = (value, label) => `<div class="stat"><div class="value">${e(value)}</div><small>${label}</small></div>`;
    this.$("stats").innerHTML =
      stat(weight ?? "—", "Poids (kg)") +
      stat(records.filter(r => r.type === "meal" && isToday(r)).length, "Repas aujourd'hui") +
      stat(records.filter(r => r.type === "walk" && isToday(r)).length, "Promenades aujourd'hui") +
      stat(care.length, "Soins à suivre");

    // Soins (bouton « Fait » : planifie le suivant si le soin est récurrent)
    const careRow = (r, late) => `<div class="care-row${late ? " late" : ""}"><span>${late ? "⚠" : "🩺"} ${e(r.title || "Soin")}` +
      `${r.repeat_days ? ` <small class="muted" title="Tous les ${e(r.repeat_days)} jours">🔁 ${e(r.repeat_days)} j</small>` : ""}</span>` +
      `<span class="care-side"><b>${e(this.date(r.due_date))}</b><button class="small-btn" data-action="care-done" data-id="${e(r.id)}" title="Marquer comme fait">✓ Fait</button></span></div>`;
    this.$("care").innerHTML = (overdue.length || upcoming.length)
      ? (overdue.length ? `<div class="alert"><b>⚠ ${overdue.length} soin(s) en retard</b></div>` : "") +
        overdue.slice(0, 3).map(r => careRow(r, true)).join("") +
        upcoming.slice(0, 3).map(r => careRow(r, false)).join("")
      : `<div class="empty-care">✓ Aucun rappel de soin à venir</div>`;

    // Promenade
    this._renderWalk();

    // Équipements
    this.$("devices-summary").textContent = `Équipements connectés (${shared.length})`;
    this.$("devices").innerHTML = shared.length ? shared.map(s => {
      const a = s.attributes || {};
      const label = a.source_friendly_name || a.friendly_name || a.source_entity || s.entity_id;
      const value = ["unknown", "unavailable"].includes(s.state) ? "Indisponible" : `${s.state} ${a.unit_of_measurement || ""}`;
      return `<div class="device"><span>${e(label)}</span><b>${e(value)}</b></div>`;
    }).join("") : `<p class="empty">Aucun équipement associé.</p>`;

    // Journal
    this._renderEvents(records.slice().sort(byDate));
  }

  _renderWalk() {
    const w = this._walkInfo();
    const pill = this.$("walk-pill");
    pill.textContent = w.active ? "En cours" : "À l'arrêt";
    pill.classList.toggle("on", w.active);
    let detail = "";
    if (w.active) {
      const start = this.parseDate(w.startedAt);
      const elapsed = start ? (Date.now() - start.getTime()) / 1000 : 0;
      detail = `<small>Depuis ${start ? start.toLocaleTimeString("fr-FR", {hour:"2-digit", minute:"2-digit"}) : "—"} · ` +
        `<span id="walk-elapsed">${this.duration(elapsed)}</span>${w.distance ? ` · 📏 ${this.distance(w.distance)}` : ""} · 💦 ${w.pee} · 💩 ${w.poop}${w.gps ? ` · 📍 ${w.gps}` : ""}</small>`;
    } else {
      const last = kind => {
        const all = [];
        (this._records || []).forEach(r => { if (r.type === "walk") (r.events || []).forEach(x => all.push(x)); });
        const found = all.filter(x => x.type === kind && x.created_at)
          .sort((a, b) => (this.parseDate(b.created_at) || 0) - (this.parseDate(a.created_at) || 0))[0];
        return found ? this.ago(found.created_at) : "—";
      };
      detail = `<small>Dernier pipi ${last("pee")} · dernier caca ${last("poop")}</small>`;
    }
    this.$("walk-status").innerHTML = `<span class="status-dot ${w.active ? "active" : ""}"></span>${w.active ? "Promenade en cours" : "Aucune promenade active"}${detail}`;
    if (!this._pending) {
      this.$("walk-start").disabled = w.active;
      this.$("walk-pee").disabled = !w.active;
      this.$("walk-poop").disabled = !w.active;
      this.$("walk-end").disabled = !w.active;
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
    if (r.value !== undefined && r.value !== null) return `<strong>${e(r.value)} ${e(r.unit || "")}</strong>`;
    return "";
  }

  _renderEvents(sorted) {
    const e = this.esc.bind(this);
    this.$("count").textContent = `${sorted.length} entrée(s)`;
    this._sorted = sorted;
    const term = this.$("search").value.trim().toLocaleLowerCase("fr");
    const type = this.$("filter").value;
    const matching = sorted.filter(r => {
      if (type !== "all" && r.type !== type) return false;
      if (!term) return true;
      const text = [r.title, TYPE_LABELS[r.type], r.note, r.description, r.value, this.dateTime(r.created_at)].join(" ").toLocaleLowerCase("fr");
      return text.includes(term);
    });
    const visible = matching.slice(0, this._limit);
    this.$("events").innerHTML = visible.length ? visible.map(r => {
      const label = r.title || TYPE_LABELS[r.type] || r.type || "Événement";
      const note = r.note || r.description;
      return `<article class="event" data-type="${e(r.type)}">` +
        `<div class="event-icon">${TYPE_ICONS[r.type] || "•"}</div>` +
        `<div class="event-main"><b>${e(label)}</b><small>${e(this.dateTime(r.created_at))}${r.due_date ? " · échéance " + e(this.date(r.due_date)) : ""}</small>` +
        `${this._recordValue(r)}${note ? `<p>${e(note)}</p>` : ""}</div>` +
        `<div class="event-actions"><button data-action="edit" data-id="${e(r.id)}" aria-label="Modifier">✎</button>` +
        `<button class="delete" data-action="delete" data-id="${e(r.id)}" aria-label="Supprimer">×</button></div></article>`;
    }).join("") : `<p class="empty">${sorted.length ? "Aucun résultat pour ce filtre." : "Aucune activité enregistrée pour le moment."}</p>`;
    const more = this.$("more");
    more.hidden = matching.length <= visible.length;
    more.textContent = `Afficher plus (${matching.length - visible.length} restante(s))`;
  }

  /* Carnet en CSV (pour le vétérinaire) : sans position GPS. */
  _exportCsv() {
    const cell = v => {
      let s = String(v ?? "").replace(/[\r\n]+/g, " ");
      if (/^[=+\-@]/.test(s)) s = `'${s}`;  // un tableur ne doit pas l'exécuter
      return /[;"]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const rows = [["Date", "Type", "Intitulé", "Valeur", "Unité", "Échéance", "Fait", "Durée (min)", "Distance (m)", "Pipi", "Caca", "Note"]];
    (this._sorted || []).forEach(r => rows.push([
      this.dateTime(r.created_at), TYPE_LABELS[r.type] || r.type, r.title,
      typeof r.value === "number" ? String(r.value).replace(".", ",") : r.value, r.unit,
      r.due_date ? this.date(r.due_date) : "", r.type === "health_event" ? (r.completed ? "oui" : "non") : "",
      r.duration_seconds ? Math.round(r.duration_seconds / 60) : "", r.distance_m, r.pee_count, r.poop_count,
      [r.description, r.note].filter(Boolean).join(" · "),
    ]));
    const blob = new Blob(["\ufeff" + rows.map(r => r.map(cell).join(";")).join("\r\n")], {type: "text/csv;charset=utf-8"});
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `carnet-${this.config.pet_id}.csv`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  }

  _filterEvents() {
    this._limit = PAGE_SIZE;
    if (this._sorted) this._renderEvents(this._sorted);
  }

  /* ---------- Formulaires ---------- */
  _show(id) {
    const sibling = {"log-form": "health-form", "health-form": "log-form"}[id];
    if (sibling) this.$(sibling).hidden = true;
    const form = this.$(id);
    form.hidden = false;
    setTimeout(() => form.scrollIntoView({block: "nearest", behavior: "smooth"}), 0);
    return form;
  }

  _setLogKind(kind) {
    const t = LOG_TYPES[kind] || LOG_TYPES.weight, f = this.$("log-form");
    f.elements.kind.value = kind;
    f.elements.value.step = t.step;
    f.elements.value.max = t.max;
    this.$("log-unit").textContent = `Quantité (${t.unit})`;
    this.$("log-title").textContent = `Nouvelle mesure · ${TYPE_LABELS[kind]}`;
    this.shadowRoot.querySelectorAll('[data-action="open-log"]').forEach(b => b.classList.toggle("selected", b.dataset.kind === kind && !f.hidden));
  }

  _openEdit(record) {
    const f = this.$("edit-form"), el = f.elements;
    el.event_id.value = record.id;
    el.title.value = record.title || TYPE_LABELS[record.type] || "";
    el.note.value = record.note || "";
    const hasValue = record.value !== undefined && record.value !== null;
    this.$("edit-value-label").hidden = !hasValue;
    el.value.value = hasValue ? record.value : "";
    this.$("edit-value-unit").textContent = `Valeur${record.unit ? " (" + record.unit + ")" : ""}`;
    const isCare = record.type === "health_event";
    this.$("edit-due-label").hidden = !isCare;
    this.$("edit-repeat-label").hidden = !isCare;
    el.due_date.value = isCare ? String(record.due_date || "").slice(0, 10) : "";
    el.repeat_days.value = isCare && record.repeat_days ? record.repeat_days : "";
    this._show("edit-form");
    el.title.focus();
  }

  _openProfile() {
    const p = this._found?.profile?.attributes || {}, el = this.$("profile-form").elements;
    el.name.value = p.name || this._found?.profile?.state || this.config.pet_id;
    el.species.value = p.species || "dog";
    el.breed.value = p.breed || "";
    el.birth_date.value = p.birth_date || "";
    el.weight_kg.value = p.weight_kg ?? "";
    el.photo.value = "";
    this._show("profile-form");
  }

  async _walkCall(button, service, data, errorPrefix, success) {
    this._pending = true;
    ["walk-start", "walk-pee", "walk-poop", "walk-end"].forEach(id => { this.$(id).disabled = true; });
    try { await this.run(null, () => this.call(service, data), errorPrefix, success); }
    finally { this._pending = false; this._renderWalk(); }
  }

  async _onClick(ev) {
    const btn = ev.target.closest("[data-action]");
    if (!btn || btn.disabled) return;
    const action = btn.dataset.action;
    switch (action) {
      case "close": {
        const f = this.$(btn.dataset.target); f.reset(); f.hidden = true;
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
      case "open-profile": this._openProfile(); break;
      case "export": this._exportCsv(); break;
      case "more": this._limit += PAGE_SIZE; this._renderEvents(this._sorted || []); break;
      case "walk-start": await this._walkCall(btn, "start_walk", {}, "Impossible de démarrer", "Promenade démarrée"); break;
      case "walk-pee": await this._walkCall(btn, "log_potty", {potty_type: "pee"}, "Enregistrement impossible", "Pipi enregistré"); break;
      case "walk-poop": await this._walkCall(btn, "log_potty", {potty_type: "poop"}, "Enregistrement impossible", "Caca enregistré"); break;
      case "walk-end":
        if (confirm("Terminer cette promenade ?")) await this._walkCall(btn, "end_walk", {}, "Impossible de terminer", "Promenade terminée");
        break;
      case "care-done":
        await this.run(btn, () => this.call("complete_care", {event_id: btn.dataset.id}), "Impossible de valider le soin", "Soin marqué comme fait");
        break;
      case "edit": {
        const r = (this._records || []).find(x => x.id === btn.dataset.id);
        if (r) this._openEdit(r);
        break;
      }
      case "delete":
        if (confirm("Supprimer définitivement cet événement ?"))
          await this.run(btn, () => this.call("delete_event", {event_id: btn.dataset.id}), "Suppression impossible", "Événement supprimé");
        break;
      case "delete-profile":
        if (confirm("Supprimer ce profil et tout son historique ? Cette action est irréversible."))
          await this.run(btn, () => this.call("delete_profile"), "Suppression impossible");
        break;
    }
  }

  async _onSubmit(ev) {
    ev.preventDefault();
    const f = ev.target, d = new FormData(f), submit = f.querySelector('[type="submit"]');
    let ok = false;
    if (f.id === "log-form") {
      const t = LOG_TYPES[d.get("kind")] || LOG_TYPES.weight, value = Number(d.get("value"));
      if (!Number.isFinite(value) || value < 0) { this.toast("Quantité invalide."); return; }
      ok = await this.run(submit, () => this.call(t.service, {[t.field]: value, note: d.get("note") || ""}), "Impossible d'enregistrer", "Mesure enregistrée");
    } else if (f.id === "health-form") {
      const data = {category: d.get("category"), title: String(d.get("title")).trim(), description: d.get("description") || ""};
      if (d.get("due_date")) data.due_date = d.get("due_date");
      const repeat = Number(d.get("repeat_days"));
      if (d.get("repeat_days") !== "" && Number.isInteger(repeat) && repeat > 0) data.repeat_days = repeat;
      ok = await this.run(submit, () => this.call("add_health_event", data), "Impossible d'enregistrer le soin", "Soin enregistré");
    } else if (f.id === "edit-form") {
      const data = {event_id: d.get("event_id"), title: String(d.get("title")).trim(), note: d.get("note") || ""};
      if (!this.$("edit-value-label").hidden) {
        const v = Number(d.get("value"));
        if (d.get("value") === "" || !Number.isFinite(v) || v < 0) { this.toast("Valeur invalide."); return; }
        data.value = v;
      }
      if (!this.$("edit-due-label").hidden && d.get("due_date")) data.due_date = d.get("due_date");
      if (!this.$("edit-repeat-label").hidden) {
        const repeat = d.get("repeat_days") === "" ? 0 : Number(d.get("repeat_days"));
        if (!Number.isInteger(repeat) || repeat < 0) { this.toast("Récurrence invalide."); return; }
        data.repeat_days = repeat;
      }
      ok = await this.run(submit, () => this.call("edit_event", data), "Modification impossible", "Événement modifié");
    } else if (f.id === "profile-form") {
      ok = await this.run(submit, async () => {
        const payload = {name: String(d.get("name")).trim(), species: d.get("species"), breed: d.get("breed") || ""};
        if (d.get("birth_date")) payload.birth_date = d.get("birth_date");
        if (d.get("weight_kg") !== "") payload.weight_kg = Number(d.get("weight_kg"));
        const file = f.elements.photo.files[0];
        if (file) payload.photo = await this.photo(file);
        await this.call("update_profile", payload);
      }, "Impossible de modifier le profil", "Profil mis à jour");
    }
    if (ok) {
      f.reset(); f.hidden = true;
      if (f.id === "log-form") this._setLogKind("weight");
    }
  }
}

if (!customElements.get("pet-manager-card")) customElements.define("pet-manager-card", PetManagerCard);
window.customCards = window.customCards || [];
if (!window.customCards.some(c => c.type === "pet-manager-card")) {
  window.customCards.push({type: "pet-manager-card", name: "Pet Manager", description: "Tableau de bord animalier : santé, activités, repas et promenades.", preview: false});
}
console.info(`%c PET-MANAGER-CARD %c v${PM_VERSION} `, "background:#6d4aff;color:#fff;border-radius:3px 0 0 3px", "background:#333;color:#fff;border-radius:0 3px 3px 0");
