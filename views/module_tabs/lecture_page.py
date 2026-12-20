"""Seite einer einzelnen Vorlesung: Dateien, Vorbereiten, Nachbereiten, Lernen."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import streamlit as st

from utils import ai, planner, script, textbook
from utils.config import WEEKDAYS, get_module, load_config
from utils.learning import (pending_figures, read_pages_visual, run_analysis, script_docs,
                            unit_material)
from utils.pdf_parser import figure_pages, render_page
from utils.storage import (IMAGE_TYPES, abs_data_path, chapter_label, delete_data_file, get_notes, load_module,
                           load_todos, now_iso, read_data_file, save_module, save_todos, save_upload)
from utils.units import has_notes, lecture_notes, related_exercises, short_label, unit_cards, unit_docs
from views.common import (LECTURE_TAB, ai_hint, done_button, lecture_tabs, open_unit, render_formula, task_timer,
                          toggle_todo)
from views import quiz_center
from views.module_tabs import exams, nacharbeiten, study, tutor
from views.module_tabs.files import file_list, show_messages, uploader


def _status_toggle(module_id: str, lec: dict, field: str, widget_key: str) -> None:
    todo = {"key": planner.lecture_key(module_id, lec["date"], field), "module_id": module_id,
            "chapter_id": lec.get("chapter_id"), "sync": field}
    toggle_todo(todo, widget_key)


def _set_done(module_id: str, lec: dict, field: str) -> None:
    state = load_todos()
    state[planner.lecture_key(module_id, lec["date"], field)] = True
    save_todos()
    data = load_module(module_id)
    planner.sync_chapter_status(get_module(load_config(), module_id), data, lec.get("chapter_id"), field, state)
    save_module(module_id)


def _header(cfg: dict, module_id: str, lec: dict, lecs: list[dict], exs: list[dict]) -> None:
    module = get_module(cfg, module_id)
    data = load_module(module_id)
    nav = st.columns([2, 1, 1])
    nav[0].button("Zum Ablauf", key=f"back_{lec['id']}", on_click=open_unit, args=(module_id, None))
    idx = lecs.index(lec)
    if idx > 0:
        nav[1].button("vorige VL", icon=":material/chevron_left:", key=f"prev_{lec['id']}", on_click=open_unit, args=(module_id, lecs[idx - 1]["id"]),
                      width="stretch")
    if idx < len(lecs) - 1:
        nav[2].button("nächste VL", icon=":material/chevron_right:", key=f"next_{lec['id']}", on_click=open_unit,
                      args=(module_id, lecs[idx + 1]["id"]), width="stretch")

    slot = {} if lec.get("self_study") else next((s for s in module["schedule"] if s.get("type") == "Vorlesung"
                                                  and int(s.get("weekday", -1)) == lec["date"].weekday()), {})
    when = "Selbststudium" if lec.get("self_study") else f"{WEEKDAYS[lec['date'].weekday()]}, {lec['date']:%d.%m.%Y}"
    if slot:
        when += f" · {slot.get('start', '')}–{slot.get('end', '')} · {slot.get('room', '')}"
    st.markdown(f"## :material/co_present: {'Einheit' if lec.get('self_study') else 'Vorlesung'} {lec['nr']}: "
                f"{lec['topic']}")
    st.caption(when + (f" · {chapter_label(data, lec['chapter_id'])}" if lec.get("chapter_id") else "")
               + (" · vorlesungsfrei" if lec["is_break"] else ""))

    state = load_todos()
    if planner.LEARNING_V2:  # Lernzeit direkt hier – gleicher Schlüssel wie das To-do „nacharbeiten (inkl. Upload)“
        field = planner.nacharbeit_field(data, lec) if planner.QUIZ_REPLACES_CHECKS else \
            "nacharbeit" if state.get(planner.lecture_key(module_id, lec["date"], "nachbereitet")) else "nachbereitet"
        task_timer(st.columns([1, 2])[0], planner.lecture_key(module_id, lec["date"], field), module_id,
                   "Nacharbeit" if planner.QUIZ_REPLACES_CHECKS or field == "nacharbeit" else "Upload",
                   f"Vorlesung {lec['nr']}: {lec['topic']}", f"lp_{lec['id']}")
    c1, c2 = st.columns(2)
    prep, review = planner.prep_due(module, lec["date"]), planner.review_due(module, lec["date"])
    review_label = (f"{'Upload erledigt' if planner.LEARNING_V2 else 'Nachbereitet'} "
                    f"(bis {WEEKDAYS[review.weekday()][:2]} {review:%d.%m.})")
    checks = [(c1, "vorbereitet", f"Vorbereitet (bis {WEEKDAYS[prep.weekday()][:2]} {prep:%d.%m.})"),
              (c2, "nachbereitet", review_label)] if planner.PREP_ENABLED else [(c1, "nachbereitet", review_label)]
    for col, field, label in checks:
        wkey = f"lst_{field}_{module_id}_{lec['id']}"
        done_button(col, label, bool(state.get(planner.lecture_key(module_id, lec["date"], field))), None, wkey,
                    callback=_status_toggle, args=(module_id, lec, field, wkey))

    if planner.LEARNING_V2:
        from views import progress

        progress.step_buttons(module_id, lec, progress.lecture_steps(cfg, module, data, lec, exs, state),
                              key=f"lp_{lec['id'].replace(':', '_')}")
    related = related_exercises(lec, exs)
    if related:
        st.markdown("**Zugehörige Übungen:**")
        for ex in related:
            done = bool(state.get(ex["plan_key"]))
            st.button(f"{short_label(ex)} – {ex['title']}", key=f"toex_{lec['id']}_{ex['id']}",
                      icon=":material/check_circle:" if done else ":material/radio_button_unchecked:",
                      type="tertiary", on_click=open_unit, args=(module_id, ex["id"]))


def _files_tab(cfg: dict, module_id: str, lec: dict, exs: list[dict], all_units: list[dict]) -> None:
    data = load_module(module_id)
    uploader(cfg, module_id, lec, "folien", "Folien hochladen (PDF)",
             key=f"fol_{lec['id']}", analyse=True)
    docs = unit_docs(data, lec)
    file_list(module_id, docs, key=lec["id"], all_units=all_units,
              empty="Noch keine Folien für diese Vorlesung.")
    with st.expander("Weitere Unterlagen (Skript, Literatur …)"):
        uploader(cfg, module_id, lec, "skript", "Skript / Literatur (PDF)", key=f"skr_{lec['id']}")
    for ex in related_exercises(lec, exs):
        ex_docs = unit_docs(data, ex)
        st.markdown(f"**{short_label(ex)} – {ex['title']}**")
        file_list(module_id, ex_docs, key=f"{lec['id']}_{ex['id']}", empty="Noch keine Dateien zur Übung.")
    if not planner.LEARNING_V2:  # Lehrbuch ergänzt nur Karten und Tutor (beides gibt es im neuen System nicht)
        _book_chapters(module_id, data, lec)


def _save_book(module_id: str, lec_id: str, widget_key: str) -> None:
    data = load_module(module_id)
    data.setdefault("lecture_book", {})[lec_id] = sorted(st.session_state[widget_key])
    save_module(module_id)


def _book_chapters(module_id: str, data: dict, lec: dict) -> None:
    """Welche Lehrbuch-Kapitel ergänzen diese Vorlesung (Karteikarten & Tutor)?"""
    docs = textbook.book_docs(data)
    if not docs:
        return
    available = sorted({d["book_chapter"] for d in docs if d.get("book_chapter")})
    chosen = [c for c in textbook.lecture_chapters(data, lec) if c in available]
    wkey = f"book_sel_{lec['id']}"
    st.session_state[wkey] = chosen
    st.markdown("**:material/menu_book: Lehrbuch** – ergänzt Karteikarten und Tutor")
    st.multiselect("Buchkapitel zu dieser Vorlesung", available, key=wkey, on_change=_save_book,
                   args=(module_id, lec["id"], wkey), format_func=lambda n: f"Kapitel {n}",
                   placeholder="Kein Buchkapitel zugeordnet")


def _ensure_figure_pages(module_id: str, doc: dict) -> None:
    if "figure_pages" not in doc:  # ältere Uploads: einmalig nachträglich prüfen
        try:
            doc["figure_pages"] = figure_pages(read_data_file(doc["path"]))
        except (OSError, ValueError):
            doc["figure_pages"] = []
        save_module(module_id)


def _run(cfg: dict, module_id: str, job, spinner: str) -> None:
    with st.spinner(spinner):
        try:
            st.session_state[f"upmsg_{module_id}"] = [("success", job())]
        except ai.AIError as exc:
            st.session_state[f"upmsg_{module_id}"] = [("error", str(exc))]
    st.rerun()


def _figure_pages(cfg: dict, module_id: str, doc: dict) -> None:
    """Seiten mit Abbildungen nennen – die Studentin entscheidet, welche (teurer) genau gelesen werden.
    Die Vorbereitung entsteht erst nach dieser Entscheidung."""
    if doc.get("kind") == "image":
        return
    _ensure_figure_pages(module_id, doc)
    pending = pending_figures(doc)
    if doc.get("visual_pages"):
        st.caption(f"Genau gelesen: Seite(n) {', '.join(map(str, doc['visual_pages']))}")
    if not pending:
        return
    has_prep = bool(doc.get("analysis"))
    with st.container(border=True, key=f"figbox_{doc['id']}"):
        st.markdown(f":material/image: **Auf {len(pending)} Seite(n) kann ich die Abbildungen nicht sehen:** "
                    f"{', '.join(map(str, pending))}")
        wkey = f"figsel_{doc['id']}"
        chosen = st.multiselect("Welche Seiten soll ich genau lesen?", pending, default=pending, key=wkey,
                                format_func=lambda p: f"Seite {p}")
        verb = "aktualisieren" if has_prep else "erstellen"
        c1, c2 = st.columns([3, 2])

        def skip(pages: list[int]) -> None:
            doc["skipped_figures"] = sorted(set(doc.get("skipped_figures", [])) | set(pages))
            save_module(module_id)

        if c1.button(f"Genau lesen & Vorbereitung {verb}", key=f"figgo_{doc['id']}",
                     type="primary", disabled=not chosen or not ai.is_available()):
            skip([p for p in pending if p not in chosen])
            _run(cfg, module_id, lambda: read_pages_visual(cfg, module_id, doc, chosen),
                 f"Lese {len(chosen)} Seite(n) genau und erstelle die Vorbereitung …")
        if c2.button("Keine genau lesen" + ("" if has_prep else " – Vorbereitung erstellen"), key=f"figno_{doc['id']}"):
            skip(pending)
            if has_prep:
                st.rerun()
            _run(cfg, module_id, lambda: run_analysis(cfg, module_id, doc), "Erstelle Vorbereitung …")


@st.cache_data(show_spinner=False, max_entries=60)
def _page_png(path: str, page: int) -> bytes | None:
    return render_page(read_data_file(path), page, scale=0.9)


def _page_previews(doc: dict, pages: list[int]) -> None:
    """Folien, deren Abbildungen ich nicht direkt lesen kann, als Bild zeigen."""
    if not pages:
        return
    cols = st.columns(3)
    for n, page in enumerate(pages):
        with cols[n % 3]:
            try:
                png = _page_png(doc["path"], page)
            except Exception:  # noqa: BLE001
                png = None
            if png:
                st.image(png, caption=f"Seite {page}", width="stretch")
            else:
                st.caption(f"Seite {page} (Vorschau nicht möglich)")


def _exact_read(cfg: dict, module_id: str, lec: dict) -> bool:
    """Seiten für Karten, Quiz und Übungsaufgaben genau lesen lassen – auch ohne Vorbereitung.
    Gibt zurück, ob es noch Seiten zur Auswahl gab."""
    data = load_module(module_id)
    docs = [d for d in unit_docs(data, lec) if d.get("kind") != "image" and d.get("path")
            and d["doc_type"] != script.DOC_TYPE and d.get("text_source") != "ki-genau"]
    shown = False
    for doc in docs:
        _ensure_figure_pages(module_id, doc)
        done = set(doc.get("visual_pages", []))
        options = [p for p in range(1, doc.get("n_pages", 0) + 1) if p not in done]
        pending = pending_figures(doc)
        if not options:
            continue
        shown = True
        box = (st.container(border=True, key=f"exbox_{doc['id']}") if pending
               else st.expander(f"Seiten genau lesen – {doc['filename']}", icon=":material/image_search:"))
        with box:
            if pending:
                st.markdown(f":material/image: **{doc['filename']}: Auf {len(pending)} Seite(n) kann ich die "
                            f"Abbildungen nicht sehen:** {', '.join(map(str, pending))}")
            if done:
                st.caption(f"Genau gelesen: Seite(n) {', '.join(map(str, sorted(done)))}")
            _page_previews(doc, pending)
            chosen = st.multiselect("Welche Seiten soll ich genau lesen?", options, default=pending,
                                    key=f"exsel_{doc['id']}", format_func=lambda p: f"Seite {p}")
            c1, c2 = st.columns([3, 2])
            if c1.button("Genau lesen",
                         key=f"exgo_{doc['id']}", type="primary", disabled=not chosen or not ai.is_available()):
                doc["skipped_figures"] = sorted(set(doc.get("skipped_figures", [])) | (set(pending) - set(chosen)))
                save_module(module_id)
                _run(cfg, module_id, lambda doc=doc: read_pages_visual(
                    cfg, module_id, doc, chosen, update_prep=bool(doc.get("analysis"))),
                     f"Lese {len(chosen)} Seite(n) genau …")
            if pending and c2.button("Keine genau lesen", key=f"exno_{doc['id']}"):
                doc["skipped_figures"] = sorted(set(doc.get("skipped_figures", [])) | set(pending))
                save_module(module_id)
                st.rerun()
    return shown


def _cell(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").strip() or "–"


def _check_questions(doc: dict, questions: list[dict]) -> None:
    """Pre-Check im alten Format (Frage + Musterantwort)."""
    st.markdown("#### :material/quiz: Pre-Check: Verständnisfragen")
    for i, q in enumerate(questions[:3], start=1):
        st.markdown(f"**{i}. {q['question']}**")
        st.text_area("Deine Antwort", key=f"cq_{doc['id']}_{i}", height=70, label_visibility="collapsed",
                     placeholder="Erst selbst antworten, dann auflösen …")
        with st.expander("Lösung anzeigen"):
            st.markdown(q["answer"])


def _prep_quiz(doc: dict, questions: list[dict]) -> None:
    st.markdown(f"#### :material/quiz: Quiz: {len(questions)} Fragen zum Selbsttest")
    store = st.session_state.setdefault(f"prepquiz_{doc['id']}", {})
    for i, q in enumerate(questions, start=1):
        if quiz_center.question_card(q, f"pq_{doc['id']}_{i}", store, title=f"Frage {i}"):
            st.rerun()
    graded = [r for r in store.values() if r["correct"] is not None]
    if graded:
        st.caption(f"{sum(r['correct'] for r in graded)} von {len(graded)} richtig")


def _prep_view(doc: dict, analysis: dict) -> None:
    """Scannbare Vorbereitung: Must-Watch, Kernkonzepte als Tabelle mit Folien, Pre-Check-Fragen."""
    page = "S." if doc["doc_type"] == script.DOC_TYPE else "Folie"
    if analysis.get("must_watch"):
        with st.container(border=True, key=f"nextbox_mw_{doc['id']}"):
            st.markdown("#### :material/star: Must-Watch: vor der Vorlesung ansehen")
            st.markdown("\n".join(f"- **{page} {m['slides']}** · {m['topic']} – {m['why']}"
                                   for m in analysis["must_watch"]))
    rows = analysis.get("concept_table", [])
    if rows:
        st.markdown("#### :material/table: Kernkonzepte")
        st.markdown(f"| {page} | Kernbegriff / Formel | Kurzerklärung | Worauf achten? |\n|---|---|---|---|\n" + "\n".join(
            f"| {_cell(r['slides'])} | **{_cell(r['term'])}** | {_cell(r['short'])} | {_cell(r['watch_out'])} |"
            for r in rows))
    if analysis.get("summary"):
        with st.expander("Zusammenfassung entlang der " + ("Seiten" if page == "S." else "Folien")):
            st.markdown(analysis["summary"])
    if analysis.get("formulas"):
        with st.expander(f"Formeln auf den Folien ({len(analysis['formulas'])})"):
            st.caption("In die Formelsammlung kommen sie erst, wenn du sie unter „Formeln & Notizen“ bestätigst.")
            for f in analysis["formulas"]:
                render_formula(f)
    if analysis.get("quiz"):
        _prep_quiz(doc, analysis["quiz"])
    elif analysis.get("check_questions"):
        _check_questions(doc, analysis["check_questions"])


def _old_prep_view(doc: dict, analysis: dict) -> None:
    """Zusammenfassungen im alten Format (vor der Tabellen-Vorbereitung)."""
    st.caption("Älteres Format – unten unter „Zusammenfassung neu erstellen“ gibt es die Tabellen-Fassung.")
    st.markdown(analysis.get("summary", ""))
    if analysis.get("key_concepts"):
        with st.expander(f"Fachbegriffe ({len(analysis['key_concepts'])})"):
            for concept in analysis["key_concepts"]:
                st.markdown(f"- **{concept['term']}** – {concept['explanation']}")
    if analysis.get("important_slides"):
        with st.expander("Diese Folien genau ansehen"):
            for s in analysis["important_slides"]:
                st.markdown(f"- **Folie {s['page']}**: {s['reason']}")
    if analysis.get("formulas"):
        with st.expander(f"Formeln auf den Folien ({len(analysis['formulas'])})"):
            st.caption("In die Formelsammlung kommen sie erst, wenn du sie unter „Formeln & Notizen“ bestätigst.")
            for f in analysis["formulas"]:
                render_formula(f)
    if analysis.get("check_questions"):
        _check_questions(doc, analysis["check_questions"])


def _prep_tab(cfg: dict, module_id: str, lec: dict) -> None:
    data = load_module(module_id)
    docs = [d for d in unit_docs(data, lec) if d.get("kind") != "image"]
    slides = [d for d in docs if d["doc_type"] != script.DOC_TYPE] or docs
    if not slides:
        st.info("Lade unter „Dateien“ die Folien hoch.")
        return
    for doc in slides:
        analysis = doc.get("analysis")
        if len(slides) > 1:
            st.markdown(f"### {doc['filename']}")
        if not analysis:
            _ensure_figure_pages(module_id, doc)
            if pending_figures(doc):
                _figure_pages(cfg, module_id, doc)
            elif st.button("Vorbereitung erstellen", key=f"an_{doc['id']}", type="primary"):
                _run(cfg, module_id, lambda doc=doc: run_analysis(cfg, module_id, doc), "Erstelle Vorbereitung …")
            continue
        if "concept_table" in analysis:
            _prep_view(doc, analysis)
        else:
            _old_prep_view(doc, analysis)
        if analysis.get("with_script"):
            st.caption("Mit Skript: " + ", ".join(f"S. {d['script_pages']}" if d.get("script_pages")
                                                  else d["filename"] for d in script_docs(data, doc)))
        if doc.get("text_source") == "ki-genau":
            st.caption("Genau gelesen: Formeln, Tabellen und Grafiken wurden mit erfasst.")
        else:
            _figure_pages(cfg, module_id, doc)
        with st.expander("Zusammenfassung neu erstellen"):
            st.caption("„Genau lesen“ lässt die KI das ganze PDF ansehen – inklusive Formeln, Tabellen und Grafiken. "
                       "Meist reicht es, oben nur die Seiten mit Abbildungen genau lesen zu lassen.")
            b1, b2 = st.columns(2)
            for col, visual, label in ((b1, False, "Neu erstellen"), (b2, True, "Genau lesen (mit Formeln & Grafiken)")):
                if col.button(label, key=f"rean_{visual}_{doc['id']}", disabled=visual and not ai.is_available()):
                    with st.spinner("Erstelle Vorbereitung …"):
                        try:
                            msg = run_analysis(cfg, module_id, doc, visual=visual)
                            st.session_state[f"upmsg_{module_id}"] = [("success", msg)]
                        except ai.AIError as exc:
                            st.session_state[f"upmsg_{module_id}"] = [("error", str(exc))]
                    st.rerun()


def _review_tab(cfg: dict, module_id: str, lec: dict) -> None:
    st.markdown("#### 1 · Notizen")
    _notes_step(cfg, module_id, lec)
    st.markdown("#### 2 · Seiten genau lesen")
    if not _exact_read(cfg, module_id, lec):
        st.caption("Noch keine Folien hochgeladen." if not unit_docs(load_module(module_id), lec)
                   else "Alle Seiten sind genau gelesen.")
    st.markdown("#### 3 · Karteikarten erstellen")
    _cards_step(cfg, module_id, lec)
    data = load_module(module_id)
    cards = unit_cards(data, lec)
    st.markdown("#### 4 · Karten durchsehen" + (f" ({len(cards)})" if cards else ""))
    study.browse_cards(module_id, cards, key=lec["id"])
    study.manual_card(module_id, data, lec, key=lec["id"])
    st.divider()
    if st.button("Nachbereitung abschließen", key=f"revdone_{lec['id']}", type="primary", width="stretch",
                 icon=":material/check:"):
        _set_done(module_id, lec, "nachbereitet")
        st.session_state[f"ltab_next_{lec['id']}"] = LECTURE_TAB["learn"]
        st.rerun()


def _notes_step(cfg: dict, module_id: str, lec: dict) -> None:
    module = get_module(cfg, module_id)
    data = load_module(module_id)
    notes = lecture_notes(data, lec["id"])
    with st.form(f"lnotes_{module_id}_{lec['id']}"):
        text = st.text_area("Notizen", notes["text"], height=220,
                            placeholder="Was habe ich mitgeschrieben? Formeln gern in LaTeX: $C_0 = ...$")
        with st.container(border=True, key=f"hintbox_{lec['id'].replace(':', '_')}"):
            card_hint = st.text_area(":material/style: **Hinweis zur Kartenerstellung**", notes["card_hint"],
                                     height=110)
        c1, c2, c3 = st.columns(3)
        emphasized = c1.text_area("Sehr wichtig", notes["emphasized"], height=130)
        briefly = c2.text_area("Nicht so wichtig", notes["briefly"], height=130)
        skip = c3.text_area("Streichen", notes["skip"], height=130)
        save = st.form_submit_button("Speichern", width="stretch")
    if save:
        notes.update({"text": text, "emphasized": emphasized, "briefly": briefly, "skip": skip,
                      "card_hint": card_hint, "updated_at": now_iso()})
        save_module(module_id)
        st.rerun()
    if notes["text"].strip():
        with st.expander("Vorschau der Notizen (mit Formeln)"):
            st.markdown(notes["text"])

    _board_images(module, module_id, lec, notes)

    old = data["notes"].get(lec.get("chapter_id") or "")
    if old and any((old.get(k) or "").strip() for k in ("text", "emphasized", "briefly", "examples")):
        with st.expander("Ältere Notizen zu diesem Kapitel"):
            old = get_notes(data, lec["chapter_id"])
            for field, label in (("text", "Notizen"), ("emphasized", "Sehr wichtig"), ("briefly", "Nicht so wichtig"),
                                 ("examples", "Beispiele")):
                if old[field].strip():
                    st.markdown(f"**{label}:**\n\n{old[field]}")


def _board_images(module: dict, module_id: str, lec: dict, notes: dict) -> None:
    """Tafelbilder & Screenshots zur Vorlesung (mit Abtippen)."""
    st.markdown("**Tafelbilder & Screenshots**")
    images = st.file_uploader("Bilder hochladen", type=list(IMAGE_TYPES), accept_multiple_files=True,
                              key=f"img_up_{lec['id']}_{len(notes['images'])}")
    if images and st.button("Bilder speichern", key=f"img_save_{lec['id']}"):
        for img in images:
            notes["images"].append({"path": save_upload(module_id, img.name, img.getvalue(), "images"),
                                    "name": img.name, "transcript": ""})
        notes["updated_at"] = now_iso()
        save_module(module_id)
        st.rerun()
    cols = st.columns(3)
    for i, img in enumerate(list(notes["images"])):
        with cols[i % 3]:
            try:
                path = abs_data_path(img["path"])
            except ValueError:
                continue
            if path.exists():
                try:
                    st.image(str(path), caption=img["name"], width="stretch")
                except Exception:  # noqa: BLE001
                    st.caption(f"{img['name']} (Vorschau nicht möglich)")
            b1, b2 = st.columns(2)
            if ai.is_available() and not img.get("transcript") and not img.get("in_notes") and b1.button("Abtippen", key=f"tr_{lec['id']}_{i}"):
                ext = Path(img["name"]).suffix.lower().lstrip(".")
                with st.spinner("Lese Tafelbild …"):
                    try:
                        img["transcript"] = ai.complete([
                            ai.image_block(path.read_bytes(), IMAGE_TYPES.get(ext, "image/png")),
                            {"type": "text", "text": "Transkribiere dieses Tafelbild/diesen Screenshot aus einer "
                             f"Vorlesung „{module['name']}“ vollständig. Formeln in LaTeX ($...$), "
                             "Skizzen kurz in Worten beschreiben."},
                        ], max_tokens=8000)
                        notes["updated_at"] = now_iso()
                        save_module(module_id)
                    except ai.AIError as exc:
                        st.error(str(exc))
            if b2.button("Löschen", key=f"del_img_{lec['id']}_{i}"):
                delete_data_file(img["path"])
                notes["images"].remove(img)
                save_module(module_id)
                st.rerun()
            if img.get("transcript"):
                with st.expander("Abgetippt"):
                    st.markdown(img["transcript"])


def _cards_step(cfg: dict, module_id: str, lec: dict) -> None:
    data = load_module(module_id)
    cards = unit_cards(data, lec)
    study.show_generation_message(lec["id"])
    has_ai = ai_hint("Die Kartenerstellung")
    generated = data.get("cards_generated", {}).get(lec["id"])
    notes_changed = lecture_notes(data, lec["id"]).get("updated_at")
    if generated and notes_changed and notes_changed > generated:
        st.info("Deine Nachbereitung hat sich seit der letzten Kartenerstellung geändert – ergänze die Karten, "
                "damit alles abgedeckt ist.")
    elif not has_notes(data, lec["id"]) and cards:
        st.caption("Tipp: Nach der Nachbereitung „Karten ergänzen“ – dann fließen deine Notizen mit ein.")
    elif not cards and not has_notes(data, lec["id"]):
        st.caption("Karten entstehen erst, wenn du auf „Karteikarten erstellen“ klickst – am besten nach der "
                   "Vorlesung, wenn du in der Nachbereitung eingetragen hast, was sehr wichtig oder nicht so wichtig "
                   "wurde.")
    hint = (lecture_notes(data, lec["id"]).get("card_hint") or "").strip()
    if hint:
        with st.container(border=True, key=f"hintbox_show_{lec['id'].replace(':', '_')}"):
            st.markdown(f":material/style: **Hinweis zur Kartenerstellung:** {hint}")
    if has_ai or cards or unit_docs(data, lec):
        study.generate_button(cfg, module_id, lec, cards, key=lec["id"])
    if generated:
        st.caption(f"Karten zuletzt erstellt am {datetime.fromisoformat(generated):%d.%m. um %H:%M}.")
    study.coverage_panel(cfg, module_id, lec, key=lec["id"])


def _minitopics_tab(module_id: str, lec: dict) -> None:
    """Minithemen der Vorlesung zum Kopieren: je Zeile „V2 MT 45 Name“ (feste Nummer, ohne ausgeblendete)."""
    from utils import mtlabel

    text = mtlabel.copy_text(load_module(module_id), [lec["id"]])
    if not text:
        st.caption("Noch keine Minithemen.")
        return
    st.code(text, language=None, wrap_lines=True)


def _learn_tab(cfg: dict, module_id: str, lec: dict) -> None:
    data = load_module(module_id)
    cards = unit_cards(data, lec)
    study.review_session(cfg, module_id, cards, key=f"lec_{lec['id']}")

    st.divider()
    context = unit_material(data, lec)
    label = f"Vorlesung {lec['nr']} ({lec['date']:%d.%m.}): {lec['topic']}"
    with st.expander("Quiz zu dieser Vorlesung"):
        exams.quiz_section(cfg, module_id, data, scope_key=lec["id"], scope_label=label,
                           context=context or "(noch keine Unterlagen)", chapter_ids=[lec.get("chapter_id")] if lec.get("chapter_id") else [])
    with st.expander("Fragen an den Tutor zu dieser Vorlesung"):
        book = textbook.material_for_lecture(data, lec)
        tutor.render(cfg, module_id, scope_key=lec["id"],
                     context="\n\n".join(x for x in (context, book) if x) or "(noch keine Unterlagen)",
                     scope_label=label + (" · mit Lehrbuch" if book else ""))


_TAB_VIEWS = {"files": lambda cfg, module_id, lec, lecs, exs: _files_tab(cfg, module_id, lec, exs, lecs + exs),
              "vorbereitet": lambda cfg, module_id, lec, lecs, exs: _prep_tab(cfg, module_id, lec),
              "nachbereitet": lambda cfg, module_id, lec, lecs, exs: (
                  nacharbeiten.render(cfg, module_id, lec, lecs) if planner.LEARNING_V2
                  else _review_tab(cfg, module_id, lec)),
              "nacharbeit": lambda cfg, module_id, lec, lecs, exs: nacharbeiten.nacharbeit_tab(cfg, module_id, lec),
              "check": lambda cfg, module_id, lec, lecs, exs: nacharbeiten.check_tab(cfg, module_id, lec),
              "minithemen": lambda cfg, module_id, lec, lecs, exs: _minitopics_tab(module_id, lec),
              "learn": lambda cfg, module_id, lec, lecs, exs: _learn_tab(cfg, module_id, lec)}


PREP_TAB = ":material/forum: Vorbereiten"


def render(cfg: dict, module_id: str, lec: dict, lecs: list[dict], exs: list[dict]) -> None:
    _header(cfg, module_id, lec, lecs, exs)
    show_messages(module_id)
    names = [k for k, label in LECTURE_TAB.items() if label in lecture_tabs()]
    # ExRW ab 11.01.: Reiter „Vorbereiten“ statt „Nacharbeit“ (gleicher Inhalt)
    rename = {LECTURE_TAB["nacharbeit"]: PREP_TAB} if planner.prepares(get_module(cfg, module_id), lec) else {}
    if nxt := st.session_state.pop(f"ltab_next_{lec['id']}", None):
        st.session_state[f"ltab_{lec['id']}"] = rename.get(nxt, nxt)
    labels = [rename.get(LECTURE_TAB[k], LECTURE_TAB[k]) for k in names]
    if st.session_state.get(f"ltab_{lec['id']}") not in labels:
        st.session_state.pop(f"ltab_{lec['id']}", None)
    tabs = st.tabs(labels, key=f"ltab_{lec['id']}", on_change="rerun")
    for tab, name in zip(tabs, names):
        with tab:
            _TAB_VIEWS[name](cfg, module_id, lec, lecs, exs)
