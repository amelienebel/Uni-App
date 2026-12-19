"""Klausurvorbereitung (Umbau 3, E7/E9) – ganz ohne KI.

To-dos je Modul:
- 2. Durchgang jedes Übungsblatts (außer VWL-Tutorium, einzeln abwählbar), ab 26.12.2026 bzw. nach der Blatt-Frist,
- Altklausuren 1–5 (auf 10 erweiterbar, data["exam_prep"]["altklausuren"]), verweisen auf hochgeladene Altklausuren,
- Zusatz-To-dos aus config.json (module["exam_prep"]["extra"]),
Altklausuren und Zusatz-To-dos ab 26.01.2027. Alles muss bis zum Tag vor der Klausur fertig sein.

Verteilung (`schedule`): Tag für Tag ab heute; frei ist die Lernzeit (Apple-Kalender bzw. Wochenmuster) ohne
Vorlesungen/feste Termine, ohne die tägliche Quiz-Zeit und ohne die regulären To-dos (Nacharbeit, Blätter), die an
diesem Tag fällig sind. Wer zuerst Klausur hat, kommt zuerst dran (früheste Frist zuerst). Dauer je To-do aus der
Zeiterfassung (Mittel der letzten Einträge derselben Art, möglichst desselben Moduls), sonst Startwert.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, time, timedelta

from utils import calendar_feed, planner, second_round, units
from utils.config import get_module
from utils.storage import (get_exam_date, get_schedule, lecture_breaks, load_extra, load_module, load_settings,
                           load_todos, semester_dates, today)

SECOND_START = date(2026, 12, 26)
PREP_START = date(2027, 1, 26)
ALT_DEFAULT, ALT_MAX = 5, 10
QUIZ_MINUTES = 40  # Tagesziel 5 Fragen × 5 Module ≈ 40 Minuten
KINDS = ("2. Durchgang", "Altklausur", "Klausur-Extra")
DEFAULT_DURATIONS = {"Nacharbeit": 90, "Übungsblatt": 120, "2. Durchgang": 90, "Altklausur": 120,
                     "Klausur-Extra": 90, "Eigenes": 60, "Aufgabe": 30, "Quiz": QUIZ_MINUTES}
DURATION_LABELS = {"Nacharbeit": "Nacharbeit (inkl. Upload)", "Übungsblatt": "Übungsblatt",
                   "2. Durchgang": "2. Durchgang Übungsblatt", "Altklausur": "Altklausur",
                   "Klausur-Extra": "Zusatz-To-do Klausur", "Eigenes": "Eigenes To-do"}
_RANK = {"2. Durchgang": 0, "Klausur-Extra": 1, "Altklausur": 2}
_cache: dict[str, dict] = {}


# ---------------------------------------------------------------------------
# Dauern
# ---------------------------------------------------------------------------

def default_minutes(kind: str, settings: dict | None = None) -> int:
    saved = ((settings or load_settings()).get("duration_defaults") or {}).get(kind)
    return int(saved or DEFAULT_DURATIONS.get(kind, 60))


def estimate(kind: str, module_id: str | None, entries: list[dict] | None = None,
             settings: dict | None = None) -> tuple[int, str]:
    """Voraussichtliche Dauer in Minuten und Quelle („zeiten“ = aus der Zeiterfassung, „start“ = Startwert)."""
    log = entries if entries is not None else load_extra("timelog").get("entries", [])
    same = [e for e in log if e.get("kind") == kind and e.get("minutes", 0) >= 5]
    own = [e for e in same if e.get("module_id") == module_id]
    pool = (own or same)[-5:]
    if pool:
        return max(15, round(sum(e["minutes"] for e in pool) / len(pool) / 5) * 5), "zeiten"
    return default_minutes(kind, settings), "start"


# ---------------------------------------------------------------------------
# To-dos der Klausurvorbereitung
# ---------------------------------------------------------------------------

def alt_count(data: dict) -> int:
    return int((data.get("exam_prep") or {}).get("altklausuren", ALT_DEFAULT))


def deadline(module_id: str) -> date | None:
    exam = get_exam_date(module_id)
    return exam - timedelta(days=1) if exam else None


def module_items(cfg: dict, module_id: str, data: dict | None = None) -> list[dict]:
    module = get_module(cfg, module_id)
    data = data or load_module(module_id)
    last = deadline(module_id)
    if last is None:
        return []
    schedule, breaks = get_schedule(cfg), lecture_breaks(cfg)
    out = []
    _, exs = units.all_units(cfg, module, data)
    for ex in exs:
        if not units.second_round_on(data, ex):
            continue
        first_due = planner.exercise_due(module, ex, schedule, breaks)
        base = {"module_id": module_id, "kind": "2. Durchgang", "chip": "2. Durchgang", "unit_id": ex["id"],
                "start": max(SECOND_START, first_due + timedelta(days=1)), "deadline": last}
        parts = second_round.split(cfg, module_id, data, ex)
        if parts is None:  # keine Aufgaben bekannt → ganzes Blatt wie bisher
            out.append({**base, "key": units.second_round_key(ex), "title": f"{ex['title']} – 2. Durchgang",
                        "short": f"{ex['title']} – 2. Durchgang", "order": len(out)})
            continue
        repeat, optional, total = parts
        if repeat:  # nur „wiederholen“ fest einplanen, Dauer nach Anteil der Aufgaben
            title = f"{ex['title']} – 2. Durchgang: {', '.join(repeat)}"
            out.append({**base, "key": units.second_round_key(ex), "title": title, "short": title,
                        "order": len(out), "share": len(repeat) / total, "tasks": repeat})
        if optional:  # „optional“ nur bei Restzeit, nie überfällig
            title = f"{ex['title']} – 2. Durchgang optional: {', '.join(optional)}"
            out.append({**base, "key": units.second_round_key(ex) + ":opt", "title": title, "short": title,
                        "order": len(out), "share": len(optional) / total, "tasks": optional, "optional": True})
    for i, title in enumerate((module.get("exam_prep") or {}).get("extra", []), start=1):
        out.append({"key": f"{module_id}:prep:x:{i}", "module_id": module_id, "kind": "Klausur-Extra",
                    "title": title, "short": title, "chip": "Klausur", "order": i,
                    "start": PREP_START, "deadline": last})
    docs = sorted([d for d in data.get("documents", []) if d.get("doc_type") == "altklausur"],
                  key=lambda d: d.get("filename", ""))
    for n in range(1, alt_count(data) + 1):
        doc = docs[n - 1] if n <= len(docs) else None
        out.append({"key": f"{module_id}:prep:alt:{n}", "module_id": module_id, "kind": "Altklausur",
                    "title": f"Altklausur {n}" + (f" ({doc['filename']})" if doc else ""),
                    "short": f"Altklausur {n}", "chip": f"Altklausur {n}", "doc_id": doc["id"] if doc else None,
                    "order": n, "start": PREP_START, "deadline": last})
    return out


def items(cfg: dict) -> list[dict]:
    out = []
    for m in cfg["modules"]:
        out += module_items(cfg, m["id"])
    return out


# ---------------------------------------------------------------------------
# Verfügbare Zeit
# ---------------------------------------------------------------------------

def _hm(text: str) -> time:
    return time.fromisoformat(text.zfill(5))


def fixed_events(cfg: dict, first: date, last: date, settings: dict | None = None) -> list[dict]:
    """Feste Termine aus config.json (app.events); bei Auswahl (z. B. Übungsklausur) nur die gewählte Option,
    solange nichts gewählt ist beide."""
    choices = (settings or load_settings()).get("event_choices") or {}
    out = []
    for ev in cfg["app"].get("events", []):
        d = date.fromisoformat(ev["date"])
        if not first <= d <= last:
            continue
        chosen = choices.get(ev.get("choice")) if ev.get("choice") else None
        if chosen and int(chosen) != ev.get("option"):
            continue
        out.append({**ev, "day": d, "start_dt": datetime.combine(d, _hm(ev["start"])),
                    "end_dt": datetime.combine(d, _hm(ev["end"]))})
    return out


def lectures_on(cfg: dict, schedule: list[dict], breaks, day: date) -> list[dict]:
    """Vorlesungen laut Stundenplan an einem Tag (ohne Ferien und ausgefallene Termine)."""
    from utils.storage import in_timetable

    from utils.storage import planning_end

    sem_start, _ = semester_dates(cfg)
    if not sem_start <= day <= planning_end(cfg) or planner.break_for(day, breaks):
        return []
    out = []
    for ev in planner.week_events(schedule, planner.monday_of(day)):
        if ev["date"] != day or not in_timetable(ev) or planner.lecture_cancelled(cfg, ev):
            continue
        try:
            out.append({**ev, "start_dt": datetime.combine(day, _hm(ev["start"])),
                        "end_dt": datetime.combine(day, _hm(ev["end"]))})
        except (KeyError, ValueError):
            continue
    return out


def exams_on(cfg: dict, day: date) -> list[dict]:
    return [m for m in cfg["modules"] if get_exam_date(m["id"]) == day]


def busy(cfg: dict, schedule, breaks, day: date, settings: dict) -> list[tuple[datetime, datetime]]:
    spans = [(e["start_dt"], e["end_dt"]) for e in lectures_on(cfg, schedule, breaks, day)]
    spans += [(e["start_dt"], e["end_dt"]) for e in fixed_events(cfg, day, day, settings)]
    if exams_on(cfg, day):  # Klausurtag: keine Lernblöcke
        spans.append((datetime.combine(day, time(0, 0)), datetime.combine(day, time(23, 59))))
    return spans


def regular_load(cfg: dict, first: date, last: date, state: dict, settings: dict, entries: list[dict]
                 ) -> dict[date, int]:
    """Minuten regulärer offener To-dos (Nacharbeit, Blätter, eigene) je Fälligkeitstag."""
    modules_data = {m["id"]: load_module(m["id"]) for m in cfg["modules"]}
    schedule, breaks = get_schedule(cfg), lecture_breaks(cfg)
    sem_start, sem_end = semester_dates(cfg)
    load: dict[date, int] = {}
    monday = planner.monday_of(first)
    todos = []
    while monday <= last:
        todos += planner.generate_todos(cfg, modules_data, schedule, monday, sem_start, sem_end,
                                        settings["learning"], breaks, with_prep=False)
        monday += timedelta(weeks=1)
    todos += planner.custom_todos(state, first, last)
    for t in todos:
        if not first <= t["due"] <= last or planner.todo_done(t, modules_data, state):
            continue
        if t["kind"] in ("Wiederholung", "Klausurvorbereitung", "Aufgabe"):
            continue
        load[t["due"]] = load.get(t["due"], 0) + estimate(t["kind"], t.get("module_id"), entries, settings)[0]
    return load


def capacity(cfg: dict, first: date, last: date, state: dict | None = None, settings: dict | None = None,
             entries: list[dict] | None = None) -> tuple[dict[date, int], dict[date, int], str]:
    """(freie Minuten für die Klausurvorbereitung je Tag, Lernzeit je Tag, Quelle der Lernzeit)."""
    settings = settings or load_settings()
    state = state if state is not None else load_todos()
    entries = entries if entries is not None else load_extra("timelog").get("entries", [])
    schedule, breaks = get_schedule(cfg), lecture_breaks(cfg)
    wins, source = calendar_feed.windows(settings, first, last)
    load = regular_load(cfg, first, last, state, settings, entries)
    free, total = {}, {}
    for d, ws in wins.items():
        avail = calendar_feed.minutes(calendar_feed.subtract(ws, busy(cfg, schedule, breaks, d, settings)))
        total[d] = avail
        free[d] = max(0, avail - (QUIZ_MINUTES if avail else 0) - load.get(d, 0))
    return free, total, source


# ---------------------------------------------------------------------------
# Verteilung
# ---------------------------------------------------------------------------

def _signature(cfg: dict, now: date, state: dict, settings: dict, entries: list[dict]) -> str:
    mods = {m["id"]: [load_module(m["id"]).get("second_round_off"), load_module(m["id"]).get("exam_prep"),
                      load_module(m["id"]).get("second_round_tasks"), load_module(m["id"]).get("analysis_tasks"),
                      {k: v.get("mapped_at") for k, v in (load_module(m["id"]).get("sheet_paste") or {}).items()},
                      len(load_module(m["id"]).get("documents", [])), str(get_exam_date(m["id"]))]
            for m in cfg["modules"]}
    raw = json.dumps([now.isoformat(), state, mods, len(entries), {k: settings.get(k) for k in (
        "calendar_url", "study_times", "duration_defaults", "event_choices", "exam_dates", "schedule")}],
        sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def schedule(cfg: dict, now: date | None = None) -> dict:
    """{"days": {key: Tag}, "items": [...], "late": {key}, "free": {Tag: Min.}, "needed": {modul: Min.},
    "source": Lernzeit-Quelle}. Erledigte To-dos stehen in items mit done=True und ohne Tag."""
    now = now or today()
    state, settings = load_todos(), load_settings()
    entries = load_extra("timelog").get("entries", [])
    sig = _signature(cfg, now, state, settings, entries)
    if sig in _cache:
        return _cache[sig]
    all_items = items(cfg)
    for it in all_items:
        it["done"] = bool(state.get(it["key"]))
        it["minutes"] = estimate(it["kind"], it["module_id"], entries, settings)[0]
        if it.get("share") is not None:
            it["minutes"] = max(10, round(it["minutes"] * it["share"] / 5) * 5)
    open_items = [it for it in all_items if not it["done"] and not it.get("optional")]
    optional_items = [it for it in all_items if not it["done"] and it.get("optional")]
    result = {"days": {}, "items": all_items, "late": set(), "free": {}, "needed": {}, "source": "muster"}
    if open_items or optional_items:
        first = now
        last = max(it["deadline"] for it in open_items + optional_items)
        free, _, source = capacity(cfg, first, last, state, settings, entries)
        result.update(free=dict(free), source=source)
        left = dict(free)
        pending = sorted(open_items, key=lambda it: (it["deadline"], _RANK[it["kind"]], it["order"]))
        d = first
        while pending and d <= last:
            for it in [x for x in pending if x["deadline"] < d]:  # passt nicht mehr vor die Frist
                result["days"][it["key"]] = max(it["deadline"], now)
                result["late"].add(it["key"])
                pending.remove(it)
            for it in list(pending):
                if it["start"] > d or left.get(d, 0) <= 0:
                    continue
                if left[d] >= it["minutes"] * 0.5:
                    result["days"][it["key"]] = d
                    left[d] -= it["minutes"]
                    pending.remove(it)
            d += timedelta(days=1)
        for it in pending:
            result["days"][it["key"]] = max(it["deadline"], now)
            result["late"].add(it["key"])
        for it in open_items:
            result["needed"][it["module_id"]] = result["needed"].get(it["module_id"], 0) + it["minutes"]
        for it in sorted(optional_items, key=lambda x: (x["deadline"], x["order"])):  # nur in Restzeit
            for day in sorted(left):
                if it["start"] <= day <= it["deadline"] and left[day] >= it["minutes"]:
                    result["days"][it["key"]] = day
                    left[day] -= it["minutes"]
                    break
    _cache.clear()
    _cache[sig] = result
    return result


def planned_day(cfg: dict, module_id: str, key: str) -> date | None:
    return schedule(cfg)["days"].get(key)


def todos_between(cfg: dict, first: date, last: date) -> list[dict]:
    """Eingeplante, offene To-dos der Klausurvorbereitung im Zeitraum (für Heute/Wochenplan)."""
    if last < max(SECOND_START, today()):  # vorher wird nichts eingeplant
        return []
    plan = schedule(cfg)
    out = []
    for it in plan["items"]:
        day = plan["days"].get(it["key"])
        if it["done"] or day is None or not first <= day <= last:
            continue
        out.append({"key": it["key"], "module_id": it["module_id"], "chapter_id": None, "status_field": None,
                    "kind": it["kind"], "title": it["title"], "short": it["short"], "chip": it["chip"],
                    "due": day, "step": 7, "late": it["key"] in plan["late"], "not_before": it["start"]})
    return out


def feasibility(cfg: dict) -> dict:
    """Benötigte vs. verfügbare Stunden bis zur letzten Klausur, je Modul fertig-bis und fehlende Minuten."""
    plan = schedule(cfg)
    by_mod = {}
    for it in plan["items"]:
        if it["done"] or it.get("optional"):
            continue
        m = by_mod.setdefault(it["module_id"], {"needed": 0, "late": 0, "finish": None})
        m["needed"] += it["minutes"]
        day = plan["days"].get(it["key"])
        if it["key"] in plan["late"]:
            m["late"] += it["minutes"]
        if day and (m["finish"] is None or day > m["finish"]):
            m["finish"] = day
    return {"needed": sum(plan["needed"].values()), "available": sum(plan["free"].values()),
            "late": sum(m["late"] for m in by_mod.values()), "modules": by_mod, "source": plan["source"]}
