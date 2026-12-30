"""Blattnummer je Übung: eigenes Feld, damit der CSV-Import die Übung auch findet, wenn der Name keine Nummer enthält.

Vorgabe in config.json (exercises[].sheet_no), eigene Eingabe in data["sheet_numbers"][<Einheit>] (hat Vorrang, "" =
bewusst leer). `units.exercises` setzt daraus ex["sheet_no"]; `sheet_paste.sheet_nr` nimmt zuerst dieses Feld, sonst wie
bisher den Namen. Je Modul gibt es jede Nummer nur einmal; geteilte Blätter („Blatt 2 … (A1–A4)“) laufen über den Namen."""

from __future__ import annotations

import re
from datetime import datetime

from utils import sheet_paste
from utils.storage import load_module, save_module


def _norm(nr: str) -> str:
    nr = re.sub(r"(?i)^\s*(?:übungs)?blatt\s*", "", str(nr or "")).strip()
    return nr.lstrip("0") if nr.isdigit() else nr


def number_of(data: dict, ex: dict, unit_id: str) -> str | None:
    own = (data.get("sheet_numbers") or {}).get(unit_id)
    return (ex.get("sheet_no") if own is None else own) or None


def exercises(cfg: dict, module_id: str, data: dict) -> list[dict]:
    """Übungen, die eine Blattnummer haben können (ohne Tutoriumsblätter)."""
    from utils import units
    from utils.config import get_module

    return [ex for ex in units.all_units(cfg, get_module(cfg, module_id), data)[1] if units.has_second_round(ex)]


def current(ex: dict) -> str | None:
    """Feste Nummer: eigenes Feld oder „Blatt n“ im Namen („Case 2.4“ ist keine Blattnummer)."""
    if ex.get("sheet_no"):
        return ex["sheet_no"]
    return sheet_paste.sheet_nr(ex) if re.search(r"blatt\s*\d", ex.get("title", ""), re.I) else None


def problem(cfg: dict, module_id: str, data: dict, wanted: dict[str, str]) -> str | None:
    """Warum die gewünschten Nummern {Einheit: Nummer} nicht gehen (None = alles gut)."""
    exs = {ex["id"]: ex for ex in exercises(cfg, module_id, data)}
    numbers: dict[str, str] = {}
    for uid, nr in wanted.items():
        ex = exs.get(uid)
        if ex is None:
            return "Diese Übung gibt es nicht."
        if ex.get("sheet_part"):
            return f"„{ex['title']}“ ist ein Teil eines geteilten Blatts und läuft über den Namen."
        if nr and not re.fullmatch(r"\d+[\w.\-]*", _norm(nr)):
            return "Bitte eine Zahl eingeben, zum Beispiel 10."
        if nr and _norm(nr) in numbers.values():
            return f"Blattnummer {_norm(nr)} ist doppelt."
        numbers[uid] = _norm(nr)
    for uid, nr in numbers.items():
        other = next((ex for ex in exs.values() if nr and ex["id"] not in numbers and current(ex) == nr), None)
        if other:
            return f"Blattnummer {nr} hat schon „{other['title']}“."
    return None


def save(cfg: dict, module_id: str, wanted: dict[str, str]) -> int:
    """Nummern speichern (vor der ersten Änderung im Modul mit Backup). Wirft ValueError, wenn es nicht geht."""
    from utils import migration

    data = load_module(module_id)
    if err := problem(cfg, module_id, data, wanted):
        raise ValueError(err)
    old = {ex["id"]: ex.get("sheet_no") or "" for ex in exercises(cfg, module_id, data)}
    changed = {uid: _norm(nr) for uid, nr in wanted.items() if old[uid] != _norm(nr)}
    if not changed:
        return 0
    if "sheet_numbers" not in data:
        migration.make_backup(f"vor-blattnummern-{module_id}_{datetime.now():%Y-%m-%d_%H%M%S}",
                              reason="Backup vor dem Eintragen von Blattnummern")
    data.setdefault("sheet_numbers", {}).update(changed)
    save_module(module_id)
    return len(changed)


def label(ex: dict) -> str:
    """Name und Termin, dazu die Nummer, falls schon eine da ist."""
    from utils.units import short_label

    nr = current(ex)
    return f"{ex['title']} · {short_label(ex)}" + (f" (hat schon Blatt {nr})" if nr else "")
