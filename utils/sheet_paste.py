"""Teil 2, Etappe 3 (3.9): Rückmeldung zum Übungsblatt aus dem Chat einfügen, je Durchgang getrennt.

Zeilen „Lief gut / Ging so / Lief schlecht“ mit Aufgabe, [V2 MT 45, V7 MT 3], Thema/Fehler, Grund und Hilfe (keine,
Rückfrage, Hinweis, Beispiel, nächster Schritt, Lösung). Stufe: sicher = „Lief gut“ und keine Hilfe; mittel = „Ging so“
oder nur Rückfrage/Hinweis; unsicher = „Lief schlecht“ oder Beispiel/nächster Schritt/Lösung; die niedrigere gewinnt,
fehlende Hilfe = mittel. Die Nummern übernimmt die App direkt; nur Zeilen ohne Nummer bzw. mit [kein MT] ordnet Haiku zu
(in der Vorschau markiert). Gespeichert in data["sheet_paste"][<blatt> bzw. <blatt>#2] = {text, updated_at, edits,
draft, ai, mapped_at, replaced_flags}. Wirkung: exercise_flags (gut/mittel/schlecht) mit der Kennung des Durchgangs,
Aufgaben je Minithema (exercise_hits) aus diesen Zeilen und der Aufgabentabelle der Analyse. Die alten drei Felder
bleiben unverändert gespeichert."""

from __future__ import annotations

import re
from datetime import date

from utils import ai, mastery, topics
from utils.analysis_import import mt_refs
from utils.storage import load_module, now_iso, save_module

KINDS = (("lief schlecht", "schlecht"), ("ging so", "mittel"), ("lief gut", "gut"))
KIND_LABELS = {"gut": "Lief gut", "mittel": "Ging so", "schlecht": "Lief schlecht"}
STAGES = ("unsicher", "mittel", "sicher")            # niedrig → hoch
STAGE_LABELS = {"sicher": "sicher", "mittel": "mittel", "unsicher": "unsicher"}
STAGE_KIND = {"sicher": "gut", "mittel": "mittel", "unsicher": "schlecht"}  # → exercise_flags
KIND_STAGE = {"gut": "sicher", "mittel": "mittel", "schlecht": "unsicher"}
HELP = (("nächster schritt", "unsicher"), ("naechster schritt", "unsicher"), ("lösung", "unsicher"),
        ("loesung", "unsicher"), ("beispiel", "unsicher"), ("rückfrage", "mittel"), ("rueckfrage", "mittel"),
        ("hinweis", "mittel"), ("keine", "sicher"), ("kein", "sicher"), ("ohne", "sicher"))
_TASK_RE = re.compile(r"\b(?:Aufgabe|Aufg\.?|A)\s*(\d+[a-z]?(?:\s*\)?\s*[a-z]\)?)?)", re.I)
_REF_RE = re.compile(r"\[([^\]]*)\]")


def store_key(ex: dict, rnd: int = 1) -> str:
    return ex["id"] if rnd == 1 else f"{ex['id']}#2"


def entry(data: dict, ex: dict, rnd: int = 1) -> dict:
    return (data.get("sheet_paste") or {}).get(store_key(ex, rnd)) or {}


def has_paste(data: dict, ex: dict, rnd: int = 1) -> bool:
    return bool((entry(data, ex, rnd).get("text") or "").strip())


def _lower(text: str) -> str:
    return (text or "").lower()


def line_kind(line: str) -> str | None:
    s = _lower(line)
    for word, kind in KINDS:
        if word in s:
            return kind
    return None


def help_stage(line: str) -> tuple[str | None, str]:
    """Stufe aus der Angabe „Hilfe“ (schwächste genannte Hilfe) und der gelesene Text; ohne Angabe (None, "")."""
    m = re.search(r"hilfe\s*[:=\-–]?\s*([^|·;\]]*)", line, re.I)
    if not m:
        return None, ""
    text = m.group(1).strip().rstrip(".,")
    low = _lower(text)
    found = [stage for word, stage in HELP if re.search(rf"\b{word}\b", low)]
    if not found:
        return None, text
    return min(found, key=STAGES.index), text


def stage_for(kind: str | None, help_st: str | None) -> str:
    """Feste Regel: niedrigere Stufe gewinnt; fehlende Hilfe = mittel."""
    k = KIND_STAGE.get(kind or "mittel", "mittel")
    h = help_st or "mittel"
    return min(k, h, key=STAGES.index)


def refs(text: str) -> list[tuple[int, str]]:
    """„V2 MT 45, V7 MT 3“ / „V2 MT 45, 46; V3 MT 1–3“ → [(Vorlesung, Nummer)]."""
    out: list[tuple[int, str]] = []
    for chunk in re.split(r"(?=\b(?:V|VL)\s*\d+\s*MT\b)", text or "", flags=re.I):
        out += [r for r in mt_refs(chunk.strip(" ,;"), None) if r not in out]
    return out


def task_name(line: str) -> str:
    m = _TASK_RE.search(_REF_RE.sub(" ", line))
    return ("A" + re.sub(r"[\s)]", "", m.group(1))) if m else ""


def _reason(line: str) -> str:
    s = _REF_RE.sub("", line)
    for word, _ in KINDS:
        s = re.sub(rf"\b{word}\b\s*[:–-]?", "", s, flags=re.I)
    s = re.sub(r"^\s*[-•*–|·]\s*", "", s)
    return re.sub(r"\s*[|·]\s*", " · ", s).strip(" ·:-")


def _line_key(line: str) -> str:
    return re.sub(r"\s+", " ", line.strip())


def _lectures(cfg: dict, module_id: str, data: dict) -> dict[int, dict]:
    from utils import sessions

    return {lec["nr"]: lec for lec in sessions.lectures(cfg, module_id, data)}


def parse(cfg: dict, module_id: str, data: dict, ex: dict, rnd: int = 1, text: str | None = None,
          old_names: bool | None = None) -> list[dict]:
    """Zeilen → {key, line, kind, help, help_text, stage, task, refs, mt_ids, missing, no_mt, ai, reason, edited}."""
    from utils import task_names

    if old_names is None:  # ältere Rückmeldungen erst nach Zustimmung neu lesen
        old_names = not task_names.confirmed(data, store_key(ex, rnd))
    known = {} if old_names else task_names.names(data, ex)
    item = entry(data, ex, rnd)
    text = item.get("text", "") if text is None else text
    edits = {**(item.get("edits") or {}), **(item.get("draft") or {})}
    ai_links = item.get("ai") or {}
    lecs = _lectures(cfg, module_id, data)
    numbered = {nr: topics.by_nr(data, lec["id"]) for nr, lec in lecs.items()}
    rows: list[dict] = []
    heading_kind = None
    seen: dict[str, int] = {}
    for raw in (text or "").splitlines():
        if not raw.strip():
            continue
        kind = line_kind(raw)
        bare = re.sub(r"[*#_:\s\-–]", "", _lower(raw))
        if kind and bare in {w.replace(" ", "") for w, _ in KINDS}:
            heading_kind = kind        # Überschrift „LIEF GUT:“ mit Zeilen darunter
            continue
        kind = kind or heading_kind
        if kind is None and not _REF_RE.search(raw):
            continue
        key = _line_key(raw)
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > 1:
            key = f"{key} #{seen[key]}"
        brackets = " ".join(_REF_RE.findall(raw))
        no_mt = bool(re.search(r"kein\s*MT", raw, re.I))
        found = [] if no_mt else refs(brackets or raw)
        hst, htext = help_stage(raw)
        stage = stage_for(kind, hst)
        edit = edits.get(key) or {}
        if "refs" in edit:
            found = [tuple(r) for r in edit["refs"]]
        stage = edit.get("stage") or stage
        mt_ids, missing = [], []
        for lec_nr, nr in found:
            mt = (numbered.get(lec_nr) or {}).get(nr)
            (mt_ids.append(mt["id"]) if mt else missing.append(f"V{lec_nr} MT {nr}"))
        used_ai = False
        if not found and "refs" not in edit and ai_links.get(key):
            mt_ids, used_ai = list(ai_links[key]), True
        rows.append({"key": key, "line": raw.strip(), "kind": kind, "help": hst, "help_text": htext,
                     "stage": stage, "task": task_names.read(raw, known), "refs": found, "mt_ids": mt_ids, "missing": missing,
                     "no_mt": no_mt or not found, "ai": used_ai, "reason": _reason(raw), "edited": bool(edit)})
    return rows


def save_text(module_id: str, ex: dict, rnd: int, text: str) -> None:
    from utils import task_names

    data = load_module(module_id)
    if not has_paste(data, ex, rnd):  # neue Rückmeldung: Aufgabennamen gleich richtig lesen
        task_names.confirm(data, store_key(ex, rnd))
    item = data.setdefault("sheet_paste", {}).setdefault(store_key(ex, rnd), {})
    item.update({"text": text.strip(), "updated_at": now_iso()})
    item.pop("draft", None)
    save_module(module_id)


def set_edit(module_id: str, ex: dict, rnd: int, key: str, stage: str | None = None,
             refs_: list[tuple[int, str]] | None = None) -> None:
    data = load_module(module_id)
    item = data.setdefault("sheet_paste", {}).setdefault(store_key(ex, rnd), {})
    edit = item.setdefault("draft", {}).setdefault(key, dict((item.get("edits") or {}).get(key) or {}))
    if stage is not None:
        edit["stage"] = stage
    if refs_ is not None:
        edit["refs"] = [list(r) for r in refs_]
    save_module(module_id)


def has_draft(data: dict, ex: dict, rnd: int = 1) -> bool:
    return bool(entry(data, ex, rnd).get("draft"))


def discard_draft(module_id: str, ex: dict, rnd: int = 1) -> None:
    data = load_module(module_id)
    ((data.get("sheet_paste") or {}).get(store_key(ex, rnd)) or {}).pop("draft", None)
    save_module(module_id)


def needs_apply(data: dict, ex: dict, rnd: int = 1) -> bool:
    item = entry(data, ex, rnd)
    return has_paste(data, ex, rnd) and (not item.get("mapped_at") or item.get("updated_at", "") > item["mapped_at"])


# --- Haiku nur für Zeilen ohne MT-Nummer ------------------------------------------------------

AI_PROMPT = """Ordne jede Zeile einer Rückmeldung zu einem Übungsblatt den passenden Minithemen zu (Nummern aus der
Liste, meist 1–3). Passt keins, minitopics leer lassen. Nichts erfinden.

<zeilen>
{lines}
</zeilen>

<minithemen>
{mts}
</minithemen>"""
AI_SCHEMA = ai._obj({"links": {"type": "array", "items": ai._obj({
    "line": ai._INT, "minitopics": {"type": "array", "items": ai._INT}})}})


def map_missing(cfg: dict, module_id: str, ex: dict, rnd: int = 1) -> int:
    """Zeilen ohne MT-Nummer bzw. mit [kein MT] per Haiku zuordnen (Minithemen der betroffenen Vorlesungen).
    Wirft ai.AIError. Gibt die Zahl der zugeordneten Zeilen zurück."""
    from utils import sessions

    data = load_module(module_id)
    item = entry(data, ex, rnd)
    rows = [r for r in parse(cfg, module_id, data, ex, rnd) if r["no_mt"] and not r["edited"]
            and r["key"] not in (item.get("ai") or {})]
    if not rows:
        return 0
    mts, related, names = sessions.exercise_scope(cfg, module_id, data, ex)
    if not mts:
        return 0
    result = ai.complete_json(AI_PROMPT.format(
        lines="\n".join(f"[{i}] {r['line']}" for i, r in enumerate(rows, start=1)),
        mts="\n".join(f"[{i}]{'*' if m['lecture_id'] in related else ''} {names.get(m['lecture_id'], '')} MT "
                      f"{topics.mt_nr(m)} · {m['topic']}: {m['title']}" for i, m in enumerate(mts, start=1))),
        AI_SCHEMA, max_tokens=3000, effort="low", task="check")
    data = load_module(module_id)
    store = data.setdefault("sheet_paste", {}).setdefault(store_key(ex, rnd), {}).setdefault("ai", {})
    n = 0
    for link in result.get("links", []):
        if 1 <= link["line"] <= len(rows):
            ids = [mts[k - 1]["id"] for k in sorted(set(link["minitopics"])) if 1 <= k <= len(mts)]
            store[rows[link["line"] - 1]["key"]] = ids
            n += bool(ids)
    for r in rows:  # auch „passt keins“ merken, damit nicht jedes Mal neu gefragt wird
        store.setdefault(r["key"], [])
    save_module(module_id)
    return n


# --- Aufgaben aus der Analyse ------------------------------------------------------------------

def sheet_nr(ex: dict) -> str | None:
    if ex.get("sheet_no"):  # eigenes Feld (utils/sheet_numbers.py), sonst aus dem Namen
        return ex["sheet_no"]
    m = re.search(r"(?:übungs)?blatt\s*(\d+(?:\.\d+)?)|case\s*(\d+(?:\.\d+)?)", ex.get("title", ""), re.I)
    return (m.group(1) or m.group(2)) if m else None


def analysis_tasks(data: dict, ex: dict) -> list[dict]:
    """Aufgaben dieses Blatts aus der Aufgabentabelle der Analyse."""
    nr = sheet_nr(ex)
    if nr is None:
        return []
    return [t for t in data.get("analysis_tasks") or []
            if re.sub(r"(?i)^\s*(?:übungs)?blatt\s*", "", t.get("blatt", "")).strip() == nr
            and in_part(t.get("aufgabe", ""), ex)]


def _task_nr(task: str) -> int | None:
    m = re.match(r"\s*A?(?:ufgabe)?\s*(\d+)", task or "", re.I)
    return int(m.group(1)) if m else None


def outside_ranges(task: str, ex: dict) -> bool:
    """Zusatzaufgabe eines geteilten Blatts: in keinem der Bereiche (A1–A4, A5–A9 …)."""
    part, n = ex.get("sheet_part"), _task_nr(task)
    return bool(part) and (n is None or not any(a <= n <= b for a, b in [part["range"], *part["others"]]))


def in_part(task: str, ex: dict) -> bool:
    """Gehört die Aufgabe zu diesem Teil des Blatts? Zusatzaufgaben gehören zum letzten Teil."""
    part = ex.get("sheet_part")
    if not part:
        return True
    if outside_ranges(task, ex):
        return part["last"]
    return part["range"][0] <= _task_nr(task) <= part["range"][1]


def task_mts(cfg: dict, module_id: str, data: dict, task: dict) -> list[dict]:
    lecs = _lectures(cfg, module_id, data)
    out = []
    for ref in task.get("refs") or []:
        lec_nr, nr = ref.split(":", 1)
        lec = lecs.get(int(lec_nr))
        mt = topics.by_nr(data, lec["id"]).get(nr) if lec else None
        if mt and mt not in out:
            out.append(mt)
    return out


# --- Übernehmen ---------------------------------------------------------------------------------

def apply(cfg: dict, module_id: str, ex: dict, rnd: int = 1) -> int:
    """Entwurf übernehmen und die Zeilen als Bewertung des Durchgangs speichern (ersetzt frühere Bewertungen dieses
    Blatts und Durchgangs; die vorherigen Einträge werden beim ersten Mal in replaced_flags aufbewahrt)."""
    from utils import sessions

    data = load_module(module_id)
    item = data.setdefault("sheet_paste", {}).setdefault(store_key(ex, rnd), {})
    item.setdefault("edits", {}).update(item.pop("draft", None) or {})
    rows = parse(cfg, module_id, data, ex, rnd)
    flag_id = sessions.round_exercise_id(ex, rnd)
    when = date.fromisoformat((item.get("updated_at") or now_iso())[:10])
    replaced = {}
    for mt_id, e in (data.get("mastery") or {}).items():
        old = [f for f in e.get("exercise_flags") or [] if f.get("exercise_id") == flag_id]
        if old:
            replaced[mt_id] = old
            e["exercise_flags"] = [f for f in e["exercise_flags"] if f.get("exercise_id") != flag_id]
    if replaced and "replaced_flags" not in item:
        item["replaced_flags"] = replaced
    by_id = {m["id"]: m for m in topics.minitopics(data, include_excluded=True)}
    hits: dict[str, list[str]] = {}
    n = 0
    for r in rows:
        for mt_id in r["mt_ids"]:
            mt = by_id.get(mt_id)
            if not mt:
                continue
            kind = STAGE_KIND[r["stage"]]
            mastery.apply_exercise_flag(data, mt, flag_id, kind, r["reason"], today=when)
            n += 1
            if r["task"]:
                hits.setdefault(mt_id, []).append(r["task"])
            if rnd == 2 and kind == "gut":
                for f in mastery.entry(data, mt_id)["exercise_flags"]:
                    if f.get("exercise_id") == ex["id"] and f.get("open"):
                        f["open"], f["closed_by"] = False, "2. Durchgang"
    if rnd == 1:
        for task in analysis_tasks(data, ex):
            for mt in task_mts(cfg, module_id, data, task):
                hits.setdefault(mt["id"], [])
                if task["aufgabe"] not in hits[mt["id"]]:
                    hits[mt["id"]].append(task["aufgabe"])
        if hits:
            mastery.set_exercise_hits(data, ex["id"], {k: sorted(set(v)) for k, v in hits.items()})
    item["mapped_at"] = now_iso()
    save_module(module_id)
    return n


# --- Stufe einer Aufgabe im 1. Durchgang (für den 2. Durchgang) ---------------------------------

def task_stages(cfg: dict, module_id: str, data: dict, ex: dict) -> dict[str, str]:
    """Aufgabe → schwächste Stufe aus der eingefügten Rückmeldung des 1. Durchgangs; ohne Einfügen: schwächste
    Stufe der Minithemen laut alter Zuordnung (Aufgaben je Minithema + Rückmeldung des Blatts)."""
    out: dict[str, str] = {}
    if has_paste(data, ex, 1):
        for r in parse(cfg, module_id, data, ex, 1):
            if r["task"]:
                cur = out.get(r["task"])
                out[r["task"]] = r["stage"] if cur is None else min(cur, r["stage"], key=STAGES.index)
        return out
    from utils import task_names

    known = task_names.names(data, ex) if task_names.confirmed(data, ex["id"]) else {}
    for mt_id, e in (data.get("mastery") or {}).items():
        kinds = [f["kind"] for f in e.get("exercise_flags") or [] if f.get("exercise_id") == ex["id"]
                 and f.get("kind") in KIND_STAGE]
        if not kinds:
            continue
        stage = min((KIND_STAGE[k] for k in kinds), key=STAGES.index)
        for h in e.get("exercise_hits") or []:
            if h.get("exercise_id") == ex["id"]:
                for t in h.get("tasks", []):
                    name = task_names.read(t, known) or t
                    cur = out.get(name)
                    out[name] = stage if cur is None else min(cur, stage, key=STAGES.index)
    return out
