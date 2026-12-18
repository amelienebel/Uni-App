"""Teil 2: Termine und Ansichten (Etappe 1)."""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

import pytest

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


def _ctx():
    from utils.config import load_config
    from utils.storage import get_schedule, lecture_breaks

    cfg = load_config()
    return cfg, {m["id"]: m for m in cfg["modules"]}, get_schedule(cfg), lecture_breaks(cfg)


def _todos(cfg, schedule, breaks, first: date, weeks: int):
    from datetime import timedelta

    from utils import planner

    md = {m["id"]: {"chapters": [], "sessions": []} for m in cfg["modules"]}
    out = []
    for i in range(weeks):
        out += planner.generate_todos(cfg, md, schedule, first + timedelta(weeks=i), date(2026, 10, 12),
                                      date(2027, 2, 6), {}, breaks, with_prep=False)
    return out


def test_exrw_lectures_shifted_and_prepared():
    from utils import planner

    cfg, mods, schedule, breaks = _ctx()
    rewe = mods["rewe"]
    dates = [lec["date"].isoformat() for lec in planner.lectures_of(rewe)]
    assert "2027-01-18" not in dates
    assert dates[-4:] == ["2027-01-11", "2027-01-25", "2027-02-01", "2027-02-08"]
    weeks = {ex["title"]: ex["week_of"].isoformat() for ex in planner.exercises_of(rewe)}
    assert weeks["Case 3.1–3.5"] == "2027-01-25" and weeks["Probeklausur"] == "2027-02-08"
    tasks = {t["title"][:15]: t["due"].isoformat() for t in planner.tasks_of(rewe)}
    assert tasks["Extra-Session 1"] == "2027-01-11" and tasks["Extra-Session 2"] == "2027-01-25"
    assert tasks["Extra-Session 3"] == "2027-02-01"
    todos = [t for t in _todos(cfg, schedule, breaks, date(2027, 1, 4), 6)
             if t["module_id"] == "rewe" and t["kind"] == "Nacharbeit"]
    assert [(t["due"].isoformat(), t.get("label")) for t in todos] == [
        ("2027-01-09", "Vorbereiten"), ("2027-01-23", "Vorbereiten"), ("2027-01-30", "Vorbereiten")]
    assert all(t["key"].endswith(":nacharbeit") and "vorbereiten" in t["title"] for t in todos)
    # schon gehaltene ExRW-Vorlesung: weiter Nacharbeit
    old = next(lec for lec in planner.lectures_of(rewe) if lec["date"] == date(2026, 12, 14))
    assert not planner.prepares(rewe, old) and planner.nacharbeit_due(rewe, old) == date(2026, 12, 16)


def test_qa_sessions_without_nacharbeit():
    cfg, mods, schedule, breaks = _ctx()
    keys = {t["key"] for t in _todos(cfg, schedule, breaks, date(2027, 1, 4), 7)}
    for key in ("rewe:vl:2027-02-08:nacharbeit", "invfin:vl:2027-01-19:nacharbeit", "vwl:vl:2027-02-02:nacharbeit"):
        assert key not in keys
    assert "vwl:vl:2027-01-26:nacharbeit" in keys


def test_vwl_tutorial_dates_and_mathe_buffer():
    from utils import planner

    cfg, mods, schedule, breaks = _ctx()
    vwl = mods["vwl"]
    due = {t["tutorial_nr"]: planner.exercise_due(vwl, t, schedule, breaks).isoformat()
           for t in planner.tutorial_sheets(vwl)}
    assert due[8] == "2026-12-14"
    assert [due[n] for n in range(9, 14)] == ["2026-12-28", "2027-01-04", "2027-01-25", "2027-02-01", "2027-02-06"]
    assert not any("Puffer" in t["title"] for t in mods["mathe"].get("tasks", []))


def test_exam_choice_dates():
    cfg, *_ = _ctx()
    ev = {e["option"]: (e["date"], e["start"], e["end"]) for e in cfg["app"]["events"]
          if e.get("choice") == "rewe_uebklausur"}
    assert ev == {1: ("2027-02-10", "08:00", "10:00"), 2: ("2027-02-11", "16:00", "18:00")}


def test_lecture_after_semester_end_is_shown():
    from utils import exam_prep
    from utils.storage import planning_end

    cfg, mods, schedule, breaks = _ctx()
    assert planning_end(cfg) >= date(2027, 2, 15)
    assert any(ev["module_id"] == "rewe" for ev in exam_prep.lectures_on(cfg, schedule, breaks, date(2027, 2, 8)))
    assert not any(ev["module_id"] == "rewe" for ev in exam_prep.lectures_on(cfg, schedule, breaks,
                                                                           date(2027, 1, 18)))


def test_moves_carry_data_and_todos_with_backup():
    from utils import storage

    storage.ensure_dirs()
    (storage.MODULE_DIR / "rewe.json").write_text(json.dumps({
        "chapters": [], "formulas": [],
        "nacharbeit": {"vl:2027-01-18": {"text": "A"}, "vl:2027-01-25": {"text": "B"}},
        "exercise_feedback": {"ex:2027-01-18:11": {"good": "gut"}, "ex:2027-01-18:1": {"good": "bleibt"}},
    }), encoding="utf-8")
    storage.load_todos().update({"rewe:vl:2027-01-18:nacharbeit": True, "rewe:ex:2027-01-25:12": True,
                                 "_prio": {"rewe:vl:2027-02-01:nacharbeit": 1}})
    storage.save_todos()
    storage.reload_all()
    data = storage.load_module("rewe")
    assert data["nacharbeit"] == {"vl:2027-01-25": {"text": "A"}, "vl:2027-02-01": {"text": "B"}}
    assert data["exercise_feedback"] == {"ex:2027-01-25:11": {"good": "gut"}, "ex:2027-01-18:1": {"good": "bleibt"}}
    todos = storage.load_todos()
    assert todos.get("rewe:vl:2027-01-25:nacharbeit") and todos.get("rewe:ex:2027-02-01:12")
    assert todos["_prio"] == {"rewe:vl:2027-02-08:nacharbeit": 1}
    assert list((DATA / "backups").glob("vor-terminen-rewe_*"))
    # zweites Laden verschiebt nichts mehr
    storage.reload_all()
    assert storage.load_module("rewe")["nacharbeit"] == data["nacharbeit"]
