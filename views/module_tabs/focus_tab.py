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


def _priority_table(module_id: str, data: dict, mts: list[dict], lecs: list[dict]) -> None:
    cfg = points.config()
    counts = {p: 0 for p in points.PRIOS}
    for m in mts:
        counts[points.priority(data, m)] += 1
    st.caption(" · ".join(f"{points.PRIO_LABELS[p]} {n}" for p, n in counts.items()))
    nr = {lec["id"]: lec["nr"] for lec in lecs}
    rows = []
    for m in mts:
        e = points.prio_entry(data, m["id"])
        analysis = e.get("analysis") or e.get("block")
        rows.append({"id": m["id"], "VL": nr.get(m["lecture_id"]), "Thema": m["topic"], "Minithema": m["title"],
                     "Analyse": (points.PRIO_LABELS.get(analysis, "–")
                                 + (" (Fokus)" if analysis and e.get("source") == "fokus" else "")),
                     "Eigene": points.PRIO_LABELS.get(e.get("own"), "–"),
                     "Punkte": f"{mastery.points(data, m)}/{points.target(data, m, cfg)}"})
    df = pd.DataFrame([{k: v for k, v in r.items() if k != "id"} for r in rows])
    key = f"prio_ed_{module_id}_{st.session_state.get(f'prio_ver_{module_id}', 0)}"
    st.data_editor(df, key=key, hide_index=True, width="stretch",
                   disabled=["VL", "Thema", "Minithema", "Analyse", "Punkte"],
                   on_change=_apply_prio, args=(module_id, key, rows),
                   column_config={"VL": st.column_config.NumberColumn(width="small"),
                                  "Eigene": st.column_config.SelectboxColumn(options=OWN_OPTIONS, required=True),
                                  "Punkte": st.column_config.TextColumn(width="small")})
