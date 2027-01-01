"""Gemeinsame UI-Bausteine."""

from __future__ import annotations

import html
import json
import re

import streamlit as st
import streamlit.components.v1 as components

from utils import ai, planner
from utils.config import get_module, load_config
from utils.storage import chapter_label, documents_of, get_document_text, get_notes, load_module, load_todos

_V2 = planner.LEARNING_V2
PAGES = {
    "today": ":material/today: Heute",
    "week": ":material/calendar_month: Wochenübersicht",
    "quiz": ":material/quiz: Quiz",
    "cards": ":material/fact_check: Checks" if _V2 else ":material/style: Karteikarten",
    "examplan": ":material/event_note: Klausurvorbereitung",
    "notes": ":material/sticky_note_2: Notizen",
    # "bulk": ":material/cloud_upload: Bulk-Upload",  archiviert (views/bulk_upload.py bleibt erhalten)
    "settings": ":material/settings: Einstellungen",
    "time": ":material/timer: Lernzeit",
    "module": ":material/school: Module",  # nicht in der Navigation – Module stehen direkt in der Seitenleiste
}
NAV_PAGES = list(PAGES.values())

MODULE_TABS = [":material/view_timeline: Ablauf",
               ":material/insights: Wissensstand" if _V2 else ":material/school: Lernen & Klausur",
               ":material/flag: Priorität",
               ":material/library_books: Definitionen", ":material/folder_open: Dateien"]
LECTURE_TAB = {"files": ":material/folder_open: Dateien", "vorbereitet": ":material/menu_book: Vorbereiten",
               "nachbereitet": ":material/upload_file: Upload" if _V2 else ":material/edit_note: Nachbereiten",
               "nacharbeit": ":material/forum: Nacharbeit", "minithemen": ":material/format_list_numbered: Minithemen",
               "check": ":material/fact_check: Checks",
               "learn": ":material/style: Lernen"}


def lecture_tabs() -> list[str]:
    hidden = {"vorbereitet"} if not planner.PREP_ENABLED else set()
    hidden |= {"learn"} if planner.LEARNING_V2 else {"check", "nacharbeit", "minithemen"}
    if planner.QUIZ_REPLACES_CHECKS:
        hidden.add("check")
    return [t for k, t in LECTURE_TAB.items() if k not in hidden]


def open_training(module_id: str) -> None:
    """Callback: Quiz-Seite (früher Wochentraining) mit diesem Modul öffnen."""
    st.session_state["tr_module"] = module_id
    st.session_state["nav"] = PAGES["quiz"]


# Aufgabenarten: Symbol, Farbe und kurzer Name (Etikett in Heute, Wochenplan und Aufholplan)
KIND_STYLE = {
    "Upload": ("upload_file", "blue", "Upload"),
    "Nacharbeit": ("forum", "yellow", "Nacharbeit"),
    "Vorbereiten": ("forum", "yellow", "Vorbereiten"),
    "Check 1": ("fact_check", "violet", "Check 1"),
    "Check 2": ("fact_check", "violet", "Check 2"),
    "Nacharbeiten": ("edit_note", "blue", "Nacharbeiten"),
    "Nachbereitung": ("edit_note", "blue", "Nachbereiten"),
    "Vorbereitung": ("menu_book", "blue", "Vorbereiten"),
    "Vorlesungs-Check": ("fact_check", "violet", "Check"),
    "Übungsblatt": ("assignment", "orange", "Übungsblatt"),
    "Wochentraining": ("fitness_center", "green", "Wochentraining"),
    "Quiz": ("quiz", "green", "Quiz"),
    "Klausurvorbereitung": ("history_edu", "red", "Klausur"),
    "2. Durchgang": ("replay", "orange", "2. Durchgang"),
    "Altklausur": ("history_edu", "red", "Altklausur"),
    "Klausur-Extra": ("checklist", "red", "Klausur"),
    "Aufgabe": ("event", "gray", "Termin"),
    "Eigenes": ("person", "gray", "Eigenes"),
    "Wiederholung": ("style", "gray", "Karten"),
}
STEP_KIND = {1: "Upload", 2: "Nacharbeit", 3: "Check 1", 4: "Übungsblatt", 5: "Check 2", 6: "Wochentraining"}


def kind_badge(kind: str) -> str:
    icon, color, label = KIND_STYLE.get(kind, ("task_alt", "gray", kind))
    return f":{color}-badge[:material/{icon}: {label}]"


def kind_icon(kind: str) -> str:
    return f":material/{KIND_STYLE.get(kind, ('task_alt',))[0]}:"


# Gruppen an einem Tag (Reihenfolge) und Priorität 1–3 je Aufgabe (todos.json → _prio)
GROUPS = [("Upload", ("Upload", "Nacharbeiten", "Nachbereitung", "Vorbereitung")), ("Nacharbeit", ("Nacharbeit",)),
          ("Check 1", ("Check 1", "Vorlesungs-Check")), ("Übungsblatt", ("Übungsblatt",)), ("Check 2", ("Check 2",)),
          ("Quiz", ("Quiz", "Wochentraining")), ("2. Durchgang", ("2. Durchgang",)),
          ("Klausur", ("Altklausur", "Klausur-Extra"))]


def group_of(t: dict) -> int:
    return next((i for i, (_, kinds) in enumerate(GROUPS) if t["kind"] in kinds), len(GROUPS))


def prio_of(key: str) -> int | None:
    from utils.storage import load_todos

    return (load_todos().get("_prio") or {}).get(key)


def _set_prio(key: str, value: int | None) -> None:
    from utils.storage import load_todos, save_todos

    prios = load_todos().setdefault("_prio", {})
    if value is None:
        prios.pop(key, None)
    else:
        prios[key] = value
    save_todos()


def set_parked(key: str, value: bool) -> None:
    from utils.storage import load_todos, save_todos, today

    parked = load_todos().setdefault("_parked", {})
    if value:
        parked[key] = today().isoformat()
    else:
        parked.pop(key, None)
    save_todos()


def park_button(container, todo: dict, widget_key: str, now) -> None:
    """Überfällige Aufgabe zurückstellen (verschwindet aus Heute/Woche, bleibt im Modul nachholbar)."""
    if todo["due"] < now and not todo.get("custom"):
        container.button("", key=f"park_{widget_key}", icon=":material/pause_circle:", type="tertiary",
                         help="Zurückstellen", on_click=set_parked, args=(todo["key"], True))


def today_button(container, todo: dict, widget_key: str, now) -> None:
    """„Heute machen“: To-do steht heute ganz oben im Tagesplan (todos.json → _today); nochmal = zurücknehmen."""
    from utils import dayplan

    on = todo["key"] in dayplan.today_marks(load_todos(), now)
    container.button("", key=f"tday_{'on' if on else 'off'}_{widget_key}", icon=":material/bolt:",
                     type="primary" if on else "tertiary", help="Nicht mehr heute" if on else "Heute machen",
                     on_click=dayplan.set_today, args=(todo["key"], not on, now))


def parked_list(cfg: dict, todos: list[dict], key: str) -> None:
    """Aufklappbar: zurückgestellte Aufgaben, jederzeit öffnen oder zurückholen."""
    if not todos:
        return
    with st.expander(f"Zurückgestellt · {len(todos)}", icon=":material/pause_circle:"):
        for t in sorted(todos, key=lambda t: (t["due"], t.get("module_id") or "")):
            module = todo_module(cfg, t)
            with st.container(key=f"tdrow_{module['id']}_parked_{key}_{re.sub(r'[^0-9A-Za-z]', '_', t['key'])}"):
                c1, c2 = st.columns([8, 2], vertical_alignment="center")
                c1.button(f"**{module['short']}** · {todo_text(t)}", key=f"pkopen_{key}_{t['key']}",
                          type="tertiary", icon=micon(module), on_click=open_todo, args=(t,), help=t["title"])
                c2.button("Zurückholen", key=f"pkback_{key}_{t['key']}", icon=":material/play_circle:",
                          type="tertiary", on_click=set_parked, args=(t["key"], False))


def prio_button(container, todo_key: str, widget_key: str) -> None:
    """Kleiner Knopf: öffnet eine Auswahl Priorität 1 / 2 / 3 / keine."""
    p = prio_of(todo_key)
    pop = container.container(key=f"prio_{p or 0}_{widget_key}").popover(str(p) if p else "",
                                                                       icon=None if p else ":material/flag:")
    with pop:
        cols = st.columns(4)
        for col, value in zip(cols, (1, 2, 3, None)):
            col.button(str(value) if value else "", icon=None if value else ":material/block:",
                       key=f"prioset_{value or 0}_{widget_key}", type="primary" if value == p else "secondary",
                       help=None if value else "Keine Priorität", on_click=_set_prio, args=(todo_key, value))


def timer_button(container, t: dict, widget_key: str) -> None:
    """Start/Stopp der Lernzeit für diese Aufgabe (Statistik auf der Seite „Lernzeit“)."""
    from utils import timelog

    on = timelog.is_running(t["key"])
    title = (t.get("short") or t.get("title") or "").strip()
    container.button("", key=f"tmr_{'on' if on else 'off'}_{widget_key}",
                     icon=":material/stop:" if on else ":material/play_arrow:",
                     help="Timer stoppen" if on else "Timer starten", on_click=timelog.toggle,
                     args=(t["key"], t.get("module_id"), t.get("kind") or "Sonstiges", title))


def task_timer(container, key: str, module_id: str | None, kind: str, title: str, widget_key: str) -> None:
    """Start/Stopp-Knopf mit Beschriftung direkt auf einer Aufgabenseite (Vorlesung, Übungsblatt …)."""
    from datetime import datetime

    from utils import timelog

    on = timelog.is_running(key)
    label = "Timer starten"
    if on:
        label = f"Timer stoppen · seit {datetime.fromisoformat(timelog.running()['start']):%H:%M}"
    container.button(label, key=f"ttmr_{'on' if on else 'off'}_{widget_key}",
                     icon=":material/stop:" if on else ":material/timer:", type="primary" if on else "secondary",
                     on_click=timelog.toggle, args=(key, module_id, kind, title))


def pause_controls(key: str, add: bool = True) -> None:
    """Pause starten/beenden (stoppt den laufenden Timer, „Weiter“ nimmt ihn wieder auf) und nachtragen."""
    from datetime import datetime, timedelta

    from utils import timelog

    with st.container(key=f"pausebar_{key}", horizontal=True, vertical_alignment="center", gap="small"):
        p = timelog.pause()
        if p:
            st.markdown(f":material/coffee: **Pause** seit {datetime.fromisoformat(p['start']):%H:%M}")
            task = p.get("resume")
            if task:
                st.button(f"Weiter: {md_escape(task.get('title') or task.get('kind') or 'Lernen')}", key=f"pause_go_{key}",
                          icon=":material/play_arrow:", type="primary", on_click=timelog.end_pause, args=(True,))
            st.button("Pause beenden", key=f"pause_end_{key}", icon=":material/stop:", on_click=timelog.end_pause)
            return
        st.button("Pause starten", key=f"pause_start_{key}", icon=":material/coffee:", on_click=timelog.start_pause)
        if not add:
            return
        with st.popover("Pause nachtragen", icon=":material/add:"):
            with st.form(f"pause_add_{key}", clear_on_submit=True, border=False):
                now = timelog.now()
                day = st.date_input("Tag", value=now.date(), format="DD.MM.YYYY")
                begin = st.time_input("Beginn", value=max(now - timedelta(minutes=30), datetime.combine(
                    now.date(), datetime.min.time())).time().replace(second=0), step=300)
                minutes = st.number_input("Minuten", min_value=5, max_value=300, value=30, step=5)
                if st.form_submit_button("Speichern", type="primary"):
                    timelog.add_pause(day, begin, int(minutes))
                    st.rerun()


def md_escape(text: str) -> str:
    """Sonderzeichen in Knopf-Beschriftungen nicht als Formatierung lesen."""
    return re.sub(r"([\\`*_\[\]$~])", r"\\\1", text or "")


def sort_todos(todos: list[dict]) -> list[dict]:
    """Nach Kategorie, dann Priorität (1 zuerst, ohne zuletzt), dann Frist."""
    return sorted(todos, key=lambda t: (group_of(t), prio_of(t["key"]) or 9, t["due"], t.get("module_id") or ""))


NEXT_GROUP = "Als Nächstes"


def grouped(todos: list[dict]) -> list[tuple[str, list[dict]]]:
    """Oben „Als Nächstes“ (alles mit Priorität, 1 zuerst), darunter der Rest nach Kategorie."""
    nxt = sorted([t for t in todos if prio_of(t["key"])],
                 key=lambda t: (prio_of(t["key"]), group_of(t), t["due"], t.get("module_id") or ""))
    rest = [t for t in todos if not prio_of(t["key"])]
    out = [(NEXT_GROUP, nxt)] if nxt else []
    for i, (name, _) in enumerate(GROUPS + [("Sonstiges", ())]):
        items = [t for t in sort_todos(rest) if group_of(t) == i]
        if items:
            out.append((name, items))
    return out


def group_header(name: str, n: int) -> None:
    badge = (":red-badge[:material/flag: Als Nächstes]" if name == NEXT_GROUP else kind_badge(name)
             if name in KIND_STYLE else ":gray-badge[:material/more_horiz: Sonstiges]")
    st.markdown(f"<div class='grp-head'></div>\n\n{badge} <span class='small-muted'>{n}</span>",
                unsafe_allow_html=True)


def todo_text(t: dict) -> str:
    """Kurzer Text eines To-dos (ohne die Aufgabenart, die das Etikett zeigt)."""
    return t.get("short") or t["title"]


def is_mobile() -> bool:
    """Schmaler Bildschirm (Cookie setzt das Skript in app.py beim ersten Laden)."""
    try:
        return st.context.cookies.get("lernapp_mobile") == "1"
    except Exception:  # noqa: BLE001
        return False


def micon(module: dict) -> str:
    """Material-Symbol des Moduls (config.json → symbol)."""
    return f":material/{module.get('symbol') or 'school'}:"


def page_title(text: str, icon: str) -> None:
    st.title(f":material/{icon}: {text}")


# Zurück-Button: Verlauf der Ansichten (Seite, Modul, geöffnete Vorlesung/Übung, Reiter)
_VIEW_KEYS = ("nav", "nav_module")
_UNIT_PREFIX = "unit_"
_TAB_PREFIXES = ("mtabs_", "ltab_", "learntabs_", "settings_tabs")
_HISTORY_LIMIT = 40


def _view_state() -> dict:
    state = st.session_state
    return {k: state[k] for k in list(state.keys()) if isinstance(k, str) and (
        k in _VIEW_KEYS or k.startswith(_UNIT_PREFIX)
        or (k.startswith(_TAB_PREFIXES) and not k.startswith("ltab_next_")))}


def _changed(last: dict, cur: dict) -> bool:
    for k in last.keys() | cur.keys():
        if k in _VIEW_KEYS or k.startswith(_UNIT_PREFIX):
            if last.get(k) != cur.get(k):
                return True
        elif k in last and k in cur and last[k] != cur[k]:  # Reiter, die gerade erst erscheinen, zählen nicht
            return True
    return False


def track_history() -> None:
    """Zu Beginn jedes Durchlaufs: Hat sich die Ansicht geändert, merkt sich die App die vorige."""
    cur = _view_state()
    last = st.session_state.get("_nav_last")
    if not st.session_state.pop("_nav_going_back", False) and last is not None and _changed(last, cur):
        history = st.session_state.setdefault("_nav_history", [])
        history.append(last)
        del history[:-_HISTORY_LIMIT]
    st.session_state["_nav_last"] = cur


def go_back() -> None:
    """Callback: vorige Ansicht wiederherstellen (Seite, Modul, Vorlesung/Übung und Reiter)."""
    history = st.session_state.get("_nav_history") or []
    if not history:
        return
    prev = history.pop()
    for k in list(_view_state()):
        if k not in prev and (k.startswith(_UNIT_PREFIX) or k.startswith(_TAB_PREFIXES)):
            st.session_state.pop(k, None)
    for k, v in prev.items():
        st.session_state[k] = v
    st.session_state["_nav_going_back"] = True


def back_button() -> None:
    st.button("Zurück", key="nav_back_btn", icon=":material/arrow_back:", on_click=go_back,
              disabled=not st.session_state.get("_nav_history"))


def goto(page: str, module_id: str | None = None) -> None:
    """Als on_click-Callback verwenden (ändert Widget-Zustand vor dem nächsten Rendern)."""
    st.session_state["nav"] = PAGES[page]
    if module_id:
        st.session_state["nav_module"] = module_id


def toggle_todo(todo: dict, widget_key: str) -> None:
    """Callback für Abhak-Kästchen (Wochenübersicht, Vorlesungs- und Übungsseiten)."""
    from utils import planner
    from utils.storage import load_todos, save_module, save_todos

    value = st.session_state[widget_key]
    if todo.get("status_field"):
        data = load_module(todo["module_id"])
        for ch in data["chapters"]:
            if ch["id"] == todo["chapter_id"]:
                ch["status"][todo["status_field"]] = value
        save_module(todo["module_id"])
        return
    state = load_todos()
    state[todo["key"]] = value
    save_todos()
    if todo.get("sync") and todo.get("chapter_id"):
        data = load_module(todo["module_id"])
        planner.sync_chapter_status(get_module(load_config(), todo["module_id"]), data, todo["chapter_id"],
                                    todo["sync"], state)
        save_module(todo["module_id"])


def _flip_done(todo: dict, widget_key: str, value: bool, callback, args: tuple) -> None:
    st.session_state[widget_key] = value
    (callback or toggle_todo)(*(args or (todo, widget_key)))


def done_button(col, label: str, done: bool, todo: dict | None, widget_key: str, callback=None,
                args: tuple | None = None) -> None:
    """Abhak-Knopf statt Kästchen: grün mit Haken, wenn erledigt; Klick schaltet um (wie toggle_todo)."""
    with col.container(key=f"{'doneon' if done else 'doneoff'}_{widget_key}"):
        st.button(label, key=f"btn_{widget_key}", width="stretch",
                  icon=":material/check_circle:" if done else ":material/radio_button_unchecked:",
                  on_click=_flip_done, args=(todo, widget_key, not done, callback, args))


# Eigene To-dos ohne Modul erscheinen unter diesem Pseudo-Modul
FREE_MODULE = {"id": "frei", "name": "Eigene Aufgabe", "short": "Eigenes", "symbol": "edit_note", "color": "#7a7a7a"}


def todo_module(cfg: dict, todo: dict) -> dict:
    return get_module(cfg, todo["module_id"]) if todo.get("module_id") else FREE_MODULE


def _add_custom_todo(key: str) -> None:
    from utils.storage import load_todos, new_id, save_todos

    title = (st.session_state.get(f"{key}_title") or "").strip()
    if not title:
        return
    load_todos().setdefault("_custom", []).append({
        "id": new_id(), "title": title, "date": st.session_state[f"{key}_date"].isoformat(),
        "module_id": st.session_state.get(f"{key}_mod")})
    save_todos()
    st.session_state[f"{key}_title"] = ""


def delete_custom_todo(todo_key: str) -> None:
    """Callback: eigenes To-do löschen (samt Haken und Planung)."""
    from utils.storage import load_todos, save_todos

    state = load_todos()
    item_id = todo_key.removeprefix("custom:")
    state["_custom"] = [t for t in state.get("_custom", []) if t["id"] != item_id]
    state.pop(todo_key, None)
    state.get("_plan", {}).pop(todo_key, None)
    save_todos()


def custom_todo_form(cfg: dict, key: str, default_day) -> None:
    """Popover: eigenes To-do mit Datum und optionalem Modul anlegen."""
    with st.popover("To-do hinzufügen", icon=":material/add:"):
        st.text_input("Was?", key=f"{key}_title", placeholder="z. B. Bücher zurückgeben")
        st.date_input("Wann?", value=default_day, key=f"{key}_date", format="DD.MM.YYYY")
        st.selectbox("Modul", [None] + [m["id"] for m in cfg["modules"]], key=f"{key}_mod",
                     format_func=lambda mid: "Ohne Modul" if mid is None else get_module(cfg, mid)["short"])
        st.button("Hinzufügen", key=f"{key}_add", type="primary", on_click=_add_custom_todo, args=(key,))


def open_unit(module_id: str, unit_id: str | None) -> None:
    """Callback: Vorlesung/Übung öffnen (None = zurück zum Ablauf)."""
    goto("module", module_id)
    st.session_state[f"unit_{module_id}"] = unit_id


def open_todo(todo: dict) -> None:
    """Callback: Aufgabe anklicken → passende Vorlesung/Übung (bzw. Lernbereich) im Modul öffnen."""
    parts = todo["key"].split(":")
    module_id = todo["module_id"]
    if todo.get("custom"):
        if module_id:
            open_unit(module_id, None)
        return
    unit_id = None
    if todo.get("kind") in ("Wochentraining", "Quiz"):
        open_training(module_id)
        return
    if len(parts) >= 2 and parts[1] == "prep":  # Altklausur / Zusatz-To-do → Klausurvorbereitung
        goto("examplan")
        return
    if len(parts) >= 4 and parts[1] == "vl":
        unit_id = f"vl:{parts[2]}"
        tab = {"check2": "check"}.get(parts[3], parts[3])
        if tab == "nacharbeit":  # gemeinsames To-do: erst Upload, dann Nacharbeit
            from utils.storage import load_todos

            if not load_todos().get(":".join(parts[:3] + ["nachbereitet"])):
                tab = "nachbereitet"
        st.session_state[f"ltab_next_{unit_id}"] = LECTURE_TAB.get(tab, LECTURE_TAB["nachbereitet"])
    elif len(parts) >= 4 and parts[1] == "ex":
        unit_id = f"{'tut' if parts[-1] == 'tut' else 'ex'}:{parts[2]}:{parts[3]}"
    elif todo.get("kind") in ("Wiederholung", "Klausurvorbereitung"):
        st.session_state[f"mtabs_{module_id}"] = MODULE_TABS[1]
    open_unit(module_id, unit_id)


def _open_lecture(module_id: str, day) -> None:
    from utils import units

    cfg = load_config()
    open_unit(module_id, units.unit_for_event(cfg, get_module(cfg, module_id), load_module(module_id), "Vorlesung", day))


def plan_action(entry: dict) -> tuple | None:
    """Was ein Klick auf einen Eintrag im Tagesplan/Kalender öffnet: (Callback, args) oder None (z. B. Pause)."""
    todo, mid = entry.get("todo"), entry.get("module_id")
    if todo:
        return (open_todo, (todo,)) if todo.get("module_id") else None
    if entry["type"] == "quiz":
        return goto, ("quiz",)
    if entry["type"] == "lecture" and mid:
        return _open_lecture, (mid, entry["start"].date())
    if entry["type"] == "exam":
        return goto, ("examplan",)
    if entry["type"] == "event" and mid:
        return open_unit, (mid, None)
    return None


def ai_hint(feature: str = "Diese Funktion") -> bool:
    """Zeigt einen Hinweis, wenn kein API-Key vorhanden ist. Gibt True zurück, wenn KI verfügbar ist."""
    if ai.is_available():
        return True
    st.info(f"{feature} nutzt ohne API-Key ein vereinfachtes Offline-Verfahren. "
            "Für KI-Funktionen `ANTHROPIC_API_KEY` in der `.env` hinterlegen.", icon=":material/info:")
    return False


def chapter_select(module_data: dict, key: str, label: str = "Kapitel", include_none: bool = False,
                   default: str | None = None) -> str | None:
    options = ([None] if include_none else []) + [ch["id"] for ch in module_data["chapters"]]
    if key in st.session_state and st.session_state[key] in options:
        # Vorauswahl kommt z. B. aus der Wochenübersicht (Sprung zu einer Veranstaltung)
        return st.selectbox(label, options, key=key, format_func=lambda cid: chapter_label(module_data, cid))
    st.session_state.pop(key, None)
    index = options.index(default) if default in options else 0
    return st.selectbox(label, options, index=index, key=key,
                        format_func=lambda cid: chapter_label(module_data, cid))


def render_formula(formula: dict, show_meta: bool = True) -> None:
    st.markdown(f"**{formula['name']}**")
    try:
        st.latex(formula["latex"])
    except Exception:  # noqa: BLE001 - fehlerhaftes LaTeX nicht die Seite abstürzen lassen
        st.code(formula["latex"], language="latex")
    if show_meta and formula.get("explanation"):
        st.caption(formula["explanation"])


def doc_type_label(doc_type: str) -> str:
    return load_config()["document_types"].get(doc_type, doc_type)


def module_context(module_id: str, include_fulltext: bool = False) -> tuple[str, int]:
    """Baut den Modulkontext für die KI (Kapitel, Zusammenfassungen, Notizen, Formeln, optional Volltexte).

    Gibt den Kontext und seine Länge in Zeichen zurück, damit die Oberfläche die Größe anzeigen kann.
    """
    cfg = load_config()
    module = get_module(cfg, module_id)
    data = load_module(module_id)
    parts = [f"# Modul: {module['name']}", "", "## Kapitel"]
    for i, ch in enumerate(data["chapters"], start=1):
        done = [k for k, v in ch["status"].items() if v]
        parts.append(f"{i}. {ch['title']} (Woche {ch.get('week')}; Status: {', '.join(done) or 'offen'})")

    summaries = [d for d in data["documents"] if d.get("analysis")]
    if summaries:
        parts += ["", "## Zusammenfassungen der Unterlagen"]
        for doc in summaries:
            a = doc["analysis"]
            parts.append(f"### {doc['filename']} ({chapter_label(data, doc.get('chapter_id'))})")
            parts.append(a.get("summary", ""))
            for c in a.get("key_concepts", []):
                parts.append(f"- {c['term']}: {c['explanation']}")

    notes_parts = []
    for ch in data["chapters"]:
        if ch["id"] not in data["notes"]:
            continue
        notes = get_notes(data, ch["id"])
        content = [f"{label}: {notes[field]}" for field, label in
                   (("text", "Notizen"), ("emphasized", "Sehr wichtig"),
                    ("briefly", "Nicht so wichtig"), ("examples", "Beispiele aus der Vorlesung"))
                   if notes.get(field, "").strip()]
        if content:
            notes_parts.append(f"### {chapter_label(data, ch['id'])}\n" + "\n".join(content))
    for unit_id, notes in sorted(data.get("lecture_notes", {}).items()):
        content = [f"{label}: {notes[field]}" for field, label in
                   (("text", "Notizen"), ("emphasized", "Sehr wichtig"),
                    ("briefly", "Nicht so wichtig"), ("examples", "Beispiele aus der Vorlesung"))
                   if (notes.get(field) or "").strip()]
        content += [f"Tafelbild: {img['transcript']}" for img in notes.get("images", []) if img.get("transcript")]
        if content:
            notes_parts.append(f"### Vorlesung vom {unit_id.removeprefix('vl:')}\n" + "\n".join(content))
    if notes_parts:
        parts += ["", "## Eigene Vorlesungsnotizen"] + notes_parts

    if data["formulas"]:
        parts += ["", "## Formeln"]
        parts += [f"- {f['name']}: ${f['latex']}$" for f in data["formulas"]]

    if include_fulltext:
        docs = [d for d in documents_of(data) if d["doc_type"] not in ("lehrbuch", "analyse")]
        if docs:
            parts += ["", "## Volltexte der Unterlagen"]
            for doc in docs:
                parts.append(f"<dokument name=\"{doc['filename']}\" typ=\"{doc['doc_type']}\">")
                parts.append(get_document_text(doc))
                parts.append("</dokument>")
    context = "\n".join(parts)
    return context, len(context)


def tts_player(text: str, key: str) -> None:
    """Vorlesen über die Web-Speech-API des Browsers – keine zusätzlichen API-Kosten."""
    payload = json.dumps(text)
    components.html(f"""
    <div style="font-family:sans-serif;display:flex;gap:8px;align-items:center">
      <button id="play-{key}" style="padding:6px 14px;border-radius:6px;border:1px solid #ccc;cursor:pointer">▶ Vorlesen</button>
      <button id="stop-{key}" style="padding:6px 14px;border-radius:6px;border:1px solid #ccc;cursor:pointer">⏹ Stopp</button>
      <label style="font-size:13px">Tempo
        <input id="rate-{key}" type="range" min="0.7" max="1.5" step="0.1" value="1.0">
      </label>
      <span id="msg-{key}" style="font-size:12px;color:#888"></span>
    </div>
    <script>
      const text = {payload};
      const msg = document.getElementById("msg-{key}");
      document.getElementById("play-{key}").onclick = () => {{
        if (!("speechSynthesis" in window)) {{ msg.textContent = "Browser unterstützt keine Sprachausgabe."; return; }}
        window.speechSynthesis.cancel();
        const u = new SpeechSynthesisUtterance(text);
        u.lang = "de-DE";
        u.rate = parseFloat(document.getElementById("rate-{key}").value);
        const de = window.speechSynthesis.getVoices().find(v => v.lang && v.lang.startsWith("de"));
        if (de) u.voice = de;
        window.speechSynthesis.speak(u);
      }};
      document.getElementById("stop-{key}").onclick = () => window.speechSynthesis.cancel();
    </script>
    """, height=50)


def escape(text: str) -> str:
    return html.escape(text or "")
