"""Fokus je Minithema: wie stark es im Quiz drankommt (Altklausur > Aufgabenblatt > Vorlesung, „raus“ = gar nicht).

Etappe 5 ergänzt den Analyse-Text je Modul und den KI-Vorschlag; von der Nutzerin gesetzte Stufen (by = "user")
werden nie überschrieben. Ohne gesetzte Stufe: „Aufgabenblatt“, wenn das Minithema in einem Übungsblatt vorkam,
sonst „Vorlesung“.
"""

from __future__ import annotations

from utils import mastery

LEVELS = {"altklausur": "Altklausur", "blatt": "Aufgabenblatt", "vorlesung": "Vorlesung", "raus": "Raus"}
WEIGHTS = {"altklausur": 3.0, "blatt": 2.0, "vorlesung": 1.0, "raus": 0.0}


def level(data: dict, mt: dict) -> str:
    own = (data.get("focus") or {}).get(mt["id"]) or {}
    if own.get("level") in LEVELS:
        return own["level"]
    return "blatt" if mastery.in_exercise(data, mt) else "vorlesung"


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
