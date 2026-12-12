"""Umbau 3: Backup, Notizen zusammenführen (ohne Datenverlust), neue Ansichten."""

from __future__ import annotations

import json
from datetime import timedelta
import shutil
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


def test_umbau_merges_notes_keeps_everything_and_backs_up():
    from utils import migration, storage
    from utils.config import load_config

    cfg = load_config()
    data = storage.load_module("mathe")
    data["general_notes"] = {"todo": "Anmeldung LSF bis 08.01.", "text": "Merksatz: Ableitung = Steigung",
                             "questions": [{"id": "q1", "text": "Frage?", "done": False}]}
    ch = data["chapters"][0]
    data["notes"][ch["id"]] = {"text": "alte Notiz", "emphasized": "Kettenregel", "briefly": "", "examples": ""}
    storage.save_module("mathe")
    before = json.loads(json.dumps(data, default=str))

    assert migration.ensure_umbau(cfg) == []
    data = storage.load_module("mathe")
    text = data["notes_merged"]["text"]
    assert "Anmeldung LSF" in text and "Merksatz" in text and "alte Notiz" in text and "Sehr wichtig: Kettenregel" in text
    assert data["umbau_version"] == migration.UMBAU_VERSION
    for key, value in before.items():  # alte Felder unverändert
        assert json.dumps(data[key], sort_keys=True, default=str) == json.dumps(value, sort_keys=True, default=str)
    backups = [p for p in (DATA / "backups").iterdir() if p.name.startswith(migration.UMBAU_PREFIX)]
    assert len(backups) == 1 and (backups[0] / "modules" / "mathe.json").exists()
    saved = json.loads((backups[0] / "modules" / "mathe.json").read_text())
    assert "notes_merged" not in saved and saved["general_notes"]["todo"] == "Anmeldung LSF bis 08.01."

    data["notes_merged"]["text"] = "von mir geändert"
    storage.save_module("mathe")
    assert migration.ensure_umbau(cfg) == []  # zweiter Lauf: nichts mehr, kein neues Backup, nichts überschrieben
    assert storage.load_module("mathe")["notes_merged"]["text"] == "von mir geändert"
    assert len([p for p in (DATA / "backups").iterdir() if p.name.startswith(migration.UMBAU_PREFIX)]) == 1


def test_umbau_aborts_without_saving_on_mismatch(monkeypatch):
    from utils import migration, storage
    from utils.config import load_config

    storage.load_module("vwl")["general_notes"] = {"todo": "x", "text": ""}
    storage.save_module("vwl")
    calls = iter(["a", "b"] * 20)
    monkeypatch.setattr(migration, "_umbau_fingerprint", lambda data: next(calls))
    errors = migration.ensure_umbau(load_config())
    assert errors and "unverändert" in errors[0]
    assert "notes_merged" not in storage.load_module("vwl")


def test_notes_page_and_today_open():
    from utils import storage
    from views.common import MODULE_TABS, PAGES

    assert not any("Notizen" in t for t in MODULE_TABS)
    storage.load_module("rewe")["notes_merged"] = {"text": "Klausur closed book"}
    storage.save_module("rewe")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run(timeout=120)
    at.session_state["nav"] = PAGES["notes"]
    at.run(timeout=120)
    assert not at.exception, [e.message for e in at.exception]
    assert any(t.value == "Klausur closed book" for t in at.text_area)


def test_today_shows_day_after_tomorrow():
    from datetime import timedelta

    from utils import storage

    state = storage.load_todos()
    state.setdefault("_custom", []).append({"id": "ueb1", "title": "Übermorgen-Test", "module_id": None,
                                            "date": (storage.today() + timedelta(days=2)).isoformat()})
    storage.save_todos()
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run(timeout=120)
    assert not at.exception, [e.message for e in at.exception]
    assert any("Übermorgen" in h.value for h in at.subheader)


def test_time_format_and_day_totals():
    from datetime import date, time

    from utils import timelog

    assert timelog.format_minutes(45) == "45 min"
    assert timelog.format_minutes(85) == "1 h 25 min"
    assert timelog.format_minutes(120) == "2 h"
    timelog.add_entry("mathe", "Vorlesungen", "Vorlesung Mathe", date(2026, 12, 7), time(12, 0), 90)
    timelog.add_entry("rewe", "Übungsblatt", "Blatt 5", date(2026, 12, 7), time(15, 0), 40)
    timelog.add_entry(None, "Sonstiges", "x", date(2026, 12, 8), time(9, 0), 20)
    assert timelog.day_totals(date(2026, 12, 7), date(2026, 12, 13)) == {date(2026, 12, 7): 130, date(2026, 12, 8): 20}


def test_session_timer_runs_while_open_and_stops_on_pause():
    from utils import storage, timelog
    from views import session_ui

    data = storage.load_module("mathe")
    data.setdefault("sessions", []).append({"id": "s1", "kind": "training", "label": "Wochentraining 1",
                                            "items": [{"question_id": "q", "minitopic_id": "m"}]})
    storage.save_module("mathe")
    session_ui.open_session("mathe", "s1")
    r = timelog.running()
    assert r and r["key"] == "session:s1" and r["kind"] == "Quiz" and r["module_id"] == "mathe"
    session_ui.close()
    assert timelog.running() is None


def test_time_page_and_task_pages_open():
    from datetime import date, time

    from utils import timelog
    from views.common import PAGES

    timelog.add_entry("mathe", "Vorlesungen", "Vorlesung Mathe", date.today(), time(8, 0), 75)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run(timeout=120)
    at.session_state["nav"] = PAGES["time"]
    at.run(timeout=120)
    assert not at.exception, [e.message for e in at.exception]
    assert any("1 h 15 min" in e.label for e in at.expander)  # Tagessumme sichtbar ohne Aufklappen
    at.session_state["nav"] = PAGES["week"]
    at.run(timeout=120)
    assert not at.exception, [e.message for e in at.exception]
    assert any("gelernt 1 h 15 min" in m.value for m in at.markdown)
    at.session_state["nav"] = PAGES["today"]
    at.run(timeout=120)
    assert any(m.label == "Heute gelernt" and m.value == "1 h 15 min" for m in at.metric)


# ---------------------------------------------------------------------------
# E7–E9: 2. Durchgang, Kalender, Klausurvorbereitung
# ---------------------------------------------------------------------------

ICS = b"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Test//DE
BEGIN:VEVENT
UID:1
DTSTART;TZID=Europe/Berlin:20261214T090000
DTEND;TZID=Europe/Berlin:20261214T120000
RRULE:FREQ=DAILY;COUNT=5
SUMMARY:Lernen
END:VEVENT
BEGIN:VEVENT
UID:2
DTSTART;VALUE=DATE:20261215
SUMMARY:Ganztags
END:VEVENT
END:VCALENDAR
"""


def test_calendar_feed_parses_recurring_and_patterns(monkeypatch):
    from datetime import date, datetime

    from utils import calendar_feed as cf

    assert cf.normalize_url("webcal://p1.icloud.com/x") == "https://p1.icloud.com/x"
    evs = cf.parse(ICS, date(2026, 12, 14), date(2026, 12, 20))
    assert len(evs) == 5 and evs[0]["start"] == datetime(2026, 12, 14, 9, 0)  # ganztägig zählt nicht
    monkeypatch.setattr(cf, "fetch", lambda url: ICS)
    wins, src = cf.windows({"calendar_url": "webcal://x"}, date(2026, 12, 14), date(2026, 12, 20))
    assert src == "kalender" and cf.minutes(wins[date(2026, 12, 14)]) == 180 and not wins[date(2026, 12, 20)]
    monkeypatch.setattr(cf, "fetch", lambda url: (_ for _ in ()).throw(OSError("offline")))
    wins, src = cf.windows({"calendar_url": "webcal://x", "study_times": ["10:00-12:00, 13:00-14:30"] + [""] * 6},
                           date(2026, 12, 14), date(2026, 12, 15))
    assert src.startswith("fehler") and cf.minutes(wins[date(2026, 12, 14)]) == 210
    assert not wins[date(2026, 12, 15)]
    free = cf.subtract(wins[date(2026, 12, 14)], [(datetime(2026, 12, 14, 11, 0), datetime(2026, 12, 14, 13, 30))])
    assert cf.minutes(free) == 60 + 60


def test_second_round_items_toggle_and_altklausuren():
    from datetime import date

    from utils import exam_prep, storage, units
    from utils.config import load_config

    cfg = load_config()
    items = exam_prep.module_items(cfg, "vwl")
    second = [it for it in items if it["kind"] == "2. Durchgang"]
    assert second and all(it["key"].endswith(":r2") for it in second)
    assert not any(":tut" in it["key"] for it in second)  # VWL-Tutorium ohne 2. Durchgang
    assert all(it["start"] >= exam_prep.SECOND_START for it in second)
    assert sum(1 for it in items if it["kind"] == "Altklausur") == 5
    assert [it["title"] for it in items if it["kind"] == "Klausur-Extra"] == ["KI-Quiz machen"]
    data = storage.load_module("vwl")
    data["second_round_off"] = [second[0]["unit_id"]]
    data["exam_prep"] = {"altklausuren": 10}
    storage.save_module("vwl")
    items = exam_prep.module_items(cfg, "vwl")
    assert second[0]["key"] not in {it["key"] for it in items}
    assert sum(1 for it in items if it["kind"] == "Altklausur") == 10
    plan = exam_prep.schedule(cfg, now=date(2026, 12, 26))
    for it in plan["items"]:
        day = plan["days"].get(it["key"])
        assert day is not None and day >= it["start"] or it["key"] in plan["late"]
        assert day <= it["deadline"] or it["key"] in plan["late"]
    assert units.has_second_round({"kind": "exercise"}) and not units.has_second_round({"tutorial": True})


def test_durations_from_timelog():
    from utils import exam_prep

    log = [{"kind": "Übungsblatt", "module_id": "mathe", "minutes": m} for m in (100, 140)] + \
          [{"kind": "Übungsblatt", "module_id": "vwl", "minutes": 60}]
    assert exam_prep.estimate("Übungsblatt", "mathe", log, {}) == (120, "zeiten")
    assert exam_prep.estimate("Übungsblatt", "statistik", log, {})[1] == "zeiten"
    assert exam_prep.estimate("Altklausur", "mathe", log, {}) == (120, "start")
    assert exam_prep.estimate("Altklausur", "mathe", log, {"duration_defaults": {"Altklausur": 150}})[0] == 150


def test_week_plan_places_blocks_pins_and_leftover():
    from datetime import date, time

    from utils import scheduler, storage
    from utils.config import load_config

    cfg = load_config()
    settings = storage.load_settings()
    settings["study_times"] = ["09:00-12:00"] * 7
    storage.save_settings()
    monday = date(2027, 1, 11)
    todos = [{"key": f"k{i}", "module_id": "mathe", "kind": "Übungsblatt", "title": f"Blatt {i}",
              "due": monday + timedelta(days=i % 7)} for i in range(10)]
    plan = scheduler.week_plan(cfg, monday, todos, monday)
    blocks = [e for d in plan["days"].values() for e in d if e["type"] == "block"]
    quiz = [e for d in plan["days"].values() for e in d if e["type"] == "quiz"]
    assert len(quiz) == 7 and blocks
    assert plan["leftover"]  # 10 × 2 h passen nicht in 7 × (3 h − Quiz)
    scheduler.pin("k9", monday + timedelta(days=2), time(10, 0))
    plan = scheduler.week_plan(cfg, monday, todos, monday)
    pinned = [e for e in plan["days"][monday + timedelta(days=2)] if e.get("pinned")]
    assert pinned and pinned[0]["start"].time() == time(10, 0)
    scheduler.unpin("k9")
    assert "k9" not in scheduler.pins()


def test_second_round_feedback_maps_and_closes_first(monkeypatch):
    from utils import ai, mastery, sessions, storage, units
    from utils.config import get_module, load_config

    cfg = load_config()
    data = storage.load_module("invfin")
    _, exs = units.all_units(cfg, get_module(cfg, "invfin"), data)
    ex = exs[0]
    mt = {"id": "mtx", "title": "Kapitalwert", "importance": "normal", "lecture_id": "vl:2026-10-20"}
    data["topics"] = {"vl:2026-10-20": {"topics": [{"id": "t", "title": "KW", "minitopics": [mt]}]}}
    mastery.apply_exercise_flag(data, {**mt, "topic": "KW"}, ex["id"], "schlecht", "KW falsch")
    fb2 = units.exercise_feedback_round(data, ex["id"], 2)
    fb2.update({"good": "Kapitalwert klappt jetzt", "updated_at": "2026-01-02T10:00:00"})
    storage.save_module("invfin")
    data = storage.load_module("invfin")
    assert sessions.needs_second_mapping(data, ex)
    monkeypatch.setattr(ai, "complete_json", lambda *a, **k: {"tasks": [], "links": [
        {"kind": "gut", "text": "Kapitalwert klappt", "minitopics": [1]}]})
    monkeypatch.setattr(sessions, "exercise_scope", lambda *a: ([{**mt, "topic": "KW"}], set(), {}))
    sessions.map_feedback(cfg, "invfin", ex, 2)
    data = storage.load_module("invfin")
    flags = mastery.peek(data, "mtx")["exercise_flags"]
    assert any(f["exercise_id"] == f"{ex['id']}#2" and f["kind"] == "gut" for f in flags)
    assert all(not f["open"] for f in flags if f["exercise_id"] == ex["id"])  # 1. Durchgang erledigt
    assert (data.get("exercise_feedback") or {}).get(ex["id"], {}).get("good", "") == ""  # erste bleibt
    assert not sessions.needs_second_mapping(data, ex)


def test_exam_prep_calendar_and_settings_pages_open():
    from utils import storage
    from views.common import PAGES

    settings = storage.load_settings()
    settings["study_times"] = ["09:00-15:00"] * 7
    storage.save_settings()
    for page, extra in ((PAGES["examplan"], {}), (PAGES["week"], {"week_offset": 3}), (PAGES["settings"], {})):
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
        at.session_state["nav"] = page
        for k, v in extra.items():
            at.session_state[k] = v
        at.run(timeout=120)
        assert not at.exception, [e.message for e in at.exception]
        if page == PAGES["examplan"]:
            assert any(m.label == "Noch nötig" for m in at.metric)
            assert any("Altklausuren auf 10" in b.label for b in at.button)
        if page == PAGES["week"]:
            assert any("Kalender" in s.value for s in at.subheader)


def test_exercise_page_second_round_toggle():
    from utils import storage, units
    from utils.config import get_module, load_config
    from views.common import PAGES

    cfg = load_config()
    _, exs = units.all_units(cfg, get_module(cfg, "mathe"), storage.load_module("mathe"))
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["nav"] = PAGES["module"]
    at.session_state["nav_module"] = "mathe"
    at.session_state["unit_mathe"] = exs[0]["id"]
    at.run(timeout=120)
    assert not at.exception, [e.message for e in at.exception]
    toggle = next(t for t in at.toggle if t.label == "Einplanen")
    assert toggle.value is True
    assert any("2. Durchgang" in m.value for m in at.markdown)
    toggle.set_value(False).run(timeout=120)
    storage.reload_all()
    assert exs[0]["id"] in storage.load_module("mathe").get("second_round_off", [])
