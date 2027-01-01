"""Seite einer einzelnen Übung (inkl. Tutorium): Blatt, Musterlösung, Rückmeldung, Minithemen."""

from __future__ import annotations

import streamlit as st

from utils import mtlabel, planner, sheet_numbers, task_names
from utils.config import WEEKDAYS_SHORT, get_module
from utils.storage import chapter_label, get_schedule, lecture_breaks, load_module, load_todos, save_module
from utils.units import (has_second_round, related_lectures, second_round_key,
                         second_round_on, session_text, short_label, unit_docs)
from views.common import done_button, open_unit, task_timer
from views.module_tabs.files import file_list, show_messages, uploader

def _set_chapter(module_id: str, unit_id: str, widget_key: str) -> None:
    data = load_module(module_id)
    data.setdefault("exercise_chapters", {})[unit_id] = st.session_state[widget_key]
    save_module(module_id)


def _sheet_number(cfg: dict, module_id: str, ex: dict) -> None:
    """Blattnummer für den CSV-Import ansehen und ändern."""
    if not has_second_round(ex) or ex.get("sheet_part"):
        return
    nr = sheet_numbers.current(ex)
    with st.popover(f"Blattnummer: {nr or 'keine'}", icon=":material/tag:"):
        with st.form(f"sheetnr_{module_id}_{ex['id']}", border=False):
            value = st.text_input("Blattnummer", ex.get("sheet_no") or "", placeholder=nr or "z. B. 10")
            if st.form_submit_button("Speichern", icon=":material/save:"):
                try:
                    sheet_numbers.save(cfg, module_id, {ex["id"]: value})
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    st.rerun()


def _fmt_refs(refs: list) -> str:
    groups: dict[int, list[str]] = {}
    for lec_nr, nr in refs:
        groups.setdefault(int(lec_nr), []).append(str(nr))
    return "; ".join(f"V{lec} MT {', '.join(nrs)}" for lec, nrs in groups.items())


def _feedback(module_id: str, ex: dict, rnd: int = 1) -> None:
    """Rückmeldung aus dem Chat einfügen (je Durchgang) → Vorschau → Bewertung der Minithemen. Die alten drei
    Felder bleiben nur zum Lesen sichtbar."""
    from utils import sheet_paste
    from utils.config import load_config

    data = load_module(module_id)
    item = sheet_paste.entry(data, ex, rnd)
    suffix = "" if rnd == 1 else "_r2"
    with st.container(border=True, key=f"fbbox{suffix}_{ex['id'].replace(':', '_')}"):
        st.markdown("#### :material/forum: Rückmeldung zum Blatt" + (" · 2. Durchgang" if rnd == 2 else ""))
        with st.form(f"expaste{suffix}_{module_id}_{ex['id']}", border=False):
            text = st.text_area("Rückmeldung aus dem Chat", item.get("text", ""), height=200,
                                placeholder="Lief schlecht · A3 · [V2 MT 45, V7 MT 3] · Fehler · Grund · Hilfe: Hinweis")
            if st.form_submit_button("Speichern & auswerten", type="primary", icon=":material/save:",
                                     width="stretch"):
                sheet_paste.save_text(module_id, ex, rnd, text)
                if text.strip():
                    _paste_apply(module_id, ex, rnd)
                st.rerun()
        if item.get("updated_at"):
            st.caption(f"Gespeichert am {item['updated_at'][:16].replace('T', ' um ')}")
        if sheet_paste.has_paste(data, ex, rnd):
            _paste_preview(load_config(), module_id, ex, rnd)
        fb = (data.get("exercise_feedback" if rnd == 1 else "exercise_feedback2") or {}).get(ex["id"]) or {}
        old = [(label, fb.get(k, "")) for k, label in (("good", "Lief gut"), ("mid", "Ging so"),
                                                       ("bad", "Lief schlecht")) if (fb.get(k) or "").strip()]
        if old:
            with st.expander("Frühere Rückmeldung", icon=":material/history:"):
                for label, txt in old:
                    st.markdown(f"**{label}**")
                    st.text(txt)


def _paste_apply(module_id: str, ex: dict, rnd: int) -> None:
    from utils import ai, sheet_paste
    from utils.config import load_config

    cfg = load_config()
    if ai.is_available():
        try:
            with st.spinner("Ordne Zeilen ohne MT-Nummer zu …"):
                sheet_paste.map_missing(cfg, module_id, ex, rnd)
        except ai.AIError as exc:
            st.session_state[f"expaste_err_{ex['id']}"] = str(exc)
    n = sheet_paste.apply(cfg, module_id, ex, rnd)
    st.toast(f"Gespeichert – {n} Zuordnungen zu Minithemen", icon=":material/check:")


def _paste_preview(cfg: dict, module_id: str, ex: dict, rnd: int) -> None:
    import pandas as pd

    from utils import sheet_paste, topics

    if err := st.session_state.pop(f"expaste_err_{ex['id']}", None):
        st.error(f"Zuordnen der Zeilen ohne Nummer hat nicht geklappt: {err}")
    data = load_module(module_id)
    rows = sheet_paste.parse(cfg, module_id, data, ex, rnd)
    if not rows:
        st.warning("Keine Zeilen erkannt.")
        return
    lec_nr = {lec["id"]: lec["nr"] for lec in sheet_paste._lectures(cfg, module_id, data).values()}
    titles = {m["id"]: f"V{lec_nr.get(m['lecture_id'], '?')} MT {topics.mt_nr(m)} · {m['title']}"
              for m in topics.minitopics(data, include_excluded=True)}
    open_rows = sum(1 for r in rows if not r["mt_ids"])
    ai_rows = sum(1 for r in rows if r["ai"])
    head = f"Gelesene Zeilen ({len(rows)})"
    if open_rows:
        head += f" · {open_rows} ohne Minithema"
    if ai_rows:
        head += f" · {ai_rows} per KI zugeordnet"

    def hint(r: dict) -> str:
        parts = []
        if r["ai"]:
            parts.append("KI")
        elif not r["refs"]:
            parts.append("kein MT" if r["no_mt"] else "ohne Nummer")
        if r["missing"]:
            parts.append("nicht gefunden: " + ", ".join(r["missing"]))
        if r["edited"]:
            parts.append("von mir geändert")
        return " · ".join(parts)

    sk = f"{ex['id']}_{rnd}"
    with st.expander(head, icon=":material/table_rows:",
                     expanded=bool(open_rows or ai_rows or sheet_paste.has_draft(data, ex, rnd))):
        df = pd.DataFrame([{"Zeile": r["line"], "Aufgabe": task_names.label(data, ex, r["task"]), "Stufe": r["stage"],
                            "MT": _fmt_refs(r["refs"]), "Minithemen": " | ".join(titles.get(i, i) for i in r["mt_ids"]),
                            "Hilfe": r["help_text"] or "–", "Hinweis": hint(r)} for r in rows])
        ver = st.session_state.get(f"exprev_ver_{sk}", 0)
        edited = st.data_editor(
            df, hide_index=True, width="stretch", key=f"exprev_{sk}_{ver}",
            column_config={"Zeile": st.column_config.TextColumn(disabled=True, width="large"),
                           "Aufgabe": st.column_config.TextColumn(disabled=True),
                           "Stufe": st.column_config.SelectboxColumn(options=list(sheet_paste.STAGES), required=True),
                           "MT": st.column_config.TextColumn(help="z. B. V2 MT 45, 46; V7 MT 3"),
                           "Minithemen": st.column_config.TextColumn(disabled=True, width="large"),
                           "Hilfe": st.column_config.TextColumn(disabled=True),
                           "Hinweis": st.column_config.TextColumn(disabled=True)})
        changed = False
        for r, (_, new) in zip(rows, edited.iterrows()):
            new_refs = sheet_paste.refs(str(new["MT"] or ""))
            refs_changed = _fmt_refs(new_refs) != _fmt_refs(r["refs"])
            if new["Stufe"] != r["stage"] or refs_changed:
                sheet_paste.set_edit(module_id, ex, rnd, r["key"], stage=new["Stufe"],
                                     refs_=new_refs if refs_changed else None)
                changed = True
        if changed:
            st.session_state[f"exprev_ver_{sk}"] = ver + 1
            st.rerun()
        if sheet_paste.has_draft(load_module(module_id), ex, rnd):
            c1, c2 = st.columns(2)
            if c1.button("Änderungen speichern", key=f"exprev_save_{sk}", type="primary", icon=":material/save:",
                         width="stretch"):
                n = sheet_paste.apply(cfg, module_id, ex, rnd)
                st.toast(f"Gespeichert – {n} Zuordnungen zu Minithemen", icon=":material/check:")
                st.session_state[f"exprev_ver_{sk}"] = ver + 1
                st.rerun()
            if c2.button("Verwerfen", key=f"exprev_drop_{sk}", icon=":material/undo:", width="stretch"):
                sheet_paste.discard_draft(module_id, ex, rnd)
                st.session_state[f"exprev_ver_{sk}"] = ver + 1
                st.rerun()


def _map_feedback(module_id: str, ex: dict, rnd: int = 1) -> bool:
    """Rückmeldung gleich den Minithemen zuordnen (fürs Wochentraining); klappt es nicht, beim Trainingsstart."""
    from utils import ai, planner, sessions
    from utils.config import load_config

    if not planner.LEARNING_V2:
        return True
    if not ai.is_available():
        st.warning("Gespeichert – zugeordnet wird, sobald die KI verfügbar ist.")
        return False
    try:
        with st.spinner("Ordne Blatt und Rückmeldung den Minithemen zu …"):
            sessions.map_feedback(load_config(), module_id, ex, rnd)
    except ai.AIError as exc:
        st.error(f"Zuordnen hat nicht geklappt: {exc}")
        return False
    return True


def _remap(module_id: str, ex: dict) -> None:
    from utils import ai, sessions, sheet_paste
    from utils.config import load_config

    if sheet_paste.has_paste(load_module(module_id), ex, 1):
        sheet_paste.apply(load_config(), module_id, ex, 1)
        return

    with st.spinner("Ordne das Blatt den Minithemen zu …"):
        try:
            sessions.map_feedback(load_config(), module_id, ex)
        except ai.AIError as exc:
            st.error(str(exc))


def _sheet_topics(cfg: dict, module_id: str, ex: dict, lecs: list[dict]) -> None:
    """Welche Minithemen (auch aus früheren Vorlesungen) im Blatt dran kamen und wie es dabei lief."""
    from utils import ai, mastery, sessions, sheet_paste, topics
    from views import progress

    if not planner.LEARNING_V2:
        return
    data = load_module(module_id)
    hits = {m["id"]: tasks for m, tasks in sessions.exercise_minitopics(cfg, module_id, data, ex)}
    rated = {m["id"]: r for m in topics.minitopics(data) if (r := mastery.exercise_rating(data, m, ex["id"]))}
    pending = sessions.needs_exercise_mapping(data, ex)
    fb = (data.get("exercise_feedback") or {}).get(ex["id"]) or {}
    mts = [m for m in topics.minitopics(data) if m["id"] in hits or m["id"] in rated]
    if not mts and not pending:
        return
    names = {lec["id"]: f"VL {lec['nr']} · {lec['topic']}" for lec in lecs}
    with st.container(border=True, key=f"sheettopics_{ex['id'].replace(':', '_')}"):
        h1, h2 = st.columns([4, 1], vertical_alignment="center")
        h1.markdown(f"#### :material/hub: Kommt im Blatt dran · {len(mts)} Minithemen")
        if h2.button("Neu zuordnen" if mts else "Zuordnen", key=f"remap_{ex['id']}", icon=":material/auto_awesome:",
                     type="secondary" if mts and not pending else "primary", width="stretch",
                     disabled=not ai.is_available() and not sheet_paste.has_paste(data, ex, 1)):
            _remap(module_id, ex)
            st.rerun()
        if fb.get("mapped_at") and not fb.get("sheet_read", True) and sessions.sheet_docs(data, ex):
            st.warning("Text des Blatts nicht lesbar (Foto?) – als PDF hochladen, dann neu zuordnen.")
        if not mts:
            return
        counts = {k: sum(1 for r in rated.values() if r == k) for k in mastery.EXERCISE_KINDS}
        st.markdown(" ".join(f"<span class='mt-dot' style='background:{mastery.EXERCISE_COLORS[k]}'></span>"
                             f"{label} {counts[k]}" for k, label in mastery.EXERCISE_KINDS.items()),
                    unsafe_allow_html=True)
        by_lec: dict[str, list] = {}
        for mt in mts:
            by_lec.setdefault(mt["lecture_id"], []).append(mt)
        for lec_id in sorted(by_lec, key=lambda lid: next((x["date"] for x in lecs if x["id"] == lid), lid)):
            st.markdown(f"<div class='small-muted'>{names.get(lec_id, lec_id)}</div>", unsafe_allow_html=True)
            items = by_lec[lec_id]
            st.markdown(progress.chips_html(data, items), unsafe_allow_html=True)
            for mt in items:
                rating = rated.get(mt["id"])
                color = mastery.EXERCISE_COLORS.get(rating, "#9AA3AF")
                texts = [f["text"] for f in mastery.peek(data, mt["id"])["exercise_flags"]
                         if f.get("exercise_id") == ex["id"] and f["kind"] == rating and f.get("text")]
                tasks = task_names.labels_text(data, ex, [t.split(":")[0] for t in hits.get(mt["id"], [])])
                line = f"**{mtlabel.label(data, mt)}**" + (f" · {tasks}" if tasks else "")
                if rating:
                    line += f" · {mastery.EXERCISE_KINDS[rating]}" + (f": {' | '.join(texts)}" if texts else "")
                st.markdown(f"<span class='mt-dot' style='background:{color}'></span>{line}",
                            unsafe_allow_html=True)


def render(cfg: dict, module_id: str, ex: dict, lecs: list[dict], exs: list[dict]) -> None:
    data = load_module(module_id)
    state = load_todos()
    nav = st.columns([2, 1, 1])
    nav[0].button("Zum Ablauf", key=f"back_{ex['id']}", on_click=open_unit, args=(module_id, None))
    idx = exs.index(ex)
    if idx > 0:
        nav[1].button("vorige Übung", icon=":material/chevron_left:", key=f"prev_{ex['id']}", on_click=open_unit,
                      args=(module_id, exs[idx - 1]["id"]), width="stretch")
    if idx < len(exs) - 1:
        nav[2].button("nächste Übung", icon=":material/chevron_right:", key=f"next_{ex['id']}", on_click=open_unit,
                      args=(module_id, exs[idx + 1]["id"]), width="stretch")

    st.markdown(f"## :material/edit_note: {ex['title']}")
    st.caption(f"Besprechung: {session_text(ex)}")
    _sheet_number(cfg, module_id, ex)

    wkey = f"exdone_{module_id}_{ex['id']}"
    due = planner.exercise_due(get_module(cfg, module_id), ex, get_schedule(cfg), lecture_breaks(cfg))
    task_timer(st.columns([1, 2])[0], ex["plan_key"], module_id, "Übungsblatt", ex["title"], f"ex_{ex['id']}")
    done_button(st.columns([1, 2])[0], f"Blatt gelöst (bis {WEEKDAYS_SHORT[due.weekday()]} {due:%d.%m.})",
                bool(state.get(ex["plan_key"])), {"key": ex["plan_key"], "module_id": module_id,
                                                  "chapter_id": ex.get("chapter_id"), "sync": "uebung"}, wkey)

    c1, c2 = st.columns([4, 1], vertical_alignment="center")
    lectures = related_lectures(ex, lecs)
    if ex.get("chapter_id"):
        c1.markdown(f"**Bezieht sich auf:** {chapter_label(data, ex['chapter_id'])}"
                    + (" _(automatisch: Stoff der letzten Vorlesung davor)_" if ex.get("chapter_auto") else ""))
    else:
        c1.markdown("**Bezieht sich auf:** noch nicht zugeordnet")
    with c2.popover("Ändern"):
        options = [ch["id"] for ch in data["chapters"]]
        ckey = f"exch_{module_id}_{ex['id']}"
        st.selectbox("Kapitel", options, index=options.index(ex["chapter_id"]) if ex.get("chapter_id") in options else 0,
                     key=ckey, format_func=lambda cid: chapter_label(data, cid))
        st.button("Übernehmen", key=f"exchb_{ex['id']}", on_click=_set_chapter, args=(module_id, ex["id"], ckey))
    for lec in lectures:
        st.button(f"{short_label(lec)} – {lec['topic']}", key=f"tolec_{ex['id']}_{lec['id']}", type="tertiary",
                  on_click=open_unit, args=(module_id, lec["id"]))

    show_messages(module_id)
    all_units = lecs + exs
    docs = unit_docs(data, ex)
    cols = st.columns(2)
    for col, doc_type, title in ((cols[0], "uebung", "Übungsblatt"), (cols[1], "loesung", "Musterlösung")):
        with col.container(border=True):
            st.markdown(f"**{title}**")
            file_list(module_id, [d for d in docs if d["doc_type"] == doc_type], key=f"{ex['id']}_{doc_type}",
                      all_units=all_units, empty="Noch nichts hochgeladen.")
            uploader(cfg, module_id, ex, doc_type, "Hochladen (PDF oder Foto)", key=f"{ex['id']}_{doc_type}",
                     allow_images=True)

    text = mtlabel.copy_text(data)
    if text:
        with st.expander("Alle Minithemen", icon=":material/content_copy:"):
            st.code(text, language=None, wrap_lines=True, height=400)
    _feedback(module_id, ex)
    _sheet_topics(cfg, module_id, ex, lecs)
    _second_round(cfg, module_id, ex)


def _toggle_second(module_id: str, ex_id: str, widget_key: str) -> None:
    data = load_module(module_id)
    off = data.setdefault("second_round_off", [])
    if st.session_state[widget_key]:
        if ex_id in off:
            off.remove(ex_id)
        if ex_id not in data.setdefault("second_round_on", []):
            data["second_round_on"].append(ex_id)
    elif ex_id not in off:
        off.append(ex_id)
    save_module(module_id)


def _second_round(cfg: dict, module_id: str, ex: dict) -> None:
    """2. Durchgang (Klausurvorbereitung): einplanen an/aus, erledigt, Timer, eigene Rückmeldung."""
    if not has_second_round(ex):
        return
    from utils import exam_prep

    data = load_module(module_id)
    on = second_round_on(data, ex)
    key = second_round_key(ex)
    with st.container(border=True, key=f"r2box_{ex['id'].replace(':', '_')}"):
        h1, h2 = st.columns([3, 2], vertical_alignment="center")
        h1.markdown("#### :material/replay: 2. Durchgang")
        tkey = f"r2on_{module_id}_{ex['id']}"
        st.session_state[tkey] = on
        h2.toggle("Einplanen", key=tkey, on_change=_toggle_second, args=(module_id, ex["id"], tkey))
        if not on:
            return
        day = exam_prep.planned_day(cfg, module_id, key)
        c1, c2 = st.columns(2)
        task_timer(c1, key, module_id, "2. Durchgang", f"{ex['title']} – 2. Durchgang", f"r2_{ex['id']}")
        label = "2. Durchgang erledigt" + (f" (geplant {WEEKDAYS_SHORT[day.weekday()]} {day:%d.%m.})" if day else "")
        done_button(c2, label, bool(load_todos().get(key)), {"key": key, "module_id": module_id}, f"r2done_{ex['id']}")
        _task_choices(cfg, module_id, ex)
    _feedback(module_id, ex, 2)


def _task_choices(cfg: dict, module_id: str, ex: dict) -> None:
    """Je Aufgabe: Analyse, Stufe im 1. Durchgang, Vorschlag und Auswahl (eigene Wahl = „von dir“)."""
    import pandas as pd

    from utils import second_round

    data = load_module(module_id)
    rows = second_round.rows(cfg, module_id, data, ex)
    if not rows:
        return
    repeat = [r["task"] for r in rows if r["planned"] and r["choice"] == "wiederholen"]
    optional = [r["task"] for r in rows if r["planned"] and r["choice"] == "optional"]
    st.markdown(f"**Aufgaben im Plan** · wiederholen: {task_names.labels_text(data, ex, repeat) or 'keine'} · "
                f"optional: {task_names.labels_text(data, ex, optional) or 'keine'}")
    df = pd.DataFrame([{"Aufgabe": task_names.label(data, ex, r["task"]), "Im Plan": r["planned"], "Analyse": r["analysis"] or "ohne Analyse",
                        "Klausurnähe": r["naehe"] or "–", "1. Durchgang": r["stage"] or "–", "Vorschlag": r["reco"], "Auswahl": r["choice"],
                        "Von dir": r["own"], "Grund": r["grund"], "Minithemen": r["mts"] or "–"} for r in rows])
    ver = st.session_state.get(f"r2t_ver_{ex['id']}", 0)
    edited = st.data_editor(
        df, hide_index=True, width="stretch", key=f"r2t_{ex['id']}_{ver}",
        column_config={"Aufgabe": st.column_config.TextColumn(disabled=True, width=140),
                       "Analyse": st.column_config.TextColumn(disabled=True),
                       "Im Plan": st.column_config.CheckboxColumn(width="small"),
                       "Klausurnähe": st.column_config.TextColumn(disabled=True),
                       "Minithemen": st.column_config.TextColumn(disabled=True, width="medium"),
                       "1. Durchgang": st.column_config.TextColumn(disabled=True),
                       "Vorschlag": st.column_config.TextColumn(disabled=True),
                       "Auswahl": st.column_config.SelectboxColumn(options=list(second_round.CHOICES), required=True),
                       "Von dir": st.column_config.CheckboxColumn(),
                       "Grund": st.column_config.TextColumn(disabled=True, width="large")})
    changed = False
    for r, (_, new) in zip(rows, edited.iterrows()):
        if r["own"] and not new["Von dir"]:
            second_round.set_choice(module_id, ex, r["task"], None)
            changed = True
        elif bool(new["Im Plan"]) != r["planned"]:
            choice = "überspringen" if r["planned"] else "wiederholen" if r["reco"] == "wiederholen" else "optional"
            second_round.set_choice(module_id, ex, r["task"], choice)
            changed = True
        elif new["Auswahl"] != r["choice"] or (new["Von dir"] and not r["own"]):
            second_round.set_choice(module_id, ex, r["task"], new["Auswahl"])
            changed = True
    if changed:
        st.session_state[f"r2t_ver_{ex['id']}"] = ver + 1
        st.rerun()
