"""Tagesplan (Teil 2, Etappe 4) – ein Planer für Heute, Wochenübersicht, Kalender und Klausurvorbereitung, ohne KI.

Ab jetzt bis zur letzten Klausur wird Tag für Tag die freie Lernzeit (Kalender bzw. Wochenmuster ohne Vorlesungen,
feste Termine, Klausuren und von der Nutzerin verschobene Blöcke) gefüllt:
1. laufender Timer, „Heute machen“ (todos.json → _today), dann alles, was spätestens an diesem Tag fällig ist
   (früheste Frist zuerst) – darf den ganzen Tag füllen. Andere To-dos werden NIE vor ihre Frist gezogen,
2. nur die Klausurvorbereitung (2. Durchgang, Altklausuren, Extras: `flexible`) wird zwischen Start und Frist
   verteilt: höchstens ~50 % des Tages je Modul, nie zweimal dasselbe Modul hintereinander, 2. Durchgang/Altklausur
   desselben Moduls nicht an zwei Tagen hintereinander (wenn vermeidbar), 40 Min. Quiz bleiben frei,
3. „optional“ (2. Durchgang) in die Restzeit,
4. alles, was dann noch frei ist, ist Quiz (so lang wie Zeit übrig ist).
Dauer = Erfahrungswert × 1,1 (auf 5 Min.). Pausen: nach 3 Std. am Stück 30 Min., nach 6 Std. insgesamt eine
zweite halbe Stunde (grau im Kalender, zählt nicht als Lernzeit); schon gemachte Pausen (`timelog.today_state`) und
eine gerade laufende Pause werden berücksichtigt. Was nicht passt, rutscht auf den nächsten Tag
(Frist bleibt sichtbar, verspätet = rot). Für heute zählt nur die Zeit ab jetzt; ein laufender Timer steht vorne.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

FACTOR = 1.1
MIN_PART = 30          # kleinere Stücke einer Aufgabe werden nicht eingeplant
QUIZ_MIN = 15          # kürzer lohnt der Quiz-Block nicht
RUN_LIMIT = 180        # nach 3 Std. am Stück …
PAUSE = 30             # … 30 Min. Pause
TOTAL_LIMIT = 360      # nach 6 Std. insgesamt eine zweite Pause
GAP_RESET = 30         # eine Lücke ab 30 Min. zählt als Pause
MODULE_SHARE = 0.5
MAX_DAYS = 180
PREP_KINDS = ("2. Durchgang", "Altklausur")
EXCLUDED_KINDS = ("Wiederholung", "Klausurvorbereitung", "Aufgabe")
TODAY_FIELD = "_today"


def planned_minutes(minutes: float) -> int:
    return max(10, int(round(minutes * FACTOR / 5) * 5))


# ---------------------------------------------------------------------------
# Kern: Verteilung (rein, ohne Daten laden – gut testbar)
# ---------------------------------------------------------------------------

@dataclass
class Item:
    key: str
    module_id: str | None
    kind: str
    due: date
    minutes: int
    prio: int = 9
    not_before: date | None = None
    optional: bool = False
    flexible: bool = False  # Klausurvorbereitung: frei zwischen Start und Frist verteilbar
    today: bool = False
    running: bool = False
    todo: dict = field(default_factory=dict)
    left: int = 0

    def __post_init__(self):
        self.left = self.minutes


class _Day:
    """Freie Zeiten eines Tages mit Pausenregel."""

    def __init__(self, day: date, slots: list[tuple[datetime, datetime]], run: int = 0, total: int = 0,
                 pauses: int = 0):
        self.day = day
        self.slots = [list(s) for s in slots if s[1] > s[0]]
        self.entries: list[dict] = []
        self.run, self.total, self.pauses = run, total, pauses
        self.last_end: datetime | None = None
        self.mods: dict[str | None, int] = {}
        self.last_mod: str | None = "__none__"

    def free(self) -> int:
        return int(sum((b - a).total_seconds() for a, b in self.slots) // 60)

    def capacity(self) -> int:
        """Frei – abzüglich der Pausen, die noch anfallen würden."""
        free = self.free()
        work_left = free
        pauses = 0
        run, total, given = self.run, self.total, self.pauses
        while work_left > 0:
            step = min(work_left, RUN_LIMIT - run)
            work_left -= step
            run += step
            total += step
            if work_left <= 0:
                break
            if run >= RUN_LIMIT or (total >= TOTAL_LIMIT and given < 2):
                pauses += PAUSE
                work_left -= PAUSE
                run, given = 0, given + 1
        return max(0, free - pauses)

    def _pause_due(self) -> bool:
        return self.run >= RUN_LIMIT or (self.total >= TOTAL_LIMIT and self.pauses < 2)

    def _consume(self, minutes: int) -> tuple[datetime, datetime]:
        a, b = self.slots[0]
        end = min(b, a + timedelta(minutes=minutes))
        if end >= b:
            self.slots.pop(0)
        else:
            self.slots[0][0] = end
        return a, end

    def place(self, item: Item | None, want: int, quiz_title: str = "Quiz") -> int:
        """Bis zu `want` Minuten der Aufgabe einplanen (mit Pausen; item None = Quiz). Gibt die Minuten zurück."""
        done = 0
        while done < want and self.slots:
            a, b = self.slots[0]
            if self.last_end is not None and (a - self.last_end).total_seconds() >= GAP_RESET * 60:
                self.run = 0
            if self._pause_due():
                p0, p1 = self._consume(PAUSE)
                self.entries.append({"type": "pause", "start": p0, "end": p1, "title": "Pause", "module_id": None})
                self.run, self.pauses, self.last_end = 0, self.pauses + 1, p1
                continue
            length = int((b - a).total_seconds() // 60)
            step = min(want - done, length, RUN_LIMIT - self.run)
            if step <= 0:
                break
            if item is None and step < QUIZ_MIN and length < QUIZ_MIN:  # Rest zu kurz fürs Quiz
                self._consume(step)
                continue
            s0, s1 = self._consume(step)
            if item is None:
                prev = self.entries[-1] if self.entries else None
                if prev and prev["type"] == "quiz" and prev["end"] == s0:
                    prev["end"] = s1
                else:
                    self.entries.append({"type": "quiz", "start": s0, "end": s1, "title": quiz_title,
                                         "module_id": None})
            else:
                self.entries.append({"type": "block", "start": s0, "end": s1, "title": item.todo.get("short")
                                     or item.todo.get("title") or item.key, "module_id": item.module_id,
                                     "todo": item.todo, "key": item.key})
            done += step
            self.run += step
            self.total += step
            self.last_end = s1
        if done and item is not None:
            self.mods[item.module_id] = self.mods.get(item.module_id, 0) + done
            self.last_mod = item.module_id
        return done


def _pick(cands: list[Item], last_mod) -> Item:
    """Erstes Element, das nicht dasselbe Modul wie der letzte Block hat (wenn möglich)."""
    for it in cands:
        if it.module_id != last_mod or it.module_id is None:
            return it
    return cands[0]


def allocate(free: dict[date, list[tuple[datetime, datetime]]], items: list[Item], first: date,
             quiz_minutes: int = 40, start_state: dict | None = None, last: date | None = None,
             fixed: dict[date, list[dict]] | None = None, quiz_title: str = "Quiz") -> dict:
    """Verteilt die Aufgaben auf die Tage ab `first`.
    Rückgabe: {"days": {Tag: [Einträge]}, "day_of": {key: erster Tag}, "last_day": {key: letzter Tag},
    "late": {key}, "moved": {key}, "leftover": [Item], "free_minutes": {Tag: Min.}}."""
    start_state = start_state or {}
    pending = [it for it in items if not it.optional]
    optional = [it for it in items if it.optional]
    last = last or max([it.due for it in items] + [first]) + timedelta(days=14)
    last = min(last, first + timedelta(days=MAX_DAYS))
    out = {"days": {}, "day_of": {}, "last_day": {}, "late": set(), "moved": set(), "leftover": [],
           "free_minutes": {}}
    prep_days: dict[str, date] = {}  # Modul → letzter Tag mit 2. Durchgang/Altklausur
    d = first
    while d <= last:
        st = start_state if d == first else {}
        day = _Day(d, free.get(d, []), st.get("run", 0), st.get("total", 0), st.get("pauses", 0))
        out["free_minutes"][d] = day.capacity()

        def put(it: Item, want: int) -> None:
            got = day.place(it, want)
            if not got:
                return
            it.left -= got
            out["day_of"].setdefault(it.key, d)
            out["last_day"][it.key] = d
            if it.kind in PREP_KINDS and it.module_id:
                prep_days[it.module_id] = d
            if it.left <= 0 and it in pending:
                pending.remove(it)

        # 1. laufender Timer, „Heute machen“, dann alles Fällige (darf den ganzen Tag füllen)
        forced = sorted([it for it in pending if (it.not_before or d) <= d and (
            it.running and d == first or it.today and d == first or it.due <= d)],
            key=lambda it: (not it.running, not (it.today and d == first), it.due, it.prio))
        while forced and day.slots and day.capacity() > 0:
            nxt = forced[0] if forced[0].running or (forced[0].today and d == first) else _pick(forced, day.last_mod)
            cap = day.capacity()
            if nxt.left > cap and cap < MIN_PART and nxt.left > MIN_PART:
                break
            put(nxt, min(nxt.left, cap))
            forced.remove(nxt)
        # 2. der Rest nach Priorität und Frist (Quiz-Zeit freihalten)
        reserve = quiz_minutes if quiz_minutes else 0
        budget_mod = MODULE_SHARE * out["free_minutes"][d]
        skipped: set[str] = set()
        while True:
            cap = day.capacity() - reserve
            if cap < MIN_PART or not day.slots:
                break
            # nur Klausurvorbereitung wird frei verteilt – andere To-dos nie vor ihre Frist ziehen
            cands = [it for it in pending if it.flexible and it.key not in skipped and (it.not_before or d) <= d]
            cands.sort(key=lambda it: (it.prio, it.due, it.kind not in PREP_KINDS))
            if not cands:
                break
            ok = [it for it in cands if day.mods.get(it.module_id, 0) < budget_mod or it.module_id is None]
            ok2 = [it for it in ok if not (it.kind in PREP_KINDS and it.module_id
                                           and prep_days.get(it.module_id) == d - timedelta(days=1))] or ok
            if not ok2:
                break
            nxt = _pick(ok2, day.last_mod)
            room = cap
            if nxt.module_id is not None:
                room = min(room, int(budget_mod - day.mods.get(nxt.module_id, 0)) if
                           len({c.module_id for c in cands}) > 1 else room)
            want = min(nxt.left, room)
            if want < nxt.left and (want < MIN_PART or nxt.left - want < 15):
                skipped.add(nxt.key)  # passt heute nicht sinnvoll → morgen
                continue
            put(nxt, want)
            skipped.add(nxt.key)
        # 3. optionale Aufgaben in der Restzeit (Quiz-Zeit freihalten), 4. alles Übrige = Quiz
        for it in sorted(optional, key=lambda x: (x.due, x.prio)):
            if it.key in out["day_of"] or (it.not_before or d) > d or d > it.due:
                continue
            # erst „wiederholen“ (schon freigegebene Blätter des Moduls), dann „optional“
            if any(p.kind == it.kind and p.module_id == it.module_id and (p.not_before or d) <= d for p in pending):
                continue
            if it.left <= day.capacity() - reserve and day.slots:
                put(it, it.left)
        if quiz_minutes and day.slots:
            day.place(None, day.free(), quiz_title)
        entries = (fixed or {}).get(d, []) + day.entries
        out["days"][d] = sorted(entries, key=lambda e: e["start"])
        if d == first:
            out["moved"] = {it.key for it in pending if it.today}
        d += timedelta(days=1)
    for it in items:
        ld = out["last_day"].get(it.key)
        if not it.optional and ((ld and ld > it.due) or it.left > 0):
            out["late"].add(it.key)
    out["leftover"] = [it for it in pending if it.left > 0]
    # Teile nummerieren und Verspätung je Block
    parts: dict[str, list[dict]] = {}
    for d2 in sorted(out["days"]):
        for e in out["days"][d2]:
            if e["type"] == "block" and e.get("key"):
                parts.setdefault(e["key"], []).append(e)
    for key, es in parts.items():
        for i, e in enumerate(es, start=1):
            e["part"] = f"{i}/{len(es)}" if len(es) > 1 else None
            e["late"] = e["start"].date() > e["todo"].get("due", e["start"].date())
            e["moved"] = key in out["moved"]
    return out


# ---------------------------------------------------------------------------
# Daten laden
# ---------------------------------------------------------------------------

def today_marks(state: dict, day: date) -> set[str]:
    return {k for k, v in (state.get(TODAY_FIELD) or {}).items() if v == day.isoformat()}


def set_today(key: str, on: bool, day: date | None = None) -> None:
    from utils.storage import load_todos, save_todos, today

    state = load_todos()
    marks = state.setdefault(TODAY_FIELD, {})
    if on:
        marks[key] = (day or today()).isoformat()
    else:
        marks.pop(key, None)
    save_todos()


def open_todos(cfg: dict, first: date, last: date, state: dict | None = None) -> list[dict]:
    """Alle offenen regulären To-dos (inkl. Überfälliges und eigene) mit Frist bis `last`."""
    from utils import planner
    from utils.storage import get_schedule, lecture_breaks, load_module, load_settings, load_todos, semester_dates

    state = state if state is not None else load_todos()
    modules_data = {m["id"]: load_module(m["id"]) for m in cfg["modules"]}
    schedule, breaks = get_schedule(cfg), lecture_breaks(cfg)
    sem_start, sem_end = semester_dates(cfg)
    learning = load_settings()["learning"]
    monday = planner.monday_of(first)
    todos = planner.overdue_before(cfg, modules_data, schedule, monday, sem_start, sem_end, learning, state, breaks)
    week = monday
    while week <= last:
        todos += planner.generate_todos(cfg, modules_data, schedule, week, sem_start, sem_end, learning, breaks,
                                        with_prep=False)
        week += timedelta(weeks=1)
    todos += planner.custom_todos(state, None, last)
    seen, out = set(), []
    for t in todos:
        if t["key"] in seen or t["kind"] in EXCLUDED_KINDS or t["due"] > last:
            continue
        seen.add(t["key"])
        if planner.todo_done(t, modules_data, state) or planner.is_parked(state, t["key"]):
            continue
        out.append(t)
    return out


def _horizon(cfg: dict, first: date) -> date:
    from utils.storage import get_exam_date, planning_end

    exams = [d for d in (get_exam_date(m["id"]) for m in cfg["modules"]) if d]
    return min(max([planning_end(cfg), first + timedelta(days=13)] + exams), first + timedelta(days=MAX_DAYS))


def _memo_key(now: datetime) -> tuple:
    from utils import storage

    return (now.strftime("%Y-%m-%d %H:%M"), storage.WRITES[0], storage._mtime(storage.TODOS_PATH))


def current() -> dict:
    """Der Tagesplan; die Konfiguration wird nur gelesen, wenn er wirklich neu berechnet werden muss."""
    import streamlit as st

    from utils import timelog
    from utils.config import load_config

    memo = st.session_state.get("_dayplan")
    return memo[1] if memo and memo[0] == _memo_key(timelog.now()) else plan(load_config())


def plan(cfg: dict, now: datetime | None = None) -> dict:
    """Der Plan ab jetzt. Zusätzlich zu `allocate`: "windows"/"free" je Tag (für den Kalender), "items" (alle
    Aufgaben mit Minuten), "prep" (Items der Klausurvorbereitung), "source" (Lernzeit-Quelle)."""
    import streamlit as st

    from utils import timelog

    now = now or timelog.now()
    key = _memo_key(now)
    memo = st.session_state.get("_dayplan")
    if memo and memo[0] == key:
        return memo[1]
    result = _build(cfg, now)
    st.session_state["_dayplan"] = (key, result)
    return result


def _build(cfg: dict, now: datetime) -> dict:
    from utils import calendar_feed, exam_prep, points, scheduler, timelog
    from utils.storage import get_schedule, lecture_breaks, load_extra, load_module, load_settings, load_todos

    first = now.date()
    last = _horizon(cfg, first)
    state, settings = load_todos(), load_settings()
    entries = load_extra("timelog").get("entries", [])
    schedule, breaks = get_schedule(cfg), lecture_breaks(cfg)
    prio_of = state.get("_prio") or {}
    marks = today_marks(state, first)
    running = timelog.running()

    def minutes_for(kind: str, mid: str | None, share: float | None = None) -> int:
        base = exam_prep.estimate(kind, mid, entries, settings)[0]
        return planned_minutes(base * (share if share is not None else 1))

    todos = open_todos(cfg, first, last, state)
    items: list[Item] = []
    for t in todos:
        items.append(Item(t["key"], t.get("module_id"), t["kind"], t["due"], minutes_for(t["kind"], t.get("module_id")),
                          int(prio_of.get(t["key"]) or 9), t.get("not_before"), today=t["key"] in marks, todo=t))
    prep = exam_prep.items(cfg)
    for it in prep:
        it["done"] = bool(state.get(it["key"]))
        it["minutes"] = minutes_for(it["kind"], it["module_id"], it.get("share"))
        if it["done"] or planner_parked(state, it["key"]):
            continue
        todo = {"key": it["key"], "module_id": it["module_id"], "chapter_id": None, "status_field": None,
                "kind": it["kind"], "title": it["title"], "short": it["short"], "chip": it["chip"],
                "due": it["deadline"], "step": 7, "not_before": it["start"], "prep": True,
                "optional": bool(it.get("optional"))}
        items.append(Item(it["key"], it["module_id"], it["kind"], it["deadline"], it["minutes"],
                          int(prio_of.get(it["key"]) or 9), it["start"], optional=bool(it.get("optional")),
                          flexible=True, today=it["key"] in marks, todo=todo))

    # Lernzeit je Tag ohne feste Termine
    wins, source = calendar_feed.windows(settings, first, last)
    free, fixed = {}, {}
    for d, ws in wins.items():
        fixed[d] = _fixed_entries(cfg, schedule, breaks, d, settings)
        free[d] = calendar_feed.subtract(ws, exam_prep.busy(cfg, schedule, breaks, d, settings))
    start = datetime.combine(first, time(now.hour, now.minute)) + timedelta(minutes=(-now.minute) % 5)
    free[first] = calendar_feed.subtract(free.get(first, []), [(datetime.combine(first, time(0, 0)), start)])

    all_todos = [it.todo for it in items]
    # von der Nutzerin verschobene Blöcke bleiben, wo sie sind
    by_key = {it.key: it for it in items}
    for key2, p in scheduler.pins().items():
        it = by_key.get(key2)
        try:
            d = date.fromisoformat(p["day"])
        except (KeyError, ValueError):
            continue
        if it is None or d < first or d not in free:
            continue
        s0 = datetime.combine(d, time.fromisoformat(p["start"]))
        s1 = s0 + timedelta(minutes=it.minutes)
        fixed[d].append({"type": "block", "start": s0, "end": s1, "title": it.todo.get("short") or it.todo["title"],
                         "module_id": it.module_id, "todo": it.todo, "key": it.key, "pinned": True,
                         "late": d > it.due})
        free[d] = calendar_feed.subtract(free[d], [(s0, s1)])
        items.remove(it)

    # laufender Timer: Aufgabe steht vorne, Rest nach hinten
    start_state = timelog.today_state(now)  # Lernzeit seit der letzten Pause, heute insgesamt, gemachte Pausen
    start_state["run"] = min(start_state["run"], RUN_LIMIT)
    resting = timelog.pause()
    if resting:  # laufende Pause: der Rest der halben Stunde steht vorne im Plan
        left = PAUSE - timelog.elapsed_minutes(resting["start"], now)
        p0, p1 = datetime.fromisoformat(resting["start"]), start + timedelta(minutes=max(0, left))
        if p0.date() == first:
            fixed[first].append({"type": "pause", "start": p0, "end": max(p1, start), "title": "Pause",
                                 "module_id": None, "running": True})
        free[first] = calendar_feed.subtract(free[first], [(start, p1)])
        if left > PAUSE - timelog.PAUSE_COUNTS and start_state["run"]:  # noch zu kurz, um mitgezählt zu sein
            start_state["pauses"] = 2 if start_state["total"] >= timelog.SECOND_PAUSE_AT else start_state["pauses"] + 1
        start_state["run"] = 0
    if running:
        el = timelog.elapsed_minutes(running["start"], now)
        it = next((x for x in items if x.key == running.get("key")), None)
        if it is not None:
            it.running = True
            it.left = max(15, it.minutes - el)

    overdue_mt = 0
    for m in cfg["modules"]:
        data = load_module(m["id"])
        if points.active(data):
            overdue_mt += sum(r["overdue"] for r in points.overdue_summary(data, first).values())
    quiz_title = f"Quiz · {overdue_mt} überfällig" if overdue_mt else "Quiz"
    result = allocate(free, items, first, exam_prep.QUIZ_MINUTES, start_state, last, fixed, quiz_title)
    for key2, p in scheduler.pins().items():  # verschobene Blöcke zählen als eingeplant
        for d, es in result["days"].items():
            if any(e.get("pinned") and e.get("key") == key2 for e in es):
                result["day_of"].setdefault(key2, d)
                result["last_day"][key2] = d
                if any(e.get("late") for e in es if e.get("key") == key2):
                    result["late"].add(key2)
    result.update(windows=wins, free=free, items=items, prep=prep, source=source, first=first, todos=todos,
                  all_todos=all_todos, marks=marks)
    return result


def planner_parked(state: dict, key: str) -> bool:
    return key in (state.get("_parked") or {})


def _fixed_entries(cfg: dict, schedule, breaks, d: date, settings: dict) -> list[dict]:
    from utils import exam_prep

    out = []
    for ev in exam_prep.lectures_on(cfg, schedule, breaks, d):
        out.append({"type": "lecture", "start": ev["start_dt"], "end": ev["end_dt"], "module_id": ev.get("module_id"),
                    "title": ev.get("title") or ev.get("type", "Vorlesung")})
    for ev in exam_prep.fixed_events(cfg, d, d, settings):
        out.append({"type": "event", "start": ev["start_dt"], "end": ev["end_dt"], "module_id": ev.get("module_id"),
                    "title": ev["title"]})
    for m in exam_prep.exams_on(cfg, d):
        out.append({"type": "exam", "start": datetime.combine(d, time(8, 0)), "end": datetime.combine(d, time(10, 0)),
                    "module_id": m["id"], "title": f"Klausur {m['short']}"})
    return out


def day_of(cfg: dict, key: str) -> date | None:
    return plan(cfg)["day_of"].get(key)


def week(cfg: dict, monday: date) -> dict:
    """Kalender einer Woche aus dem Tagesplan: vergangene Tage nur mit festen Terminen.
    {"days": {Tag: [Einträge]}, "windows", "free", "leftover": [(todo, Min.)], "source"}."""
    from utils import calendar_feed, exam_prep
    from utils.storage import get_schedule, lecture_breaks, load_settings

    p = plan(cfg)
    sunday = monday + timedelta(days=6)
    settings = load_settings()
    days, wins, free = {}, {}, {}
    missing = [d for d in (monday + timedelta(days=i) for i in range(7)) if d not in p["days"]]
    extra_wins = calendar_feed.windows(settings, min(missing), max(missing))[0] if missing else {}
    schedule, breaks = get_schedule(cfg), lecture_breaks(cfg)
    for i in range(7):
        d = monday + timedelta(days=i)
        wins[d] = p["windows"].get(d) or extra_wins.get(d, [])
        if d in p["days"]:
            days[d] = p["days"][d]
            free[d] = [(a, b) for a, b in calendar_feed.subtract(
                wins[d], [(e["start"], e["end"]) for e in days[d]])] if d >= p["first"] else []
        else:
            days[d] = sorted(_fixed_entries(cfg, schedule, breaks, d, settings), key=lambda e: e["start"])
            free[d] = [] if d < p["first"] else calendar_feed.subtract(
                wins[d], exam_prep.busy(cfg, schedule, breaks, d, settings))
    leftover = [(it.todo, it.left) for it in p["leftover"] if it.todo.get("due") and it.todo["due"] <= sunday]
    return {"days": days, "windows": wins, "free": free, "leftover": leftover, "source": p["source"]}


def planned_day(p: dict, t: dict) -> date:
    """Geplanter Tag eines To-dos (ohne Plan: Frist)."""
    return p["day_of"].get(t["key"]) or t["due"]
