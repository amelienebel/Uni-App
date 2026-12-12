"""Vorhandene Fragen prüfen: Verrät die Form der Antwortoptionen die richtige Lösung?

Ablauf (nichts wird ohne Klick geändert):
1. `flagged` findet auffällige Fragen ohne KI (`question_bank.option_issues`, Markierung `option_flag`).
2. `propose` lässt nur die Optionen (und ihre Begründungen) umformulieren – gleiche Anzahl, Reihenfolge und
   richtige Positionen – und legt die Vorschläge in data["question_reviews"] ab.
3. `accept` übernimmt einen Vorschlag; die alte Fassung bleibt in q["options_before"] erhalten. `discard` verwirft ihn.
"""

from __future__ import annotations

from utils import ai
from utils import question_bank as qb
from utils.storage import load_module, now_iso, save_module

BATCH = 8

SYSTEM = ai.BASE_SYSTEM + """

Du überarbeitest Antwortoptionen von Single-/Multiple-Choice-Fragen einer BWL-Klausurvorbereitung (1. Semester).
Ziel: Man darf die richtige(n) Option(en) NICHT an Länge, Detailgrad oder Formulierung erkennen.
Regeln:
- Gleiche Anzahl Optionen, gleiche Reihenfolge; jede Option bleibt fachlich so richtig bzw. falsch wie vorher.
- Frage und Inhalt der richtigen Aussage nicht verändern, nur Formulierung und Länge angleichen.
- Alle Optionen etwa gleich lang (±20 %), gleich ausführlich, gleicher Satzbau, gleiche Präzision.
- Falsche Optionen plausibel und sorgfältig formuliert (typische Fehlvorstellungen), nicht offensichtlich absurd.
- Signalwörter („immer“, „nie“, „ausschließlich“) nicht nur in falschen Optionen; einschränkende Zusätze nicht nur
  in richtigen.
- Keine Buchstaben- oder Positionsverweise („A und B“, „alle oben genannten“).
- option_notes: für jede Option in derselben Reihenfolge, beginnt mit „Richtig:“ oder „Falsch:“ + kurze Begründung."""

PROMPT = """Überarbeite die Antwortoptionen dieser Fragen.

{items}

Gib für jede Frage (Nummer in eckigen Klammern) die neuen options und option_notes zurück."""

SCHEMA = ai._obj({"items": {"type": "array", "items": ai._obj({
    "nr": ai._INT, "options": {"type": "array", "items": ai._STR},
    "option_notes": {"type": "array", "items": ai._STR}})}})


def issues(q: dict) -> list[str]:
    return qb.option_issues(q) or list(q.get("option_flag") or [])


def flagged(data: dict) -> list[dict]:
    """Auffällige, noch genutzte Auswahlfragen (ohne KI)."""
    return [q for q in data.get("questions", []) if q.get("type") in ("sc", "mc") and not q.get("retired")
            and issues(q)]


def reviews(data: dict) -> dict:
    return data.setdefault("question_reviews", {})


def pending(data: dict) -> dict[str, dict]:
    return {qid: r for qid, r in (data.get("question_reviews") or {}).items() if r.get("status") == "proposed"}


def _block(nr: int, q: dict) -> str:
    right = set(q.get("correct_indices") or [])
    opts = "\n".join(f"  ({'richtig' if i in right else 'falsch'}) {o}" for i, o in enumerate(q["options"]))
    return f"[{nr}] {q['question']}\n{opts}"


def propose(module_id: str, qids: list[str], progress=None) -> int:
    """Vorschläge für die genannten Fragen (Pakete à 8, jedes Paket sofort gespeichert). Wirft ai.AIError."""
    data = load_module(module_id)
    by_id = {q["id"]: q for q in data.get("questions", [])}
    todo = [by_id[i] for i in qids if i in by_id]
    made = 0
    for start in range(0, len(todo), BATCH):
        batch = todo[start:start + BATCH]
        text = "\n\n".join(_block(n, q) for n, q in enumerate(batch, start=1))
        result = ai.complete_json(PROMPT.format(items=text), SCHEMA, system=SYSTEM, max_tokens=12000,
                                  task="questions")
        data = load_module(module_id)
        store = reviews(data)
        for item in result.get("items", []):
            if not 1 <= item["nr"] <= len(batch):
                continue
            q = batch[item["nr"] - 1]
            opts = [o.strip() for o in item["options"]]
            if len(opts) != len(q["options"]) or not all(opts):
                continue
            notes = item["option_notes"] if len(item["option_notes"]) == len(opts) else q.get("option_notes", [])
            trial = {**q, "options": opts}
            store[q["id"]] = {"options": opts, "option_notes": notes, "status": "proposed", "at": now_iso(),
                              "remaining": qb.option_issues(trial)}
            made += 1
        save_module(module_id)
        if progress:
            progress(min(start + BATCH, len(todo)) / len(todo))
    return made


def accept(module_id: str, qid: str) -> bool:
    data = load_module(module_id)
    r = (data.get("question_reviews") or {}).get(qid)
    q = next((x for x in data.get("questions", []) if x["id"] == qid), None)
    if not r or r.get("status") != "proposed" or not q or len(r["options"]) != len(q["options"]):
        return False
    q.setdefault("options_before", []).append({"options": q["options"], "option_notes": q.get("option_notes", []),
                                               "at": now_iso()})
    q["options"], q["option_notes"] = r["options"], r["option_notes"]
    q.pop("option_flag", None)
    r["status"] = "accepted"
    r["decided_at"] = now_iso()
    save_module(module_id)
    return True


def discard(module_id: str, qid: str) -> None:
    data = load_module(module_id)
    r = (data.get("question_reviews") or {}).get(qid)
    if r and r.get("status") == "proposed":
        r["status"] = "discarded"
        r["decided_at"] = now_iso()
        save_module(module_id)
