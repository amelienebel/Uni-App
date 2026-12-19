"""Teil 2, Etappe 3: Analyse einlesen (ohne KI) – Prioritäten je Minithema, Themenblöcke, Übungsaufgaben.

Quelle: die Word-Datei der Analyse (Tabellen direkt gelesen) oder eingefügter Text (Markdown-Tabellen, Tabulator,
„|“ oder mehrere Leerzeichen als Trenner). Erkannt werden drei Tabellen am Kopf:
1. Minithemen: Vorlesung | MT-Nummer(n) | Thema | Themenblock | Teilthema | Priorität | Beleg
2. Themenblöcke: Themenblock | Klausurpunkte | Häufigkeit | Teilthemen
3. Übungsaufgaben: Blatt | Aufgabe | MT-Nummer(n) | Klausurnähe | Empfehlung | Grund | Beleg

`preview` rechnet alles durch und speichert nichts. `apply` übernimmt nur die ausgewählten Minithemen und ändert nur
die Analyse-Priorität (nie die eigene). Der Import lässt sich jederzeit wiederholen.
"""

from __future__ import annotations

import io
import re
from collections import Counter

from utils import points, topics

DASH = r"[-–—]"
PRIO_RE = re.compile(r"^\s*(?:prio(?:rität)?\s*)?([123])\b|^\s*(streichen|raus)\b", re.I)
STOP = {"und", "oder", "der", "die", "das", "von", "mit", "für", "bei", "im", "in", "zu", "zur", "zum", "den", "dem",
        "des", "ein", "eine", "einer", "nicht", "nur", "auch", "z", "b", "bzw", "vs", "als", "auf", "über"}


# ---------------------------------------------------------------------------
# Tabellen lesen
# ---------------------------------------------------------------------------

def docx_tables(raw: bytes) -> tuple[list[list[list[str]]], str]:
    """Tabellen (Zeilen × Zellen) und Fließtext einer Word-Datei."""
    import docx

    doc = docx.Document(io.BytesIO(raw))
    tables = [[[c.text.strip() for c in row.cells] for row in t.rows] for t in doc.tables]
    return tables, "\n".join(p.text for p in doc.paragraphs if p.text.strip())


def _split(line: str) -> list[str]:
    if "|" in line:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
    elif "\t" in line:
        cells = [c.strip() for c in line.split("\t")]
    else:
        cells = [c.strip() for c in re.split(r"\s{2,}", line.strip())]
    return cells


def text_tables(text: str) -> list[list[list[str]]]:
    """Tabellen aus eingefügtem Text: Blöcke aufeinanderfolgender Zeilen mit mindestens 3 Zellen."""
    tables, cur = [], []
    for line in (text or "").splitlines():
        if re.fullmatch(r"\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*", line):
            continue  # Markdown-Trennzeile
        cells = _split(line) if line.strip() else []
        if len(cells) >= 3:
            cur.append(cells)
        elif cur:
            tables.append(cur)
            cur = []
    if cur:
        tables.append(cur)
    return tables


def _kind(header: list[str]) -> str | None:
    h = [c.lower() for c in header]
    joined = " ".join(h)
    if h and h[0].startswith("themenblock") and "klausurpunkte" in joined:
        return "blocks"
    if h and h[0].startswith("blatt") and "aufgabe" in joined:
        return "tasks"
    if h and (h[0] in ("v", "vl") or h[0].startswith("vorlesung")) and "mt" in joined \
            and ("priorität" in joined or "prio" in joined):
        return "mts"
    return None


def classify(tables: list[list[list[str]]]) -> dict[str, list[list[str]]]:
    """Die drei bekannten Tabellen heraussuchen (Kopfzeile entfernt); weitere Tabellen werden ignoriert."""
    out: dict[str, list[list[str]]] = {"mts": [], "blocks": [], "tasks": []}
    for t in tables:
        if not t:
            continue
        kind = _kind(t[0])
        if kind:
            out[kind] += [r for r in t[1:] if any(c.strip() for c in r)]
    return out


# ---------------------------------------------------------------------------
# Zellen deuten
# ---------------------------------------------------------------------------

def parse_prio(cell: str) -> str | None:
    m = PRIO_RE.search(cell or "")
    if not m:
        return None
    return m.group(1) or "streichen"


def lecture_nr(cell: str) -> int | None:
    m = re.match(r"\s*(?:V|VL|Vorlesung)?\s*0*(\d+)", cell or "", re.I)
    return int(m.group(1)) if m else None


def numbers(text: str) -> list[str]:
    """„1, 3, 5–11, 12a“ → ["1", "3", "5", …, "11", "12a"]."""
    out = []
    for part in re.split(r"[,/]|\bund\b", text):
        part = part.strip()
        m = re.fullmatch(rf"(\d+)\s*{DASH}\s*(\d+)", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a <= b <= a + 200:
                out += [str(i) for i in range(a, b + 1)]
            continue
        m = re.fullmatch(r"(\d+[a-z]?)", part)
        if m:
            out.append(m.group(1))
    return out


def mt_refs(text: str, default_lec: int | None) -> list[tuple[int, str]]:
    """„1–4; V6 19–24“ bzw. „V3 MT 25, 33; V2 MT 56“ → [(Vorlesung, MT-Nummer)]. „[kein MT]“ → []."""
    refs = []
    for part in re.split(r";", text or ""):
        part = part.strip().strip("[]").strip()
        if not part or re.search(r"kein\s*MT", part, re.I):
            continue
        lec = default_lec
        m = re.match(r"(?:V|VL)\s*0*(\d+)\s*(.*)$", part, re.I)
        if m:
            lec, part = int(m.group(1)), m.group(2)
        part = re.sub(r"^\s*MT\s*", "", part, flags=re.I)
        if lec is None:
            continue
        refs += [(lec, n) for n in numbers(part)]
    return refs


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-zäöüß0-9ℝⁿ]+", (text or "").lower()) if len(w) > 2 and w not in STOP}


def name_matches(analysis_name: str, app_title: str) -> bool:
    """Grober Vergleich: mindestens ein gemeinsames Wort (Wortanfang, mind. 4 Buchstaben, z. B. „Stetigkeit“ ~
    „stetig“)."""
    a, b = _words(analysis_name), _words(app_title)
    if not a or not b:
        return False
    for x in a:
        for y in b:
            if x == y or (len(x) >= 4 and len(y) >= 4 and (x.startswith(y[:5]) or y.startswith(x[:5]))):
                return True
    return False


def parse_points(cell: str) -> float | None:
    m = re.match(r"\s*(\d+(?:[.,]\d+)?)", cell or "")
    return float(m.group(1).replace(",", ".")) if m else None


def parse_freq(cell: str) -> tuple[int, int] | None:
    m = re.search(r"neu\s*(\d+)\s*von\s*(\d+)", cell or "", re.I)
    return (int(m.group(1)), int(m.group(2))) if m else None


# ---------------------------------------------------------------------------
# Vorschau (eine Zeile je Analyse-Verweis) und bearbeitbarer Entwurf
# ---------------------------------------------------------------------------

def _lectures(cfg: dict, module_id: str, data: dict) -> dict[int, dict]:
    from utils import sessions

    return {lec["nr"]: lec for lec in sessions.lectures(cfg, module_id, data)}


def preview(cfg: dict, module_id: str, data: dict, tables: dict[str, list[list[str]]]) -> dict:
    """Alles durchrechnen, nichts übernehmen. Ergebnis ist reines JSON (kann als Entwurf gespeichert werden).
    items: je Verweis einer Analysezeile {key, lec_nr, nr, analysis_name, prio, block, teilthema, beleg, row, mt_id,
    status}: status ok (Name passt) / name (Name weicht ab) / missing (kein Minithema mit der Nummer) / block
    (Minithema ohne eigene Zeile: häufigste Priorität des Blocks der nächstgelegenen Zeile)."""
    from utils.storage import now_iso

    lecs = _lectures(cfg, module_id, data)
    numbered = {nr: topics.by_nr(data, lec["id"]) for nr, lec in lecs.items()}
    items, unreadable = [], []
    contained: set[int] = set()  # Vorlesungen, die die Datei enthält (Spalte V) – nur sie werden vervollständigt
    for i, row in enumerate(tables.get("mts", []), start=1):
        cells = row + [""] * (7 - len(row))
        lec = lecture_nr(cells[0])
        prio = parse_prio(cells[5])
        refs = mt_refs(cells[1], lec)
        if lec is None or prio is None or not refs:
            unreadable.append(" | ".join(row))
            continue
        contained.add(lec)
        for ref_lec, nr in refs:
            mt = numbered.get(ref_lec, {}).get(nr)
            status = "missing" if not mt else "ok" if name_matches(cells[2], mt["title"]) else "name"
            items.append({"key": f"r{i}:{ref_lec}:{nr}", "lec_nr": ref_lec, "nr": nr, "prio": prio,
                          "analysis_name": cells[2].strip(), "block": cells[3].strip(), "teilthema": cells[4].strip(),
                          "beleg": cells[6].strip(), "row": i, "mt_id": mt["id"] if mt else None, "status": status})
    found = [it for it in items if it["mt_id"]]
    hit_ids = {it["mt_id"] for it in found}
    block_prios: dict[str, Counter] = {}
    for it in found:
        block_prios.setdefault(it["block"], Counter())[it["prio"]] += 1
    analysed = sorted({it["lec_nr"] for it in found})
    for lec_nr in sorted(contained & set(analysed)):  # „ohne Zeile“ nur in Vorlesungen der Datei
        lec_items = [it for it in found if it["lec_nr"] == lec_nr]
        for nr, mt in numbered.get(lec_nr, {}).items():
            if mt["id"] in hit_ids or mt.get("excluded"):
                continue
            near = min(lec_items, key=lambda it: abs(topics._nr_key(it["nr"])[0] - topics._nr_key(nr)[0]))
            counts = block_prios.get(near["block"]) or Counter({"2": 1})
            prio = sorted(counts.items(), key=lambda kv: (-kv[1], points.PRIOS.index(kv[0])))[0][0]
            items.append({"key": f"b:{mt['id']}", "lec_nr": lec_nr, "nr": nr, "prio": prio, "analysis_name": "",
                          "block": near["block"], "teilthema": "", "beleg": "", "row": None, "mt_id": mt["id"],
                          "status": "block"})
    items.sort(key=lambda it: (it["lec_nr"], topics._nr_key(it["nr"]), it["row"] or 0))
    blocks = {}
    for row in tables.get("blocks", []):
        cells = row + [""] * (4 - len(row))
        if cells[0].strip():
            blocks[cells[0].strip()] = {"klausurpunkte": parse_points(cells[1]), "punkte_text": cells[1].strip(),
                                        "haeufigkeit": cells[2].strip(), "freq": parse_freq(cells[2]),
                                        "teilthemen": cells[3].strip()}
    tasks = []
    for row in tables.get("tasks", []):
        cells = row + [""] * (7 - len(row))
        if not cells[0].strip():
            continue
        tasks.append({"blatt": cells[0].strip(), "aufgabe": cells[1].strip(), "mts": cells[2].strip(),
                      "refs": [f"{lec}:{nr}" for lec, nr in mt_refs(cells[2], None)],
                      "naehe": cells[3].strip(), "empfehlung": cells[4].strip(), "grund": cells[5].strip(),
                      "beleg": cells[6].strip()})
    in_file = sorted(contained | set(analysed))
    not_analysed = sorted(nr for nr, lec in lecs.items() if nr not in in_file and topics.minitopics(data, lec["id"]))
    prose = tables.get("prose") or ""
    old_prose = ((data.get("analysis_prose") or {}).get("text") or "").strip()
    return {"items": items, "unreadable": unreadable, "blocks": blocks, "tasks": tasks, "analysed": in_file,
            "contained": sorted(contained), "not_analysed": not_analysed, "created_at": now_iso(), "prose": prose,
            "prose_changed": bool(prose.strip()) and prose.strip() != old_prose,
            "partial": bool(not_analysed)}


def default_take(item: dict) -> bool:
    """Vorausgewählt nur Zeilen mit passendem Namen (Abweichungen, fehlende und Block-Ableitungen erst nach Prüfung)."""
    return item["status"] == "ok"


IGNORE = "ignore"


def new_draft(pv: dict) -> dict:
    """Klausurprofil: bei einer vollständigen Datei mit neuem Fließtext vorausgewählt, bei einer Teildatei nicht
    (die Vorschau fragt)."""
    return {"pv": pv, "edits": {}, "winners": {},
            "update_profile": bool(pv.get("prose_changed")) and not pv.get("partial")}


BLOCK_FIELDS = ("klausurpunkte", "punkte_text", "haeufigkeit", "freq")


def block_changes(data: dict, pv: dict) -> list[dict]:
    """Je Block der Datei: {name, kind: neu/geändert/gleich, old, new} (Klausurpunkte und Häufigkeit)."""
    old = data.get("blocks") or {}
    out = []
    for name, b in (pv.get("blocks") or {}).items():
        if name not in old:
            out.append({"name": name, "kind": "neu", "old": None, "new": b})
        elif any(old[name].get(f) != b.get(f) for f in ("punkte_text", "haeufigkeit")):
            out.append({"name": name, "kind": "geändert", "old": old[name], "new": b})
        else:
            out.append({"name": name, "kind": "gleich", "old": old[name], "new": b})
    return out


def sheets_in(pv: dict) -> list[str]:
    return list(dict.fromkeys(t["blatt"] for t in pv.get("tasks") or []))


def rows(draft: dict, data: dict) -> list[dict]:
    """Zeilen mit allen Änderungen der Nutzerin: take, prio, mt_id, block, marked, ignored, changed (von ihr
    geändert), prio_changed, conflict (mehrere übernommene Zeilen für dasselbe Minithema), wins (diese Zeile gilt),
    old (bisherige Analyse-Priorität), own (eigene Priorität des Ziel-Minithemas)."""
    out = []
    for it in draft["pv"]["items"]:
        e = draft["edits"].get(it["key"], {})
        mt_id = e.get("mt_id", it["mt_id"])
        ignored = mt_id == IGNORE
        prio = e.get("prio", it["prio"])
        block = e.get("block", it["block"])
        take = bool(e.get("take", default_take(it))) and not ignored and bool(mt_id)
        target = None if ignored else mt_id
        pe = points.prio_entry(data, target) if target else {}
        out.append({**it, "take": take, "prio_now": prio, "mt_now": target, "block_now": block, "ignored": ignored,
                    "marked": bool(e.get("marked")), "prio_changed": prio != it["prio"],
                    "changed": prio != it["prio"] or mt_id != it["mt_id"] or block != it["block"],
                    "old": pe.get("analysis"), "own": pe.get("own"), "conflict": False, "wins": take})
    groups: dict[str, list[dict]] = {}
    for r in out:
        if r["take"]:
            groups.setdefault(r["mt_now"], []).append(r)
    for mt_id, group in groups.items():
        if len(group) < 2:
            continue
        chosen = draft["winners"].get(mt_id)
        if chosen not in {r["key"] for r in group}:  # Voreinstellung: die höhere Priorität
            chosen = min(group, key=lambda r: points.PRIOS.index(r["prio_now"]))["key"]
        for r in group:
            r["conflict"] = True
            r["wins"] = r["key"] == chosen
    return out


def edit(draft: dict, key: str, **values) -> None:
    draft["edits"].setdefault(key, {}).update(values)


def set_winner(draft: dict, mt_id: str, key: str) -> None:
    draft["winners"][mt_id] = key


def load_draft(data: dict) -> dict | None:
    return data.get("analysis_draft")


def save_draft(module_id: str, draft: dict | None) -> None:
    """Zwischenspeicher der Vorschau (gilt nirgends, bis „Übernehmen“) – bleibt beim Verlassen der Seite erhalten."""
    from utils.storage import load_module, now_iso, save_module

    data = load_module(module_id)
    if draft is None:
        data.pop("analysis_draft", None)
    else:
        draft["updated_at"] = now_iso()
        data["analysis_draft"] = draft
    save_module(module_id)


def apply(module_id: str, draft: dict, with_blocks: bool = True) -> int:
    """Übernehmen: je Minithema die geltende Zeile. Analyse-Priorität = Wert aus der Analyse; hat die Nutzerin die
    Priorität in der Vorschau geändert, wird ihr Wert ihre eigene Priorität (ein späterer Import ändert sie nie).
    Vorher ein Backup; danach ist der Entwurf weg. Gibt die Zahl übernommener Minithemen zurück."""
    from datetime import datetime

    from utils import migration
    from utils.storage import load_module, now_iso, save_module

    migration.make_backup(f"vor-analyse-{module_id}_{datetime.now():%Y-%m-%d_%H%M%S}",
                          reason="Backup vor dem Import der Analyse (Teil 2)")
    data = load_module(module_id)
    store = data.setdefault("priority", {})
    stamp = now_iso()
    n = 0
    all_rows = rows(draft, data)
    themes: dict[str, list[str]] = {}  # alle Teilthemen/Namen je Minithema (Hinweis „zu groß“ beim Teilen)
    for r in all_rows:
        if r["take"] and r["mt_now"] and not r["ignored"]:
            t = r.get("analysis_name") or r.get("teilthema")
            if t and t not in themes.setdefault(r["mt_now"], []):
                themes[r["mt_now"]].append(t)
    for r in all_rows:
        if not (r["take"] and r["wins"]):
            continue
        entry = store.setdefault(r["mt_now"], {})
        entry.update({"analysis": r["prio"], "source": "analyse", "block": r["block_now"], "teilthema": r["teilthema"],
                      "beleg": r["beleg"], "analysis_name": r["analysis_name"], "from_block": r["status"] == "block",
                      "imported_at": stamp, "themes": themes.get(r["mt_now"], [])})
        if r["prio_changed"]:
            entry.update({"own": r["prio_now"], "own_from_import": stamp})
        n += 1
    pv = draft["pv"]
    if with_blocks and pv["blocks"]:  # neue Blöcke ergänzen, bestehende: Klausurpunkte/Häufigkeit aus der Datei
        blocks = data.setdefault("blocks", {})
        for name, b in pv["blocks"].items():
            cur = blocks.setdefault(name, {})
            cur.update({f: b.get(f) for f in BLOCK_FIELDS})
            if b.get("teilthemen") or "teilthemen" not in cur:
                cur["teilthemen"] = b.get("teilthemen", "")
    if pv["tasks"]:  # nur Blätter aus der Datei ersetzen; eigene Wahl im 2. Durchgang steht woanders und bleibt
        sheets = set(sheets_in(pv))
        data["analysis_tasks"] = [t for t in data.get("analysis_tasks") or [] if t.get("blatt") not in sheets] \
            + pv["tasks"]
    if draft.get("update_profile") and (pv.get("prose") or "").strip():  # Fließtext → Klausurprofil
        data["analysis_prose"] = {"text": pv["prose"], "updated_at": stamp}
    data.setdefault("analysis_imports", []).append({"at": stamp, "taken": n, "items": len(pv["items"])})
    data.pop("analysis_draft", None)
    save_module(module_id)
    return n


def block_names(data: dict, draft: dict) -> list[str]:
    names = list((draft["pv"].get("blocks") or {}).keys()) + list((data.get("blocks") or {}).keys())
    names += [it["block"] for it in draft["pv"]["items"] if it["block"]]
    return list(dict.fromkeys(n for n in names if n))


# ---------------------------------------------------------------------------
# Themenblöcke: Klausuranteil
# ---------------------------------------------------------------------------

MIN_SHARE = 0.02  # Blöcke ohne Klausurpunkte kommen selten, aber nicht nie dran


def block_shares(data: dict) -> dict[str, float]:
    """Klausuranteil je Block: Klausurpunkte / Summe. Fehlen Punkte, schätzt „neu n von m“ × mittlere Punkte."""
    blocks = data.get("blocks") or {}
    known = [b["klausurpunkte"] for b in blocks.values() if b.get("klausurpunkte") is not None]
    avg = sum(known) / len(known) if known else 1.0
    raw = {}
    for name, b in blocks.items():
        if b.get("klausurpunkte") is not None:
            raw[name] = b["klausurpunkte"]
        elif b.get("freq"):
            n, m = b["freq"]
            raw[name] = avg * n / m if m else 0.0
        else:
            raw[name] = avg
    total = sum(raw.values()) or 1.0
    return {k: max(MIN_SHARE, v / total) for k, v in raw.items()}


def block_of(data: dict, mt: dict) -> str | None:
    return points.prio_entry(data, mt["id"]).get("block") or None
