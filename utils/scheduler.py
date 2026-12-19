"""Wochenkalender mit Lernblöcken (Umbau 3, E8) – ohne KI.

Lernzeit = Apple-Kalender (bzw. Wochenmuster) ohne Vorlesungen, feste Termine und Klausuren. Darin werden je Tag
zuerst die von der Nutzerin verschobenen Blöcke (extra „calendar_plan“: {To-do-Schlüssel: {day, start}}), dann der
Quiz-Block (Tagesziel) und danach die offenen To-dos nach Frist und Priorität gelegt. Blocklänge aus der
Zeiterfassung (`exam_prep.estimate`), lange Aufgaben werden auf mehrere freie Zeiten verteilt. Was in der Woche
keinen Platz findet, steht unter „Passt nicht“.

Seit Teil 2, Etappe 4 zeigt der Kalender den gemeinsamen Tagesplan (`dayplan.week`); `week_plan` wird nicht mehr
benutzt. Die Pins (verschobene Blöcke) bleiben hier.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from utils import calendar_feed, exam_prep
from utils.storage import get_schedule, lecture_breaks, load_extra, load_settings, save_extra

PLAN = "calendar_plan"
MIN_PART = 15


def pins() -> dict:
    return load_extra(PLAN).setdefault("pins", {})


def pin(key: str, day: date, start: time) -> None:
    pins()[key] = {"day": day.isoformat(), "start": start.strftime("%H:%M")}
    save_extra(PLAN)


def unpin(key: str) -> None:
    if pins().pop(key, None) is not None:
        save_extra(PLAN)


def _take(free: list[tuple[datetime, datetime]], start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
    return calendar_feed.subtract(free, [(start, end)]) if end > start else free


def week_plan(cfg: dict, monday: date, todos: list[dict], now: date, prio: dict | None = None) -> dict:
    """{"days": {Tag: [Eintrag]}, "windows": {Tag: [(a, b)]}, "leftover": [(todo, Minuten)], "source": …}.
    Eintrag: {type: lecture/event/exam/block/quiz, start, end, title, module_id, todo?, part?, pinned?}."""
    settings = load_settings()
    schedule, breaks = get_schedule(cfg), lecture_breaks(cfg)
    entries = load_extra("timelog").get("entries", [])
    sunday = monday + timedelta(days=6)
    wins, source = calendar_feed.windows(settings, monday, sunday)
    days = {d: [] for d in wins}
    free = {}
    for d in days:
        for ev in exam_prep.lectures_on(cfg, schedule, breaks, d):
            days[d].append({"type": "lecture", "start": ev["start_dt"], "end": ev["end_dt"], "module_id":
                            ev.get("module_id"), "title": ev.get("title") or ev.get("type", "Vorlesung")})
        for ev in exam_prep.fixed_events(cfg, d, d, settings):
            days[d].append({"type": "event", "start": ev["start_dt"], "end": ev["end_dt"],
                            "module_id": ev.get("module_id"), "title": ev["title"]})
        for m in exam_prep.exams_on(cfg, d):
            days[d].append({"type": "exam", "start": datetime.combine(d, time(8, 0)),
                            "end": datetime.combine(d, time(10, 0)), "module_id": m["id"],
                            "title": f"Klausur {m['short']}"})
        free[d] = calendar_feed.subtract(wins[d], exam_prep.busy(cfg, schedule, breaks, d, settings))

    duration = {t["key"]: exam_prep.estimate(t["kind"], t.get("module_id"), entries, settings)[0] for t in todos}
    by_key = {t["key"]: t for t in todos}
    placed: set[str] = set()
    for key, p in pins().items():  # von der Nutzerin verschoben: bleibt, wo sie es hingelegt hat
        t = by_key.get(key)
        d = date.fromisoformat(p["day"])
        if t is None or d not in days:
            continue
        start = datetime.combine(d, time.fromisoformat(p["start"]))
        end = start + timedelta(minutes=duration[key])
        days[d].append({"type": "block", "start": start, "end": end, "title": t.get("short") or t["title"],
                        "module_id": t.get("module_id"), "todo": t, "pinned": True})
        free[d] = _take(free[d], start, end)
        placed.add(key)

    for d in days:  # Quiz-Tagesziel
        if d < now or not free[d]:
            continue
        a, b = free[d][0]
        end = min(b, a + timedelta(minutes=exam_prep.QUIZ_MINUTES))
        days[d].append({"type": "quiz", "start": a, "end": end, "title": "Quiz",
                        "module_id": None})
        free[d] = _take(free[d], a, end)

    prio = prio or {}
    order = sorted((t for t in todos if t["key"] not in placed),
                   key=lambda t: (t["due"], prio.get(t["key"], 9), t.get("step", 9)))
    leftover = []
    first_day = max(monday, now)
    for t in order:
        need = duration[t["key"]]
        parts = []
        d = max(first_day, t.get("not_before") or first_day)  # 2. Durchgang/Altklausuren nicht vor ihrem Start
        while need > 0 and d <= sunday:
            slots = list(free.get(d, []))
            for a, b in slots:
                if need <= 0:
                    break
                length = int((b - a).total_seconds() // 60)
                use = min(length, need)
                if use < MIN_PART and use < need:
                    continue
                end = a + timedelta(minutes=use)
                parts.append((d, a, end))
                free[d] = _take(free[d], a, end)
                need -= use
            d += timedelta(days=1)
        for i, (d, a, b) in enumerate(parts, start=1):
            days[d].append({"type": "block", "start": a, "end": b, "title": t.get("short") or t["title"],
                            "module_id": t.get("module_id"), "todo": t,
                            "part": f"{i}/{len(parts)}" if len(parts) > 1 else None, "late": d > t["due"]})
        if need > 0:
            leftover.append((t, need))
    for d in days:
        days[d].sort(key=lambda e: e["start"])
    return {"days": days, "windows": wins, "free": free, "leftover": leftover, "source": source}
