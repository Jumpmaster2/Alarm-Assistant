// Integrated alarm page. No dashboard or third-party cards required.
const TEXT = {
  de: {back:'Zurück / Menü', title:'Alarmseite', triggered:'Alarm seit', none:'Kein Alarm', armed:'Scharf', disarmed:'Unscharf', arming:'Ausgangsverzögerung läuft', pending:'Eingangsverzögerung läuft', offline:'Verbindung verloren', loading:'Wird geladen …', privacy:'Privatsphäre aktiv', missing:'Kamera nicht verfügbar', call:'anrufen', police:'Ansage: Polizei ist informiert', falseAlarm:'Fehlalarm', confirm:'Alarm beenden und Lichter, Rollos und Lautstärke zurücksetzen?', yes:'Ja', cancel:'Abbrechen', question:'Alarmanlage wieder einschalten?', arm:'Ja, scharf schalten', keep:'Nein, aus lassen', code:'Code zum Scharfschalten', restoring:'Wird zurückgesetzt', closed:'Kein offener Alarm: Ansage und Fehlalarm sind gesperrt.', running:'Ansage läuft …', failed:'Ansage fehlgeschlagen', done:'Ansage fertig', busy:'Wird ausgeführt …', error:'Fehler', unavailable:'Entität nicht verfügbar'},
  en: {back:'Back / menu', title:'Alarm page', triggered:'Alarm triggered since', none:'No alarm', armed:'Armed', disarmed:'Disarmed', arming:'Exit delay running', pending:'Entry delay running', offline:'Connection lost', loading:'Loading …', privacy:'Privacy enabled', missing:'Camera unavailable', call:'call', police:'Announcement: police have been informed', falseAlarm:'False alarm', confirm:'End the alarm and restore lights, covers and volume?', yes:'Yes', cancel:'Cancel', question:'Arm the alarm again?', arm:'Yes, arm away', keep:'No, leave disarmed', code:'Arming code', restoring:'Restoring settings', closed:'No open alarm: announcement and false alarm are disabled.', running:'Announcement running …', failed:'Announcement failed', done:'Announcement finished', busy:'Working …', error:'Error', unavailable:'Entity unavailable'}
};
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const available = state => state && !['unknown','unavailable'].includes(state.state);

export class AlarmAssistantAlarm extends HTMLElement {
  constructor() {
    super(); this.attachShadow({mode:'open'}); this._cards = new Map(); this._pending = false;
    this.shadowRoot.innerHTML = `<style>
      :host{display:block;color:var(--primary-text-color);background:var(--primary-background-color);min-height:100vh;font:16px sans-serif}*{box-sizing:border-box}main{max-width:1200px;margin:auto;padding:8px}header{margin-bottom:8px}.top{display:flex;align-items:center;gap:8px}.back{display:grid;place-items:center;width:48px;height:48px;font-size:32px;color:inherit;text-decoration:none}h1{font-size:20px;margin:0}#status{padding:8px;border-radius:8px;background:var(--secondary-background-color,var(--card-background-color));color:var(--primary-text-color,#222)}#status.triggered{background:#b71c1c;color:white}#cause{font-size:13px;margin:2px 0 0}#status:not(.triggered) #cause{color:var(--secondary-text-color,#555)}#connection:empty,#error:empty,#notice:empty{display:none}#connection,#error,#notice{margin:4px 0;font-size:13px}button,.call{font:inherit;display:flex;align-items:center;justify-content:center;gap:8px;width:100%;min-height:48px;padding:8px;border:1px solid var(--divider-color,#777);border-radius:8px;background:var(--card-background-color,#fff);color:var(--primary-text-color,#222);text-decoration:none;cursor:pointer}button:disabled{opacity:.5;cursor:default}.camera{margin-bottom:8px;min-width:0}.camera h2{font-size:16px;margin:4px 0}.image{aspect-ratio:16/9;overflow:hidden;border-radius:10px;background:#333}.image>*,.placeholder{width:100%;height:100%}.placeholder{display:grid;place-items:center;color:white}.presets{display:flex;gap:6px;margin-top:6px}.presets button{flex:1;min-width:0;display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.presets .active{background:var(--primary-color,#1565c0);color:var(--text-primary-color,#fff);border-color:transparent}.presets ha-icon{display:none}section{min-width:0}#actions{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}#actions>*{grid-column:1/-1}.call{background:#1565c0;color:white;border:0;font-weight:bold;min-height:64px}.call:not(:only-of-type){grid-column:auto}button[data-action=police_announce]{border:2px solid #a34a00;color:var(--primary-text-color,#222);background:var(--card-background-color,#fff)}button[data-action=confirm],button[data-action=false_alarm],button[data-action=arm]{background:#2e7d32;color:white;border:0;font-weight:bold}.false{margin-top:8px}.question{padding:12px;border:2px solid #a34a00;border-radius:10px}.question h2{font-size:18px;margin:0 0 8px}.question button+button{margin-top:8px}input{width:100%;padding:10px;margin:8px 0;background:var(--primary-background-color);color:var(--primary-text-color);border:1px solid var(--divider-color)}[hidden]{display:none!important}.error{color:var(--error-color,#b71c1c)}ha-icon{flex-shrink:0}@media(min-width:900px){.grid{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr);gap:24px}}
    </style><main><header><div class="top"><a class="back" href="/alarm-assistant">‹</a><strong></strong></div><div id="status"><h1></h1><p id="cause"></p></div><p id="connection" role="status"></p></header><div class="grid"><div id="cameras"></div><section><p id="notice" role="status"></p><p id="error" class="error" role="alert"></p><div id="actions"></div></section></div></main>`;
    this.shadowRoot.addEventListener('click', event => {
      const back = event.target.closest('.back');
      if (back) { event.preventDefault(); history.pushState(null, '', back.getAttribute('href')); window.dispatchEvent(new Event('location-changed')); return; }
      const button = event.target.closest('button[data-action]');
      if (button && !button.disabled) this._action(button.dataset.action, button.dataset.camera, button.dataset.option);
    });
  }
  set hass(value) {
    const reconnect = this._hass?.connected === false && value.connected !== false;
    this._hass = value;
    if (this.isConnected && (!this._data || reconnect) && !this._loading) this._load();
    this._render();
  }
  get hass() { return this._hass; }
  connectedCallback() {
    for (const name of ["panel", "narrow", "route", "hass"]) {
      if (Object.prototype.hasOwnProperty.call(this, name)) {
        const value = this[name];
        delete this[name];
        this[name] = value;
      }
    }
    if (this._hass && !this._loading) { this._load(); this._render(); }
  }
  disconnectedCallback() {
    this._generation = (this._generation || 0) + 1;
    this._cards.clear(); this.shadowRoot.querySelector('#cameras').replaceChildren();
    this.shadowRoot.querySelector('#actions').replaceChildren();
    this._data = null; this._actionsHTML = null; this._confirm = false; this._error = ''; this._policeDone = false; // Removing HA cards disconnects their stream subscriptions.
  }
  async _load() {
    this._loading = true;
    const generation = this._generation || 0;
    try { const data = await this._hass.callWS({type:'alarm_assistant/alarm_page'});
      if (this.isConnected && generation === (this._generation || 0)) { this._cards.clear(); this.shadowRoot.querySelector('#cameras').replaceChildren(); this._data = data; this._error = ''; }
    } catch (error) { this._error = error.message || String(error); }
    finally { this._loading = false; if (this.isConnected) this._render(); }
  }
  _state(key) { return this._hass?.states[this._data?.entities[key]]; }
  _button(action, text, icon, disabled = false, extra = '') {
    return `<button data-action="${action}" ${disabled ? 'disabled' : ''} ${extra}><ha-icon icon="mdi:${icon}"></ha-icon>${esc(text)}</button>`;
  }
  _render() {
    if (!this.isConnected || !this._hass) return;
    const t = this._t = TEXT[this._data?.language || (this._hass.language?.startsWith('de') ? 'de' : 'en')] || TEXT.en;
    const root = this.shadowRoot;
    root.querySelector('.back').setAttribute('aria-label', t.back);
    root.querySelector('.top strong').textContent = t.title;
    const panel = this._state('panel'), open = this._state('alarm_open');
    const attrs = open?.attributes || {}, state = panel?.state;
    const triggered = state === 'triggered';
    let since = '';
    if (attrs.triggered_at) { const date = new Date(attrs.triggered_at); if (!Number.isNaN(date.getTime())) since = date.toLocaleTimeString(this._data?.language, {hour:'2-digit',minute:'2-digit'}); }
    const heading = root.querySelector('h1'); root.querySelector('#status').className = triggered ? 'triggered' : '';
    heading.textContent = triggered ? `${t.triggered} ${since}` : state === 'arming' ? t.arming : state === 'pending' ? t.pending : `${t.none} · ${state === 'armed_away' ? t.armed : t.disarmed}`;
    const cause = attrs.cause || (triggered ? panel?.attributes.cause : '') || '';
    root.querySelector('#cause').textContent = triggered ? cause : (open?.state === 'off' && (since || cause) ? `${this._data?.language === 'de' ? 'Letzter Alarm' : 'Last alarm'}: ${[since,cause].filter(Boolean).join(', ')}` : '');
    const offline = this._hass.connected === false;
    root.querySelector('#connection').textContent = offline ? t.offline : !this._data ? t.loading : '';
    root.querySelector('#error').textContent = this._error ? `${t.error}: ${this._error}` : attrs.police_failed ? t.failed : '';
    if (!this._data) return;
    if (this._wasPolice && !attrs.police_running && !attrs.restoring) this._policeDone = true;
    this._wasPolice = !!attrs.police_running;
    const question = this._state('false_alarm_question')?.state === 'on';
    root.querySelector('#notice').textContent = question ? '' : attrs.restoring ? t.restoring : attrs.police_running ? t.running : this._pending ? t.busy : this._policeDone ? t.done : open?.state !== 'on' ? t.closed : '';
    const disabled = this._pending || offline || attrs.restoring;
    let html;
    if (question) {
      html = `<div class="question"><h2>${esc(t.question)}</h2>${this._data.code_arm_required ? `<label>${esc(t.code)}<input id="code" type="password" inputmode="numeric" autocomplete="off"></label>` : ''}${this._button('arm',t.arm,'shield-check',disabled)}${this._button('keep_disarmed',t.keep,'shield-off',disabled)}</div>`;
    } else {
      html = this._data.police_numbers.map(n => `<a class="call" href="tel:${esc(n.number.replace(/[^+0-9]/g,''))}"><ha-icon icon="mdi:phone"></ha-icon>${esc(this._data.language === 'de' ? `${n.name} ${t.call}` : `${t.call} ${n.name}`)}</a>`).join('');
      const locked = disabled || open?.state !== 'on';
      if (this._data.entities.police_announce) html += this._button('police_announce',attrs.police_running ? t.running : t.police,'bullhorn',locked || attrs.police_running || !this._state('police_announce') || this._state('police_announce').state === 'unavailable');
      html += `<div class="false">${this._confirm ? `<p>${esc(t.confirm)}</p>${this._button('false_alarm',t.yes,'check',locked)}${this._button('cancel',t.cancel,'close',disabled)}` : this._button('confirm',t.falseAlarm,'alarm-light-off',locked)}</div>`;
    }
    const actions = root.querySelector('#actions');
    // Preserve code entry and focus across unrelated HA state updates.
    if (this._actionsHTML !== html) { const code = root.querySelector('#code')?.value; actions.innerHTML = html; this._actionsHTML = html; if (code && root.querySelector('#code')) root.querySelector('#code').value = code; }
    this._cameras(disabled);
  }
  _cameras(disabled) {
    const container = this.shadowRoot.querySelector('#cameras');
    for (const [index, camera] of this._data.cameras.entries()) {
      if (!camera.camera) continue;
      let slot = this._cards.get(index);
      if (!slot) {
        const node = document.createElement('article'); node.className = 'camera';
        node.innerHTML = '<h2></h2><div class="image"></div><div class="presets"></div>';
        node.querySelector('h2').textContent = camera.name;
        node.querySelector('h2').hidden = this._data.cameras.filter(c => c.camera).length < 2;
        container.append(node); slot = {node}; this._cards.set(index,slot);
      }
      const state = this._hass.states[camera.camera], privacy = this._hass.states[camera.privacy_switch];
      const reason = privacy?.state === 'on' ? this._t.privacy : !available(state) ? this._t.missing : null;
      const image = slot.node.querySelector('.image');
      if (reason) { if (slot.reason !== reason) { image.innerHTML = `<div class="placeholder">${esc(reason)}</div>`; slot.card = null; } slot.reason = reason; }
      else {
        slot.reason = null;
        if (slot.card) slot.card.hass = this._hass;
        else if (!slot.loading) this._createCard(slot, camera);
      }
      const select = this._hass.states[camera.ptz_select];
      const presets = camera.ptz_page_presets?.length ? camera.ptz_page_presets : select?.attributes.options || [];
      // Many cameras never report the preset (state unknown): then mark the last one chosen here.
      const current = available(select) ? select.state : slot.preset;
      const buttons = presets.map(option => this._button('preset', option, 'camera-control', disabled || !select || select.state === 'unavailable' || !select.attributes.options?.includes(option), `data-camera="${index}" data-option="${esc(option)}" class="${current === option ? 'active' : ''}" aria-pressed="${current === option}"`)).join('');
      const target = slot.node.querySelector('.presets'); if (slot.presetsHTML !== buttons) { target.innerHTML = buttons; slot.presetsHTML = buttons; }
    }
  }
  async _createCard(slot, camera) {
    slot.loading = true;
    try {
      const helpers = await window.loadCardHelpers();
      if (!this.isConnected || ![...this._cards.values()].includes(slot) || slot.reason) return;
      const card = helpers.createCardElement({type:'picture-entity',entity:camera.camera,camera_view:'live',show_name:false,show_state:false});
      card.hass = this._hass; slot.card = card; slot.node.querySelector('.image').replaceChildren(card);
    } catch (error) { if (this.isConnected) { slot.node.querySelector('.image').textContent = `${this._t.error}: ${error.message || error}`; } }
    finally { slot.loading = false; }
  }
  async _action(action, index, option) {
    if (this._pending || this._hass.connected === false) return;
    if (action === 'confirm' || action === 'cancel') { this._confirm = action === 'confirm'; this._render(); return; }
    if (Date.now() - (this._lastActionAt || 0) < 600) return;
    this._lastActionAt = Date.now();
    const code = this.shadowRoot.querySelector('#code')?.value;
    this._pending = true; this._error = ''; this._render();
    try {
      let domain = 'button', service = 'press', data = {entity_id:this._data.entities[action]};
      if (action === 'arm') { domain = 'alarm_control_panel'; service = 'alarm_arm_away'; data = {entity_id:this._data.entities.panel, ...(code ? {code} : {})}; }
      if (action === 'preset') { domain = 'select'; service = 'select_option'; data = {entity_id:this._data.cameras[Number(index)].ptz_select,option}; }
      if (!this._hass.states[data.entity_id] || this._hass.states[data.entity_id].state === 'unavailable') throw new Error(this._t.unavailable);
      await this._hass.callService(domain, service, data);
      if (action === 'preset') { const slot = this._cards.get(Number(index)); if (slot) slot.preset = option; }
      if (action === 'false_alarm') this._confirm = false;
      if (action === 'arm') { const field = this.shadowRoot.querySelector('#code'); if (field) field.value = ''; }
    } catch (error) { this._error = error.message || String(error); }
    finally { this._pending = false; this._render(); }
  }
}
if (!customElements.get('alarm-assistant-alarm')) customElements.define('alarm-assistant-alarm', AlarmAssistantAlarm);
