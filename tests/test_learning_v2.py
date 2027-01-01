"""Neues Lernsystem: Migration ohne Datenverlust, Minithemen, Wissensstand, Check und Wochentraining."""

from __future__ import annotations

import json
import shutil
from datetime import date, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


@pytest.fixture(autouse=True)
def clean_data():
    def content():
        return [p for p in DATA.iterdir() if not p.name.startswith(".")] if DATA.exists() else []

    was_empty = not content()
    yield
    if was_empty:
        for path in content():
            shutil.rmtree(path) if path.is_dir() else path.unlink()
        from utils import storage

        storage.reload_all()


def _run(at: AppTest) -> AppTest:
    at.run(timeout=120)
    assert not at.exception, [e.message for e in at.exception]
    return at


def _setup(module_id: str = "invfin", n_cards: int = 3):
    """Modul mit alten Karteikarten (inkl. Verlauf), einer Folien-PDF-Textfassung und gehaltener Vorlesung."""
    from utils import spaced_repetition as sr
    from utils import storage, units
    from utils.config import get_module, load_config

    cfg = load_config()
    data = storage.load_module(module_id)
    lecs, exs = units.all_units(cfg, get_module(cfg, module_id), data)
    lec = next(x for x in lecs if not x["is_break"])
    for i in range(n_cards):
        card = sr.new_card(f"Alte Frage {i}?", f"Antwort {i}")
        card["unit"] = lec["id"]
        sr.review(card, [0, 2, 3][i % 3], today=date(2026, 10, 20))
        data["cards"].append(card)
    doc = {"id": "doc1", "filename": "VL1.pdf", "doc_type": "folien", "unit": lec["id"], "path": "x/VL1.pdf",
           "n_pages": 4}
    data["documents"].append(doc)
    storage.set_document_pages(doc, ["Investition und Finanzierung", "Kapitalwert: Summe der Barwerte aller "
                                     "Zahlungen eines Projekts abzüglich Anfangsauszahlung zum heutigen Zeitpunkt",
                                     "Barwert: zukünftige Zahlung abgezinst mit dem Zinssatz r auf heute",
                                     "Literatur und Termine"], "text")
    storage.save_module(module_id)
    return cfg, data, lec, lecs, exs


def _fake_topics(prompt, schema, system=None, **kw):
    return {"topics": [{"title": "Kapitalwert", "minitopics": [
        {"nr": 1, "title": "Definition Kapitalwert", "kind": "definition", "importance": "hoch",
         "summary": "Summe der Barwerte minus Anfangsauszahlung.", "definition_term": "Kapitalwert",
         "definition": "Summe der Barwerte aller Zahlungen", "doc": 1, "pages": [2]},
        {"nr": 2, "title": "Barwert berechnen", "kind": "kopfrechnen", "importance": "normal",
         "summary": "Abzinsen mit (1+r)^t.", "definition_term": "", "definition": "", "doc": 1, "pages": [3]},
        {"nr": 3, "title": "Interpretation", "kind": "wissen", "importance": "normal",
         "summary": "Positiv ⇒ vorteilhaft.", "definition_term": "", "definition": "", "doc": 1, "pages": [2]}]}],
        "no_minitopic": [{"doc": 1, "pages": [1, 4], "reason": "Titel/Orga"}],
        "card_links": [{"card": 1, "minitopic": 1}, {"card": 2, "minitopic": 2}]}


def _fake_questions(prompt, schema, system=None, **kw):
    import re

    reqs = re.findall(r"\[(\d+)\] type=(\w+)", prompt)
    out = []
    for nr, qtype in reqs:
        q = {"req": int(nr), "type": qtype, "question": f"Frage {nr}?", "options": [], "correct_indices": [],
             "option_notes": [], "hints": ["Denk an …", "Konzept …", "Schritt …"], "explanation": "Weil …",
             "sample_answer": "", "key_points": [], "number_answer": "", "calc": "keins"}
        if qtype == "sc":
            q.update(options=["A", "B", "C", "D"], correct_indices=[1], option_notes=["f", "r", "f", "f"])
        elif qtype == "mc":
            q.update(options=["A", "B", "C", "D", "E"], correct_indices=[0, 2], option_notes=["r", "f", "r", "f", "f"])
        elif qtype == "zahl":
            q.update(number_answer="100", calc="kopf")
        else:
            q.update(sample_answer="Musterlösung", key_points=["Punkt 1", "Punkt 2"])
        out.append(q)
    return {"questions": out}


# ---------------------------------------------------------------------------
# Migration
# ---------------------------------------------------------------------------

def test_migration_keeps_every_card_and_makes_backup():
    from utils import migration, storage
    from utils.config import load_config

    cfg, data, lec, _, _ = _setup()
    before = json.dumps(data["cards"], sort_keys=True, default=str)
    state = storage.load_todos()
    state[f"invfin:vl:{lec['date'].isoformat()}:nachbereitet"] = True
    storage.save_todos()
    assert migration.ensure_all(load_config()) == []
    data = storage.load_module("invfin")
    assert json.dumps(data["cards"], sort_keys=True, default=str) == before  # Byte für Byte gleich
    info = data["cards_archived"]
    assert info["count"] == 3 and info["history"] == 3 and data["learning_version"] == 2
    assert lec["id"] in data["legacy_lectures"]  # schon nachbereitet → kein Check-To-do
    backup = DATA / info["backup"]
    assert (backup / "modules" / "invfin.json").exists() and (backup / "INFO.json").exists()
    saved = json.loads((backup / "modules" / "invfin.json").read_text())
    assert len(saved["cards"]) == 3
    assert migration.ensure_all(cfg) == []  # zweiter Lauf: nichts mehr zu tun, kein neues Backup
    assert len(list((DATA / "backups").iterdir())) == 1


def test_migration_aborts_without_saving_on_mismatch(monkeypatch):
    from utils import migration, storage
    from utils.config import load_config

    _setup()
    calls = iter([{"count": 3, "history": 3, "sha256": "a"}, {"count": 2, "history": 3, "sha256": "b"}] * 10)
    monkeypatch.setattr(migration, "fingerprint", lambda cards: next(calls))
    errors = migration.ensure_all(load_config())
    assert errors and "unverändert" in errors[0]
    assert storage.load_module("invfin").get("learning_version", 1) == 1
    assert "cards_archived" not in storage.load_module("invfin")


# ---------------------------------------------------------------------------
# Minithemen
# ---------------------------------------------------------------------------

def test_slide_suggestions_duplicates_and_orga():
    from utils import storage, topics

    cfg, data, lec, lecs, _ = _setup()
    nxt = next(x for x in lecs if x["date"] > lec["date"] and not x["is_break"])
    doc2 = {"id": "doc2", "filename": "VL2.pdf", "doc_type": "folien", "unit": nxt["id"], "path": "x/VL2.pdf"}
    data["documents"].append(doc2)
    storage.set_document_pages(doc2, ["Agenda", "Kapitalwert: Summe der Barwerte aller Zahlungen eines Projekts "
                                      "abzüglich Anfangsauszahlung zum heutigen Zeitpunkt",
                                      "Annuitätenmethode: konstante Zahlung über die Laufzeit mit gleichem Barwert "
                                      "wie das Projekt insgesamt bei Zinssatz r"], "text")
    sug = topics.suggest_exclusions(data, nxt, lecs, doc2)
    assert sug[1] == topics.REASON_ORGA and sug[2].startswith(f"schon in VL {lec['nr']}") and 3 not in sug
    topics.ensure_suggestions("invfin", data, nxt, lecs)
    assert set(topics.excluded(doc2)) == {1, 2}
    topics.toggle_slide("invfin", "doc2", 2)  # Klick aufs Bild nimmt den Vorschlag zurück
    assert set(topics.excluded(doc2)) == {1}
    from utils.units import lecture_notes

    notes = lecture_notes(data, nxt["id"])
    notes["scope"] = {"mode": "range", "from": 1, "to": 2}
    assert topics.active_pages(data, nxt, doc2) == [2]
    assert topics.carry_over(data, nxt)[0]["pages"] == [3]


def test_create_topics_keeps_ids_maps_cards_and_definitions(monkeypatch):
    from utils import ai, mastery, topics
    from utils import definitions as defs

    cfg, data, lec, lecs, _ = _setup()
    monkeypatch.setattr(ai, "is_available", lambda: True)
    seen = {}

    def fake(prompt, schema, system=None, **kw):
        seen["prompt"] = prompt
        return _fake_topics(prompt, schema, system, **kw)

    monkeypatch.setattr(ai, "complete_json", fake)
    n_cards = len(data["cards"])
    assert topics.create_topics(cfg, "invfin", lec, lecs) == 3
    assert "[1] Alte Frage 0?" in seen["prompt"] and "--- Seite 2 ---" in seen["prompt"]
    mts = topics.minitopics(data, lec["id"])
    assert [m["title"] for m in mts] == ["Definition Kapitalwert", "Barwert berechnen", "Interpretation"]
    assert data["archive_map"][data["cards"][0]["id"]] == mts[0]["id"]
    assert [d["term"] for d in defs.definitions(data)] == ["Kapitalwert"] and len(data["cards"]) == n_cards
    # Archiv-Hinweis: Karte 1 wurde mit „Gar nicht“ bewertet → schwach; ändert aber nichts am Wissensstand
    assert mastery.archive_hint(data, mts[0]["id"])["label"] == "schwach"
    assert mastery.status(data, mts[0]) == "neu" and not mastery.covered(data, mts[0])
    first_ids = [m["id"] for m in mts]
    topics.create_topics(cfg, "invfin", lec, lecs)  # neu erstellen: gleiche IDs, Wissensstand bleibt
    assert [m["id"] for m in topics.minitopics(data, lec["id"])] == first_ids


# ---------------------------------------------------------------------------
# Wissensstand
# ---------------------------------------------------------------------------

def test_grade_conversion_and_ladder():
    from utils import mastery

    assert mastery.ARCHIVE_GRADE == {0: "schwer", 1: "schwer", 2: "mittel", 3: "einfach"}
    data = {"mastery": {}}
    mt = {"id": "m1", "kind": "wissen", "importance": "normal"}
    calc = {"id": "m2", "kind": "kopfrechnen"}
    assert mastery.current_level(data, mt) == "sc"
    mastery.record(data, mt, True, "mittel", source="check", question_id="q", level_asked="sc")
    assert mastery.current_level(data, mt) == "mc" and mastery.covered(data, mt)
    mastery.record(data, mt, True, "schwer", source="training", question_id="q", level_asked="mc")
    assert mastery.current_level(data, mt) == "mc"  # schwer → bleibt
    mastery.record(data, mt, True, "einfach", source="training", question_id="q", level_asked="mc")
    assert mastery.current_level(data, mt) == "mc"  # nur noch Single/Multiple Choice, kein Freitext
    mastery.record(data, mt, False, "schwer", source="training", question_id="q", level_asked="mc")
    assert mastery.current_level(data, mt) == "sc" and mastery.status(data, mt) == "unsicher"
    mastery.record(data, calc, True, "einfach", source="check", question_id="q", level_asked="mc")
    assert mastery.current_level(data, calc) == "mc"  # Rechnen nie als Freitext
    assert mastery.fsrs_grade(True, "einfach", hints_used=1) == 1  # Tipp benutzt → zählt wie schwer
    mastery.apply_exercise_flag(data, mt, "ex1", "schlecht", "Vorzeichen vertauscht")
    assert mastery.has_open_flag(data, mt) and mastery.current_level(data, mt) == "sc"
    mastery.apply_exercise_flag(data, mt, "ex1", "gut", "Formel sicher")
    assert mastery.exercise_rating(data, mt, "ex1") == "schlecht"  # schwächste Rückmeldung zählt
    other = {"id": "m3", "kind": "wissen"}
    mastery.apply_exercise_flag(data, other, "ex1", "gut", "sicher")
    assert mastery.start_level(data, other) == "mc" and not mastery.has_open_flag(data, other)
    mastery.apply_exercise_flag(data, other, "ex2", "mittel", "mit Hilfe")
    assert mastery.has_open_flag(data, other) and mastery.exercise_rating(data, other) == "mittel"
    # Übungsstoff kommt öfter dran: kürzerer Abstand als ohne Blatt
    plain, sheet = {"id": "p1", "kind": "wissen"}, {"id": "p2", "kind": "wissen"}
    mastery.set_exercise_hits(data, "ex1", {"p2": ["A1"]})
    for m in (plain, sheet):
        for _ in range(3):
            mastery.record(data, m, True, "einfach", source="check", question_id="q", level_asked="mc")
    assert data["mastery"]["p2"]["fsrs"]["interval"] < data["mastery"]["p1"]["fsrs"]["interval"]


def test_question_reuse_rules_and_number_parsing():
    from utils import question_bank as qb

    data = {"questions": [{"id": "q1", "minitopic_id": "m", "type": "sc", "used_in": [3], "calc": "keins"}]}
    assert qb.reusable(data, "m", "sc", 4, {}) is None  # direkt danach: nein
    assert qb.reusable(data, "m", "sc", 5, {})["id"] == "q1"  # eine Session dazwischen: ja
    q = data["questions"][0]
    qb.mark_used(q, 5)
    qb.mark_used(q, 7)
    assert q["retired"] and qb.reusable(data, "m", "sc", 20, {}) is None  # höchstens 3-mal
    assert qb.parse_number("1.000") == qb.parse_number("1000") and qb.parse_number("0,25") == qb.parse_number(".25")
    assert qb.check_number({"number_answer": "120"}, "120,0") and not qb.check_number({"number_answer": "120"}, "121")
    # nur noch Single und Multiple Choice
    assert qb.question_type({"kind": "kopfrechnen"}, "mc", {}) == "mc"
    assert qb.question_type({"kind": "wissen"}, "freitext", {}) == "mc"
    assert qb.question_type({"kind": "wissen"}, "sc", {}) == "sc"


def test_plan_check_and_training_priorities(monkeypatch):
    from utils import mastery, sessions, topics

    cfg, data, lec, lecs, _ = _setup()
    monkeypatch.setattr(sessions.ai, "complete_json", _fake_topics)
    topics.create_topics(cfg, "invfin", lec, lecs)
    mts = topics.minitopics(data, lec["id"])
    first, second = sessions.halves(data, lec["id"])
    assert sorted(m["id"] for m in first + second) == sorted(m["id"] for m in mts) and first and second
    assert abs(len(first) - len(second)) <= 1 and not {m["id"] for m in first} & {m["id"] for m in second}
    order = [m["id"] for m in mts]  # je Check Folienreihenfolge, aber quer gemischt
    assert [order.index(m["id"]) for m in first] == sorted(order.index(m["id"]) for m in first)
    assert sessions.halves(data, lec["id"]) == (first, second)  # fest je Vorlesung
    slots = sessions.plan_check(data, lec["id"], {}, 1)
    assert {s["mt"]["id"] for s in slots} == {m["id"] for m in first}  # nur die erste Hälfte, jedes Minithema
    assert len(slots) == min(sessions.CHECK_SIZE, 3 * len(first))
    assert {s["mt"]["id"] for s in sessions.plan_check(data, lec["id"], {}, 2)} == {m["id"] for m in second}
    # Nacharbeit „nicht verstanden“ → Einstieg Single Choice und eine zweite Frage im Check
    mastery.apply_nacharbeit(data, first[0], "unklar", "Formel verwechselt")
    assert mastery.current_level(data, first[0]) == "sc"
    many = [{**first[0], "id": f"x{i}", "title": f"X{i}"} for i in range(20)]
    monkeypatch.setattr(sessions, "part_minitopics", lambda d, lid, part: [first[0]] + many)
    big = sessions.plan_check(data, lec["id"], {}, 1)
    assert len(big) == 22  # 21 Minithemen + zweite Frage zum schwachen – mehr als 15 ist erlaubt
    assert sum(1 for s in big if s["mt"]["id"] == first[0]["id"]) == 2
    monkeypatch.undo()
    # Nach Check 1: Probleme aus dem Check haben im Training Vorrang, dann offene Minithemen
    data["sessions"] = [{"id": "s", "kind": "check", "lecture_id": lec["id"], "finished_at": "2026-11-01T10:00",
                         "part": 1, "part_ids": [m["id"] for m in mts], "items": []}]
    assert sessions.check_done(data, lec["id"], 1) and not sessions.check_done(data, lec["id"], 2)
    other = next(m for m in mts if m["id"] != first[0]["id"])
    mastery.record(data, first[0], True, "einfach", source="check", question_id="q", level_asked="sc")
    mastery.record(data, other, False, "schwer", source="check", question_id="q", level_asked="sc")
    held = [x for x in lecs if x["date"] <= lec["date"]]
    plan = sessions.plan_training(data, held, 1, {})
    assert [s["mt"]["id"] for s in plan] == [other["id"]]
    assert not mastery.has_open_nacharbeit(data, first[0])  # sicher richtig beantwortet → erledigt


def test_nacharbeit_summary_maps_to_minitopics(monkeypatch):
    from utils import mastery, nacharbeit, sessions, topics

    cfg, data, lec, lecs, _ = _setup()
    monkeypatch.setattr(sessions.ai, "complete_json", _fake_topics)
    topics.create_topics(cfg, "invfin", lec, lecs)
    mts = topics.minitopics(data, lec["id"])
    nacharbeit.save("invfin", lec["id"], "SICHER:\n- [Folie 2] Kapitalwert\n\nWACKELIG:\n- [Folie 3] Barwert")
    assert nacharbeit.needs_mapping(data, lec["id"])
    monkeypatch.setattr(nacharbeit.ai, "complete_json", lambda *a, **k: {"links": [
        {"category": "sicher", "text": "Kapitalwert", "minitopics": [1]},
        {"category": "wackelig", "text": "Barwert – Vorzeichen", "minitopics": [2]},
        {"category": "ueben", "text": "Barwert mit anderen Zinsen", "minitopics": [2]}]})
    assert nacharbeit.map_summary(cfg, "invfin", lec["id"]) == 3
    assert mastery.nacharbeit_rating(data, mts[0]) == "sicher" and mastery.current_level(data, mts[0]) == "mc"
    assert mastery.has_open_nacharbeit(data, mts[1])
    assert any("anderen Zinsen" in n for n in mastery.weak_notes(data, mts[1]))
    assert not nacharbeit.needs_mapping(data, lec["id"])


def test_long_documents_are_split(monkeypatch):
    from utils import ai, topics

    cfg, data, lec, lecs, _ = _setup()
    doc = data["documents"][-1]
    from utils import storage

    storage.set_document_pages(doc, [f"Seite {i} Inhalt Kapitalwert Barwert Zins" for i in range(1, 151)], "text")
    doc["n_pages"] = 150
    doc["figure_pages"] = [5, 6, 7]
    storage.save_module("invfin")
    assert topics.parse_pages("1-3, 7; 10–11, 99", 20) == [1, 2, 3, 7, 10, 11]
    assert topics.format_pages([1, 2, 3, 7, 10, 11]) == "1-3, 7, 10-11"
    topics.set_read("invfin", lec["id"], doc["id"], "figures", [6])
    assert topics.unread_pages(storage.load_module("invfin"), lec)[doc["id"]] == [5, 7]
    topics.set_read("invfin", lec["id"], doc["id"], "all", list(range(1, 141)))
    calls = []

    def fake(prompt, schema, system=None, **kw):
        calls.append(prompt.count("--- Seite"))
        if calls[-1] > 30:
            raise ai.TruncatedError("zu lang")
        nr = len(calls)
        return {"topics": [{"title": f"Thema {nr}", "minitopics": [
            {"nr": 1, "title": f"Mini {nr}", "kind": "wissen", "importance": "normal", "summary": "…",
             "definition_term": "", "definition": "", "doc": 1, "pages": [1]}]}], "no_minitopic": [], "card_links": []}

    monkeypatch.setattr(ai, "complete_json", fake)
    n = topics.create_topics(cfg, "invfin", lec, lecs)
    assert max(calls) <= topics.TOPIC_CHUNK_PAGES and n == sum(1 for c in calls if c <= 30)


# ---------------------------------------------------------------------------
# Kompletter Durchlauf in der App
# ---------------------------------------------------------------------------

def test_check_session_end_to_end(monkeypatch):
    from utils import ai, mastery, planner, sessions, storage, topics
    from views.common import PAGES

    cfg, data, lec, lecs, _ = _setup()
    monkeypatch.setattr(ai, "is_available", lambda: True)
    monkeypatch.setattr(ai, "complete_json", _fake_topics)
    monkeypatch.setattr(ai, "complete", lambda *a, **k: "Stilprofil")
    topics.create_topics(cfg, "invfin", lec, lecs)
    monkeypatch.setattr(ai, "complete_json", _fake_questions)
    session = sessions.start_check(cfg, "invfin", lec, {})
    n = len(session["items"])
    assert session["label"].endswith("I&F Check 1") and session["part"] == 1 and n >= 4
    assert len({it["question_id"] for it in session["items"]}) == n

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["nav"] = PAGES["cards"]
    at.session_state["v2_session"] = {"mid": "invfin", "sid": session["id"]}
    _run(at)
    assert not at.sidebar.button  # Fokus-Modus ohne Seitenleiste
    for _ in range(n):
        data = at.session_state["_module_invfin"]
        sess = sessions.find_session(data, session["id"])
        idx = sessions.current_index(sess)
        q = sessions.question(data, sess["items"][idx]["question_id"])
        if q["type"] == "sc":
            at.radio[0].set_value(q["correct_indices"][0])
        elif q["type"] == "mc":
            for i in q["correct_indices"]:
                at.checkbox(key=f"v2_{session['id']}_{idx}_mc_{i}").check()
        elif q["type"] == "zahl":
            at.text_input(key=f"v2_{session['id']}_{idx}_num").input("100")
        else:
            monkeypatch.setattr(ai, "complete_json", lambda *a, **k: {"score": 4, "max_score": 4, "feedback": "gut",
                                                                       "errors": [], "missing_points": []})
            at.text_area(key=f"v2_{session['id']}_{idx}_txt").input("Meine Erklärung")
        if idx == 0:
            at.button(key=f"v2_{session['id']}_0_hint").click()
            _run(at)
            assert any("Tipp 1" in i.value for i in at.info)
        at.button(key=f"v2_{session['id']}_{idx}_check").click()
        _run(at)
        assert at.success, "Antwort sollte richtig sein"
        at.button(key=f"sg_mittel_v2_{session['id']}_{idx}").click()
        _run(at)
        if idx == 1:  # Zurück: vorherige Frage ansehen (nur lesen), dann wieder zur aktuellen
            at.button(key="v2_back").click()
            _run(at)
            sid = session["id"]
            assert at.button(key=f"sg_mittel_v2_{sid}_1")  # gewählte Einschätzung markiert …
            assert at.button(key=f"sg_schwer_v2_{sid}_1_dim")
            data = at.session_state["_module_invfin"]
            mt_id = sessions.find_session(data, sid)["items"][1]["minitopic_id"]
            asked = mastery.peek(data, mt_id)["asked"]
            at.button(key=f"sg_schwer_v2_{sid}_1_dim").click()  # … und lässt sich ändern
            _run(at)
            data = at.session_state["_module_invfin"]
            item = sessions.find_session(data, sid)["items"][1]
            assert item["self"] == "schwer" and mastery.peek(data, mt_id)["asked"] == asked  # ersetzt, nicht doppelt
            assert mastery.peek(data, mt_id)["history"][-1]["self"] == "schwer"
            assert at.button(key=f"sg_schwer_v2_{sid}_1")
            at.button(key="v2_back").click()
            _run(at)
            at.button(key=f"v2_{session['id']}_0_fwd").click()
            _run(at)
            at.button(key=f"v2_{session['id']}_1_fwd").click()
            _run(at)
            assert at.button(key=f"v2_{session['id']}_2_check")
    assert any("geschafft" in m.value for m in at.markdown)
    data = at.session_state["_module_invfin"]
    assert sessions.check_done(data, lec["id"])
    assert not sessions.check_done(data, lec["id"], 2)
    mts = topics.minitopics(data, lec["id"])
    assert all(mastery.covered(data, m) for m in sessions.part_minitopics(data, lec["id"], 1))
    assert at.session_state["_todos"].get(planner.lecture_key("invfin", lec["date"], "check")) is True
    # die erste Frage wurde mit Tipp beantwortet → zählt wie schwer, Stufe bleibt
    first = next(m for m in mts if m["id"] == sess["items"][0]["minitopic_id"])
    assert mastery.peek(data, first["id"])["history"][0]["hints"] == 1
    saved = json.loads((DATA / "modules" / "invfin.json").read_text())
    assert saved["sessions"][-1]["finished_at"] and len(saved["cards"]) == 3  # Karten unverändert da
    del storage


def test_one_nacharbeit_todo_and_no_check_or_training_todos():
    """Umbau 3: je Vorlesung ein To-do „nacharbeiten (inkl. Upload)“ 2 Tage nach dem Termin, keine Checks/Trainings."""
    from utils import planner, storage
    from utils.config import get_module, load_config

    cfg = load_config()
    module = get_module(cfg, "invfin")
    modules_data = {m["id"]: storage.load_module(m["id"]) for m in cfg["modules"]}
    lec = planner.lectures_of(module)[2]
    sem_start, sem_end = storage.semester_dates(cfg)
    lec_todos = planner.lecture_steps_todos(cfg, module, modules_data["invfin"], lec, 3, storage.get_schedule(cfg),
                                            storage.lecture_breaks(cfg))
    assert len(lec_todos) == 1 and lec_todos[0]["kind"] == "Nacharbeit"
    assert lec_todos[0]["due"] == lec["date"] + timedelta(days=2) and "inkl. Upload" in lec_todos[0]["title"]
    assert lec_todos[0]["key"] == planner.lecture_key("invfin", lec["date"], "nacharbeit")
    for back in range(0, 8):
        monday = planner.monday_of(lec["date"]) + timedelta(weeks=back)
        kinds = {t["kind"] for t in planner.generate_todos(cfg, modules_data, storage.get_schedule(cfg), monday,
                                                           sem_start, sem_end, {}, storage.lecture_breaks(cfg))}
        assert not kinds & {"Upload", "Check 1", "Check 2", "Wochentraining"}
    # frühere Vorlesungen (vor dem neuen Lernsystem nachbereitet): Nacharbeit war freiwillig → Upload-Schlüssel
    legacy = {**modules_data["invfin"], "legacy_lectures": [f"vl:{lec['date'].isoformat()}"]}
    assert planner.lecture_steps_todos(cfg, module, legacy, lec, 3, storage.get_schedule(cfg),
                                       storage.lecture_breaks(cfg))[0]["key"].endswith(":nachbereitet")


def test_todos_in_fixed_order_and_training_window(monkeypatch):
    from utils import planner, storage

    monkeypatch.setattr(planner, "QUIZ_REPLACES_CHECKS", False)  # altes 6-Schritte-System bleibt als Rückweg
    from utils.config import get_module, load_config

    cfg = load_config()
    module = get_module(cfg, "invfin")
    modules_data = {m["id"]: storage.load_module(m["id"]) for m in cfg["modules"]}
    lec = planner.lectures_of(module)[2]
    monday = planner.monday_of(planner.step_due(module, lec["date"], "upload"))
    sem_start, sem_end = storage.semester_dates(cfg)
    todos = [t for t in planner.generate_todos(cfg, modules_data, storage.get_schedule(cfg), monday, sem_start,
                                               sem_end, {}, storage.lecture_breaks(cfg)) if t["module_id"] == "invfin"]
    kinds = [t["kind"] for t in todos]
    assert {"Upload", "Nacharbeit", "Check 1"} <= set(kinds) and "Wiederholung" not in kinds
    assert kinds.index("Upload") < kinds.index("Nacharbeit") < kinds.index("Check 1")
    lec_todos = planner.lecture_steps_todos(cfg, module, modules_data["invfin"], lec, 3, storage.get_schedule(cfg),
                                            storage.lecture_breaks(cfg))
    assert [t["kind"] for t in lec_todos] == ["Upload", "Nacharbeit", "Check 1", "Check 2"]
    assert lec_todos[-1]["due"] > lec_todos[0]["due"]  # Check 2 nach dem Übungsblatt
    windows = planner.training_windows(cfg, module, storage.get_schedule(cfg), storage.lecture_breaks(cfg))
    for w in windows[:4]:  # Wochentraining 4 Tage nach der Blatt-Frist, zählt ab dem Tag davor
        assert w["due"] == w["ex_due"] + timedelta(days=4) and w["start"] == w["ex_due"] - timedelta(days=1)


def test_v2_pages_open():
    from views.common import PAGES

    _setup()
    for page in ("cards", "quiz", "today", "week", "settings"):
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
        at.session_state["nav"] = PAGES[page]
        _run(at)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["nav"] = PAGES["settings"]
    _run(at)
    assert any("Karten mit allen Bewertungen unverändert" in c.value for c in at.caption)


def test_mathe_sheets_follow_lectures():
    from utils import storage, units
    from utils.config import get_module, load_config

    cfg = load_config()
    data = storage.load_module("mathe")
    data["exercise_chapters"] = {}
    lecs, exs = units.all_units(cfg, get_module(cfg, "mathe"), data)
    by_title = {ex["title"].split(" –")[0]: ex for ex in exs}
    assert by_title["Übungsblatt 3"]["chapter_id"] == "e3"  # Einheit 3 (Selbststudium)
    assert by_title["Übungsblatt 4"]["chapter_id"] == "e4"
    lec3 = next(x for x in lecs if x["chapter_id"] == "e3")
    assert [ex["title"].split(" –")[0] for ex in units.related_exercises(lec3, exs)] == ["Übungsblatt 3"]


def test_shared_slide_deck_continues_in_next_lecture():
    from utils import storage, topics
    from utils.units import lecture_notes, unit_docs

    cfg, data, lec, lecs, _ = _setup("rewe", 0)
    nxt = next(x for x in lecs if x["date"] > lec["date"] and not x["is_break"])
    doc = next(d for d in data["documents"] if d["id"] == "doc1")
    topics.set_range("rewe", lec["id"], "doc1", 1, 2)  # „wir kamen bis Folie 2“
    assert topics.active_pages(data, lec, doc) == [1, 2]
    offer = topics.offered_carry(data, nxt, lecs)
    assert offer and offer[0]["pages"][0] == 3
    topics.accept_carry("rewe", nxt["id"], offer, True)
    assert doc in unit_docs(data, nxt) and topics.is_shared(doc, nxt["id"])
    assert topics.doc_range(lecture_notes(data, nxt["id"]), doc, 4) == (3, 4)
    assert not topics.offered_carry(data, nxt, lecs)  # schon übernommen
    # Vorschläge vergleichen eine gemeinsame Datei nicht mit sich selbst
    assert all(not r.startswith("schon in VL") for r in topics.suggest_exclusions(data, nxt, lecs, doc).values())
    del storage


def test_unfinished_tasks_carry_into_current_week():
    from utils import planner, storage
    from utils.config import load_config

    cfg = load_config()
    modules_data = {m["id"]: storage.load_module(m["id"]) for m in cfg["modules"]}
    sem_start, sem_end = storage.semester_dates(cfg)
    monday = planner.monday_of(storage.today())
    carried = planner.overdue_before(cfg, modules_data, storage.get_schedule(cfg), monday, sem_start, sem_end, {},
                                     {}, storage.lecture_breaks(cfg))
    assert carried and all(t["due"] < monday and t["carried"] for t in carried)
    assert len({t["key"] for t in carried}) == len(carried)
    state = {carried[0]["key"]: True}
    again = planner.overdue_before(cfg, modules_data, storage.get_schedule(cfg), monday, sem_start, sem_end, {},
                                   state, storage.lecture_breaks(cfg))
    assert carried[0]["key"] not in {t["key"] for t in again}


def test_step_deadlines_per_module(monkeypatch):
    from utils import planner, storage
    from utils.config import get_module, load_config

    monkeypatch.setattr(planner, "QUIZ_REPLACES_CHECKS", False)  # altes 6-Schritte-System
    monkeypatch.setattr(planner, "sheet_due_rule", lambda module, ex: None)

    cfg = load_config()
    schedule, breaks = storage.get_schedule(cfg), storage.lecture_breaks(cfg)
    # Upload · Nacharbeit · Check 1 · Übungsblatt · Check 2 · Wochentraining (0 = Mo … 6 = So)
    expected = {"mathe": [0, 2, 4, 6, 1, 3], "rewe": [0, 2, 4, 6, 1, 3], "vwl": [1, 3, 5, 0, 2, 4],
                "invfin": [1, 3, 5, 0, 2, 4], "statistik": [3, 5, 0, 2, 4, 6]}
    for mid, days in expected.items():
        module = get_module(cfg, mid)
        lec = next(x for x in planner.lectures_of(module) if x["date"] >= date(2026, 11, 2))
        dues = [planner.step_due(module, lec["date"], s) for s in planner.STEP_DAYS]
        assert [d.weekday() for d in dues] == days, mid
        assert dues[0] == lec["date"] and (dues[-1] - dues[0]).days == 10
        todos = planner.lecture_steps_todos(cfg, module, {}, {**lec}, 1, schedule, breaks)
        assert [t["due"] for t in todos] == [dues[0], dues[1], dues[2], dues[4]]
        sheet = planner.lecture_sheet(module, lec, schedule, breaks)
        assert sheet and planner.exercise_due(module, sheet, schedule, breaks) == dues[3]
        window = next(w for w in planner.training_windows(cfg, module, schedule, breaks)
                      if w["lecture_date"] == lec["date"])
        assert window["due"] == dues[5]
    module = get_module(cfg, "mathe")
    due = {ex["title"].split(" –")[0]: planner.exercise_due(module, ex, schedule, breaks)
           for ex in planner.exercises_of(module)}
    assert due["Übungsblatt 4"] == date(2026, 11, 1) and due["Übungsblatt 5"] == date(2026, 11, 8)
    # VWL/Statistik: Blatt der Folgewoche gehört zur Vorlesung davor
    vwl = get_module(cfg, "vwl")
    pairs = planner.sheet_lectures(vwl, schedule, breaks)
    ex = next(e for e in planner.exercises_of(vwl) if e["week_of"] == date(2026, 11, 16))
    assert pairs[ex["index"]]["date"] == date(2026, 11, 10)


def test_exercise_feedback_maps_to_earlier_lectures(monkeypatch):
    from utils import ai, mastery, planner, sessions, storage, topics, units
    from utils.config import get_module

    cfg, data, lec, lecs, exs = _setup()
    monkeypatch.setattr(ai, "complete_json", _fake_topics)
    monkeypatch.setattr(ai, "complete", lambda *a, **k: "Profil")
    topics.create_topics(cfg, "invfin", lec, lecs)
    # Blatt 3 gehört zu einer späteren Vorlesung, fragt aber Stoff der ersten ab
    ex = next(e for e in exs if e["title"] == "Übungsblatt 3")
    pair = planner.sheet_lectures(get_module(cfg, "invfin"), storage.get_schedule(cfg),
                                  storage.lecture_breaks(cfg))[ex["index"]]
    assert pair["date"] > lec["date"]
    data = storage.load_module("invfin")
    units.exercise_feedback(data, ex["id"])["bad"] = "Kapitalwert-Definition vergessen"
    seen = {}

    def fake(prompt, schema, **kw):
        seen["prompt"] = prompt
        return {"links": [{"kind": "schlecht", "text": "Kapitalwert-Definition vergessen", "minitopics": [1]}]}

    monkeypatch.setattr(ai, "complete_json", fake)
    assert sessions.map_feedback(cfg, "invfin", ex) == 1
    assert "Definition Kapitalwert" in seen["prompt"] and "früheren Vorlesung" in seen["prompt"]
    data = storage.load_module("invfin")
    mt = next(m for m in topics.minitopics(data, lec["id"]) if m["title"] == "Definition Kapitalwert")
    assert mastery.has_open_flag(data, mt)
    assert data["exercise_feedback"][ex["id"]]["map_version"] == sessions.FEEDBACK_MAP_VERSION


def test_question_feedback_corrects_and_regrades(monkeypatch):
    from utils import ai, sessions, topics

    cfg, data, lec, lecs, _ = _setup()
    monkeypatch.setattr(ai, "is_available", lambda: True)
    monkeypatch.setattr(ai, "complete_json", _fake_topics)
    monkeypatch.setattr(ai, "complete", lambda *a, **k: "Profil")
    topics.create_topics(cfg, "invfin", lec, lecs)
    monkeypatch.setattr(ai, "complete_json", _fake_questions)
    session = sessions.start_check(cfg, "invfin", lec, {})
    idx = next(i for i, it in enumerate(session["items"]) if it["type"] == "sc")
    right = sessions.question(data, session["items"][idx]["question_id"])["correct_indices"][0]
    wrong = (right + 1) % 4  # Optionen sind gemischt
    sessions.submit(cfg, "invfin", session, idx, [wrong])
    assert session["items"][idx]["correct"] is False
    monkeypatch.setattr(ai, "complete_json", lambda *a, **k: {
        "error_confirmed": True, "reply": "Stimmt, C ist richtig.", "correct_indices": [wrong], "number_answer": "",
        "sample_answer": "", "explanation": "Neu.", "option_notes": []})
    entry = sessions.question_feedback(cfg, "invfin", session, idx, sessions.FEEDBACK_KINDS[0], "C ist richtig")
    q = sessions.question(data, session["items"][idx]["question_id"])
    assert entry["confirmed"] and q["correct_indices"] == [wrong] and q["retired"] and q["corrected"]
    assert session["items"][idx]["correct"] is True  # neu gewertet
    mt_id = session["items"][idx]["minitopic_id"]
    assert any("C ist richtig" in n for n in sessions.feedback_notes(data, mt_id))


def test_priority_and_grouping():
    from utils import storage
    from views import common

    todos = [{"key": "a", "kind": "Wochentraining", "due": date(2026, 11, 2), "module_id": "m"},
             {"key": "b", "kind": "Übungsblatt", "due": date(2026, 11, 3), "module_id": "m"},
             {"key": "c", "kind": "Upload", "due": date(2026, 11, 5), "module_id": "m"},
             {"key": "d", "kind": "Upload", "due": date(2026, 11, 1), "module_id": "m"},
             {"key": "e", "kind": "Eigenes", "due": date(2026, 11, 1), "module_id": None}]
    common._set_prio("c", 1)
    assert common.prio_of("c") == 1
    groups = common.grouped(todos)
    # Vorgenommenes (mit Priorität) steht oben, der Rest darunter nach Kategorie
    assert [g for g, _ in groups] == ["Als Nächstes", "Upload", "Übungsblatt", "Quiz", "Sonstiges"]
    assert [t["key"] for t in groups[0][1]] == ["c"] and [t["key"] for t in groups[1][1]] == ["d"]
    common._set_prio("a", 3)
    common._set_prio("a", 2)  # direkt umstellen, ohne Umweg über „keine“
    assert [t["key"] for t in common.grouped(todos)[0][1]] == ["c", "a"]
    common._set_prio("c", None)
    assert common.prio_of("c") is None and common.prio_of("a") == 2
    del storage


def test_move_lecture_to_other_module(monkeypatch):
    """Falsch hochgeladene VL (I&F 4 statt VWL 4): Dateien, Minithemen, Definitionen und Erledigt wandern mit."""
    from utils import ai, move, planner, storage, topics, units
    from utils import definitions as defs
    from utils.config import get_module

    cfg, data, lec, lecs, _ = _setup()
    monkeypatch.setattr(ai, "complete_json", _fake_topics)
    topics.create_topics(cfg, "invfin", lec, lecs)
    units.lecture_notes(data, lec["id"])["emphasized"] = "Kapitalwert"
    storage.load_todos()[planner.lecture_key("invfin", lec["date"], "nachbereitet")] = True
    vwl_lec = next(x for x in units.lectures(cfg, get_module(cfg, "vwl")) if not x["is_break"])
    res = move.move_lecture("invfin", lec, "vwl", vwl_lec)
    assert res["docs"] == 1 and res["minitopics"] == 3
    vwl = storage.load_module("vwl")
    assert not topics.lecture_topics(data, lec["id"]) and not [d for d in data["documents"] if d["id"] == "doc1"]
    assert len(topics.minitopics(vwl, vwl_lec["id"])) == 3
    assert next(d for d in vwl["documents"] if d["id"] == "doc1")["unit"] == vwl_lec["id"]
    assert storage.get_document_pages(next(d for d in vwl["documents"] if d["id"] == "doc1"))
    assert [d["term"] for d in defs.definitions(vwl)] == ["Kapitalwert"] and not defs.definitions(data)
    assert units.lecture_notes(vwl, vwl_lec["id"])["emphasized"] == "Kapitalwert"
    assert not data.get("archive_map")
    state = storage.load_todos()
    assert state.get(planner.lecture_key("vwl", vwl_lec["date"], "nachbereitet"))
    assert not state.get(planner.lecture_key("invfin", lec["date"], "nachbereitet"))


def test_legacy_lecture_checks_and_nacharbeit_optional(monkeypatch):
    from utils import ai, planner, storage, topics
    from utils.config import get_module
    from views import progress
    from views.common import PAGES

    monkeypatch.setattr(planner, "QUIZ_REPLACES_CHECKS", False)  # altes System mit Checks
    cfg, data, lec, lecs, exs = _setup()
    monkeypatch.setattr(ai, "complete_json", _fake_topics)
    monkeypatch.setattr(ai, "complete", lambda *a, **k: "Profil")
    topics.create_topics(cfg, "invfin", lec, lecs)
    data = storage.load_module("invfin")
    data["legacy_lectures"] = [lec["id"]]
    storage.save_module("invfin")
    steps = {name: state for name, state, _ in progress.lecture_steps(cfg, get_module(cfg, "invfin"), data, lec,
                                                                       exs, {})}
    assert steps["Nacharbeit"] == "optional" and steps["Check 1"] == "optional"
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["nav"] = PAGES["cards"]
    _run(at)
    assert any(s.value.startswith("Frühere Vorlesungen") for s in at.subheader)


def test_sheet_content_maps_across_lectures_and_counts_more(monkeypatch):
    from utils import ai, mastery, sessions, storage, topics, units

    cfg, data, lec, lecs, exs = _setup()
    monkeypatch.setattr(ai, "complete_json", _fake_topics)
    monkeypatch.setattr(ai, "complete", lambda *a, **k: "Profil")
    topics.create_topics(cfg, "invfin", lec, lecs)
    ex = next(e for e in exs if e["title"] == "Übungsblatt 3")
    data = storage.load_module("invfin")
    doc = {"id": "sheet3", "filename": "Blatt3.pdf", "doc_type": "uebung", "unit": ex["id"], "path": "x/B3.pdf",
           "n_pages": 1}
    data["documents"].append(doc)
    storage.set_document_pages(doc, ["Aufgabe 1: Berechnen Sie den Barwert einer Zahlung von 110 in einem Jahr."],
                               "text")
    storage.save_module("invfin")
    assert sessions.needs_exercise_mapping(data, ex)
    seen = {}

    def fake(prompt, schema, **kw):
        seen["prompt"] = prompt
        return {"tasks": [{"task": "A1: Barwert berechnen", "minitopics": [2]}], "links": []}

    monkeypatch.setattr(ai, "complete_json", fake)
    sessions.map_feedback(cfg, "invfin", ex)
    assert "Berechnen Sie den Barwert" in seen["prompt"]
    data = storage.load_module("invfin")
    assert not sessions.needs_exercise_mapping(data, ex)
    hits = sessions.exercise_minitopics(cfg, "invfin", data, ex)
    assert [m["title"] for m, _ in hits] == ["Barwert berechnen"] and hits[0][1] == ["A1: Barwert berechnen"]
    mt = hits[0][0]
    assert mt["lecture_id"] == lec["id"] and mastery.in_exercise(data, mt)
    # Übungsstoff zählt mehr: zweite Frage im Check, Schwerpunkt im Wochentraining
    slots = sessions.plan_check(data, lec["id"], {}, 1 if mt in sessions.part_minitopics(data, lec["id"], 1) else 2)
    assert sum(1 for s in slots if s["mt"]["id"] == mt["id"]) >= 2
    assert mt in sessions.training_focus(data, topics.minitopics(data))["blatt"]
    assert units.unit_docs(data, ex)


def test_week_boards_show_cycle_and_stuck_steps():
    from utils import planner, storage, units
    from utils.config import get_module, load_config
    from views import progress
    from views.common import PAGES

    cfg = load_config()
    module = get_module(cfg, "mathe")
    data = storage.load_module("mathe")
    lecs, exs = units.all_units(cfg, module, data)
    monday = date(2026, 11, 9)
    cycle = progress.week_cycle(cfg, module, data, lecs, exs, {}, monday)
    assert [lec["date"] for lec, _ in cycle["current"]] == [date(2026, 11, 2), date(2026, 11, 9)]
    assert all(lec["date"] < date(2026, 11, 2) for lec, _ in cycle["stuck"])
    assert planner.monday_of(monday) == monday
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["nav"] = PAGES["week"]
    _run(at)
    assert not any(b.key and b.key.startswith("bdhead_") for b in at.button)  # Modul-Blöcke entfernt (Umbau 3)


def test_vwl_tutorial_sheets_units_and_todos():
    from utils import planner, storage, units
    from utils.config import get_module, load_config

    cfg = load_config()
    module = get_module(cfg, "vwl")
    data = storage.load_module("vwl")
    _, exs = units.all_units(cfg, module, data)
    tuts = [e for e in exs if e.get("tutorial")]
    sheets = [e for e in exs if not e.get("tutorial")]
    assert tuts and tuts[0]["tutorial_nr"] == 1 and tuts[0]["index"] == sheets[1]["index"]  # Tut 1 ↔ Übung 2
    tut4 = next(t for t in tuts if t["tutorial_nr"] == 4)
    assert tut4["index"] == sheets[4]["index"] and tut4["id"].startswith("tut:")  # Tut 4 zeitgleich mit Übung 5
    sched, breaks = storage.get_schedule(cfg), storage.lecture_breaks(cfg)
    # Umbau 3: Übung bis Samstag derselben Woche, Tutorium bis Montag der Folgewoche
    sheet_due = planner.exercise_due(module, sheets[4], sched, breaks)
    assert sheet_due.weekday() == 5 and planner.exercise_due(module, tut4, sched, breaks) == sheet_due + timedelta(days=2)
    sem_start, sem_end = storage.semester_dates(cfg)
    keys = set()
    for due in (sheet_due, sheet_due + timedelta(days=2)):  # Samstag und Montag liegen in verschiedenen Wochen
        keys |= {t["key"] for t in planner.generate_todos(cfg, {m["id"]: storage.load_module(m["id"])
                                                                 for m in cfg["modules"]}, sched,
                                                           planner.monday_of(due), sem_start, sem_end,
                                                           storage.load_settings()["learning"], breaks)}
    assert tut4["plan_key"] in keys and sheets[4]["plan_key"] in keys  # zwei getrennte To-dos
    assert not any(e.get("tutorial") for e in units.all_units(cfg, get_module(cfg, "mathe"),
                                                                storage.load_module("mathe"))[1])


def test_parked_todos_hidden_from_today_and_week():
    from utils import planner
    from utils.config import get_module, load_config
    from utils.storage import load_todos
    from views.common import PAGES, set_parked

    lec = planner.lectures_of(get_module(load_config(), "vwl"))[0]
    key = planner.lecture_key("vwl", lec["date"], "nacharbeit")
    assert not planner.is_parked(load_todos(), key)
    set_parked(key, True)
    assert planner.is_parked(load_todos(), key)
    for page in ("today", "week"):
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
        at.session_state["nav"] = PAGES[page]
        _run(at)
        assert any(e.label.startswith("Zurückgestellt · ") for e in at.expander)
        assert not any(b.key == f"park_today_{key}" for b in at.button)
    set_parked(key, False)
    assert not planner.is_parked(load_todos(), key)


def test_invfin_sheets_due_one_lecture_later():
    from utils import planner, storage
    from utils.config import get_module, load_config

    cfg = load_config()
    module = get_module(cfg, "invfin")
    sched, breaks = storage.get_schedule(cfg), storage.lecture_breaks(cfg)
    sheets = planner.exercises_of(module)
    assert planner.exercise_due(module, sheets[1], sched, breaks) == date(2026, 11, 18)  # Blatt 2 → VL 10.11., Mi Folgewoche
    # Wochentraining-Schlüssel bleiben an der ursprünglichen Zuordnung (erledigte Trainings bleiben erledigt)
    keys = {w["lecture_date"]: w["key"] for w in planner.training_windows(cfg, module, sched, breaks)}
    assert keys[date(2026, 10, 27)] == planner.exercise_key("invfin", sheets[0]) + ":training"


def test_check_fits_thirty_minutes_and_covers_all():
    from utils import question_bank as qb, sessions

    mts = [{"id": f"m{i}", "lecture_id": "L", "topic_id": "t", "title": f"M{i}", "importance": "hoch",
            "kind": "wissen"} for i in range(25)]
    data = {"topics": {}, "mastery": {}, "sessions": []}
    import pytest

    mp = pytest.MonkeyPatch()
    mp.setattr(sessions, "part_minitopics", lambda d, lid, part: mts)
    mp.setattr(sessions.topics, "minitopics", lambda d, lid=None, **k: mts)
    try:
        slots = sessions.plan_check(data, "L", dict(qb.TOOLS), 1)
    finally:
        mp.undo()
    assert {s["mt"]["id"] for s in slots} == {m["id"] for m in mts}  # jedes Minithema dran
    assert sum(qb.MINUTES[s["type"]] for s in slots) <= sessions.CHECK_MINUTES


def test_exercise_feedback_spacing_and_self_rating():
    """Blatt „lief schlecht“: bald wieder, höchstens Single Choice, offen bis zu zwei sicheren Antworten an
    verschiedenen Tagen; falsch/schwer nie am selben Tag erneut; erneutes Zuordnen öffnet Bearbeitetes nicht wieder."""
    from utils import mastery

    d0 = date(2026, 11, 23)
    data, mt = {}, {"id": "w1", "kind": "wissen"}
    mastery.record(data, mt, False, "schwer", source="check", question_id="q", level_asked="sc", today=d0)
    assert data["mastery"]["w1"]["fsrs"]["due"] == (d0 + timedelta(days=1)).isoformat()  # morgen, nicht heute
    mastery.apply_exercise_flag(data, mt, "ex1", "schlecht", "Vorzeichen", today=d0)
    mastery.record(data, mt, True, "einfach", source="check", question_id="q", level_asked="sc", today=d0)
    e = data["mastery"]["w1"]
    assert mastery.has_open_flag(data, mt)  # eine sichere Antwort reicht bei „schlecht“ nicht
    assert e["fsrs"]["interval"] <= mastery.FLAG_MAX_INTERVAL["schlecht"] and e["level"] == "sc"
    d1 = d0 + timedelta(days=2)
    mastery.record(data, mt, True, "mittel", source="training", question_id="q", level_asked="sc", today=d1)
    assert not mastery.has_open_flag(data, mt) and e["level"] == "mc"
    # erneute Zuordnung mit anderem Wortlaut: bleibt bearbeitet
    mastery.apply_exercise_flag(data, mt, "ex1", "schlecht", "Vorzeichen vertauscht", today=d1)
    assert not mastery.has_open_flag(data, mt)
    # Nacharbeit „sicher“, aber Blatt „ging so“ → Einstieg Single Choice (schwächste Einschätzung zählt)
    other = {"id": "w2", "kind": "wissen"}
    mastery.apply_nacharbeit(data, other, "sicher", "", today=d0)
    mastery.apply_exercise_flag(data, other, "ex1", "mittel", "mit Hilfe", today=d0)
    assert mastery.start_level(data, other) == "sc"


def test_check2_and_training_use_sheet_feedback():
    from utils import mastery, sessions

    from utils import topics

    raw = [{"id": f"t{i}", "title": f"MT {i}", "kind": "wissen", "importance": "normal", "slides": []} for i in range(6)]
    data = {"topics": {"vl:2026-11-02": {"topics": [{"id": "T", "title": "T", "minitopics": raw}]}},
            "sessions": [{"id": "s1", "kind": "check", "lecture_id": "vl:2026-11-02", "part": 1,
                          "part_ids": ["t0", "t1", "t2"], "finished_at": "x", "items": []}]}
    mts = topics.minitopics(data)
    assert len(mts) == 6
    mastery.apply_exercise_flag(data, mts[0], "ex1", "schlecht", "nicht gekonnt")  # aus der Hälfte von Check 1
    ids = [s["mt"]["id"] for s in sessions.plan_check(data, "vl:2026-11-02", {}, part=2)]
    assert ids[:3] == ["t3", "t4", "t5"] and ids[3] == "t0"  # erste Zusatzfrage: Blatt-Schwäche aus Hälfte 1
    held = [{"id": "vl:2026-11-02", "date": date(2026, 11, 2), "nr": 1, "topic": ""}]
    mastery.apply_exercise_flag(data, mts[5], "ex1", "mittel", "so lala")
    first = [s["mt"]["id"] for s in sessions.plan_training(data, held, 5, {}, day=date(2026, 11, 23))]
    assert first[0] == "t0" and "t5" in first


def test_mathe_lecture_8_moved_to_23_11(monkeypatch):
    from utils import planner, storage
    from utils.config import get_module, load_config

    cfg = load_config()
    mathe = get_module(cfg, "mathe")
    dates = [lec["date"] for lec in planner.lectures_of(mathe)]
    assert date(2026, 11, 23) in dates and date(2026, 11, 30) not in dates
    ev = {"module_id": "mathe", "type": "Vorlesung", "date": date(2026, 11, 30)}
    assert planner.lecture_cancelled(cfg, ev) and not planner.lecture_cancelled(cfg, {**ev, "date": date(2026, 11, 23)})
    # schon gespeicherte Daten zum alten Termin wandern mit
    todos = {"mathe:vl:2026-11-30:nachbereitet": True, "_prio": {"mathe:vl:2026-11-30:nacharbeit": 1}}
    monkeypatch.setattr(storage, "load_todos", lambda: todos)
    monkeypatch.setattr(storage, "save_todos", lambda: None)
    data = {"notes": {"vl:2026-11-30": {"text": "x"}}, "documents": [{"unit": "vl:2026-11-30"}]}
    assert storage._apply_lecture_moves("mathe", data)
    assert "vl:2026-11-23" in data["notes"] and data["documents"][0]["unit"] == "vl:2026-11-23"
    assert todos["mathe:vl:2026-11-23:nachbereitet"] and "mathe:vl:2026-11-23:nacharbeit" in todos["_prio"]
    assert not storage._apply_lecture_moves("mathe", data)  # nur einmal


def test_choice_options_shuffled_evenly():
    """Single Choice: richtige Antwort gleich verteilt auf A–D; Multiple Choice: 1–5 richtige werden verlangt."""
    from collections import Counter

    from utils import question_bank as qb

    pos = Counter()
    for _ in range(4000):
        q = {"type": "sc", "options": ["r", "f1", "f2", "f3"], "option_notes": ["R", "F1", "F2", "F3"],
             "correct_indices": [0]}
        qb.shuffle_options(q)
        i = q["correct_indices"][0]
        assert q["options"][i] == "r" and q["option_notes"][i] == "R"
        pos[i] += 1
    assert all(850 < pos[i] < 1150 for i in range(4))
    q = {"type": "mc", "options": list("abcde"), "option_notes": list("ABCDE"), "correct_indices": [1, 3]}
    qb.shuffle_options(q)
    assert sorted(q["options"][i] for i in q["correct_indices"]) == ["b", "d"]
    assert "richtige=k" in qb.QUESTIONS_SYSTEM and "auch nur eine oder alle fünf" in qb.QUESTIONS_SYSTEM


def test_timelog_start_stop_and_stats(monkeypatch):
    from datetime import datetime as dt

    from utils import timelog

    clock = {"t": dt(2026, 12, 1, 10, 0)}
    monkeypatch.setattr(timelog, "now", lambda: clock["t"])
    timelog.toggle("k1", "m", "Check 1", "Check 1 VL 3")
    assert timelog.is_running("k1")
    clock["t"] = dt(2026, 12, 1, 10, 45)
    timelog.toggle("k2", "m", "Upload", "Upload")  # neuer Start beendet den laufenden
    assert timelog.is_running("k2") and not timelog.is_running("k1")
    clock["t"] = dt(2026, 12, 1, 10, 45, 20)
    assert timelog.stop() is None  # unter 1 Minute zählt nicht
    rows = timelog.entries(date(2026, 12, 1), date(2026, 12, 1))
    assert len(rows) == 1 and rows[0]["minutes"] == 45 and rows[0]["kind"] == "Check 1"
    timelog.update_minutes(rows[0]["id"], 30)
    assert timelog.entries()[0]["minutes"] == 30
    timelog.delete(rows[0]["id"])
    assert timelog.entries() == []


def test_training_waits_for_check2(monkeypatch):
    """Wochentraining wird nicht vor Check 2 derselben Vorlesung grün."""
    from utils import sessions

    data = {"minitopics": [], "sessions": []}
    lec = {"id": "L1", "date": date(2026, 11, 2)}
    assert sessions.check2_pending(data, "m", lec, {})
    assert not sessions.check2_pending(data, "m", lec, {sessions.planner.lecture_key("m", lec["date"], "check2"): True})
    assert not sessions.check2_pending({"legacy_lectures": ["L1"]}, "m", lec, {})


def test_todos_reload_and_merge_history():
    """Anderer Tab/anderes Gerät hat gespeichert → neu lesen; frühere Version nur ergänzen, nie entfernen."""
    import json
    import os
    import time

    from utils import storage

    state = storage.load_todos()
    state["a"] = True
    storage.save_todos()
    time.sleep(0.01)
    disk = json.loads(storage.TODOS_PATH.read_text())
    disk["b"] = True  # andere Sitzung
    storage.TODOS_PATH.write_text(json.dumps(disk))
    os.utime(storage.TODOS_PATH)
    assert storage.load_todos().get("b") and storage.load_todos().get("a")
    old = {"c": True, "d": False, "a": True, "_parked": {"e": "2026-11-30"}, "_prio": {"c": 1}}
    assert storage.todo_merge_preview(old) == {"done": 1, "parked": 1, "prio": 0}
    assert "c" not in storage.load_todos()  # Vorschau speichert nicht
    assert storage.merge_todos(old)["done"] == 1
    state = storage.load_todos()
    assert state["c"] and not state.get("d") and state["_parked"] == {"e": "2026-11-30"} and state["b"]


# ---------------------------------------------------------------------------
# Umbau 3, Etappe 4: Quiz, Punkte, Tagesziel
# ---------------------------------------------------------------------------

def test_points_from_history_and_task():
    from utils import mastery

    data = {"mastery": {}}
    mt = {"id": "m1"}
    assert mastery.points(data, mt) == 0 and mastery.status(data, mt) == "neu"
    e = mastery.entry(data, "m1")
    e["asked"] = 1
    e["history"] = [{"date": "2026-12-01", "correct": True, "self": "mittel", "hints": 0}]
    assert mastery.points(data, mt) == 0 and mastery.status(data, mt) == "unsicher"
    e["history"].append({"date": "2026-12-02", "correct": True, "self": "einfach", "hints": 0})
    e["history"].append({"date": "2026-12-03", "correct": True, "self": "einfach", "hints": 1})  # Tipp → zählt nicht
    assert mastery.points(data, mt) == 1 and mastery.status(data, mt) == "wird sicher"
    e["nacharbeit"] = {"rating": "sicher", "open": False}  # „Sicher“ in einer Aufgabe = 1 Punkt
    assert mastery.points(data, mt) == 2
    e["history"].append({"date": "2026-12-04", "correct": True, "self": "einfach", "hints": 0})
    assert mastery.points(data, mt) == 3 and mastery.status(data, mt) == "sicher"
    e["history"].append({"date": "2026-12-05", "correct": True, "self": "einfach", "hints": 0})
    e["history"].append({"date": "2026-12-06", "correct": False, "self": "schwer", "hints": 0})
    assert mastery.points(data, mt) == 2  # höchstens 3, falsch zieht einen ab
    e["history"].append({"date": "2026-12-06", "correct": True, "self": "einfach", "hints": 0, "source": "training"})
    e["history"][-2]["source"] = "check"
    assert mastery.answered_on(data, date(2026, 12, 6)) == 1  # nur Quiz zählt fürs Tagesziel


def test_plan_quiz_order_and_weights():
    from utils import mastery, sessions

    lec = {"id": "vl:1"}
    mts = [{"id": f"m{i}", "title": f"MT {i}", "importance": "normal"} for i in range(6)]
    data = {"topics": {"vl:1": {"topics": [{"id": "t", "title": "T", "minitopics": mts}]}}, "mastery": {}}
    day = date(2026, 12, 10)
    for i in (0, 1, 2):
        e = mastery.entry(data, f"m{i}")
        e["asked"] = 1
        e["fsrs"]["due"] = "2026-12-09"
    mastery.entry(data, "m0")["history"] = [{"date": "2026-12-08", "correct": False, "self": "schwer"}]  # Problem
    mastery.entry(data, "m1")["history"] = [{"date": "2026-12-08", "correct": True, "self": "einfach"}] * 3  # sicher
    mastery.entry(data, "m2")["history"] = [{"date": "2026-12-10", "correct": True, "self": "mittel"}]  # heute schon
    data["focus"] = {"m5": {"level": "raus", "by": "user"}, "m4": {"level": "altklausur", "by": "user"}}
    slots = sessions.plan_quiz(data, [lec], 5, {}, day=day, days_left=60)
    ids = [s["mt"]["id"] for s in slots]
    assert ids[0] == "m0"  # Problem zuerst
    assert "m5" not in ids  # „raus“ wird nie gefragt
    assert ids.index("m4") < ids.index("m3")  # Altklausur vor nur Vorlesung
    assert "m2" not in ids[:3]  # heute schon gefragt → erst ganz am Ende


def test_quiz_page_goal_and_session(monkeypatch):
    from utils import ai, mastery, sessions, storage, topics
    from views.common import PAGES

    cfg, data, lec, lecs, _ = _setup()
    monkeypatch.setattr(ai, "is_available", lambda: True)
    monkeypatch.setattr(ai, "complete_json", _fake_topics)
    monkeypatch.setattr(ai, "complete", lambda *a, **k: "Stilprofil")
    topics.create_topics(cfg, "invfin", lec, lecs)
    monkeypatch.setattr(ai, "complete_json", _fake_questions)
    session = sessions.start_training(cfg, "invfin", 5, {})
    assert session["label"].startswith("Quiz ") and session["kind"] == "training" and len(session["items"]) == 3
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["nav"] = PAGES["quiz"]
    at.session_state["tr_module"] = "invfin"
    _run(at)
    assert any(m.label == "Heute" and m.value == "0/5" for m in at.metric)
    assert not any("Checks" in b.label for b in at.sidebar.button)  # Seite Checks nicht mehr in der Navigation
    at.button(key="tr_resume").click()
    _run(at)
    sid = session["id"]
    data = at.session_state["_module_invfin"]
    q = sessions.question(data, session["items"][0]["question_id"])
    if q["type"] == "sc":
        at.radio[0].set_value(q["correct_indices"][0])
    else:
        for i in q["correct_indices"]:
            at.checkbox(key=f"v2_{sid}_0_mc_{i}").check()
    at.button(key=f"v2_{sid}_0_check").click()
    _run(at)
    at.button(key=f"sg_einfach_v2_{sid}_0").click()
    _run(at)
    data = at.session_state["_module_invfin"]
    assert mastery.answered_on(data, storage.today()) == 1
    mt = topics.find_minitopic(data, session["items"][0]["minitopic_id"])
    assert mastery.points(data, mt) == 1
    at.button(key="v2_pause").click()
    _run(at)
    at.session_state["nav"] = PAGES["today"]
    _run(at)
    assert at.button(key="quizgoal_invfin").label == "I&F 1/5"


def test_module_steps_without_checks():
    from utils import storage, units
    from utils.config import get_module, load_config
    from views import progress

    cfg = load_config()
    module = get_module(cfg, "mathe")
    data = storage.load_module("mathe")
    lecs, exs = units.all_units(cfg, module, data)
    lec = next(x for x in lecs if x["date"] == date(2026, 11, 2))
    steps = progress.lecture_steps(cfg, module, data, lec, exs, {})
    assert [s[0] for s in steps] == ["Nacharbeit", "Übungsblatt"]
    assert steps[0][2] == ("lecture", "nachbereitet")  # Upload noch offen → Upload-Reiter


def test_focus_suggestion_never_overrides_user(monkeypatch):
    from utils import ai, focus, storage

    data = storage.load_module("invfin")
    mts = [{"id": f"f{i}", "title": f"MT {i}", "importance": "normal"} for i in range(3)]
    data["topics"] = {"vl:1": {"topics": [{"id": "t", "title": "Kapitalwert", "minitopics": mts}]}}
    storage.save_module("invfin")
    assert not focus.needs_suggestion(data)  # ohne Analyse kein Vorschlag
    focus.save_analysis("invfin", "Kapitalwert kam in jeder Altklausur dran.")
    focus.set_level("invfin", "f1", "raus")  # Klick der Nutzerin
    data = storage.load_module("invfin")
    assert focus.needs_suggestion(data)
    monkeypatch.setattr(ai, "complete_json", lambda *a, **k: {"items": [
        {"mt": 1, "level": "altklausur"}, {"mt": 2, "level": "altklausur"}, {"mt": 3, "level": "blatt"}]})
    focus.suggest("invfin")
    data = storage.load_module("invfin")
    assert focus.level(data, mts[0]) == "altklausur" and focus.level(data, mts[2]) == "blatt"
    assert focus.level(data, mts[1]) == "raus" and focus.weight(data, mts[1]) == 0  # Klick bleibt
    assert not focus.needs_suggestion(data)  # gleiche Analyse → keine neue KI-Anfrage
    focus.reset_level("invfin", "f1")
    data = storage.load_module("invfin")
    assert focus.level(data, mts[1]) == "altklausur"  # zurück zum Vorschlag
    focus.save_analysis("invfin", "Neue Analyse")
    assert focus.needs_suggestion(storage.load_module("invfin"))


def test_option_issues_detect_telltale_answers(monkeypatch):
    from utils import question_bank as qb

    long_right = {"type": "sc", "options": ["Kurz A", "Kurz B", "Kurz C",
                                            "Die ausführliche und präzise richtige Antwort mit Details"],
                  "correct_indices": [3]}
    assert qb.option_issues(long_right)
    even = {"type": "sc", "options": ["Erhöht den Kapitalwert", "Senkt den Kapitalwert", "Ändert nichts daran",
                                      "Verdoppelt den Wert"], "correct_indices": [1]}
    assert not qb.option_issues(even)
    signal = {"type": "mc", "options": ["Gilt immer", "Gilt nie", "Gilt meist so", "Gilt oft"],
              "correct_indices": [2, 3]}
    assert any("Signalwörter" in s for s in qb.option_issues(signal))
    assert not qb.option_issues({"type": "num", "options": []})
    # wiederverwendet werden nur unauffällige Fragen
    data = {"questions": [{"id": "q1", "minitopic_id": "m", "type": "sc", "used_in": [], "option_flag": ["x"]}]}
    assert qb.reusable(data, "m", "sc", 5, {}) is None


def test_focus_tab_opens():
    from utils import focus, storage
    from views.common import PAGES

    data = storage.load_module("invfin")
    mts = [{"id": "f0", "title": "Kapitalwert", "importance": "normal", "slides": [2]}]
    data["topics"] = {"vl:1": {"topics": [{"id": "t", "title": "Kapitalwert", "minitopics": mts}]}}
    storage.save_module("invfin")
    focus.save_analysis("invfin", "Kapitalwert in jeder Altklausur")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["nav"] = PAGES["module"]
    at.session_state["nav_module"] = "invfin"
    _run(at)
    assert not any(b.label == "Fokus aus Analyse vorschlagen" for b in at.button)   # Korrektur B: entfallen
    assert any("Analyse importieren" in e.label for e in at.expander)


def test_question_review_propose_accept_keeps_old(monkeypatch):
    from utils import ai, storage
    from utils import question_review as qr
    from views.common import PAGES

    data = storage.load_module("invfin")
    bad = {"id": "qa", "minitopic_id": "m", "type": "sc", "question": "Was ist der Kapitalwert?",
           "options": ["Kurz", "Knapp", "Klein", "Die Summe aller abgezinsten Zahlungen abzüglich der Auszahlung"],
           "correct_indices": [3], "option_notes": ["f", "f", "f", "r"], "used_in": []}
    ok = {"id": "qb", "minitopic_id": "m", "type": "sc", "question": "?", "options": ["Steigt", "Sinkt", "Bleibt"],
          "correct_indices": [0], "option_notes": [], "used_in": []}
    data["questions"] = [bad, ok]
    old_opts = list(bad["options"])
    storage.save_module("invfin")
    assert [q["id"] for q in qr.flagged(data)] == ["qa"]
    new_opts = ["Summe der Einzahlungen ohne Abzinsung", "Summe der Auszahlungen inklusive Abzinsung",
                "Differenz der Zahlungen ohne Abzinsung", "Summe der Barwerte abzüglich Anfangsauszahlung"]
    monkeypatch.setattr(ai, "complete_json", lambda *a, **k: {"items": [
        {"nr": 1, "options": new_opts, "option_notes": ["Falsch: …", "Falsch: …", "Falsch: …", "Richtig: …"]}]})
    assert qr.propose("invfin", ["qa"]) == 1
    data = storage.load_module("invfin")
    assert data["questions"][0]["options"] == old_opts  # erst nach Klick geändert
    assert "qa" in qr.pending(data) and not qr.pending(data)["qa"]["remaining"]
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["nav"] = PAGES["settings"]
    at.session_state["qr_module"] = "invfin"
    _run(at)
    at.button(key="qr_ok_qa").click()
    _run(at)
    storage.reload_all()
    data = storage.load_module("invfin")
    q = data["questions"][0]
    assert q["options"] == new_opts and q["options_before"][0]["options"] == old_opts
    assert q["correct_indices"] == [3] and not qr.flagged(data)
