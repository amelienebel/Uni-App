"""Blattnummern, Aufgabennamen und falsch gelesene Rückmeldungen (erfundene Daten, ohne KI)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from test_csv_import import TASK_HEAD, _csv, _tasks_csv
from test_teil2 import clean_data  # noqa: F401 - räumt data/ auf

COUNTS = {1: 2, 2: 6, 3: 7, 4: 9, 5: 12, 6: 14, 7: 18, 8: 5, 9: 4}
NAMES = {1: ["1-1", "1-2"], 2: ["1-3", "1.1", "1-4", "1.2", "1.3", "1-5"], 9: ["2.1", "2.2", "2.3", "2-1"]}


def _file(extra: tuple = ()) -> bytes:
    lines = [f"{b};{a};V1 MT 1;hoch;wiederholen;"
             + (f"Aufgabe {NAMES[b][a - 1]}: Text" if b in NAMES else "Text") + ";Beleg"
             for b, n in COUNTS.items() for a in range(1, n + 1)]
    return _csv(TASK_HEAD, *lines, *extra)


def _setup(module: str = "rewe"):
    from utils import sessions, storage, topics
    from utils.config import load_config

    cfg = load_config()
    storage.reload_all()
    (storage.MODULE_DIR / f"{module}.json").unlink(missing_ok=True)   # jeder Test beginnt leer
    data = storage.load_module(module)
    lec = sessions.lectures(cfg, module, data)[0]["id"]
    data["topics"] = {lec: {"topics": [{"id": "t", "title": "T", "minitopics": [
        {"id": f"m{i}", "title": f"MT {i}", "lecture_id": lec} for i in (1, 2, 3)]}]}}
    topics.ensure_numbers(data)
    storage.save_module(module)
    return cfg, data


def _exs(cfg, data, module="rewe"):
    from utils import sheet_numbers

    return sheet_numbers.exercises(cfg, module, data)


def test_rewe_import_finds_all_sheets_and_repeats():
    from utils import csv_import as ci, storage, task_names as tn

    cfg, data = _setup()
    rows = ci.read(_file())[1]
    pv = ci.preview(cfg, "rewe", data, None, rows)
    assert len(pv["parts"]) == 77 and all(len(p["units"]) == 1 for p in pv["parts"]) and not pv["stale"]
    unit = {p["blatt"]: p["units"][0] for p in pv["parts"]}
    assert unit["2"].startswith("Übungsaufgaben 1-3") and unit["9"].startswith("Übungsaufgabe 2-1")
    assert unit["5"].startswith("Typisierung")
    label = {t["key"]: tn.label_task(t["new"]) for t in pv["tasks"]}
    assert label[("2", "A1")] == "1-3" and label[("9", "A1")] == "2.1" and label[("3", "A1")] == "Blatt 3, Aufgabe 1"
    ci.apply("rewe", pv)
    path = storage.MODULE_DIR / "rewe.json"
    raw = path.read_bytes()
    again = ci.preview(cfg, "rewe", storage.load_module("rewe"), None, rows)
    assert ci.changes(again) == 0 and ci.apply("rewe", again) == 0 and path.read_bytes() == raw


def test_already_imported_tasks_are_linked_and_old_ones_only_deleted_on_choice():
    from utils import csv_import as ci, sheet_paste as sp, storage

    cfg, data = _setup()
    data["analysis_tasks"] = [{"blatt": "Blatt 3", "aufgabe": "A1", "empfehlung": "optional", "refs": []},
                              {"blatt": "3", "aufgabe": "A99", "empfehlung": "optional", "refs": []}]
    ex3 = next(e for e in _exs(cfg, data) if e["sheet_no"] == "3")
    assert len(sp.analysis_tasks(data, ex3)) == 2
    pv = ci.preview(cfg, "rewe", data, None, ci.read(_file())[1])
    assert [t["aufgabe"] for t in pv["stale"]] == ["A99"]
    ci.apply("rewe", pv)
    assert len(storage.load_module("rewe")["analysis_tasks"]) == 78     # nicht doppelt, alte bleibt
    assert ci.remove_tasks("rewe", {("3", "A99")}) == 1 and ci.remove_tasks("rewe", {("3", "A99")}) == 0
    assert len(storage.load_module("rewe")["analysis_tasks"]) == 77
    assert list((storage.DATA_DIR / "backups").glob("vor-aufgaben-loeschen-rewe_*"))


def test_number_by_hand_unique_and_kept():
    from utils import csv_import as ci, sheet_numbers as sn, sheet_paste as sp, storage

    cfg, data = _setup()
    new = next(e for e in _exs(cfg, data) if e["title"] == "Case 2.4–2.6")
    assert sn.current(new) is None and sp.sheet_nr(new) == "2.4"       # ohne Feld wie bisher
    with pytest.raises(ValueError, match="hat schon"):
        sn.save(cfg, "rewe", {new["id"]: "9"})
    with pytest.raises(ValueError, match="Zahl"):
        sn.save(cfg, "rewe", {new["id"]: "zehn"})
    before = {k: copy.deepcopy(v) for k, v in data.items()}
    assert sn.save(cfg, "rewe", {new["id"]: "Blatt 10"}) == 1 and sn.save(cfg, "rewe", {new["id"]: "10"}) == 0
    assert list((storage.DATA_DIR / "backups").glob("vor-blattnummern-rewe_*"))
    data = storage.load_module("rewe")
    assert {k: v for k, v in data.items() if k != "sheet_numbers"} == before
    pv = ci.preview(cfg, "rewe", data, None, ci.read(_file(("10;1;V1 MT 2;hoch;wiederholen;x;y",)))[1])
    assert [p["units"] for p in pv["parts"]][-1] == ["Case 2.4–2.6"]
    sn.save(cfg, "rewe", {new["id"]: ""})
    assert sp.sheet_nr(next(e for e in _exs(cfg, data) if e["id"] == new["id"])) == "2.4"


def test_other_modules_unchanged():
    from utils import csv_import as ci, sheet_numbers as sn, sheet_paste as sp, storage, task_names as tn, units
    from utils.config import get_module, load_config

    cfg = load_config()
    for m in ("mathe", "invfin", "vwl", "statistik"):
        data = storage.load_module(m)
        for ex in units.all_units(cfg, get_module(cfg, m), data)[1]:
            assert not ex["sheet_no"] and tn.names(data, ex) == {}, ex["title"]
    data = storage.load_module("statistik")
    pv = ci.preview(cfg, "statistik", data, None, ci.read(_tasks_csv())[1])
    assert all(len(p["units"]) == 1 for p in pv["parts"])
    part = next(e for e in _exs(cfg, data, "statistik") if e.get("sheet_part"))
    assert "geteilten" in sn.problem(cfg, "statistik", data, {part["id"]: "20"})
    vwl = storage.load_module("vwl")
    ex = _exs(cfg, vwl, "vwl")[1]
    sn.save(cfg, "vwl", {ex["id"]: "2"})
    both = [e for e in units.all_units(cfg, get_module(cfg, "vwl"), vwl)[1] if e["index"] == ex["index"]]
    assert [e["sheet_no"] for e in both] == ["2", None]                # Tutoriumsblatt bleibt, wie es ist
    assert sp.task_name("Aufgabe 1-3") == "A1"


def test_read_names():
    from utils import task_names as tn

    known = {"1-3": "A1", "1.1": "A2", "1-4": "A3"}
    for line, want in {"Lief gut · Aufgabe 1-3 · x": "A1", "Lief gut · Aufgabe 1–4b) · x": "A3b",
                       "Ging so · Case 1.1 · x": "A2", "Lief gut · 1-4 · x": "A3", "Lief gut: 1.1 Text": "A2",
                       "Lief gut · Case-Aufgabe 1.1 · x": "A2", "Aufgabe 1.7 · x": "1.7", "Ging so · A3 · x": "A3",
                       "Lief gut · Folie 1-3 · x": "", "Lief gut · Aufgabe 1-4 ist klar": "A3",
                       "- **Lief gut** · 1-3 · x · Hilfe: keine": "A1"}.items():
        assert tn.read(line, known) == want, line
    assert tn.read("Aufgabe 1-3", {}) == "A1"


def _paste_old(cfg, data):
    """Rückmeldung, wie sie vor dieser Änderung gespeichert wurde (Aufgaben falsch gelesen)."""
    from utils import sheet_paste as sp

    ex2 = next(e for e in _exs(cfg, data) if e["sheet_no"] == "2")
    ex9 = next(e for e in _exs(cfg, data) if e["sheet_no"] == "9")
    for ex, text in ((ex2, "Lief gut · Aufgabe 1-3 · [V1 MT 1] · x · Hilfe: keine\n"
                           "Lief schlecht · Aufgabe 1-4 · [V1 MT 2] · x · Hilfe: Lösung"),
                     (ex9, "Lief schlecht · Aufgabe 2.1 · [V1 MT 3] · x · Hilfe: Lösung")):
        sp.save_text("rewe", ex, 1, text)
        data["task_names_ok"] = []
        sp.apply(cfg, "rewe", ex, 1)
    return ex2, ex9


@pytest.mark.parametrize("import_first", [False, True])
def test_old_feedback_list_then_fix(import_first):
    from utils import csv_import as ci, mastery, points, sheet_paste as sp, storage, task_names as tn, topics

    cfg, data = _setup()
    ex2, ex9 = _paste_old(cfg, data)
    if import_first:
        ci.apply("rewe", ci.preview(cfg, "rewe", data, None, ci.read(_file())[1]))
    before = copy.deepcopy(data)
    rows = [(r["old"], r["new"]) for r in tn.wrong(cfg, "rewe", data)]
    assert rows == ([("A1", "A3"), ("A2", "A1")] if import_first else [("A1", "1-3"), ("A1", "1-4"), ("A2", "2.1")])
    assert data == before and sp.task_stages(cfg, "rewe", data, ex9) == {"A2": "unsicher"}   # ohne Zustimmung wie bisher
    pts = {m["id"]: points.points(data, m) for m in topics.minitopics(data)}
    assert tn.fix(cfg, "rewe") == len(rows)
    assert tn.wrong(cfg, "rewe", data) == [] and tn.fix(cfg, "rewe") == 0
    assert list((storage.DATA_DIR / "backups").glob("vor-aufgabennamen-rewe_*"))
    want = "A1" if import_first else "2.1"
    assert sp.task_stages(cfg, "rewe", data, ex9) == {want: "unsicher"}
    assert want in mastery.exercise_tasks(data, {"id": "m3"}, ex9["id"])
    assert "A2" not in mastery.exercise_tasks(data, {"id": "m3"}, ex9["id"])
    assert pts == {m["id"]: points.points(data, m) for m in topics.minitopics(data)}
    for mt, e in data["mastery"].items():
        assert e["exercise_flags"] == before["mastery"][mt]["exercise_flags"]
    assert data["sheet_paste"] == before["sheet_paste"]
    if not import_first:  # späterer Import findet die Namen trotzdem
        ci.apply("rewe", ci.preview(cfg, "rewe", data, None, ci.read(_file())[1]))
        assert sp.task_stages(cfg, "rewe", data, ex2) == {"A1": "sicher", "A3": "unsicher"}


def test_new_feedback_is_read_right():
    from utils import sheet_paste as sp, storage, task_names as tn

    cfg, data = _setup()
    ex9 = next(e for e in _exs(cfg, data) if e["sheet_no"] == "9")
    sp.save_text("rewe", ex9, 1, "Lief schlecht · Aufgabe 2.1 · [V1 MT 3] · x · Hilfe: Lösung")
    assert sp.task_stages(cfg, "rewe", storage.load_module("rewe"), ex9) == {"2.1": "unsicher"}
    assert tn.wrong(cfg, "rewe", data) == []


def test_ui():
    from streamlit.testing.v1 import AppTest

    from utils import storage

    cfg, data = _setup()
    _paste_old(cfg, data)
    data["analysis_tasks"] = [{"blatt": "3", "aufgabe": "A99", "empfehlung": "optional", "refs": []}]
    storage.save_module("rewe")
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=120)
    at.run()
    at.sidebar.button(key="navmod_rewe").click().run()
    at.button(key="names_fix_rewe").click().run()
    assert not at.exception, [e.message for e in at.exception]
    up = [u for u in at.get("file_uploader") if u.proto.label.startswith("Minithemen und")]
    up[0].set_value([("a.csv", _file(("10;1;V1 MT 2;hoch;wiederholen;x;y",)), "text/csv")])
    at.run()
    new = next(e for e in _exs(cfg, data) if e["title"] == "Case 2.4–2.6")["id"]
    taken = next(e for e in _exs(cfg, data) if e["sheet_no"] == "9")["id"]
    at.selectbox(key="sheet_for_rewe_10").select(taken).run()
    assert at.button(key="sheets_go_rewe").disabled
    at.selectbox(key="sheet_for_rewe_10").select(new).run()
    at.button(key="sheets_go_rewe").click().run()
    assert not at.exception, [e.message for e in at.exception]
    at.button(key="csv_go_rewe").click().run()
    stored = json.loads((storage.MODULE_DIR / "rewe.json").read_text(encoding="utf-8"))
    assert stored["sheet_numbers"] == {new: "10"} and len(stored["analysis_tasks"]) == 79
    assert len(stored["task_names_ok"]) == 2
    for uid in (new, taken):   # Übungsseite mit Blattnummer und Aufgabennamen
        at.query_params["seite"], at.query_params["modul"], at.query_params["einheit"] = "module", "rewe", uid
        page = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=120)
        for k in ("seite", "modul", "einheit"):
            page.query_params[k] = at.query_params[k]
        page.run()
        assert not page.exception, [e.message for e in page.exception]
        assert any(t.label == "Blattnummer" for t in page.text_input)
