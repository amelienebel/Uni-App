"""Teil 2: Termine und Ansichten (Etappe 1)."""

from __future__ import annotations

from datetime import timedelta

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


# ---------------------------------------------------------------------------
# Etappe 2: Punktesystem
# ---------------------------------------------------------------------------

CFG = {"targets": {"1": 10, "2": 7, "3": 4, "streichen": 2}, "factors": {"1": 3.0, "2": 2.0, "3": 1.0,
       "streichen": 0.5}, "min_gap": 0.5, "decay": {"1": 7, "2": 10, "3": 14, "streichen": 21}}


def _hist(day, correct, self_grade, hints=0, **extra):
    return {"date": day, "source": "training", "question_id": "q", "level": "sc", "correct": correct,
            "self": self_grade, "hints": hints, **extra}


def _data(history=None, **mastery_extra):
    return {"topics": {"vl1": {"topics": [{"id": "t1", "title": "Thema", "minitopics": [
        {"id": "a", "title": "A"}, {"id": "b", "title": "B"}, {"id": "c", "title": "C"}]}]}},
        "mastery": {"a": {"history": history or [], **mastery_extra}}}


def test_points_table_and_limits():
    from utils import points

    mt = {"id": "a"}
    assert points.quiz_points(True, "einfach") == 4 and points.quiz_points(True, "mittel") == 2
    assert points.quiz_points(True, "schwer") == 0 and points.quiz_points(False, "einfach") == 0
    assert points.quiz_points(False, "mittel") == -1 and points.quiz_points(False, "schwer") == -2
    assert points.quiz_points("partial", "einfach") == 0
    # Tipp ohne Einfluss
    assert points.points(_data([_hist("2026-12-01", True, "einfach", hints=2)]), mt, date(2026, 11, 10), cfg=CFG) == 6
    # Obergrenze 12, Untergrenze 0
    many = [_hist(f"2026-11-{d:02d}", True, "einfach") for d in range(1, 6)]
    assert points.points(_data(many), mt, date(2026, 11, 10), cfg=CFG) == 12
    low = [_hist(f"2026-11-{d:02d}", False, "schwer") for d in range(1, 4)]
    assert points.points(_data(low + [_hist("2026-11-09", True, "mittel")]), mt, date(2026, 11, 10), cfg=CFG) == 2
    assert [points.half(v) for v in (4, 2, -2, -1, 0)] == [2, 1, -1, 0, 0]


def test_points_from_tasks_and_status():
    from utils import points

    mt = {"id": "a"}
    d = _data(nacharbeit={"rating": "sicher", "date": "2026-11-01"},
              exercise_flags=[{"exercise_id": "ex1", "kind": "gut", "date": "2026-11-02"},
                              {"exercise_id": "ex1", "kind": "schlecht", "date": "2026-11-02"},
                              {"exercise_id": "ex1#2", "kind": "gut", "date": "2026-11-03"}])
    # Start 2 + sicher 1 + Blatt 1 schwächste (schlecht −1) + 2. Durchgang gut 1 = 3
    assert points.points(d, mt, date(2026, 11, 10), cfg=CFG) == 3
    assert points.status({"mastery": {}}, {"id": "x"}, CFG) == "neu"
    d["priority"] = {"a": {"analysis": "3"}}
    assert points.target(d, mt, CFG) == 4 and points.status(d, mt, CFG, date(2026, 11, 10)) == "wird sicher"
    d["priority"]["a"]["own"] = "streichen"
    assert points.priority(d, mt) == "streichen" and points.status(d, mt, CFG, date(2026, 11, 10)) == "sicher"


def test_points_decay_per_priority_retroactive():
    from utils import points

    mt = {"id": "a"}
    d = _data([_hist("2026-12-01", True, "einfach"), _hist("2026-12-02", True, "einfach")])  # 10, Prio 2
    d["points_v2"] = {"active": True, "since": "2026-12-20"}
    assert points.points(d, mt, today=date(2026, 12, 11), cfg=CFG) == 10
    assert points.points(d, mt, today=date(2026, 12, 12), cfg=CFG) == 9   # 10 Tage nach der letzten Frage, rückwirkend
    assert points.points(d, mt, today=date(2026, 12, 22), cfg=CFG) == 8   # nach jeder weiteren Frist erneut
    assert points.points(d, mt, today=date(2027, 3, 1), cfg=CFG) == 5     # unter dem Ziel weiter, max. 7 − 2
    d["mastery"]["b"] = {"nacharbeit": {"rating": "sicher", "date": "2026-11-01"}}  # nie gefragt
    assert points.points(d, {"id": "b"}, today=date(2027, 3, 1), cfg=CFG) == 3     # kein Verfall
    assert points.overdue(d, {"id": "b"}, today=date(2027, 3, 1), cfg=CFG) is None
    assert points.overdue(d, mt, today=date(2026, 12, 12), cfg=CFG) == 0
    assert points.overdue(d, mt, today=date(2026, 12, 11), cfg=CFG) is None
    d["priority"] = {"a": {"own": "1"}}                                    # Prio 1: Ziel 10, Frist 7 Tage
    assert points.points(d, mt, today=date(2026, 12, 9), cfg=CFG) == 9
    d["priority"] = {"a": {"own": "streichen"}}                            # Streichen: 21 Tage
    assert points.points(d, mt, today=date(2026, 12, 22), cfg=CFG) == 10
    assert points.points(d, mt, today=date(2026, 12, 23), cfg=CFG) == 9
    summary = points.overdue_summary(d, today=date(2026, 12, 23), cfg=CFG)
    assert summary["streichen"]["overdue"] == 1 and summary["streichen"]["lost"] == 1


def test_weight_min_gap():
    from utils import points

    d = _data([_hist("2026-12-01", True, "einfach"), _hist("2026-12-02", True, "einfach")])
    assert points.weight(d, {"id": "a"}, CFG) == 2.0 * 0.5          # sicher: Mindestlücke
    assert points.weight(d, {"id": "b"}, CFG) == 2.0 * (7 - 2)      # neu


def test_scored_mts_multi():
    from utils import question_bank as qb

    mc = {"id": "q", "minitopic_id": "a", "main_mt": "a", "minitopic_ids": ["a", "b"], "type": "mc",
          "correct_indices": [0, 2], "option_mts": ["a", "a", "b", "b", "a"]}
    res = {m: (c, full) for m, c, full in qb.scored_mts(mc, [0, 3], False)}
    assert res == {"a": (True, True), "b": (False, True)}
    sc = {"id": "q", "minitopic_id": "a", "main_mt": "a", "minitopic_ids": ["a", "c"], "type": "sc",
          "correct_indices": [1]}
    assert qb.scored_mts(sc, [1], True) == [("a", True, True), ("c", True, False)]
    old = {"id": "q", "minitopic_id": "a", "type": "sc", "correct_indices": [1]}
    assert qb.scored_mts(old, [0], False) == [("a", False, True)]


def test_store_mts_after_shuffle():
    from utils import question_bank as qb

    q = {"type": "mc", "options": list("ABCDE"), "correct_indices": [0], "option_notes": list("vwxyz"),
         "option_mts": [0, 0, 1, 1, 0]}
    qb.shuffle_options(q)
    stored = {"type": "mc"}
    qb._store_mts(stored, q, {"mt": {"id": "a"}, "extra": [{"id": "b"}]})
    for opt, mt_id in zip(q["options"], stored["option_mts"]):
        assert mt_id == ("b" if opt in "CD" else "a")
    assert stored["minitopic_ids"] == ["a", "b"] and stored["main_mt"] == "a"


def test_reuse_after_14_days_or_20_answers():
    from utils import question_bank as qb

    q = {"id": "q1", "minitopic_id": "a", "type": "sc", "used_in": [1, 2, 3], "retired": True}
    session = {"started_at": "2026-12-10T10:00:00", "items": [{"question_id": "q1", "self": "einfach"}]}
    d = {"questions": [q], "sessions": [session], "points_v2": {"active": True}}
    assert qb.reusable_v2(d, "a", "sc", {}, today="2026-12-20") is None
    assert qb.reusable_v2(d, "a", "sc", {}, today="2026-12-24")["id"] == "q1"   # 14 Tage, trotz 3 Einsätzen
    others = [{"question_id": f"o{i}", "self": "mittel"} for i in range(20)]
    d["sessions"].append({"started_at": "2026-12-11T10:00:00", "items": others})
    assert qb.reusable_v2(d, "a", "sc", {}, today="2026-12-12")["id"] == "q1"   # 20 andere Antworten
    q["feedback"] = [{"kind": "Unklar formuliert"}]
    assert qb.reusable_v2(d, "a", "sc", {}, today="2027-01-30") is None          # gemeldet → nie wieder


def test_switch_on_off_keeps_old_fields():
    import copy

    from utils import mastery, migration, points
    from utils.storage import load_module, save_module

    data = load_module("mathe")
    data["topics"] = _data()["topics"]
    data["mastery"] = {"a": {"history": [_hist(date.today().isoformat(), True, "einfach")], "asked": 1}}
    data["focus"] = {"a": {"level": "altklausur", "by": "user"}}
    save_module("mathe")
    before = copy.deepcopy({k: v for k, v in data.items()})
    pv = points.preview(data, {})
    assert pv["count"] == 3 and next(r for r in pv["rows"] if r["mt"]["id"] == "a")["new"] == 6
    assert not points.active(data)
    backup = migration.make_backup("vor-punkte_test", "Test")
    assert points.switch_on(["mathe"], backup) == 1
    data = load_module("mathe")
    assert points.active(data) and not (data.get("priority") or {}).get("a")   # Korrektur A: kein Fokus als Prio
    assert data["points_archive"]["points"]["a"] == 1 and data["points_archive"]["focus"] == before["focus"]
    assert all(data[k] == v for k, v in before.items())          # alte Felder unverändert
    assert mastery.points(data, {"id": "a"}) == 6 and mastery.sure_at(data, {"id": "a"}) == 7   # Prio 2
    assert points.switch_off(["mathe"]) == 1
    data = load_module("mathe")
    assert not points.active(data) and mastery.points(data, {"id": "a"}) == 1
    assert (DATA / backup / "modules" / "mathe.json").exists()


def test_plan_quiz_v2_weights_and_today_last():
    from utils import sessions

    d = _data([_hist("2026-12-18", True, "mittel")])
    d["mastery"]["b"] = {"history": [_hist("2026-12-01", True, "einfach"), _hist("2026-12-02", True, "einfach")]}
    d["mastery"]["c"] = {"history": [_hist("2026-12-01", False, "schwer")]}
    d["points_v2"] = {"active": True, "since": "2026-12-15"}
    d["priority"] = {"c": {"own": "1"}}
    slots = sessions.plan_quiz_v2(d, [{"id": "vl1"}], 3, {}, day=date(2026, 12, 18))
    assert [s["mt"]["id"] for s in slots] == ["c", "b", "a"]   # a heute schon gefragt → zuletzt
    free = sessions.plan_quiz_v2(d, [{"id": "vl1"}], 5, {}, day=date(2026, 12, 18), only={"b"})
    assert [s["mt"]["id"] for s in free] == ["b"]


def test_rate_books_each_minitopic_and_rerate():
    from utils import points, sessions
    from utils.config import load_config
    from utils.storage import load_module, save_module

    cfg = load_config()
    data = load_module("mathe")
    data["topics"] = _data()["topics"]
    data["mastery"] = {}
    data["points_v2"] = {"active": True, "since": date.today().isoformat()}
    data["questions"] = [{"id": "q1", "minitopic_id": "a", "main_mt": "a", "minitopic_ids": ["a", "c"],
                          "type": "sc", "options": list("ABCD"), "correct_indices": [1]}]
    session = {"id": "s1", "kind": "training", "started_at": "2026-12-18T10:00:00", "finished_at": None,
               "items": [{"question_id": "q1", "minitopic_id": "a", "minitopic_ids": ["a", "c"], "level": "sc",
                          "type": "sc", "hints_used": 0}]}
    data["sessions"] = [session]
    save_module("mathe")
    sessions.submit(cfg, "mathe", session, 0, [1])
    sessions.rate(cfg, "mathe", session, 0, "einfach")
    data = load_module("mathe")
    assert points.points(data, {"id": "a"}) == 6 and points.points(data, {"id": "c"}) == 4   # halbe Punkte
    assert data["mastery"]["c"]["history"][-1]["pts"] == 2
    sessions.rerate("mathe", session, 0, "mittel")
    data = load_module("mathe")
    assert points.points(data, {"id": "a"}) == 4 and points.points(data, {"id": "c"}) == 3
    assert len(data["mastery"]["a"]["history"]) == 1 and len(data["mastery"]["c"]["history"]) == 1


def test_pages_open_with_new_points():
    from streamlit.testing.v1 import AppTest

    from views.common import PAGES

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run(timeout=120)
    assert not at.exception
    for mid in ("mathe", "rewe"):
        data = at.session_state[f"_module_{mid}"]
        data["topics"] = _data()["topics"]
        data["mastery"] = {"a": {"history": [_hist("2026-12-01", True, "einfach")], "asked": 1}}
        data["points_v2"] = {"active": True, "since": "2026-12-10"}
        data["priority"] = {"a": {"analysis": "1"}}
    for label in (PAGES["quiz"], PAGES["settings"], PAGES["examplan"]):
        at.session_state["nav"] = label
        at.run(timeout=120)
        assert not at.exception, [e.message for e in at.exception]
    from utils import analysis_import as ai_
    from utils.config import load_config

    data = at.session_state["_module_mathe"]
    data["blocks"] = {"Thema": {"klausurpunkte": 10}}
    data["priority"]["a"]["block"] = "Thema"
    tables = {"mts": [["V1", "1", "A", "Thema", "", "Prio 1", ""]], "blocks": [], "tasks": []}
    data["topics"] = {"vl:2026-10-12": {"topics": [{"id": "t", "title": "T", "minitopics": [
        {"id": "a", "title": "A", "nr": "1"}, {"id": "b", "title": "B", "nr": "2"}]}]}}
    draft = ai_.new_draft(ai_.preview(load_config(), "mathe", data, tables))
    ai_.edit(draft, draft["pv"]["items"][0]["key"], marked=True)
    data["analysis_draft"] = draft
    at.sidebar.button(key="navmod_mathe").click()
    at.run(timeout=120)
    assert not at.exception, [e.message for e in at.exception]
    at.session_state["nav"] = PAGES["examplan"]
    at.run(timeout=120)
    assert not at.exception, [e.message for e in at.exception]


# ---------------------------------------------------------------------------
# Etappe 3: feste MT-Nummern, Import der Analyse, Themenblöcke
# ---------------------------------------------------------------------------

def test_fixed_mt_numbers():
    from utils import topics

    d = {"topics": {"vl1": {"topics": [{"id": "t", "title": "T", "minitopics": [
        {"id": "a"}, {"id": "x", "excluded": True}, {"id": "b"}]}]}}}
    assert topics.ensure_numbers(d)
    nrs = {m["id"]: m["nr"] for m in topics.minitopics(d, include_excluded=True)}
    assert nrs == {"a": "1", "b": "2", "x": "3"}       # wie „Minithemen für den Chat“, ausgeblendete danach
    d["topics"]["vl1"]["topics"][0]["minitopics"].insert(0, {"id": "c"})
    topics.ensure_numbers(d)
    assert topics.by_nr(d, "vl1")["4"]["id"] == "c" and topics.by_nr(d, "vl1")["1"]["id"] == "a"
    assert not topics.ensure_numbers(d)


def test_iandf_qa_sheet_removed():
    from utils import planner

    _, mods, _, _ = _ctx()
    titles = [ex["title"] for ex in planner.exercises_of(mods["invfin"])]
    assert "Tutorium: Q&A" not in titles
    idx = [ex["index"] for ex in planner.exercises_of(mods["invfin"])]
    assert 9 not in idx and idx == list(range(len(idx)))   # Nummern der anderen Blätter bleiben


def test_analysis_parsing_helpers():
    from utils import analysis_import as ai_

    assert ai_.mt_refs("1–4; V6 19–21", 7) == [(7, "1"), (7, "2"), (7, "3"), (7, "4"), (6, "19"), (6, "20"),
                                                (6, "21")]
    assert ai_.mt_refs("V3 MT 25, 33; V2 MT 56", None) == [(3, "25"), (3, "33"), (2, "56")]
    assert ai_.mt_refs("[kein MT]", None) == []
    assert ai_.lecture_nr("V7 (und V6 19–36)") == 7 and ai_.lecture_nr("V02") == 2
    assert [ai_.parse_prio(x) for x in ("Prio 1", "2", "Streichen", "Priorität 3", "?")] == ["1", "2", "streichen",
                                                                                           "3", None]
    assert ai_.parse_freq("neu 2 von 3; alt 7 von 9") == (2, 3)
    assert ai_.parse_points("30 (6 Aufgaben: WS24 A12)") == 30.0
    tables = ai_.text_tables("V\tMT\tThema\tThemenblock\tTeilthema\tPriorität\tBeleg\n"
                             "V1\t1, 2\tMengen\tMengen\tx\tPrio 1\tWS24 A1\n\n"
                             "| Themenblock | Klausurpunkte | Häufigkeit | Teilthemen |\n|---|---|---|---|\n"
                             "| Mengen | 15 | neu 3 von 3 | a |\n| Abbildungen | – | neu 1 von 3 | b |")
    c = ai_.classify(tables)
    assert len(c["mts"]) == 1 and len(c["blocks"]) == 2
    assert ai_.name_matches("Stetigkeit: Idee", "Stetige Funktionen") and not ai_.name_matches("Matrix", "Folgen")


def test_analysis_preview_and_apply():
    from utils import analysis_import as ai_, points
    from utils.config import load_config
    from utils.storage import load_module, save_module

    cfg = load_config()
    data = load_module("mathe")
    data["topics"] = {
        "vl:2026-10-12": {"topics": [{"id": "t1", "title": "Mengen", "minitopics": [
            {"id": "m1", "title": "Mengen nach Cantor", "nr": "1"}, {"id": "m2", "title": "Intervalle", "nr": "2"},
            {"id": "m3", "title": "Etwas ganz anderes", "nr": "3"}, {"id": "m4", "title": "Rest", "nr": "4"}]}]},
        "vl:2026-11-09": {"topics": [{"id": "t6", "title": "Vektoren", "minitopics": [
            {"id": "v19", "title": "Vektoren Addition", "nr": "19"}]}]},
        "vl:2026-11-16": {"topics": [{"id": "t7", "title": "Vektoren", "minitopics": [
            {"id": "w1", "title": "Vektoren Spalte", "nr": "1"}]}]}}
    data["priority"] = {"m1": {"own": "3"}}
    save_module("mathe")
    tables = {"mts": [["V1", "1, 2", "Menge nach Cantor, Intervalle", "Mengen", "", "Prio 1", "SS25 A2"],
                      ["V1", "3", "Potenzmenge", "Mengen", "", "Prio 2", ""],
                      ["V7 (und V6 19–36)", "1; V6 19", "Vektoren: Spalte", "Vektoren", "", "Prio 2", ""],
                      ["V9", "40", "gibt es nicht", "LP", "", "Prio 1", ""], ["kaputt", "", "", "", "", "", ""]],
              "blocks": [["Mengen", "15 (WS24 A1)", "neu 3 von 3", ""], ["Vektoren", "", "neu 1 von 3", ""]],
              "tasks": [["2", "A1", "V1 MT 1–2", "hoch", "wiederholen", "", ""]]}
    pv = ai_.preview(cfg, "mathe", data, tables)
    draft = ai_.new_draft(pv)
    rows = {r["key"]: r for r in ai_.rows(draft, data)}
    by = {}
    for r in rows.values():
        by.setdefault(r["mt_id"], r)
    assert by["m1"]["prio"] == "1" and by["m1"]["own"] == "3" and by["v19"]["prio"] == "2"
    assert by["m3"]["status"] == "name" and not by["m3"]["take"]          # Name weicht ab → nicht vorausgewählt
    assert by["m4"]["status"] == "block" and by["m4"]["prio"] == "1"      # ohne Zeile: häufigste im Block
    missing = next(r for r in rows.values() if r["status"] == "missing")
    assert pv["unreadable"] == ["kaputt |  |  |  |  |  | "]
    # Bearbeiten: fehlende Zeile dem Minithema m4 zuordnen, Prio von m2 ändern, Block von w1 ändern
    ai_.edit(draft, missing["key"], mt_id="m4", take=True)
    m2 = next(r for r in rows.values() if r["mt_id"] == "m2")
    ai_.edit(draft, m2["key"], prio="streichen")
    w1 = next(r for r in rows.values() if r["mt_id"] == "w1")
    ai_.edit(draft, w1["key"], block="Mengen")
    rs = ai_.rows(draft, data)
    m4 = [r for r in rs if r["mt_now"] == "m4" and r["take"]]
    assert len(m4) == 1 and m4[0]["changed"]                              # Block-Zeile m4 ist nicht ausgewählt
    m3_key = next(r["key"] for r in rs if r["mt_id"] == "m3")
    ai_.edit(draft, m3_key, mt_id="m4", take=True)                        # zweite Zeile für m4 → doppelt
    rs = ai_.rows(draft, data)
    dup = [r for r in rs if r["mt_now"] == "m4" and r["take"]]
    assert all(r["conflict"] for r in dup) and sum(r["wins"] for r in dup) == 1
    winner = next(r for r in dup if r["prio"] == "1")                     # höhere Prio ist Voreinstellung
    assert winner["wins"]
    ai_.set_winner(draft, "m4", m3_key)
    assert next(r for r in ai_.rows(draft, data) if r["key"] == m3_key)["wins"]
    ai_.save_draft("mathe", draft)
    assert load_module("mathe")["analysis_draft"]["edits"]                # Zwischenspeicher bleibt
    assert "m2" not in load_module("mathe")["priority"]                   # noch nichts übernommen
    assert ai_.apply("mathe", draft) == 5
    data = load_module("mathe")
    assert "analysis_draft" not in data
    assert data["priority"]["m1"]["analysis"] == "1" and points.priority(data, {"id": "m1"}) == "3"   # eigene bleibt
    assert data["priority"]["m2"]["analysis"] == "1" and data["priority"]["m2"]["own"] == "streichen"
    assert data["priority"]["m4"]["analysis"] == "2"                      # gewählte Zeile (Potenzmenge, Prio 2)
    assert data["priority"]["w1"]["block"] == "Mengen"
    assert data["blocks"]["Mengen"]["klausurpunkte"] == 15
    assert data["analysis_tasks"][0]["refs"] == ["1:1", "1:2"]
    shares = ai_.block_shares(data)
    assert shares["Mengen"] > shares["Vektoren"] > 0
    # späterer Import: unveränderte Analyse-Prio wird aktualisiert, eigene bleibt
    tables["mts"][0][5] = "Prio 3"
    draft = ai_.new_draft(ai_.preview(cfg, "mathe", data, tables))
    ai_.apply("mathe", draft)
    data = load_module("mathe")
    assert data["priority"]["m1"]["analysis"] == "3" and data["priority"]["m2"]["own"] == "streichen"


def test_mathe_analysis_docx_if_present():
    """Die echte Mathe-Analyse (nur wenn die Datei in dieser Umgebung liegt): alle Zeilen lesbar."""
    from utils import analysis_import as ai_

    path = Path("/root/.claude/uploads/bcda1196-feea-5068-b4e4-d5324fe89ecc/"
                "61476a15-Mathe-Klausur_Analyse_und_Lernplan.docx")
    if not path.exists():
        pytest.skip("Analyse nicht vorhanden")
    c = ai_.classify(ai_.docx_tables(path.read_bytes())[0])
    assert len(c["mts"]) > 200 and len(c["blocks"]) == 15
    assert all(ai_.lecture_nr(r[0]) and ai_.parse_prio(r[5]) and ai_.mt_refs(r[1], ai_.lecture_nr(r[0]))
               for r in c["mts"])


def test_by_blocks_two_stage():
    from utils import sessions

    d = {"blocks": {"Groß": {"klausurpunkte": 30}, "Klein": {"klausurpunkte": 10}},
         "priority": {"g1": {"block": "Groß"}, "g2": {"block": "Groß"}, "k1": {"block": "Klein"}}}
    ranked = [{"id": "k1"}, {"id": "g1"}, {"id": "g2"}]
    w = {"k1": 10.0, "g1": 6.0, "g2": 6.0}
    out = [m["id"] for m in sessions._by_blocks(d, ranked, w)]
    assert out[0] == "g1" and set(out) == {"k1", "g1", "g2"}


def test_nacharbeit_parsed_without_ai(monkeypatch):
    from utils import mastery, nacharbeit, points, storage, topics

    data = storage.load_module("mathe")
    data.setdefault("topics", {})["vl1"] = {"topics": [{"id": "t", "title": "T", "minitopics": [
        {"id": f"m{i}", "title": f"Thema {i}", "lecture_id": "vl1"} for i in range(1, 7)]}]}
    topics.ensure_numbers(data)
    monkeypatch.setattr(nacharbeit.ai, "complete_json", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    assert nacharbeit.parse_numbers("- [MT 2, 4 · Folie 3–5] x") == ["2", "4"]
    assert nacharbeit.parse_numbers("[MT 1–3 · Folie 2]") == ["1", "2", "3"]
    assert nacharbeit.parse_numbers("[MT 12a · Folie 2]") == ["12a"]
    text = ("**SICHER:**\n- [MT 1 · Folie 3–5] Definition klar\n\nWACKELIG:\n- [MT 2, 3 · Folie 6] Vorzeichen\n"
            "NICHT VERSTANDEN:\n- [MT 4 · Folie 8] Herleitung\n- ohne Nummer gar nichts\n"
            "NICHT GESCHAFFT:\n- [MT 5 · Folie 9]\n- [MT 99 · Folie 9] unbekannt\n"
            "ALS NÄCHSTES ÜBEN:\n- [MT 2] mehr Aufgaben")
    nacharbeit.save("mathe", "vl1", text)
    rows = nacharbeit.parse(data, "vl1")
    assert [r["category"] for r in rows] == ["sicher", "wackelig", "unklar", "unklar", "offen", "offen", "ueben"]
    assert rows[3]["nrs"] == [] and rows[5]["missing"] == ["99"] and rows[1]["reason"] == "Vorzeichen"
    assert nacharbeit.apply_parsed("mathe", "vl1") == 6
    mt = {m["id"]: m for m in topics.minitopics(data, "vl1")}
    assert mastery.nacharbeit_rating(data, mt["m1"]) == "sicher"
    assert mastery.nacharbeit_rating(data, mt["m4"]) == "unklar"
    assert mastery.not_worked(data, mt["m5"]) and points.events(data, "m5") == []
    assert any("mehr Aufgaben" in n for n in mastery.weak_notes(data, mt["m2"]))
    assert not nacharbeit.needs_mapping(data, "vl1")
    # Entwurf: Stufe ändern gilt erst nach Speichern
    nacharbeit.set_edit("mathe", "vl1", rows[0]["key"], category="wackelig", nrs=["1", "6"])
    assert mastery.nacharbeit_rating(data, mt["m1"]) == "sicher" and nacharbeit.has_draft(data, "vl1")
    nacharbeit.save_draft("mathe", "vl1")
    assert mastery.nacharbeit_rating(data, mt["m1"]) == "wackelig"
    assert mastery.nacharbeit_rating(data, mt["m6"]) == "wackelig" and not nacharbeit.has_draft(data, "vl1")
    assert nacharbeit.parse(data, "vl1")[0]["edited"]


def test_sheet_paste_rule_and_apply(monkeypatch):
    from utils import mastery, points, sessions, sheet_paste, storage, topics, units
    from utils.config import get_module, load_config

    sp = sheet_paste
    assert sp.stage_for("gut", "sicher") == "sicher"
    assert sp.stage_for("gut", None) == "mittel"            # fehlende Hilfe = mittel
    assert sp.stage_for("gut", "mittel") == "mittel"
    assert sp.stage_for("mittel", "sicher") == "mittel"
    assert sp.stage_for("gut", "unsicher") == "unsicher"    # niedrigere gewinnt
    assert sp.stage_for("schlecht", "sicher") == "unsicher"
    assert sp.help_stage("… · Hilfe: Rückfrage, Lösung")[0] == "unsicher"
    assert sp.help_stage("Hilfe: keine")[0] == "sicher" and sp.help_stage("ohne Angabe")[0] is None
    assert sp.refs("V2 MT 45, V7 MT 3") == [(2, "45"), (7, "3")]
    assert sp.refs("V2 MT 45, 46; V3 MT 1–3") == [(2, "45"), (2, "46"), (3, "1"), (3, "2"), (3, "3")]
    assert sp.task_name("Lief gut · Aufgabe 3b) · [V2 MT 1]") == "A3b"

    cfg = load_config()
    data = storage.load_module("mathe")
    lecs = {lec["nr"]: lec for lec in sessions.lectures(cfg, "mathe", data)}
    data.setdefault("topics", {})
    for nr in (1, 2):
        lid = lecs[nr]["id"]
        data["topics"][lid] = {"topics": [{"id": f"t{nr}", "title": "T", "minitopics": [
            {"id": f"v{nr}m{i}", "title": f"Thema {i}", "lecture_id": lid} for i in range(1, 4)]}]}
    topics.ensure_numbers(data)
    ex = units.all_units(cfg, get_module(cfg, "mathe"), data)[1][2]
    data["analysis_tasks"] = [{"blatt": sp.sheet_nr(ex), "aufgabe": "A9", "refs": ["1:3"]}]
    text = ("Lief gut · A1 · [V1 MT 1] · Mengen · Hilfe: keine\n"
            "Ging so · A2 · [V1 MT 2, V2 MT 1] · Vorzeichen · Grund: Eile · Hilfe: Hinweis\n"
            "Lief schlecht · A3 · [kein MT] · Beweis · Hilfe: Lösung\n"
            "Lief gut · A4 · [V2 MT 9] · unbekannt\n")
    sp.save_text("mathe", ex, 1, text)
    monkeypatch.setattr(sp.ai, "complete_json", lambda *a, **k: {"links": [{"line": 1, "minitopics": [1]}]})
    assert sp.map_missing(cfg, "mathe", ex, 1) == 1        # nur die Zeile mit [kein MT]
    rows = sp.parse(cfg, "mathe", data, ex, 1)
    assert [r["stage"] for r in rows] == ["sicher", "mittel", "unsicher", "mittel"]
    assert rows[2]["ai"] and rows[3]["missing"] == ["V2 MT 9"]
    assert sp.apply(cfg, "mathe", ex, 1) == 4
    rating = {m["id"]: mastery.exercise_rating(data, m, ex["id"]) for m in topics.minitopics(data)}
    assert rating["v1m1"] == "schlecht"     # A1 sicher, aber per KI auch A3 unsicher → schwächste
    assert rating["v1m2"] == "mittel" and rating["v2m1"] == "mittel"
    assert [e["delta"] for e in points.events(data, "v1m1")] == [-1]
    assert "A9" in mastery.exercise_tasks(data, {"id": "v1m3"}, ex["id"])   # aus der Aufgabentabelle
    assert sp.task_stages(cfg, "mathe", data, ex)["A3"] == "unsicher"
    assert not sessions.needs_exercise_mapping(data, ex)
    # Stufe ändern (Entwurf) → erst nach Übernehmen
    sp.set_edit("mathe", ex, 1, rows[1]["key"], stage="unsicher")
    assert mastery.exercise_rating(data, {"id": "v1m2"}, ex["id"]) == "mittel"
    sp.apply(cfg, "mathe", ex, 1)
    assert mastery.exercise_rating(data, {"id": "v1m2"}, ex["id"]) == "schlecht"
    # 2. Durchgang getrennt; „gut“ schließt offene Schwächen des 1.
    sp.save_text("mathe", ex, 2, "Lief gut · A2 · [V1 MT 2] · klappt · Hilfe: keine")
    sp.apply(cfg, "mathe", ex, 2)
    flags = mastery.peek(data, "v1m2")["exercise_flags"]
    assert {f["exercise_id"] for f in flags} == {ex["id"], ex["id"] + "#2"}
    assert not any(f["open"] for f in flags if f["exercise_id"] == ex["id"])


def test_second_round_per_task(monkeypatch):
    from utils import exam_prep, second_round, sessions, sheet_paste, storage, topics, units
    from utils.config import get_module, load_config

    sr = second_round
    assert sr.recommend("überspringen", "unsicher") == "wiederholen"
    assert sr.recommend("überspringen", "mittel") == "optional"
    assert sr.recommend("wiederholen", "mittel") == "wiederholen"
    assert sr.recommend("überspringen", "sicher") == "überspringen"
    assert sr.recommend(None, None) == "optional"

    cfg = load_config()
    data = storage.load_module("mathe")
    lec = {x["nr"]: x for x in sessions.lectures(cfg, "mathe", data)}[1]
    data.setdefault("topics", {})[lec["id"]] = {"topics": [{"id": "t", "title": "T", "minitopics": [
        {"id": "m1", "title": "A", "lecture_id": lec["id"]}]}]}
    topics.ensure_numbers(data)
    ex = units.all_units(cfg, get_module(cfg, "mathe"), data)[1][2]
    nr = sheet_paste.sheet_nr(ex)
    data["analysis_tasks"] = [{"blatt": nr, "aufgabe": "A1", "empfehlung": "wiederholen", "refs": []},
                              {"blatt": nr, "aufgabe": "A2", "empfehlung": "überspringen", "refs": []},
                              {"blatt": nr, "aufgabe": "A3", "empfehlung": "überspringen", "refs": []}]
    sheet_paste.save_text("mathe", ex, 1, "Lief schlecht · A2 · [V1 MT 1] · x · Hilfe: Lösung\n"
                                          "Ging so · A4 · [V1 MT 1] · y · Hilfe: Hinweis")
    rows = {r["task"]: r for r in sr.rows(cfg, "mathe", data, ex)}
    assert rows["A1"]["choice"] == "wiederholen" and rows["A2"]["choice"] == "wiederholen"
    assert rows["A3"]["choice"] == "überspringen"
    assert rows["A4"]["choice"] == "optional" and rows["A4"]["no_analysis"]
    sr.set_choice("mathe", ex, "A3", "optional")
    assert sr.split(cfg, "mathe", data, ex) == (["A1", "A2"], ["A3", "A4"], 4)
    data["analysis_tasks"][2]["empfehlung"] = "wiederholen"          # neuer Import ändert eigene Wahl nicht
    assert {r["task"]: r for r in sr.rows(cfg, "mathe", data, ex)}["A3"]["choice"] == "optional"
    items = [it for it in exam_prep.module_items(cfg, "mathe", data) if it.get("unit_id") == ex["id"]]
    assert [it.get("optional", False) for it in items] == [False, True]
    assert items[0]["key"] == units.second_round_key(ex) and items[0]["title"].endswith("Aufgabe 1, 2")
    assert items[0]["share"] == 0.5


def test_split_minitopic_and_exam_profile(monkeypatch):
    from utils import mastery, points, question_bank, split, storage, topics

    data = storage.load_module("mathe")
    data.setdefault("topics", {})["vl1"] = {"topics": [{"id": "t", "title": "T", "minitopics": [
        {"id": "big", "title": "Groß", "lecture_id": "vl1", "slides": [{"doc_id": "d", "pages": list(range(1, 11))}]},
        {"id": "small", "title": "Klein", "lecture_id": "vl1", "slides": [{"doc_id": "d", "pages": [11]}]}]}]}
    topics.ensure_numbers(data)
    data["mastery"] = {"big": {"history": [{"date": "2026-12-01", "source": "training", "question_id": "q",
                                            "level": "sc", "correct": True, "self": "einfach", "hints": 0}]}}
    data["priority"] = {"big": {"analysis": "1", "themes": ["Teil A", "Teil B"]}}
    cands = split.candidates(data)
    assert [m["id"] for m, _ in cands] == ["big"] and "10 Folien" in cands[0][1]
    parts = split.default_parts(data, cands[0][0])
    assert [p["title"] for p in parts] == ["Teil A", "Teil B"]
    assert parts[0]["slides"][0]["pages"] == [1, 2, 3, 4, 5]
    storage.save_module("mathe")
    new = split.apply_split("mathe", "big", parts)
    data = storage.load_module("mathe")
    assert [m["nr"] for m in new] == ["1a", "1b"]
    visible = [m["id"] for m in topics.minitopics(data, "vl1")]
    assert "big" not in visible and visible[:2] == [m["id"] for m in new]
    orig = next(m for m in topics.minitopics(data, "vl1", include_excluded=True) if m["id"] == "big")
    assert orig["excluded"] and orig["split_into"] == [m["id"] for m in new]
    assert mastery.peek(data, new[0]["id"])["history"] == data["mastery"]["big"]["history"]
    assert data["priority"][new[1]["id"]]["analysis"] == "1"
    assert topics.by_nr(data, "vl1")["1b"]["id"] == new[1]["id"]
    assert not topics.ensure_numbers(data)                        # Buchstaben-Nummern bleiben
    assert points.status(data, orig) == points.status(data, new[0])
    # Klausurprofil: nur bei geändertem Text neu
    calls = []
    monkeypatch.setattr(question_bank.ai, "is_available", lambda: True)
    monkeypatch.setattr(question_bank.ai, "complete", lambda *a, **k: calls.append(1) or "Profil\\nTypische Fallen:")
    assert question_bank.exam_profile({"modules": [{"id": "mathe", "name": "Mathe"}]}, "mathe", data) == ""
    data["analysis_prose"] = {"text": "Klausur: 10 Aufgaben"}
    cfg = {"modules": [{"id": "mathe", "name": "Mathe"}]}
    assert question_bank.needs_profile(data)
    question_bank.exam_profile(cfg, "mathe", data)
    question_bank.exam_profile(cfg, "mathe", data)
    assert len(calls) == 1 and not question_bank.needs_profile(data)
    data["analysis_prose"]["text"] = "neu"
    assert question_bank.needs_profile(data)


def test_focus_priority_dropped_on_load():
    from utils import points, storage

    data = storage.load_module("mathe")
    data["priority"] = {"a": {"analysis": "3", "source": "fokus"}, "b": {"analysis": "1", "source": "analyse"},
                        "c": {"analysis": "3", "source": "fokus", "own": "1"}}
    storage.save_module("mathe")
    assert storage._drop_focus_priority(data)
    assert data["priority"]["a"] == {"fokus_prio": "3"} and data["priority"]["b"]["analysis"] == "1"
    assert points.priority(data, {"id": "a"}) == "2" and points.without_analysis(data, {"id": "a"})
    assert points.priority(data, {"id": "c"}) == "1"
    assert not storage._drop_focus_priority(data)


def test_partial_analysis_import():
    from utils import analysis_import as ai_
    from utils.config import load_config
    from utils.storage import load_module, save_module

    cfg = load_config()
    data = load_module("mathe")
    data["topics"] = {
        "vl:2026-10-12": {"topics": [{"id": "t1", "title": "Mengen", "minitopics": [
            {"id": "m1", "title": "Mengen", "nr": "1"}, {"id": "m2", "title": "Intervalle", "nr": "2"}]}]},
        "vl:2026-10-19": {"topics": [{"id": "t2", "title": "Folgen", "minitopics": [
            {"id": "f1", "title": "Folgen", "nr": "1"}, {"id": "f2", "title": "Reihen", "nr": "2"}]}]}}
    data["priority"] = {"m1": {"analysis": "1", "source": "analyse"}, "m2": {"analysis": "3", "own": "1"}}
    data["blocks"] = {"Mengen": {"klausurpunkte": 15, "punkte_text": "15", "haeufigkeit": "neu 3 von 3"}}
    data["analysis_tasks"] = [{"blatt": "1", "aufgabe": "A1", "refs": ["1:1"], "empfehlung": "wiederholen"}]
    data["analysis_prose"] = {"text": "Ganze Analyse"}
    save_module("mathe")
    tables = {"mts": [["V2", "1", "Folgen", "Folgen", "", "Prio 1", ""]],
              "blocks": [["Mengen", "20", "neu 3 von 4", ""], ["Folgen", "10", "neu 2 von 4", ""]],
              "tasks": [["2", "A1", "V2 MT 1", "hoch", "optional", "", ""]], "prose": "Nur V2"}
    pv = ai_.preview(cfg, "mathe", data, tables)
    assert pv["contained"] == [2] and pv["analysed"] == [2] and pv["not_analysed"] == [1] and pv["partial"]
    statuses = {r["mt_id"]: r["status"] for r in pv["items"]}
    assert statuses == {"f1": "ok", "f2": "block"}               # V1 wird nicht als „ohne Zeile“ markiert
    changes = {c["name"]: c["kind"] for c in ai_.block_changes(data, pv)}
    assert changes == {"Mengen": "geändert", "Folgen": "neu"}
    draft = ai_.new_draft(pv)
    assert pv["prose_changed"] and not draft["update_profile"]   # Teildatei → Profil nur auf Nachfrage
    ai_.apply("mathe", draft)
    data = load_module("mathe")
    assert data["priority"]["m1"]["analysis"] == "1" and data["priority"]["m2"] == {"analysis": "3", "own": "1"}
    assert data["priority"]["f1"]["analysis"] == "1"
    assert data["blocks"]["Mengen"]["klausurpunkte"] == 20 and data["blocks"]["Folgen"]["klausurpunkte"] == 10
    assert {t["blatt"] for t in data["analysis_tasks"]} == {"1", "2"}  # Blatt 1 bleibt
    assert data["analysis_prose"]["text"] == "Ganze Analyse"
    pv2 = ai_.preview(cfg, "mathe", load_module("mathe"), tables)
    d2 = ai_.new_draft(pv2)
    d2["update_profile"] = True
    ai_.apply("mathe", d2)
    assert load_module("mathe")["analysis_prose"]["text"] == "Nur V2"


# ---------------------------------------------------------------------------
# Etappe 4: Tagesplan
# ---------------------------------------------------------------------------

def _dp_items(specs, day, flexible=False):
    from utils.dayplan import Item

    return [Item(k, m, kind, day + timedelta(days=dd), mins, prio, flexible=flexible,
                 todo={"key": k, "title": k, "due": day + timedelta(days=dd)})
            for k, m, kind, dd, mins, prio in specs]


def _window(day, a="09:00", b="17:00"):
    from datetime import datetime, time

    return [(datetime.combine(day, time.fromisoformat(a)), datetime.combine(day, time.fromisoformat(b)))]


def test_dayplan_capacity_pauses_and_quiz():
    from datetime import date

    from utils import dayplan

    d0 = date(2027, 1, 11)
    free = {d0 + timedelta(days=i): _window(d0 + timedelta(days=i)) for i in range(10)}
    items = _dp_items([(f"k{i}", f"m{i % 3}", "Übungsblatt", 0, 120, 9) for i in range(6)], d0)
    out = dayplan.allocate(free, items, d0, 40)
    day = out["days"][d0]
    work = sum((e["end"] - e["start"]).seconds // 60 for e in day if e["type"] == "block")
    pauses = [e for e in day if e["type"] == "pause"]
    assert work <= 8 * 60 - 30 and pauses  # nie über die Lernzeit, Pause nach 3 Std.
    for a, b in zip(day, day[1:]):
        assert a["end"] <= b["start"]  # keine Überschneidung
    run = 0
    for e in day:  # nie mehr als 3 Std. am Stück
        run = 0 if e["type"] == "pause" else run + (e["end"] - e["start"]).seconds // 60 * (e["type"] == "block")
        assert run <= 180
    assert all(k in out["late"] for k in out["day_of"] if out["last_day"][k] > d0)  # alles fällig am 1. Tag
    assert not any(e["type"] == "quiz" for e in day)  # Fälliges füllt den Tag, Quiz entfällt


def test_dayplan_mixing_share_and_quiz_at_end():
    from datetime import date

    from utils import dayplan

    d0 = date(2027, 1, 11)
    free = {d0 + timedelta(days=i): _window(d0 + timedelta(days=i), "09:00", "15:00") for i in range(14)}
    items = _dp_items([("a1", "mathe", "Übungsblatt", 9, 60, 9), ("a2", "mathe", "Übungsblatt", 9, 60, 9),
                       ("a3", "mathe", "Übungsblatt", 9, 60, 9), ("b1", "vwl", "Nacharbeit", 9, 60, 9),
                       ("c1", "exrw", "Nacharbeit", 9, 60, 9)], d0, flexible=True)
    out = dayplan.allocate(free, items, d0, 40)
    blocks = [e for e in out["days"][d0] if e["type"] == "block"]
    mods = [e["module_id"] for e in blocks]
    assert all(x != y for x, y in zip(mods, mods[1:]))  # nie zweimal dasselbe Modul hintereinander
    assert sum(1 for m in mods if m == "mathe") * 60 <= 0.5 * out["free_minutes"][d0]
    assert out["days"][d0][-1]["type"] == "quiz"  # Quiz am Ende des Tages, füllt den Rest
    assert not out["late"] and not out["leftover"]
    # normale To-dos nie vor ihre Frist, freie Zeit = Quiz
    items = _dp_items([("z", "mathe", "Übungsblatt", 3, 60, 1)], d0)
    out = dayplan.allocate(free, items, d0, 40)
    assert out["day_of"]["z"] == d0 + timedelta(days=3)
    quiz = sum((e["end"] - e["start"]).seconds // 60 for e in out["days"][d0] if e["type"] == "quiz")
    assert quiz >= 6 * 60 - 30 - 15


def test_dayplan_today_marks_moved_and_prep_spacing():
    from datetime import date

    from utils import dayplan

    d0 = date(2027, 1, 11)
    free = {d0 + timedelta(days=i): _window(d0 + timedelta(days=i), "09:00", "11:00") for i in range(10)}
    items = _dp_items([("due", "vwl", "Übungsblatt", 0, 60, 9), ("t1", "mathe", "Nacharbeit", 5, 90, 9),
                       ("t2", "exrw", "Nacharbeit", 5, 90, 9)], d0)
    items[1].today = items[2].today = True
    out = dayplan.allocate(free, items, d0, 0)
    assert out["day_of"]["t1"] == d0  # „Heute machen“ zuerst
    assert "t2" in out["moved"] and out["last_day"]["t2"] > d0  # Rest passt nicht → morgen, mit Vermerk
    assert out["day_of"]["due"] == d0 + timedelta(days=1) and "due" in out["late"]
    # 2. Durchgänge desselben Moduls nicht an zwei Tagen hintereinander, wenn es Alternativen gibt
    items = _dp_items([("r1", "mathe", "2. Durchgang", 9, 60, 9), ("r2", "mathe", "2. Durchgang", 9, 60, 9),
                       ("n1", "vwl", "Nacharbeit", 9, 60, 9), ("n2", "exrw", "Nacharbeit", 9, 60, 9),
                       ("n3", "statistik", "Nacharbeit", 9, 60, 9)], d0, flexible=True)
    out = dayplan.allocate(free, items, d0, 0)
    assert out["day_of"]["r1"] == d0 and out["day_of"]["n1"] == d0
    assert out["day_of"]["n2"] == out["day_of"]["n3"] == d0 + timedelta(days=1)
    assert out["day_of"]["r2"] == d0 + timedelta(days=2)
    # optional nur in Restzeit, nie verspätet
    items = _dp_items([("x", "mathe", "Übungsblatt", 0, 120, 9), ("o", "mathe", "2. Durchgang", 0, 30, 9)], d0)
    items[1].optional = True
    out = dayplan.allocate(free, items, d0, 0)
    assert "o" not in out["day_of"] and "o" not in out["late"]


def test_dayplan_full_plan_recomputes_and_today_button():
    from datetime import date, datetime

    from utils import dayplan, storage
    from utils.config import load_config

    cfg = load_config()
    storage.load_settings()["study_times"] = ["09:00-15:00"] * 7
    storage.save_settings()
    now = datetime(2027, 1, 12, 10, 7)
    p = dayplan.plan(cfg, now)
    first = p["days"][date(2027, 1, 12)]
    assert all(e["start"] >= datetime(2027, 1, 12, 10, 10) for e in first if e["type"] in ("block", "quiz", "pause"))
    assert dayplan.planned_minutes(100) == 110 and dayplan.planned_minutes(43) == 45
    key = next(iter(p["day_of"]), None)
    if key:
        dayplan.set_today(key, True, now.date())
        assert key in dayplan.today_marks(storage.load_todos(), now.date())
        p2 = dayplan.plan(cfg, now)  # nach dem Speichern neu berechnet
        assert p2 is not p and p2["day_of"][key] == now.date()
        dayplan.set_today(key, False, now.date())


# ---------------------------------------------------------------------------
# Nachträge 20.12.: Tutorium nur nach oben, feste MT-Bezeichnung, Kopieren, Priorität im Quiz
# ---------------------------------------------------------------------------

def test_tutorial_counts_only_upwards_once_per_day():
    from utils import mastery, points

    def flag(ex, kind, day):
        return {"exercise_id": ex, "kind": kind, "date": day, "open": False}

    d = _data(exercise_flags=[flag("tut:5:1", "schlecht", "2026-12-01"), flag("tut:6:1", "gut", "2026-12-02"),
                              flag("tut:7:1", "gut", "2026-12-02")],
              exercise_hits=[{"exercise_id": "tut:5:1", "tasks": ["A1"]}])
    evs = [e for e in points.events(d, "a") if e["kind"] == "blatt"]
    assert sorted(e["delta"] for e in evs) == [0, 1]  # schlecht 0, gut +1, zweites „gut“ am selben Tag nicht
    assert not mastery.in_exercise(d, {"id": "a"})     # Tutorium zählt nicht für Klausurnähe
    d2 = _data(exercise_flags=[flag("ex:5:1", "schlecht", "2026-12-01")])
    assert [e["delta"] for e in points.events(d2, "a") if e["kind"] == "blatt"] == [-1]  # Übungsblatt voll


def test_mt_label_and_copy_text():
    from utils import mtlabel, storage, units
    from utils.config import get_module, load_config

    cfg = load_config()
    data = storage.load_module("mathe")
    lecs = units.all_units(cfg, get_module(cfg, "mathe"), data)[0]
    lec = lecs[1]
    data["topics"] = {lec["id"]: {"topics": [{"id": "t1", "title": "Thema", "minitopics": [
        {"id": "m1", "title": "Erstes", "nr": "1"}, {"id": "m2", "title": "Weg", "nr": "2", "excluded": True},
        {"id": "m3", "title": "Drittes", "nr": "3"}, {"id": "m4", "title": "Teil", "nr": "12a"}]}]}}
    storage.save_module("mathe")
    text = mtlabel.copy_text(data)
    assert text.splitlines() == [f"V{lec['nr']} MT 1 Erstes", f"V{lec['nr']} MT 3 Drittes",
                                 f"V{lec['nr']} MT 12a Teil"]  # feste Nummer, ausgeblendete fehlen
    assert mtlabel.ref(data, {"id": "m3", "nr": "3"}) == f"V{lec['nr']} MT 3"


def test_set_own_priority_from_quiz():
    from utils import points, storage

    data = storage.load_module("vwl")
    points.set_own("vwl", "mtx", "1")
    assert data["priority"]["mtx"]["own"] == "1"
    points.set_own("vwl", "mtx", None)
    assert "own" not in data["priority"]["mtx"]


def test_today_timeline_minitopics_tab_and_points_table():
    from streamlit.testing.v1 import AppTest

    from utils import units
    from utils.config import get_module, load_config
    from views.common import PAGES

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["nav"] = PAGES["today"]
    at.run(timeout=120)
    assert not at.exception, [e.message for e in at.exception]
    assert any("Tagesplan" in s.value for s in at.subheader)
    cfg = load_config()
    data = at.session_state["_module_mathe"]
    lec = units.all_units(cfg, get_module(cfg, "mathe"), data)[0][1]
    data["topics"] = {lec["id"]: {"topics": [{"id": "t1", "title": "Thema", "minitopics": [
        {"id": "m1", "title": "Erstes", "nr": "1"}]}]}}
    from views.common import MODULE_TABS

    at.session_state["nav"] = PAGES["module"]
    at.session_state["nav_module"] = "mathe"
    at.session_state["mtabs_mathe"] = MODULE_TABS[1]
    at.run(timeout=120)
    assert not at.exception, [e.message for e in at.exception]
    assert any("Punkte je Minithema" in e.label for e in at.expander)
    at.session_state["unit_mathe"] = lec["id"]
    at.run(timeout=120)
    assert not at.exception, [e.message for e in at.exception]
    assert any("Minithemen" in t.label for t in at.tabs)
    assert any(f"V{lec['nr']} MT 1 Erstes" in c.value for c in at.code)


# ---------------------------------------------------------------------------
# 01.01.2027: Pausen, Mathe-Fristen, anklickbarer Plan, Listen im Ablauf, gemeinsamer Arbeitsspeicher
# ---------------------------------------------------------------------------

def test_mathe_sheets_due_day_after_discussion():
    from utils import exam_prep, planner

    cfg, mods, schedule, breaks = _ctx()
    exs = {ex["title"].split(" –")[0]: ex for ex in planner.exercises_of(mods["mathe"])}
    due = {k: planner.exercise_due(mods["mathe"], ex, schedule, breaks).isoformat() for k, ex in exs.items()}
    assert due["Übungsblatt 11"] == "2027-01-12" and due["Übungsblatt 12"] == "2027-01-19"
    assert due["Übungsblatt 10"] == "2026-12-22" and len(exs) == 12  # kein Blatt 13
    todos = [t for t in _todos(cfg, schedule, breaks, date(2026, 12, 28), 5)
             if t["module_id"] == "mathe" and t["kind"] == "Übungsblatt"]
    assert [t["due"].isoformat() for t in todos] == ["2027-01-12", "2027-01-19"]
    ev = exam_prep.fixed_events(cfg, date(2027, 1, 25), date(2027, 1, 25), {})
    assert [(e["title"], e["start"], e["end"]) for e in ev] == [("Mathe Fragestunde", "14:00", "16:00")]


def test_break_state_counts_taken_pauses():
    from datetime import datetime

    from utils.timelog import break_state

    def s(a, b):
        return datetime(2027, 1, 4, *map(int, a.split(":"))), datetime(2027, 1, 4, *map(int, b.split(":")))

    at = s("12:30", "12:30")[0]
    assert break_state([s("09:00", "12:00")], [s("12:00", "12:30")], at) == {"run": 0, "total": 180, "pauses": 1}
    assert break_state([s("09:00", "12:30")], [], at) == {"run": 210, "total": 210, "pauses": 0}
    # zu kurz zählt nicht, zwei kurze zusammen schon
    assert break_state([s("09:00", "10:00"), s("10:10", "12:30")], [s("10:00", "10:10")], at)["run"] == 200
    assert break_state([s("09:00", "10:00"), s("10:15", "11:00"), s("11:15", "12:30")],
                       [s("10:00", "10:15"), s("11:00", "11:15")], at) == {"run": 75, "total": 180, "pauses": 1}
    # nach 6 Std. am Stück eine Pause → keine weitere direkt danach
    late = s("15:30", "15:30")[0]
    assert break_state([s("09:00", "15:00")], [s("15:00", "15:30")], late)["pauses"] == 2


def test_taken_and_running_pause_in_dayplan(monkeypatch):
    from datetime import datetime

    from utils import dayplan, storage, timelog
    from utils.config import load_config

    cfg = load_config()
    storage.load_settings()["study_times"] = ["09:00-19:00"] * 7
    storage.save_settings()
    day = date(2027, 1, 9)  # Samstag
    clock = [datetime(2027, 1, 9, 9, 0)]
    monkeypatch.setattr(timelog, "now", lambda: clock[0])

    def first_entry():
        p = dayplan.plan(cfg, clock[0])
        return p["days"][day][0]

    timelog.start("x", "vwl", "Nacharbeit", "Lernen")
    clock[0] = datetime(2027, 1, 9, 12, 0)
    timelog.start_pause()
    assert timelog.running() is None and timelog.day_totals(day, day)[day] == 180
    clock[0] = datetime(2027, 1, 9, 12, 10)
    e = first_entry()
    assert e["type"] == "pause" and e["running"] and (e["end"].hour, e["end"].minute) == (12, 30)
    assert dayplan.plan(cfg, clock[0])["days"][day][1]["type"] != "pause"
    clock[0] = datetime(2027, 1, 9, 12, 30)
    timelog.end_pause(resume=True)
    assert timelog.running()["key"] == "x" and timelog.pause() is None
    assert timelog.pauses(day, day)[0]["minutes"] == 30
    timelog.stop()
    assert first_entry()["type"] != "pause"  # Pause ist gemacht – nicht gleich noch eine
    assert timelog.day_totals(day, day)[day] == 180  # Pause zählt nicht als Lernzeit
    timelog.delete_pause(timelog.pauses(day, day)[0]["id"])
    clock[0] = datetime(2027, 1, 9, 12, 2)
    assert first_entry()["type"] == "pause"  # ohne Pause wäre sie jetzt dran


def test_shared_memory_and_external_change():
    import streamlit as st

    from utils import storage

    data = storage.load_module("vwl")
    data["marker"] = 1
    storage.save_module("vwl")
    st.session_state.pop("_module_vwl", None)  # wie eine neue Sitzung
    assert storage.load_module("vwl") is data
    path = storage.MODULE_DIR / "vwl.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["marker"] = 2
    path.write_text(json.dumps(raw), encoding="utf-8")
    assert storage.load_module("vwl")["marker"] == 2  # von außen geändert → neu gelesen


def test_calendar_fetch_does_not_block_twice(monkeypatch):
    import requests

    from utils import calendar_feed as cf

    calls = []

    def fail(url, timeout):
        calls.append(url)
        raise requests.ConnectionError("weg")

    monkeypatch.setattr(requests, "get", fail)
    for store in (cf._cache, cf._failed):
        monkeypatch.setattr(cf, store is cf._cache and "_cache" or "_failed", {})
    settings = {"calendar_url": "webcal://example.invalid/x"}
    for _ in range(3):
        assert cf.windows(settings, date(2027, 1, 4), date(2027, 1, 5))[1].startswith("fehler")
    assert len(calls) == 1


def test_click_plan_lists_and_minitopics_on_exercise():
    from streamlit.testing.v1 import AppTest

    from utils import storage, units
    from utils.config import get_module, load_config
    from views.common import PAGES, plan_action

    from datetime import datetime

    cfg = load_config()
    lecs, exs = units.all_units(cfg, get_module(cfg, "mathe"), storage.load_module("mathe"))
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["nav"] = PAGES["module"]
    at.session_state["nav_module"] = "mathe"
    at.run(timeout=120)
    assert at.segmented_control(key="abl_view_mathe").value == "Nach Thema"
    at.segmented_control(key="abl_view_mathe").set_value("Alle Übungen").run(timeout=120)
    assert sum(1 for b in at.button if (b.key or "").startswith("list_mathe_")) == len(exs)
    at.segmented_control(key="abl_view_mathe").set_value("Alle Vorlesungen").run(timeout=120)
    assert sum(1 for b in at.button if (b.key or "").startswith("list_mathe_")) == len(lecs)
    data = at.session_state["_module_mathe"]
    data["topics"] = {lecs[0]["id"]: {"topics": [{"id": "t1", "title": "Thema", "minitopics": [
        {"id": "m1", "title": "Erstes", "nr": "1"}]}]}}
    at.session_state["unit_mathe"] = exs[0]["id"]
    at.run(timeout=120)
    assert not at.exception, [e.message for e in at.exception]
    assert any("V1 MT 1 Erstes" in c.value for c in at.code)

    start = datetime(2027, 1, 25, 14)
    assert plan_action({"type": "pause", "start": start}) is None
    assert plan_action({"type": "quiz", "start": start})[1] == ("quiz",)
    assert plan_action({"type": "event", "start": start, "module_id": "mathe"})[1] == ("mathe", None)

    at.session_state["nav"] = PAGES["today"]
    at.run(timeout=120)
    at.button(key="pause_start_today").click().run(timeout=120)
    assert not at.exception, [e.message for e in at.exception]
    at.button(key="pause_end_side").click().run(timeout=120)
    assert not at.exception and at.button(key="pause_start_today")
    for page in ("week", "time"):
        at.session_state["nav"] = PAGES[page]
        at.run(timeout=120)
        assert not at.exception, [e.message for e in at.exception]
