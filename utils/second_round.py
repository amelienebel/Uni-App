"""Teil 2, Etappe 3 (3.10): 2. Durchgang je Aufgabe.

Empfehlung aus der Aufgabentabelle der Analyse (wiederholen / optional / überspringen) plus feste Regel mit der
Bewertung aus dem 1. Durchgang: unsicher → wiederholen, mittel → mindestens optional, sicher → Empfehlung der
Analyse. Aufgaben ohne Analyse: optional (Etikett „ohne Analyse“). Eigene Wahl in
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
    name = sheet_paste.task_name(text or "")
    return name or (text or "").strip()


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


def own_choices(data: dict, ex: dict) -> dict:
    return (data.get("second_round_tasks") or {}).get(ex["id"]) or {}


def rows(cfg: dict, module_id: str, data: dict, ex: dict) -> list[dict]:
    """Je Aufgabe: {task, analysis, grund, stage, reco, choice, own, no_analysis}."""
    analysis = {}
    for t in sheet_paste.analysis_tasks(data, ex):
        name = norm_task(t.get("aufgabe", ""))
        if name:
            analysis[name] = {"choice": norm_choice(t.get("empfehlung", "")), "grund": t.get("grund", "")}
    stages = sheet_paste.task_stages(cfg, module_id, data, ex)
    own = own_choices(data, ex)
    names = sorted(set(analysis) | set(stages) | set(own), key=_task_key)
    out = []
    for name in names:
        a = (analysis.get(name) or {}).get("choice")
        stage = stages.get(name)
        reco = recommend(a, stage)
        mine = (own.get(name) or {}).get("choice")
        out.append({"task": name, "analysis": a, "grund": (analysis.get(name) or {}).get("grund", ""),
                    "stage": stage, "reco": reco, "choice": mine or reco, "own": bool(mine),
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
    return ([r["task"] for r in rs if r["choice"] == "wiederholen"],
            [r["task"] for r in rs if r["choice"] == "optional"], len(rs))
