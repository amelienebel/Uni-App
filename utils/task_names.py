"""Namen der Übungsaufgaben: anzeigen und in Rückmeldungen lesen (ohne KI).

Der Schlüssel bleibt Modul + Blatt + Aufgabe („9“, „A1“). Beginnt die Spalte „Grund“ mit „Aufgabe 2.1:“, heißt die
Aufgabe überall „2.1“, sonst „Blatt 3, Aufgabe 1“. In Rückmeldungen zu solchen Blättern wird „Aufgabe 2.1“ über diese
Namen gelesen (früher: „A2“). Rückmeldungen, die davor eingefügt wurden, behalten die alte Lesart, bis die Nutzerin in
der Liste „bisher/richtig“ zustimmt → data["task_names_ok"] = [Kennung wie in sheet_paste]."""

from __future__ import annotations

import re
from datetime import datetime

from utils import sheet_paste
from utils.storage import load_module, save_module

_DASH = "-–‑−"
_NAME = rf"\d+[{_DASH}.]\d+(?!\d|\.\d)"
_SUB = r"(?:\s*\(?([a-z])\)?(?![a-zäöüß]))?"
_GRUND_RE = re.compile(rf"\s*Aufgabe\s+({_NAME})\s*:", re.I)
_EXPLICIT_RE = re.compile(rf"(?:aufgaben?|\baufg\.?|\bcase|\bA)[{_DASH}\s:]*({_NAME}){_SUB}", re.I)
_BARE_RE = re.compile(rf"\s*({_NAME}){_SUB}", re.I)


def _norm(name: str) -> str:
    return re.sub(rf"[{_DASH}]", "-", name)


def own_name(task: dict) -> str | None:
    """„Aufgabe 1-3: …“ in der Spalte Grund → „1-3“."""
    m = _GRUND_RE.match(task.get("grund") or "")
    return _norm(m.group(1)) if m else None


def _key(task: dict) -> str:
    from utils.second_round import norm_task

    return norm_task(task.get("aufgabe", ""))


def label_task(task: dict) -> str:
    """Anzeige einer Zeile der Aufgabentabelle."""
    blatt = re.sub(r"(?i)^\s*(?:übungs)?blatt\s*", "", task.get("blatt", "")).strip()
    return own_name(task) or f"Blatt {blatt}, Aufgabe {re.sub(r'^A(?=[0-9])', '', _key(task))}"


def _own_label(data: dict, ex: dict, key: str) -> str | None:
    names = {_key(t): n for t in sheet_paste.analysis_tasks(data, ex) if (n := own_name(t))}
    m = re.fullmatch(r"(A\d+)([a-z]?)", key)
    return names.get(key) or (names[m.group(1)] + m.group(2) if m and m.group(1) in names else None)


def label(data: dict, ex: dict, key: str) -> str:
    """Anzeige eines Aufgaben-Schlüssels („A1“) auf der Seite einer Übung."""
    if own := _own_label(data, ex, key):
        return own
    nr = sheet_paste.sheet_nr(ex)
    return f"Blatt {nr}, Aufgabe {key[1:]}" if nr and re.fullmatch(r"A\d+[a-z]?", key) else key


def labels_text(data: dict, ex: dict, keys: list[str], with_sheet: bool = True) -> str:
    """Mehrere Aufgaben kurz: „1-3, 1.1“ bzw. „Blatt 3, Aufgabe 1, 2, 5“."""
    named, plain, other = [], [], []
    for k in keys:
        if own := _own_label(data, ex, k):
            named.append(own)
        else:
            (plain if re.fullmatch(r"A\d+[a-z]?", k) else other).append(k)
    nr = sheet_paste.sheet_nr(ex)
    if plain and nr:
        head = f"Blatt {nr}, Aufgabe " if with_sheet else "Aufgabe "
        named.append(head + ", ".join(k[1:] for k in plain))
    else:
        named += plain
    return ", ".join(named + other)


# --- Lesen ----------------------------------------------------------------------------------------

def names(data: dict, ex: dict) -> dict[str, str]:
    """Name → Schlüssel. Vor dem Import kommen die Namen aus dem Titel („… 1-3, 1-4 · Case 1.1–1.3“) und stehen für
    sich selbst. Leer = Blatt mit einfachen Nummern (Lesart wie immer)."""
    out: dict[str, str] = {}
    title = ex.get("title", "")
    if re.search(rf"(?:Übungsaufgaben?|Case)\s+{_NAME}", title):
        for a, b, c in re.findall(rf"(\d+)\.(\d+)[{_DASH}]\1\.(\d+)", title):
            out.update({f"{a}.{i}": f"{a}.{i}" for i in range(int(b), int(c) + 1)})
        rest = re.sub(rf"\d+\.\d+[{_DASH}]\d+\.\d+", " ", title)
        out.update({_norm(n): _norm(n) for n in re.findall(_NAME, rest)})
    out.update({n: _key(t) for t in sheet_paste.analysis_tasks(data, ex) if (n := own_name(t))})
    return out


def read(line: str, known: dict[str, str]) -> str:
    """Aufgabe einer Zeile als Schlüssel. Ohne besondere Namen genau wie bisher."""
    if known:
        text = sheet_paste._REF_RE.sub(" ", line)
        m = _EXPLICIT_RE.search(text)
        if not m:  # „Lief gut · 1-3 · …“ ohne das Wort Aufgabe: nur bekannte Namen
            bare = re.sub(r"(?i)\b(?:lief schlecht|ging so|lief gut)\b", "·", text)
            hits = (_BARE_RE.match(re.sub(r"^[\s*•–-]+", "", part)) for part in re.split(r"[·|:]", bare))
            m = next((h for h in hits if h and _norm(h.group(1)) in known), None)
        if m:
            name = _norm(m.group(1))
            return known.get(name, name) + (m.group(2) or "").lower()
    return sheet_paste.task_name(line)


# --- Schon eingefügte Rückmeldungen: bisher / richtig ---------------------------------------------

def confirmed(data: dict, key: str) -> bool:
    return key in (data.get("task_names_ok") or [])


def confirm(data: dict, key: str) -> None:
    if not confirmed(data, key):
        data.setdefault("task_names_ok", []).append(key)


def wrong(cfg: dict, module_id: str, data: dict) -> list[dict]:
    """Falsch gelesene Aufgaben in schon gespeicherten Rückmeldungen. Ändert nichts."""
    from utils import units
    from utils.config import get_module

    out = []
    for ex in units.all_units(cfg, get_module(cfg, module_id), data)[1]:
        known = names(data, ex)
        if not known:
            continue
        for rnd in (1, 2):
            key = sheet_paste.store_key(ex, rnd)
            if confirmed(data, key):
                continue
            if sheet_paste.has_paste(data, ex, rnd):
                old = sheet_paste.parse(cfg, module_id, data, ex, rnd, old_names=True)
                new = sheet_paste.parse(cfg, module_id, data, ex, rnd, old_names=False)
                pairs = [(a["line"], a["task"], b["task"], a["mt_ids"]) for a, b in zip(old, new)]
            elif rnd == 1:  # Zuordnung aus den früheren drei Feldern
                pairs = [(t, sheet_paste.task_name(t) or t, read(t, known), []) for t in _rated_tasks(data, ex)]
            else:
                pairs = []
            out += [{"ex": ex, "rnd": rnd, "key": key, "line": line, "old": a, "new": b, "mt_ids": mts}
                    for line, a, b, mts in pairs if a and b and a != b]
    return out


def _rated_tasks(data: dict, ex: dict) -> list[str]:
    out = []
    for e in (data.get("mastery") or {}).values():
        if any(f.get("exercise_id") == ex["id"] for f in e.get("exercise_flags") or []):
            out += [t for h in e.get("exercise_hits") or [] if h.get("exercise_id") == ex["id"]
                    for t in h.get("tasks", [])]
    return list(dict.fromkeys(out))


def fix(cfg: dict, module_id: str) -> int:
    """Nach Zustimmung: Backup, neue Lesart freigeben, Aufgabennamen je Minithema tauschen. Texte, Stufen, Punkte und
    die Zuordnung zu Minithemen bleiben."""
    from utils import migration

    data = load_module(module_id)
    rows = wrong(cfg, module_id, data)
    if not rows:
        return 0
    migration.make_backup(f"vor-aufgabennamen-{module_id}_{datetime.now():%Y-%m-%d_%H%M%S}",
                          reason="Backup vor der Korrektur falsch gelesener Aufgaben")
    for ex in {r["ex"]["id"]: r["ex"] for r in rows if r["rnd"] == 1 and sheet_paste.has_paste(data, r["ex"], 1)}.values():
        parsed = sheet_paste.parse(cfg, module_id, data, ex, 1, old_names=False)
        old = sheet_paste.parse(cfg, module_id, data, ex, 1, old_names=True)
        analysis = [t for t in sheet_paste.analysis_tasks(data, ex)]
        for mt_id, e in (data.get("mastery") or {}).items():
            before = {r["task"] for r in old if mt_id in r["mt_ids"] and r["task"]}
            now = {r["task"] for r in parsed if mt_id in r["mt_ids"] and r["task"]}
            if before == now:
                continue
            keep = {_key(t) for t in analysis if any(m["id"] == mt_id for m in
                                                    sheet_paste.task_mts(cfg, module_id, data, t))}
            for h in e.get("exercise_hits") or []:
                if h.get("exercise_id") == ex["id"]:
                    h["tasks"] = sorted((set(h.get("tasks", [])) - (before - now - keep)) | now)
    for key in {r["key"] for r in rows}:
        confirm(data, key)
    save_module(module_id)
    return len(rows)
