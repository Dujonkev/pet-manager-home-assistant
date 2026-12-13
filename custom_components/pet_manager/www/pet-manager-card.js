class PetManagerCard extends HTMLElement {
  setConfig(config) {
    if (!config.pet_id) throw new Error("pet_id is required");
    this.config = config;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
  }
  set hass(value) { this._hass = value; this.render(); }
  getCardSize() { return 6; }
  esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, c => ({
      "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
    })[c]);
  }
  call(service, data) {
    return this._hass.callService("pet_manager", service, Object.assign({pet_id:this.config.pet_id}, data));
  }
  async photo(file) {
    if (!file) return;
    if (!file.type.startsWith("image/")) { alert("Select an image file."); return; }
    const img = new Image(), url = URL.createObjectURL(file);
    img.src = url; await img.decode();
    const scale = Math.min(1, 640 / Math.max(img.width, img.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(img.width * scale); canvas.height = Math.round(img.height * scale);
    canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
    URL.revokeObjectURL(url);
    return canvas.toDataURL("image/jpeg", 0.75);
  }
  render() {
    if (!this._hass || !this.shadowRoot) return;
    const pet = this.config.pet_id;
    const states = Object.values(this._hass.states);
    const profileState = this.config.profile_entity ? this._hass.states[this.config.profile_entity] :
      states.find(s => s.attributes?.pet_id === pet && s.attributes?.species);
    const eventsState = this.config.events_entity ? this._hass.states[this.config.events_entity] :
      states.find(s => s.attributes?.pet_id === pet && Array.isArray(s.attributes?.records));
    const p = profileState?.attributes || {};
    const records = eventsState?.attributes?.records || [];
    const e = this.esc.bind(this);
    const sharedStates = this.config.shared_entities?.length ?
      this.config.shared_entities.map(id => this._hass.states[id]).filter(Boolean) :
      states.filter(s => s.attributes?.pet_manager_pet_id === pet && s.attributes?.source_entity);
    const shared = sharedStates.map(state => {
      const label = state.attributes?.source_friendly_name || state.attributes?.friendly_name ||
        state.attributes?.source_entity || state.entity_id;
      return '<div><b>' + e(label) + '</b><small>' + e(state.state) + ' ' +
        e(state.attributes?.unit_of_measurement || '') + '</small></div>';
    }).join('');
    const rows = records.slice().reverse().map(r => {
      const label = r.title || ({weight:"Poids",meal:"Repas",water:"Eau",health_event:"Soin",walk:"Promenade"}[r.type] || r.type);
      const when = r.created_at ? new Date(r.created_at).toLocaleString("fr-FR") : "";
      const amount = r.value !== undefined ? '<p><b>'+e(r.value)+' '+e(r.unit || '')+'</b></p>' : '';
      return '<div class="event"><div><b>'+e(label)+'</b><small>'+e(when)+(r.due_date ? " · échéance "+e(r.due_date) : "")+'</small>'+amount+
        (r.note ? '<p>'+e(r.note)+'</p>' : '')+'</div><div><button class="edit" data-id="'+e(r.id)+'">Modifier</button> <button class="delete" data-id="'+e(r.id)+'">×</button></div></div>';
    }).join("");
    this.shadowRoot.innerHTML =
      '<style>:host{display:block;color:var(--primary-text-color)}.card{padding:16px;background:var(--ha-card-background,var(--card-background-color));border-radius:12px;box-shadow:var(--ha-card-box-shadow)}header{display:flex;gap:14px;align-items:center;margin-bottom:12px}.avatar{width:64px;height:64px;object-fit:cover;border-radius:50%;background:var(--secondary-background-color)}h2{margin:0 0 4px;font-size:20px}small,.muted{display:block;color:var(--secondary-text-color);font-size:12px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px}label{display:flex;flex-direction:column;gap:5px;font-size:13px;margin:8px 0}input,select,textarea{box-sizing:border-box;width:100%;padding:9px;border:1px solid var(--divider-color);border-radius:8px;background:var(--secondary-background-color);color:var(--primary-text-color)}button{border:0;border-radius:8px;padding:9px 12px;background:var(--primary-color);color:var(--text-primary-color);cursor:pointer}button.secondary,.edit{background:var(--secondary-background-color);color:var(--primary-text-color)}.delete{background:var(--error-color)}form{padding:12px;border:1px solid var(--divider-color);border-radius:10px;margin:12px 0}form h3{margin:0 0 8px}.toolbar{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0}.event{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:10px 0;border-bottom:1px solid var(--divider-color)}.event p{margin:4px 0}.hint{font-size:12px;color:var(--secondary-text-color)}details{margin-top:12px}summary{cursor:pointer;font-weight:600;padding:8px 0}</style>'+
      '<ha-card class="card"><header>'+(p.photo?'<img class="avatar" src="'+e(p.photo)+'">':'<div class="avatar" style="display:grid;place-items:center">🐾</div>')+
      '<div><h2>'+e(p.name || pet)+'</h2><span class="muted">'+e(p.species || "Animal")+(p.breed?" · "+e(p.breed):"")+'</span><small>'+records.length+' événement(s)</small></div></header>'+
      (sharedStates.length ? '<details><summary>Equipements connectes</summary><div class="grid">'+shared+'</div></details>' : '')+
      '<div class="toolbar"><button id="profile">Modifier le profil</button><button id="health" class="secondary">Ajouter un soin</button><button id="remove-profile" class="delete">Supprimer le profil</button></div>'+
      '<form id="profile-form" hidden><h3>Profil</h3><div class="grid">'+
      '<label>Nom<input name="name" required value="'+e(p.name || pet)+'"></label>'+
      '<label>Espèce<select name="species"><option value="dog" '+(p.species==="dog"?"selected":"") +'>Chien</option><option value="cat" '+(p.species==="cat"?"selected":"") +'>Chat</option><option value="other" '+(p.species==="other"?"selected":"") +'>Autre</option></select></label>'+
      '<label>Race<input name="breed" value="'+e(p.breed || "")+'"></label><label>Naissance<input name="birth_date" type="date" value="'+e(p.birth_date || "")+'"></label>'+
      '<label>Poids kg<input name="weight_kg" type="number" min="0" step="0.1" value="'+e(p.weight_kg ?? "")+'"></label><label>Photo<input name="photo" type="file" accept="image/*"></label></div>'+
      '<p class="hint">La photo est redimensionnée avant stockage dans le profil.</p><button type="submit">Enregistrer</button> <button type="button" class="secondary" data-close="profile-form">Annuler</button></form>'+
      '<form id="health-form" hidden><h3>Nouveau soin / rappel</h3><div class="grid"><label>Catégorie<select name="category"><option value="vaccine">Vaccin</option><option value="medication">Médicament</option><option value="deworming">Vermifuge</option><option value="antiparasitic">Antiparasitaire</option><option value="vet_visit">Vétérinaire</option><option value="other">Autre</option></select></label>'+
      '<label>Intitulé<input name="title" required></label><label>Échéance<input name="due_date" type="date"></label></div><label>Détails<textarea name="description"></textarea></label><button type="submit">Enregistrer</button> <button type="button" class="secondary" data-close="health-form">Annuler</button></form>'+
      '<details><summary>Ajouter poids, repas ou eau</summary><form id="log-form"><div class="grid"><label>Type<select name="kind"><option value="weight">Poids</option><option value="meal">Repas</option><option value="water">Eau</option></select></label><label>Quantité<input name="value" type="number" min="0" step="0.1" required></label><label>Note<input name="note"></label></div><button type="submit">Ajouter</button><p class="hint">Poids : kg · Repas : g · Eau : ml</p></form></details>'+
      '<details open><summary>Historique</summary>'+(rows || '<p class="muted">Aucun événement enregistré.</p>')+'</details></ha-card>';
    this.shadowRoot.getElementById("profile").onclick = () => this.shadowRoot.getElementById("profile-form").hidden = false;
    this.shadowRoot.getElementById("health").onclick = () => this.shadowRoot.getElementById("health-form").hidden = false;
    this.shadowRoot.getElementById("remove-profile").onclick = async () => {
      if (confirm("Supprimer ce profil et tout son historique ? Cette action est irreversible.")) {
        await this.call("delete_profile", {});
      }
    };
    this.shadowRoot.querySelectorAll("[data-close]").forEach(b => b.onclick = () => this.shadowRoot.getElementById(b.dataset.close).hidden = true);
    this.shadowRoot.getElementById("profile-form").onsubmit = async ev => {
      ev.preventDefault(); const f = ev.currentTarget, d = new FormData(f);
      const payload = {name:d.get("name"),species:d.get("species"),breed:d.get("breed"),
        birth_date:d.get("birth_date") || undefined,weight_kg:d.get("weight_kg") ? Number(d.get("weight_kg")) : undefined};
      if (f.elements.photo.files[0]) payload.photo = await this.photo(f.elements.photo.files[0]);
      await this.call("update_profile", payload);
      f.hidden = true;
    };
    this.shadowRoot.getElementById("health-form").onsubmit = async ev => {
      ev.preventDefault(); const d = new FormData(ev.currentTarget);
      await this.call("add_health_event", {category:d.get("category"),title:d.get("title"),due_date:d.get("due_date") || undefined,description:d.get("description") || ""});
      ev.currentTarget.reset(); ev.currentTarget.hidden = true;
    };
    this.shadowRoot.getElementById("log-form").onsubmit = async ev => {
      ev.preventDefault(); const d = new FormData(ev.currentTarget), k = d.get("kind"), v = Number(d.get("value"));
      const service = k==="weight"?"log_weight":k==="meal"?"log_meal":"log_water";
      const field = k==="weight"?"weight_kg":k==="meal"?"amount_g":"amount_ml";
      await this.call(service, {[field]:v,note:d.get("note") || ""}); ev.currentTarget.reset();
    };
    this.shadowRoot.querySelectorAll(".event .delete").forEach(b => b.onclick = async () => {
      if (confirm("Supprimer cet événement ?")) await this.call("delete_event",{event_id:b.dataset.id});
    });
    this.shadowRoot.querySelectorAll(".edit").forEach(b => b.onclick = async () => {
      const r = records.find(x => x.id===b.dataset.id); if (!r) return;
      const title = prompt("Intitulé",r.title || ""); if (title===null) return;
      const note = prompt("Note",r.note || ""); if (note===null) return;
      const data = {event_id:r.id,title,note};
      if (r.value !== undefined) {
        const amount = prompt("Valeur ("+(r.unit || "")+")",String(r.value));
        if (amount===null) return;
        if (!Number.isFinite(Number(amount)) || Number(amount)<0) { alert("Valeur invalide."); return; }
        data.value=Number(amount);
      }
      if (r.due_date) { const due = prompt("Échéance AAAA-MM-JJ",r.due_date); if (due===null) return; data.due_date=due; }
      await this.call("edit_event",data);
    });
  }
  static getStubConfig() { return {pet_id:"django"}; }
}
if (!customElements.get("pet-manager-card")) customElements.define("pet-manager-card",PetManagerCard);
window.customCards = window.customCards || [];
window.customCards.push({type:"pet-manager-card",name:"Pet Manager",description:"Gestion des profils et du carnet des animaux."});