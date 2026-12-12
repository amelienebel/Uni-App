"""Umbau 3: Backup, Notizen zusammenführen (ohne Datenverlust), neue Ansichten."""

from __future__ import annotations

import json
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
    assert r and r["key"] == "session:s1" and r["kind"] == "Wochentraining" and r["module_id"] == "mathe"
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
