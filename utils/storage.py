"""Persistenz: alle Daten liegen als strukturierte JSON-Dateien im Ordner data/.

Struktur:
    data/settings.json              Klausurtermine, Stundenplan, KI-Einstellungen
    data/todos.json                 Erledigt-Status der generierten To-dos
    data/modules/<modul>.json       Kapitel, Dokumente, Notizen, Lernkarten, Formeln, Quiz, Chat
    data/texts/<dokument-id>.json   Extrahierter Text eines PDFs (seitenweise)
    data/uploads/<modul>/...        Hochgeladene PDFs und Bilder

Zur Laufzeit werden die Daten in st.session_state gehalten und bei jeder
Änderung sofort zurückgeschrieben.
"""

from __future__ import annotations

import copy
import json
import os
import re
import tempfile
import threading
import time
import uuid
from datetime import date, datetime
from pathlib import Path

import streamlit as st

from utils import cloud_sync
from utils.config import BASE_DIR, get_module, load_config

DATA_DIR = BASE_DIR / "data"
MODULE_DIR = DATA_DIR / "modules"
TEXT_DIR = DATA_DIR / "texts"
UPLOAD_DIR = DATA_DIR / "uploads"
SETTINGS_PATH = DATA_DIR / "settings.json"
TODOS_PATH = DATA_DIR / "todos.json"

CHAPTER_STATUS_FIELDS = {
    "vorbereitet": "Vorbereitet",
    "nachbereitet": "Nachbereitet",
    "uebung": "Übung gelöst",
}

DEFAULT_SETTINGS = {
    "semester_start": None,
    "semester_end": None,
    "exam_dates": {},  # modul_id -> {"date": "YYYY-MM-DD", "time": "", "room": ""}
    "schedule": None,  # None = Stundenplan aus config.json
    "ai": {"effort": "medium"},
    "points": {},  # Teil 2: Ziele/Faktoren je Priorität (leer = Voreinstellung aus utils/points.py)
    "learning": {"daily_review_limit": 60, "new_per_day": 15, "prep_days_before": 1, "review_days_after": 2},
}


def ensure_dirs() -> None:
    for d in (DATA_DIR, MODULE_DIR, TEXT_DIR, UPLOAD_DIR):
        d.mkdir(parents=True, exist_ok=True)


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def today() -> date:
    return date.today()


def _read_json(path: Path, default):
    if not path.exists():
        return copy.deepcopy(default)
    try:
        with path.open(encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        # Defekte Datei nicht überschreiben, sondern sichern
        backup = path.with_suffix(path.suffix + f".defekt-{datetime.now():%Y%m%d%H%M%S}")
        try:
            path.rename(backup)
        except OSError:
            pass
        return copy.deepcopy(default)


WRITES = [0]  # Zähler aller Speichervorgänge (Tagesplan rechnet nach jeder Änderung neu)


def _write_json(path: Path, data) -> None:
    """Atomares Schreiben: erst in eine temporäre Datei, dann ersetzen."""
    WRITES[0] += 1
    for attempt in range(3):
        try:
            text = json.dumps(data, ensure_ascii=False, indent=2, default=str)
            break
        except RuntimeError:  # ein anderer Tab ändert dieselben Daten gerade → gleich noch einmal
            if attempt == 2:
                raise
            time.sleep(0.05)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
        cloud_sync.notify_changed(path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


# Gemeinsamer Arbeitsspeicher aller Sitzungen (Tabs, Geräte, neu geladene Seiten): Moduldaten, Einstellungen und
# weitere Bereiche liegen nur einmal im Speicher statt einmal je Sitzung – sonst läuft der Server nach vielen
# Neuladungen voll. Außerdem sieht jedes Gerät sofort den neuesten Stand. Ändert sich die Datei von außen
# (Backup eingespielt), wird neu gelesen.
_SHARED: dict[str, tuple[object, int]] = {}  # Pfad → (Objekt, Änderungszeit der Datei)
_SHARED_LOCK = threading.RLock()


def _shared_get(path: Path, key: str):
    """Aktuelles gemeinsames Objekt (auch im Sitzungsspeicher unter `key` abgelegt) oder None."""
    with _SHARED_LOCK:
        entry = _SHARED.get(str(path))
        if entry is None or entry[1] != _mtime(path):
            return None
    if st.session_state.get(key) is not entry[0]:
        st.session_state[key] = entry[0]
    return entry[0]


def _shared_put(path: Path, obj) -> None:
    mtime = _mtime(path)
    if mtime is not None:
        _SHARED[str(path)] = (obj, mtime)


def _save_shared(path: Path, obj) -> None:
    with _SHARED_LOCK:
        _write_json(path, obj)
        _shared_put(path, obj)


# ---------------------------------------------------------------------------
# Einstellungen
# ---------------------------------------------------------------------------

def load_settings() -> dict:
    with _SHARED_LOCK:
        return _load_settings()


def _load_settings() -> dict:
    shared = _shared_get(SETTINGS_PATH, "_settings")
    if shared is not None:
        return shared
    if "_settings" not in st.session_state or SETTINGS_PATH.exists():
        ensure_dirs()
        data = _read_json(SETTINGS_PATH, DEFAULT_SETTINGS)
        for key, value in DEFAULT_SETTINGS.items():
            if key not in data:
                data[key] = copy.deepcopy(value)
            elif isinstance(value, dict) and isinstance(data[key], dict) and key != "exam_dates":
                for sub_key, sub_value in value.items():
                    data[key].setdefault(sub_key, sub_value)
        st.session_state["_settings"] = data
        _shared_put(SETTINGS_PATH, data)
    return st.session_state["_settings"]


def save_settings() -> None:
    _save_shared(SETTINGS_PATH, load_settings())


def planning_end(cfg: dict | None = None) -> date:
    """Bis hierhin wird geplant und angezeigt: Semesterende oder spätere Klausur (Teil 2: Planung bis zu den
    Klausuren, das Semesterende bleibt nur Information)."""
    cfg = cfg or load_config()
    end = semester_dates(cfg)[1]
    exams = [d for d in (get_exam_date(m["id"]) for m in cfg["modules"]) if d]
    return max([end, *exams])


def semester_dates(cfg: dict | None = None) -> tuple[date, date]:
    cfg = cfg or load_config()
    settings = load_settings()
    start = settings.get("semester_start") or cfg["app"].get("semester_start")
    end = settings.get("semester_end") or cfg["app"].get("semester_end")
    return date.fromisoformat(start), date.fromisoformat(end)


def get_schedule(cfg: dict | None = None) -> list[dict]:
    """Stundenplan: individuell in den Einstellungen gespeichert oder aus config.json."""
    cfg = cfg or load_config()
    settings = load_settings()
    if settings.get("schedule"):
        return [{**e, "room": room_label(ROOM_MOVES.get(e.get("room", ""), e.get("room", "")))}
                for e in settings["schedule"]]
    schedule = []
    for module in cfg["modules"]:
        for event in module["schedule"]:
            schedule.append({"module_id": module["id"], **event})
    return schedule


# Termine, die im Stundenplan (Heute, Wochenübersicht) nicht erscheinen – Übungsblätter, To-dos und Modulseite
# bleiben trotzdem bestehen
HIDDEN_FROM_TIMETABLE = {("vwl", "Übung"), ("vwl", "Tutorium")}


def in_timetable(event: dict) -> bool:
    """Im Stundenplan stehen nur noch die Vorlesungen (keine Übungen/Tutorien)."""
    return event.get("type") == "Vorlesung" and (event.get("module_id"), event.get("type")) not in HIDDEN_FROM_TIMETABLE


# Umgezogene Räume: gilt auch für einen in den Einstellungen gespeicherten Stundenplan
ROOM_MOVES = {"Amalienstraße 73a – Raum 220": "Geschw.-Scholl-Pl. 1 (M) – M 110 (Hauptgebäude)"}


def room_label(room: str) -> str:
    """Kurze Raumangabe: alles im Audimax heißt einfach „Audimax“."""
    return "Audimax" if re.search(r"audi\s*max", room or "", re.IGNORECASE) else (room or "")


_EXAM_CFG: dict = {}


def _config_exam_dates() -> dict:
    """Klausurtermine aus config.json, neu gelesen nur, wenn sich die Datei ändert (wird sehr oft gebraucht)."""
    from utils.config import CONFIG_PATH

    mtime = _mtime(CONFIG_PATH)
    if _EXAM_CFG.get("mtime") != mtime:
        _EXAM_CFG.update(mtime=mtime, dates={m["id"]: m.get("exam_date") for m in load_config()["modules"]})
    return _EXAM_CFG["dates"]


def get_exam_date(module_id: str) -> date | None:
    """Klausurtermin aus den Einstellungen, sonst Vorgabe aus config.json (Feld exam_date)."""
    entry = load_settings().get("exam_dates", {}).get(module_id) or {}
    value = entry.get("date")
    if not value:
        value = _config_exam_dates().get(module_id)
    if value:
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def lecture_breaks(cfg: dict | None = None) -> list[tuple[date, date, str]]:
    """Vorlesungsfreie Zeiten (z. B. Weihnachtsferien) aus config.json."""
    cfg = cfg or load_config()
    breaks = []
    for b in cfg["app"].get("lecture_breaks", []):
        try:
            breaks.append((date.fromisoformat(b["start"]), date.fromisoformat(b["end"]), b.get("name", "vorlesungsfrei")))
        except (KeyError, ValueError):
            continue
    return breaks


def days_until_exam(module_id: str, ref: date | None = None) -> int | None:
    exam = get_exam_date(module_id)
    if exam is None:
        return None
    return (exam - (ref or today())).days


# ---------------------------------------------------------------------------
# Moduldaten
# ---------------------------------------------------------------------------

def _default_module_data(module_cfg: dict) -> dict:
    chapters = []
    for ch in module_cfg["chapters"]:
        chapters.append({
            "id": ch["id"],
            "title": ch["title"],
            "week": ch.get("week"),
            **({"nr": ch["nr"]} if ch.get("nr") is not None else {}),
            "status": {key: False for key in CHAPTER_STATUS_FIELDS},
        })
    formulas = []
    for f in module_cfg.get("base_formulas", []):
        formulas.append({
            "id": new_id(),
            "name": f["name"],
            "latex": f["latex"],
            "explanation": f.get("explanation", ""),
            "chapter_id": f.get("chapter_id"),
            "source": "Basis (config.json)",
        })
    return {
        "module_id": module_cfg["id"],
        "chapters": chapters,
        "documents": [],
        "notes": {},
        "cards": [],
        "formulas": formulas,
        "quizzes": [],
        "exam_analyses": [],
        "chat": [],
        "syllabus_version": int(module_cfg.get("syllabus_version", 0)),
        "created_at": now_iso(),
    }


def _apply_syllabus_update(data: dict, module_cfg: dict, default: dict) -> bool:
    """Übernimmt eine neue Kapitelstruktur aus config.json (wenn syllabus_version erhöht wurde).

    Erledigt-Status bleibt für gleichnamige Kapitel-IDs erhalten. Unterlagen, Karten und Formeln,
    deren Kapitel es nicht mehr gibt, werden „ohne Kapitel“ geführt. Basisformeln werden erneuert.
    """
    version = int(module_cfg.get("syllabus_version", 0))
    if version <= int(data.get("syllabus_version", 0)):
        return False
    old_status = {ch["id"]: ch.get("status", {}) for ch in data["chapters"]}
    data["chapters"] = default["chapters"]
    for ch in data["chapters"]:
        ch["status"].update({k: v for k, v in old_status.get(ch["id"], {}).items() if k in CHAPTER_STATUS_FIELDS})
    valid = {ch["id"] for ch in data["chapters"]}
    for collection in ("documents", "cards", "formulas"):
        for item in data.get(collection, []):
            if item.get("chapter_id") not in valid:
                item["chapter_id"] = None
    base_source = "Basis (config.json)"
    data["formulas"] = [f for f in data["formulas"] if f.get("source") != base_source] + \
        [f for f in default["formulas"] if f.get("source") == base_source]
    data["removed_chapters"] = []
    data["syllabus_version"] = version
    return True


# Verschobene Vorlesungen (alter Termin → neuer Termin): gespeicherte Dateien, Hinweise, Minithemen, Checks und
# Erledigt-Häkchen wandern einmalig mit (Einheiten-ID „vl:<Datum>“ und To-do-Schlüssel enthalten das Datum).
# Ein Paar ohne „:“ meint eine Vorlesung (vl:<Datum>); sonst steht die ganze Einheiten-ID da (z. B. ein Übungsblatt
# „ex:<Woche>:<Index>“). Reihenfolge zählt: spätere Termine zuerst verschieben, sonst überschreiben sie sich.
LECTURE_MOVES = {
    "mathe": [("2026-11-30", "2026-11-23")],
    # ExRW (Teil 2): Vorlesung 18.01.2027 fällt aus, alles danach eine Woche später – samt Übungsblättern
    "rewe": [("2027-02-01", "2027-02-08"), ("2027-01-25", "2027-02-01"), ("2027-01-18", "2027-01-25"),
             ("ex:2027-02-01:13", "ex:2027-02-08:13"), ("ex:2027-01-25:12", "ex:2027-02-01:12"),
             ("ex:2027-01-18:11", "ex:2027-01-25:11")],
}


def _unit_ids(old: str, new: str) -> tuple[str, str]:
    return (old, new) if ":" in old else (f"vl:{old}", f"vl:{new}")


def _replace_id(text: str, old: str, new: str) -> str:
    """Einheiten-ID ersetzen, ohne längere IDs zu treffen („ex:…:1“ nicht in „ex:…:13“)."""
    return re.sub(re.escape(old) + r"(?!\d)", new, text)


def _apply_lecture_moves(module_id: str, data: dict) -> bool:
    done = list(data.get("lecture_moves") or [])
    changed = False
    pending = [m for m in LECTURE_MOVES.get(module_id, []) if f"{m[0]}>{m[1]}" not in done]
    if pending and (MODULE_DIR / f"{module_id}.json").exists():
        from utils import migration  # erst sichern, dann verschieben

        migration.make_backup(f"vor-terminen-{module_id}_" + datetime.now().strftime("%Y-%m-%d_%H-%M-%S"),
                              reason=f"Backup vor dem Verschieben von Terminen ({module_id})")
    for old, new in pending:
        tag = f"{old}>{new}"
        old_id, new_id_ = _unit_ids(old, new)
        moved = json.loads(_replace_id(json.dumps(data, ensure_ascii=False), old_id, new_id_))
        data.clear()
        data.update(moved)
        todos = load_todos()
        prefix_old, prefix_new = f"{module_id}:{old_id}", f"{module_id}:{new_id_}"

        def ren(k):
            if isinstance(k, str) and k.startswith(prefix_old) and not k[len(prefix_old):len(prefix_old) + 1].isdigit():
                return prefix_new + k[len(prefix_old):]
            return k

        renamed = {k: v for k, v in todos.items() if ren(k) != k}
        for k, v in renamed.items():
            todos.pop(k)
            todos.setdefault(ren(k), v)
        for k in ("_prio", "_parked"):
            if isinstance(todos.get(k), dict):
                todos[k] = {ren(x): y for x, y in todos[k].items()}
            elif isinstance(todos.get(k), list):
                todos[k] = [ren(x) for x in todos[k]]
        save_todos()
        done.append(tag)
        changed = True
    data["lecture_moves"] = done
    return changed


def _drop_focus_priority(data: dict) -> bool:
    """Teil 2, Korrektur A: Die vorläufige Priorität aus dem alten Fokus gilt nicht mehr (ohne Analyse = Prio 2).
    Der alte Wert bleibt als `fokus_prio` im Eintrag stehen; eigene und Analyse-Prioritäten bleiben unverändert."""
    changed = False
    for entry in (data.get("priority") or {}).values():
        if entry.get("source") == "fokus":
            entry["fokus_prio"] = entry.pop("analysis", None)
            entry.pop("source")
            changed = True
    return changed


def _freeze_mt_numbers(module_id: str, data: dict) -> bool:
    """Teil 2: feste MT-Nummern. Beim allerersten Vergeben vorher ein Backup."""
    from utils import topics

    if not data.get("topics"):
        return False
    first = not data.get("mt_numbers_frozen")
    if first and not any(mt.get("nr") is None for m in data["topics"].values() for t in m.get("topics", [])
                         for mt in t.get("minitopics", [])):
        data["mt_numbers_frozen"] = now_iso()
        return True
    probe = json.loads(json.dumps(data["topics"]))
    if not topics.ensure_numbers({"topics": probe}):
        return False
    if first and (MODULE_DIR / f"{module_id}.json").exists():
        from utils import migration

        migration.make_backup(f"vor-mt-nummern-{module_id}_{datetime.now():%Y-%m-%d_%H%M%S}",
                              reason="Backup vor dem Einfrieren der MT-Nummern (Teil 2)")
    topics.ensure_numbers(data)
    data.setdefault("mt_numbers_frozen", now_iso())
    return True


def load_module(module_id: str) -> dict:
    with _SHARED_LOCK:
        return _load_module(module_id)


def _load_module(module_id: str) -> dict:
    key, path = f"_module_{module_id}", MODULE_DIR / f"{module_id}.json"
    shared = _shared_get(path, key)
    if shared is not None:
        return shared
    if key not in st.session_state or path.exists():
        ensure_dirs()
        module_cfg = get_module(load_config(), module_id)
        default = _default_module_data(module_cfg)
        data = _read_json(MODULE_DIR / f"{module_id}.json", default)
        data.setdefault("chapters", [])
        data.setdefault("formulas", [])
        migrated = _apply_syllabus_update(data, module_cfg, default)
        migrated = _apply_lecture_moves(module_id, data) or migrated
        migrated = _freeze_mt_numbers(module_id, data) or migrated
        migrated = _drop_focus_priority(data) or migrated
        # Neue Blatt-Zuordnung aus config.json: von Hand gesetzte Kapitel der Übungen einmalig verwerfen
        ex_version = int(module_cfg.get("exercise_chapters_version", 0))
        if ex_version > int(data.get("exercise_chapters_version", 0)):
            data["exercise_chapters"] = {}
            data["exercise_chapters_version"] = ex_version
            migrated = True
        for field, value in default.items():
            data.setdefault(field, value)
        # Neue Kapitel aus config.json ergänzen (Erweiterbarkeit)
        known = {c["id"] for c in data["chapters"]} | set(data.get("removed_chapters", []))
        for ch in default["chapters"]:
            if ch["id"] not in known:
                data["chapters"].append(ch)
        for ch in data["chapters"]:
            ch.setdefault("status", {})
            for status_key in CHAPTER_STATUS_FIELDS:
                ch["status"].setdefault(status_key, False)
        st.session_state[key] = data
        _shared_put(path, data)
        if migrated or not (MODULE_DIR / f"{module_id}.json").exists():
            save_module(module_id)
    return st.session_state[key]


def save_module(module_id: str) -> None:
    data = st.session_state.get(f"_module_{module_id}")
    if data is not None:
        _save_shared(MODULE_DIR / f"{module_id}.json", data)


def reload_all() -> None:
    """Verwirft den Laufzeit-Cache (z. B. nach dem Wiederherstellen eines Backups)."""
    _SHARED.clear()
    for key in list(st.session_state.keys()):
        if key.startswith(("_module_", "_extra_")) or key in ("_settings", "_todos"):
            del st.session_state[key]


def chapter_by_id(module_data: dict, chapter_id: str | None) -> dict | None:
    for ch in module_data["chapters"]:
        if ch["id"] == chapter_id:
            return ch
    return None


def chapter_number(module_data: dict, chapter_id: str | None) -> int | None:
    """Kapitelnummer – berücksichtigt ein „Kapitel 0“ (Feld nr in config.json) am Anfang."""
    ch = chapter_by_id(module_data, chapter_id)
    if ch is None:
        return None
    if ch.get("nr") is not None:
        return int(ch["nr"])
    first = module_data["chapters"][0].get("nr") if module_data["chapters"] else None
    offset = int(first) if first is not None else 1
    return module_data["chapters"].index(ch) + offset


def chapter_label(module_data: dict, chapter_id: str | None) -> str:
    ch = chapter_by_id(module_data, chapter_id)
    if ch is None:
        return "— ohne Kapitel —"
    return f"Kap. {chapter_number(module_data, chapter_id)}: {ch['title']}"


# ---------------------------------------------------------------------------
# Uploads & Dokumente
# ---------------------------------------------------------------------------

def safe_filename(name: str) -> str:
    name = Path(name).name
    name = re.sub(r"[^\w.\- äöüÄÖÜß()]", "_", name).strip() or "datei"
    return name[:120]


def save_upload(module_id: str, filename: str, content: bytes, subdir: str = "pdf") -> str:
    """Speichert eine Datei und gibt den Pfad relativ zu data/ zurück."""
    target_dir = UPLOAD_DIR / module_id / subdir
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"{new_id()}_{safe_filename(filename)}"
    path.write_bytes(content)
    cloud_sync.notify_changed(path)
    return str(path.relative_to(DATA_DIR))


def abs_data_path(rel_path: str, fetch: bool = True) -> Path:
    """Absoluter Pfad einer Datei in data/. Fehlt sie lokal, wird sie aus dem Cloud-Speicher geholt."""
    path = (DATA_DIR / rel_path).resolve()
    if DATA_DIR.resolve() not in path.parents:
        raise ValueError("Ungültiger Pfad")
    if fetch and not path.exists():
        cloud_sync.ensure_local(path)
    return path


def data_file_exists(rel_path: str) -> bool:
    """Existiert die Datei lokal oder im Cloud-Speicher (ohne sie herunterzuladen)?"""
    try:
        return cloud_sync.available(abs_data_path(rel_path, fetch=False))
    except ValueError:
        return False


def read_data_file(rel_path: str) -> bytes:
    return abs_data_path(rel_path).read_bytes()


def delete_data_file(rel_path: str | None) -> None:
    if not rel_path:
        return
    try:
        path = abs_data_path(rel_path, fetch=False)
        path.unlink(missing_ok=True)
        cloud_sync.notify_changed(path)
    except (ValueError, OSError):
        pass


def add_document(module_id: str, filename: str, content: bytes, doc_type: str,
                 chapter_id: str | None, extracted: dict | None = None, unit: str | None = None) -> dict:
    """Legt ein PDF-Dokument an: Datei speichern, Text extrahieren, Metadaten anlegen."""
    from utils.pdf_parser import extract_pdf, figure_pages  # lokaler Import vermeidet Zyklen

    data = load_module(module_id)
    rel_path = save_upload(module_id, filename, content, "pdf")
    extracted = extracted or extract_pdf(content)
    doc_id = new_id()
    _write_json(TEXT_DIR / f"{doc_id}.json", {"pages": extracted["pages"], "method": extracted["method"]})
    doc = {
        "id": doc_id,
        "filename": filename,
        "path": rel_path,
        "doc_type": doc_type,
        "chapter_id": chapter_id,
        "unit": unit,
        "n_pages": len(extracted["pages"]),
        "n_chars": sum(len(p) for p in extracted["pages"]),
        "uploaded_at": now_iso(),
        "analysis": None,
        "figure_pages": figure_pages(content) if doc_type in ("folien", "skript", "uebung", "loesung") else [],
    }
    data["documents"].append(doc)
    save_module(module_id)
    return doc


IMAGE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp",
               "gif": "image/gif"}


def add_file(module_id: str, filename: str, content: bytes, doc_type: str, chapter_id: str | None,
             unit: str | None) -> dict:
    """PDF (mit Textextraktion) oder Foto (z. B. handschriftliche Lösung) einer Einheit hinzufügen."""
    ext = Path(filename).suffix.lower().lstrip(".")
    if ext not in IMAGE_TYPES:
        return add_document(module_id, filename, content, doc_type, chapter_id, unit=unit)
    data = load_module(module_id)
    doc = {"id": new_id(), "filename": filename, "path": save_upload(module_id, filename, content, "images"),
           "doc_type": doc_type, "chapter_id": chapter_id, "unit": unit, "kind": "image",
           "mime": IMAGE_TYPES[ext], "n_pages": 0, "n_chars": 0, "uploaded_at": now_iso(), "analysis": None}
    data["documents"].append(doc)
    save_module(module_id)
    return doc


def set_document_pages(doc: dict, pages: list[str], method: str) -> None:
    """Ersetzt den gespeicherten Text eines Dokuments (z. B. durch die genaue KI-Lesung mit Formeln)."""
    _write_json(TEXT_DIR / f"{doc['id']}.json", {"pages": pages, "method": method})
    doc["n_chars"] = sum(len(p) for p in pages)
    doc["text_source"] = method


def get_document_pages(doc: dict) -> list[str]:
    return _read_json(TEXT_DIR / f"{doc['id']}.json", {"pages": []}).get("pages", [])


def get_document_text(doc: dict, with_page_markers: bool = True, label: str = "Seite") -> str:
    pages = get_document_pages(doc)
    if not with_page_markers:
        return "\n\n".join(pages)
    return "\n\n".join(f"--- {label} {i} ---\n{text}" for i, text in enumerate(pages, start=1))


def delete_document(module_id: str, doc_id: str) -> None:
    data = load_module(module_id)
    for doc in list(data["documents"]):
        if doc["id"] == doc_id:
            delete_data_file(doc.get("path"))
            (TEXT_DIR / f"{doc_id}.json").unlink(missing_ok=True)
            cloud_sync.notify_changed(TEXT_DIR / f"{doc_id}.json")
            data["documents"].remove(doc)
    save_module(module_id)


def documents_of(module_data: dict, doc_types: tuple[str, ...] | None = None,
                 chapter_id: str | None = None) -> list[dict]:
    docs = module_data["documents"]
    if doc_types:
        docs = [d for d in docs if d["doc_type"] in doc_types]
    if chapter_id:
        docs = [d for d in docs if d.get("chapter_id") == chapter_id]
    return docs


# ---------------------------------------------------------------------------
# Notizen, Formeln, Karten
# ---------------------------------------------------------------------------

def get_notes(module_data: dict, chapter_id: str) -> dict:
    notes = module_data["notes"].setdefault(chapter_id, {})
    for field in ("text", "emphasized", "briefly", "examples", "pitch"):
        notes.setdefault(field, "")
    notes.setdefault("images", [])
    return notes


def add_formulas(module_id: str, formulas: list[dict], source: str, chapter_id: str | None = None) -> int:
    """Fügt Formeln hinzu (Duplikate anhand des normalisierten LaTeX werden übersprungen)."""
    data = load_module(module_id)

    def norm(latex: str) -> str:
        return re.sub(r"\s+", "", latex or "")

    existing = {norm(f["latex"]) for f in data["formulas"]}
    added = 0
    for f in formulas:
        latex = (f.get("latex") or "").strip()
        if not latex or norm(latex) in existing:
            continue
        data["formulas"].append({
            "id": new_id(),
            "name": (f.get("name") or "Formel").strip(),
            "latex": latex,
            "explanation": (f.get("explanation") or "").strip(),
            "chapter_id": f.get("chapter_id") or chapter_id,
            "source": source,
            "page": f.get("page"),
        })
        existing.add(norm(latex))
        added += 1
    save_module(module_id)
    return added


def suggest_formulas(module_id: str, formulas: list[dict], source: str, chapter_id: str | None = None) -> int:
    """Legt Formeln als Vorschläge ab – sie landen erst nach deiner Prüfung in der Formelsammlung."""
    data = load_module(module_id)
    inbox = data.setdefault("formula_inbox", [])

    def norm(latex: str) -> str:
        return re.sub(r"\s+", "", latex or "")

    known = {norm(f["latex"]) for f in data["formulas"]} | {norm(f["latex"]) for f in inbox}
    added = 0
    for f in formulas:
        latex = (f.get("latex") or "").strip()
        if not latex or norm(latex) in known:
            continue
        inbox.append({"id": new_id(), "name": (f.get("name") or "Formel").strip(), "latex": latex,
                      "explanation": (f.get("explanation") or "").strip(),
                      "chapter_id": f.get("chapter_id") or chapter_id, "source": source, "page": f.get("page")})
        known.add(norm(latex))
        added += 1
    save_module(module_id)
    return added


# ---------------------------------------------------------------------------
# To-dos
# ---------------------------------------------------------------------------

def _mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


def load_todos() -> dict:
    """Erledigt-Stand. Hat eine andere Sitzung (zweites Gerät, alter Tab) die Datei inzwischen geändert, wird neu
    gelesen – sonst würde ein veralteter Stand beim nächsten Speichern fremde Häkchen überschreiben."""
    mtime = _mtime(TODOS_PATH)
    if "_todos" not in st.session_state or st.session_state.get("_todos_mtime") != mtime:
        st.session_state["_todos"] = _read_json(TODOS_PATH, {})
        st.session_state["_todos_mtime"] = mtime
    return st.session_state["_todos"]


def save_todos() -> None:
    _write_json(TODOS_PATH, load_todos_cached())
    st.session_state["_todos_mtime"] = _mtime(TODOS_PATH)


def load_todos_cached() -> dict:
    """Stand dieser Sitzung (inkl. noch nicht gespeicherter Änderungen)."""
    if "_todos" not in st.session_state:
        return load_todos()
    return st.session_state["_todos"]


def _merge_into(state: dict, old: dict) -> dict:
    added = {"done": 0, "parked": 0, "prio": 0}
    for key, value in old.items():
        if not key.startswith("_") and value is True and not state.get(key):
            state[key] = True
            added["done"] += 1
    for field, label in (("_parked", "parked"), ("_prio", "prio")):
        for key, value in (old.get(field) or {}).items():
            if key not in (state.get(field) or {}) and not state.get(key):
                state.setdefault(field, {})[key] = value
                added[label] += 1
    return added


def todo_merge_preview(old: dict) -> dict:
    """Was eine frühere Version ergänzen würde (ohne zu speichern)."""
    return _merge_into(copy.deepcopy(load_todos()), old)


def merge_todos(old: dict) -> dict:
    """Erledigt-/Zurückgestellt-Stand einer früheren Version ergänzen (nichts wird entfernt)."""
    added = _merge_into(load_todos(), old)
    save_todos()
    return added


# ---------------------------------------------------------------------------
# Weitere Datenbereiche (Podcasts, Klausur-Lernplan, Erinnerungen)
# ---------------------------------------------------------------------------

def load_extra(name: str) -> dict:
    """Lädt data/<name>.json (z. B. podcasts, exam_plan) und hält es im Sitzungsspeicher."""
    key, path = f"_extra_{name}", DATA_DIR / f"{name}.json"
    with _SHARED_LOCK:
        shared = _shared_get(path, key)
        if shared is not None:
            return shared
        if key not in st.session_state or path.exists():
            st.session_state[key] = _read_json(path, {})
            _shared_put(path, st.session_state[key])
        return st.session_state[key]


def save_extra(name: str) -> None:
    _save_shared(DATA_DIR / f"{name}.json", load_extra(name))


def update_document(module_id: str, doc_id: str, new_module_id: str, doc_type: str, unit: str | None,
                    chapter_id: str | None) -> None:
    """Zuordnung einer Datei ändern – auch in ein anderes Modul (Datei und Text bleiben, wo sie sind)."""
    source = load_module(module_id)
    doc = next((d for d in source["documents"] if d["id"] == doc_id), None)
    if doc is None:
        return
    if doc_type in ("uebung", "loesung", "eigene_loesung", "altklausur"):
        doc["analysis"] = None  # Folien-Zusammenfassung passt nicht mehr
    doc.update({"doc_type": doc_type, "unit": unit, "chapter_id": chapter_id})
    if new_module_id != module_id:
        source["documents"].remove(doc)
        load_module(new_module_id)["documents"].append(doc)
        save_module(new_module_id)
    save_module(module_id)
