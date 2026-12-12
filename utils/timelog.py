"""Lernzeit: Timer je Aufgabe (Start/Stopp) und Statistiken. Daten in data/timelog.json:

    {"running": {"key", "module_id", "kind", "title", "start"} | None,
     "entries": [{"id", "key", "module_id", "kind", "title", "start", "end", "minutes"}]}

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
