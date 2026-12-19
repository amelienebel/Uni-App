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


def _split_section(module_id: str, data: dict, lecs: list[dict]) -> None:
    """Zu große Minithemen teilen: Vorschläge ohne KI, jede Teilung einzeln bestätigen."""
    from utils import split

    cands = split.candidates(data)
    nr = {lec["id"]: lec["nr"] for lec in lecs}
    with st.expander(f"Minithemen teilen ({len(cands)} Vorschläge)", icon=":material/call_split:"):
        if msg := st.session_state.pop(f"split_msg_{module_id}", None):
            st.success(msg)
        show_all = st.toggle("Alle Minithemen zur Auswahl", key=f"split_all_{module_id}")
        pool = [(m, split.reasons(data, m)) for m in topics.minitopics(data)] if show_all else cands
        if not pool:
            return
        labels = {m["id"]: f"V{nr.get(m['lecture_id'], '?')} MT {topics.mt_nr(m)} · {m['title']}"
                  + (f" ({', '.join(r)})" if r else "") for m, r in pool}
        mt_id = st.selectbox("Minithema", list(labels), format_func=labels.get, key=f"split_mt_{module_id}")
        mt = next(m for m, _ in pool if m["id"] == mt_id)
        names = split.themes(data, mt)
        if names:
            st.markdown("**Zeilen in der Analyse:** " + " · ".join(names))
        all_pages = "; ".join(topics.format_pages(s["pages"]) for s in split.norm_slides(mt) if s["pages"])
        st.markdown(f"**Folien:** {all_pages or '–'}")
        n = st.number_input("Anzahl Teile", 2, 6, value=len(split.default_parts(data, mt)),
                            key=f"split_n_{module_id}_{mt_id}")
        parts = split.default_parts(data, mt, int(n))
        out = []
        for i, part in enumerate(parts):
            c1, c2 = st.columns([3, 2])
            title = c1.text_input(f"Teil {i + 1}", part["title"], key=f"split_t_{module_id}_{mt_id}_{n}_{i}")
            pages = "; ".join(topics.format_pages(s["pages"]) for s in part["slides"])
            ptxt = c2.text_input("Folien", pages, key=f"split_p_{module_id}_{mt_id}_{n}_{i}")
            out.append({"title": title, "slides": _parse_part_pages(mt, part, ptxt)})
        if st.button("Teilen", key=f"split_go_{module_id}_{mt_id}", type="primary", icon=":material/call_split:",
                     disabled=any(not p["title"].strip() for p in out)):
            new = split.apply_split(module_id, mt_id, out)
            st.session_state[f"split_msg_{module_id}"] = (
                "Geteilt in " + ", ".join(f"MT {m['nr']}" for m in new) + ".")
            st.rerun()


def _parse_part_pages(mt: dict, part: dict, text: str) -> list[dict]:
    """Folien eines Teils aus dem Feld lesen (gleiche Datei wie im Vorschlag; mehrere Dateien mit „;“)."""
    from utils import split

    docs = [s["doc_id"] for s in split.norm_slides(mt)] or [None]
    chunks = [c for c in text.split(";")]
    out = []
    for i, chunk in enumerate(chunks):
        pages = topics.parse_pages(chunk)
        doc = (part["slides"][i]["doc_id"] if i < len(part["slides"]) else docs[min(i, len(docs) - 1)])
        if pages:
            out.append({"doc_id": doc, "pages": sorted(pages)})
    return out


def _profile_section(cfg: dict, module_id: str, data: dict) -> None:
    """Klausurprofil aus der Analyse (entsteht sonst beim Erzeugen neuer Fragen)."""
    from utils import question_bank

    if not question_bank.profile_source(data):
        return
    stored = (data.get("exam_profile") or {}).get("text", "")
    needs = question_bank.needs_profile(data)
    with st.expander("Klausurprofil" + (" · veraltet" if stored and needs else ""), icon=":material/description:"):
        if stored:
            st.markdown(stored)
        if needs and st.button("Klausurprofil erstellen", key=f"profile_{module_id}", icon=":material/auto_awesome:",
                               disabled=not ai.is_available()):
            with st.spinner("Erstelle das Klausurprofil …"):
                try:
                    question_bank.exam_profile(cfg, module_id, load_module(module_id))
                except ai.AIError as exc:
                    st.error(str(exc))
                    return
            st.rerun()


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
    _profile_section(cfg, module_id, data)

    mts = topics.minitopics(data)
    if not mts:
        return
    _import_section(cfg, module_id, data)
    _split_section(module_id, load_module(module_id), lecs)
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

PRIO_CHOICES = [points.PRIO_LABELS[p] for p in points.PRIOS]
UNASSIGNED = "– nicht zugeordnet –"
IGNORE_LABEL = "ignorieren"
FILTERS = ["Alle", "Name weicht ab", "Nicht gefunden", "Ohne Zeile", "Doppelt", "Ändert sich", "Von mir geändert",
           "Markiert"]


def _mt_labels(cfg: dict, module_id: str, data: dict) -> tuple[dict[str, str], dict[str, str]]:
    """Minithema → „V2 MT 45 · Titel“ (und zurück) für die Zuordnung."""
    from utils import sessions

    by_id = {}
    for lec in sessions.lectures(cfg, module_id, data):
        for m in sorted(topics.minitopics(data, lec["id"], include_excluded=True),
                        key=lambda m: topics._nr_key(m.get("nr"))):
            by_id[m["id"]] = f"V{lec['nr']} MT {topics.mt_nr(m)} · {m['title']}"
    return by_id, {v: k for k, v in by_id.items()}


def _import_section(cfg: dict, module_id: str, data: dict) -> None:
    from utils import analysis_import

    draft = analysis_import.load_draft(data)
    with st.expander("Analyse importieren", icon=":material/upload_file:", expanded=draft is not None):
        up = st.file_uploader("Analyse (Word-Datei)", type=["docx"], key=f"aimp_file_{module_id}")
        c1, c2 = st.columns(2)
        source = None
        if c1.button("Vorschau aus Word-Datei", key=f"aimp_go_{module_id}", disabled=up is None, width="stretch",
                     type="primary"):
            tables, prose = analysis_import.docx_tables(up.getvalue())
            source = analysis_import.classify(tables)
            source["prose"] = prose
        if c2.button("Vorschau aus dem Textfeld", key=f"aimp_txt_{module_id}", width="stretch",
                     disabled=not focus.analysis(data).get("text", "").strip()):
            source = analysis_import.classify(analysis_import.text_tables(focus.analysis(data).get("text", "")))
        if source is not None:
            draft = analysis_import.new_draft(analysis_import.preview(cfg, module_id, data, source))
            analysis_import.save_draft(module_id, draft)
            _bump(module_id)
        if draft:
            _preview(cfg, module_id, load_module(module_id), draft)


def _bump(module_id: str) -> None:
    st.session_state[f"aimp_ver_{module_id}"] = st.session_state.get(f"aimp_ver_{module_id}", 0) + 1


def _hint(r: dict) -> str:
    parts = {"name": "Name weicht ab", "missing": "nicht gefunden", "block": "ohne Zeile (Block)"}.get(r["status"])
    out = [parts] if parts else []
    if r["ignored"]:
        out.append("ignoriert")
    if r["conflict"]:
        out.append("doppelt" + (" · gilt" if r["wins"] else ""))
    if r["changed"]:
        out.append("von mir geändert")
    if r["own"]:
        out.append(f"eigene: {points.PRIO_LABELS[r['own']]}")
    return " · ".join(out)


def _visible(rs: list[dict], flt: str, lec: int | None) -> list[dict]:
    test = {"Alle": lambda r: True, "Name weicht ab": lambda r: r["status"] == "name",
            "Nicht gefunden": lambda r: r["status"] == "missing", "Ohne Zeile": lambda r: r["status"] == "block",
            "Doppelt": lambda r: r["conflict"], "Ändert sich": lambda r: r["take"] and r["old"] != r["prio_now"],
            "Von mir geändert": lambda r: r["changed"], "Markiert": lambda r: r["marked"]}[flt]
    return [r for r in rs if test(r) and (lec is None or r["lec_nr"] == lec)]


def _on_edit(module_id: str, key: str, shown: list[str], to_id: dict[str, str]) -> None:
    from utils import analysis_import

    data = load_module(module_id)
    draft = analysis_import.load_draft(data)
    if not draft:
        return
    items = {it["key"]: it for it in draft["pv"]["items"]}
    for idx, change in ((st.session_state.get(key) or {}).get("edited_rows", {})).items():
        k = shown[int(idx)]
        if "Übernehmen" in change:
            analysis_import.edit(draft, k, take=bool(change["Übernehmen"]))
        if "Markiert" in change:
            analysis_import.edit(draft, k, marked=bool(change["Markiert"]))
        if "Prio" in change and change["Prio"] in BY_PRIO_LABEL:
            analysis_import.edit(draft, k, prio=BY_PRIO_LABEL[change["Prio"]])
        if "Block" in change and change["Block"]:
            analysis_import.edit(draft, k, block=change["Block"])
        if "Zuordnung" in change:
            label = change["Zuordnung"]
            if label == IGNORE_LABEL:
                analysis_import.edit(draft, k, mt_id=analysis_import.IGNORE, take=False)
            elif label in to_id:
                analysis_import.edit(draft, k, mt_id=to_id[label], take=True)
            elif label == UNASSIGNED:
                analysis_import.edit(draft, k, mt_id=items[k]["mt_id"])
        if change.get("Gilt"):
            target = draft["edits"].get(k, {}).get("mt_id", items[k]["mt_id"])
            if target and target != analysis_import.IGNORE:
                analysis_import.set_winner(draft, target, k)
    analysis_import.save_draft(module_id, draft)
    _bump(module_id)


def _preview(cfg: dict, module_id: str, data: dict, draft: dict) -> None:
    from utils import analysis_import

    pv = draft["pv"]
    rs = analysis_import.rows(draft, data)
    by_id, to_id = _mt_labels(cfg, module_id, data)
    with st.container(key="kpis"):
        c = st.columns(5)
        c[0].metric("Übernehmen", sum(1 for r in rs if r["take"] and r["wins"]))
        c[1].metric("Name weicht ab", sum(1 for r in rs if r["status"] == "name"))
        c[2].metric("Nicht gefunden", sum(1 for r in rs if r["status"] == "missing"))
        c[3].metric("Ohne Zeile", sum(1 for r in rs if r["status"] == "block"))
        c[4].metric("Von mir geändert", sum(1 for r in rs if r["changed"]))
    st.caption(f"Analysiert: VL {_ranges(pv['analysed'])}"
               + (f" · ohne Analyse: VL {_ranges(pv['not_analysed'])}" if pv["not_analysed"] else "")
               + f" · {len(pv['blocks'])} Themenblöcke · {len(pv['tasks'])} Übungsaufgaben")
    f1, f2 = st.columns([3, 1])
    flt = f1.segmented_control("Zeigen", FILTERS, default="Alle", key=f"aimp_flt_{module_id}") or "Alle"
    lecs = sorted({r["lec_nr"] for r in rs})
    lec = f2.selectbox("Vorlesung", [None] + lecs, key=f"aimp_lec_{module_id}",
                       format_func=lambda x: "Alle" if x is None else f"VL {x}")
    show = _visible(rs, flt, lec)
    blocks = analysis_import.block_names(data, draft)
    options = [UNASSIGNED, IGNORE_LABEL] + list(by_id.values())
    df = pd.DataFrame([{"Übernehmen": r["take"], "Markiert": r["marked"], "VL": r["lec_nr"], "MT": r["nr"],
                        "Name in der Analyse": r["analysis_name"],
                        "Zuordnung": IGNORE_LABEL if r["ignored"] else by_id.get(r["mt_now"], UNASSIGNED),
                        "Prio": points.PRIO_LABELS[r["prio_now"]], "Block": r["block_now"] or None,
                        "Gilt": r["wins"] if r["conflict"] else None, "Bisher": points.PRIO_LABELS.get(r["old"], "–"),
                        "Hinweis": _hint(r)} for r in show])
    key = f"aimp_ed_{module_id}_{st.session_state.get(f'aimp_ver_{module_id}', 0)}_{flt}_{lec}"
    if len(show):
        st.data_editor(df, key=key, hide_index=True, width="stretch", height=460,
                       disabled=["VL", "MT", "Name in der Analyse", "Bisher", "Hinweis"],
                       on_change=_on_edit, args=(module_id, key, [r["key"] for r in show], to_id),
                       column_config={
                           "Übernehmen": st.column_config.CheckboxColumn(width="small"),
                           "Markiert": st.column_config.CheckboxColumn(width="small"),
                           "VL": st.column_config.NumberColumn(width="small"),
                           "MT": st.column_config.TextColumn(width="small"),
                           "Zuordnung": st.column_config.SelectboxColumn(options=options, width="large"),
                           "Prio": st.column_config.SelectboxColumn(options=PRIO_CHOICES, required=True),
                           "Block": st.column_config.SelectboxColumn(options=blocks),
                           "Gilt": st.column_config.CheckboxColumn(width="small")})
    _selection_buttons(module_id, draft, rs, show)
    _bulk_prio(module_id, draft, rs)
    _assign_panel(cfg, module_id, data, draft, show, by_id)
    c1, c2 = st.columns(2)
    n = sum(1 for r in rs if r["take"] and r["wins"])
    if c1.button(f"Übernehmen ({n})", key=f"aimp_apply_{module_id}", type="primary", width="stretch",
                 disabled=not n):
        n = analysis_import.apply(module_id, draft)
        st.session_state[f"focus_msg_{module_id}"] = ("success", f"Analyse übernommen: {n} Minithemen.")
        st.session_state[f"prio_ver_{module_id}"] = st.session_state.get(f"prio_ver_{module_id}", 0) + 1
        st.rerun()
    with c2.popover("Verwerfen", icon=":material/delete:", width="stretch"):
        if st.button("Vorschau und Änderungen verwerfen", key=f"aimp_drop_{module_id}", type="primary"):
            analysis_import.save_draft(module_id, None)
            st.rerun()
    if pv["unreadable"]:
        with st.expander(f"Nicht lesbare Zeilen ({len(pv['unreadable'])})"):
            st.code("\n".join(pv["unreadable"]), language=None)


def _selection_buttons(module_id: str, draft: dict, rs: list[dict], show: list[dict]) -> None:
    from utils import analysis_import

    def set_take(targets: list[dict], value: bool) -> None:
        for r in targets:
            if r["mt_now"]:
                analysis_import.edit(draft, r["key"], take=value)
        analysis_import.save_draft(module_id, draft)
        _bump(module_id)

    c = st.columns(4)
    if c[0].button("Alle auswählen", key=f"aimp_all_{module_id}", width="stretch"):
        set_take(rs, True)
        st.rerun()
    if c[1].button("Alle abwählen", key=f"aimp_none_{module_id}", width="stretch"):
        set_take(rs, False)
        st.rerun()
    if c[2].button("Alle sichtbaren auswählen", key=f"aimp_vis_{module_id}", width="stretch"):
        set_take(show, True)
        st.rerun()
    if c[3].button("Sichtbare abwählen", key=f"aimp_visno_{module_id}", width="stretch"):
        set_take(show, False)
        st.rerun()


def _bulk_prio(module_id: str, draft: dict, rs: list[dict]) -> None:
    from utils import analysis_import

    marked = [r for r in rs if r["marked"]]
    c1, c2, c3 = st.columns([2, 2, 2], vertical_alignment="bottom")
    prio = c1.selectbox(f"Priorität für markierte Zeilen ({len(marked)})", PRIO_CHOICES,
                        key=f"aimp_bulkp_{module_id}")
    if c2.button("Zuweisen", key=f"aimp_bulk_{module_id}", width="stretch", disabled=not marked):
        for r in marked:
            analysis_import.edit(draft, r["key"], prio=BY_PRIO_LABEL[prio])
        analysis_import.save_draft(module_id, draft)
        _bump(module_id)
        st.rerun()
    if c3.button("Markierung aufheben", key=f"aimp_unmark_{module_id}", width="stretch", disabled=not marked):
        for r in marked:
            analysis_import.edit(draft, r["key"], marked=False)
        analysis_import.save_draft(module_id, draft)
        _bump(module_id)
        st.rerun()


def _assign_panel(cfg: dict, module_id: str, data: dict, draft: dict, show: list[dict],
                  by_id: dict[str, str]) -> None:
    """Zuordnung mit Suche, gefiltert nach Vorlesung (für „Name weicht ab“, „Nicht gefunden“, „Ohne Zeile“)."""
    from utils import analysis_import, sessions

    if not show:
        return
    with st.expander("Zuordnung ändern", icon=":material/link:"):
        labels = {r["key"]: f"V{r['lec_nr']} MT {r['nr']} · {r['analysis_name'] or by_id.get(r['mt_id'], '')}"
                  for r in show}
        key = st.selectbox("Zeile", list(labels), format_func=labels.get, key=f"aimp_row_{module_id}")
        row = next(r for r in show if r["key"] == key)
        lecs = {lec["nr"]: lec for lec in sessions.lectures(cfg, module_id, data) if topics.minitopics(
            data, lec["id"], include_excluded=True)}
        nrs = sorted(lecs)
        lec_nr = st.selectbox("Vorlesung", nrs, index=nrs.index(row["lec_nr"]) if row["lec_nr"] in nrs else 0,
                              format_func=lambda n: f"VL {n}", key=f"aimp_alec_{module_id}_{key}")
        mts = sorted(topics.minitopics(data, lecs[lec_nr]["id"], include_excluded=True),
                     key=lambda m: topics._nr_key(m.get("nr"))) if lecs else []
        choice = st.selectbox("Minithema", [IGNORE_LABEL] + [m["id"] for m in mts], key=f"aimp_amt_{module_id}_{key}",
                              format_func=lambda i: i if i == IGNORE_LABEL else by_id.get(i, i),
                              index=1 + [m["id"] for m in mts].index(row["mt_now"])
                              if row["mt_now"] in [m["id"] for m in mts] else 0)
        if st.button("Zuordnen", key=f"aimp_assign_{module_id}", type="primary"):
            if choice == IGNORE_LABEL:
                analysis_import.edit(draft, key, mt_id=analysis_import.IGNORE, take=False)
            else:
                analysis_import.edit(draft, key, mt_id=choice, take=True)
            analysis_import.save_draft(module_id, draft)
            _bump(module_id)
            st.rerun()
