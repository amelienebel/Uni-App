"""Teil 2, Etappe 3 (3.7): zu große Minithemen teilen.

Vorschlag ohne KI: mehr als `MAX_SLIDES` Folien oder mehrere Zeilen/Teilthemen aus der Analyse. Jede Teilung bestätigt
die Nutzerin einzeln. Teile heißen „12a“, „12b“ …, stehen direkt hinter dem Original, übernehmen Punkte und Verlauf
(Kopie des Wissensstands und der Priorität). Das Original wird ausgeblendet (nicht gelöscht, `split_into`), seine
Fragen bleiben bei ihm; es gilt als sicher, wenn alle Teile sicher sind (`points.status`). Vorher ein Backup."""

from __future__ import annotations

import copy
import string
from datetime import datetime

from utils import topics
from utils.storage import load_module, new_id, now_iso, save_module

MAX_SLIDES = 8


def norm_slides(mt: dict) -> list[dict]:
    """Folien als [{doc_id, pages}] (ältere Einträge: bloße Seitenzahlen)."""
    out, loose = [], []
    for s in mt.get("slides") or []:
        if isinstance(s, dict):
            out.append({"doc_id": s.get("doc_id"), "pages": list(s.get("pages") or [])})
        elif isinstance(s, int):
            loose.append(s)
    if loose:
        out.append({"doc_id": None, "pages": loose})
    return out


def slide_count(mt: dict) -> int:
    return sum(len(s["pages"]) for s in norm_slides(mt))


def themes(data: dict, mt: dict) -> list[str]:
    return list(((data.get("priority") or {}).get(mt["id"]) or {}).get("themes") or [])


def reasons(data: dict, mt: dict) -> list[str]:
    out = []
    n = slide_count(mt)
    if n > MAX_SLIDES:
        out.append(f"{n} Folien")
    if len(themes(data, mt)) >= 2:
        out.append(f"{len(themes(data, mt))} Zeilen in der Analyse")
    return out


def candidates(data: dict) -> list[tuple[dict, list[str]]]:
    return [(mt, r) for mt in topics.minitopics(data) if not mt.get("split_from") and (r := reasons(data, mt))]


def default_parts(data: dict, mt: dict, n: int | None = None) -> list[dict]:
    """Vorschlag: je Analyse-Zeile ein Teil, sonst Folien gleichmäßig auf n (Voreinstellung 2) Teile verteilt.
    Teil = {title, slides: [{doc_id, pages}]}."""
    names = themes(data, mt)
    n = n or (len(names) if 2 <= len(names) <= 6 else 2)
    pages = [(s["doc_id"], p) for s in norm_slides(mt) for p in s["pages"]]
    size = max(1, -(-len(pages) // n)) if pages else 0
    parts = []
    for i in range(n):
        chunk = pages[i * size:(i + 1) * size] if size else []
        slides: dict = {}
        for doc_id, p in chunk:
            slides.setdefault(doc_id, []).append(p)
        title = names[i] if len(names) == n else f"{mt['title']} ({i + 1})"
        parts.append({"title": title, "slides": [{"doc_id": d, "pages": ps} for d, ps in slides.items()]})
    return parts


def apply_split(module_id: str, mt_id: str, parts: list[dict]) -> list[dict]:
    """Minithema in Teile zerlegen. Gibt die neuen Minithemen zurück."""
    from utils import migration

    if len(parts) < 2:
        raise ValueError("Mindestens zwei Teile.")
    migration.make_backup(f"vor-teilen-{module_id}_{datetime.now():%Y-%m-%d_%H%M%S}",
                          reason="Backup vor dem Teilen eines Minithemas (Teil 2)")
    data = load_module(module_id)
    for entry in (data.get("topics") or {}).values():
        for topic in entry.get("topics", []):
            mts = topic.get("minitopics", [])
            idx = next((i for i, m in enumerate(mts) if m["id"] == mt_id), None)
            if idx is None:
                continue
            orig = mts[idx]
            used = {str(m.get("nr")) for t in entry.get("topics", []) for m in t.get("minitopics", [])}
            letters = [c for c in string.ascii_lowercase if f"{orig.get('nr')}{c}" not in used]
            new = []
            for part, letter in zip(parts, letters):
                mt = {k: copy.deepcopy(v) for k, v in orig.items()
                      if k not in ("id", "nr", "title", "slides", "excluded", "split_into")}
                mt.update({"id": new_id(), "nr": f"{orig.get('nr')}{letter}", "title": part["title"].strip(),
                           "slides": part.get("slides") or copy.deepcopy(orig.get("slides", [])),
                           "split_from": orig["id"], "created_at": now_iso()})
                new.append(mt)
            mts[idx + 1:idx + 1] = new
            orig.update({"excluded": True, "split_into": [m["id"] for m in new], "split_at": now_iso()})
            mastery = (data.get("mastery") or {}).get(orig["id"])
            prio = (data.get("priority") or {}).get(orig["id"])
            focus = (data.get("focus") or {}).get(orig["id"])
            for m in new:
                if mastery:
                    data["mastery"][m["id"]] = copy.deepcopy(mastery)
                if prio:
                    data["priority"][m["id"]] = {**copy.deepcopy(prio), "themes": []}
                if focus:
                    data["focus"][m["id"]] = copy.deepcopy(focus)
            data.setdefault("splits", []).append({"at": now_iso(), "from": orig["id"], "into": [m["id"] for m in new]})
            save_module(module_id)
            return new
    raise KeyError(mt_id)


def parts_of(data: dict, mt: dict) -> list[dict]:
    ids = set(mt.get("split_into") or [])
    return [m for m in topics.minitopics(data, include_excluded=True) if m["id"] in ids]
