"""Teil 2, Etappe 3 (3.10): 2. Durchgang je Aufgabe.

Empfehlung aus der Aufgabentabelle der Analyse (wiederholen / optional / überspringen) plus feste Regel mit der
Bewertung aus dem 1. Durchgang: unsicher → wiederholen, mittel → mindestens optional, sicher → Empfehlung der
Analyse. Für Aufgaben aus dem CSV-Import (source „csv“) gilt stattdessen `planned_csv`: „wiederholen“ immer,
„optional“ nur bei Klausurnähe mittel UND schlecht gelaufen, sonst nie automatisch. Aufgaben ohne Analyse: optional (Etikett „ohne Analyse“). Eigene Wahl in
data["second_round_tasks"][blatt][aufgabe] = {"choice", "by": "user", "at"} wird nie überschrieben. Keine KI."""

from __future__ import annotations

import re

from utils import sheet_paste
from utils.storage import load_module, now_iso, save_module

CHOICES = ("wiederholen", "optional", "überspringen")
_RANK = {"überspringen": 0, "optional": 1, "wiederholen": 2}


def norm_choice(text: str) -> str | None:
    s = (text or "").strip().lower()
    if s.startswith("wieder"):
        return "wiederholen"
    if s.startswith("opt"):
        return "optional"
    if s.startswith(("über", "ueber", "skip")):
        return "überspringen"
    return None


def norm_task(text: str) -> str:
    text = (text or "").strip()
    if re.fullmatch(r"\d+[a-z]?", text):
        return "A" + text
    return sheet_paste.task_name(text) or text


def _task_key(name: str):
    m = re.match(r"A?(\d+)([a-z]?)", name or "", re.I)
    return (int(m.group(1)), m.group(2)) if m else (999, name)


def recommend(analysis: str | None, stage: str | None) -> str:
    base = analysis or "optional"
    if stage == "unsicher":
        return "wiederholen"
    if stage == "mittel":
        return base if _RANK[base] >= _RANK["optional"] else "optional"
    return base


def planned_csv(analysis: str | None, naehe: str, stage: str | None) -> bool:
    """Automatisch einplanen? Gilt für Aufgaben aus dem CSV-Import."""
    if analysis == "wiederholen":
        return True
    return analysis == "optional" and naehe not in ("gering", "keine") and stage == "unsicher"


def _stages(cfg: dict, module_id: str, data: dict, ex: dict, known: set[str]) -> dict[str, str]:
    """Stufe je Aufgabe im 1. Durchgang; bei geteilten Blättern auch aus der Rückmeldung der anderen Teile (die eigene
    zählt zuerst). Teilaufgaben („A3b“) zählen zur Aufgabe der Analyse („A3“), die schwächste Stufe gewinnt."""
    from utils import units
    from utils.config import get_module

    sources = [ex]
    if ex.get("sheet_part"):
        nr = sheet_paste.sheet_nr(ex)
        sources += [e for e in units.all_units(cfg, get_module(cfg, module_id), data)[1]
                    if e["id"] != ex["id"] and e.get("sheet_part") and sheet_paste.sheet_nr(e) == nr]
    out: dict[str, str] = {}
    for src in sources:
        cur: dict[str, str] = {}
        for task, stage in sheet_paste.task_stages(cfg, module_id, data, src).items():
            name = norm_task(task)
            main = re.sub(r"[a-z]$", "", name)
            name = main if name not in known and main in known else name
            if sheet_paste.in_part(name, ex):
                cur[name] = min(cur.get(name, stage), stage, key=sheet_paste.STAGES.index)
        for name, stage in cur.items():
            out.setdefault(name, stage)
    return out


def own_choices(data: dict, ex: dict) -> dict:
    return (data.get("second_round_tasks") or {}).get(ex["id"]) or {}


def rows(cfg: dict, module_id: str, data: dict, ex: dict) -> list[dict]:
    """Je Aufgabe: {task, analysis, grund, stage, reco, choice, planned, own, no_analysis, naehe, mts}."""
    analysis = {}
    csv = False
    for t in sheet_paste.analysis_tasks(data, ex):
        name = norm_task(t.get("aufgabe", ""))
        if name:
            analysis[name] = {"choice": norm_choice(t.get("empfehlung", "")), "grund": t.get("grund", ""),
                              "naehe": t.get("naehe", ""), "mts": t.get("mts", ""), "csv": t.get("source") == "csv"}
            csv = csv or t.get("source") == "csv"
    stages = _stages(cfg, module_id, data, ex, set(analysis))
    own = own_choices(data, ex)
    names = sorted(set(analysis) | set(stages) | set(own), key=_task_key)
    out = []
    for name in names:
        a = (analysis.get(name) or {}).get("choice")
        stage = stages.get(name)
        info = analysis.get(name) or {}
        mine = (own.get(name) or {}).get("choice")
        if info.get("csv") or (csv and not info):  # auf Blättern mit CSV zählt nur die Aufgabentabelle
            reco = a or "optional"
            planned = planned_csv(a, info.get("naehe", ""), stage)
        else:
            reco = recommend(a, stage)
            planned = reco != "überspringen"
        if mine:  # von Hand gewählt gilt immer
            planned = mine != "überspringen"
        out.append({"task": name, "analysis": a, "grund": (analysis.get(name) or {}).get("grund", ""),
                    "stage": stage, "reco": reco, "choice": mine or reco, "own": bool(mine), "planned": planned,
                    "naehe": info.get("naehe", ""), "mts": info.get("mts", ""),
                    "no_analysis": name not in analysis})
    return out


def set_choice(module_id: str, ex: dict, task: str, choice: str | None) -> None:
    """Eigene Wahl speichern; None = zurück zum Vorschlag."""
    data = load_module(module_id)
    store = data.setdefault("second_round_tasks", {}).setdefault(ex["id"], {})
    if choice is None:
        store.pop(task, None)
    else:
        store[task] = {"choice": choice, "by": "user", "at": now_iso()}
    save_module(module_id)


def split(cfg: dict, module_id: str, data: dict, ex: dict) -> tuple[list[str], list[str], int] | None:
    """(wiederholen, optional, Anzahl Aufgaben) oder None, wenn keine Aufgaben bekannt sind (ganzes Blatt)."""
    rs = rows(cfg, module_id, data, ex)
    if not rs:
        return None
    return ([r["task"] for r in rs if r["planned"] and r["choice"] == "wiederholen"],
            [r["task"] for r in rs if r["planned"] and r["choice"] == "optional"], len(rs))
