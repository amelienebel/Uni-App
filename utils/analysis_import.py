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
# Vorschau
# ---------------------------------------------------------------------------

def _lectures(cfg: dict, module_id: str, data: dict) -> dict[int, dict]:
    from utils import sessions

    return {lec["nr"]: lec for lec in sessions.lectures(cfg, module_id, data)}


def preview(cfg: dict, module_id: str, data: dict, tables: dict[str, list[list[str]]]) -> dict:
    """Alles durchrechnen, nichts speichern.
    rows: je Minithema {mt, lec_nr, nr, prio, old, own, block, teilthema, beleg, analysis_name, matches, source_row,
    conflict, from_block}. Dazu unreadable (wörtlich), missing (Zeilen ohne passendes Minithema), blocks, tasks."""
    lecs = _lectures(cfg, module_id, data)
    numbered = {nr: topics.by_nr(data, lec["id"]) for nr, lec in lecs.items()}
    hits: dict[str, list[dict]] = {}
    unreadable, missing = [], []
    for i, row in enumerate(tables.get("mts", []), start=1):
        cells = row + [""] * (7 - len(row))
        lec = lecture_nr(cells[0])
        prio = parse_prio(cells[5])
        refs = mt_refs(cells[1], lec)
        if lec is None or prio is None or not refs:
            unreadable.append(" | ".join(row))
            continue
        for ref_lec, nr in refs:
            mt = numbered.get(ref_lec, {}).get(nr)
            if not mt:
                missing.append(f"V{ref_lec} MT {nr} ({cells[2]})")
                continue
            hits.setdefault(mt["id"], []).append({"mt": mt, "lec_nr": ref_lec, "nr": nr, "prio": prio,
                                                  "block": cells[3].strip(), "teilthema": cells[4].strip(),
                                                  "beleg": cells[6].strip(), "analysis_name": cells[2].strip(),
                                                  "source_row": i})
    rows = []
    for mt_id, found in hits.items():
        best = min(found, key=lambda h: points.PRIOS.index(h["prio"]))  # mehrere Zeilen: die höhere Priorität
        e = points.prio_entry(data, mt_id)
        rows.append({**best, "old": e.get("analysis"), "own": e.get("own"),
                     "matches": name_matches(best["analysis_name"], best["mt"]["title"]),
                     "conflict": len({h["prio"] for h in found}) > 1, "from_block": False,
                     "analysis_name": " / ".join(dict.fromkeys(h["analysis_name"] for h in found))})
    # Minithemen ohne eigene Zeile: Block der nächstgelegenen Zeile derselben Vorlesung, häufigste Priorität des Blocks
    block_prios: dict[str, Counter] = {}
    for r in rows:
        block_prios.setdefault(r["block"], Counter())[r["prio"]] += 1
    analysed = {r["lec_nr"] for r in rows}
    for lec_nr in sorted(analysed):
        lec_rows = [r for r in rows if r["lec_nr"] == lec_nr]
        for nr, mt in numbered.get(lec_nr, {}).items():
            if mt["id"] in hits or mt.get("excluded"):
                continue
            near = min(lec_rows, key=lambda r: abs(topics._nr_key(r["nr"])[0] - topics._nr_key(nr)[0]))
            counts = block_prios.get(near["block"]) or Counter({"2": 1})
            prio = sorted(counts.items(), key=lambda kv: (-kv[1], points.PRIOS.index(kv[0])))[0][0]
            e = points.prio_entry(data, mt["id"])
            rows.append({"mt": mt, "lec_nr": lec_nr, "nr": nr, "prio": prio, "block": near["block"],
                         "teilthema": "", "beleg": "", "analysis_name": "", "source_row": None,
                         "old": e.get("analysis"), "own": e.get("own"), "matches": False, "conflict": False,
                         "from_block": True})
    rows.sort(key=lambda r: (r["lec_nr"], topics._nr_key(r["nr"])))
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
    not_analysed = sorted(nr for nr, lec in lecs.items() if nr not in analysed and topics.minitopics(data, lec["id"]))
    return {"rows": rows, "unreadable": unreadable, "missing": missing, "blocks": blocks, "tasks": tasks,
            "analysed": sorted(analysed), "not_analysed": not_analysed}


def default_take(row: dict) -> bool:
    """Vorausgewählt nur Zeilen mit passendem Namen (Abweichungen und Block-Ableitungen erst nach Prüfung)."""
    return bool(row["matches"]) and not row["from_block"]


def apply(module_id: str, pv: dict, take_ids: set[str], with_blocks: bool = True) -> int:
    """Analyse-Priorität der ausgewählten Minithemen übernehmen (eigene Priorität bleibt), Blöcke und Aufgaben
    speichern. Vorher ein Backup. Gibt die Zahl übernommener Minithemen zurück."""
    from datetime import datetime

    from utils import migration
    from utils.storage import load_module, now_iso, save_module

    migration.make_backup(f"vor-analyse-{module_id}_{datetime.now():%Y-%m-%d_%H%M%S}",
                          reason="Backup vor dem Import der Analyse (Teil 2)")
    data = load_module(module_id)
    store = data.setdefault("priority", {})
    stamp = now_iso()
    n = 0
    for r in pv["rows"]:
        if r["mt"]["id"] not in take_ids:
            continue
        entry = store.setdefault(r["mt"]["id"], {})
        entry.update({"analysis": r["prio"], "source": "analyse", "block": r["block"], "teilthema": r["teilthema"],
                      "beleg": r["beleg"], "analysis_name": r["analysis_name"], "from_block": r["from_block"],
                      "imported_at": stamp})
        n += 1
    if with_blocks and pv["blocks"]:
        data["blocks"] = pv["blocks"]
    if pv["tasks"]:
        data["analysis_tasks"] = pv["tasks"]
    data.setdefault("analysis_imports", []).append({"at": stamp, "taken": n, "rows": len(pv["rows"])})
    save_module(module_id)
    return n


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
