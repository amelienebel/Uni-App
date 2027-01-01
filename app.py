"""BWL-Lernplattform LMU – Haupteinstieg.

Start:  streamlit run app.py
"""

from __future__ import annotations

import hashlib
import hmac

import streamlit as st

st.set_page_config(page_title="Amelies Lern-App", page_icon=":material/school:", layout="wide",
                   initial_sidebar_state="auto")

from utils import ai, cloud_sync, storage  # noqa: E402  (set_page_config muss zuerst kommen)
from utils.config import WEEKDAYS, get_module, get_secret, load_config, module_ids, module_label  # noqa: E402
from views import (bulk_upload, cards_center, check_center, dashboard, exam_plan_view, module_view,  # noqa: E402
                   notes_view, quiz_center, session_ui, settings_view, time_view, today_view, training_center)
from utils import mastery, migration, planner  # noqa: E402
from views.common import NAV_PAGES, PAGES, back_button, goto, micon, open_unit, pause_controls, track_history  # noqa: E402
from utils import timelog, upload_debug  # noqa: E402
from datetime import datetime  # noqa: E402

upload_debug.install()



def require_login() -> None:
    """Passwortschutz, sobald APP_PASSWORD gesetzt ist (wichtig, wenn die App online erreichbar ist).

    „Angemeldet bleiben“ hängt einen Zugangsschlüssel an die Adresse. Wird die Seite danach als
    App-Symbol auf dem Home-Bildschirm/im Dock abgelegt, entfällt die Passworteingabe.
    """
    password = get_secret("APP_PASSWORD")
    if not password:
        return
    token = hmac.new(password.encode(), b"bwl-lernplattform", hashlib.sha256).hexdigest()[:32]
    url_token = st.query_params.get("zugang", "")
    if st.session_state.get("auth_ok") or hmac.compare_digest(url_token.encode(), token.encode()):
        st.session_state["auth_ok"] = True
        return
    st.title("Amelies Lern-App")
    with st.form("login"):
        entered = st.text_input("Passwort", type="password")
        remember = st.checkbox("Auf diesem Gerät angemeldet bleiben", value=True)
        submitted = st.form_submit_button("Anmelden", type="primary")
    if submitted:
        if hmac.compare_digest(entered.encode(), password.encode()):
            st.session_state["auth_ok"] = True
            if remember:
                st.query_params["zugang"] = token
            st.rerun()
        st.error("Falsches Passwort.")
    st.stop()


require_login()
storage.ensure_dirs()
if cloud_sync.is_configured():
    with st.spinner("Lade deine Daten aus dem Cloud-Speicher …"):
        cloud_sync.ensure_started(storage.DATA_DIR)
cfg = load_config()
ids = module_ids(cfg)
if planner.LEARNING_V2 and not st.session_state.get("_migrated"):
    for _err in migration.ensure_all(cfg):  # einmalig: Backup + Karten archivieren (ohne Datenverlust)
        st.error(_err)
    for _err in migration.ensure_umbau(cfg):  # einmalig: Backup + Notizen je Modul zusammenführen
        st.error(_err)
    st.session_state["_migrated"] = True
# Nach einem Neuladen (z. B. nach längerer Pause) wieder auf derselben Seite landen: Seite/Modul/Einheit in der Adresse
if st.session_state.get("nav") not in NAV_PAGES:
    st.session_state["nav"] = PAGES.get(st.query_params.get("seite", ""), PAGES["today"])
    if st.query_params.get("einheit") and st.query_params.get("modul") in ids:
        st.session_state[f"unit_{st.query_params['modul']}"] = st.query_params["einheit"]
if st.session_state.get("nav_module") not in ids:
    st.session_state["nav_module"] = st.query_params.get("modul") if st.query_params.get("modul") in ids else ids[0]
track_history()
_page_key = next(k for k, v in PAGES.items() if v == st.session_state["nav"])
_where = {"seite": _page_key}
if _page_key == "module":
    _where["modul"] = st.session_state["nav_module"]
    if _unit := st.session_state.get(f"unit_{_where['modul']}"):
        _where["einheit"] = _unit
for _k in ("seite", "modul", "einheit"):
    if st.query_params.get(_k) != _where.get(_k):
        if _k in _where:
            st.query_params[_k] = _where[_k]
        else:
            st.query_params.pop(_k, None)

# Verbindung nach Pause automatisch wiederherstellen: Zeigt Streamlit länger „Verbindung verloren“ (Handy/Tab lag im
# Hintergrund, Server hat geschlafen), lädt die Seite selbst neu – Anmeldung und Seite bleiben über die Adresse erhalten.
with st.container(key="watchdog"):
    st.html("""<script>
(function () {
  document.cookie = "lernapp_mobile=" + (window.innerWidth < 700 ? "1" : "0") + "; path=/; max-age=31536000; SameSite=Lax";
  if (window.__lernAppWatchdog) return;
  window.__lernAppWatchdog = true;
  var lostSince = null, hiddenAt = null;
  function lost() { return !!document.querySelector('[data-testid="stConnectionStatus"]'); }
  function reload() {
    var last = Number(sessionStorage.getItem("lernAppReload") || 0);
    if (!navigator.onLine || Date.now() - last < 20000) return;
    // nur neu laden, wenn der Server erreichbar ist (sonst bliebe eine Fehlerseite stehen)
    fetch(new URL("_stcore/health", window.location.href), { cache: "no-store" }).then(function (r) {
      if (!r.ok || !lost()) return;
      sessionStorage.setItem("lernAppReload", String(Date.now()));
      window.location.reload();
    }).catch(function () {});
  }
  setInterval(function () {
    if (document.hidden) return;
    if (lost()) { lostSince = lostSince || Date.now(); if (Date.now() - lostSince > 5000) reload(); }
    else lostSince = null;
  }, 1500);
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) { hiddenAt = Date.now(); return; }
    if (hiddenAt && Date.now() - hiddenAt > 20 * 60 * 1000) setTimeout(function () { if (lost()) reload(); }, 2500);
  });
  window.addEventListener("online", function () { setTimeout(function () { if (lost()) reload(); }, 2500); });
})();
</script>""", unsafe_allow_javascript=True)
page = st.session_state["nav"]
module_id = st.session_state["nav_module"]
# Ablenkungsfreier Lernmodus: aktive Karten- oder Quiz-Session blendet Seitenleiste und Kopfzeile aus
if planner.LEARNING_V2:
    focus = page in (PAGES["cards"], PAGES["quiz"]) and session_ui.active() is not None
else:
    focus = (page == PAGES["cards"] and cards_center.session_active()) or \
        (page == PAGES["quiz"] and quiz_center.session_active())

st.markdown("""
<style>
  div[data-testid="stMetricValue"] { font-size: 1.6rem; }
  .small-muted { color: #888; font-size: 0.85rem; }
  /* Modul-Unterpunkte in der Seitenleiste: eingerückt, linksbündig */
  [class*="st-key-navmod_"] button { justify-content: flex-start; padding-left: 1.6rem; min-height: 2rem; }
  [data-testid="stSidebar"] h1 { font-size: 1.35rem; }
  [class*="st-key-navpage_"] button { justify-content: flex-start; min-height: 2.1rem; padding-left: 0.6rem; }
  [class*="st-key-navpage_"] button div { justify-content: flex-start; text-align: left; }
  [class*="st-key-navpage_"] { margin-bottom: -0.55rem; }
  [class*="st-key-navmod_"] { margin-bottom: -0.55rem; }
  [class*="st-key-navmod_"] button div, [class*="st-key-row_"] button div { justify-content: flex-start;
    text-align: left; }
  [class*="st-key-row_"] button { justify-content: flex-start; text-align: left; }
  [class*="st-key-row_"] { margin-bottom: -0.6rem; }
  [class*="st-key-row_"]:has([class*="st-key-steps_"]) { margin-bottom: 0.3rem; }
  [class*="st-key-row_"] [class*="st-key-steps_"] { margin-top: -0.3rem; padding-left: 2rem; }
  /* Schritte je Vorlesung als anklickbare Pillen */
  [class*="st-key-stp_"] button { border-radius: 999px; min-height: 1.7rem !important; padding: 0.05rem 0.65rem;
    font-size: 0.8rem; font-weight: 600; }
  [class*="st-key-stp_"] button p { font-size: 0.8rem; }
  [class*="st-key-stp_done_"] button { background: rgba(46, 157, 91, 0.14); color: #2e9d5b;
    border: 1px solid rgba(46, 157, 91, 0.45); }
  [class*="st-key-stp_open_"] button { background: transparent; border: 1.5px dashed rgba(128, 128, 128, 0.55); }
  [class*="st-key-stp_overdue_"] button { background: rgba(214, 69, 93, 0.10); color: #d6455d;
    border: 1px solid rgba(214, 69, 93, 0.55); }
  [class*="st-key-stp_na_"] button { opacity: 0.4; text-decoration: line-through; }
  [class*="st-key-stp_optional_"] button, [class*="st-key-stp_parked_"] button { background: transparent; opacity: 0.6;
    border: 1.5px dotted rgba(128, 128, 128, 0.55); }
  [class*="st-key-stp_"] button:hover:not(:disabled) { filter: brightness(0.95); border-style: solid; }
  [class*="st-key-nextbox_"] { background: rgba(28, 131, 225, 0.09); border-color: rgba(28, 131, 225, 0.35) !important; }
  [class*="st-key-nextbox_"] h4 { padding: 0.2rem 0 0 0; }
  [class*="st-key-hintbox_"] { background: rgba(217, 130, 43, 0.08); border-color: rgba(217, 130, 43, 0.55) !important; }
  /* Abhak-Knöpfe (erledigt / offen) */
  [class*="st-key-doneon_"] button, [class*="st-key-doneoff_"] button { border-radius: 999px; min-height: 2.2rem;
    justify-content: center; font-weight: 600; transition: all 0.15s ease; }
  [class*="st-key-doneon_"] button div, [class*="st-key-doneoff_"] button div { justify-content: center; }
  [class*="st-key-doneon_"] button { background: rgba(46, 160, 92, 0.16); border: 1px solid rgba(46, 160, 92, 0.6);
    color: #2e9d5b; }
  [class*="st-key-doneon_"] button span { color: #2e9d5b; }
  [class*="st-key-doneon_"] button:hover { background: rgba(46, 160, 92, 0.26); border-color: #2e9d5b; color: #2e9d5b; }
  [class*="st-key-doneoff_"] button { background: transparent; border: 1.5px dashed rgba(128, 128, 128, 0.55);
    color: inherit; opacity: 0.85; }
  [class*="st-key-doneoff_"] button:hover { border-style: solid; border-color: #2e9d5b; color: #2e9d5b; opacity: 1; }
  /* Antwortmöglichkeiten (Checks, Training, Quiz): jede Option als große, antippbare Karte statt kleinem Kästchen */
  [class*="st-key-ansopts_"] { counter-reset: ansopt; gap: 0.5rem; }
  [class*="st-key-ansopts_"] [data-testid="stRadioGroup"] { gap: 0.5rem; width: 100%; counter-reset: ansopt; }
  [class*="st-key-ansopts_"] [data-testid="stRadioGroup"] > div { width: 100%; }
  [class*="st-key-ansopts_"] [data-testid="stElementContainer"], [class*="st-key-ansopts_"] [data-testid="stRadio"],
  [class*="st-key-ansopts_"] [data-testid="stCheckbox"] { width: 100% !important; max-width: 100% !important; }
  [class*="st-key-ansopts_"] label[data-testid="stRadioOption"], [class*="st-key-ansopts_"] [data-testid="stCheckbox"] > label {
    counter-increment: ansopt; display: flex; align-items: center; gap: 0.75rem; width: 100%; box-sizing: border-box;
    margin: 0; padding: 0.75rem 1rem; border: 1.5px solid rgba(128, 128, 128, 0.32); border-radius: 0.9rem;
    background: rgba(128, 128, 128, 0.04); cursor: pointer; transition: all 0.15s ease; }
  [class*="st-key-ansopts_"] label[data-testid="stRadioOption"] > div { gap: 0; width: 100%; }
  [class*="st-key-ansopts_"] label[data-testid="stRadioOption"] > div > div:first-child,
  [class*="st-key-ansopts_"] [data-testid="stCheckbox"] > label > div:not([data-testid]) { display: none !important; }
  [class*="st-key-ansopts_L_"] label[data-testid="stRadioOption"]::before,
  [class*="st-key-ansopts_L_"] [data-testid="stCheckbox"] > label::before {
    content: counter(ansopt, upper-alpha); flex: 0 0 auto; display: inline-flex; align-items: center;
    justify-content: center; width: 1.9rem; height: 1.9rem; border-radius: 50%; font-weight: 700; font-size: 0.9rem;
    border: 1.5px solid rgba(128, 128, 128, 0.45); color: inherit; transition: all 0.15s ease; }
  [class*="st-key-ansopts_"] [data-testid="stCheckbox"] > label::before { border-radius: 0.45rem; }
  [class*="st-key-ansopts_"] label[data-testid="stRadioOption"] p, [class*="st-key-ansopts_"] [data-testid="stCheckbox"] p {
    margin: 0; font-size: 1rem; line-height: 1.45; }
  [class*="st-key-ansopts_"] [data-testid="stCheckbox"] [data-testid="stWidgetLabel"] { width: 100%; }
  [class*="st-key-ansopts_"] label[data-testid="stRadioOption"]:hover, [class*="st-key-ansopts_"] [data-testid="stCheckbox"] > label:hover {
    border-color: var(--optc, #3B6FD8); background: color-mix(in srgb, var(--optc, #3B6FD8) 6%, transparent); }
  [class*="st-key-ansopts_"] label[data-testid="stRadioOption"]:has(input:checked),
  [class*="st-key-ansopts_"] [data-testid="stCheckbox"] > label:has(input:checked) {
    border: 2px solid var(--optc, #3B6FD8); background: color-mix(in srgb, var(--optc, #3B6FD8) 13%, transparent); }
  [class*="st-key-ansopts_L_"] label[data-testid="stRadioOption"]:has(input:checked)::before,
  [class*="st-key-ansopts_L_"] [data-testid="stCheckbox"] > label:has(input:checked)::before {
    background: var(--optc, #3B6FD8); border-color: var(--optc, #3B6FD8); color: #fff; }
  [class*="st-key-ansopts_"] label:has(input:disabled) { cursor: default; opacity: 0.85; }
  [class*="st-key-ansopts_"] label:has(input:disabled):hover:not(:has(input:checked)) {
    border-color: rgba(128, 128, 128, 0.32); background: rgba(128, 128, 128, 0.04); }
  /* To-dos abhaken (Heute, Wochenübersicht): runder Kreis statt kleinem Kästchen, erledigt grün mit Haken */
  [class*="st-key-tdrow_"] [data-testid="stCheckbox"] > label > div:not([data-testid]) {
    width: 1.5rem !important; height: 1.5rem !important; min-width: 1.5rem; border-radius: 50% !important;
    border: 2px solid rgba(128, 128, 128, 0.55) !important; background: transparent !important;
    background-image: none !important; transition: all 0.15s ease; box-shadow: none !important; }
  [class*="st-key-tdrow_"] [data-testid="stCheckbox"] > label:hover > div:not([data-testid]) {
    border-color: #2e9d5b !important; background: rgba(46, 157, 91, 0.12) !important; }
  [class*="st-key-tdrow_"] [data-testid="stCheckbox"] > label:has(input:checked) > div:not([data-testid]) {
    border-color: #2e9d5b !important; background: #2e9d5b url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath fill='none' stroke='white' stroke-width='3.2' stroke-linecap='round' stroke-linejoin='round' d='M5 12.5l4.5 4.5L19 7.5'/%3E%3C/svg%3E") center / 75% no-repeat !important; }
  [class*="st-key-tdrow_"] [data-testid="stCheckbox"] > label > div:not([data-testid]) > * { display: none; }
  /* Allgemeines Design: ruhiger Kopf, Kacheln, Pillen-Reiter, weiche Übergänge */
  [data-testid="stAppDeployButton"], .st-key-watchdog { display: none; }
  .block-container { padding-top: 3rem; padding-bottom: 4rem; }
  .st-key-nav_back_btn button { min-height: 1.9rem; padding: 0.1rem 0.85rem; border-radius: 999px; font-size: 0.85rem; }
  .st-key-nav_back_btn { margin-bottom: -0.4rem; }
  [data-testid="stMetric"] { background: rgba(127, 127, 127, 0.06); border: 1px solid rgba(127, 127, 127, 0.16);
    border-radius: 0.8rem; padding: 0.7rem 1rem; }
  [data-testid="stTab"] { border-radius: 999px; padding: 0.25rem 0.85rem !important; margin-bottom: 0.3rem; }
  [data-testid="stTab"][aria-selected="true"] { background: rgba(91, 127, 204, 0.12); }
  [data-testid="stTab"]:hover { background: rgba(127, 127, 127, 0.08); }
  div[data-baseweb="tab-highlight"] { display: none; }
  div[data-baseweb="tab-list"] { gap: 0.25rem; }
  [data-testid="stExpander"] details { border-radius: 0.7rem; }
  [data-testid="stExpander"] summary:hover { background: rgba(127, 127, 127, 0.05); }
  .stButton button, .stFormSubmitButton button { transition: transform 0.08s ease, box-shadow 0.15s ease,
    background 0.15s ease; }
  .stButton button:active, .stFormSubmitButton button:active { transform: scale(0.98); }
  button[kind="primary"], button[kind="primaryFormSubmit"] { box-shadow: 0 1px 3px rgba(30, 60, 140, 0.22); }
  [class*="st-key-navpage_"] button, [class*="st-key-navmod_"] button { border-radius: 0.6rem; }
  [class*="st-key-fbbox_"] { background: rgba(91, 127, 204, 0.06); border-color: rgba(91, 127, 204, 0.4) !important; }
  [data-testid="stAlert"] { border-radius: 0.7rem; }
  /* Neues Lernsystem: Schritte je Vorlesung, Wissensstand, Folienraster, Selbstbewertung */
  .step-row { display: flex; flex-wrap: wrap; gap: 0.35rem; margin: 0.25rem 0 0.4rem 0; }
  .step-pill { display: inline-flex; align-items: center; gap: 0.25rem; padding: 0.12rem 0.6rem 0.12rem 0.45rem;
    border-radius: 999px; font-size: 0.8rem; font-weight: 600; border: 1px solid transparent; }
  .step-pill .material-symbols-rounded { font-family: "Material Symbols Rounded"; font-size: 1rem; font-weight: 400;
    line-height: 1; }
  .step-done { background: rgba(46, 157, 91, 0.14); color: #2e9d5b; border-color: rgba(46, 157, 91, 0.45); }
  .step-open { border: 1.5px dashed rgba(128, 128, 128, 0.55); opacity: 0.85; }
  .step-late { background: rgba(214, 69, 93, 0.10); color: #d6455d; border-color: rgba(214, 69, 93, 0.55); }
  .step-na { opacity: 0.4; text-decoration: line-through; border: 1px solid rgba(128, 128, 128, 0.3); }
  .step-optional { opacity: 0.6; border: 1.5px dotted rgba(128, 128, 128, 0.55); }
  .mt-chips { display: flex; flex-wrap: wrap; gap: 0.3rem; margin: 0.2rem 0 0.5rem 0; }
  .mt-chip { border: 1px solid; border-radius: 999px; padding: 0.08rem 0.55rem; font-size: 0.8rem; }
  .mt-nb { display: inline-block; margin-left: 0.35rem; padding: 0 0.45rem; border-radius: 999px; background: #9AA3AF33;
           color: #6B7280; font-size: 0.72rem; vertical-align: 0.05em; }
  .mt-chip .mt-ex { font-family: "Material Symbols Rounded"; font-size: 0.85rem; vertical-align: -0.15em;
    margin-right: 0.2rem; color: #E08A1E; }
  .mt-dot { display: inline-block; width: 0.6rem; height: 0.6rem; border-radius: 50%; margin-right: 0.45rem; }
  .mt-legend { display: flex; flex-wrap: wrap; gap: 0.8rem; font-size: 0.78rem; opacity: 0.8; margin-bottom: 0.6rem; }
  .mt-legend i { display: inline-block; width: 0.6rem; height: 0.6rem; border-radius: 50%; margin-right: 0.3rem; }
  .status-bar { display: flex; height: 0.7rem; border-radius: 999px; overflow: hidden; margin: 0.3rem 0;
    background: rgba(127, 127, 127, 0.12); }
  .status-bar i { display: block; height: 100%; }
  [class*="st-key-slide_"] { position: relative; }
  [class*="st-key-slide_"] .stElementContainer:has(.stButton) { position: absolute; inset: 0; z-index: 2;
    margin: 0 !important; }
  [class*="st-key-slide_"] .stButton, [class*="st-key-slide_"] .stButton button { width: 100%; height: 100%; }
  [class*="st-key-slide_"] .stButton button { opacity: 0; cursor: pointer; }
  [class*="st-key-slide_"] img { border-radius: 0.4rem; border: 1px solid rgba(127, 127, 127, 0.25);
    transition: opacity 0.15s ease, filter 0.15s ease; }
  [class*="st-key-slide_off_"] img { opacity: 0.25; filter: grayscale(1); }
  [class*="st-key-slide_scope_"] img { opacity: 0.45; }
  [class*="st-key-slide_on_"]:hover img { box-shadow: 0 0 0 2px rgba(91, 127, 204, 0.6); }
  [class*="st-key-sg_schwer_"] button { background: #D6455D; border-color: #D6455D; color: #fff; }
  [class*="st-key-sg_mittel_"] button { background: #E08A1E; border-color: #E08A1E; color: #fff; }
  [class*="st-key-sg_einfach_"] button { background: #2E9D5B; border-color: #2E9D5B; color: #fff; }
  [class*="st-key-sg_"] button { min-height: 3rem; font-weight: 700; }
  [class*="st-key-sg_"] button:hover { filter: brightness(1.08); color: #fff; }
  [class*="st-key-sg_"] button p { color: #fff; }
  [class*="st-key-sg_"][class*="_dim"] button { opacity: 0.35; }
  [class*="st-key-explain_"] { background: rgba(91, 127, 204, 0.06); }
  [class*="st-key-explain_"] p { margin-bottom: 0.6rem; line-height: 1.55; }
  /* Priorität 1–3 je Aufgabe und Kategorien je Tag */
  [class*="st-key-prio_"] button { min-height: 1.8rem !important; min-width: 1.8rem; padding: 0 0.45rem;
    border-radius: 999px; font-weight: 700; }
  [class*="st-key-prio_0_"] button { border: 1.5px dashed rgba(128, 128, 128, 0.45); background: transparent;
    opacity: 0.6; }
  [class*="st-key-prio_1_"] button { background: #D6455D; border-color: #D6455D; color: #fff; }
  [class*="st-key-prio_2_"] button { background: #E08A1E; border-color: #E08A1E; color: #fff; }
  [class*="st-key-prio_3_"] button { background: #5B7FCC; border-color: #5B7FCC; color: #fff; }
  [class*="st-key-prio_"] button p { color: inherit; font-weight: 700; }
  .grp-head { height: 0.35rem; }
  /* Lern-Timer je Aufgabe */
  [class*="st-key-tmr_off_"] button, [class*="st-key-tmr_on_"] button { min-height: 1.8rem !important;
    min-width: 1.8rem; padding: 0 0.45rem; border-radius: 999px; }
  [class*="st-key-tmr_off_"] button { border: 1.5px dashed rgba(128, 128, 128, 0.45); background: transparent;
    opacity: 0.6; }
  [class*="st-key-tmr_on_"] button { background: #2E9D5B; border-color: #2E9D5B; color: #fff; }
  [class*="st-key-tmr_on_"] button [data-testid="stIconMaterial"] { color: #fff !important; }
  [class*="st-key-prioset_1_"] button[kind="primary"] { background: #D6455D; border-color: #D6455D; }
  [class*="st-key-prioset_2_"] button[kind="primary"] { background: #E08A1E; border-color: #E08A1E; }
  [class*="st-key-prioset_3_"] button[kind="primary"] { background: #5B7FCC; border-color: #5B7FCC; }
  .st-key-tmr_side { background: rgba(46, 157, 91, 0.1); border-radius: 0.6rem; padding: 0.3rem 0.6rem; }
  .st-key-tmr_side p { margin: 0; font-size: 0.9rem; }
  /* Ablauf: Listen „Alle Vorlesungen“ / „Alle Übungen“ kompakt */
  [class*="st-key-chap_"][class*="_list"] { gap: 0.15rem !important; }
  [class*="st-key-list_"] button { text-align: left; justify-content: flex-start; }
  /* Antwortmöglichkeiten nach dem Auswerten: je ein Block mit farbigem Rand */
  [class*="st-key-opt_"] { border-left: 4px solid; border-radius: 0.5rem; padding: 0.5rem 0.85rem;
    margin-bottom: 0.15rem; gap: 0.15rem; }
  [class*="st-key-opt_"] p { line-height: 1.5; }
  [class*="st-key-opt_hit_"] { border-color: #2e9d5b; background: rgba(46, 157, 91, 0.07); }
  [class*="st-key-opt_wrong_"] { border-color: #d6455d; background: rgba(214, 69, 93, 0.07); }
  [class*="st-key-opt_missed_"] { border-color: #e08a1e; background: rgba(224, 138, 30, 0.08); }
  [class*="st-key-opt_neutral_"] { border-color: rgba(128, 128, 128, 0.45); background: rgba(127, 127, 127, 0.04); }
  [class*="st-key-qcard_"] h4 { line-height: 1.45; }
  /* Wochenablauf je Modul: Karten nebeneinander (umbrechend), alles anklickbar */
  [class*="st-key-wkboards_"] { flex-wrap: wrap !important; gap: 0.9rem !important; margin: 0.3rem 0 1.4rem 0;
    align-items: stretch !important; }
  [class*="st-key-wkboards_"] > div { flex: 1 1 330px !important; min-width: 290px; width: auto !important;
    max-width: 100%; }
  [class*="st-key-wkboards_"] > div > [class*="st-key-board_"] { height: 100%; }
  [class*="st-key-board_"] { border-radius: 0.95rem !important; padding: 0.85rem 1rem 0.9rem 1rem !important;
    gap: 0.5rem !important; box-shadow: 0 1px 3px rgba(20, 30, 60, 0.06); }
  [class*="st-key-board_"] [data-testid="stHorizontalBlock"] { gap: 0.5rem; }
  .board-count { text-align: right; font-size: 0.8rem; font-weight: 600; opacity: 0.8; white-space: nowrap; }
  .board-late { margin-left: 0.45rem; color: #d6455d; background: rgba(214, 69, 93, 0.12); padding: 0.08rem 0.5rem;
    border-radius: 999px; }
  .board-bar { height: 0.32rem; border-radius: 999px; background: rgba(127, 127, 127, 0.15); overflow: hidden;
    margin: 0.1rem 0 0.15rem 0; }
  .board-bar i { display: block; height: 100%; background: #2e9d5b; border-radius: 999px; transition: width 0.3s; }
  .board-sub, .board-title { font-size: 0.74rem; text-transform: uppercase; letter-spacing: 0.06em; opacity: 0.6;
    font-weight: 700; }
  [class*="st-key-bdhead_"] button { padding: 0; min-height: 0; justify-content: flex-start; }
  [class*="st-key-bdhead_"] button p { font-size: 1.08rem; }
  [class*="st-key-bdlec_"] { gap: 0.2rem !important; padding-top: 0.45rem;
    border-top: 1px solid rgba(127, 127, 127, 0.14); }
  [class*="st-key-bdstuck_"] details { border-color: rgba(214, 69, 93, 0.3); background: rgba(214, 69, 93, 0.04); }
  [class*="st-key-bdstuck_"] summary p { font-size: 0.82rem; font-weight: 600; color: #d6455d; }
  [class*="st-key-bdold_"] { gap: 0.3rem !important; flex-wrap: wrap; margin-bottom: 0.2rem; }
  [class*="st-key-bdopen_"] button, [class*="st-key-bdoldopen_"] button { padding: 0; min-height: 0;
    justify-content: flex-start; text-align: left; }
  [class*="st-key-bdopen_"] button div { justify-content: flex-start; text-align: left; }
  [class*="st-key-bdopen_"] button p { font-size: 0.84rem; line-height: 1.35; text-align: left; }
  [class*="st-key-bdopen_"] button p strong, [class*="st-key-bdopen_"] button p:first-line { font-weight: 600; }
  [class*="st-key-bdoldopen_"] button p { font-size: 0.8rem; font-weight: 700; }
  [class*="st-key-board_"] [class*="st-key-steps_"] { gap: 0.3rem !important; }
  [class*="st-key-board_"] [class*="st-key-stp_"] button { min-height: 1.55rem !important; padding: 0 0.55rem; }
  [class*="st-key-board_"] [class*="st-key-stp_"] button p { font-size: 0.76rem; }
  [class*="st-key-board_"][class*="_mod"] { margin-bottom: 0.6rem; }
  /* Allgemein: ruhigere Karten, Überschriften, Abstände */
  [data-testid="stVerticalBlockBorderWrapper"], [class*="st-key-"][data-testid="stVerticalBlock"] { border-radius: 0.8rem; }
  h1 { letter-spacing: -0.01em; font-weight: 700; }
  h2, h3 { letter-spacing: -0.005em; margin-top: 0.4rem; }
  [data-testid="stSidebar"] { border-right: 1px solid rgba(127, 127, 127, 0.14); }
  [data-testid="stProgress"] > div > div { border-radius: 999px; }
  .st-key-todaymain { max-width: 1100px; }
  /* Handy: weniger Rand, kleinere Überschriften, Reiter horizontal scrollbar, Zeilen kompakt nebeneinander */
  @media (max-width: 640px) {
    .block-container { padding: 2.8rem 0.7rem 4rem 0.7rem !important; }
    h1 { font-size: 1.55rem !important; }
    h2, h3 { font-size: 1.2rem !important; }
    div[data-testid="stMetricValue"] { font-size: 1.25rem; }
    [data-testid="stMetricLabel"] p { font-size: 0.78rem; }
    div[data-baseweb="tab-list"] { overflow-x: auto; flex-wrap: nowrap; }
    .st-key-kpis [data-testid="stHorizontalBlock"], .st-key-weeknav [data-testid="stHorizontalBlock"] {
      flex-wrap: nowrap !important; gap: 0.5rem; }
    .st-key-kpis [data-testid="stColumn"], .st-key-weeknav [data-testid="stColumn"] { min-width: 0 !important;
      flex: 1 1 0 !important; width: auto !important; }
    .st-key-kpis [data-testid="stColumn"]:nth-child(3), .st-key-weeknav [data-testid="stColumn"]:nth-child(4) {
      display: none; }
    [class*="st-key-tdrow_"][class*="_today_"] [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important;
      gap: 0 0.4rem; }
    [class*="st-key-tdrow_"][class*="_today_"] [data-testid="stColumn"] { min-width: 0 !important; width: auto !important; }
    [class*="st-key-tdrow_"][class*="_today_"] [data-testid="stColumn"]:nth-child(1) { flex: 0 0 1.6rem !important; }
    [class*="st-key-tdrow_"][class*="_today_"] [data-testid="stColumn"]:nth-child(2) {
      flex: 1 1 calc(100% - 2.2rem) !important; }
    [class*="st-key-tdrow_"][class*="_today_"] [data-testid="stColumn"]:nth-child(3) { flex: 1 1 0 !important;
      padding-left: 2rem; margin-top: -0.6rem; }
    [class*="st-key-tdrow_"][class*="_today_"] [data-testid="stColumn"]:nth-child(n+4) { flex: 0 0 auto !important; }
    button[kind="primary"], button[kind="secondary"] { min-height: 2.6rem; }
    [data-testid="stHorizontalBlock"]:has([class*="st-key-sg_"]) { flex-wrap: nowrap !important; gap: 0.4rem; }
    [data-testid="stHorizontalBlock"]:has([class*="st-key-sg_"]) [data-testid="stColumn"] { min-width: 0 !important;
      flex: 1 1 0 !important; width: auto !important; }
  }
</style>
""", unsafe_allow_html=True)

# Modulfarben: Symbole, Aufgaben, Kapitel und Kopfzeilen tragen die Farbe ihres Moduls
_rules = [
    "[data-testid='stIconMaterial'] {vertical-align: -0.18em;}",
    "h1 [data-testid='stIconMaterial'], h2 [data-testid='stIconMaterial'], h3 [data-testid='stIconMaterial'] "
    "{color: #5B7FCC; margin-right: 0.15em;}",
    ".exam-row {display: flex; align-items: center; gap: 0.55rem; padding: 0.2rem 0; font-size: 0.95rem;}",
    ".exam-row b {margin-left: auto; font-weight: 600;}",
    ".exam-row .dot {width: 0.6rem; height: 0.6rem; border-radius: 50%; display: inline-block;}",
]
for _m in cfg["modules"]:
    _id, _c = _m["id"], _m["color"]
    _rules += [
        f".st-key-navmod_{_id} button:not([kind='primary']) [data-testid='stIconMaterial'] {{color: {_c};}}",
        f".st-key-navmod_{_id} button[kind='primary'] {{background: {_c}; border-color: {_c};}}",
        f"[class*='st-key-evcard_{_id}_'] [data-testid='stIconMaterial'], "
        f"[class*='st-key-chip_open_{_id}_'] [data-testid='stIconMaterial'], "
        f"[class*='st-key-chip_done_{_id}_'] [data-testid='stIconMaterial'], "
        f"[class*='st-key-tdrow_{_id}_'] [data-testid='stIconMaterial'], "
        f"[class*='st-key-row_{_id}_'] [data-testid='stIconMaterial'], "
        f".st-key-modhead_{_id} h1 [data-testid='stIconMaterial'] {{color: {_c};}}",
        f"[class*='st-key-tdrow_{_id}_'] {{border-left: 3px solid {_c}; padding-left: 0.9rem;}}",
        f"[class*='st-key-chap_{_id}_'] {{border-left: 4px solid {_c} !important;}}",
        f"[class*='st-key-chip_open_{_id}_'] {{background: {_c}14;}}",
        f"[class*='st-key-chip_open_{_id}_'] strong, [class*='st-key-chip_done_{_id}_'] strong, "
        f"[class*='st-key-tdrow_{_id}_'] strong {{color: {_c};}}",
        f".st-key-modhead_{_id} {{border-bottom: 3px solid {_c}; padding-bottom: 0.3rem; margin-bottom: 0.4rem;}}",
        # Wochenablauf-Karten in Modulfarbe
        f"[class*='st-key-board_{_id}_'] {{border-left: 5px solid {_c} !important; background: {_c}0b;}}",
        f"[class*='st-key-board_{_id}_'] .board-bar i {{background: {_c};}}",
        f"[class*='st-key-bdhead_{_id}_'] [data-testid='stIconMaterial'] {{color: {_c};}}",
        # Vorlesungs-Check, Wochentraining und Frage-Ansicht in den Farben des Moduls
        f"[class*='st-key-ckrow_{_id}_'] {{border-left: 5px solid {_c} !important; background: {_c}0d;}}",
        f"[class*='st-key-ckrow_{_id}_'] [data-testid='stIconMaterial'], "
        f".st-key-trhead_{_id} [data-testid='stIconMaterial'], .st-key-sesshead_{_id} [data-testid='stIconMaterial'], "
        f"[class*='st-key-ckhead_{_id}'] [data-testid='stIconMaterial'] {{color: {_c};}}",
        f".st-key-trhead_{_id} {{border-left: 6px solid {_c}; background: {_c}14; border-radius: 0.8rem; "
        f"padding: 0.7rem 1rem;}}",
        f".st-key-qcard_{_id} {{border-left: 6px solid {_c} !important; --optc: {_c};}}",
        f".st-key-sesshead_{_id} {{border-bottom: 3px solid {_c}; padding-bottom: 0.2rem;}}",
        f"[class*='st-key-ckhead_{_id}'] {{border-bottom: 2px solid {_c}55; margin-top: 0.6rem;}}",
    ]
st.markdown(f"<style>{' '.join(_rules)}</style>", unsafe_allow_html=True)


def sidebar() -> None:
    st.title(":material/school: Amelies Lern-App")
    st.caption(f"{cfg['app'].get('semester_label', '')} · {WEEKDAYS[storage.today().weekday()]}, {storage.today():%d.%m.%Y}")
    # Hauptnavigation: ganze Zeile antippbar (keine Radio-Kreise)
    for key, label in PAGES.items():
        if key == "module" or (key == "cards" and planner.QUIZ_REPLACES_CHECKS):  # Checks: nur noch im Archiv
            continue
        icon, _, text = label.partition(": ")
        st.button(text, key=f"navpage_{key}", icon=icon + ":", width="stretch",
                  type="primary" if page == label else "tertiary", on_click=goto, args=(key,))

    running = timelog.running()
    if running:  # laufender Lern-Timer
        with st.container(key="tmr_side", horizontal=True, vertical_alignment="center", gap="small"):
            started = datetime.fromisoformat(running["start"])
            mod = next((m["short"] for m in cfg["modules"] if m["id"] == running.get("module_id")), "")
            st.markdown(f":material/timer: {f'**{mod}** · ' if mod else ''}{running.get('title') or running.get('kind')}"
                        f" · seit {started:%H:%M}")
            st.button("", key="tmr_on_side", icon=":material/stop:", help="Timer stoppen", on_click=timelog.stop)
    if running or timelog.pause():
        pause_controls("side", add=False)

    # Module direkt als Unterpunkte (ohne Aufklappen)
    st.markdown("<div class='small-muted' style='margin:0.4rem 0 0.2rem 0'>Module</div>", unsafe_allow_html=True)
    for mid in ids:
        active = page == PAGES["module"] and mid == module_id
        label = module_label(cfg, mid, short=True)
        if planner.QUIZ_REPLACES_CHECKS:  # Tagesziel Quiz, z. B. „3/5“
            label += f" · {mastery.answered_on(storage.load_module(mid), storage.today())}/{mastery.DAILY_GOAL}"
        st.button(label, key=f"navmod_{mid}", type="primary" if active else "tertiary",
                  width="stretch", on_click=open_unit, args=(mid, None), icon=micon(get_module(cfg, mid)))

    st.divider()
    st.markdown("**Nächste Klausuren**")
    upcoming = []
    for mid in ids:
        days = storage.days_until_exam(mid)
        if days is not None and days >= 0:
            upcoming.append((days, mid))
    if upcoming:
        for days, mid in sorted(upcoming)[:5]:
            color = get_module(cfg, mid)["color"]
            st.markdown(f"<div class='exam-row'><span class='dot' style='background:{color}'></span>"
                        f"<span>{module_label(cfg, mid, short=True)}</span><b>{days} Tage</b></div>",
                        unsafe_allow_html=True)
    else:
        st.caption("Noch keine Klausurtermine – unter Einstellungen eintragen.")

    st.divider()
    sync_status = cloud_sync.status()
    if sync_status is None:
        st.caption("Daten werden nur auf diesem Gerät gespeichert.")
    elif sync_status["fatal"]:
        st.error(sync_status["error"])
    else:
        if sync_status["error"]:
            st.warning(sync_status["error"])
        if sync_status["pending"]:
            st.caption(f"{sync_status['pending']} Änderung(en) werden in Kürze gesichert.")
            if st.button("Jetzt sichern", key="sync_now"):
                with st.spinner("Sichere …"):
                    cloud_sync.flush()
                st.rerun()
        elif not sync_status["error"]:
            st.caption("Alles im Cloud-Speicher gesichert.")
    if not ai.is_available():
        st.caption("Kein API-Key – Offline-Modus")


if focus:
    st.markdown("""<style>
      [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stHeader"],
      [data-testid="stToolbar"] { display: none !important; }
      .block-container { max-width: 860px; padding-top: 1.5rem !important; }
    </style>""", unsafe_allow_html=True)
else:
    with st.sidebar:
        sidebar()
    back_button()

if page == PAGES["today"]:
    today_view.render(cfg)
elif page == PAGES["week"]:
    dashboard.render(cfg)
elif page == PAGES["module"]:
    module_view.render(cfg, module_id)
elif page == PAGES["examplan"]:
    if planner.EXAM_PREP_V2:
        from views import exam_prep_view

        exam_prep_view.render(cfg)
    else:
        exam_plan_view.render(cfg)
elif page == PAGES.get("bulk"):  # Bulk-Upload archiviert (nicht mehr in der Navigation)
    bulk_upload.render(cfg)
elif page == PAGES["cards"]:
    (check_center if planner.LEARNING_V2 else cards_center).render(cfg)
elif page == PAGES["quiz"]:
    (training_center if planner.LEARNING_V2 else quiz_center).render(cfg)
elif page == PAGES["time"]:
    time_view.render(cfg)
elif page == PAGES["notes"]:
    notes_view.render(cfg)
else:
    settings_view.render(cfg)
