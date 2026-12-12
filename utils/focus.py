"""Fokus je Minithema: wie stark es im Quiz drankommt (Altklausur > Aufgabenblatt > Vorlesung, „raus“ = gar nicht).

- Analyse-Text je Modul (`data["focus_analysis"] = {text, hash, updated_at}`): von der Nutzerin extern erstellt
  (Altklausuren, Aufgabenblätter, Vorlesung) und frei ergänzt.
- KI-Vorschlag (eine Haiku-Anfrage je Modul, nur Analyse + Minithemen-Titel/Kurzinhalt, keine PDFs): nur nötig, wenn
  sich die Analyse geändert hat oder neue Minithemen dazugekommen sind (`needs_suggestion`).
- `data["focus"][mt_id] = {level, by: "ai"|"user", ai_level, at}`: von der Nutzerin gesetzte Stufen (by = "user")
  werden nie überschrieben; „Von dir“ abwählen stellt den KI-Vorschlag wieder her.
- Ohne Eintrag: „Aufgabenblatt“, wenn das Minithema in einem Übungsblatt vorkam, sonst „Vorlesung“. Ein KI-Vorschlag
  „Vorlesung“ wird zu „Aufgabenblatt“ angehoben, wenn das Minithema im Blatt dran kam.
"""

from __future__ import annotations

import hashlib

from utils import ai, mastery, topics
from utils.storage import load_module, now_iso, save_module

LEVELS = {"altklausur": "Altklausur", "blatt": "Aufgabenblatt", "vorlesung": "Vorlesung", "raus": "Raus"}
WEIGHTS = {"altklausur": 3.0, "blatt": 2.0, "vorlesung": 1.0, "raus": 0.0}
AI_LEVELS = ("altklausur", "blatt", "vorlesung")  # „raus“ setzt nur die Nutzerin


def entry(data: dict, mt_id: str) -> dict:
    return (data.get("focus") or {}).get(mt_id) or {}


def level(data: dict, mt: dict) -> str:
    own = entry(data, mt["id"])
    lv = own.get("level")
    if lv in LEVELS:
        if own.get("by") != "user" and lv == "vorlesung" and mastery.in_exercise(data, mt):
            return "blatt"
        return lv
    return "blatt" if mastery.in_exercise(data, mt) else "vorlesung"


def by_user(data: dict, mt_id: str) -> bool:
    return entry(data, mt_id).get("by") == "user"


def weight(data: dict, mt: dict) -> float:
    lv = level(data, mt)
    w = WEIGHTS[lv]
    if not w:
        return 0.0
    if mt.get("importance") == "hoch":
        w += 0.5
    elif mt.get("importance") == "niedrig":
        w -= 0.3
    if lv != "blatt" and mastery.in_exercise(data, mt):  # kam im Blatt dran → etwas mehr
        w += 0.3
    return round(w, 2)


# ---------------------------------------------------------------------------
# Analyse und Klicks der Nutzerin
# ---------------------------------------------------------------------------

def analysis(data: dict) -> dict:
    return data.get("focus_analysis") or {"text": ""}


def _hash(text: str) -> str:
    return hashlib.sha256(text.strip().encode()).hexdigest()[:16]


def save_analysis(module_id: str, text: str) -> None:
    data = load_module(module_id)
    data["focus_analysis"] = {"text": text, "hash": _hash(text), "updated_at": now_iso()}
    save_module(module_id)


def set_level(module_id: str, mt_id: str, lv: str) -> None:
    """Klick der Nutzerin: Stufe festlegen (wird nie von einem KI-Vorschlag überschrieben)."""
    data = load_module(module_id)
    e = data.setdefault("focus", {}).setdefault(mt_id, {})
    e.update({"level": lv, "by": "user", "at": now_iso()})
    save_module(module_id)


def reset_level(module_id: str, mt_id: str) -> None:
    """„Von dir“ abwählen: zurück zum KI-Vorschlag (bzw. zur Voreinstellung)."""
    data = load_module(module_id)
    e = (data.get("focus") or {}).get(mt_id)
    if e is None:
        return
    if e.get("ai_level"):
        e.update({"level": e["ai_level"], "by": "ai", "at": now_iso()})
    else:
        data["focus"].pop(mt_id)
    save_module(module_id)


def needs_suggestion(data: dict) -> bool:
    text = analysis(data).get("text", "").strip()
    if not text:
        return False
    done = data.get("focus_ai") or {}
    if done.get("hash") != _hash(text):
        return True
    known = set(done.get("mt_ids", []))
    return any(m["id"] not in known for m in topics.minitopics(data))


SYSTEM = ai.BASE_SYSTEM + """

Du ordnest Minithemen eines Uni-Moduls (BWL, 1. Semester) nach ihrer Klausurrelevanz ein – ausschließlich anhand der
ANALYSE der Studentin (ihre Auswertung von Altklausuren, Aufgabenblättern und Vorlesung).
Stufen:
- "altklausur": Die Analyse sagt, dass dieser Stoff (oder genau diese Art Aufgabe) in Altklausuren vorkam.
- "blatt": laut Analyse in Aufgabenblättern/Übungen geübt, aber nicht als Altklausur-Stoff genannt.
- "vorlesung": nur in der Vorlesung bzw. in der Analyse nicht erwähnt.
Ordne JEDES Minithema genau einer Stufe zu. Passt ein Minithema inhaltlich zu einem genannten Thema (auch bei anderer
Formulierung), gilt die Stufe dieses Themas. Im Zweifel die niedrigere Stufe."""

PROMPT = """<analyse>
{analysis}
</analyse>

<minithemen>
{minitopics}
</minithemen>

Gib für jedes Minithema (Nummer in eckigen Klammern) die Stufe an."""

SCHEMA = ai._obj({"items": {"type": "array", "items": ai._obj({
    "mt": ai._INT, "level": {"type": "string", "enum": list(AI_LEVELS)}})}})


def suggest(module_id: str, lec_names: dict[str, str] | None = None) -> int:
    """KI-Vorschlag für alle Minithemen des Moduls (eine Anfrage). Gibt die Zahl geänderter Stufen zurück;
    von der Nutzerin gesetzte Stufen bleiben. Wirft ai.AIError."""
    data = load_module(module_id)
    text = analysis(data).get("text", "").strip()
    mts = topics.minitopics(data)
    if not text or not mts:
        return 0
    names = lec_names or {}
    lines = [f"[{i}] {names.get(m['lecture_id'], '')} · {m['topic']} › {m['title']}: {(m.get('summary') or '')[:160]}"
             for i, m in enumerate(mts, start=1)]
    result = ai.complete_json(PROMPT.format(analysis=text, minitopics="\n".join(lines)), SCHEMA, system=SYSTEM,
                              max_tokens=16000, task="check")
    data = load_module(module_id)
    focus = data.setdefault("focus", {})
    changed = 0
    for item in result.get("items", []):
        if not 1 <= item["mt"] <= len(mts):
            continue
        mt_id = mts[item["mt"] - 1]["id"]
        e = focus.setdefault(mt_id, {})
        e["ai_level"] = item["level"]
        if e.get("by") != "user" and e.get("level") != item["level"]:
            e.update({"level": item["level"], "by": "ai", "at": now_iso()})
            changed += 1
    data["focus_ai"] = {"hash": _hash(text), "mt_ids": [m["id"] for m in mts], "at": now_iso()}
    save_module(module_id)
    return changed


def counts(data: dict, mts: list[dict]) -> dict[str, int]:
    out = {lv: 0 for lv in LEVELS}
    for m in mts:
        out[level(data, m)] += 1
    return out
