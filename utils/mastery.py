"""Wissensstand je Minithema: Spaced Repetition (FSRS), Schwierigkeitsleiter, Abdeckung, Archiv-Hinweise.

- Jede Antwort im Vorlesungs-Check oder Wochentraining wird mit der Selbstbewertung (schwer/mittel/einfach)
  zu einer FSRS-Bewertung kombiniert: falsch → „Nochmal“, teilweise/schwer → „Schwer“, mittel → „Gut“,
  einfach → „Leicht“. Ein benutzter Tipp drückt eine richtige Antwort auf „Schwer“.
- Leiter je Minithema: Single Choice → Multiple Choice (keine Freitext-/Zahl-Aufgaben mehr).
- Alte Karteikarten (Archiv) liefern nur einen HINWEIS (schwach/mittel/sicher): Er beeinflusst Reihenfolge und
  Einstiegsstufe, aber ein Minithema gilt erst als abgefragt/gelernt, wenn es wirklich gefragt wurde.
"""

from __future__ import annotations

from datetime import date, timedelta

from utils import points as _points
from utils import spaced_repetition as sr

LEVELS = ["sc", "mc", "freitext"]
LEVEL_LABELS = {"sc": "Single Choice", "mc": "Multiple Choice", "freitext": "Freitext"}
SELF_GRADES = {"schwer": "Schwer", "mittel": "Mittel", "einfach": "Einfach"}
# Umrechnung der alten 4 Stufen auf die neuen 3: Gar nicht/Etwas → schwer, Gut → mittel, Perfekt → einfach
ARCHIVE_GRADE = {0: "schwer", 1: "schwer", 2: "mittel", 3: "einfach"}
_SELF_VALUE = {"schwer": 0.0, "mittel": 0.5, "einfach": 1.0}
_PRIORITY = {"hoch": "high", "normal": "normal", "niedrig": "low"}
STATUS_ORDER = ["neu", "unsicher", "wird sicher", "sicher"]
STATUS_COLORS = {"neu": "#9AA3AF", "unsicher": "#D6455D", "wird sicher": "#E08A1E", "sicher": "#2E9D5B"}


def top_level(mt: dict) -> str:
    """Nur noch Single und Multiple Choice (auf Wunsch keine Freitext-/Zahl-Aufgaben mehr)."""
    return "mc"


def entry(data: dict, mt_id: str) -> dict:
    e = data.setdefault("mastery", {}).setdefault(mt_id, {})
    e.setdefault("asked", 0)
    e.setdefault("first_asked", None)
    e.setdefault("history", [])
    e.setdefault("exercise_flags", [])
    e.setdefault("fsrs", {"id": mt_id, "state": "new", "stability": None, "difficulty": None, "interval": 0,
                          "reps": 0, "lapses": 0, "due": None, "last_review": None, "history": []})
    return e


def peek(data: dict, mt_id: str) -> dict:
    """Wissensstand lesen, ohne etwas anzulegen."""
    return (data.get("mastery") or {}).get(mt_id) or {"asked": 0, "history": [], "exercise_flags": []}


# ---------------------------------------------------------------------------
# Archiv der Karteikarten
# ---------------------------------------------------------------------------

def card_value(card: dict) -> float | None:
    """0 (schwer) … 1 (einfach) aus den letzten drei Bewertungen einer alten Karte (umgerechnet auf 3 Stufen)."""
    history = card.get("history") or []
    if not history:
        return None
    vals = [_SELF_VALUE[ARCHIVE_GRADE.get(int(h.get("grade", 0)), "schwer")] for h in history[-3:]]
    value = sum(vals) / len(vals)
    if card.get("lapses", 0) >= 2:
        value = min(value, 0.4)
    return value


def archive_hint(data: dict, mt_id: str) -> dict | None:
    ids = [cid for cid, target in (data.get("archive_map") or {}).items() if target == mt_id]
    if not ids:
        return None
    cards = [c for c in data.get("cards", []) if c["id"] in ids]
    values = [v for v in (card_value(c) for c in cards) if v is not None]
    if not values:
        return {"cards": len(cards), "score": None, "label": "nie gelernt"}
    score = sum(values) / len(values)
    label = "schwach" if score < 0.4 else "mittel" if score < 0.75 else "sicher"
    return {"cards": len(cards), "score": round(score, 2), "label": label}


# ---------------------------------------------------------------------------
# Stufe, Status, Abdeckung
# ---------------------------------------------------------------------------

def start_level(data: dict, mt: dict) -> str:
    """Einstieg: Multiple Choice nur, wenn nichts dagegen spricht – die schwächste Einschätzung zählt
    (Nacharbeit „sicher“, aber Übung „lief schlecht“ → Single Choice)."""
    rating, ex = nacharbeit_rating(data, mt), exercise_rating(data, mt)
    if rating or ex:
        return "mc" if rating in (None, "sicher") and ex in (None, "gut") else "sc"
    hint = archive_hint(data, mt["id"])
    return "mc" if hint and hint["label"] == "sicher" else "sc"


def current_level(data: dict, mt: dict) -> str:
    e = peek(data, mt["id"])
    level = e.get("level") or start_level(data, mt)
    top = LEVELS.index(top_level(mt))
    return LEVELS[min(LEVELS.index(level), top)]


def retrievability(e: dict, today: date | None = None) -> float | None:
    fsrs = e.get("fsrs")
    if not fsrs or not e.get("asked"):
        return None
    return sr.retrievability(fsrs, today)


# ---------------------------------------------------------------------------
# Umbau 3: Punkte je Minithema – 3 Punkte = sicher
# ---------------------------------------------------------------------------

POINTS_MODE = True   # False = alter Status aus FSRS (neu / unsicher / wird sicher / sicher)
POINTS_SURE = 3
QUIZ_SOURCES = ("training", "quiz")  # Quiz-Durchgänge (früher Wochentraining) – zählen fürs Tagesziel
DAILY_GOAL = 5
STATUS_LABELS = {"neu": "neu", "unsicher": "0 Punkte", "wird sicher": "1–2 Punkte", "sicher": "sicher"}


def sure_word(data: dict, title: bool = False) -> str:
    """„Ziel erreicht“ im neuen Punktesystem (passend zur Legende), sonst „sicher“."""
    from utils import points

    if points.active(data):
        return "Ziel erreicht"
    return "Sicher" if title else "sicher"


def status_label(data: dict, status_: str) -> str:
    from utils import points

    return (points.STATUS_LABELS if points.active(data) else STATUS_LABELS).get(status_, status_)


def task_point(data: dict, mt: dict) -> bool:
    """„Sicher“ in einer Aufgabe: Nacharbeit „SICHER“ oder Übungsblatt „lief gut“ – zusammen höchstens 1 Punkt."""
    e = peek(data, mt["id"])
    return (e.get("nacharbeit") or {}).get("rating") == "sicher" \
        or any(f.get("kind") == "gut" for f in e.get("exercise_flags", []))


def points(data: dict, mt: dict) -> int:
    """Punkte: im neuen System (Teil 2, `utils/points.py`) 0–12, sonst die alten 0–3."""
    if _points.active(data):
        return _points.points(data, mt)
    return old_points(data, mt)


def sure_at(data: dict, mt: dict) -> int:
    """Ab so vielen Punkten gilt ein Minithema als sicher (neu: Ziel der Priorität, alt: 3)."""
    return _points.target(data, mt) if _points.active(data) else POINTS_SURE


def points_label(data: dict, mt: dict) -> str:
    return f"{points(data, mt)}/{sure_at(data, mt)} Punkte"


def old_points(data: dict, mt: dict) -> int:
    """Punkte aus dem gespeicherten Verlauf (nichts extra gespeichert): jedes „einfach“ (richtig, ohne Tipp) = +1,
    eine falsche Antwort = −1 (nicht unter 0), höchstens 3. „Sicher“ aus einer Aufgabe = 1 Punkt vorab."""
    p = 1 if task_point(data, mt) else 0
    for h in peek(data, mt["id"]).get("history", []):
        if h.get("correct") is False:
            p = max(0, p - 1)
        elif h.get("correct") is True and h.get("self") == "einfach" and not h.get("hints"):
            p = min(POINTS_SURE, p + 1)
    return p


def answered_on(data: dict, day: date, sources: tuple = QUIZ_SOURCES) -> int:
    """Beantwortete (bewertete) Quizfragen eines Moduls an einem Tag – für den Zähler „3/5“."""
    iso = day.isoformat()
    return sum(1 for e in (data.get("mastery") or {}).values() for h in e.get("history", [])
               if h.get("date") == iso and h.get("source") in sources)


def asked_on(data: dict, mt: dict, day: date) -> bool:
    iso = day.isoformat()
    return any(h.get("date") == iso for h in peek(data, mt["id"]).get("history", []))


def last_asked(data: dict, mt: dict) -> str:
    hist = peek(data, mt["id"]).get("history", [])
    return hist[-1]["date"] if hist else ""


def status(data: dict, mt: dict, today: date | None = None) -> str:
    if _points.active(data):
        return _points.status(data, mt)
    if POINTS_MODE:
        p = points(data, mt)
        if p >= POINTS_SURE:
            return "sicher"
        if p >= 1:
            return "wird sicher"
        return "unsicher" if peek(data, mt["id"]).get("asked") else "neu"
    e = peek(data, mt["id"])
    if not e.get("asked"):
        return "neu"
    r = retrievability(e, today) or 0.0
    last = e["history"][-1] if e.get("history") else {}
    if last.get("correct") is False or r < 0.6 or any(f["kind"] in WEAK_KINDS and f.get("open")
                                                      for f in e.get("exercise_flags", [])):
        return "unsicher"
    if current_level(data, mt) == top_level(mt) and r >= 0.85 and e["asked"] >= 2 and last.get("correct") is True:
        return "sicher"
    return "wird sicher"


def score(data: dict, mt: dict, today: date | None = None) -> float:
    """0–1 für Fortschrittsbalken (Stufe × Erinnerungswahrscheinlichkeit)."""
    e = peek(data, mt["id"])
    if not e.get("asked"):
        return 0.0
    top = LEVELS.index(top_level(mt))
    idx = LEVELS.index(current_level(data, mt))
    return round((idx + 1) / (top + 1) * (retrievability(e, today) or 0.5), 3)


def is_due(data: dict, mt: dict, today: date | None = None) -> bool:
    e = peek(data, mt["id"])
    if not e.get("asked"):
        return False
    due = (e.get("fsrs") or {}).get("due")
    return bool(due) and date.fromisoformat(due) <= (today or date.today())


def covered(data: dict, mt: dict) -> bool:
    return bool(peek(data, mt["id"]).get("asked"))


def coverage(data: dict, mts: list[dict]) -> tuple[int, int]:
    return sum(1 for m in mts if covered(data, m)), len(mts)


# ---------------------------------------------------------------------------
# Antwort verbuchen
# ---------------------------------------------------------------------------

def fsrs_grade(correct, self_grade: str, hints_used: int = 0) -> int:
    if correct is False:
        return 0
    if correct == "partial" or self_grade == "schwer":
        return 1
    grade = 3 if self_grade == "einfach" else 2
    return 1 if hints_used else grade


def record(data: dict, mt: dict, correct, self_grade: str, *, source: str, question_id: str | None,
           level_asked: str, hints_used: int = 0, days_to_exam: int | None = None,
           today: date | None = None, pts: int | None = None) -> dict:
    """Antwort + Selbstbewertung zu einem Minithema verbuchen (FSRS, Leiter, Abdeckung)."""
    today = today or date.today()
    e = entry(data, mt["id"])
    fsrs = e["fsrs"]
    fsrs["priority"] = _PRIORITY.get(mt.get("importance"), "normal")
    stable_before = (fsrs.get("stability") or 0) >= 7
    sr.review(fsrs, fsrs_grade(correct, self_grade, hints_used), days_to_exam, today)
    sure = correct is True and self_grade != "schwer" and not hints_used
    for flag in e["exercise_flags"]:
        if not flag.get("open"):
            continue
        if sure:
            # Schwäche aus der Übung gilt als bearbeitet nach sicheren richtigen Antworten an verschiedenen Tagen:
            # „lief schlecht“ braucht zwei, „ging so“ eine
            days = set(flag.get("sure_days") or [])
            days.add(today.isoformat())
            flag["sure_days"] = sorted(days)
            if len(days) >= FLAG_SURE_NEEDED.get(flag["kind"], 1):
                flag["open"] = False
                flag["closed"] = today.isoformat()
        elif correct is not True:
            flag["sure_days"] = []  # wieder falsch → von vorn
    nach = e.get("nacharbeit")
    if nach and nach.get("open") and sure:
        nach["open"] = False  # ebenso eine Schwäche aus der Nacharbeit
    if fsrs.get("interval", 0) < 1:  # falsch/schwer: nicht noch am selben Tag, sondern ab morgen wieder
        fsrs["interval"] = 1
        fsrs["due"] = (today + timedelta(days=1)).isoformat()
    if _weakest_open_flag(e) and fsrs["interval"] > FLAG_MAX_INTERVAL[_weakest_open_flag(e)]:
        # Schwäche aus dem Übungsblatt noch offen → bald wieder (auch wenn die Antwort „einfach“ war)
        fsrs["interval"] = FLAG_MAX_INTERVAL[_weakest_open_flag(e)]
        fsrs["due"] = (today + timedelta(days=fsrs["interval"])).isoformat()
    elif e.get("exercise_hits") and fsrs.get("interval", 0) > 1:  # kam im Übungsblatt dran → klausurrelevant → öfter
        fsrs["interval"] = max(1, round(fsrs["interval"] * EXERCISE_INTERVAL))
        fsrs["due"] = (today + timedelta(days=fsrs["interval"])).isoformat()
    top = LEVELS.index(top_level(mt))
    idx = LEVELS.index(level_asked) if level_asked in LEVELS else 0
    if correct is False:
        idx -= 1
    elif correct is True and self_grade in ("mittel", "einfach") and not hints_used:
        idx += 2 if self_grade == "einfach" and stable_before else 1
    flag = _weakest_open_flag(e)
    if flag:  # solange die Schwäche aus dem Blatt offen ist: „schlecht“ höchstens Single, „ging so“ höchstens Multiple
        top = min(top, LEVELS.index(FLAG_CAP[flag]))
    e["level"] = LEVELS[max(0, min(top, idx))]
    e["asked"] += 1
    e["first_asked"] = e["first_asked"] or today.isoformat()
    e["history"].append({"date": today.isoformat(), "source": source, "question_id": question_id,
                         "level": level_asked, "correct": correct, "self": self_grade, "hints": hints_used,
                         "pts": _points.quiz_points(correct, self_grade) if pts is None else pts})
    return e


EXERCISE_KINDS = {"gut": "Lief gut", "mittel": "Ging so", "schlecht": "Lief schlecht"}
EXERCISE_COLORS = {"gut": "#2E9D5B", "mittel": "#E08A1E", "schlecht": "#D6455D"}
WEAK_KINDS = ("mittel", "schlecht")
EXERCISE_INTERVAL = 0.6  # Abstand bis zur nächsten Abfrage bei Übungsstoff (kürzer = häufiger)
_EX_ORDER = ["schlecht", "mittel", "gut"]
# Offene Schwäche aus dem Übungsblatt: höchstens so viele Tage bis zur nächsten Abfrage …
FLAG_MAX_INTERVAL = {"schlecht": 2, "mittel": 4}
# … und so viele sichere richtige Antworten (an verschiedenen Tagen), bis sie als bearbeitet gilt
FLAG_SURE_NEEDED = {"schlecht": 2, "mittel": 1}
FLAG_CAP = {"schlecht": "sc", "mittel": "mc"}


def _weakest_open_flag(e: dict) -> str | None:
    kinds = {f["kind"] for f in e.get("exercise_flags", []) if f.get("open") and f["kind"] in WEAK_KINDS}
    return next((k for k in _EX_ORDER if k in kinds), None)


def open_flag_kind(data: dict, mt: dict) -> str | None:
    """Schwächste noch offene Rückmeldung aus den Übungsblättern (schlecht/mittel) oder None."""
    return _weakest_open_flag(peek(data, mt["id"]))


def apply_exercise_flag(data: dict, mt: dict, exercise_id: str, kind: str, text: str,
                        today: date | None = None) -> None:
    """Rückmeldung aus der Übung: „schlecht“ → sofort fällig, höchstens Single Choice; „mittel“ → in zwei Tagen
    fällig, höchstens Multiple Choice; beide bleiben offen bis zu einer sicheren richtigen Antwort. „gut“ → Einstieg
    Multiple Choice, sonst nur vermerkt."""
    today = today or date.today()
    e = entry(data, mt["id"])
    if any(f["exercise_id"] == exercise_id and f["kind"] == kind and f["text"] == text for f in e["exercise_flags"]):
        return
    # Neu zugeordnet (z. B. anderer Wortlaut): war diese Schwäche aus demselben Blatt schon bearbeitet, bleibt sie es
    prev = [f for f in e["exercise_flags"] if f["exercise_id"] == exercise_id and f["kind"] == kind]
    if prev:
        e["exercise_flags"].append({**prev[-1], "text": text})
        return
    e["exercise_flags"].append({"exercise_id": exercise_id, "kind": kind, "text": text, "date": today.isoformat(),
                                "open": kind in WEAK_KINDS})
    if kind not in WEAK_KINDS:
        return
    cap = FLAG_CAP[kind]
    if e.get("level") and LEVELS.index(e["level"]) > LEVELS.index(cap):
        e["level"] = cap
    if e.get("asked"):
        soon = today + timedelta(days=0 if kind == "schlecht" else 2)
        due = (e.get("fsrs") or {}).get("due")
        if not due or date.fromisoformat(due) > soon:
            e["fsrs"]["due"] = soon.isoformat()


def exercise_rating(data: dict, mt: dict, exercise_id: str | None = None) -> str | None:
    """Schwächste Rückmeldung aus den Übungen (optional nur aus einem Blatt): schlecht > mittel > gut."""
    kinds = {f["kind"] for f in peek(data, mt["id"]).get("exercise_flags", [])
             if exercise_id is None or f.get("exercise_id") == exercise_id}
    return next((k for k in _EX_ORDER if k in kinds), None)


def set_exercise_hits(data: dict, exercise_id: str, hits: dict[str, list[str]]) -> None:
    """Aufgaben eines Übungsblatts je Minithema (ersetzt die frühere Zuordnung dieses Blatts)."""
    for mt_id, e in (data.get("mastery") or {}).items():
        if e.get("exercise_hits"):
            e["exercise_hits"] = [h for h in e["exercise_hits"] if h.get("exercise_id") != exercise_id]
    for mt_id, tasks in hits.items():
        entry(data, mt_id).setdefault("exercise_hits", []).append({"exercise_id": exercise_id, "tasks": tasks})


def exercise_hits(data: dict, mt: dict) -> list[dict]:
    """Übungsblätter (mit Aufgaben), in denen das Minithema dran kam."""
    return peek(data, mt["id"]).get("exercise_hits") or []


def exercise_tasks(data: dict, mt: dict, exercise_id: str) -> list[str]:
    return [t for h in exercise_hits(data, mt) if h.get("exercise_id") == exercise_id for t in h.get("tasks", [])]


def in_exercise(data: dict, mt: dict) -> bool:
    """Minithema kam in einem Übungsblatt dran → klausurrelevanter (wird stärker gewichtet). Tutorium zählt nicht."""
    return any(not _points.is_tutorial(h.get("exercise_id")) for h in exercise_hits(data, mt))


def has_open_flag(data: dict, mt: dict) -> bool:
    return any(f["kind"] in WEAK_KINDS and f.get("open") for f in peek(data, mt["id"]).get("exercise_flags", []))


def next_due(data: dict, mts: list[dict], today: date | None = None) -> list[dict]:
    today = today or date.today()
    return [m for m in mts if is_due(data, m, today)]


def week_window(today: date) -> tuple[date, date]:
    monday = today - timedelta(days=today.weekday())
    return monday, monday + timedelta(days=6)


# ---------------------------------------------------------------------------
# Nacharbeit (externer Tutor-Chat): Einstufung je Minithema
# ---------------------------------------------------------------------------

NACH_RATINGS = {"sicher": "Sicher", "wackelig": "Wackelig", "unklar": "Nicht verstanden", "offen": "Nicht geschafft"}
NACH_COLORS = {"sicher": "#2E9D5B", "wackelig": "#E08A1E", "unklar": "#D6455D", "offen": "#9AA3AF"}
_NACH_ORDER = ["unklar", "offen", "wackelig", "sicher"]


def apply_nacharbeit(data: dict, mt: dict, rating: str, text: str, practice: str = "",
                     today: date | None = None) -> None:
    """Einstufung aus der Zusammenfassung des Tutor-Chats: sicher → Einstieg Multiple Choice; wackelig / nicht
    verstanden / nicht geschafft → Einstieg Single Choice, bleibt offen bis zu einer sicheren richtigen Antwort.
    Mehrere Zeilen zum selben Minithema: die schwächere Einstufung zählt."""
    today = today or date.today()
    e = entry(data, mt["id"])
    old = e.get("nacharbeit")
    if old and old.get("date") == today.isoformat() and _NACH_ORDER.index(old["rating"]) < _NACH_ORDER.index(rating):
        rating, text = old["rating"], old["text"] + (f" | {text}" if text else "")
    e["nacharbeit"] = {"rating": rating, "text": text, "practice": practice or (old or {}).get("practice", ""),
                       "date": today.isoformat(), "open": rating != "sicher"}
    if rating != "sicher" and e.get("level") == "freitext":
        e["level"] = "mc"


def nacharbeit_rating(data: dict, mt: dict) -> str | None:
    return (peek(data, mt["id"]).get("nacharbeit") or {}).get("rating")


def not_worked(data: dict, mt: dict) -> bool:
    """Nacharbeit „nicht geschafft“ und noch keine Antwort → graue Pille „nicht bearbeitet“, zählt keine Punkte."""
    e = peek(data, mt["id"])
    return (e.get("nacharbeit") or {}).get("rating") == "offen" and not e.get("history")


def has_open_nacharbeit(data: dict, mt: dict) -> bool:
    return bool((peek(data, mt["id"]).get("nacharbeit") or {}).get("open"))


def weak_notes(data: dict, mt: dict) -> list[str]:
    """Was beim Nacharbeiten und in der Übung gehakt hat (fließt in neue Fragen und die Korrektur ein)."""
    e = peek(data, mt["id"])
    out = [f"Übung ({EXERCISE_KINDS.get(f['kind'], '')}): {f['text']}" for f in e.get("exercise_flags", [])
           if f["kind"] in WEAK_KINDS and f.get("open")]
    nach = e.get("nacharbeit") or {}
    if nach.get("open"):
        out.append(f"Nacharbeit ({NACH_RATINGS.get(nach['rating'], '')}): {nach.get('text', '')}".strip())
        if nach.get("practice"):
            out.append(f"Als Nächstes üben: {nach['practice']}")
    return out


def is_problem(data: dict, mt: dict, source: str | None = None) -> bool:
    """Letzte Antwort zum Minithema war falsch, nur teilweise richtig oder „schwer“ (optional nur aus Checks)."""
    hist = [h for h in peek(data, mt["id"]).get("history", []) if source is None or h.get("source") == source]
    if not hist:
        return False
    last_any = peek(data, mt["id"])["history"][-1]
    if last_any is not hist[-1] and last_any.get("correct") is True and last_any.get("self") != "schwer":
        return False  # inzwischen sicher beantwortet
    return hist[-1].get("correct") is not True or hist[-1].get("self") == "schwer"
