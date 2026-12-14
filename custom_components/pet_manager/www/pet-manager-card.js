class PetManagerCard extends HTMLElement {
  setConfig(config) {
    if (!config.pet_id) throw new Error("pet_id is required");
    this.config = config;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
  }
  set hass(value) { this._hass = value; this.render(); }
  getCardSize() { return 8; }
  esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, c => ({
      "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
    })[c]);
  }
  call(service, data = {}) {
    return this._hass.callService("pet_manager", service, {pet_id:this.config.pet_id, ...data});
  }
  date(value, options = {}) {
    if (!value) return "—";
    const d = new Date(value);
    return Number.isNaN(d.getTime()) ? this.esc(value) : d.toLocaleDateString("fr-FR", options);
  }
  async photo(file) {
    if (!file) return;
    if (!file.type.startsWith("image/")) throw new Error("Le fichier doit être une image.");
    const img = new Image(), url = URL.createObjectURL(file);
    try {
      img.src = url; await img.decode();
      const scale = Math.min(1, 720 / Math.max(img.width, img.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(img.width * scale); canvas.height = Math.round(img.height * scale);
      canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
      return canvas.toDataURL("image/jpeg", 0.78);
    } finally { URL.revokeObjectURL(url); }
  }
  render() {
    if (!this._hass || !this.shadowRoot) return;
    const pet = this.config.pet_id, states = Object.values(this._hass.states), e = this.esc.bind(this);
    const profileState = this.config.profile_entity ? this._hass.states[this.config.profile_entity] :
      states.find(s => s.attributes?.pet_id === pet && s.attributes?.species);
    const eventsState = this.config.events_entity ? this._hass.states[this.config.events_entity] :
      states.find(s => s.attributes?.pet_id === pet && Array.isArray(s.attributes?.records));
    const p = profileState?.attributes || {}, records = (eventsState?.attributes?.records || []).slice();
    const walkStatusState = states.find(x => x.entity_id?.includes(pet) &&
      (x.attributes?.friendly_name || "").toLocaleLowerCase("fr").includes("promenade en cours"));
    const walkActive = walkStatusState?.state === "En cours";
    const sorted = records.slice().sort((a,b) => new Date(b.created_at || 0)-new Date(a.created_at || 0));
    const today = new Date(); today.setHours(0,0,0,0);
    const care = records.filter(r => r.type === "health_event" && r.due_date && !r.completed)
      .sort((a,b) => String(a.due_date).localeCompare(String(b.due_date)));
    const overdue = care.filter(r => new Date(r.due_date+"T00:00:00") < today);
    const nextCare = care.filter(r => new Date(r.due_date+"T00:00:00") >= today).slice(0,3);
    const weights = records.filter(r => r.type === "weight" && Number.isFinite(Number(r.value)));
    const latestWeight = weights.length ? weights.sort((a,b)=>new Date(b.created_at)-new Date(a.created_at))[0] : null;
    const todayRecords = records.filter(r => r.created_at && new Date(r.created_at) >= today);
    const walk = records.filter(r => r.type === "walk");
    const sharedStates = this.config.shared_entities?.length ?
      this.config.shared_entities.map(id => this._hass.states[id]).filter(Boolean) :
      states.filter(s => s.attributes?.pet_manager_pet_id === pet && s.attributes?.source_entity);
    const shared = sharedStates.map(s => {
      const label = s.attributes?.source_friendly_name || s.attributes?.friendly_name || s.attributes?.source_entity || s.entity_id;
      return '<div class="device"><span>'+e(label)+'</span><b>'+e(s.state)+' '+e(s.attributes?.unit_of_measurement || '')+'</b></div>';
    }).join("");
    const typeLabels = {weight:"Poids",meal:"Repas",water:"Eau",health_event:"Soin",walk:"Promenade",pee:"Pipi",poop:"Caca"};
    const typeIcons = {weight:"⚖️",meal:"🍽️",water:"💧",health_event:"🩺",walk:"🐾",pee:"💦",poop:"💩"};
    const recordValue = r => r.value !== undefined ? '<strong>'+e(r.value)+' '+e(r.unit || '')+'</strong>' :
      r.duration_seconds ? '<strong>'+Math.round(r.duration_seconds/60)+' min</strong>' : "";
    const rows = sorted.map(r => {
      const label = r.title || typeLabels[r.type] || r.type || "Événement";
      return '<article class="event" data-type="'+e(r.type)+'"><div class="event-icon">'+(typeIcons[r.type] || "•")+'</div><div class="event-main"><b>'+e(label)+'</b><small>'+e(this.date(r.created_at,{day:"2-digit",month:"short",year:"numeric",hour:"2-digit",minute:"2-digit"}))+(r.due_date?" · échéance "+e(this.date(r.due_date)):"")+'</small>'+
        recordValue(r)+(r.note || r.description ? '<p>'+e(r.note || r.description)+'</p>' : '')+'</div><div class="event-actions"><button class="edit" data-id="'+e(r.id)+'" aria-label="Modifier">✎</button><button class="delete" data-id="'+e(r.id)+'" aria-label="Supprimer">×</button></div></article>';
    }).join("");
    const careHtml = overdue.length ?
      '<div class="alert"><b>⚠ '+overdue.length+' soin(s) en retard</b>'+overdue.slice(0,3).map(r=>'<small>'+e(r.title || "Soin")+' · '+e(this.date(r.due_date))+'</small>').join("")+'</div>' :
      nextCare.length ? '<div class="care-list">'+nextCare.map(r=>'<div class="care-row"><span>🩺 '+e(r.title || "Soin")+'</span><b>'+e(this.date(r.due_date))+'</b></div>').join("")+'</div>' :
      '<div class="empty-care">✓ Aucun rappel de soin à venir</div>';
    this.shadowRoot.innerHTML = `
      <style>
        :host{display:block;color:var(--primary-text-color);--pm-accent:var(--primary-color)}
        *{box-sizing:border-box}.shell{padding:16px;background:var(--ha-card-background,var(--card-background-color));border:1px solid var(--divider-color);border-radius:18px;box-shadow:var(--ha-card-box-shadow)}
        .hero{display:flex;align-items:center;gap:14px;padding:18px;margin:-16px -16px 16px;border-radius:17px 17px 0 0;background:linear-gradient(125deg,color-mix(in srgb,var(--primary-color) 20%,var(--card-background-color)),var(--card-background-color) 72%);border-bottom:1px solid var(--divider-color)}.avatar{width:82px;height:82px;flex:0 0 82px;border-radius:24px;object-fit:cover;background:var(--secondary-background-color);border:2px solid var(--card-background-color);box-shadow:0 4px 16px #0002}
        h2{font-size:22px;line-height:1.2;margin:0 0 5px}.muted,small{color:var(--secondary-text-color)}.sub{font-size:13px}.pill{display:inline-flex;margin-top:7px;padding:4px 9px;border-radius:20px;background:var(--secondary-background-color);font-size:11px}
        .stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin-bottom:14px}.stat{padding:12px 10px;border-radius:13px;background:var(--secondary-background-color);min-width:0}.stat .value{font-size:20px;font-weight:750;line-height:1.2}.stat small{display:block;font-size:11px;margin-top:4px}
        .section{margin-top:20px}.section-head{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px}.section h3{font-size:15px;margin:0;font-weight:750}.walk-panel{padding:14px;border:1px solid var(--divider-color);border-radius:15px;background:var(--secondary-background-color)}.walk-status{display:flex;align-items:center;gap:8px;font-size:13px;font-weight:700;margin-bottom:12px}.status-dot{width:9px;height:9px;border-radius:50%;background:var(--success-color,#43a047)}.status-dot.active{background:var(--warning-color,#e6a23c);box-shadow:0 0 0 4px color-mix(in srgb,var(--warning-color,#e6a23c) 18%,transparent)}.walk-actions{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}.walk-actions button{min-height:42px;border:1px solid var(--divider-color);border-radius:10px;background:var(--card-background-color);color:var(--primary-text-color);font-size:12px;font-weight:650}.walk-actions .start{background:var(--primary-color);color:var(--text-primary-color);border-color:transparent}.walk-actions button:disabled{opacity:.42;cursor:not-allowed}.care{padding:13px;border:1px solid var(--divider-color);border-radius:14px}.alert{padding:10px 12px;border-radius:10px;background:var(--error-color);color:white}.alert small{display:block;color:white;margin-top:5px}.care-row{display:flex;justify-content:space-between;gap:8px;padding:7px 0;font-size:13px}.care-row+ .care-row{border-top:1px solid var(--divider-color)}.care-row b{white-space:nowrap}.empty-care{font-size:13px;color:var(--success-color,var(--primary-text-color))}
        .actions{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}.action{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:5px;min-height:68px;border:1px solid var(--divider-color);border-radius:13px;background:var(--secondary-background-color);color:var(--primary-text-color);font-weight:600;font-size:12px;cursor:pointer}.action span{font-size:21px}.action.primary{background:var(--primary-color);color:var(--text-primary-color);border-color:transparent}
        button{font:inherit;cursor:pointer}.toolbar{display:flex;flex-wrap:wrap;gap:7px}.toolbar button,.small-btn{padding:8px 11px;border:1px solid var(--divider-color);border-radius:9px;background:var(--secondary-background-color);color:var(--primary-text-color);font-size:12px}.toolbar .danger,.delete{color:var(--error-color)}
        .filters{display:flex;gap:7px;flex-wrap:wrap;margin:8px 0}.filters input,.filters select,input,select,textarea{min-width:0;padding:9px 10px;border:1px solid var(--divider-color);border-radius:9px;background:var(--secondary-background-color);color:var(--primary-text-color);font:inherit}.filters input{flex:1;min-width:130px}.filters select{max-width:145px}
        .event{display:flex;align-items:center;gap:10px;padding:11px 0;border-bottom:1px solid var(--divider-color)}.event-icon{width:34px;height:34px;flex:0 0 34px;border-radius:11px;background:var(--secondary-background-color);display:grid;place-items:center}.event-main{flex:1;min-width:0}.event-main b{font-size:13px}.event-main small{display:block;font-size:11px;margin-top:3px}.event-main strong{display:block;font-size:13px;margin-top:4px}.event-main p{font-size:12px;color:var(--secondary-text-color);margin:4px 0 0;overflow-wrap:anywhere}.event-actions{display:flex;gap:4px}.event-actions button{width:30px;height:30px;border:0;border-radius:8px;background:var(--secondary-background-color);color:var(--primary-text-color)}.event-actions .delete{color:var(--error-color)}
        form{padding:12px;margin-top:10px;border:1px solid var(--divider-color);border-radius:12px}form[hidden]{display:none!important}.form-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}label{display:flex;flex-direction:column;gap:5px;font-size:12px;margin:6px 0}label.full{grid-column:1/-1}input,select,textarea{width:100%}textarea{resize:vertical;min-height:65px}form button{padding:9px 12px;border:0;border-radius:9px;background:var(--primary-color);color:var(--text-primary-color);margin-top:8px}.form-actions{display:flex;gap:7px}.devices{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.device{padding:10px;border-radius:10px;background:var(--secondary-background-color);font-size:12px}.device span,.device b{display:block}.device b{margin-top:4px}.empty{padding:16px;text-align:center;color:var(--secondary-text-color);font-size:13px}
        details summary{cursor:pointer;font-weight:650;font-size:14px;padding:4px 0}details{margin-top:15px}
        @media(max-width:430px){.stats{grid-template-columns:repeat(2,minmax(0,1fr))}.actions{grid-template-columns:repeat(2,minmax(0,1fr))}.hero{gap:10px}.avatar{width:62px;height:62px;flex-basis:62px}.form-grid{grid-template-columns:1fr}.devices{grid-template-columns:1fr}}
      </style>
      <ha-card class="shell">
        <header class="hero">
          ${p.photo ? '<img class="avatar" src="'+e(p.photo)+'" alt="Photo de '+e(p.name || pet)+'">' : '<div class="avatar" style="display:grid;place-items:center;font-size:30px">🐾</div>'}
          <div><h2>${e(p.name || pet)}</h2><div class="sub muted">${e(p.species==="dog"?"Chien":p.species==="cat"?"Chat":"Animal")}${p.breed?" · "+e(p.breed):""}</div><span class="pill">${e(p.birth_date ? "Né(e) le "+this.date(p.birth_date) : "Profil animal")}</span></div>
        </header>
        <div class="stats">
          <div class="stat"><div class="value">${latestWeight?e(latestWeight.value):"—"}</div><small>Poids (kg)</small></div>
          <div class="stat"><div class="value">${todayRecords.filter(r=>r.type==="meal").length}</div><small>Repas aujourd'hui</small></div>
          <div class="stat"><div class="value">${walk.filter(r=>r.created_at && new Date(r.created_at)>=today).length}</div><small>Promenades aujourd'hui</small></div>
          <div class="stat"><div class="value">${care.length}</div><small>Soins à suivre</small></div>
        </div>
        <section class="section"><div class="section-head"><h3>🩺 Santé et rappels</h3><button class="small-btn" id="add-care">+ Ajouter</button></div><div class="care">${careHtml}</div></section>
        <section class="section"><div class="section-head"><h3>🐕 Promenade</h3><span class="pill">${walkActive?"En cours":"À l'arrêt"}</span></div><div class="walk-panel"><div class="walk-status"><span class="status-dot ${walkActive?"active":""}"></span>${walkActive?"Promenade en cours":"Aucune promenade active"}</div><div class="walk-actions"><button class="start" id="walk-start" ${walkActive?"disabled":""}>▶ Démarrer</button><button id="walk-pee" ${walkActive?"":"disabled"}>💧 Pipi</button><button id="walk-poop" ${walkActive?"":"disabled"}>💩 Caca</button></div><button id="walk-end" style="width:100%;margin-top:8px;min-height:40px;border:0;border-radius:10px;background:var(--primary-color);color:var(--text-primary-color);font-weight:700" ${walkActive?"":"disabled"}>■ Terminer la promenade</button></div></section>
        <section class="section"><div class="section-head"><h3>Actions rapides</h3></div><div class="actions">
          <button class="action primary" id="quick-weight"><span>⚖️</span>Poids</button>
          <button class="action" id="quick-meal"><span>🍽️</span>Repas</button>
          <button class="action" id="quick-water"><span>💧</span>Eau</button>
          <button class="action" id="quick-care"><span>🩺</span>Soin</button>
        </div>
        <form id="log-form" hidden><div class="form-grid"><label>Type<select name="kind"><option value="weight">Poids</option><option value="meal">Repas</option><option value="water">Eau</option></select></label><label>Quantité<input name="value" type="number" min="0" step="0.1" required></label><label class="full">Note<input name="note"></label></div><div class="form-actions"><button type="submit">Enregistrer</button><button type="button" class="small-btn" data-close="log-form">Annuler</button></div></form>
        <form id="health-form" hidden><div class="form-grid"><label>Catégorie<select name="category"><option value="vaccine">Vaccin</option><option value="medication">Médicament</option><option value="deworming">Vermifuge</option><option value="antiparasitic">Antiparasitaire</option><option value="vet_visit">Vétérinaire</option><option value="examination">Examen</option><option value="other">Autre</option></select></label><label>Intitulé<input name="title" required></label><label>Échéance<input name="due_date" type="date"></label><label class="full">Détails<textarea name="description"></textarea></label></div><div class="form-actions"><button type="submit">Enregistrer le soin</button><button type="button" class="small-btn" data-close="health-form">Annuler</button></div></form>
        </section>
        <details><summary>Équipements connectés (${sharedStates.length})</summary><div class="devices" style="margin-top:9px">${shared || '<p class="empty">Aucun équipement associé.</p>'}</div></details>
        <section class="section"><div class="section-head"><h3>Journal d'activité</h3><span class="muted" style="font-size:11px">${records.length} entrée(s)</span></div>
          <div class="filters"><input id="search" type="search" placeholder="Rechercher dans le journal…"><select id="filter"><option value="all">Tout</option><option value="weight">Poids</option><option value="meal">Repas</option><option value="water">Eau</option><option value="health_event">Soins</option><option value="walk">Promenades</option><option value="pee">Pipi</option><option value="poop">Caca</option></select></div>
          <div id="events">${rows || '<p class="empty">Aucune activité enregistrée pour le moment.</p>'}</div>
        </section>
        <details><summary>Gestion du profil</summary>
          <div class="toolbar" style="margin-top:9px"><button id="profile">Modifier le profil</button><button id="remove-profile" class="danger">Supprimer le profil</button></div>
          <form id="profile-form" hidden><div class="form-grid">
            <label>Nom<input name="name" required value="${e(p.name || pet)}"></label>
            <label>Espèce<select name="species"><option value="dog" ${p.species==="dog"?"selected":""}>Chien</option><option value="cat" ${p.species==="cat"?"selected":""}>Chat</option><option value="other" ${p.species==="other"?"selected":""}>Autre</option></select></label>
            <label>Race<input name="breed" value="${e(p.breed || "")}"></label><label>Date de naissance<input name="birth_date" type="date" value="${e(p.birth_date || "")}"></label>
            <label>Poids actuel (kg)<input name="weight_kg" type="number" min="0" step="0.1" value="${e(p.weight_kg ?? "")}"></label><label>Photo<input name="photo" type="file" accept="image/*"></label>
          </div><div class="form-actions"><button type="submit">Enregistrer</button><button type="button" class="small-btn" data-close="profile-form">Annuler</button></div></form>
        </details>
      </ha-card>`;
    const root = this.shadowRoot, show = id => { root.getElementById(id).hidden = false; };
    root.getElementById("walk-start").onclick = async () => { try { await this.call("start_walk"); } catch(err) { alert("Impossible de démarrer : "+(err.message||err)); } };
    root.getElementById("walk-pee").onclick = async () => { try { await this.call("log_potty",{potty_type:"pee"}); } catch(err) { alert("Enregistrement impossible : "+(err.message||err)); } };
    root.getElementById("walk-poop").onclick = async () => { try { await this.call("log_potty",{potty_type:"poop"}); } catch(err) { alert("Enregistrement impossible : "+(err.message||err)); } };
    root.getElementById("walk-end").onclick = async () => { if(confirm("Terminer cette promenade ?")) { try { await this.call("end_walk"); } catch(err) { alert("Impossible de terminer : "+(err.message||err)); } } };
    root.getElementById("add-care").onclick = () => show("health-form");
    root.getElementById("quick-care").onclick = () => show("health-form");
    root.getElementById("quick-weight").onclick = () => { show("log-form"); root.querySelector('[name="kind"]').value="weight"; };
    root.getElementById("quick-meal").onclick = () => { show("log-form"); root.querySelector('[name="kind"]').value="meal"; };
    root.getElementById("quick-water").onclick = () => { show("log-form"); root.querySelector('[name="kind"]').value="water"; };
    root.getElementById("profile").onclick = () => show("profile-form");
    root.querySelectorAll("[data-close]").forEach(b=>b.onclick=()=>root.getElementById(b.dataset.close).hidden=true);
    const filterEvents = () => {
      const term=root.getElementById("search").value.toLocaleLowerCase("fr"), type=root.getElementById("filter").value;
      root.querySelectorAll(".event").forEach(row=>{
        row.hidden = (type!=="all" && row.dataset.type!==type) || !row.textContent.toLocaleLowerCase("fr").includes(term);
      });
    };
    root.getElementById("search").oninput=filterEvents; root.getElementById("filter").onchange=filterEvents;
    root.getElementById("log-form").onsubmit=async ev=>{
      ev.preventDefault(); const f=ev.currentTarget,d=new FormData(f),k=d.get("kind"),v=Number(d.get("value"));
      const service=k==="weight"?"log_weight":k==="meal"?"log_meal":"log_water";
      const field=k==="weight"?"weight_kg":k==="meal"?"amount_g":"amount_ml";
      try { await this.call(service,{[field]:v,note:d.get("note")||""}); f.reset(); f.hidden=true; }
      catch(err){ alert("Impossible d'enregistrer : "+(err.message||err)); }
    };
    root.getElementById("health-form").onsubmit=async ev=>{
      ev.preventDefault(); const f=ev.currentTarget,d=new FormData(f);
      try { await this.call("add_health_event",{category:d.get("category"),title:d.get("title"),due_date:d.get("due_date")||undefined,description:d.get("description")||""}); f.reset(); f.hidden=true; }
      catch(err){ alert("Impossible d'enregistrer le soin : "+(err.message||err)); }
    };
    root.getElementById("profile-form").onsubmit=async ev=>{
      ev.preventDefault(); const f=ev.currentTarget,d=new FormData(f),payload={name:d.get("name"),species:d.get("species"),breed:d.get("breed"),birth_date:d.get("birth_date")||undefined,weight_kg:d.get("weight_kg")?Number(d.get("weight_kg")):undefined};
      try { if(f.elements.photo.files[0]) payload.photo=await this.photo(f.elements.photo.files[0]); await this.call("update_profile",payload); f.hidden=true; }
      catch(err){ alert("Impossible de modifier le profil : "+(err.message||err)); }
    };
    root.getElementById("remove-profile").onclick=async()=>{
      if(confirm("Supprimer ce profil et tout son historique ? Cette action est irréversible.")){
        try { await this.call("delete_profile"); } catch(err){ alert("Suppression impossible : "+(err.message||err)); }
      }
    };
    root.querySelectorAll(".event .delete").forEach(b=>b.onclick=async()=>{
      if(confirm("Supprimer définitivement cet événement ?")){
        try { await this.call("delete_event",{event_id:b.dataset.id}); } catch(err){ alert("Suppression impossible : "+(err.message||err)); }
      }
    });
    root.querySelectorAll(".event .edit").forEach(b=>b.onclick=async()=>{
      const r=records.find(x=>x.id===b.dataset.id); if(!r)return;
      const title=prompt("Intitulé",r.title||typeLabels[r.type]||""); if(title===null)return;
      const note=prompt("Note",r.note||""); if(note===null)return;
      const data={event_id:r.id,title,note};
      if(r.value!==undefined){const amount=prompt("Valeur ("+(r.unit||"")+")",String(r.value));if(amount===null)return;if(!Number.isFinite(Number(amount))||Number(amount)<0){alert("Valeur invalide.");return;}data.value=Number(amount);}
      if(r.due_date){const due=prompt("Échéance AAAA-MM-JJ",r.due_date);if(due===null)return;data.due_date=due;}
      try { await this.call("edit_event",data); } catch(err){ alert("Modification impossible : "+(err.message||err)); }
    });
  }
  static getStubConfig() { return {pet_id:"django"}; }
}
if (!customElements.get("pet-manager-card")) customElements.define("pet-manager-card",PetManagerCard);
window.customCards = window.customCards || [];
window.customCards.push({type:"pet-manager-card",name:"Pet Manager",description:"Tableau de bord animalier : santé, activités, repas et suivi."});
