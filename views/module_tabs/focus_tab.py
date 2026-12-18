"""Modul-Reiter „Priorität“ (früher „Fokus“): Analyse-Text und je Minithema die Priorität.
Neues Punktesystem (Teil 2): Analyse-Priorität + eigene Priorität; vorher der alte Fokus (bleibt für „Rückgängig“)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from utils import ai, focus, mastery, points, sessions, topics
from utils.storage import load_module, save_module

LABELS = list(focus.LEVELS.values())
BY_LABEL = {v: k for k, v in focus.LEVELS.items()}


def _apply_edits(module_id: str, key: str, rows: list[dict]) -> None:
    """Callback des Editors: geänderte Stufen als „von dir“ speichern, abgewählte „Von dir“ zurücksetzen."""
    edits = (st.session_state.get(key) or {}).get("edited_rows", {})
    for idx, change in edits.items():
        row = rows[int(idx)]
        if "Fokus" in change and BY_LABEL.get(change["Fokus"]) and BY_LABEL[change["Fokus"]] != row["level"]:
            focus.set_level(module_id, row["id"], BY_LABEL[change["Fokus"]])
        elif change.get("Von dir") is False and row["user"]:
            focus.reset_level(module_id, row["id"])
        elif change.get("Von dir") is True and not row["user"]:
            focus.set_level(module_id, row["id"], row["level"])
    st.session_state[f"focus_ver_{module_id}"] = st.session_state.get(f"focus_ver_{module_id}", 0) + 1


def render(cfg: dict, module: dict, lecs: list[dict]) -> None:
    module_id = module["id"]
    data = load_module(module_id)
    if msg := st.session_state.pop(f"focus_msg_{module_id}", None):
        getattr(st, msg[0])(msg[1])
    current = focus.analysis(data).get("text", "")
    with st.form(f"focus_form_{module_id}"):
        text = st.text_area("Analyse", current, height=320,
                            placeholder="Altklausuren: …\nAufgabenblätter: …\nVorlesung: …")
        if st.form_submit_button("Speichern", type="primary", icon=":material/save:"):
            focus.save_analysis(module_id, text)
            st.rerun()

    mts = topics.minitopics(data)
    if not mts:
        return
    _import_section(cfg, module_id, data)
    data = load_module(module_id)
    if points.active(data):
        _priority_table(module_id, data, mts, lecs)
        return
    needs = focus.needs_suggestion(data)
    c1, c2 = st.columns([2, 3], vertical_alignment="center")
    if c1.button("Fokus aus Analyse vorschlagen", key=f"focus_ai_{module_id}", icon=":material/auto_awesome:",
                 type="primary" if needs else "secondary", disabled=not needs or not ai.is_available(),
                 width="stretch"):
        with st.spinner("Ordne die Minithemen deiner Analyse zu …"):
            try:
                n = focus.suggest(module_id, sessions.lec_names(lecs))
                st.session_state[f"focus_msg_{module_id}"] = ("success", f"Fokus vorgeschlagen – {n} Stufen geändert.")
            except ai.AIError as exc:
                st.session_state[f"focus_msg_{module_id}"] = ("error", str(exc))
        st.session_state[f"focus_ver_{module_id}"] = st.session_state.get(f"focus_ver_{module_id}", 0) + 1
        st.rerun()
    c2.caption(" · ".join(f"{focus.LEVELS[lv]} {n}" for lv, n in focus.counts(data, mts).items()))

    nr = {lec["id"]: lec["nr"] for lec in lecs}
    rows = [{"id": m["id"], "level": focus.level(data, m), "user": focus.by_user(data, m["id"]),
             "VL": nr.get(m["lecture_id"]), "Thema": m["topic"], "Minithema": m["title"]} for m in mts]
    df = pd.DataFrame([{"VL": r["VL"], "Thema": r["Thema"], "Minithema": r["Minithema"],
                        "Fokus": focus.LEVELS[r["level"]], "Von dir": r["user"]} for r in rows])
    key = f"focus_ed_{module_id}_{st.session_state.get(f'focus_ver_{module_id}', 0)}"
    st.data_editor(df, key=key, hide_index=True, width="stretch", disabled=["VL", "Thema", "Minithema"],
                   on_change=_apply_edits, args=(module_id, key, rows),
                   column_config={"VL": st.column_config.NumberColumn(width="small"),
                                  "Fokus": st.column_config.SelectboxColumn(options=LABELS, required=True),
                                  "Von dir": st.column_config.CheckboxColumn(width="small")})


OWN_OPTIONS = ["–"] + [points.PRIO_LABELS[p] for p in points.PRIOS]
BY_PRIO_LABEL = {v: k for k, v in points.PRIO_LABELS.items()}


def set_own(module_id: str, mt_id: str, prio: str | None) -> None:
    data = load_module(module_id)
    entry = data.setdefault("priority", {}).setdefault(mt_id, {})
    if prio in points.PRIOS:
        entry["own"] = prio
    else:
        entry.pop("own", None)
    save_module(module_id)


def _apply_prio(module_id: str, key: str, rows: list[dict]) -> None:
    for idx, change in ((st.session_state.get(key) or {}).get("edited_rows", {})).items():
        if "Eigene" in change:
            set_own(module_id, rows[int(idx)]["id"], BY_PRIO_LABEL.get(change["Eigene"]))
    st.session_state[f"prio_ver_{module_id}"] = st.session_state.get(f"prio_ver_{module_id}", 0) + 1


def _analysis_state(data: dict, lecs: list[dict]) -> str:
    done = {lec["nr"] for lec in lecs if any(points.prio_entry(data, m["id"]).get("source") == "analyse"
                                             for m in topics.minitopics(data, lec["id"]))}
    with_mts = [lec["nr"] for lec in lecs if topics.minitopics(data, lec["id"])]
    if not done:
        return "Ohne Analyse"
    rest = [n for n in with_mts if n not in done]
    return f"Analysiert: VL {_ranges(sorted(done))}" + (f" · nicht analysiert: VL {_ranges(rest)}" if rest else "")


def _ranges(nums: list[int]) -> str:
    out, start, prev = [], None, None
    for n in nums:
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append(f"{start}–{prev}" if prev > start else str(start))
            start = prev = n
    if start is not None:
        out.append(f"{start}–{prev}" if prev > start else str(start))
    return ", ".join(out)


def _priority_table(module_id: str, data: dict, mts: list[dict], lecs: list[dict]) -> None:
    cfg = points.config()
    counts = {p: 0 for p in points.PRIOS}
    for m in mts:
        counts[points.priority(data, m)] += 1
    st.caption(_analysis_state(data, lecs) + " · "
               + " · ".join(f"{points.PRIO_LABELS[p]} {n}" for p, n in counts.items()))
    nr = {lec["id"]: lec["nr"] for lec in lecs}
    rows = []
    for m in mts:
        e = points.prio_entry(data, m["id"])
        analysis = e.get("analysis")
        label = points.PRIO_LABELS.get(analysis, "ohne Analyse")
        if analysis and e.get("source") == "fokus":
            label += " (Fokus)"
        elif e.get("from_block"):
            label += " (Block)"
        rows.append({"id": m["id"], "VL": nr.get(m["lecture_id"]), "MT": topics.mt_nr(m), "Minithema": m["title"],
                     "Block": e.get("block", ""), "Analyse": label,
                     "Eigene": points.PRIO_LABELS.get(e.get("own"), "–"),
                     "Punkte": f"{mastery.points(data, m)}/{points.target(data, m, cfg)}",
                     "Beleg": e.get("beleg", "")})
    df = pd.DataFrame([{k: v for k, v in r.items() if k != "id"} for r in rows])
    key = f"prio_ed_{module_id}_{st.session_state.get(f'prio_ver_{module_id}', 0)}"
    st.data_editor(df, key=key, hide_index=True, width="stretch",
                   disabled=["VL", "MT", "Minithema", "Block", "Analyse", "Punkte", "Beleg"],
                   on_change=_apply_prio, args=(module_id, key, rows),
                   column_config={"VL": st.column_config.NumberColumn(width="small"),
                                  "MT": st.column_config.TextColumn(width="small"),
                                  "Eigene": st.column_config.SelectboxColumn(options=OWN_OPTIONS, required=True),
                                  "Punkte": st.column_config.TextColumn(width="small")})


# ---------------------------------------------------------------------------
# Import der Analyse (ohne KI) mit Vorschau
# ---------------------------------------------------------------------------

def _import_section(cfg: dict, module_id: str, data: dict) -> None:
    from utils import analysis_import

    pv_key = f"aimp_pv_{module_id}"
    with st.expander("Analyse importieren", icon=":material/upload_file:", expanded=pv_key in st.session_state):
        up = st.file_uploader("Analyse (Word-Datei)", type=["docx"], key=f"aimp_file_{module_id}")
        c1, c2 = st.columns(2)
        source = None
        if c1.button("Vorschau aus Word-Datei", key=f"aimp_go_{module_id}", disabled=up is None, width="stretch",
                     type="primary"):
            tables, _ = analysis_import.docx_tables(up.getvalue())
            source = analysis_import.classify(tables)
        if c2.button("Vorschau aus dem Textfeld", key=f"aimp_txt_{module_id}", width="stretch",
                     disabled=not focus.analysis(data).get("text", "").strip()):
            source = analysis_import.classify(analysis_import.text_tables(focus.analysis(data).get("text", "")))
        if source is not None:
            st.session_state[pv_key] = analysis_import.preview(cfg, module_id, data, source)
            st.session_state[f"aimp_ver_{module_id}"] = st.session_state.get(f"aimp_ver_{module_id}", 0) + 1
        pv = st.session_state.get(pv_key)
        if pv:
            _preview(module_id, pv)


def _preview(module_id: str, pv: dict) -> None:
    from utils import analysis_import

    rows = pv["rows"]
    deviating = sum(1 for r in rows if not r["matches"] and not r["from_block"])
    changes = sum(1 for r in rows if r["old"] != r["prio"])
    with st.container(key="kpis"):
        c = st.columns(5)
        c[0].metric("Minithemen", len(rows))
        c[1].metric("Ändern sich", changes)
        c[2].metric("Name weicht ab", deviating)
        c[3].metric("Ohne Zeile", sum(1 for r in rows if r["from_block"]))
        c[4].metric("Nicht gefunden", len(pv["missing"]))
    st.caption(f"Analysiert: VL {_ranges(pv['analysed'])}"
               + (f" · ohne Analyse: VL {_ranges(pv['not_analysed'])}" if pv["not_analysed"] else "")
               + f" · {len(pv['blocks'])} Themenblöcke · {len(pv['tasks'])} Übungsaufgaben")
    flt = st.segmented_control("Zeigen", ["Alle", "Name weicht ab", "Ohne Zeile", "Widersprüchlich", "Ändert sich"],
                               default="Alle", key=f"aimp_flt_{module_id}") or "Alle"

    def hint(r: dict) -> str:
        parts = []
        if r["from_block"]:
            parts.append("ohne Zeile (Block)")
        elif not r["matches"]:
            parts.append("Name weicht ab")
        if r["conflict"]:
            parts.append("mehrere Zeilen")
        if r["own"]:
            parts.append(f"eigene: {points.PRIO_LABELS[r['own']]}")
        return " · ".join(parts)

    show = [r for r in rows if flt == "Alle" or (flt == "Name weicht ab" and not r["matches"] and not r["from_block"])
            or (flt == "Ohne Zeile" and r["from_block"]) or (flt == "Widersprüchlich" and r["conflict"])
            or (flt == "Ändert sich" and r["old"] != r["prio"])]
    take_key = f"aimp_take_{module_id}"
    if take_key not in st.session_state or st.session_state.get(f"{take_key}_ver") != \
            st.session_state.get(f"aimp_ver_{module_id}"):
        st.session_state[take_key] = {r["mt"]["id"] for r in rows if analysis_import.default_take(r)}
        st.session_state[f"{take_key}_ver"] = st.session_state.get(f"aimp_ver_{module_id}")
    take: set[str] = st.session_state[take_key]
    df = pd.DataFrame([{"Übernehmen": r["mt"]["id"] in take, "VL": r["lec_nr"], "MT": r["nr"],
                        "Name in der Analyse": r["analysis_name"], "Name in der App": r["mt"]["title"],
                        "Hinweis": hint(r), "Bisher": points.PRIO_LABELS.get(r["old"], "–"),
                        "Neu": points.PRIO_LABELS[r["prio"]], "Block": r["block"]} for r in show])
    key = (f"aimp_ed_{module_id}_{st.session_state.get(f'aimp_ver_{module_id}', 0)}_{flt}_"
           f"{st.session_state.get(f'aimp_sel_{module_id}', 0)}")
    edited = st.data_editor(df, key=key, hide_index=True, width="stretch", height=420,
                            disabled=[c for c in df.columns if c != "Übernehmen"],
                            column_config={"VL": st.column_config.NumberColumn(width="small"),
                                           "MT": st.column_config.TextColumn(width="small"),
                                           "Übernehmen": st.column_config.CheckboxColumn(width="small")})
    for r, flag in zip(show, edited["Übernehmen"].tolist() if len(show) else []):
        (take.add if flag else take.discard)(r["mt"]["id"])
    c1, c2, c3 = st.columns(3)
    if c1.button("Alle angezeigten auswählen", key=f"aimp_all_{module_id}", width="stretch"):
        take.update(r["mt"]["id"] for r in show)
        st.session_state[f"aimp_sel_{module_id}"] = st.session_state.get(f"aimp_sel_{module_id}", 0) + 1
        st.rerun()
    if c2.button("Keine angezeigten", key=f"aimp_none_{module_id}", width="stretch"):
        take.difference_update(r["mt"]["id"] for r in show)
        st.session_state[f"aimp_sel_{module_id}"] = st.session_state.get(f"aimp_sel_{module_id}", 0) + 1
        st.rerun()
    if c3.button(f"Übernehmen ({len(take)})", key=f"aimp_apply_{module_id}", type="primary", width="stretch",
                 disabled=not take):
        n = analysis_import.apply(module_id, pv, set(take))
        st.session_state.pop(f"aimp_pv_{module_id}", None)
        st.session_state[f"focus_msg_{module_id}"] = ("success", f"Analyse übernommen: {n} Minithemen.")
        st.session_state[f"prio_ver_{module_id}"] = st.session_state.get(f"prio_ver_{module_id}", 0) + 1
        st.rerun()
    if pv["unreadable"]:
        with st.expander(f"Nicht lesbare Zeilen ({len(pv['unreadable'])})"):
            st.code("\n".join(pv["unreadable"]), language=None)
    if pv["missing"]:
        with st.expander(f"Ohne passendes Minithema ({len(pv['missing'])})"):
            st.code("\n".join(pv["missing"]), language=None)
