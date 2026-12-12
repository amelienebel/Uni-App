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
