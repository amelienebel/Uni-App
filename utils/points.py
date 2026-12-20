"""Teil 2: Punkte je Minithema (0–12, Start 2) und Prioritäten – ohne KI.

Die Punkte werden immer aus den gespeicherten Daten neu berechnet (nichts zusätzlich gespeichert außer dem
Punktwert neuer Antworten im Verlauf, `history[].pts`):
- Quiz/Check/Training-Antwort: Tabelle richtig/falsch × einfach/mittel/schwer (`QUIZ_POINTS`). Ein aufgeklappter
  Tipp hat keinen Einfluss. „Teilweise richtig“ (alte Freitextfragen) = 0.
- Nacharbeit/Vorbereiten: sicher +1, wackelig 0, nicht verstanden −1, nicht geschafft keine Wertung.
- Übungsblatt je Blatt und Durchgang (schwächste Einstufung): gut +1, mittel 0, schlecht −1.
- Nach jedem Schritt auf 0–12 begrenzt.
- Verfall (Korrektur D, rückwirkend): je Frist ohne Frage (Prio 1: 7, Prio 2: 10, Prio 3: 14, Streichen: 21 Tage,
  einstellbar) −1, nach jeder weiteren Frist erneut, solange das Thema auf oder über dem Ziel liegt. Die Frist zählt
  ab der letzten Frage (nie gefragt: ab dem ersten Ereignis, z. B. der Nacharbeit).

Priorität je Minithema (`data["priority"][mt] = {own, analysis, source, …}`): eigene > Analyse > Block >
„ohne Analyse“ = Prio 2. Ziele und Faktoren stehen in den Einstellungen (settings["points"]).
"""

from __future__ import annotations

from datetime import date, timedelta

START, MIN, MAX = 2, 0, 12
QUIZ_POINTS = {(True, "einfach"): 4, (True, "mittel"): 2, (True, "schwer"): 0,
               (False, "einfach"): 0, (False, "mittel"): -1, (False, "schwer"): -2}
NACH_POINTS = {"sicher": 1, "wackelig": 0, "unklar": -1}
EXERCISE_POINTS = {"gut": 1, "mittel": 0, "schlecht": -1}
_EX_ORDER = ["schlecht", "mittel", "gut"]
PRIOS = ("1", "2", "3", "streichen")
PRIO_LABELS = {"1": "Prio 1", "2": "Prio 2", "3": "Prio 3", "streichen": "Streichen"}
DEFAULTS = {"targets": {"1": 10, "2": 7, "3": 4, "streichen": 2},
            "factors": {"1": 3.0, "2": 2.0, "3": 1.0, "streichen": 0.5},
            "min_gap": 0.5, "decay": {"1": 7, "2": 10, "3": 14, "streichen": 21}}
STATUS_LABELS = {"neu": "neu", "unsicher": "0–1 Punkte", "wird sicher": "unter dem Ziel", "sicher": "Ziel erreicht"}
# alte Fokus-Stufe → Priorität (Korrektur A: wird nicht mehr als Priorität übernommen, nur noch für alte Tests)
FOCUS_PRIO = {"altklausur": "1", "blatt": "2", "vorlesung": "3", "raus": "streichen"}


# ---------------------------------------------------------------------------
# Einstellungen und Umstellung
# ---------------------------------------------------------------------------

def config(settings: dict | None = None) -> dict:
    if settings is None:
        from utils.storage import load_settings

        settings = load_settings()
    own = settings.get("points") or {}
    return {"targets": {**DEFAULTS["targets"], **(own.get("targets") or {})},
            "factors": {**DEFAULTS["factors"], **(own.get("factors") or {})},
            "decay": {**DEFAULTS["decay"], **(own.get("decay") or {})},
            "min_gap": own.get("min_gap", DEFAULTS["min_gap"])}


def decay_days(data: dict, mt: dict, cfg: dict | None = None) -> int:
    """Frist ohne Frage, nach der ein Punkt verfällt (je Priorität, Einstellungen → Ziele und Faktoren)."""
    return max(1, int((cfg or config())["decay"][priority(data, mt)]))


def active(data: dict) -> bool:
    """Neues Punktesystem für dieses Modul eingeschaltet (Einstellungen → Umstellung Punkte)."""
    return bool((data.get("points_v2") or {}).get("active"))


def since(data: dict) -> date | None:
    value = (data.get("points_v2") or {}).get("since")
    return date.fromisoformat(value) if value else None


# ---------------------------------------------------------------------------
# Priorität
# ---------------------------------------------------------------------------

def prio_entry(data: dict, mt_id: str) -> dict:
    return (data.get("priority") or {}).get(mt_id) or {}


def priority(data: dict, mt: dict) -> str:
    e = prio_entry(data, mt["id"])
    for key in ("own", "analysis", "block"):
        if e.get(key) in PRIOS:
            return e[key]
    return "2"


def without_analysis(data: dict, mt: dict) -> bool:
    e = prio_entry(data, mt["id"])
    return e.get("analysis") not in PRIOS and e.get("block") not in PRIOS


def target(data: dict, mt: dict, cfg: dict | None = None) -> int:
    return int((cfg or config())["targets"][priority(data, mt)])


def factor(data: dict, mt: dict, cfg: dict | None = None) -> float:
    return float((cfg or config())["factors"][priority(data, mt)])


def weight(data: dict, mt: dict, cfg: dict | None = None, pts: int | None = None) -> float:
    """Gewicht in der Fragenauswahl: Faktor × (Ziel − Punkte), sichere Themen mit Mindestlücke."""
    cfg = cfg or config()
    pts = points(data, mt, cfg=cfg) if pts is None else pts
    return factor(data, mt, cfg) * max(target(data, mt, cfg) - pts, float(cfg["min_gap"]))


# ---------------------------------------------------------------------------
# Punkte aus dem Verlauf
# ---------------------------------------------------------------------------

def quiz_points(correct, self_grade: str | None) -> int:
    """Punktwert einer Antwort nach der Tabelle (Tipp ohne Einfluss, „teilweise“ = 0)."""
    if correct not in (True, False):
        return 0
    return QUIZ_POINTS.get((correct, self_grade or "mittel"), 0)


def half(value: int) -> int:
    """Weitere Minithemen einer Single-Choice-Frage: halbe Punkte, zur Null gerundet (+4 → +2, −1 → 0)."""
    return int(value / 2)


def _clamp(p: int) -> int:
    return max(MIN, min(MAX, p))


def set_own(module_id: str, mt_id: str, prio: str | None) -> None:
    """Eigene Priorität setzen (None = zurück zur Analyse); ein Import überschreibt sie nie."""
    from utils.storage import load_module, save_module

    data = load_module(module_id)
    entry = data.setdefault("priority", {}).setdefault(mt_id, {})
    if prio in PRIOS:
        entry["own"] = prio
    else:
        entry.pop("own", None)
    save_module(module_id)


def is_tutorial(exercise_id: str | None) -> bool:
    """Tutoriumsblatt (VWL, Einheit „tut:…“): zählt nur nach oben, nicht für Klausurnähe und 2. Durchgang."""
    return str(exercise_id or "").startswith("tut:")


def events(data: dict, mt_id: str) -> list[dict]:
    """Alle Ereignisse eines Minithemas: {date, kind (frage/nacharbeit/blatt), delta, text}."""
    from utils.mastery import peek

    e = peek(data, mt_id)
    out = []
    nach = e.get("nacharbeit") or {}
    if nach.get("rating") in NACH_POINTS and nach.get("date"):
        out.append({"date": nach["date"], "kind": "nacharbeit", "delta": NACH_POINTS[nach["rating"]],
                    "text": f"Nacharbeit {nach['rating']}"})
    for rating in e.get("ratings") or []:  # Teil 2, Etappe 3: eingefügte Bewertungen (Nacharbeit/Blatt)
        if rating.get("stage") in ("sicher", "mittel", "unsicher") and not rating.get("void"):
            out.append({"date": rating["date"], "kind": rating.get("source", "bewertung"),
                        "delta": {"sicher": 1, "mittel": 0, "unsicher": -1}[rating["stage"]],
                        "text": rating.get("label", rating["stage"])})
    sheets: dict[str, dict] = {}
    for f in e.get("exercise_flags") or []:
        if f.get("kind") not in EXERCISE_POINTS:
            continue
        cur = sheets.get(f["exercise_id"])
        if cur is None or _EX_ORDER.index(f["kind"]) < _EX_ORDER.index(cur["kind"]):
            sheets[f["exercise_id"]] = f
    tut_days: set[str] = set()
    for ex_id, f in sheets.items():
        day = f.get("date") or "2000-01-01"
        if is_tutorial(ex_id):  # VWL-Tutorium zählt nur nach oben: gut +1, sonst 0; je Tag höchstens einmal
            if day in tut_days:
                continue
            tut_days.add(day)
            out.append({"date": day, "kind": "blatt", "delta": 1 if f["kind"] == "gut" else 0,
                        "text": f"Tutorium {f['kind']}"})
            continue
        out.append({"date": day, "kind": "blatt", "delta": EXERCISE_POINTS[f["kind"]],
                    "text": f"Blatt {'2. Durchgang ' if ex_id.endswith('#2') else ''}{f['kind']}"})
    out.sort(key=lambda x: x["date"])  # Aufgaben-Einstufungen vor den Antworten desselben Tages
    for h in e.get("history") or []:
        delta = h["pts"] if "pts" in h else quiz_points(h.get("correct"), h.get("self"))
        out.append({"date": h["date"], "kind": "frage", "delta": delta, "text": h.get("source", "quiz")})
    out.sort(key=lambda x: (x["date"], x["kind"] == "frage"))
    return out


FLOOR_BELOW = 2  # Verfall höchstens bis 2 Punkte unter das Ziel (nie unter 0)


def points(data: dict, mt: dict, today: date | None = None, cfg: dict | None = None,
           with_log: bool = False):
    """Aktueller Punktestand (0–12). `with_log` liefert zusätzlich die Einzelschritte (für die Vorschau).
    Verfall: rückwirkend ab der letzten Frage, nach jeder Frist ohne Frage −1, auch unter dem Ziel, aber nie mehr
    als 2 Punkte darunter und nie unter 0; nie gefragte Minithemen verfallen nicht."""
    cfg = cfg or config()
    today = today or date.today()
    tgt = target(data, mt, cfg)
    period = decay_days(data, mt, cfg)
    p = START
    log = []
    anchor: date | None = None

    def decay(until: date) -> None:
        nonlocal p, anchor
        if anchor is None:
            return
        while p > max(tgt - FLOOR_BELOW, 0) and anchor + timedelta(days=period) <= until:
            anchor += timedelta(days=period)
            p = _clamp(p - 1)
            log.append({"date": anchor.isoformat(), "kind": "verfall", "delta": -1, "text": "Verfall", "after": p})

    for ev in events(data, mt["id"]):
        d = date.fromisoformat(ev["date"])
        decay(d)
        p = _clamp(p + ev["delta"])
        if ev["kind"] == "frage":  # nie gefragt → kein Datum → kein Verfall
            anchor = d
        log.append({**ev, "after": p})
    decay(today)
    return (p, log) if with_log else p


def asked(data: dict, mt: dict) -> bool:
    from utils.mastery import peek

    return bool(peek(data, mt["id"]).get("history"))


def status(data: dict, mt: dict, cfg: dict | None = None, today: date | None = None) -> str:
    """neu / unsicher (0–1) / wird sicher (2 bis unter dem Ziel) / sicher (ab dem Ziel)."""
    cfg = cfg or config()
    if mt.get("split_into"):  # geteiltes Original: sicher erst, wenn alle Teile sicher sind
        from utils import split

        parts = split.parts_of(data, mt)
        if parts:
            order = ["neu", "unsicher", "wird sicher", "sicher"]
            states = [status(data, p, cfg, today) for p in parts]
            return "sicher" if all(x == "sicher" for x in states) else min(
                (x for x in states if x != "sicher"), key=order.index)
    if not events(data, mt["id"]):
        return "neu"
    p = points(data, mt, today, cfg=cfg)
    if p >= target(data, mt, cfg):
        return "sicher"
    return "wird sicher" if p >= 2 else "unsicher"


# ---------------------------------------------------------------------------
# Umstellung (Einstellungen → Umstellung Punkte): Vorschau, Umstellen, Rückgängig
# ---------------------------------------------------------------------------

BANDS = ((0, 3), (4, 6), (7, 9), (10, 12))
NEW_KEYS = ("points_v2", "points_archive", "priority")


def _fingerprint(data: dict) -> str:
    import hashlib
    import json

    old = {k: v for k, v in data.items() if k not in NEW_KEYS}
    return hashlib.sha256(json.dumps(old, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def provisional_priority(data: dict, mt: dict) -> str:
    """Vorläufige Priorität aus der bisherigen Fokus-Stufe (Altklausur 1, Blatt 2, Vorlesung 3, Raus Streichen)."""
    from utils import focus

    return FOCUS_PRIO[focus.level(data, mt)]


def preview(data: dict, settings: dict | None = None, today: date | None = None) -> dict:
    """Vorher/Nachher je Modul, ohne etwas zu speichern (ohne Analyse gilt Prio 2)."""
    from utils import mastery, topics

    cfg = config(settings)
    test = dict(data)
    if not active(data):
        test["points_v2"] = {"active": True, "since": (today or date.today()).isoformat()}
    rows = []
    for mt in topics.minitopics(data):
        new, log = points(test, mt, today, cfg, with_log=True)
        rows.append({"mt": mt, "old": mastery.old_points(data, mt), "new": new, "log": log,
                     "prio": priority(test, mt), "target": target(test, mt, cfg),
                     "old_sure": mastery.old_points(data, mt) >= mastery.POINTS_SURE,
                     "new_sure": bool(events(test, mt["id"])) and new >= target(test, mt, cfg)})
    n = len(rows) or 1
    return {"rows": rows, "count": len(rows),
            "old_sure": sum(r["old_sure"] for r in rows), "new_sure": sum(r["new_sure"] for r in rows),
            "old_avg": round(sum(r["old"] for r in rows) / n, 1), "new_avg": round(sum(r["new"] for r in rows) / n, 1),
            "bands": {f"{a}–{b}": sum(1 for r in rows if a <= r["new"] <= b) for a, b in BANDS}}


def switch_on(module_ids: list[str], backup: str, today: date | None = None) -> int:
    """Neues Punktesystem einschalten: alte Punkte und Fokus nach data["points_archive"]. Ohne Analyse gilt Prio 2.
    Alte Felder bleiben unverändert (Prüfsumme)."""
    import copy

    from utils import mastery, topics
    from utils.storage import load_module, now_iso, save_module

    day = (today or date.today()).isoformat()
    done = 0
    for module_id in module_ids:
        data = load_module(module_id)
        if active(data):
            continue
        before = _fingerprint(data)
        mts = topics.minitopics(data)
        if "points_archive" not in data:
            data["points_archive"] = {"date": day, "points": {m["id"]: mastery.old_points(data, m) for m in mts},
                                      "focus": copy.deepcopy(data.get("focus") or {})}
        old = data.get("points_v2") or {}
        data["points_v2"] = {**old, "active": True, "since": old.get("since") or day, "backup": backup,
                             "switched_at": now_iso()}
        if _fingerprint(data) != before:  # darf nie passieren: dann nichts speichern
            raise RuntimeError(f"Prüfsumme stimmt nicht ({module_id}) – nichts gespeichert.")
        save_module(module_id)
        done += 1
    return done


def switch_off(module_ids: list[str]) -> int:
    """Zurück zum alten System (0–3 Punkte, Fokus): alle Antworten seit der Umstellung bleiben erhalten."""
    from utils.storage import load_module, now_iso, save_module

    done = 0
    for module_id in module_ids:
        data = load_module(module_id)
        if not active(data):
            continue
        data["points_v2"] = {**data["points_v2"], "active": False, "undone_at": now_iso()}
        save_module(module_id)
        done += 1
    return done


def restore_backup(backup: str) -> int:
    """Modul-Dateien aus dem Backup der Umstellung zurückschreiben (vorher noch ein Backup des jetzigen Stands).
    Achtung: Antworten seit der Umstellung gehen dabei verloren (stehen aber im zusätzlichen Backup)."""
    import json
    import shutil
    from datetime import datetime

    from utils import cloud_sync, migration, storage

    root = storage.DATA_DIR / backup
    info = root / "INFO.json"
    cloud_sync.ensure_local(info)
    if not info.exists():
        return 0
    files = [f for f in json.loads(info.read_text(encoding="utf-8")).get("files", []) if f.startswith("modules/")]
    for rel in files:
        cloud_sync.ensure_local(root / rel)
    files = [f for f in files if (root / f).exists()]
    if not files:
        return 0
    migration.make_backup(f"vor-punkte-rueckgaengig_{datetime.now():%Y-%m-%d_%H%M%S}",
                          reason="Stand vor dem Zurücksetzen auf das Backup der Punkte-Umstellung")
    for rel in files:
        dest = storage.DATA_DIR / rel
        shutil.copy2(root / rel, dest)
        cloud_sync.notify_changed(dest)
    storage.reload_all()
    return len(files)


def overdue(data: dict, mt: dict, today: date | None = None, cfg: dict | None = None) -> int | None:
    """Tage über der Frist seit der letzten Frage; None = nicht überfällig oder nie gefragt."""
    from utils.mastery import peek

    cfg = cfg or config()
    today = today or date.today()
    hist = [h["date"] for h in peek(data, mt["id"]).get("history") or []]
    if not hist:
        return None
    last = date.fromisoformat(max(hist))
    over = (today - last).days - decay_days(data, mt, cfg)
    return over if over >= 0 else None


def overdue_summary(data: dict, today: date | None = None, cfg: dict | None = None) -> dict[str, dict]:
    """Je Priorität: {frist, total, overdue, lost} – überfällig (Frist ohne Frage verstrichen) und davon mit Verfall."""
    from utils import topics

    cfg = cfg or config()
    out = {p: {"frist": int(cfg["decay"][p]), "total": 0, "overdue": 0, "lost": 0} for p in PRIOS}
    for mt in topics.minitopics(data):
        row = out[priority(data, mt)]
        row["total"] += 1
        if overdue(data, mt, today, cfg) is not None:
            row["overdue"] += 1
            _, log = points(data, mt, today, cfg, with_log=True)
            row["lost"] += any(e["kind"] == "verfall" for e in log)
    return out
