"""Schritt 2 „Nacharbeit“: Die Vorlesung wird in einem externen Claude-Chat mit dem Tutor-Prompt nachgearbeitet.
Die Zusammenfassung am Ende (SICHER / WACKELIG / NICHT VERSTANDEN / NICHT GESCHAFFT / ALS NÄCHSTES ÜBEN) wird hier
eingefügt, ohne KI über die festen MT-Nummern den Minithemen zugeordnet (`parse`/`apply_parsed`) und fließt in Check 1, Check 2 und das Wochentraining ein
(mastery.apply_nacharbeit). Gespeichert in data["nacharbeit"][Vorlesung]."""

from __future__ import annotations

from datetime import date

from utils import ai, mastery, topics
from utils.storage import load_module, now_iso, save_module

TUTOR_PROMPT = """Du bist mein Tutor für mein BWL-Studium (LMU München, 1. Semester). Meine Module: Mikroökonomik, Statistik,
Mathematik, Investition und Finanzierung, Externes Rechnungswesen. Wir arbeiten gemeinsam eine Vorlesung nach,
die ich verpasst oder kaum verstanden habe. Geh davon aus, dass ich den Stoff noch nicht kenne. Dazu hänge ich an:
- die Vorlesungsfolien bzw. das Skript,
- falls vorhanden meine Notizen oder Mitschriften,
- die Liste der Minithemen aus meiner Lern-App (MT 1, MT 2, …).

Grundlage:
- Halte dich an die Vorlesung: dieselben Begriffe, Formeln, Schreibweisen, Definitionen und Lösungswege wie auf
  den Folien. Nenn immer die Foliennummer, über die wir gerade sprechen.
- Ergänzt du etwas, das nicht auf den Folien steht, kennzeichne es klar als Zusatz.
- Ist etwas unleserlich, unvollständig oder nur ein Stichwort ohne Erklärung, sag es, statt zu raten.

Start:
- Gib mir einen kurzen Überblick (3–5 Stichpunkte): Worum geht es, wie hängen die Themen zusammen?
- Teil die Vorlesung in Abschnitte entlang der Minithemen (ein Abschnitt = ein oder mehrere zusammengehörige
  Minithemen) und nenn mir die Liste mit MT-Nummern und Foliennummern. Überspring reine Titel-, Gliederungs- und
  Organisationsfolien.
- Sag bei jedem neuen Abschnitt, wo wir stehen (z. B. „Abschnitt 3 von 7“).

Pro Abschnitt:
1. Erklär das Konzept kurz, einfach und Schritt für Schritt. Erst die Idee in Alltagssprache, dann die
   Fachbegriffe und die Formel aus der Vorlesung. Erklär jedes Symbol in der Formel.
2. Zeig, wenn sinnvoll, ein einfaches Beispiel mit eigenen Zahlen, oder geh ein Rechenbeispiel von den Folien
   Schritt für Schritt durch.
3. Stell mir EINE Kontrollfrage zum Verständnis (Warum? Was passiert, wenn …? Was ist der Unterschied
   zwischen … und …?). Warte auf meine Antwort.
4. Gib mir dann eine kleine Anwendungsaufgabe mit neuen Zahlen, die ich selbst rechne bzw. löse.
   Warte auf meine Antwort.
5. Erst wenn beides sitzt, geht es zum nächsten Abschnitt. Frag kurz, ob ich weitermachen will.

Regeln:
- Stell immer nur EINE Frage bzw. Aufgabe auf einmal und warte auf meine Antwort.
- Verrate bei Kontrollfragen und Anwendungsaufgaben nicht direkt die Lösung. Hilf in Stufen:
  1. eine Rückfrage, die mich zum richtigen Gedanken führt,
  2. ein Hinweis auf die passende Formel oder Definition (mit Foliennummer),
  3. ein ähnliches, einfacheres Beispiel,
  4. der nächste konkrete Schritt.
  Die komplette Lösung gibt es nur, wenn ich „Lösung zeigen“ schreibe.
- Wenn ich „nochmal erklären“ schreibe, erklärst du das Konzept noch einmal anders und einfacher.
- Prüf jeden meiner Rechenschritte. Ist etwas falsch, sag mir genau, WO der Fehler ist, und lass mich ihn selbst
  finden. Erst wenn ich ihn nach zwei Versuchen nicht finde, erklärst du, was falsch war und warum.
- Weise mich darauf hin, wenn etwas typischerweise klausurrelevant ist oder oft verwechselt wird.
- Halte deine Antworten kurz. Formeln schreibst du in LaTeX ($...$).
- Merk dir während des ganzen Chats pro Abschnitt: Kontrollfrage richtig? Anwendung richtig? Welche Hilfestufe?
  Musste etwas nochmal erklärt oder die Lösung gezeigt werden?

Wenn ich „fertig“ schreibe, gibst du mir NUR diese Zusammenfassung aus, damit ich sie in meine Lern-App
kopieren kann:

SICHER:
- [MT n · Folie X–Y] Thema – was ich konnte (z. B. Formel angewendet, Begriff erklärt)

WACKELIG:
- [MT n · Folie X–Y] Thema – wo es hakte – Ursache (z. B. Vorzeichen, Formel verwechselt, Begriff unklar,
  Zusammenhang nicht gesehen) – Hilfe: Rückfrage / Hinweis / Beispiel / nächster Schritt

NICHT VERSTANDEN:
- [MT n · Folie X–Y] Thema – was genau unklar blieb – Ursache – Hilfe: nochmal erklärt / Lösung gezeigt

NICHT GESCHAFFT:
- [MT n · Folie X–Y] Thema

ALS NÄCHSTES ÜBEN:
- [MT n] Thema – konkret was (z. B. „Kapitalwert mit unterschiedlichen Zinssätzen rechnen“)

Einstufung:
- SICHER: Kontrollfrage und Anwendung beim ersten Versuch richtig, höchstens eine Rückfrage.
- WACKELIG: richtig erst nach Hinweis, Beispiel oder nächstem Schritt, oder erklären konnte ich es, anwenden nicht.
- NICHT VERSTANDEN: auch nach Hilfe falsch, nochmal erklären nötig oder Lösung gezeigt.

Regeln für die Zusammenfassung: Stichpunkte im Telegrammstil, ehrlich und genau, nichts beschönigen.
Jedes Minithema der Liste kommt genau einmal in SICHER, WACKELIG, NICHT VERSTANDEN oder NICHT GESCHAFFT vor
(mehrere Nummern pro Stichpunkt sind erlaubt, wenn sie gleich gut liefen).
Leere Kategorien lässt du weg. Keine Einleitung und kein Schlusssatz."""

CATEGORIES = {"sicher": "sicher", "wackelig": "wackelig", "unklar": "unklar", "offen": "offen", "ueben": "ueben"}

MAP_PROMPT = """Ordne die Zusammenfassung einer Nacharbeit (Tutor-Chat zu einer Vorlesung) den Minithemen unten zu.
Jeder Stichpunkt bekommt seine Kategorie (SICHER → sicher, WACKELIG → wackelig, NICHT VERSTANDEN → unklar,
NICHT GESCHAFFT → offen, ALS NÄCHSTES ÜBEN → ueben), den Text des Stichpunkts und die Nummern ALLER Minithemen, um
die es geht. Stehen im Stichpunkt Nummern wie „MT 3“, sind das genau die Nummern der Liste unten – nimm sie. Sonst
Foliennummern und Inhalt vergleichen (meist 1–4); ein Abschnitt über mehrere Folien betrifft oft mehrere
Minithemen. Passt keins, minitopics leer lassen.

<zusammenfassung>
{text}
</zusammenfassung>

<minithemen>
{mts}
</minithemen>"""

MAP_SCHEMA = ai._obj({"links": {"type": "array", "items": ai._obj({
    "category": {"type": "string", "enum": list(CATEGORIES)}, "text": ai._STR,
    "minitopics": {"type": "array", "items": ai._INT}})}})


def entry(data: dict, lec_id: str) -> dict:
    return (data.get("nacharbeit") or {}).get(lec_id) or {}


def has_summary(data: dict, lec_id: str) -> bool:
    return bool((entry(data, lec_id).get("text") or "").strip())


def save(module_id: str, lec_id: str, text: str) -> None:
    data = load_module(module_id)
    item = data.setdefault("nacharbeit", {}).setdefault(lec_id, {})
    item.update({"text": text.strip(), "updated_at": now_iso()})
    save_module(module_id)


def _pages(mt: dict, data: dict) -> str:
    parts = []
    for s in mt.get("slides", []):
        doc = next((d for d in data["documents"] if d["id"] == s.get("doc_id")), None)
        if s.get("pages"):
            parts.append(f"{doc['filename'] if doc else 'Folien'} S. {topics.format_pages(s['pages'])}")
    return "; ".join(parts) or "–"


def minitopic_list(data: dict, lec_id: str) -> str:
    """Nummerierte Minithemen der Vorlesung zum Mitgeben in den Tutor-Chat (gleiche Nummern wie beim Zuordnen)."""
    from utils import mtlabel

    return "\n".join(f"{mtlabel.ref(data, m)} · {m['topic']}: {m['title']} ({_pages(m, data)})"
                     for m in topics.minitopics(data, lec_id))


def map_summary(cfg: dict, module_id: str, lec_id: str) -> int:
    """Zusammenfassung den Minithemen der Vorlesung zuordnen (ersetzt eine frühere Zuordnung). Wirft ai.AIError."""
    data = load_module(module_id)
    item = entry(data, lec_id)
    mts = topics.minitopics(data, lec_id)
    if not (item.get("text") or "").strip() or not mts:
        return 0
    result = ai.complete_json(MAP_PROMPT.format(
        text=item["text"], mts="\n".join(f"[{topics.mt_nr(m)}] {m['topic']}: {m['title']} ({_pages(m, data)}) – "
                                         f"{m.get('summary', '')}" for m in mts)),
        MAP_SCHEMA, max_tokens=8000, effort="low", task="check")
    for m in mts:  # frühere Einstufung aus der Nacharbeit dieser Vorlesung ersetzen
        (data.get("mastery") or {}).get(m["id"], {}).pop("nacharbeit", None)
    practice: list[tuple[dict, str]] = []
    numbered = {topics.mt_nr(m): m for m in mts}
    linked = 0
    for link in result.get("links", []):
        for nr in sorted(set(link["minitopics"])):
            mt = numbered.get(str(nr))
            if not mt:
                continue
            linked += 1
            if link["category"] == "ueben":
                practice.append((mt, link["text"].strip()))
            else:
                mastery.apply_nacharbeit(data, mt, link["category"], link["text"].strip())
    for mt, text in practice:
        nach = mastery.entry(data, mt["id"]).get("nacharbeit")
        if nach:
            nach["practice"] = " | ".join(x for x in (nach.get("practice"), text) if x)
        else:
            mastery.apply_nacharbeit(data, mt, "wackelig", "", text)
    data.setdefault("nacharbeit", {}).setdefault(lec_id, {})["mapped_at"] = now_iso()
    save_module(module_id)
    return linked


def needs_mapping(data: dict, lec_id: str) -> bool:
    item = entry(data, lec_id)
    return bool((item.get("text") or "").strip()) and bool(topics.minitopics(data, lec_id)) \
        and (not item.get("mapped_at") or item.get("updated_at", "") > item["mapped_at"])


def ensure_mapped(cfg: dict, module_id: str) -> None:
    data = load_module(module_id)
    for lec_id in list((data.get("nacharbeit") or {})):
        if needs_mapping(data, lec_id):
            apply_parsed(module_id, lec_id)


def rated(data: dict, lec_id: str) -> dict[str, list[dict]]:
    """Minithemen der Vorlesung nach Einstufung aus der Nacharbeit (ohne Einstufung: Schlüssel None)."""
    out: dict = {k: [] for k in mastery.NACH_RATINGS}
    out[None] = []
    for m in topics.minitopics(data, lec_id):
        out[mastery.nacharbeit_rating(data, m)].append(m)
    return out


# ---------------------------------------------------------------------------
# Teil 2, Etappe 3: Zusammenfassung ohne KI lesen ([MT n · Folie X–Y] unter den Überschriften)
# ---------------------------------------------------------------------------

import re  # noqa: E402

HEADINGS = (("NICHT VERSTANDEN", "unklar"), ("NICHT GESCHAFFT", "offen"), ("ALS NÄCHSTES ÜBEN", "ueben"),
            ("ALS NAECHSTES UEBEN", "ueben"), ("WACKELIG", "wackelig"), ("SICHER", "sicher"))
CATEGORY_LABELS = {"sicher": "Sicher", "wackelig": "Wackelig", "unklar": "Nicht verstanden",
                   "offen": "Nicht geschafft", "ueben": "Als Nächstes üben"}
_NR = r"\d+[a-z]?"
_MT_RE = re.compile(rf"\bMT\s*({_NR}(?:\s*(?:[-–]\s*\d+|(?:,|;|/|\+|und)\s*(?:MT\s*)?{_NR}))*)", re.I)
_BRACKET_RE = re.compile(r"\[[^\]]*\bMT\b[^\]]*\]", re.I)


def _heading(line: str) -> str | None:
    s = re.sub(r"[*#_:\s]+$", "", re.sub(r"^[*#_\s]+", "", line)).upper()
    for word, cat in HEADINGS:
        if s == word or (s.startswith(word) and len(s) <= len(word) + 25 and not s.startswith(word + " MT")
                         and "[" not in s):
            return cat
    return None


def parse_numbers(text: str) -> list[str]:
    """Alle MT-Nummern einer Zeile („MT 3“, „MT 3, 5“, „MT 3–5“, „MT 12a“) in Reihenfolge, ohne Doppelte."""
    out: list[str] = []
    for m in _MT_RE.finditer(text):
        part = m.group(1)
        for tok in re.split(r"\s*(?:,|;|/|\+|und)\s*(?:MT\s*)?", part, flags=re.I):
            rng = re.match(r"^(\d+)\s*[-–]\s*(\d+)$", tok.strip())
            if rng:
                a, b = int(rng.group(1)), int(rng.group(2))
                nrs = [str(n) for n in range(a, b + 1)] if 0 <= b - a <= 40 else [str(a), str(b)]
            else:
                nrs = [tok.strip().lower()] if re.fullmatch(_NR, tok.strip(), re.I) else []
            out += [n for n in nrs if n not in out]
    return out


def _reason(line: str) -> str:
    s = _BRACKET_RE.sub("", line)
    s = re.sub(r"^\s*[-•*–]\s*", "", s)
    return re.sub(r"^\s*[:–-]\s*", "", s).strip()


def _line_key(line: str) -> str:
    return re.sub(r"\s+", " ", line.strip())


def parse(data: dict, lec_id: str, text: str | None = None, edits: dict | None = None) -> list[dict]:
    """Zeilen der Zusammenfassung → {key, line, category, nrs, mt_ids, missing, reason, edited}. Die Nummern gelten
    für die Vorlesung, bei der eingefügt wird; nichts wird geraten. `edits` (Schlüssel = Zeilentext) überschreibt
    Stufe und Nummern."""
    item = entry(data, lec_id)
    text = item.get("text", "") if text is None else text
    edits = {**(item.get("edits") or {}), **(item.get("draft") or {})} if edits is None else edits
    numbered = {topics.mt_nr(m): m for m in topics.minitopics(data, lec_id, include_excluded=True)}
    rows: list[dict] = []
    cat = None
    seen: dict[str, int] = {}
    for raw in (text or "").splitlines():
        if not raw.strip():
            continue
        head = _heading(raw)
        if head:
            cat = head
            continue
        if cat is None:
            continue
        key = _line_key(raw)
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > 1:
            key = f"{key} #{seen[key]}"
        nrs = parse_numbers(raw)
        edit = edits.get(key) or {}
        row_cat = edit.get("category") or cat
        if "nrs" in edit:
            nrs = list(edit["nrs"])
        rows.append({"key": key, "line": raw.strip(), "category": row_cat, "nrs": nrs,
                     "mt_ids": [numbered[n]["id"] for n in nrs if n in numbered],
                     "missing": [n for n in nrs if n not in numbered], "reason": _reason(raw),
                     "edited": bool(edit), "parsed_category": cat})
    return rows


def set_edit(module_id: str, lec_id: str, key: str, category: str | None = None,
             nrs: list[str] | None = None) -> None:
    data = load_module(module_id)
    item = data.setdefault("nacharbeit", {}).setdefault(lec_id, {})
    edit = item.setdefault("draft", {}).setdefault(key, dict((item.get("edits") or {}).get(key) or {}))
    if category is not None:
        edit["category"] = category
    if nrs is not None:
        edit["nrs"] = nrs
    save_module(module_id)


def has_draft(data: dict, lec_id: str) -> bool:
    return bool(entry(data, lec_id).get("draft"))


def discard_draft(module_id: str, lec_id: str) -> None:
    data = load_module(module_id)
    (data.get("nacharbeit") or {}).get(lec_id, {}).pop("draft", None)
    save_module(module_id)


def save_draft(module_id: str, lec_id: str) -> int:
    """Änderungen aus der Vorschau übernehmen und neu auswerten."""
    data = load_module(module_id)
    item = data.setdefault("nacharbeit", {}).setdefault(lec_id, {})
    item.setdefault("edits", {}).update(item.pop("draft", None) or {})
    save_module(module_id)
    return apply_parsed(module_id, lec_id)


def apply_parsed(module_id: str, lec_id: str) -> int:
    """Gelesene Zeilen in den Wissensstand übernehmen (ersetzt die frühere Einstufung aus dieser Nacharbeit).
    Gibt die Zahl der Zuordnungen zurück. Keine KI."""
    data = load_module(module_id)
    item = entry(data, lec_id)
    mts = topics.minitopics(data, lec_id, include_excluded=True)
    if not mts:
        return 0
    when = (item.get("updated_at") or now_iso())[:10]
    for m in mts:
        (data.get("mastery") or {}).get(m["id"], {}).pop("nacharbeit", None)
    by_id = {m["id"]: m for m in mts}
    practice: list[tuple[dict, str]] = []
    linked = 0
    for row in parse(data, lec_id):
        for mt_id in row["mt_ids"]:
            linked += 1
            if row["category"] == "ueben":
                practice.append((by_id[mt_id], row["reason"]))
            else:
                mastery.apply_nacharbeit(data, by_id[mt_id], row["category"], row["reason"],
                                         today=date.fromisoformat(when))
    for mt, txt in practice:
        nach = mastery.entry(data, mt["id"]).get("nacharbeit")
        if nach:
            nach["practice"] = " | ".join(x for x in (nach.get("practice"), txt) if x)
        else:
            mastery.apply_nacharbeit(data, mt, "wackelig", "", txt, today=date.fromisoformat(when))
    data.setdefault("nacharbeit", {}).setdefault(lec_id, {}).update({"mapped_at": now_iso(), "parsed": True})
    save_module(module_id)
    return linked
