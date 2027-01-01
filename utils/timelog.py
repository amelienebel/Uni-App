"""Lernzeit: Timer je Aufgabe (Start/Stopp) und Statistiken. Daten in data/timelog.json:

    {"running": {"key", "module_id", "kind", "title", "start"} | None,
     "entries": [{"id", "key", "module_id", "kind", "title", "start", "end", "minutes"}],
     "pause": {"start", "resume": unterbrochene Aufgabe | None} | None,
     "pauses": [{"id", "start", "end", "minutes"}]}

Pausen zählen nie als Lernzeit; der Tagesplan (`break_state`) weiß dadurch, wann die nächste Pause fällig ist.

Es läuft immer höchstens ein Timer; ein neuer Start beendet den laufenden. Zeiten in deutscher Ortszeit.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from utils.storage import load_extra, new_id, save_extra

TZ = ZoneInfo("Europe/Berlin")
NAME = "timelog"
MAX_MINUTES = 12 * 60  # vergessener Timer: höchstens 12 Stunden zählen


def now() -> datetime:
    return datetime.now(TZ).replace(tzinfo=None, microsecond=0)


def _log() -> dict:
    log = load_extra(NAME)
    log.setdefault("running", None)
    log.setdefault("entries", [])
    log.setdefault("pause", None)
    log.setdefault("pauses", [])
    return log


def running() -> dict | None:
    return _log().get("running")


def is_running(key: str) -> bool:
    r = running()
    return bool(r and r.get("key") == key)


def elapsed_minutes(start: str, end: datetime | None = None) -> int:
    end = end or now()
    return max(0, min(MAX_MINUTES, round((end - datetime.fromisoformat(start)).total_seconds() / 60)))


def start(key: str, module_id: str | None, kind: str, title: str) -> None:
    log = _log()
    if log["running"]:
        _close(log)
    _close_pause(log)
    log["running"] = {"key": key, "module_id": module_id, "kind": kind, "title": title,
                      "start": now().isoformat()}
    save_extra(NAME)


def _close(log: dict) -> dict | None:
    r = log.get("running")
    if not r:
        return None
    end = now()
    minutes = elapsed_minutes(r["start"], end)
    log["running"] = None
    if minutes < 1:  # versehentlich gestartet
        return None
    entry = {"id": new_id(), **r, "end": end.isoformat(), "minutes": minutes}
    log["entries"].append(entry)
    return entry


def stop() -> dict | None:
    log = _log()
    entry = _close(log)
    save_extra(NAME)
    return entry


# --- Pausen ------------------------------------------------------------------------------------

PAUSE_COUNTS = 25      # so lang muss eine Pause sein, damit die nächste erst wieder nach 3 Std. fällig ist
SECOND_PAUSE_AT = 300  # eine Pause nach so viel Lernzeit gilt schon als die zweite (fällig nach 6 Std.)


def pause() -> dict | None:
    return _log().get("pause")


def start_pause() -> None:
    """Pause beginnen: Der laufende Timer stoppt und wird für „Weiter“ gemerkt."""
    log = _log()
    if log["pause"]:
        return
    resume = {k: v for k, v in log["running"].items() if k != "start"} if log["running"] else None
    _close(log)
    log["pause"] = {"start": now().isoformat(), "resume": resume}
    save_extra(NAME)


def _close_pause(log: dict) -> None:
    p = log.get("pause")
    if not p:
        return
    end = now()
    minutes = elapsed_minutes(p["start"], end)
    log["pause"] = None
    if minutes >= 1:
        log["pauses"].append({"id": new_id(), "start": p["start"], "end": end.isoformat(), "minutes": minutes})


def end_pause(resume: bool = False) -> None:
    """Pause beenden; mit `resume` läuft der Timer der unterbrochenen Aufgabe weiter."""
    log = _log()
    task = (log.get("pause") or {}).get("resume")
    _close_pause(log)
    save_extra(NAME)
    if resume and task:
        start(task["key"], task.get("module_id"), task.get("kind"), task.get("title"))


def add_pause(day: date, start_time, minutes: int) -> None:
    begin = datetime.combine(day, start_time)
    _log()["pauses"].append({"id": new_id(), "start": begin.isoformat(), "minutes": int(minutes),
                             "end": (begin + timedelta(minutes=int(minutes))).isoformat()})
    save_extra(NAME)


def delete_pause(pause_id: str) -> None:
    log = _log()
    log["pauses"] = [p for p in log["pauses"] if p["id"] != pause_id]
    save_extra(NAME)


def pauses(first: date | None = None, last: date | None = None) -> list[dict]:
    """Abgeschlossene Pausen, neueste zuerst."""
    out = [{**p, "date": datetime.fromisoformat(p["start"]).date()} for p in _log()["pauses"]]
    return sorted([p for p in out if (first is None or p["date"] >= first) and (last is None or p["date"] <= last)],
                  key=lambda p: p["start"], reverse=True)


def break_state(learned: list[tuple[datetime, datetime]], rests: list[tuple[datetime, datetime]],
                at: datetime, gap: int = 30) -> dict:
    """Stand der Pausenregel um `at`: {"run": Lernminuten seit der letzten Pause, "total": heute gelernt,
    "pauses": Zahl der Pausen}. Eine Pause zählt ab 25 Min. (auch aus mehreren kurzen zusammen), ebenso eine Lücke ohne
    Timer ab `gap` Minuten. Rein, ohne Daten laden."""
    run = total = count = short = 0
    last: datetime | None = None

    def rested() -> None:
        nonlocal run, count, short
        if run:  # Pause vor dem ersten Lernen zählt nicht
            count = 2 if total >= SECOND_PAUSE_AT else count + 1
        run = short = 0

    spans = [(a, b, False) for a, b in learned] + [(a, b, True) for a, b in rests] + [(at, at, False)]
    for a, b, is_rest in sorted(spans, key=lambda s: (s[0], s[1])):
        if last is not None and (a - last).total_seconds() >= gap * 60:
            rested()
        minutes = max(0, round((b - a).total_seconds() / 60))
        if is_rest:
            short += minutes
            if short >= PAUSE_COUNTS:
                rested()
        else:
            run += minutes
            total += minutes
        last = b if last is None else max(last, b)
    return {"run": run, "total": total, "pauses": count}


def today_state(at: datetime) -> dict:
    """`break_state` aus den heutigen Einträgen, Pausen und dem, was gerade läuft."""
    def span(item: dict, end: datetime | None = None) -> tuple[datetime, datetime]:
        begin = datetime.fromisoformat(item["start"])
        return begin, end or begin + timedelta(minutes=int(item["minutes"]))

    day = at.date()
    learned = [span(e) for e in entries(day, day)]
    rests = [span(p) for p in pauses(day, day)]
    for item, target in ((running(), learned), (pause(), rests)):
        if item and item["start"][:10] == day.isoformat() and datetime.fromisoformat(item["start"]) < at:
            target.append(span(item, at))
    return break_state(learned, rests, at)


def toggle(key: str, module_id: str | None, kind: str, title: str) -> None:
    """Callback: Timer dieser Aufgabe starten bzw. stoppen."""
    if is_running(key):
        stop()
    else:
        start(key, module_id, kind, title)


def add_entry(module_id: str | None, kind: str, title: str, day: date, start_time, minutes: int) -> None:
    begin = datetime.combine(day, start_time)
    _log()["entries"].append({"id": new_id(), "key": None, "module_id": module_id, "kind": kind, "title": title,
                              "start": begin.isoformat(), "end": (begin + timedelta(minutes=minutes)).isoformat(),
                              "minutes": int(minutes), "manual": True})
    save_extra(NAME)


def update_minutes(entry_id: str, minutes: int) -> None:
    for e in _log()["entries"]:
        if e["id"] == entry_id:
            e["minutes"] = int(minutes)
            e["end"] = (datetime.fromisoformat(e["start"]) + timedelta(minutes=int(minutes))).isoformat()
    save_extra(NAME)


def delete(entry_id: str) -> None:
    log = _log()
    log["entries"] = [e for e in log["entries"] if e["id"] != entry_id]
    save_extra(NAME)


def entries(first: date | None = None, last: date | None = None) -> list[dict]:
    out = []
    for e in _log()["entries"]:
        d = datetime.fromisoformat(e["start"]).date()
        if (first is None or d >= first) and (last is None or d <= last):
            out.append({**e, "date": d})
    return sorted(out, key=lambda e: e["start"], reverse=True)


def format_minutes(minutes: int) -> str:
    """Unter 60 Minuten „45 min“, ab 60 Minuten „1 h 25 min“ (volle Stunden: „2 h“)."""
    h, m = divmod(int(minutes), 60)
    if not h:
        return f"{m} min"
    return f"{h} h {m} min" if m else f"{h} h"


def day_totals(first: date | None = None, last: date | None = None) -> dict[date, int]:
    """Gelernte Minuten je Tag."""
    totals: dict[date, int] = {}
    for e in entries(first, last):
        totals[e["date"]] = totals.get(e["date"], 0) + int(e["minutes"])
    return totals


def stop_if(prefix: str) -> None:
    """Laufenden Timer stoppen, wenn er zu diesem Schlüssel-Präfix gehört (z. B. eine Quiz-Session)."""
    r = running()
    if r and (r.get("key") or "").startswith(prefix):
        stop()
