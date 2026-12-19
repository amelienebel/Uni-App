"""Fragenspeicher für Vorlesungs-Check und Wochentraining.

Kosten sparen:
- Jede Frage wird gespeichert und wiederverwendet: höchstens MAX_USES-mal und frühestens, wenn mindestens eine
  andere Session des Moduls dazwischen lag. Danach entsteht zum selben Minithema eine neue Frage.
- Altklausuren und Übungsblätter werden einmal zu einem kompakten Klausurstil-Profil zusammengefasst (statt bei
  jeder Erstellung zehntausende Zeichen mitzuschicken); Regeln + Profil stehen im (gecachten) Systemprompt.
- Claude bekommt nur die Folienseiten der benötigten Minithemen; alle neuen Fragen einer Session entstehen in
  EINER Anfrage – Tipps, Begründung je Option und Musterlösung gleich mit. Auswahlfragen und Zahlen prüft die App
  selbst; nur Freitext bewertet Haiku.
"""

from __future__ import annotations

import random
import re
from decimal import Decimal, InvalidOperation

from utils import ai
from utils.config import exam_format, get_module
from utils.storage import documents_of, get_document_pages, load_module, new_id, now_iso, save_module
from utils.units import lecture_notes

MAX_USES = 3
MIN_GAP = 1  # so viele andere Sessions müssen mindestens dazwischen liegen
MINUTES = {"sc": 1.0, "mc": 1.5, "zahl": 2.5, "freitext": 3.5}
TYPE_LABELS = {"sc": "Single Choice", "mc": "Multiple Choice", "zahl": "Kopfrechnen", "freitext": "Freitext"}
CALC_RANK = {"keins": 0, "rechenweg": 0, "kopf": 1, "notizblatt": 2, "taschenrechner": 3}
MATERIAL_CHARS = 60000
TOOLS = {"calculator": True, "notepad": True}  # Taschenrechner und Notizblatt stehen immer zur Verfügung


def max_calc(settings: dict) -> int:
    return 3 if settings.get("calculator") else 2 if settings.get("notepad") else 1


def calc_rule(settings: dict) -> str:
    rank = max_calc(settings)
    if rank == 3:
        return ("Taschenrechner erlaubt: auch krummere Zahlen möglich, dann aber als Auswahlfrage mit Zahlen-Optionen "
                "(keine Eingabe). Bei type \"zahl\" trotzdem ein glattes, eindeutiges Ergebnis.")
    if rank == 2:
        return ("Kein Taschenrechner, aber Notizblatt: Kopfrechnen in höchstens 2–3 Schritten mit glatten "
                "Zwischenergebnissen und glattem Endergebnis.")
    return "Kein Taschenrechner, kein Notizblatt: höchstens EIN einfacher Rechenschritt mit kleinen, glatten Zahlen."


def question_type(mt: dict, level: str, settings: dict) -> str:
    """Fragetyp aus Stufe und Art des Minithemas (Rechnen nie als Freitext/Formeleingabe)."""
    return "sc" if level == "sc" else "mc"


def minutes(q: dict) -> float:
    return MINUTES.get(q.get("type"), 1.5)


# ---------------------------------------------------------------------------
# Klausurprofil aus der Analyse der Nutzerin (Teil 2, Etappe 3.5)
# ---------------------------------------------------------------------------

PROFILE_PROMPT = """Verdichte die Klausur-Analyse des Moduls „{module}“ unten zu einem Klausurprofil (höchstens ~800
Wörter) für das Schreiben neuer, klausurnaher Übungsfragen: Aufbau der Klausur (Aufgabenarten, Punkte, Zeit),
worauf es ankommt, Widersprüche/Besonderheiten zwischen den Klausuren. Schließe mit einer Liste
„Typische Fallen:“ (je Zeile eine konkrete Falle bzw. ein typischer Fehler, aus dem man falsche Antwortoptionen
bauen kann). Nur was in der Analyse steht, nichts erfinden.

<analyse>
{text}
</analyse>"""
PROFILE_RULE = """
Klausurprofil (unten, aus der Analyse der Studentin): Richte Fragen an Aufbau und Schwerpunkten der echten Klausur
aus. Nutze die „Typischen Fallen“ als Vorlage für plausible falsche Antwortoptionen."""
PROFILE_CHARS = 60000


def profile_source(data: dict) -> str:
    """Analyse-Text fürs Klausurprofil: Fließtext der importierten Word-Datei, sonst das Textfeld „Analyse“."""
    prose = ((data.get("analysis_prose") or {}).get("text") or "").strip()
    return prose or ((data.get("focus_analysis") or {}).get("text") or "").strip()


def _hash(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode()).hexdigest()[:16]


def needs_profile(data: dict) -> bool:
    src = profile_source(data)
    return bool(src) and (data.get("exam_profile") or {}).get("hash") != _hash(src)


def exam_profile(cfg: dict, module_id: str, data: dict, create: bool = True) -> str:
    """Klausurprofil (Haiku, einmal je Modul; neu nur, wenn sich der Analyse-Text ändert)."""
    src = profile_source(data)
    stored = data.get("exam_profile") or {}
    if not src:
        return ""
    if stored.get("hash") == _hash(src) or not create or not ai.is_available():
        return stored.get("text", "")  # bis zur Neuerstellung gilt das vorige Profil
    text = ai.complete(PROFILE_PROMPT.format(module=get_module(cfg, module_id)["name"], text=src[:PROFILE_CHARS]),
                       max_tokens=3000, effort="low", task="summary")
    data["exam_profile"] = {"hash": _hash(src), "text": text.strip(), "created_at": now_iso()}
    save_module(module_id)
    return text.strip()


# ---------------------------------------------------------------------------
# Klausurstil-Profil
# ---------------------------------------------------------------------------

STYLE_PROMPT = """Fasse den Klausurstil des Moduls „{module}“ (KLAUSURFORMAT: {exam_format}) aus den Altklausuren und
Übungsblättern unten zu einem kompakten Stilprofil zusammen (höchstens ~1.500 Wörter), mit dem später neue,
klausurnahe Fragen geschrieben werden: Aufbau und Aufgabentypen, typische Operatoren und Formulierungen,
Schwierigkeitsgrad, typische Fallen/Distraktoren, Themen nach Häufigkeit und Punkten, und 3 kurze typische
Beispielaufgaben (wörtlich oder sinngemäß). Keine Lösungen nötig.

{material}"""


def _style_key(data: dict) -> str:
    exams = sorted(d["id"] for d in documents_of(data, ("altklausur",)))
    sheets = len(documents_of(data, ("uebung", "loesung")))
    return ",".join(exams) + f"|{sheets // 3}"


def style_profile(cfg: dict, module_id: str, data: dict) -> str:
    """Kompaktes Stilprofil (einmal erzeugt, neu nur bei neuen Altklausuren bzw. ab drei neuen Blättern)."""
    from utils.learning import exam_style_material

    module = get_module(cfg, module_id)
    stored = data.get("style_profile") or {}
    key = _style_key(data)
    if stored.get("key") == key:
        return stored.get("text", "")
    material = exam_style_material(cfg, module_id, data)
    text = ""
    if material.strip() and ai.is_available():
        text = ai.complete(STYLE_PROMPT.format(module=module["name"], exam_format=exam_format(module)["label"],
                                               material=material), max_tokens=6000, effort="low", task="summary")
    data["style_profile"] = {"key": key, "text": text.strip(), "created_at": now_iso()}
    save_module(module_id)
    return text.strip()


# ---------------------------------------------------------------------------
# Wiederverwenden
# ---------------------------------------------------------------------------

def session_counter(data: dict) -> int:
    return int(data.get("session_counter", 0))


REUSE_DAYS = 14     # Teil 2: eine Frage kommt wieder, wenn seit ihrem letzten Einsatz 14 Tage vergangen sind …
REUSE_ANSWERS = 20  # … oder 20 andere Fragen des Moduls beantwortet wurden


def blocked(q: dict) -> bool:
    """Gemeldete oder auffällige Fragen kommen nie wieder (auch im neuen System)."""
    return bool(q.get("option_flag") or q.get("reported")
                or any(f.get("kind") != "Sonstiges" for f in q.get("feedback") or []))


def answer_counter(data: dict) -> int:
    """Laufende Zahl beantworteter Fragen des Moduls (aus den Sessions, nichts extra gespeichert)."""
    return sum(1 for s in data.get("sessions", []) for it in s.get("items", []) if it.get("self"))


def _last_use(data: dict) -> dict[str, tuple[str, int]]:
    """Frage → (Datum, Antwortzähler) ihres letzten Einsatzes, aus den gespeicherten Sessions."""
    out: dict[str, tuple[str, int]] = {}
    n = 0
    for s in data.get("sessions", []):
        day = (s.get("started_at") or "")[:10]
        for it in s.get("items", []):
            out[it["question_id"]] = (day, n)
            if it.get("self"):
                n += 1
    return out


def reusable_v2(data: dict, mt_id: str, qtype: str, settings: dict, exclude: set[str] | None = None,
                today: str | None = None) -> dict | None:
    """Teil 2: Frage frei, wenn 14 Tage seit dem letzten Einsatz oder 20 andere Antworten im Modul dazwischen.
    Keine Obergrenze mehr für die Zahl der Einsätze; gemeldete/auffällige Fragen bleiben draußen."""
    from datetime import date, timedelta

    exclude = exclude or set()
    limit = max_calc(settings)
    today = today or date.today().isoformat()
    cut = (date.fromisoformat(today) - timedelta(days=REUSE_DAYS)).isoformat()
    last = _last_use(data)
    count = answer_counter(data)
    candidates = []
    for q in data.get("questions", []):
        if q["minitopic_id"] != mt_id or q["type"] != qtype or q["id"] in exclude or blocked(q) \
                or CALC_RANK.get(q.get("calc", "keins"), 0) > limit:
            continue
        used = last.get(q["id"])
        if used and not (used[0] <= cut or count - used[1] >= REUSE_ANSWERS):
            continue
        candidates.append(q)
    candidates.sort(key=lambda q: (last.get(q["id"], ("", -1)), len(q.get("used_in", []))))
    return candidates[0] if candidates else None


def reusable(data: dict, mt_id: str, qtype: str, session_no: int, settings: dict,
             exclude: set[str] | None = None) -> dict | None:
    from utils import points

    if points.active(data):
        return reusable_v2(data, mt_id, qtype, settings, exclude)
    exclude = exclude or set()
    limit = max_calc(settings)
    candidates = [q for q in data.get("questions", []) if q["minitopic_id"] == mt_id and q["type"] == qtype
                  and not q.get("retired") and not q.get("option_flag")
                  and q["id"] not in exclude and len(q.get("used_in", [])) < MAX_USES
                  and CALC_RANK.get(q.get("calc", "keins"), 0) <= limit
                  and all(session_no - n > MIN_GAP for n in q.get("used_in", []))]
    candidates.sort(key=lambda q: (len(q.get("used_in", [])), q.get("created_at", "")))
    return candidates[0] if candidates else None


def mark_used(q: dict, session_no: int, keep: bool = False) -> None:
    """keep = neues Punktesystem: keine Obergrenze, die Frage wird nicht ausgemustert."""
    q.setdefault("used_in", []).append(session_no)
    if not keep and len(q["used_in"]) >= MAX_USES:
        q["retired"] = True


# ---------------------------------------------------------------------------
# Neue Fragen erzeugen
# ---------------------------------------------------------------------------

QUESTIONS_SYSTEM = ai.BASE_SYSTEM + """

Du schreibst Klausur-Übungsfragen für eine BWL-Studentin (LMU, 1. Semester) – genau eine Frage pro Auftragszeile.

Fragetypen:
- "sc": Single Choice, genau 4 Optionen, genau eine richtig (correct_indices = [Index 0–3]).
- "mc": Multiple Choice, genau 5 Optionen, GENAU so viele richtig wie „richtige=k“ in der Auftragszeile verlangt
  (1 bis 5 – auch nur eine oder alle fünf sind erlaubt; correct_indices = alle richtigen, 0–4). Die Frage verrät
  NIE, wie viele Optionen richtig sind (kein „Welche zwei …“, „Welche Aussage …“ im Singular, „Wählen Sie drei“).
- Die Optionen werden danach zufällig gemischt: nirgends (Frage, Optionen, Tipps, option_notes, explanation)
  Buchstaben oder Positionen von Optionen nennen („A“, „Antwort b“, „die erste Option“, „A und C“).
- "zahl": Kopfrechnen – die Antwort ist EINE Zahl mit eindeutigem, glattem Ergebnis (number_answer, z. B. "120"
  oder "0,25"); options leer. Kein Toleranzbereich, keine Einheit in number_answer.
- "freitext": Erklärfrage, die man in Worten beantwortet (NIE Formeln oder Rechnungen tippen lassen).
  sample_answer = vollständige Musterlösung; key_points = 2–5 Bewertungspunkte.
Die Studentin kann keine Formeln und keine Mathematik tippen: Rechnen gibt es nur als Auswahl zum Rechenweg
(„Welcher Ansatz/Schritt ist richtig?“) oder als Kopfrechnen mit glattem Ergebnis – die RECHEN-Regel der Zeile
bestimmt den Aufwand. calc: "keins", "rechenweg", "kopf", "notizblatt" oder "taschenrechner" (was die Frage braucht).

Inhalt:
- NUR Stoff aus dem Kerninhalt und den Folien des jeweiligen Minithemas – nichts erfinden.
- Klausurnah im Stil des KLAUSURSTIL-PROFILS (Formulierungen, Operatoren, Distraktoren), aber eigene Fälle/Zahlen.
- Wissensfragen UND kleine Anwendungsaufgaben (je nach Art des Minithemas).
- Beispiele aus der Vorlesung nie auswendig abfragen (außer der Hinweis der Nutzerin verlangt es) – höchstens als
  Vorlage für eine eigene Anwendung.
- Hinweise der Nutzerin zur Vorlesung beachten: [STREICHEN] nie abfragen, [WICHTIG] gründlich, [SONSTIGER HINWEIS]
  hat Vorrang.
- „Lief schlecht“ aus den Übungen: genau diese Schwäche gezielt prüfen.

Zu jeder Frage:
- hints: genau 3 Tipps in steigender Stärke, die die Lösung NICHT verraten: (1) Denkanstoß/Rückfrage, (2) passendes
  Konzept bzw. Bedeutung der Zeichen/Begriffe, (3) konkreter nächster Schritt.
- Antwortoptionen (sc/mc): Die richtige(n) Option(en) dürfen NICHT an Länge, Detailgrad oder Formulierung erkennbar
  sein. Alle Optionen etwa gleich lang (±20 %), gleich ausführlich, gleich präzise und im gleichen Satzbau; falsche
  Optionen plausibel und fachlich genauso sorgfältig formuliert. Signalwörter („immer“, „nie“, „ausschließlich“,
  „stets“) nicht nur in falschen Optionen; einschränkende Zusätze („in der Regel“, „unter bestimmten Voraussetzungen“)
  nicht nur bei richtigen.
- option_notes (sc/mc): für JEDE Option in derselben Reihenfolge 1–2 kurze Sätze, beginnend mit „Richtig:“ oder
  „Falsch:“, dann WARUM (bei falschen den konkreten Denkfehler benennen). Sonst leer.
- explanation: gut lesbar in 2–4 kurzen Absätzen (Leerzeile dazwischen) oder Stichpunkten: (1) die Kernaussage,
  (2) Begründung bzw. Rechenweg Schritt für Schritt in Worten, (3) typische Falle. Keine Textwand.
- Formeln in LaTeX mit $...$.
"""

QUESTIONS_USER = """KLAUSURFORMAT: {exam_format}
RECHEN-REGEL: {calc}

<hinweise_der_nutzerin>
{hints}
</hinweise_der_nutzerin>

<auftraege>
{requests}
</auftraege>

<folien>
{material}
</folien>"""

QUESTIONS_SCHEMA = ai._obj({"questions": {"type": "array", "items": ai._obj({
    "req": ai._INT, "type": {"type": "string", "enum": ["sc", "mc", "zahl", "freitext"]}, "question": ai._STR,
    "options": {"type": "array", "items": ai._STR}, "correct_indices": {"type": "array", "items": ai._INT},
    "option_notes": {"type": "array", "items": ai._STR}, "hints": {"type": "array", "items": ai._STR},
    "explanation": ai._STR, "sample_answer": ai._STR, "key_points": {"type": "array", "items": ai._STR},
    "number_answer": ai._STR, "calc": {"type": "string", "enum": list(CALC_RANK)},
    "option_mts": {"type": "array", "items": ai._INT}, "also_tests": {"type": "array", "items": ai._INT}})}})

MULTI_RULE = """
Mehrere Minithemen in einer Frage (nur wenn eine Zeile „Darf mitprüfen“ enthält):
- Hauptminithema = M0 (das Minithema der Zeile). Die anderen sind M1, M2 … in der genannten Reihenfolge.
- Nur dann mitprüfen, wenn es fachlich natürlich ist (so wie es die Klausur auch tut); sonst nur M0.
- mc: option_mts = für JEDE der 5 Aussagen in derselben Reihenfolge die Nummer des Minithemas (0 = M0, 1 = M1 …),
  das die Aussage prüft. Mindestens zwei Aussagen zu M0.
- sc: also_tests = Nummern der mitgeprüften Minithemen (ohne 0), sonst leer; option_mts leer.
- Ohne „Darf mitprüfen“: option_mts und also_tests leer."""


def _lecture_hints(data: dict, lec_ids: list[str], lec_names: dict[str, str]) -> str:
    parts = []
    for lid in lec_ids:
        notes = lecture_notes(data, lid)
        lines = [f"[{label}] {notes[field].strip()}" for field, label in
                 (("emphasized", "WICHTIG"), ("skip", "STREICHEN"), ("card_hint", "SONSTIGER HINWEIS"))
                 if (notes.get(field) or "").strip()]
        if lines:
            parts.append(f"{lec_names.get(lid, lid)}:\n" + "\n".join(lines))
    return "\n\n".join(parts) or "keine"


def _material(data: dict, mts: list[dict]) -> str:
    wanted: dict[str, set[int]] = {}
    for mt in mts:
        for src in mt.get("slides", []):
            wanted.setdefault(src["doc_id"], set()).update(src.get("pages", []))
    blocks, used = [], 0
    for doc_id, pages in wanted.items():
        doc = next((d for d in data["documents"] if d["id"] == doc_id), None)
        if not doc:
            continue
        texts = get_document_pages(doc)
        body = "\n\n".join(f"--- {doc['filename']} Seite {p} ---\n{texts[p - 1]}" for p in sorted(pages)
                           if 1 <= p <= len(texts))
        if used + len(body) > MATERIAL_CHARS:
            body = body[:max(0, MATERIAL_CHARS - used)]
        used += len(body)
        if body:
            blocks.append(body)
    return "\n\n".join(blocks) or "(keine Folien – nur Kerninhalt verwenden)"


# ---------------------------------------------------------------------------
# Verrät die Form die richtige Antwort? (ohne KI, nur Länge und Signalwörter)
# ---------------------------------------------------------------------------

ABSOLUTE = re.compile(r"\b(immer|nie|niemals|ausschließlich|stets|keinesfalls|grundsätzlich)\b", re.I)


def option_issues(q: dict) -> list[str]:
    """Hinweise, woran man die richtige(n) Option(en) ohne Fachwissen erkennen könnte (leer = unauffällig)."""
    opts = q.get("options") or []
    if q.get("type") not in ("sc", "mc") or len(opts) < 2:
        return []
    right = [i for i in set(q.get("correct_indices") or []) if 0 <= i < len(opts)]
    wrong = [i for i in range(len(opts)) if i not in right]
    if not right or not wrong:
        return []
    length = [len(o.strip()) for o in opts]
    r_len, w_len = [length[i] for i in right], [length[i] for i in wrong]
    issues = []
    if q["type"] == "sc":
        if r_len[0] > 1.3 * max(w_len) and r_len[0] - max(w_len) >= 15:
            issues.append("Richtige Antwort deutlich am längsten")
    else:
        avg_r, avg_w = sum(r_len) / len(r_len), sum(w_len) / len(w_len)
        if (avg_r > 1.35 * avg_w and avg_r - avg_w >= 15) or min(r_len) - max(w_len) >= 10:
            issues.append("Richtige Antworten deutlich länger als die falschen")
    abs_wrong = sum(1 for i in wrong if ABSOLUTE.search(opts[i]))
    if abs_wrong >= 2 and not any(ABSOLUTE.search(opts[i]) for i in right):
        issues.append("Signalwörter (z. B. „immer“, „nie“) nur in falschen Antworten")
    return issues


def _valid(q: dict, want: str) -> bool:
    if q["type"] != want or not q["question"].strip():
        return False
    if want == "sc":
        return len(q["options"]) == 4 and len(set(q["correct_indices"])) == 1 and 0 <= q["correct_indices"][0] < 4
    if want == "mc":
        return len(q["options"]) == 5 and bool(q["correct_indices"]) and all(0 <= i < 5 for i in q["correct_indices"])
    if want == "zahl":
        return parse_number(q["number_answer"]) is not None
    return bool(q["sample_answer"].strip())


def _multi_ok(q: dict, r: dict) -> bool:
    """Mit „Darf mitprüfen“: bei Multiple Choice muss jede Aussage ihr Minithema nennen (sonst neu erzeugen)."""
    extra = r.get("extra") or []
    if not extra or q["type"] != "mc":
        return True
    marks = q.get("option_mts") or []
    return len(marks) == len(q["options"]) and all(0 <= k <= len(extra) for k in marks) and marks.count(0) >= 2


def _store_mts(stored: dict, q: dict, r: dict) -> None:
    """Neues Fragenformat (Teil 2): minitopic_ids, main_mt und bei Multiple Choice option_mts (je Aussage)."""
    extra = r.get("extra") or []
    ids = [r["mt"]["id"]] + [x["id"] for x in extra]
    stored["main_mt"] = r["mt"]["id"]
    if stored["type"] == "mc" and extra:
        marks = [ids[k] for k in q.get("option_mts_shuffled", q.get("option_mts") or [])]
        stored["option_mts"] = marks
        stored["minitopic_ids"] = [i for i in ids if i in marks]
    elif stored["type"] == "sc" and extra:
        stored["minitopic_ids"] = [ids[0]] + [ids[k] for k in dict.fromkeys(q.get("also_tests") or [])
                                              if 1 <= k <= len(extra)]
    else:
        stored["minitopic_ids"] = [ids[0]]


def question_mts(q: dict) -> list[str]:
    """Alle Minithemen einer Frage (alte Fragen: nur ihr eines)."""
    return list(q.get("minitopic_ids") or [q["minitopic_id"]])


def scored_mts(q: dict, picked, correct) -> list[tuple[str, object, bool]]:
    """Wertung je Minithema: [(mt_id, richtig?, volle Punkte?)].
    Multiple Choice: richtig für ein Minithema, wenn alle seine Aussagen richtig gesetzt sind (volle Punkte je MT).
    Single Choice: Hauptminithema volle Punkte, mitgeprüfte Minithemen halbe."""
    ids = question_mts(q)
    main = q.get("main_mt") or q["minitopic_id"]
    if len(ids) <= 1 or correct not in (True, False):
        return [(main, correct, True)]
    if q["type"] == "mc" and q.get("option_mts"):
        chosen, right = set(picked or []), set(q.get("correct_indices") or [])
        out = []
        for mt_id in ids:
            idx = [k for k, m in enumerate(q["option_mts"]) if m == mt_id]
            if idx:
                out.append((mt_id, all((k in chosen) == (k in right) for k in idx), True))
        return out or [(main, correct, True)]
    return [(main, correct, True)] + [(m, correct, False) for m in ids if m != main]


def shuffle_options(q: dict) -> None:
    """Optionen (mit option_notes) zufällig mischen – so steht die richtige Single-Choice-Antwort auf jeder der 4
    Positionen mit 25 % (die KI setzt sie sonst gehäuft auf A)."""
    if q.get("type") not in ("sc", "mc") or not q.get("options"):
        return
    n = len(q["options"])
    perm = list(range(n))
    random.shuffle(perm)  # neue Position k zeigt die alte Option perm[k]
    notes = q.get("option_notes") or []
    q["options"] = [q["options"][j] for j in perm]
    if len(notes) == n:
        q["option_notes"] = [notes[j] for j in perm]
    new_pos = {old: k for k, old in enumerate(perm)}
    q["correct_indices"] = sorted({new_pos[i] for i in q.get("correct_indices", []) if i in new_pos})
    marks = q.get("option_mts") or []
    if len(marks) == n:
        q["option_mts_shuffled"] = [marks[j] for j in perm]


def generate(cfg: dict, module_id: str, requests: list[dict], settings: dict, lec_names: dict[str, str]) -> list[dict]:
    """requests = [{"mt": Minithema, "type": Fragetyp}] → neue, gespeicherte Fragen (gleiche Reihenfolge; None,
    wenn für einen Auftrag nichts Brauchbares kam). Wirft ai.AIError."""
    if not requests:
        return []
    module = get_module(cfg, module_id)
    data = load_module(module_id)
    style = style_profile(cfg, module_id, data) or "(keine Altklausuren – Stil deutscher Uni-Klausuren, 1. Semester)"
    lines = []
    for r in requests:  # Multiple Choice: Zahl der richtigen gleich verteilt 1–5
        if r["type"] == "mc" and not r.get("n_correct"):
            r["n_correct"] = random.randint(1, 5)
    for i, r in enumerate(requests, start=1):
        mt = r["mt"]
        from utils.mastery import weak_notes

        flags = weak_notes(data, mt)
        from utils.sessions import feedback_notes

        notes = feedback_notes(data, mt["id"])
        from utils.mastery import exercise_hits

        tasks = [t for h in exercise_hits(data, mt) for t in h.get("tasks", [])][:4]
        extra = r.get("extra") or []
        lines.append(f"[{i}] type={r['type']}" + (f" · richtige={r['n_correct']}" if r.get("n_correct") else "")
                     + f" · Minithema: {mt['title']} (Thema: {mt['topic']}; "
                     f"{lec_names.get(mt['lecture_id'], '')}) · Art: {mt.get('kind', 'wissen')}\n"
                     f"    Kerninhalt: {mt.get('summary', '')}"
                     + (f"\n    Hat gehakt (Nacharbeit/Übung – gezielt abfragen): {' | '.join(flags)}" if flags else "")
                     + (f"\n    Feedback der Studentin zu früheren Fragen (beachten!): {' | '.join(notes)}"
                        if notes else "")
                     + (f"\n    Kam im Übungsblatt dran (klausurrelevant – im Stil dieser Aufgaben fragen): "
                        f"{' | '.join(tasks)}" if tasks else "")
                     + ("\n    Darf mitprüfen: " + " · ".join(
                         f"M{k} {x['title']} ({x.get('summary', '')[:160]})" for k, x in enumerate(extra, start=1))
                        if extra else ""))
    lec_ids = sorted({r["mt"]["lecture_id"] for r in requests})
    prompt = QUESTIONS_USER.format(exam_format=exam_format(module)["label"], calc=calc_rule(settings),
                                   hints=_lecture_hints(data, lec_ids, lec_names), requests="\n".join(lines),
                                   material=_material(data, [r["mt"] for r in requests]
                                                     + [x for r in requests for x in r.get("extra") or []]))
    # Regeln + Stilprofil im Systemprompt: bleibt je Modul gleich und wird deshalb gecacht
    system = QUESTIONS_SYSTEM + MULTI_RULE + f"\n\n<klausurstil_profil>\n{style}\n</klausurstil_profil>"
    try:
        profile = exam_profile(cfg, module_id, data)
    except ai.AIError:
        profile = (data.get("exam_profile") or {}).get("text", "")
    if profile:
        system += PROFILE_RULE + f"\n<klausurprofil>\n{profile}\n</klausurprofil>"
    result = ai.complete_json(prompt, QUESTIONS_SCHEMA, system=system, max_tokens=48000, task="questions")
    by_req: dict[int, dict] = {}
    for q in result.get("questions", []):
        if 1 <= q["req"] <= len(requests) and q["req"] not in by_req and _valid(q, requests[q["req"] - 1]["type"]) \
                and _multi_ok(q, requests[q["req"] - 1]):
            by_req[q["req"]] = q
    out = []
    for i, r in enumerate(requests, start=1):
        q = by_req.get(i)
        issues = option_issues(q) if q else []
        if not q or (issues and not r.get("lenient")):  # Form verrät die Antwort → neu erzeugen lassen
            out.append(None)
            continue
        shuffle_options(q)
        stored = {"id": new_id(), "minitopic_id": r["mt"]["id"], "lecture_id": r["mt"]["lecture_id"],
                  "type": q["type"], "question": q["question"].strip(), "options": q["options"],
                  "correct_indices": sorted(set(q["correct_indices"])) if q["type"] in ("sc", "mc") else [],
                  "option_notes": q["option_notes"], "hints": [h for h in q["hints"] if h.strip()][:3],
                  "explanation": q["explanation"].strip(), "sample_answer": q["sample_answer"].strip(),
                  "key_points": q["key_points"], "number_answer": q["number_answer"].strip(),
                  "calc": q["calc"], "slides": r["mt"].get("slides", []), "created_at": now_iso(), "used_in": []}
        _store_mts(stored, q, r)
        if issues:
            stored["option_flag"] = issues  # trotz zweitem Versuch auffällig → in „Fragen prüfen“ zum Überarbeiten
        data.setdefault("questions", []).append(stored)
        out.append(stored)
    save_module(module_id)
    return out


def cost_estimate(n_new: int) -> float:
    return ai.estimate_cost("questions", 6000 + 2500 * n_new, 700 * n_new) if n_new else 0.0


# ---------------------------------------------------------------------------
# Auswerten
# ---------------------------------------------------------------------------

def parse_number(text: str) -> Decimal | None:
    t = (text or "").strip().replace(" ", "").replace("€", "").replace("%", "").replace("−", "-")
    if not t:
        return None
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".")
    elif "," in t:
        t = t.replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def check_choice(q: dict, picked: list[int]) -> bool:
    return sorted(set(picked)) == sorted(q.get("correct_indices", []))


def check_number(q: dict, answer: str) -> bool:
    given, right = parse_number(answer), parse_number(q.get("number_answer", ""))
    return given is not None and right is not None and given == right


def grade_text(q: dict, answer: str, weak: str = "") -> tuple[object, dict]:
    """Freitext mit Haiku gegen die gespeicherte Musterlösung bewerten → (True/"partial"/False, Korrektur)."""
    from views.module_tabs import exams

    points = max(2, len(q.get("key_points") or []) * 2)
    sample = q.get("sample_answer", "") + ("\nBewertungspunkte: " + "; ".join(q["key_points"])
                                           if q.get("key_points") else "")
    grading = exams.grade_answer({"question": q["question"], "sample_answer": sample, "points": points,
                                  "operator": ""}, answer, weak, task="check")
    ratio = grading["score"] / max(1, grading["max_score"])
    return (True if ratio >= 0.85 else "partial" if ratio >= 0.4 else False), grading
