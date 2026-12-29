"""CSV-Import der Klausuranalyse (erfundene Daten, ohne KI)."""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path

import pytest

from test_teil2 import clean_data  # noqa: F401 - räumt data/ auf

MT_HEAD = "V;MT;Thema;Themenblock;Teilthema;Priorität;Beleg"
TASK_HEAD = "Blatt;Aufgabe;MT-Nummer(n);Klausurnähe;Empfehlung zweiter Durchgang;Grund;Beleg"
SHEETS = {1: 5, 2: 14, 3: 7, 4: 4, 5: 8, 6: 7, 7: 6, 8: 7}


def _csv(head: str, *lines: str) -> bytes:
    return ("\ufeff" + "\r\n".join([head, *lines]) + "\r\n").encode("utf-8")


def _setup():
    from utils import sessions, storage, topics
    from utils.config import load_config

    cfg = load_config()
    data = storage.load_module("statistik")
    lecs = {x["nr"]: x["id"] for x in sessions.lectures(cfg, "statistik", data)}
    titles = {1: ["Merkmal", "Varianz $s^2$", "Rang", "Stichprobe"], 2: ["Modus", "Median"]}
    data["topics"] = {lecs[v]: {"topics": [{"id": f"t{v}", "title": "T", "minitopics": [
        {"id": f"m{v}_{i}", "title": t, "lecture_id": lecs[v]} for i, t in enumerate(names, 1)]}]}
        for v, names in titles.items()}
    topics.ensure_numbers(data)
    data["points_v2"] = {"active": True, "since": "2026-12-01"}
    return cfg, data


def _tasks_csv(special: dict | None = None) -> bytes:
    lines = []
    for blatt, n in SHEETS.items():
        for a in range(1, n + 1):
            naehe, reco = (special or {}).get((blatt, a), ("hoch", "wiederholen"))
            lines.append(f"{blatt};{a};V1 MT 1, 3–4;{naehe};{reco};Grund;Beleg")
    return _csv(TASK_HEAD, *lines)


def test_read_and_names():
    from utils import csv_import as ci

    kind, rows = ci.read(_csv(MT_HEAD, 'V1;1;Merkmal;A;x;Prio 1;"a; b"'))
    assert kind == "mts" and rows[0]["Beleg"] == "a; b"
    with pytest.raises(ci.CsvError):
        ci.read(b"a;b\n1;2\n")
    assert ci.same_name("Varianz s²", "Varianz $s^2$") and ci.same_name("Verteilung von p̂", "Verteilung von $\\hat{p}$")
    assert ci.same_name("Kendalls τ_b: Formel", "Kendalls $\\tau_b$: Formel")
    assert not ci.same_name("KI für µ bei bekanntem σ²", "KI für $\\mu$ bei unbekanntem $\\sigma^2$")
    assert not ci.same_name("Fehler 1. Art im Beispiel", "Fehler 2. Art im Beispiel")
    assert not ci.same_name("Schätzung für µ bei bekanntem σ²", "Schätzung für $\\sigma^2$ bei bekanntem $\\mu$")
    assert not ci.same_name("χ²-Verteilung: Definition", "t-Verteilung: Definition")
    assert not ci.same_name("Fehler 1. Art für μ", "Fehler 2. Art für μ")


def test_import_preview_apply_repeat():
    from utils import csv_import as ci, points, storage

    cfg, data = _setup()
    data["mastery"] = {"m1_1": {"asked": 2, "history": [
        {"date": "2026-12-01", "correct": True, "self": "einfach", "pts": 4},
        {"date": "2026-12-05", "correct": True, "self": "einfach", "pts": 4}]}}
    data["priority"] = {"m2_1": {"own": "1"}}
    data["questions"] = [{"id": "q", "minitopic_id": "m1_1"}]
    storage.save_module("statistik")
    raw = _csv(MT_HEAD, "V1;1;Merkmal;A;Grund;Prio 1;x", "V1;2;Varianz s²;A;Streuung;Prio 3;y",
               "V1;3;Ganz anderer Name;A;z;Prio 1;y", "V2;1;Modus;A;Lage;Streichen;nicht belegt",
               "V9;77;Neu;A;z;Prio 1;y", "V1;4;Stichprobe;A;z;Prio 7;y")
    mts, tasks = ci.read(raw)[1], ci.read(_tasks_csv())[1]
    before = copy.deepcopy(data)
    pv = ci.preview(cfg, "statistik", data, mts, tasks)
    assert json.dumps(data, default=str) == json.dumps(before, default=str)   # Vorschau ändert nichts
    assert [m["status"] for m in pv["mts"]] == ["new", "new", "name", "new", "missing"]
    assert [b["grund"] for b in pv["bad"]] == ["nicht lesbar"]
    day = date(2026, 12, 29)
    diff = ci.points_diff(data, pv, day)   # 10 Punkte ab 05.12.: Prio 2 (10 Tage) → 8, Prio 1 (7 Tage, Boden 8) → 8
    assert (diff["up"], diff["down"]) == (0, 0)
    assert ci.points_diff(data, pv, date(2026, 12, 12))["down"] == 1          # Frist 7 statt 10 Tage, rückwirkend
    assert ci.apply("statistik", pv) == 3 + 58
    assert list((storage.DATA_DIR / "backups").glob("vor-csv-statistik_*/modules/statistik.json"))
    data = storage.load_module("statistik")
    mt = {m["id"]: {"id": m["id"]} for m in pv_mts(data)}
    assert points.priority(data, mt["m2_1"]) == "1" and data["priority"]["m2_1"]["analysis"] == "streichen"
    assert data["priority"]["m1_2"]["teilthema"] == "Streuung" and "m1_3" not in data["priority"]
    for field in ("mastery", "questions", "topics"):
        assert data[field] == before[field]
    # zweiter Import: nichts zu tun, Datei und Punkte gleich
    path = storage.MODULE_DIR / "statistik.json"
    raw_file = path.read_bytes()
    again = ci.preview(cfg, "statistik", data, mts, tasks)
    assert ci.changes(again) == 0 and ci.apply("statistik", again) == 0 and path.read_bytes() == raw_file
    d2 = ci.points_diff(data, again, day)
    assert d2["up"] == d2["down"] == 0
    # abweichender Name erst nach ausdrücklicher Auswahl
    pv = ci.preview(cfg, "statistik", data, mts, None, {"V1 MT 3"})
    assert ci.changes(pv) == 1


def pv_mts(data):
    from utils import topics

    return topics.minitopics(data, include_excluded=True)


def test_tasks_split_sheets_and_plan_rules():
    from utils import csv_import as ci, exam_prep, second_round as sr, storage, units
    from utils.config import get_module

    cfg, data = _setup()
    special = {(1, 1): ("keine", "überspringen"), (1, 3): ("mittel", "optional"), (1, 4): ("gering", "optional"),
               (2, 12): ("mittel", "optional")}
    pv = ci.preview(cfg, "statistik", data, None, ci.read(_tasks_csv(special))[1])
    assert len(pv["parts"]) == 58 and all(len(p["units"]) == 1 for p in pv["parts"])
    assert {(p["blatt"], p["aufgabe"]) for p in pv["parts"] if p["outside"]} == {
        ("2", "A10"), ("2", "A11"), ("2", "A12"), ("2", "A13"), ("2", "A14"), ("5", "A8"), ("6", "A7"), ("8", "A7")}
    part = {(p["blatt"], p["aufgabe"]): p["units"][0] for p in pv["parts"]}
    assert "A1–A4" in part[("2", "A4")] and "A5–A9" in part[("2", "A14")] and part[("7", "A1")].endswith("(A1)")
    ci.apply("statistik", pv)
    data = storage.load_module("statistik")
    exs = units.all_units(cfg, get_module(cfg, "statistik"), data)[1]
    blatt1 = next(e for e in exs if e["title"].startswith("Blatt 1"))

    def planned():
        its = [i for i in exam_prep.module_items(cfg, "statistik", data) if i["kind"] == "2. Durchgang"]
        assert all(i.get("tasks") for i in its)      # „Einführung“ ohne Aufgaben ist nicht dabei
        return ([t for i in its if not i.get("optional") for t in i["tasks"]],
                [t for i in its if i.get("optional") for t in i["tasks"]])

    assert [len(x) for x in planned()] == [54, 0]
    # alles auf Blatt 1 und 2 schlecht gelaufen: nur „optional“ mit Klausurnähe mittel kommt dazu
    data["sheet_paste"] = {blatt1["id"]: {"text": "\n".join(
        f"Lief schlecht · A{i} · [V1 MT 1] · x · Hilfe: Lösung" for i in (1, 3, 4)) + "\n"
        "Lief schlecht · A9b · [V1 MT 1] · x · Hilfe: Lösung"}}
    first = next(e for e in exs if e["title"].endswith("(A1–A4)"))
    data["sheet_paste"][first["id"]] = {"text": "Lief schlecht · A12a · [V1 MT 1] · x · Hilfe: Lösung"}
    assert planned()[1] == ["A3", "A12"] and len(planned()[0]) == 54
    # von Hand
    sr.set_choice("statistik", blatt1, "A4", "optional")
    assert planned()[1] == ["A3", "A4", "A12"]
    sr.set_choice("statistik", blatt1, "A1", "wiederholen")
    assert len(planned()[0]) == 55


def test_optional_after_repeat():
    from datetime import datetime, timedelta

    from utils import dayplan as dp

    d0 = date(2027, 1, 4)
    free = {d0 + timedelta(days=i): [(datetime(2027, 1, 4 + i, 9), datetime(2027, 1, 4 + i, 13))] for i in range(8)}
    due = date(2027, 1, 11)
    items = [dp.Item(k, "statistik", "2. Durchgang", due, 60, not_before=nb, optional=o, flexible=True,
                     todo={"title": k, "due": due})
             for k, nb, o in (("opt", d0, True), ("r1", d0, False), ("r2", d0, False),
                              ("spaeter", date(2027, 1, 10), False))]
    out = dp.allocate(free, items, d0, last=due)
    assert max(out["day_of"]["r1"], out["day_of"]["r2"]) <= out["day_of"]["opt"] < out["day_of"]["spaeter"]


def test_streichen_only_after_all_introduced():
    from utils import sessions

    mts = [{"id": f"p{i}", "title": "x"} for i in range(6)] + [{"id": f"s{i}", "title": "y"} for i in range(4)]
    d = {"topics": {"vl1": {"topics": [{"id": "t", "title": "T", "minitopics": mts}]}},
         "points_v2": {"active": True, "since": "2026-12-01"}, "mastery": {},
         "priority": {f"s{i}": {"analysis": "streichen"} for i in range(4)}}
    day = date(2026, 12, 29)

    def ids(n):
        return [s["mt"]["id"] for s in sessions.plan_quiz_v2(d, [{"id": "vl1"}], n, {}, day=day)]

    for i in range(5):
        d["mastery"][f"p{i}"] = {"asked": 1, "history": [{"date": "2026-12-20", "correct": True, "self": "mittel"}]}
    assert not any(x.startswith("s") for x in ids(10))         # p5 noch nie gefragt
    d["mastery"]["p5"] = {"asked": 1, "history": [{"date": "2026-12-20", "correct": True, "self": "mittel"}]}
    got = ids(5)
    assert sum(x.startswith("s") for x in got) == 1 and got[-1].startswith("s")
    free = sessions.plan_quiz_v2(d, [{"id": "vl1"}], 3, {}, day=day, only={"s1"})
    assert [s["mt"]["id"] for s in free] == ["s1"]


def test_docx_saved_once_and_view():
    from streamlit.testing.v1 import AppTest

    from utils import csv_import as ci, storage

    storage.load_module("statistik")
    assert ci.save_docx("statistik", "Analyse.docx", b"PK1") == "neu"
    assert ci.save_docx("statistik", "Analyse.docx", b"PK1") == "unverändert"
    assert ci.save_docx("statistik", "Analyse.docx", b"PK2") == "aktualisiert"
    docs = [d for d in storage.load_module("statistik")["documents"] if d["doc_type"] == "analyse"]
    assert len(docs) == 1 and storage.read_data_file(docs[0]["path"]) == b"PK2"

    root = Path(__file__).resolve().parent.parent
    cfg, data = _setup()
    raw = _csv(MT_HEAD, "V1;1;Merkmal;A;Grund;Prio 1;x", "V1;3;Anders;A;z;Prio 1;y", "V9;77;Neu;A;z;Prio 1;y")
    storage.save_module("statistik")
    at = AppTest.from_file(str(root / "app.py"), default_timeout=120)
    at.run(timeout=120)
    at.sidebar.button(key="navmod_statistik").click()
    at.run(timeout=120)
    up = [u for u in at.get("file_uploader") if u.proto.label.startswith("Minithemen und")]
    assert up and not at.exception
    up[0].set_value([("a.csv", raw, "text/csv"), ("b.csv", _tasks_csv(), "text/csv")])
    at.run(timeout=120)
    assert not at.exception, [e.message for e in at.exception]
    at.button(key="csv_go_statistik").click()
    at.run(timeout=120)
    assert not at.exception, [e.message for e in at.exception]
    data = json.loads((storage.MODULE_DIR / "statistik.json").read_text(encoding="utf-8"))
    assert len(data["analysis_tasks"]) == 58 and data["priority"]["m1_1"]["analysis"] == "1"
