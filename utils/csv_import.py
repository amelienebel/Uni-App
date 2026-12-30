"""Klausuranalyse als CSV importieren (ohne KI, für jedes Modul).

Zwei Dateien, erkannt an der Kopfzeile (Trennzeichen „;“, UTF-8 mit oder ohne BOM):
- Minithemen: V;MT;Thema;Themenblock;Teilthema;Priorität;Beleg            Schlüssel: Modul + V + MT
- Übungsaufgaben: Blatt;Aufgabe;MT-Nummer(n);Klausurnähe;Empfehlung zweiter Durchgang;Grund;Beleg
                                                                          Schlüssel: Modul + Blatt + Aufgabe

`preview` rechnet alles durch und speichert nichts. `apply` legt zuerst ein Backup an und ändert nur
data["priority"][mt] (Analyse-Felder, nie `own`) und data["analysis_tasks"]. Nichts wird gelöscht oder doppelt angelegt;
gibt es nichts zu ändern, wird nichts gespeichert. Punkte stehen nicht in den Daten, sondern werden aus dem Verlauf
berechnet – neue Prioritäten wirken über Ziel und Frist deshalb rückwirkend auf den Verfall (`points_diff` zeigt es)."""

from __future__ import annotations

import csv
import io
import re
import unicodedata

from utils import points, sheet_paste, topics
from utils.analysis_import import mt_refs

MT_HEADER = ["V", "MT", "Thema", "Themenblock", "Teilthema", "Priorität", "Beleg"]
TASK_HEADER = ["Blatt", "Aufgabe", "MT-Nummer(n)", "Klausurnähe", "Empfehlung zweiter Durchgang", "Grund", "Beleg"]
PRIO_VALUES = {"prio 1": "1", "prio 2": "2", "prio 3": "3", "streichen": "streichen"}
NAEHE_VALUES = ("hoch", "mittel", "gering", "keine")
MT_FIELDS = ("analysis", "block", "teilthema", "beleg")
TASK_FIELDS = ("mts", "refs", "naehe", "empfehlung", "grund", "beleg", "source")


class CsvError(ValueError):
    pass


# ---------------------------------------------------------------------------
# Lesen
# ---------------------------------------------------------------------------

def read(raw: bytes) -> tuple[str, list[dict]]:
    """("mts" | "tasks", Zeilen als Wörterbuch) – falsche Kopfzeile → CsvError."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CsvError("Die Datei ist nicht als UTF-8 gespeichert.") from exc
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text, newline=""), delimiter=";")]
    rows = [r for r in rows if any(r)]
    header = rows[0] if rows else []
    for kind, expected in (("mts", MT_HEADER), ("tasks", TASK_HEADER)):
        if header == expected:
            n = len(expected)
            return kind, [{**dict(zip(expected, r + [""] * (n - len(r)))), "_raw": ";".join(r),
                           "_ok": len(r) == n} for r in rows[1:]]
    raise CsvError("Die Spaltennamen passen nicht. Erwartet: " + ";".join(MT_HEADER) + " oder "
                   + ";".join(TASK_HEADER))


# ---------------------------------------------------------------------------
# Namen vergleichen (nur Formelzeichen dürfen abweichen)
# ---------------------------------------------------------------------------

_GREEK = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε", "theta": "θ",
          "vartheta": "θ", "lambda": "λ", "mu": "μ", "nu": "ν", "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ",
          "phi": "φ", "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω", "Phi": "Φ", "Sigma": "Σ", "Omega": "Ω",
          "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "ell": "l"}
_KEEP = {"ln", "log", "exp", "max", "min", "lim"}


def _plain(text: str) -> str:
    """LaTeX und Sonderzeichen auf Buchstaben und Ziffern reduzieren: „$\\bar{X}$“ und „X̄“ → „x“."""
    s = re.sub(r"\\([A-Za-z]+)", lambda m: _GREEK.get(m.group(1), m.group(1) if m.group(1) in _KEEP else " "), text)
    s = unicodedata.normalize("NFKD", s).casefold()
    return "".join(c for c in s if c.isalnum())


def _words(text: str) -> tuple[list[str], list[str]]:
    """(Wörter ab 3 Buchstaben, einzeln stehende Zahlen) ohne Formeln."""
    s = re.sub(r"\$[^$]*\$", " ", text)
    s = re.sub(r"\\[A-Za-z]+", " ", s).casefold()
    return re.findall(r"[a-zäöüß]{3,}", s), re.findall(r"(?<![\w.,])\d+(?![\w,])", s)


def same_name(csv_name: str, app_title: str) -> bool:
    """Gleich bis auf die Schreibweise der Formeln. Griechische Buchstaben müssen in gleicher Reihenfolge vorkommen
    („für μ bei bekanntem σ²“ ist nicht „für σ² bei bekanntem μ“)."""
    pa, pb = _plain(csv_name), _plain(app_title)
    if pa == pb:
        return True
    if [c for c in pa if "α" <= c <= "ω"] != [c for c in pb if "α" <= c <= "ω"]:
        return False
    (wa, na), (wb, nb) = _words(csv_name), _words(app_title)
    formula = "$" in csv_name + app_title or "\\" in csv_name + app_title
    special = any(ord(c) > 127 and c.casefold() not in "äöüß–—„“”‚‘’" for c in csv_name + app_title)
    return bool(wa) and wa == wb and (formula or (special and na == nb))


# ---------------------------------------------------------------------------
# Vorschau
# ---------------------------------------------------------------------------

def _sheet(text: str) -> str:
    return re.sub(r"(?i)^\s*(?:übungs)?blatt\s*", "", text or "").strip()


def task_key(task: dict) -> tuple[str, str]:
    from utils.second_round import norm_task

    return _sheet(task.get("blatt", "")), norm_task(task.get("aufgabe", ""))


def preview(cfg: dict, module_id: str, data: dict, mt_rows: list[dict] | None = None,
            task_rows: list[dict] | None = None, accept: set[str] | None = None) -> dict:
    """Alles durchrechnen, nichts ändern. `accept` = Schlüssel („V2 MT 5“) abweichender Namen, die trotzdem
    übernommen werden sollen."""
    from utils import sessions

    accept = accept or set()
    lecs = {lec["nr"]: lec for lec in sessions.lectures(cfg, module_id, data)}
    numbered = {nr: topics.by_nr(data, lec["id"]) for nr, lec in lecs.items()}
    mts, bad = [], []
    seen: set = set()
    for r in mt_rows or []:
        m = re.fullmatch(r"V\s*0*(\d+)", r["V"])
        prio = PRIO_VALUES.get(r["Priorität"].casefold())
        if not (m and re.fullmatch(r"\d+[a-z]?", r["MT"]) and prio and r["_ok"]):
            bad.append({"zeile": r["_raw"], "grund": "nicht lesbar"})
            continue
        ref = (int(m.group(1)), r["MT"])
        if ref in seen:
            bad.append({"zeile": r["_raw"], "grund": "doppelt in der Datei"})
            continue
        seen.add(ref)
        mt = numbered.get(ref[0], {}).get(ref[1])
        new = {"analysis": prio, "block": r["Themenblock"], "teilthema": r["Teilthema"], "beleg": r["Beleg"]}
        key = f"V{ref[0]} MT {ref[1]}"
        old = points.prio_entry(data, mt["id"]) if mt else {}
        differs = bool(mt) and not same_name(r["Thema"], mt["title"])
        if not mt:
            status = "missing"
        elif differs and key not in accept:
            status = "name"
        elif old.get("analysis") not in points.PRIOS:
            status = "new"
        elif old.get("from_block") or any((old.get(f) or "") != new[f] for f in MT_FIELDS):
            status = "changed"
        else:
            status = "same"
        mts.append({"key": key, "mt_id": mt["id"] if mt else None, "name": r["Thema"], "differs": differs,
                    "title": mt["title"] if mt else "", "status": status, "new": new,
                    "old": {f: old.get(f) for f in MT_FIELDS}, "own": old.get("own")})

    stored = {task_key(t): t for t in data.get("analysis_tasks") or []}
    tasks = []
    seen = set()
    for r in task_rows or []:
        naehe, reco = r["Klausurnähe"].casefold(), r["Empfehlung zweiter Durchgang"].casefold()
        name = "A" + r["Aufgabe"].removeprefix("A")
        if not (r["Blatt"] and re.fullmatch(r"A\d+[a-z]?", name) and naehe in NAEHE_VALUES and r["_ok"]
                and reco in ("wiederholen", "optional", "überspringen")):
            bad.append({"zeile": r["_raw"], "grund": "nicht lesbar"})
            continue
        refs = mt_refs(r["MT-Nummer(n)"], None)
        new = {"blatt": _sheet(r["Blatt"]), "aufgabe": name, "mts": r["MT-Nummer(n)"],
               "refs": [f"{lec}:{nr}" for lec, nr in refs], "naehe": naehe, "empfehlung": reco, "grund": r["Grund"],
               "beleg": r["Beleg"], "source": "csv"}
        key = task_key(new)
        if key in seen:
            bad.append({"zeile": r["_raw"], "grund": "doppelt in der Datei"})
            continue
        seen.add(key)
        old = stored.get(key)
        status = "new" if old is None else "changed" if any(old.get(f) != new[f] for f in TASK_FIELDS) else "same"
        tasks.append({"key": key, "status": status, "new": new,
                      "no_refs": not refs and not re.search(r"kein\s*MT", r["MT-Nummer(n)"], re.I),
                      "missing_refs": [f"V{lec} MT {nr}" for lec, nr in refs if nr not in numbered.get(lec, {})]})
    pv = {"mts": mts, "tasks": tasks, "bad": bad,
          "stale": [t for k, t in stored.items() if k not in seen] if task_rows else []}  # nur zeigen, nie selbst löschen
    pv["parts"] = sheet_parts(cfg, module_id, after(data, pv), {t["key"] for t in tasks})
    return pv


def sheet_parts(cfg: dict, module_id: str, data: dict, keys: set | None = None) -> list[dict]:
    """Je Aufgabe der Aufgabentabelle: zu welchen Übungseinheiten der App sie gehört (richtig = genau eine)."""
    from utils import units
    from utils.config import get_module

    exs = [ex for ex in units.all_units(cfg, get_module(cfg, module_id), data)[1] if units.has_second_round(ex)]
    found: dict[tuple, list[dict]] = {}
    for ex in exs:
        for t in sheet_paste.analysis_tasks(data, ex):
            found.setdefault(task_key(t), []).append(ex)
    return [{"blatt": k[0], "aufgabe": k[1], "units": [ex["title"] for ex in found.get(k, [])],
             "outside": any(sheet_paste.outside_ranges(k[1], ex) for ex in found.get(k, []))}
            for k in (task_key(t) for t in data.get("analysis_tasks") or []) if keys is None or k in keys]


def remove_tasks(module_id: str, keys: set[tuple[str, str]]) -> int:
    """Alte Aufgaben löschen, die die Nutzerin ausgewählt hat (vorher Backup). Sonst ändert sich nichts."""
    from datetime import datetime

    from utils import migration
    from utils.storage import load_module, save_module

    data = load_module(module_id)
    tasks = data.get("analysis_tasks") or []
    keep = [t for t in tasks if task_key(t) not in keys]
    if len(keep) == len(tasks):
        return 0
    migration.make_backup(f"vor-aufgaben-loeschen-{module_id}_{datetime.now():%Y-%m-%d_%H%M%S}",
                          reason="Backup vor dem Löschen alter Übungsaufgaben")
    data["analysis_tasks"] = keep
    save_module(module_id)
    return len(tasks) - len(keep)


def changes(pv: dict) -> int:
    return sum(1 for x in pv["mts"] + pv["tasks"] if x["status"] in ("new", "changed"))


def _write(data: dict, pv: dict, stamp: str) -> None:
    store = data.setdefault("priority", {})
    for m in pv["mts"]:
        if m["status"] in ("new", "changed"):
            store.setdefault(m["mt_id"], {}).update({**m["new"], "analysis_name": m["name"], "source": "analyse",
                                                     "from_block": False, "imported_at": stamp})
    changed = {t["key"]: t["new"] for t in pv["tasks"] if t["status"] in ("new", "changed")}
    if changed:
        out = []
        for t in data.get("analysis_tasks") or []:
            out.append({**t, **changed.pop(task_key(t))} if task_key(t) in changed else t)
        data["analysis_tasks"] = out + list(changed.values())


def after(data: dict, pv: dict) -> dict:
    """Die Moduldaten, wie sie nach dem Import wären (Original bleibt unberührt)."""
    test = {**data, "priority": {k: dict(v) for k, v in (data.get("priority") or {}).items()},
            "analysis_tasks": list(data.get("analysis_tasks") or [])}
    _write(test, pv, "")
    return test


def points_diff(data: dict, pv: dict, today=None) -> dict | None:
    """Punkte vorher/nachher je Minithema (Verfall aus dem Verlauf mit den neuen Prioritäten). None = Modul nutzt
    noch das alte Punktesystem."""
    if not points.active(data):
        return None
    cfg = points.config()
    test = after(data, pv)
    rows = []
    for mt in topics.minitopics(data):
        old, new = points.points(data, mt, today, cfg), points.points(test, mt, today, cfg)
        rows.append({"mt": mt, "old": old, "new": new, "diff": new - old,
                     "old_prio": points.priority(data, mt), "new_prio": points.priority(test, mt)})
    return {"up": sum(r["diff"] > 0 for r in rows), "down": sum(r["diff"] < 0 for r in rows),
            "same": sum(r["diff"] == 0 for r in rows),
            "top": sorted([r for r in rows if r["diff"]], key=lambda r: -abs(r["diff"]))[:10]}


def summary(cfg: dict, module_id: str, data: dict) -> dict:
    """Kontrollzahlen des Stands in `data`."""
    from utils import second_round, units
    from utils.config import get_module

    mts = [m for m in topics.minitopics(data, include_excluded=True)
           if points.prio_entry(data, m["id"]).get("analysis") in points.PRIOS]
    tasks = data.get("analysis_tasks") or []
    repeat = optional = 0
    for ex in units.all_units(cfg, get_module(cfg, module_id), data)[1]:
        parts = second_round.split(cfg, module_id, data, ex) if units.second_round_on(data, ex) else None
        if parts:
            repeat, optional = repeat + len(parts[0]), optional + len(parts[1])
    return {"mts": len(mts),
            "file": {p: sum(points.prio_entry(data, m["id"])["analysis"] == p for m in mts) for p in points.PRIOS},
            "effective": {p: sum(points.priority(data, m) == p for m in mts) for p in points.PRIOS},
            "tasks": len(tasks),
            "reco": {c: sum(second_round.norm_choice(t.get("empfehlung", "")) == c for t in tasks)
                     for c in second_round.CHOICES},
            "planned": {"wiederholen": repeat, "optional": optional}}


# ---------------------------------------------------------------------------
# Speichern
# ---------------------------------------------------------------------------

def apply(module_id: str, pv: dict) -> int:
    """Backup, dann übernehmen. Alles außer Prioritäten und Aufgabentabelle muss gleich bleiben (Prüfsumme)."""
    import copy
    import hashlib
    import json
    from datetime import datetime

    from utils import migration
    from utils.storage import load_module, now_iso, save_module

    n = changes(pv)
    if not n:
        return 0

    def fingerprint(d: dict) -> str:
        rest = {k: v for k, v in d.items() if k not in ("priority", "analysis_tasks")}
        rest["_own"] = {k: v["own"] for k, v in (d.get("priority") or {}).items() if v.get("own")}
        return hashlib.sha256(json.dumps(rest, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()

    data = load_module(module_id)
    migration.make_backup(f"vor-csv-{module_id}_{datetime.now():%Y-%m-%d_%H%M%S}",
                          reason="Backup vor dem CSV-Import der Klausuranalyse")
    before = fingerprint(data)
    test = {**data, "priority": copy.deepcopy(data.get("priority") or {}),
            "analysis_tasks": copy.deepcopy(data.get("analysis_tasks") or [])}
    _write(test, pv, now_iso())
    if fingerprint(test) != before:  # darf nie passieren: dann nichts speichern
        raise RuntimeError("Prüfsumme stimmt nicht – nichts gespeichert.")
    data["priority"], data["analysis_tasks"] = test["priority"], test["analysis_tasks"]
    save_module(module_id)
    return n


DOC_TYPE = "analyse"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def save_docx(module_id: str, filename: str, raw: bytes) -> str:
    """Analyse als Dokument ablegen (nur Datei, kein Text → die KI bekommt sie nie). Gleicher Name → Datei
    aktualisieren statt doppelt anlegen. Rückgabe: neu / aktualisiert / unverändert."""
    import hashlib

    from utils.storage import delete_data_file, load_module, new_id, now_iso, save_module, save_upload

    data = load_module(module_id)
    digest = hashlib.sha256(raw).hexdigest()
    doc = next((d for d in data["documents"] if d["doc_type"] == DOC_TYPE and d["filename"] == filename), None)
    if doc and doc.get("sha256") == digest:
        return "unverändert"
    path = save_upload(module_id, filename, raw, "docx")
    if doc:
        old = doc["path"]
        doc.update({"path": path, "sha256": digest, "uploaded_at": now_iso()})
        save_module(module_id)
        delete_data_file(old)
        return "aktualisiert"
    data["documents"].append({"id": new_id(), "filename": filename, "path": path, "doc_type": DOC_TYPE,
                              "chapter_id": None, "unit": None, "kind": "docx", "mime": DOCX_MIME, "n_pages": 0,
                              "n_chars": 0, "sha256": digest, "uploaded_at": now_iso(), "analysis": None})
    save_module(module_id)
    return "neu"
