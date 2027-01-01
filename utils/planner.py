"""Wochenübersicht, Lernfahrplan, To-do-Generierung und Fortschrittsberechnung."""

from __future__ import annotations

import re

from datetime import date, datetime, timedelta

from utils import spaced_repetition as sr
from utils.storage import CHAPTER_STATUS_FIELDS, chapter_number, days_until_exam, lecture_breaks, semester_dates


def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def break_for(d: date, breaks) -> str | None:
    """Name der vorlesungsfreien Zeit, in die das Datum fällt (sonst None)."""
    for start, end, name in breaks:
        if start <= d <= end:
            return name
    return None


def is_break_week(monday: date, breaks) -> bool:
    """Woche zählt als vorlesungsfrei, wenn Montag bis Freitag komplett in den Ferien liegen."""
    return all(break_for(monday + timedelta(days=i), breaks) for i in range(5))


def semester_week(semester_start: date, d: date, breaks=()) -> int:
    """1-basierte Vorlesungswoche ohne Ferienwochen (<= 0: vor Semesterbeginn)."""
    first, target = monday_of(semester_start), monday_of(d)
    if target < first:
        return (target - first).days // 7 + 1
    week, monday = 0, first
    while monday <= target:
        if not is_break_week(monday, breaks):
            week += 1
        monday += timedelta(weeks=1)
    return week


def current_lecture_week(cfg: dict, d: date) -> int:
    start, _ = semester_dates(cfg)
    return semester_week(start, d, lecture_breaks(cfg))


def chapter_for_week(chapters: list[dict], week: int) -> dict | None:
    """Kapitel, das in der gegebenen Vorlesungswoche behandelt wird (letztes mit week <= Woche)."""
    if week < 1:
        return None
    current = None
    for ch in sorted(chapters, key=lambda c: c.get("week") or 0):
        if (ch.get("week") or 0) <= week:
            current = ch
    return current


def _d(value: str) -> date:
    return date.fromisoformat(value)


def lectures_of(module_cfg: dict) -> list[dict]:
    """Vorlesungstermine laut Syllabus (Ablauf), chronologisch."""
    items = [{**lec, "date": _d(lec["date"])} for lec in module_cfg.get("lectures", [])]
    return sorted(items, key=lambda lec: lec["date"])


def exercises_of(module_cfg: dict) -> list[dict]:
    """Übungsblätter mit fester Nummer (index); `removed` (z. B. Fragestunde ohne Aufgaben) fällt weg, die Nummern
    der anderen bleiben gleich."""
    out = [{**ex, "week_of": _d(ex["week_of"]), "due": _d(ex["due"]) if ex.get("due") else None, "index": i}
           for i, ex in enumerate(module_cfg.get("exercises", [])) if not ex.get("removed")]
    return _sheet_parts(out)


def _sheet_parts(exs: list[dict]) -> list[dict]:
    """Geteilte Blätter („Blatt 2: … (A1–A4)“, „(A5–A9)“): `sheet_part` = eigener Bereich, Bereiche der anderen Teile
    und ob es der letzte Teil ist (er bekommt die Zusatzaufgaben außerhalb aller Bereiche)."""
    groups: dict[str, list[tuple[dict, tuple[int, int]]]] = {}
    for ex in exs:
        m = re.search(r"\bblatt\s*(\d+).*\(A(\d+)(?:\s*[-–]\s*A?(\d+))?\)", ex.get("title", ""), re.I)
        if m:
            groups.setdefault(m.group(1), []).append((ex, (int(m.group(2)), int(m.group(3) or m.group(2)))))
    for parts in groups.values():
        if len(parts) < 2:
            continue
        last = max(r[1] for _, r in parts)
        for ex, own in parts:
            ex["sheet_part"] = {"range": own, "others": [r for e, r in parts if e is not ex], "last": own[1] == last}
    return exs


def tasks_of(module_cfg: dict) -> list[dict]:
    return [{**t, "start": _d(t.get("start") or t["due"]), "due": _d(t["due"]), "index": i}
            for i, t in enumerate(module_cfg.get("tasks", []))]


PREP_DAYS_BEFORE = 1      # Vorlesung vorbereiten: 1 Tag vorher
# „Vorbereiten“ vorerst abgeschaltet (Reiter, To-dos, Häkchen, Zusammenfassung beim Upload). Der Code bleibt
# vollständig erhalten – True setzt alles wieder in Gang (Ablauf siehe CLAUDE.md → „Vorbereiten (abgeschaltet)“).
PREP_ENABLED = False
# Neues Lernsystem: Upload → Nacharbeit → Check 1 → Übungsblatt → Check 2 → Wochentraining (statt Karteikarten/Quiz).
# False stellt das alte Karteikartensystem mit allen Lernständen wieder her (die Karten bleiben immer erhalten).
LEARNING_V2 = True
REVIEW_DAYS_AFTER = 2     # Vorlesung nachbereiten: 2 Tage danach
EXERCISE_DAYS_BEFORE = 2  # Übungsblatt lösen: 2 Tage vor der Übung/dem Tutorium


def exercise_session(module_id: str, ex: dict, schedule: list[dict], breaks=()) -> date:
    """Datum der Übung/des Tutoriums, in dem das Blatt besprochen wird."""
    if ex.get("due"):
        return ex["due"]  # fester Termin laut Kursplan (z. B. Montags-Tutorium der Folgewoche)
    sessions = [e["date"] for e in week_events(schedule, ex["week_of"])
                if e.get("module_id") == module_id and e.get("type") in ("Übung", "Tutorium")
                and not break_for(e["date"], breaks)]
    return min(sessions) if sessions else ex["week_of"] + timedelta(days=4)


def weekday_before(d: date, weekday: int) -> date:
    """Letzter Tag mit diesem Wochentag vor d (0 = Montag … 6 = Sonntag)."""
    return d - timedelta(days=((d.weekday() - weekday) % 7) or 7)


def weekday_after(d: date, weekday: int) -> date:
    """Nächster Tag mit diesem Wochentag nach d."""
    return d + timedelta(days=((weekday - d.weekday()) % 7) or 7)


def prep_due(module_cfg: dict, lecture_date: date) -> date:
    """Frist „Vorlesung vorbereiten“: fester Wochentag laut config.json (deadlines), sonst 1 Tag vorher."""
    weekday = module_cfg.get("deadlines", {}).get("prep_weekday")
    return weekday_before(lecture_date, weekday) if weekday is not None \
        else lecture_date - timedelta(days=PREP_DAYS_BEFORE)


def review_due(module_cfg: dict, lecture_date: date) -> date:
    """Frist „Vorlesung nachbereiten“: fester Wochentag laut config.json (deadlines), sonst 2 Tage danach."""
    weekday = module_cfg.get("deadlines", {}).get("review_weekday")
    return weekday_after(lecture_date, weekday) if weekday is not None \
        else lecture_date + timedelta(days=REVIEW_DAYS_AFTER)


# Neues Lernsystem: Fristen je Vorlesung in Tagen nach dem Upload-Tag (config.json → deadlines.upload_weekday,
# z. B. Mathe Mo → Nacharbeit Mi, Check 1 Fr, Blatt So, Check 2 Di, Wochentraining Do der Folgewoche).
STEP_DAYS = {"upload": 0, "nacharbeit": 2, "check1": 4, "uebung": 6, "check2": 8, "training": 10}


def upload_day(module_cfg: dict, lecture_date: date) -> date | None:
    """Upload-Frist: der feste Upload-Wochentag am Vorlesungstag oder danach (None = kein fester Tag)."""
    weekday = module_cfg.get("deadlines", {}).get("upload_weekday")
    if weekday is None:
        return None
    return lecture_date + timedelta(days=(int(weekday) - lecture_date.weekday()) % 7)


def step_due(module_cfg: dict, lecture_date: date, step: str) -> date:
    """Frist eines Schritts (upload, nacharbeit, check1, uebung, check2, training) einer Vorlesung."""
    start = upload_day(module_cfg, lecture_date)
    days = {**STEP_DAYS, **(module_cfg.get("deadlines", {}).get("step_days") or {})}
    if start is None:  # ohne festen Upload-Tag: alte Regel (alles bis zur Nachbereitungsfrist)
        start = review_due(module_cfg, lecture_date)
        days = {"upload": 0, "nacharbeit": 0, "check1": 0, "uebung": 4, "check2": 7, "training": 9}
    return start + timedelta(days=int(days[step]))


_sheet_memo: dict[tuple, tuple] = {}  # wird je Seitenaufbau hundertfach gebraucht


def sheet_lectures(module_cfg: dict, schedule: list[dict], breaks=(), shifted: bool = True) -> dict[int, dict]:
    """Zuordnung Blatt → Vorlesung (siehe `_sheet_lectures`), zwischengespeichert für dieselben Eingaben."""
    key = (id(module_cfg), id(schedule), tuple(breaks), shifted, len(schedule), len(module_cfg.get("lectures", [])),
           len(module_cfg.get("exercises", [])), module_cfg.get("deadlines", {}).get("sheet_lecture_offset", 0))
    hit = _sheet_memo.get(key)
    if hit is None:
        if len(_sheet_memo) >= 40:
            _sheet_memo.clear()
        # Eingaben mit ablegen, damit ihre id() nicht für andere Objekte wiederverwendet wird
        hit = _sheet_memo[key] = (_sheet_lectures(module_cfg, schedule, breaks, shifted), module_cfg, schedule)
    return dict(hit[0])


def _sheet_lectures(module_cfg: dict, schedule: list[dict], breaks=(), shifted: bool = True) -> dict[int, dict]:
    """Übungsblatt (Index in config.json) → Vorlesung, zu der es gehört.

    Mit Kapitel: die erste noch freie Vorlesung desselben Kapitels vor der Besprechung (Mathe Blatt n → VL n,
    ExRW gleiche Woche, Statistik/VWL Vorwoche). Ohne Kapitel: die letzte freie Vorlesung vor der Woche der
    Besprechung (I&F Blatt 1 → VL am Dienstag davor). Kein Treffer → Blatt behält seine alte Frist."""
    lecs = [lec for lec in lectures_of(module_cfg) if not break_for(lec["date"], breaks)]
    taken: set[date] = set()
    out: dict[int, dict] = {}
    for ex in sorted(exercises_of(module_cfg), key=lambda e: e["week_of"]):
        session = exercise_session(module_cfg["id"], ex, schedule, breaks)
        if ex.get("chapter_id"):
            pool = [lec for lec in lecs if lec.get("chapter_id") == ex["chapter_id"] and lec["date"] < session]
            free = [lec for lec in pool if lec["date"] not in taken]
            chosen = free[0] if free else None
        else:
            free = [lec for lec in lecs if lec["date"] < monday_of(session) and lec["date"] not in taken]
            chosen = free[-1] if free else None
        if chosen:
            taken.add(chosen["date"])
            out[ex["index"]] = chosen
    offset = int(module_cfg.get("deadlines", {}).get("sheet_lecture_offset", 0)) if shifted else 0
    if offset:  # z. B. I&F: Blatt n gehört zur Vorlesung eine Woche später (Blatt 2 → VL 10.11., Frist 16.11.)
        pos = {lec["date"]: i for i, lec in enumerate(lecs)}
        out = {idx: lecs[pos[lec["date"]] + offset] for idx, lec in out.items() if pos[lec["date"]] + offset < len(lecs)}
    return out


def lecture_sheet(module_cfg: dict, lec: dict, schedule: list[dict], breaks=()) -> dict | None:
    """Übungsblatt (aus exercises_of) zur Vorlesung laut sheet_lectures."""
    pairs = sheet_lectures(module_cfg, schedule, breaks)
    idx = next((i for i, l in pairs.items() if l["date"] == lec["date"]), None)
    return next((ex for ex in exercises_of(module_cfg) if ex["index"] == idx), None) if idx is not None else None


# Umbau 3: Übungsblatt fällig an einem festen Wochentag, gerechnet ab der Woche der zugehörigen Vorlesung
# (config.json → deadlines.sheet_due / tutorial_due = {"weekday": 0–6, "weeks": 0 = dieselbe Woche, 1 = Folgewoche}).
# Mathe: {"after_session": 1} = ein Tag nach der Besprechung des Blatts (Besprechung 11.01. → Frist 12.01.).
def sheet_due_rule(module_cfg: dict, ex: dict) -> dict | None:
    dl = module_cfg.get("deadlines", {})
    tutorial = ex.get("tutorial") or "tutorial_nr" in ex
    return dl.get("tutorial_due") if tutorial and dl.get("tutorial_due") else dl.get("sheet_due")


def exercise_due(module_cfg: dict, ex: dict, schedule: list[dict], breaks=()) -> date:
    """Frist „Übungsblatt lösen“: fester Wochentag ab der Vorlesungswoche (sheet_due), sonst 6 Tage nach dem Upload."""
    fixed = (module_cfg.get("deadlines", {}).get("tutorial_due_dates") or {}).get(str(ex.get("tutorial_nr")))
    if fixed and "tutorial_nr" in ex:  # feste Frist für einzelne Tutoriumsblätter (VWL, Teil 2)
        return _d(fixed)
    rule = sheet_due_rule(module_cfg, ex) if LEARNING_V2 else None
    if rule and rule.get("after_session") is not None:
        session = exercise_session(module_cfg["id"], ex, schedule, breaks)
        return session + timedelta(days=int(rule["after_session"]))
    if rule:
        lec = sheet_lectures(module_cfg, schedule, breaks).get(ex.get("index"))
        if lec:
            due = monday_of(lec["date"]) + timedelta(weeks=int(rule.get("weeks", 0)), days=int(rule["weekday"]))
            return max(due, lec["date"])
    if LEARNING_V2 and module_cfg.get("deadlines", {}).get("upload_weekday") is not None:
        lec = sheet_lectures(module_cfg, schedule, breaks).get(ex.get("index"))
        if lec:
            return step_due(module_cfg, lec["date"], "uebung")
    return _old_exercise_due(module_cfg, ex, schedule, breaks)


def _old_exercise_due(module_cfg: dict, ex: dict, schedule: list[dict], breaks=()) -> date:
    """Frist „Übungsblatt lösen“ – ggf. um exercise_shift_days verschoben (Mathe: eine Woche früher), aber nie vor
    der Vorlesung, zu der das Blatt gehört."""
    base = _exercise_due(module_cfg, ex, schedule, breaks)
    shift = int(module_cfg.get("deadlines", {}).get("exercise_shift_days", 0))
    if not shift:
        return base
    shifted = base + timedelta(days=shift)
    lecture = next((lec["date"] for lec in lectures_of(module_cfg)
                    if ex.get("chapter_id") and lec.get("chapter_id") == ex["chapter_id"]), None)
    return shifted if lecture is None or shifted > lecture else base


def _exercise_due(module_cfg: dict, ex: dict, schedule: list[dict], breaks=()) -> date:
    """Frist „Übungsblatt lösen“: fester Wochentag vor der Übung (bzw. dem Tutorium, falls es keine Übung gibt)."""
    module_id = module_cfg["id"]
    session = exercise_session(module_id, ex, schedule, breaks)
    weekday = module_cfg.get("deadlines", {}).get("exercise_weekday")
    if weekday is None:
        return session - timedelta(days=EXERCISE_DAYS_BEFORE)
    anchor = session
    if not ex.get("due"):
        uebungen = [e["date"] for e in week_events(schedule, monday_of(session))
                    if e.get("module_id") == module_id and e.get("type") == "Übung" and e["date"] >= session
                    and not break_for(e["date"], breaks)]
        anchor = max(uebungen) if uebungen else session
    if anchor.weekday() == weekday:
        # Fester Abgabetag ohne Termin (z. B. Selbststudium bis Sonntag) = Frist; Sondertermin am Fristtag = Vortag
        return anchor - timedelta(days=1) if ex.get("start") else anchor
    return weekday_before(anchor, weekday)


def next_session(cfg: dict, module_cfg: dict, schedule: list[dict], now: date) -> dict | None:
    """Nächster Termin eines Moduls (Vorlesung oder Übung/Tutorium) inkl. Thema bzw. Übungsblatt."""
    from utils.storage import lecture_breaks, planning_end

    breaks = lecture_breaks(cfg)
    sem_end = planning_end(cfg)  # Termine bis zur letzten Klausur
    module_id = module_cfg["id"]
    lectures = {lec["date"]: lec for lec in lectures_of(module_cfg)}
    exercises = exercises_of(module_cfg)
    monday = monday_of(now)
    # Sondertermine: Blatt mit festem Datum und Uhrzeit, an dem laut Stundenplan keine Übung/kein Tutorium
    # stattfindet (ohne Uhrzeit ist das Datum nur eine Abgabefrist, z. B. Selbststudium bis Sonntag)
    session_days = {ev["date"] for week in range(0, 20) for ev in week_events(schedule, monday + timedelta(weeks=week))
                    if ev.get("module_id") == module_id and ev.get("type") in ("Übung", "Tutorium")}
    special = min(({"date": ex["due"], "type": "Übung", "start": ex.get("start", ""), "end": ex.get("end", ""),
                    "room": ex.get("room", ""), "module_id": module_id, "topic": ex["title"],
                    "chapter_id": ex.get("chapter_id")}
                   for ex in exercises if ex["due"] and ex.get("start") and ex["due"] >= now
                   and ex["due"] not in session_days),
                  key=lambda e: e["date"], default=None)
    regular = _next_regular(module_id, schedule, now, monday, sem_end, breaks, lectures, exercises)
    candidates = [e for e in (special, regular) if e]
    return min(candidates, key=lambda e: (e["date"], e.get("start", ""))) if candidates else None


def _next_regular(module_id, schedule, now, monday, sem_end, breaks, lectures, exercises) -> dict | None:
    for week in range(0, 20):
        for ev in week_events(schedule, monday + timedelta(weeks=week)):
            if ev.get("module_id") != module_id or ev["date"] < now or ev["date"] > sem_end \
                    or break_for(ev["date"], breaks):
                continue
            if ev.get("type") == "Vorlesung":
                lec = lectures.get(ev["date"])
                if lectures and not lec:
                    continue  # laut Kursplan keine Vorlesung (Ausfall)
                return {**ev, "topic": lec["topic"] if lec else "", "chapter_id": lec.get("chapter_id") if lec else None}
            if ev.get("type") in ("Übung", "Tutorium"):
                ex = next((e for e in exercises if exercise_session(module_id, e, schedule, breaks) == ev["date"]), None)
                if exercises and not ex:
                    continue  # an diesem Termin ist laut Kursplan kein Blatt dran
                return {**ev, "topic": ex["title"] if ex else "", "chapter_id": ex.get("chapter_id") if ex else None}
    return None


def lecture_key(module_id: str, lecture_date: date, field: str) -> str:
    return f"{module_id}:vl:{lecture_date.isoformat()}:{field}"


def exercise_key(module_id: str, exercise: dict) -> str:
    return f"{module_id}:ex:{exercise['week_of'].isoformat()}:{exercise['index']}"


def tutorial_key(module_id: str, exercise: dict) -> str:
    return exercise_key(module_id, exercise) + ":tut"


def tutorial_sheets(module_cfg: dict) -> list[dict]:
    """Tutoriumsblätter (VWL): Blatt 1 gehört zum Übungsblatt mit Index tutorial_sheets_from, Blatt n zum n-ten
    danach – gleiche Woche, gleiche Vorlesung, gleiche Frist, aber eigenes To-do."""
    start = module_cfg.get("tutorial_sheets_from")
    if start is None:
        return []
    return [{**ex, "tutorial_nr": ex["index"] - start + 1} for ex in exercises_of(module_cfg) if ex["index"] >= start]


def tutorial_title(ex: dict) -> str:
    topic = re.sub(r"^Übung(/Tutorium)?:\s*", "", ex["title"])
    return f"Tutoriumsblatt {ex['tutorial_nr']} · {topic}"


def current_chapter(cfg: dict, module_cfg: dict, module_data: dict, d: date, upcoming: bool = False) -> dict | None:
    """Kapitel der letzten (upcoming=False) bzw. nächsten (upcoming=True) Vorlesung laut Ablauf."""
    lectures = [lec for lec in lectures_of(module_cfg) if lec.get("chapter_id")]
    if not lectures:
        return chapter_for_week(module_data["chapters"], current_lecture_week(cfg, d))
    if upcoming:
        candidates = [lec for lec in lectures if lec["date"] >= d] or lectures[-1:]
        chosen = candidates[0]
    else:
        candidates = [lec for lec in lectures if lec["date"] <= d] or lectures[:1]
        chosen = candidates[-1]
    return next((ch for ch in module_data["chapters"] if ch["id"] == chosen["chapter_id"]), None)


def sync_chapter_status(module_cfg: dict, module_data: dict, chapter_id: str | None, field: str,
                        todo_state: dict) -> None:
    """Kapitelstatus = alle zugehörigen Termine (Vorlesungen bzw. Übungen) abgehakt."""
    if not chapter_id:
        return
    module_id = module_cfg["id"]
    if field == "uebung":
        keys = [exercise_key(module_id, ex) for ex in exercises_of(module_cfg) if ex.get("chapter_id") == chapter_id]
    else:
        keys = [lecture_key(module_id, lec["date"], field) for lec in lectures_of(module_cfg)
                if lec.get("chapter_id") == chapter_id]
    if not keys:
        return
    for ch in module_data["chapters"]:
        if ch["id"] == chapter_id:
            ch["status"][field] = all(todo_state.get(k) for k in keys)


def lecture_cancelled(cfg: dict, event: dict) -> bool:
    """Regulärer Vorlesungstermin, an dem laut Kursplan keine Vorlesung ist (Ausfall, z. B. vorverlegt)."""
    if event.get("type") != "Vorlesung":
        return False
    module = next((m for m in cfg["modules"] if m["id"] == event.get("module_id")), None)
    if not module or not module.get("lectures"):
        return False
    return event["date"] not in {lec["date"] for lec in lectures_of(module)}


def week_events(schedule: list[dict], monday: date) -> list[dict]:
    events = []
    for event in schedule:
        weekday = int(event.get("weekday", 0))
        events.append({**event, "date": monday + timedelta(days=weekday)})
    events.sort(key=lambda e: (e["date"], e.get("start", "")))
    return events


def generate_todos(cfg: dict, modules_data: dict[str, dict], schedule: list[dict], monday: date,
                   semester_start: date, semester_end: date, learning: dict, breaks=(),
                   with_prep: bool = True) -> list[dict]:
    """Erzeugt konkrete Aufgaben mit Fristen für die Woche ab `monday`.

    - Vorlesung vorbereiten / nachbereiten / Übungsblatt lösen: feste Wochentage pro Modul
      (config.json → deadlines), sonst 1 Tag vorher / 2 Tage danach / 2 Tage vor der Übung
    - Spaced-Repetition-Wiederholungen und Klausurvorbereitung je nach Klausurnähe
    Aufgaben mit Kapitelbezug sind direkt mit dem Kapitelstatus verknüpft.
    """
    week = semester_week(semester_start, monday, breaks)
    in_lecture_period = monday_of(semester_start) <= monday <= semester_end
    todos: list[dict] = []
    seen: set[str] = set()
    sunday = monday + timedelta(days=6)
    planned = {m["id"] for m in cfg["modules"] if m.get("lectures") or m.get("exercises")}

    def add(todo: dict) -> None:
        if todo["key"] not in seen:
            seen.add(todo["key"])
            todos.append(todo)

    for event in week_events(schedule, monday):
        module_id = event.get("module_id")
        if module_id not in modules_data or not in_lecture_period or event["date"] > semester_end:
            continue
        if break_for(event["date"], breaks):
            continue
        data = modules_data[module_id]
        if module_id in planned:
            continue
        module = next(m for m in cfg["modules"] if m["id"] == module_id)
        if event.get("type") == "Vorlesung":
            chapter = chapter_for_week(data["chapters"], week)
            if not chapter:
                continue
            idx = chapter_number(data, chapter["id"])
            if PREP_ENABLED:
                add({
                    "key": f"{module_id}:{chapter['id']}:vorbereitet",
                    "module_id": module_id, "chapter_id": chapter["id"], "status_field": "vorbereitet",
                    "kind": "Vorbereitung",
                    "title": f"Vorlesung vorbereiten – Kap. {idx}: {chapter['title']}",
                    "due": prep_due(module, event["date"]),
                })
            add({
                "key": f"{module_id}:{chapter['id']}:nachbereitet",
                "module_id": module_id, "chapter_id": chapter["id"], "status_field": "nachbereitet",
                "kind": "Nachbereitung",
                "title": f"Vorlesung nachbereiten – Kap. {idx}: {chapter['title']}",
                "due": review_due(module, event["date"]),
            })
        elif event.get("type") in ("Übung", "Tutorium"):
            chapter = chapter_for_week(data["chapters"], week - 1) or chapter_for_week(data["chapters"], week)
            if not chapter:
                continue
            idx = chapter_number(data, chapter["id"])
            add({
                "key": f"{module_id}:{chapter['id']}:uebung",
                "module_id": module_id, "chapter_id": chapter["id"], "status_field": "uebung",
                "kind": "Übungsblatt",
                "title": f"Übungsblatt lösen – Kap. {idx}: {chapter['title']}",
                "due": event["date"] - timedelta(days=EXERCISE_DAYS_BEFORE),
            })

    # Module mit Ablaufplan aus dem Syllabus: konkrete Termine statt Wochenraster
    for module in cfg["modules"]:
        module_id = module["id"]
        if module_id not in planned:
            continue
        for nr, lec in enumerate(lectures_of(module), start=1):
            if break_for(lec["date"], breaks):
                continue
            # Maßgeblich ist die Frist: z. B. Montagsvorlesung → Vorbereitung am Sonntag der Vorwoche
            label = f"{lec['date']:%d.%m.}: {lec['topic']}"
            if LEARNING_V2:
                for todo in lecture_steps_todos(cfg, module, modules_data[module_id], lec, nr, schedule, breaks):
                    if monday <= todo["due"] <= sunday:
                        add(todo)
                continue
            for field, kind, verb, due in (("vorbereitet", "Vorbereitung", "vorbereiten", prep_due(module, lec["date"])),
                                           ("nachbereitet", "Nachbereitung", "nachbereiten",
                                            review_due(module, lec["date"]))):
                if monday <= due <= sunday and (PREP_ENABLED or field != "vorbereitet"):
                    add({"key": lecture_key(module_id, lec["date"], field), "module_id": module_id,
                         "chapter_id": lec.get("chapter_id"), "status_field": None, "sync": field,
                         "kind": kind, "title": f"Vorlesung {verb} – {label}", "due": due})
        for ex in exercises_of(module):
            due = exercise_due(module, ex, schedule, breaks)
            if not (monday <= due <= sunday):
                continue
            add({"key": exercise_key(module_id, ex), "module_id": module_id, "chapter_id": ex.get("chapter_id"),
                 "status_field": None, "sync": "uebung", "kind": "Übungsblatt", "step": 4,
                 "title": f"Übungsblatt lösen – {ex['title']}", "due": due, "short": ex["title"],
                 "chip": _sheet_chip(ex["title"])})
        for ex in tutorial_sheets(module):
            due = exercise_due(module, ex, schedule, breaks)
            if monday <= due <= sunday:
                add({"key": tutorial_key(module_id, ex), "module_id": module_id, "chapter_id": ex.get("chapter_id"),
                     "status_field": None, "kind": "Übungsblatt", "step": 4, "due": due,
                     "title": f"{tutorial_title(ex)} lösen", "short": tutorial_title(ex),
                     "chip": f"Tut {ex['tutorial_nr']}"})
        if LEARNING_V2 and not QUIZ_REPLACES_CHECKS:
            since = v2_start(modules_data[module_id])
            for w in training_windows(cfg, module, schedule, breaks):
                if monday <= w["due"] <= sunday and (since is None or w["due"] >= since):
                    add({"key": w["key"], "module_id": module_id, "chapter_id": None, "status_field": None,
                         "kind": "Wochentraining", "step": 6, "due": w["due"], "start": w["start"],
                         "title": f"Wochentraining {module['short']} (inkl. Übungen und früherer Vorlesungen)",
                         "short": "Wochentraining (inkl. Übungen und früherer Vorlesungen)", "chip": "Wochentraining"})

    # Zusätzliche Termine mit Zeitraum (Klausuranmeldung, Quizze, Extra-Sessions) – für alle Module
    for module in cfg["modules"]:
        for task in tasks_of(module):
            if task["start"] <= sunday and task["due"] >= monday:
                add({"key": f"{module['id']}:task:{task['index']}", "module_id": module["id"], "chapter_id": None,
                     "status_field": None, "kind": "Aufgabe", "title": task["title"], "due": task["due"]})

    iso_week = f"{monday.isocalendar()[0]}-W{monday.isocalendar()[1]:02d}"
    for module in cfg["modules"]:
        module_id = module["id"]
        data = modules_data[module_id]
        days = days_until_exam(module_id, monday)
        due_cards = 0 if LEARNING_V2 else len(sr.due_queue(data["cards"], days, today=monday + timedelta(days=6)))
        if due_cards:
            add({
                "key": f"{module_id}:sr:{iso_week}",
                "module_id": module_id, "chapter_id": None, "status_field": None,
                "kind": "Wiederholung",
                "title": f"Lernkarten wiederholen (ca. {due_cards} fällig bis Sonntag)",
                "due": monday + timedelta(days=6),
            })
        if days is not None and 0 <= days <= 35 and not EXAM_PREP_V2:
            add({
                "key": f"{module_id}:klausur:{iso_week}",
                "module_id": module_id, "chapter_id": None, "status_field": None,
                "kind": "Klausurvorbereitung",
                "title": f"Altklausur unter Zeitdruck rechnen ({days} Tage bis zur Klausur)",
                "due": monday + timedelta(days=5),
            })

    if EXAM_PREP_V2 and with_prep:  # Klausurvorbereitung: eingeplante To-dos (2. Durchgang, Altklausuren, Extras)
        from utils import exam_prep

        for t in exam_prep.todos_between(cfg, monday, sunday):
            add(t)

    todos.sort(key=lambda t: (t["due"], t["module_id"] or "", t.get("step", 9)))
    return todos


def lecture_exercise(module: dict, lec: dict, schedule: list[dict] | None = None, breaks=()) -> dict | None:
    """Übungsblatt zur Vorlesung (laut sheet_lectures; ohne Stundenplan: gleiches Kapitel, bei mehreren das letzte)."""
    if schedule is not None:
        return lecture_sheet(module, lec, schedule, breaks)
    related = [ex for ex in exercises_of(module) if ex.get("chapter_id") and ex["chapter_id"] == lec.get("chapter_id")]
    return related[-1] if related else None


def check2_due(module: dict, lec: dict, schedule: list[dict], breaks=()) -> date:
    """Check 2: 8 Tage nach dem Upload-Tag (ohne festen Upload-Tag: Tag nach der Blatt-Frist)."""
    if module.get("deadlines", {}).get("upload_weekday") is not None:
        return step_due(module, lec["date"], "check2")
    ex = lecture_exercise(module, lec)
    if ex is None:
        return review_due(module, lec["date"]) + timedelta(days=7)
    return max(exercise_due(module, ex, schedule, breaks) + timedelta(days=1), review_due(module, lec["date"]))


def single_check(module_data: dict, lec: dict) -> bool:
    """Vorlesung hatte schon einen Check über alle Minithemen (vor der Aufteilung in Check 1 und 2)."""
    lec_id = f"vl:{lec['date'].isoformat()}"
    return any(s.get("kind") == "check" and s.get("lecture_id") == lec_id and s.get("finished_at")
               and not s.get("part") for s in module_data.get("sessions", []))


NACHARBEIT_DAYS = 2  # Umbau 3: „Vorlesung nacharbeiten (inkl. Upload)“ 2 Tage nach dem Termin
QUIZ_REPLACES_CHECKS = True
# Umbau 3 E9: Klausurvorbereitung (2. Durchgang, Altklausuren, Zusatz-To-dos) statt altem Klausur-Lernplan
EXAM_PREP_V2 = True  # Umbau 3: Check 1/2 und Wochentraining sind keine To-dos mehr (Quiz nach Lust und Laune)


def nacharbeit_field(module_data: dict, lec: dict) -> str:
    """Schlüssel-Feld des gemeinsamen Nacharbeit-To-dos: „nacharbeit“; bei früheren Vorlesungen (vor dem neuen
    Lernsystem nachbereitet) bzw. Vorlesungen mit einem Check über alles war die Nacharbeit freiwillig → „nachbereitet“."""
    lec_id = f"vl:{lec['date'].isoformat()}"
    if lec_id in set(module_data.get("legacy_lectures", [])) or single_check(module_data, lec):
        return "nachbereitet"
    return "nacharbeit"


def no_review(lec: dict) -> bool:
    """Q&A-/Wiederholungstermin ohne neuen Stoff (config.json → lectures[].no_review): keine Nacharbeit."""
    return bool(lec.get("no_review"))


def prepares(module: dict, lec: dict) -> bool:
    """Vorlesung wird vorher vorbereitet statt nachgearbeitet (config.json → module.prepare, ExRW ab 11.01.2027).
    Inhaltlich dasselbe wie die Nacharbeit (gleicher Schlüssel, gleiche Art), nur Name und Frist ändern sich."""
    rule = module.get("prepare") or {}
    return bool(rule.get("from")) and lec["date"] >= _d(rule["from"]) and not no_review(lec)


def review_word(module: dict, lec: dict) -> str:
    return "Vorbereiten" if prepares(module, lec) else "Nacharbeit"


def nacharbeit_due(module: dict, lec: dict) -> date:
    """Frist des gemeinsamen To-dos: 2 Tage nach dem Termin, beim Vorbereiten 2 Tage davor (Samstag vor Montag)."""
    if prepares(module, lec):
        return lec["date"] - timedelta(days=int((module.get("prepare") or {}).get("days_before", 2)))
    return lec["date"] + timedelta(days=NACHARBEIT_DAYS)


def lecture_steps_todos(cfg: dict, module: dict, module_data: dict, lec: dict, nr: int, schedule: list[dict],
                        breaks=()) -> list[dict]:
    """To-dos einer Vorlesung. Umbau 3: ein To-do „Vorlesung X nacharbeiten (inkl. Upload)“, 2 Tage nach dem Termin.
    Vorher: 1 Upload · 2 Nacharbeit · 3 Check 1 · 5 Check 2 (QUIZ_REPLACES_CHECKS = False stellt das wieder her)."""
    if QUIZ_REPLACES_CHECKS:
        if no_review(lec):
            return []
        field = nacharbeit_field(module_data, lec)
        label = f"{lec['date']:%d.%m.}: {lec['topic']}"
        prep = prepares(module, lec)
        return [{"module_id": module["id"], "chapter_id": lec.get("chapter_id"), "status_field": None,
                 "key": lecture_key(module["id"], lec["date"], field), "step": 2, "kind": "Nacharbeit",
                 "due": nacharbeit_due(module, lec), "short": f"Vorlesung {nr}: {lec['topic']}",
                 "chip": f"VL {nr} {'Vorbereiten' if prep else 'Nacharbeit'}",
                 **({"sync": "nachbereitet"} if field == "nachbereitet" else {}),
                 **({"label": "Vorbereiten"} if prep else {}),
                 "title": f"Vorlesung {nr} {'vorbereiten' if prep else 'nacharbeiten'} (inkl. Upload) – {label}"}]
    module_id = module["id"]
    due = step_due(module, lec["date"], "upload")
    label = f"{lec['date']:%d.%m.}: {lec['topic']}"
    base = {"module_id": module_id, "chapter_id": lec.get("chapter_id"), "status_field": None}
    short = f"Vorlesung {nr}: {lec['topic']}"
    todos = [{**base, "key": lecture_key(module_id, lec["date"], "nachbereitet"), "sync": "nachbereitet", "step": 1,
              "kind": "Upload", "due": due, "short": short, "chip": f"VL {nr} Upload",
              "title": f"Vorlesung {nr} hochladen (Folien, Umfang & Hinweise, genau lesen, Minithemen) – {label}"}]
    if f"vl:{lec['date'].isoformat()}" in set(module_data.get("legacy_lectures", [])):
        return todos
    whole = single_check(module_data, lec)
    if not whole:
        todos.append({**base, "key": lecture_key(module_id, lec["date"], "nacharbeit"), "step": 2,
                      "kind": "Nacharbeit", "due": step_due(module, lec["date"], "nacharbeit"), "short": short, "chip": f"VL {nr} Nacharbeit",
                      "title": f"Vorlesung {nr} nacharbeiten (Tutor-Chat, Zusammenfassung einfügen) – {label}"})
    todos.append({**base, "key": lecture_key(module_id, lec["date"], "check"), "step": 3, "kind": "Check 1",
                  "due": step_due(module, lec["date"], "check1"), "title": f"Vorlesung {nr} {module['short']} Check 1",
                  "short": f"Vorlesung {nr} {module['short']} Check 1", "chip": f"VL {nr} Check 1"})
    if not whole:
        todos.append({**base, "key": lecture_key(module_id, lec["date"], "check2"), "step": 5, "kind": "Check 2",
                      "due": check2_due(module, lec, schedule, breaks),
                      "title": f"Vorlesung {nr} {module['short']} Check 2",
                      "short": f"Vorlesung {nr} {module['short']} Check 2", "chip": f"VL {nr} Check 2"})
    return todos


def _sheet_chip(title: str) -> str:
    import re

    m = re.search(r"(?:Übungs)?[Bb]latt\s*(\d+)", title)
    return f"Blatt {m.group(1)}" if m else "Übungsblatt"


def overdue_before(cfg: dict, modules_data: dict[str, dict], schedule: list[dict], monday: date,
                   semester_start: date, semester_end: date, learning: dict, todo_state: dict, breaks=(),
                   weeks: int = 12) -> list[dict]:
    """Noch offene Aufgaben aus früheren Wochen (wandern in die aktuelle Woche mit)."""
    seen: set[str] = set()
    out = []
    for back in range(weeks, 0, -1):
        start = monday - timedelta(weeks=back)
        if start + timedelta(days=6) < monday_of(semester_start):
            continue
        for t in generate_todos(cfg, modules_data, schedule, start, semester_start, semester_end, learning, breaks):
            if t["due"] >= monday or t["key"] in seen or t["kind"] in ("Wiederholung", "Klausurvorbereitung"):
                continue
            seen.add(t["key"])
            if not todo_done(t, modules_data, todo_state):
                out.append({**t, "carried": True})
    return out


def v2_start(module_data: dict) -> date | None:
    """Tag der Umstellung auf das neue Lernsystem (Wochentrainings davor gab es nicht → kein Rückstand)."""
    at = (module_data.get("cards_archived") or {}).get("at")
    return date.fromisoformat(at[:10]) if at else None


def training_windows(cfg: dict, module: dict, schedule: list[dict], breaks=()) -> list[dict]:
    """Wochentraining je Vorlesung: fällig 10 Tage nach dem Upload-Tag (Donnerstag der Folgewoche bei Mathe).
    start = ab wann ein abgeschlossenes Training dafür zählt (Tag vor der Blatt-Frist). Schlüssel wie bisher am
    Übungsblatt, damit schon erledigte Trainings erledigt bleiben."""
    if module.get("deadlines", {}).get("upload_weekday") is None:
        return _old_training_windows(cfg, module, schedule, breaks)
    # Schlüssel nach der ursprünglichen Zuordnung, damit schon erledigte Trainings erledigt bleiben
    sheet_of = {lec["date"]: idx for idx, lec in sheet_lectures(module, schedule, breaks, shifted=False).items()}
    exs = {ex["index"]: ex for ex in exercises_of(module)}
    windows = []
    for lec in lectures_of(module):
        if break_for(lec["date"], breaks):
            continue
        idx = sheet_of.get(lec["date"])
        key = exercise_key(module["id"], exs[idx]) + ":training" if idx is not None \
            else lecture_key(module["id"], lec["date"], "training")
        windows.append({"key": key, "start": step_due(module, lec["date"], "uebung") - timedelta(days=1),
                        "due": step_due(module, lec["date"], "training"),
                        "ex_due": step_due(module, lec["date"], "uebung"), "lecture_date": lec["date"]})
    windows.sort(key=lambda w: w["due"])
    return windows


def _old_training_windows(cfg: dict, module: dict, schedule: list[dict], breaks=()) -> list[dict]:
    """Wochentraining je Modul: einmal pro Woche, nach dem Übungsblatt, spätestens am Tag vor der nächsten
    Vorlesung des Moduls. start = ab wann ein abgeschlossenes Training dafür zählt."""
    lectures = [lec["date"] for lec in lectures_of(module) if not break_for(lec["date"], breaks)]
    by_week: dict[date, dict] = {}
    for ex in exercises_of(module):
        due = exercise_due(module, ex, schedule, breaks)
        by_week[monday_of(due)] = {"ex": ex, "ex_due": due}
    windows = []
    for info in by_week.values():
        ex_due = info["ex_due"]
        nxt = next((d for d in lectures if d > ex_due), None)
        due = max(ex_due, nxt - timedelta(days=1)) if nxt else ex_due + timedelta(days=3)
        windows.append({"key": exercise_key(module["id"], info["ex"]) + ":training", "start": ex_due - timedelta(days=3),
                        "due": due, "ex_due": ex_due})
    windows.sort(key=lambda w: w["due"])
    return windows


def custom_todos(todo_state: dict, start: date | None = None, end: date | None = None) -> list[dict]:
    """Selbst eingetragene To-dos (todos.json → _custom) mit Datum im Zeitraum."""
    todos = []
    for item in todo_state.get("_custom", []):
        due = date.fromisoformat(item["date"])
        if (start is None or due >= start) and (end is None or due <= end):
            todos.append({"key": f"custom:{item['id']}", "module_id": item.get("module_id"), "chapter_id": None,
                          "status_field": None, "kind": "Eigenes", "title": item["title"], "due": due,
                          "custom": True})
    return todos


def is_parked(todo_state: dict, key: str) -> bool:
    """Überfälliges To-do zurückgestellt: nicht mehr bei Heute/Woche, im Modul weiter nachholbar."""
    return key in (todo_state.get("_parked") or {})


def todo_done(todo: dict, modules_data: dict[str, dict], todo_state: dict) -> bool:
    if todo.get("status_field"):
        data = modules_data[todo["module_id"]]
        for ch in data["chapters"]:
            if ch["id"] == todo["chapter_id"]:
                return bool(ch["status"].get(todo["status_field"]))
    return bool(todo_state.get(todo["key"]))


def module_progress(module_data: dict) -> dict:
    chapters = module_data["chapters"]
    total = len(chapters) * len(CHAPTER_STATUS_FIELDS)
    done = sum(1 for ch in chapters for key in CHAPTER_STATUS_FIELDS if ch["status"].get(key))
    chapter_share = done / total if total else 0.0
    stats = sr.card_stats(module_data["cards"])
    # Gesamtfortschritt: 70 % Kapitelbearbeitung, 30 % Kartenbeherrschung (falls Karten existieren)
    overall = chapter_share if not stats["total"] else 0.7 * chapter_share + 0.3 * stats["mastery"]
    return {"chapters": chapter_share, "cards": stats["mastery"], "overall": overall,
            "chapters_done": sum(1 for ch in chapters if all(ch["status"].values())), "n_chapters": len(chapters),
            "card_stats": stats}


def study_recommendations(cfg: dict, modules_data: dict[str, dict], today: date) -> list[dict]:
    """Priorisiert die Module für heute: Klausurnähe × offener Stoff + fällige Karten."""
    recs = []
    for module in cfg["modules"]:
        data = modules_data[module["id"]]
        days = days_until_exam(module["id"], today)
        pressure = sr.exam_pressure(days)
        progress = module_progress(data)
        due = len(sr.due_queue(data["cards"], days, today=today))
        score = pressure["weight"] * (1.2 - progress["overall"]) * 10 + due * 0.3
        open_chapters = [ch for ch in data["chapters"] if not all(ch["status"].values())]
        reason = []
        if days is not None and days >= 0:
            reason.append(f"Klausur in {days} Tagen")
        if due:
            reason.append(f"{due} Karten fällig")
        if open_chapters:
            reason.append(f"{len(open_chapters)} Kapitel offen")
        recs.append({"module_id": module["id"], "score": round(score, 1), "pressure": pressure,
                     "reason": ", ".join(reason) or "alles im Plan", "due": due})
    recs.sort(key=lambda r: r["score"], reverse=True)
    return recs


def format_due(d: date, today: date) -> str:
    delta = (d - today).days
    weekday = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"][d.weekday()]
    if delta == 0:
        rel = "heute"
    elif delta == 1:
        rel = "morgen"
    elif delta < 0:
        rel = f"überfällig seit {-delta} T."
    else:
        rel = f"in {delta} T."
    return f"{weekday}, {d:%d.%m.} ({rel})"


def parse_time(value: str) -> datetime | None:
    try:
        return datetime.strptime(value, "%H:%M")
    except (TypeError, ValueError):
        return None
