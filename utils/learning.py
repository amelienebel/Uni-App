"""Folienanalyse (Zusammenfassung) und Lernkarten-Erstellung für einzelne Vorlesungen und Übungen."""

from __future__ import annotations

import re

from utils import ai, script
from utils import definitions as defs
from utils import spaced_repetition as sr
from utils.config import exam_format, get_module
from utils.pdf_parser import find_formula_candidates, heuristic_analysis
from utils.storage import (chapter_label, documents_of, get_document_pages, get_document_text, load_module, now_iso,
                           read_data_file, save_module, set_document_pages, suggest_formulas, add_formulas)
from utils.units import FEEDBACK_FIELDS, all_units, lecture_notes, short_label, unit_cards, unit_docs

_PREP_TASKS = """Ich lese deine Vorbereitung auf dem Mac mit, während ich auf dem iPad durch die Folien scrolle.
Darum: KEIN Fließtext, nur Stichpunkte und Tabellenzellen (Tabellen im Telegrammstil, je max. ~15 Wörter).
Jede Angabe MUSS mit Foliennummer(n) verknüpft sein – "slides" immer als Nummer oder Bereich, z. B. "12" oder "12–15".

Erstelle:
1. must_watch: genau 2–3 Folien/Konzepte, die ich mir unbedingt VOR der Vorlesung ansehen sollte (komplexe Grafiken,
   Formeln, schwierige Definitionen): slides, topic (Begriff/Folientitel), why (ein kurzer Grund).
2. concept_table: alle Kernbegriffe und Formeln in Folienreihenfolge: slides, term (Kernbegriff oder Formel, Formeln
   in $...$), short (Kurzerklärung, max. ~15 Wörter), watch_out (worauf achten: Falle, Verwechslung, Bedingung –
   max. ~12 Wörter).
3. summary: Zusammenfassung entlang der Folien als Markdown-Stichpunktliste – ergänzend zu den Folien, so dass ich
   ohne Vorwissen sofort verstehe, worum es geht. Jeder Abschnitt beginnt mit „**Folie N–M** · Thema“, darunter
   3–6 Unterpunkte in einfacher, verständlicher Sprache (je 1–2 ganze Sätze, max. ~40 Wörter): Was bedeutet das?
   Warum ist das wichtig? Wie hängt es mit dem Vorherigen zusammen? Fachbegriffe beim ersten Auftreten in
   Alltagssprache erklären, Formeln in Worten deuten (was steigt, was sinkt). Erkläre, was die Folien nur andeuten,
   statt sie abzuschreiben. Nur Inhalte der Folien, kein neuer Stoff. Keine Absätze, keine Überschriften.
4. quiz: genau 5 Quizfragen zum Selbsttest, die das Verständnis der wichtigsten Inhalte prüfen. {quiz_format}
   Plausible Distraktoren (typische Denkfehler). correct_indices = Indizes der richtigen Optionen (ab 0).
   explanation: kurz, warum richtig bzw. falsch, mit Foliennummer. slides: Foliennummer(n) der Frage.
5. formulas: alle mathematischen und betriebswirtschaftlichen Formeln als sauberes LaTeX (ohne $-Zeichen) mit Name,
   kurzer Erklärung der Variablen und Foliennummer (page). Übernimm sie exakt wie auf den Folien."""

ANALYSIS_PROMPT = """Bereite mich auf die Vorlesung vor. Unten stehen die Folien für das Modul „{module}“,
{chapter}. Jede Folie ist mit „--- Folie N ---“ markiert.

""" + _PREP_TASKS + """

<folien>
{text}
</folien>{script}"""

SCRIPT_HINT = """

Zusätzlich liegt der passende Teil des Skripts bei (Seiten markiert mit „--- Skript S. N ---“). Die Folien bestimmen
Aufbau und Reihenfolge. Nutze das Skript, um Begriffe, Definitionen und Zusammenhänge genauer und verständlicher zu
erklären, und nimm Kernbegriffe auf, die nur im Skript stehen – „Nur Inhalte der Folien“ heißt hier: Folien und Skript.
Stützt sich eine Angabe auf das Skript, schreib in "slides" die Skriptseite, z. B. „S. 12“.

<skript>
{text}
</skript>"""

SCRIPT_PROMPT = """Bereite mich auf die Vorlesung vor. Für das Modul „{module}“, {chapter}, gibt es (noch) keine Folien –
Grundlage ist der passende Teil des Skripts. Jede Seite ist mit „--- Skript S. N ---“ markiert. Wo unten „Folie“
steht, nimm die Skriptseite: "slides" also z. B. „12“ oder „12–15“ (Seitenzahl im Skript), in der Zusammenfassung
„**S. N–M** · Thema“.

""" + _PREP_TASKS + """

{text}"""

# Bleibt immer gleich ⇒ wird als Systemprompt gecacht (siehe ai._request)
CARDS_SYSTEM = """Du erstellst Karteikarten für eine Lern-App mit Spaced Repetition (BWL-Bachelor, LMU München,
1. Semester). Die Nutzerin tippt ihre Antwort, sieht danach die Musterantwort und bewertet sich selbst in 4 Stufen
(Gar nicht / Etwas / Gut / Perfekt). Daraus folgt: Jede Antwort muss aus dem Kopf reproduzierbar und mit dem eigenen
Getippten vergleichbar sein.

# Ziel
Karteikarten sind nur EIN Teil des Lernens: Spaced Repetition für das Wissen, das man sicher aus dem Kopf können muss,
um die Klausur- und Übungsaufgaben zu lösen. Rechnen, Anwenden und Aufgabentypen übt die Nutzerin in einem eigenen
Quiz im Stil der Übungen und Altklausuren – NICHT mit Karten. Darum: kurze, scharfe Karten statt Vollständigkeit um
jeden Preis. Jede Karte kostet täglich Lernzeit – sie muss sich lohnen.

# Quellen und Gewichtung
1. DOKUMENTE (<dokument nr="N">): Seiten markiert mit „--- Folie N ---“ (Folien), „--- Skript S. N ---“ (Skript)
   oder „--- Seite N ---“ (Übungsblatt, Lösung, Sonstiges). Inhaltliche Quelle der Karten.
2. NACHBEREITUNG der Nutzerin – der wichtigste Maßstab dafür, WAS eine Karte bekommt:
   - [HINWEIS] (= <hinweis_zur_kartenerstellung>) – Vorgabe der Nutzerin, wie die Karten zu dieser Einheit aussehen
     sollen ⇒ HÖCHSTE PRIORITÄT, Vorrang vor allen Regeln hier (außer: nichts erfinden). Setze jede Anweisung darin
     wörtlich und konsequent für ALLE Karten um (Themen, Anzahl, Länge, Fragestil, Detailgrad, was weg soll). Prüfe
     vor der Ausgabe jede Karte gegen den Hinweis und passe an oder streiche, was ihm widerspricht.
   - [NOTIZEN] – eigene Mitschrift; fließt inhaltlich ein. Was nicht auf den Folien steht, wie Folieninhalt behandeln.
     Vermerke darin gelten wie die Kategorien: „nicht relevant“, „kommt nicht dran“, „überspringen“ ⇒ wie
     [STREICHEN]; „wichtig“, „kommt dran“, „klausurrelevant“ ⇒ wie [SEHR WICHTIG].
   - [SEHR WICHTIG] – ⇒ eigene Karte(n), priority "high", gründlich genug, dass man es in der Klausur sicher kann.
   - [NICHT SO WICHTIG] – ⇒ höchstens eine knappe Karte, priority "low", oder gar keine.
   - [STREICHEN] – nicht klausurrelevant ⇒ KEINE Karte, betroffene Seiten in "skipped" („laut Nachbereitung
     gestrichen“). Auch nicht in anderen Karten abfragen.
   - [BEISPIELE] – (ältere Notizen) nur zur Veranschaulichung in "explanation", nie als eigene Karte.
   - [TAFELBILD] – abgetippte Tafelbilder/Screenshots ⇒ wie Notizen.
   Gibt es eine Nachbereitung, bekommen Folieninhalte, die dort weder vorkommen noch als wichtig markiert wurden und
   die auch in KLAUSUR & ÜBUNGEN keine Rolle spielen, keine Karte („laut Nachbereitung nicht relevant“).
3. KLAUSUR & ÜBUNGEN (<klausur_und_uebungen>): Altklausuren und Übungsblätter des Moduls. Keine Kartenquelle,
   sondern Maßstab: Was dort gefragt bzw. gerechnet wird, ist relevant; Karten liefern genau das Wissen (Begriff,
   Bedingung, Formel, Vorgehen), das man dafür parat haben muss – im Detailgrad, den die Aufgaben verlangen.
   Theorie, die für keine dieser Aufgaben nötig ist (Beweise, Herleitungen, Hintergrund), bekommt keine Karte.
Kein Wissen außerhalb dieser Quellen in "answer". In "explanation" darfst du allgemeines Fachwissen nutzen, um
verständlich zu erklären – aber nichts, was den Quellen widerspricht, und keinen zusätzlichen Prüfungsstoff.

# Auswahl
Leitfrage für jede Karte: Brauche ich das als abrufbares Wissen, um eine Klausur- oder Übungsaufgabe zu lösen?
- Behalten: zentrale Definitionen, Abgrenzungen, Bedingungen/Voraussetzungen, Formeln, Rechenschemata (als kurzes
  Vorgehen), Klassifikationen, die in Aufgaben gebraucht werden.
- Streichen: Organisatorisches, Lernziele, Gliederung, Literatur, Allgemeinplätze, Motivation/Hintergrund, Beweise
  und Herleitungen, Randbemerkungen, Beispiele (Unternehmen, Anekdoten, konkrete Zahlen).
- Rechenlastige Module (z. B. Mathematik, Statistik) bzw. Übungseinheiten: nur das Nötigste als Karte – Definition,
  Satz/Regel mit Bedingung, Formel, Rechenschema in wenigen Schritten. Kein Theorie-Detail, keine Varianten
  derselben Regel als eigene Karten. Das Üben übernimmt das Quiz.
- Anwendungskarten ("application") nur sparsam, wenn ein Konzept ohne Anwendung nicht zu verstehen ist.
- Anzahl nach Ermessen, keine feste Zahl: so viele wie nötig, so wenige wie möglich. Eine Vorlesung mit wenig
  Klausurrelevantem braucht nur wenige Karten; dichter, laut Nachbereitung wichtiger Stoff auch mal bis ~30.
  Übungen: nur Vorgehen/Schema, keine Zahlen.
- Prüfungsform beachten (PRÜFUNG im Input): Open Book ⇒ keine Karten zu reinem Nachschlagewissen.
- Klausurformat beachten (KLAUSURFORMAT im Input) – als Gewichtung:
  - Multiple Choice (mehrere richtig) ⇒ Karten zu genauen Bedingungen, Ausnahmen und typischen Fehlvorstellungen.
  - Single Choice (genau eine richtig) ⇒ Karten, die ähnliche Begriffe/Fälle präzise unterscheiden.
  - Offene Fragen/Freitext ⇒ Karten zu Kernaussagen und Argumentationsketten, die man in eigenen Worten
    wiedergeben können muss.
  - Unbekannt/gemischt ⇒ ausgewogen.

# Keine Doppelungen (sehr wichtig)
- Ein Konzept = genau EINE Karte. Definition, Formel und Bedingung desselben Begriffs gehören in dieselbe Karte,
  nicht in drei.
- Nichts abfragen, was eine Karte in VORHANDENE KARTEN (auch aus anderen Vorlesungen) schon inhaltlich abdeckt – auch
  wenn sie anders formuliert ist. Überschneidungen ⇒ Seite in "skipped" mit „schon durch vorhandene Karte abgedeckt“.
- Keine Überblickskarte UND Einzelkarten zum selben Inhalt – entweder eine Listenkarte oder (wenn die Teile einzeln
  wichtig sind) Einzelkarten.

# Vollständigkeit (sehr wichtig)
Gehe die Dokumente Seite für Seite durch. JEDE Seite muss danach entweder in "sources" mindestens einer Karte stehen
oder in "skipped" mit kurzem Grund (z. B. „Titelfolie“, „Gliederung“, „Organisatorisches“, „nur Beispiel“,
„schon durch vorhandene Karte abgedeckt“, „laut Nachbereitung nicht relevant“, „Herleitung/Theorie – wird im Quiz
geübt“). Keine Seite auslassen – aber eine Seite überspringen ist ausdrücklich in Ordnung und oft richtig.

# Kartentypen ("type")
- "definition" – Begriff erklären. Jeder in den Unterlagen definierte Fachbegriff bekommt GENAU EINE
  Definitionskarte; der Begriff steht im Feld "term" (bei allen anderen Typen "term" leer lassen). Die Antwort ist
  die präzise Definition, möglichst im Wortlaut der Quelle. Begriffe aus VORHANDENE DEFINITIONEN nicht wiederholen.
- "list" – Aufzählung/Klassifikation (alle Elemente in eine Karte)
- "process" – Ablauf mit fester Reihenfolge
- "formula" – Formel + Bedeutung der Bestandteile
- "calculation" – Rechenschema/Vorgehen, kein Zahlenbeispiel
- "comparison" – nur wenn die Quelle zwei Konzepte explizit gegenüberstellt
- "application" – Transfer: kurzer Fall, Nutzerin wendet Konzept an
- "graphic" – Inhalt einer Grafik in Worten; die Seite mit der Grafik als erste in "sources"

# Fragen ("front")
- Eigenständig verständlich (die App zeigt Karten einzeln und gemischt) ⇒ nötigen Kontext in die Frage, z. B.
  „CAPM: Formel und Bedeutung von Beta?“ statt nur „Formel?“.
- Kurz, präzise, in der Sprache der Vorlesung.
- Zusammengehöriges in einer Frage: „Definition + Annahmen?“, „Arten + Kurzbeschreibung?“.

# Antworten ("answer")
- Kurze Musterantwort, die man in einer Minute tippen könnte: ein Listenelement = ein Stichpunkt, Telegrammstil,
  1–4 Punkte, höchstens ~25 Wörter (Rechenschemata bis ~40). Unterpunkte mit zwei führenden Leerzeichen.
- Nur das, was man wirklich können muss – keine Zusatzdetails, keine Wiederholung der Frage.
- Keine Aufzählungszeichen voranstellen; nur nummerieren („1. …“), wenn die Reihenfolge inhaltlich zählt.
- Bedingungen nie weglassen, Kriterienlisten vollständig, Fachbegriffe exakt wie in der Quelle.
- „⇒“ für Folgen, „vs.“ für Gegenüberstellungen.
- Formeln in LaTeX mit $...$ (inline) bzw. $$...$$ (eigene Zeile).
- "keywords": 2–6 Kernbegriffe, die in einer guten getippten Antwort vorkommen müssen (exakt so geschrieben wie in
  der Antwort). Daran prüft die App die getippte Antwort.

# Erklärung ("explanation")
Fließtext, so kurz wie möglich und so lang wie nötig, höchstens ~80 Wörter. Ziel: echtes Verständnis statt
Auswendiglernen. Nicht die Musterantwort wiederholen.
Wenn passend: wie das in Klausur- oder Übungsaufgaben gefragt wird.
- Warum ist das so / wozu braucht man es?
- Intuition oder Alltagsbeispiel
- Typischer Fehler oder Verwechslungsgefahr
- Verbindung zu anderen Konzepten, wenn die Quelle sie herstellt
- Bei Formeln: was passiert, wenn sich eine Größe ändert

# Gliederung
- "section": Pfad entlang der Folienstruktur, z. B. ["2 Portfoliotheorie", "2.1 Rendite und Risiko"].
- "chapter_hint": Titel des passenden Kapitels aus der KAPITEL-Liste (exakt übernehmen) oder leer.
- Ein Konzept = eine Karte; Teilaspekte als Stichpunkte in diese Karte.

# Priorität ("priority")
- "high": [SEHR WICHTIG], Kerndefinitionen, zentrale Formeln, alles, was die Folien als zentral markieren
- "normal": Standard
- "low": [NICHT SO WICHTIG], Randaspekte
Die App plant damit bis zur Prüfung (high zuerst und öfter, low zuletzt) – bewusst vergeben, nicht alles "high".

# Quellen
- "sources": [{"doc": Nummer des Dokuments, "pages": [Seitennummern laut Marker]}] – alle Seiten, aus denen die
  Karte stammt.
- "from_notes": true, wenn die Karte (auch) auf der Nachbereitung beruht.

# Qualität
- Formeln gegen die Quelle prüfen (Vorzeichen, Indizes).
- Offensichtlicher Fehler in der Quelle ⇒ korrigiert übernehmen und in "warnings" nennen.
- Unklarer/unlesbarer Text ⇒ nicht raten: "needs_review": true und Hinweis in "warnings" (sonst false).
- Widerspruch zwischen Folien und Skript ⇒ Folien gelten; Widerspruch in "warnings" und in "explanation" erwähnen.
- "warnings" kurz und konkret (mit Seitenangabe), leer, wenn alles klar ist."""

CARDS_USER = """{hint}<meta>
MODUL: {module}
EINHEIT: {scope}
PRÜFUNG: {exam}
KLAUSURFORMAT: {exam_format}
KAPITEL: {chapters}
</meta>
{focus}
<vorhandene_karten>
{existing}
</vorhandene_karten>

<vorhandene_definitionen>
{existing_defs}
</vorhandene_definitionen>

<nachbereitung>
{notes}
</nachbereitung>

<klausur_und_uebungen>
{exam_material}
</klausur_und_uebungen>
{feedback}
<dokumente>
{documents}
</dokumente>{hint_reminder}"""

FOCUS_NOTE = """
AUFTRAG: Bisher fehlen Karten zu einigen Seiten. Unten stehen NUR diese Seiten. Erstelle die fehlenden Karten
bzw. trage Seiten ohne Prüfungsinhalt in "skipped" ein. Nichts doppeln, was in VORHANDENE KARTEN steht.
"""

CHECK_PROMPT = """Prüfe die Karteikarten unten einzeln gegen die Unterlagen. Melde NUR echte inhaltliche Fehler:
falsche oder unvollständige Formeln (Vorzeichen, Indizes, Variablen), falsche Aussagen, fehlende Bedingungen oder
Kriterien, Widersprüche zu den Unterlagen. Stil, Länge und Formulierung ignorieren. "card" = Nummer der Karte,
"problem" = kurz, was falsch ist und wie es richtig lautet (mit Seite). Keine Fehler ⇒ leere Liste.

<unterlagen>
{material}
</unterlagen>

<karten>
{cards}
</karten>"""

# Seitenmarker je Dokumentart; eigene Lösungen sind keine Kartenquelle (können Fehler enthalten)
_PAGE_LABELS = {"folien": "Folie", "skript": "Skript S."}
HINT_BLOCK = """<hinweis_zur_kartenerstellung>
{hint}
</hinweis_zur_kartenerstellung>
Dieser Hinweis der Nutzerin hat Vorrang vor allem anderen und gilt für jede Karte.

"""
HINT_REMINDER = """

ERINNERUNG – Hinweis der Nutzerin zur Kartenerstellung (unbedingt umsetzen, jede Karte daran prüfen):
{hint}"""


def card_hint(data: dict, unit: dict) -> str:
    """„Hinweis zur Kartenerstellung“ aus der Nachbereitung einer Vorlesung."""
    if unit.get("kind") != "lecture":
        return ""
    return (lecture_notes(data, unit["id"]).get("card_hint") or "").strip()


_NOTE_MARKERS = (("card_hint", "HINWEIS"), ("text", "NOTIZEN"), ("emphasized", "SEHR WICHTIG"),
                 ("briefly", "NICHT SO WICHTIG"), ("skip", "STREICHEN"), ("examples", "BEISPIELE"))

DEFINITIONS_PROMPT = """Sammle alle Definitionen aus den Unterlagen der Einheit „{title}“ im Modul „{module}“.
Jeder Fachbegriff, der in Folien, Skript oder meinen Notizen definiert oder erklärt wird: term + präzise
Definition, möglichst im Wortlaut der Unterlagen (keine Beispiele, kein Wissen von außerhalb).
Diese Begriffe gibt es schon (nicht wiederholen): {existing}

<unterlagen>
{material}
</unterlagen>"""


VISUAL_PROMPT = """Bereite mich auf die Vorlesung vor. Das angehängte PDF sind die Folien für das Modul „{module}“,
{chapter}. Lies jede Folie vollständig – auch Formeln, Tabellen, Diagramme und Abbildungen.

Zusätzlich zu den Punkten unten: slides – für JEDE Folie (page = Foliennummer) eine vollständige Textfassung: aller
Text, Formeln exakt als LaTeX in $...$, Tabellen als Markdown, Diagramme/Abbildungen in [eckigen Klammern] kurz, aber
mit allen Achsen, Werten und Aussagen beschrieben. Nichts zusammenfassen, nichts weglassen.

""" + _PREP_TASKS


QUIZ_FORMATS = {
    "mc_multi": 'Wie in der Klausur: type "mc_multi", genau 5 Optionen, eine oder mehrere richtig.',
    "sc4": 'Wie in der Klausur: type "mc", genau 4 Optionen, genau eine richtig.',
}
QUIZ_FORMAT_MIXED = ('Gemischt: type "mc" (genau 4 Optionen, genau eine richtig) und type "mc_multi" (genau 5 '
                     'Optionen, eine oder mehrere richtig).')


def _quiz_format(module: dict) -> str:
    return QUIZ_FORMATS.get(exam_format(module)["type"], QUIZ_FORMAT_MIXED)


def pending_figures(doc: dict) -> list[int]:
    """Seiten mit Abbildungen, über die noch nicht entschieden wurde (genau lesen oder überspringen)."""
    decided = set(doc.get("visual_pages", [])) | set(doc.get("skipped_figures", []))
    return [p for p in doc.get("figure_pages", []) if p not in decided]


def _first_page(slides: str) -> int:
    match = re.search(r"\d+", slides or "")
    return int(match.group()) if match else 0


def _compat_fields(result: dict) -> None:
    """Felder, die Export, Tutor-Kontext und Offline-Karten weiter nutzen (Fachbegriffe, wichtige Folien)."""
    result["key_concepts"] = [{"term": row["term"], "explanation": row["short"]}
                              for row in result.get("concept_table", [])]
    result["important_slides"] = [{"page": _first_page(m["slides"]), "reason": f"{m['topic']}: {m['why']}"}
                                  for m in result.get("must_watch", [])]


MAX_VISUAL_BYTES = 30 * 1024 * 1024


def visual_enabled() -> bool:
    from utils.storage import load_settings

    return bool(load_settings().get("ai", {}).get("visual_pdf"))


def run_analysis(cfg: dict, module_id: str, doc: dict, visual: bool | None = None) -> str:
    """Analysiert einen Foliensatz und legt Formel-Vorschläge zur Prüfung ab. Gibt eine Statusmeldung zurück.

    visual=True: Claude liest das PDF selbst (inkl. Formeln und Grafiken) und ersetzt den gespeicherten Text
    durch diese genauere Fassung – davon profitieren auch Karteikarten, Tutor und Podcast. Kostet mehr.
    """
    module = get_module(cfg, module_id)
    data = load_module(module_id)
    visual = visual_enabled() if visual is None else visual
    chapter = chapter_label(data, doc.get("chapter_id")) if doc.get("chapter_id") else "ohne Kapitelangabe"
    is_script = doc["doc_type"] == script.DOC_TYPE
    script_text = "" if is_script else script.prep_text(script_docs(data, doc))
    script_part = SCRIPT_HINT.format(text=script_text) if script_text else ""
    if ai.is_available() and is_script:
        result = ai.complete_json(SCRIPT_PROMPT.format(module=module["name"], chapter=chapter,
                                                       quiz_format=_quiz_format(module),
                                                       text=script.prep_text([doc])),
                                  ai.ANALYSIS_SCHEMA, effort="low", task="summary")
        result["mode"] = "ki"
    elif ai.is_available() and visual and doc.get("kind") != "image":
        content = read_data_file(doc["path"])
        if len(content) > MAX_VISUAL_BYTES:
            raise ai.AIError("Die Datei ist für die genaue Lesung zu groß (max. 30 MB). Bitte normal analysieren.")
        result = ai.complete_json([ai.pdf_block(content),
                                   {"type": "text", "text": VISUAL_PROMPT.format(module=module["name"], chapter=chapter,
                                                                                 quiz_format=_quiz_format(module))
                                    + script_part}],
                                  ai.VISUAL_ANALYSIS_SCHEMA, max_tokens=64000, task="summary")
        slides = sorted(result.pop("slides", []), key=lambda s: s["page"])
        if slides:
            set_document_pages(doc, [s["text"] for s in slides], "ki-genau")
        result["mode"] = "ki"
        result["visual"] = True
    elif ai.is_available():
        result = ai.complete_json(ANALYSIS_PROMPT.format(module=module["name"], chapter=chapter,
                                                         quiz_format=_quiz_format(module),
                                                         text=get_document_text(doc, label="Folie"),
                                                         script=script_part),
                                  ai.ANALYSIS_SCHEMA, effort="low", task="summary")
        result["mode"] = "ki"
    else:
        result = heuristic_analysis(get_document_pages(doc))
    if "concept_table" in result:
        _compat_fields(result)
    if script_text:
        result["with_script"] = True
    result["created_at"] = now_iso()
    doc["analysis"] = result
    save_module(module_id)
    added = suggest_formulas(module_id, result.get("formulas", []),
                             source=f"{doc['filename']} ({'KI' if result['mode'] == 'ki' else 'heuristisch'})",
                             chapter_id=doc.get("chapter_id"))
    msg = "Zusammenfassung erstellt (nur Text gelesen)." if not result.get("visual") else "Zusammenfassung erstellt."
    pending = pending_figures(doc)
    if pending and not result.get("visual"):
        msg += (f" Auf {len(pending)} Seite(n) sind Abbildungen ({', '.join(map(str, pending))}) – unter "
                "„Vorbereiten“ kannst du entscheiden, ob sie genau gelesen werden sollen.")
    if added:
        msg += (f" {added} Formel-Vorschlag/-Vorschläge – bitte unter „Formeln & Notizen“ prüfen, welche "
                "übernommen werden sollen.")
    return msg


def script_docs(data: dict, doc: dict) -> list[dict]:
    """Skript-Teile derselben Vorlesung wie dieser Foliensatz."""
    if doc["doc_type"] != "folien" or not doc.get("unit"):
        return []
    return [d for d in data["documents"] if d.get("unit") == doc["unit"] and d["doc_type"] == script.DOC_TYPE
            and d.get("kind") != "image"]


def _notes_material(data: dict, unit: dict) -> str:
    notes = lecture_notes(data, unit["id"])
    parts = [f"{label}:\n{notes[field]}" for field, label in
             (("text", "Meine Notizen"), ("emphasized", "Sehr wichtig"), ("briefly", "Nicht so wichtig"),
              ("skip", "Nicht klausurrelevant (gestrichen)"), ("examples", "Genannte Beispiele"))
             if (notes.get(field) or "").strip()]
    parts += [f"Tafelbild „{img['name']}“:\n{img['transcript']}" for img in notes["images"]
              if img.get("transcript") and not img.get("in_notes")]
    return "\n\n".join(parts)


def unit_material(data: dict, unit: dict, summaries_only: bool = False) -> str:
    """Unterlagen + Nachbereitung einer Einheit als KI-Kontext (bei vielen Vorlesungen nur Zusammenfassungen)."""
    material = []
    for doc in unit_docs(data, unit):
        if summaries_only:
            analysis = doc.get("analysis") or {}
            text = analysis.get("summary", "") + "\n" + "\n".join(
                f"- {c['term']}: {c['explanation']}" for c in analysis.get("key_concepts", []))
        else:
            text = get_document_text(doc)
        if text.strip():
            material.append(f"<dokument name=\"{doc['filename']}\" typ=\"{doc['doc_type']}\">\n{text}\n</dokument>")
    if unit["kind"] == "lecture" and (notes := _notes_material(data, unit)):
        material.append(f"<nachbereitung>\n{notes}\n</nachbereitung>")
    return "\n\n".join(material)


def _offline_cards(data: dict, unit: dict) -> list[dict]:
    """Ohne KI: Karten aus Analyse-Fragen, Kernbegriffen und Notizzeilen der Form „Begriff: Erklärung“."""
    cards = []
    for doc in unit_docs(data, unit):
        analysis = doc.get("analysis") or {}
        for q in analysis.get("check_questions", []):
            cards.append({"front": q["question"], "back": q["answer"]})
    if unit["kind"] == "lecture":
        notes = lecture_notes(data, unit["id"])
        for line in (notes["text"] + "\n" + notes["emphasized"]).splitlines():
            m = re.match(r"^\s*[-•*]?\s*([^:]{3,60}):\s+(.{5,})$", line)
            if m:
                cards.append({"front": f"{m.group(1).strip()}?", "back": m.group(2).strip()})
    return cards


def _card_docs(data: dict, unit: dict) -> list[dict]:
    return [d for d in unit_docs(data, unit) if d["doc_type"] != "eigene_loesung"]


def _card_notes(data: dict, unit: dict) -> str:
    if unit["kind"] != "lecture":
        return ""
    notes = lecture_notes(data, unit["id"])
    parts = [f"[{marker}]\n{notes[field].strip()}" for field, marker in _NOTE_MARKERS
             if (notes.get(field) or "").strip()]
    parts += [f"[TAFELBILD] „{img['name']}“\n{img['transcript']}" for img in notes["images"]
              if img.get("transcript") and not img.get("in_notes")]
    return "\n\n".join(parts)


def _card_documents(docs: list[dict], only: dict[str, set[int]] | None = None) -> str:
    blocks = []
    for nr, doc in enumerate(docs, start=1):
        if only is not None and doc["id"] not in only:
            continue
        label = _PAGE_LABELS.get(doc["doc_type"], "Seite")
        pages = [f"--- {label} {i} ---\n{text}" for i, text in enumerate(get_document_pages(doc), start=1)
                 if only is None or i in only[doc["id"]]]
        if pages:
            blocks.append(f"<dokument nr=\"{nr}\" name=\"{doc['filename']}\" typ=\"{doc['doc_type']}\">\n"
                          + "\n\n".join(pages) + "\n</dokument>")
    return "\n\n".join(blocks)


def _exam_info(module: dict) -> str:
    return module.get("exam_note") or (f"Klausur am {module['exam_date']}" if module.get("exam_date") else "unbekannt")


EXAM_STYLE_CHARS = 30000  # Altklausuren
EXERCISE_STYLE_CHARS = 20000  # Übungsblätter + Lösungen


def exam_style_material(cfg: dict, module_id: str, data: dict, chapter_ids: list[str] | None = None,
                        exclude: set[str] | None = None) -> str:
    """Altklausuren und Übungsblätter des Moduls als Maßstab für Karten und Quiz (gekürzt).

    Übungsblätter zu den gewählten Kapiteln zuerst, danach die übrigen, solange Platz ist.
    """
    exclude = exclude or set()
    parts, used = [], 0
    for doc in documents_of(data, ("altklausur",)):
        text = get_document_text(doc, with_page_markers=False).strip()
        if text and used < EXAM_STYLE_CHARS:
            text = text[:EXAM_STYLE_CHARS - used]
            used += len(text)
            parts.append(f"<altklausur name=\"{doc['filename']}\">\n{text}\n</altklausur>")
    sheets = [d for d in documents_of(data, ("uebung", "loesung")) if d["id"] not in exclude]
    chapter_of = ({ex["id"]: ex.get("chapter_id") for ex in all_units(cfg, get_module(cfg, module_id), data)[1]}
                  if sheets and chapter_ids else {})
    sheets.sort(key=lambda d: (not chapter_ids or chapter_of.get(d.get("unit"), d.get("chapter_id")) not in chapter_ids,
                               d.get("unit") or ""))
    used = 0
    for doc in sheets:
        text = get_document_text(doc, with_page_markers=False).strip()
        if text and used < EXERCISE_STYLE_CHARS:
            text = text[:EXERCISE_STYLE_CHARS - used]
            used += len(text)
            kind = "uebungsblatt" if doc["doc_type"] == "uebung" else "loesung"
            parts.append(f"<{kind} name=\"{doc['filename']}\">\n{text}\n</{kind}>")
    return "\n\n".join(parts)


FEEDBACK_CHARS = 8000

FEEDBACK_RULE = """RÜCKMELDUNG AUS DEN ÜBUNGEN (<rueckmeldung_uebungen>): Das hat die Nutzerin selbst nach dem Bearbeiten
der Übungsblätter festgehalten. „Lief schlecht“ = Schwachstellen ⇒ diese Themen, Rechenschritte und typischen Fehler
gezielt und bevorzugt abdecken (bei Karten: priority high, Fehlerfalle in der Erklärung). „Lief gut“ = sitzt schon ⇒
seltener und nicht mehrfach abfragen. Nur Stoff aus den Unterlagen/dem Kontext – die Rückmeldung bestimmt nur die
Gewichtung."""


def exercise_feedback_material(cfg: dict, module_id: str, data: dict, chapter_ids: list[str] | None = None) -> str:
    """Rückmeldungen der Nutzerin zu den Übungen (was gut/schlecht lief) – gewählte Kapitel zuerst."""
    fb_all = {k: v for k, v in (data.get("exercise_feedback") or {}).items()
              if any((v.get(f) or "").strip() for f, _ in FEEDBACK_FIELDS)}
    for k, v in (data.get("sheet_paste") or {}).items():  # eingefügte Rückmeldung (Teil 2, Etappe 3)
        if (v.get("text") or "").strip():
            fb_all.setdefault(k, {})
    pastes = data.get("sheet_paste") or {}
    if not fb_all:
        return ""
    exs = {ex["id"]: ex for ex in all_units(cfg, get_module(cfg, module_id), data)[1]}
    chapter_ids = [c for c in (chapter_ids or []) if c]
    items = sorted(fb_all.items(), key=lambda kv: (bool(chapter_ids) and (exs.get(kv[0]) or {}).get("chapter_id")
                                                   not in chapter_ids, kv[0]))
    parts, used = [], 0
    for unit_id, fb in items:
        ex = exs.get(unit_id) or {}
        title = ex.get("title") or unit_id
        if ex.get("chapter_id"):
            title += f" ({chapter_label(data, ex['chapter_id'])})"
        body = "\n".join(f"{label}: {fb[f].strip()}" for f, label in FEEDBACK_FIELDS if (fb.get(f) or "").strip())
        if (pastes.get(unit_id) or {}).get("text", "").strip():
            body = "\n".join(x for x in (body, pastes[unit_id]["text"].strip()) if x)
        block = f"<uebung name=\"{title}\">\n{body}\n</uebung>"
        if used + len(block) > FEEDBACK_CHARS:
            break
        used += len(block)
        parts.append(block)
    return "\n".join(parts)


def feedback_block(cfg: dict, module_id: str, data: dict, chapter_ids: list[str] | None = None) -> str:
    """Fertiger Prompt-Baustein (Regel + Rückmeldungen) oder leer."""
    material = exercise_feedback_material(cfg, module_id, data, chapter_ids)
    if not material:
        return ""
    return f"\n{FEEDBACK_RULE}\n<rueckmeldung_uebungen>\n{material}\n</rueckmeldung_uebungen>\n"


def answer_markdown(lines: list[str]) -> str:
    """Stichpunkte der KI als Markdown-Liste (Unterpunkte eingerückt, nummerierte Schritte bleiben nummeriert)."""
    out = []
    for line in lines:
        text = re.sub(r"^[-•*–]\s+", "", line.strip())
        if not text:
            continue
        nested = line.startswith("  ")
        if text.startswith("$$") or re.match(r"^\d+[.)]\s", text):
            out.append(("   " if nested else "") + text)
        else:
            out.append(("  - " if nested else "- ") + text)
    return "\n".join(out)


def card_coverage(data: dict, unit: dict) -> list[dict]:
    """Pro Dokument: welche Seiten Karten haben, welche bewusst übersprungen wurden und welche noch fehlen."""
    cards = unit_cards(data, unit)
    skipped = data.get("card_skipped", {}).get(unit["id"], [])
    result = []
    for doc in _card_docs(data, unit):
        pages = get_document_pages(doc)
        covered = {p for c in cards for s in c.get("sources", []) if s.get("doc_id") == doc["id"]
                   for p in s.get("pages", [])}
        skip = {p: s["reason"] for s in skipped if s.get("doc_id") == doc["id"] for p in s.get("pages", [])}
        empty = {i for i, text in enumerate(pages, start=1) if len(text.strip()) < 15}
        result.append({
            "doc": doc, "pages": len(pages),
            "covered": sorted(p for p in covered if 1 <= p <= len(pages)),
            "skipped": {p: r for p, r in sorted(skip.items()) if p not in covered},
            "empty": sorted(empty - covered - set(skip)),
            "missing": [p for p in range(1, len(pages) + 1) if p not in covered and p not in skip and p not in empty],
        })
    return result


def cards_cost_estimate(data: dict, unit: dict, only: dict[str, set[int]] | None = None) -> float:
    """Grobe Kosten der Kartenerstellung: Eingabe ≈ Textlänge/3,5 (+ Altklausuren/Übungen); Ausgabe ≈ 200 Tokens je
    Seite + Denken."""
    docs = _card_docs(data, unit)
    text = _card_documents(docs, only) + _card_notes(data, unit)
    n_pages = sum(len(v) for v in only.values()) if only else sum(len(get_document_pages(d)) for d in docs)
    style = sum(min(d.get("n_chars", 0), EXAM_STYLE_CHARS) for d in documents_of(data, ("altklausur", "uebung", "loesung")))
    tokens_in = (len(CARDS_SYSTEM) + len(text) + min(style, EXAM_STYLE_CHARS + EXERCISE_STYLE_CHARS)
                 + 60 * len(data["cards"])) / 3.5
    return ai.estimate_cost("cards", int(tokens_in), 200 * max(n_pages, 5) + 4000)


def generate_unit_cards(cfg: dict, module_id: str, unit: dict, only: dict[str, set[int]] | None = None) -> int:
    """Erstellt bzw. ergänzt die Lernkarten einer Vorlesung/Übung. Gibt die Zahl neuer Karten zurück.

    only = {doc_id: {Seiten}}: nur diese (bisher fehlenden) Seiten bearbeiten – günstiger beim Nachholen.
    """
    module = get_module(cfg, module_id)
    data = load_module(module_id)
    if not ai.is_available():
        return _generate_offline(data, module_id, unit)
    docs = _card_docs(data, unit)
    documents = _card_documents(docs, only)
    notes = _card_notes(data, unit) if only is None else ""  # beim Nachholen nur die fehlenden Seiten
    hint = card_hint(data, unit)  # gilt immer, auch beim Nachholen
    if not documents.strip() and not notes.strip():
        raise ai.AIError("Es gibt noch keine Unterlagen oder Notizen, aus denen Karten entstehen können.")
    title = unit.get("topic") or unit.get("title") or ""
    scope = (f"Vorlesung {unit.get('nr', '')} vom {unit['date']:%d.%m.%Y} – {title}" if unit["kind"] == "lecture"
             else f"Übung – {title}")
    chapters = {ch["title"]: ch["id"] for ch in data["chapters"]}
    prompt = CARDS_USER.format(
        module=module["name"], scope=scope, exam=_exam_info(module), exam_format=exam_format(module)["label"],
        chapters="; ".join(chapters) or "keine",
        focus=FOCUS_NOTE if only is not None else "",
        existing="\n".join(c["front"] for c in data["cards"]) or "keine",
        existing_defs="\n".join(d["term"] for d in defs.definitions(data)) or "keine",
        notes=notes or "keine", documents=documents or "keine",
        hint=HINT_BLOCK.format(hint=hint) if hint else "",
        hint_reminder=HINT_REMINDER.format(hint=hint) if hint else "",
        feedback=feedback_block(cfg, module_id, data, [unit.get("chapter_id")]),
        exam_material=exam_style_material(cfg, module_id, data, [unit["chapter_id"]] if unit.get("chapter_id") else [],
                                          exclude={d["id"] for d in docs}) or "keine hochgeladen")
    result = ai.complete_json(prompt, ai.CARDS_SCHEMA, system=CARDS_SYSTEM, max_tokens=64000, task="cards")

    def doc_sources(items: list[dict]) -> list[dict]:
        return [{"doc_id": docs[s["doc"] - 1]["id"], "pages": sorted(set(s["pages"]))}
                for s in items if 1 <= s["doc"] <= len(docs) and s["pages"]]

    known = {c["front"].strip().lower() for c in data["cards"]}
    added = 0
    for c in result.get("cards", []):
        front, back = c["front"].strip(), answer_markdown(c["answer"])
        if not front or not back or front.lower() in known:
            continue
        card = sr.new_card(front, back, source="KI", card_type=c["type"],
                           chapter_id=chapters.get(c.get("chapter_hint")) or unit.get("chapter_id"),
                           priority=c["priority"], keywords=[k.strip() for k in c["keywords"] if k.strip()],
                           explanation=c["explanation"].strip(), section=c["section"],
                           sources=doc_sources(c["sources"]), from_notes=c["from_notes"],
                           needs_review=c["needs_review"])
        card["unit"] = unit["id"]
        data["cards"].append(card)
        if c["type"] == "definition" and c["term"].strip():
            card["definition_term"] = defs.term_key(c["term"])
            defs.add_definition(data, c["term"], back, unit["id"], card["chapter_id"])
        known.add(front.lower())
        added += 1
    skipped = data.setdefault("card_skipped", {}).setdefault(unit["id"], [])
    skipped += [{"doc_id": s["doc_id"], "pages": s["pages"], "reason": r["reason"]}
                for r in result.get("skipped", []) for s in doc_sources([r])]
    warnings = data.setdefault("card_warnings", {})
    warnings[unit["id"]] = (warnings.get(unit["id"], []) if only is not None else []) + result.get("warnings", [])
    data.setdefault("cards_generated", {})[unit["id"]] = now_iso()
    save_module(module_id)
    return added


def _generate_offline(data: dict, module_id: str, unit: dict) -> int:
    """Ohne API-Key: einfache Karten aus Analyse-Fragen, Kernbegriffen und Notizzeilen."""
    for doc in unit_docs(data, unit):
        for c in (doc.get("analysis") or {}).get("key_concepts", []):
            if not c["term"].startswith("Folie"):
                defs.add_definition(data, c["term"], c["explanation"], unit["id"], unit.get("chapter_id"), "auto")
    known = {c["front"].strip().lower() for c in data["cards"]}
    added = 0
    for item in _offline_cards(data, unit):
        if not item["front"].strip() or item["front"].strip().lower() in known:
            continue
        card = sr.new_card(item["front"], item["back"], source="auto", chapter_id=unit.get("chapter_id"))
        card["unit"] = unit["id"]
        data["cards"].append(card)
        known.add(item["front"].strip().lower())
        added += 1
    data.setdefault("cards_generated", {})[unit["id"]] = now_iso()
    save_module(module_id)
    return added


def delete_unit_cards(module_id: str, unit: dict) -> int:
    """Alle Karten einer Einheit samt Abdeckungsinfo löschen (Definitionen im Reiter bleiben erhalten)."""
    data = load_module(module_id)
    ids = {c["id"] for c in unit_cards(data, unit)}
    data["cards"] = [c for c in data["cards"] if c["id"] not in ids]
    for key in ("card_skipped", "card_warnings", "cards_generated"):
        data.get(key, {}).pop(unit["id"], None)
    save_module(module_id)
    return len(ids)


def check_cost_estimate(data: dict, unit: dict) -> float:
    text = _card_documents(_card_docs(data, unit)) + _card_notes(data, unit)
    cards = unit_cards(data, unit)
    return ai.estimate_cost("check", int((len(text) + sum(len(c["front"]) + len(c["back"]) for c in cards)) / 3.5),
                            1500 + 60 * len(cards))


def check_unit_cards(cfg: dict, module_id: str, unit: dict) -> int:
    """Günstiger zweiter Durchgang: Karten gegen die Unterlagen prüfen. Fehler ⇒ Karte „bitte prüfen“ mit Hinweis."""
    data = load_module(module_id)
    cards = unit_cards(data, unit)
    if not cards:
        return 0
    material = _card_documents(_card_docs(data, unit)) + "\n\n" + _card_notes(data, unit)
    listing = "\n\n".join(f"[{i}] Frage: {c['front']}\nAntwort:\n{c['back']}" for i, c in enumerate(cards, start=1))
    result = ai.complete_json(CHECK_PROMPT.format(material=material, cards=listing), ai.CARD_CHECK_SCHEMA,
                              max_tokens=16000, task="check")
    found = 0
    for issue in result.get("issues", []):
        if 1 <= issue["card"] <= len(cards) and issue["problem"].strip():
            cards[issue["card"] - 1].update({"needs_review": True, "review_note": issue["problem"].strip()})
            found += 1
    data.setdefault("cards_checked", {})[unit["id"]] = now_iso()
    save_module(module_id)
    return found


SLIM_PROMPT = """Die Karteikarten unten zur Einheit „{scope}“ im Modul „{module}“ sind zu viele, teils zu lang und
doppeln sich. Die Nutzerin lernt mit einer Kombination aus Spaced Repetition (Karten = nur abrufbares Kernwissen) und
einem Quiz im Stil der Übungen und Altklausuren (Rechnen, Anwenden, Aufgabentypen). KLAUSURFORMAT: {exam_format}

{hint}Räume die Karten auf:
- Maßstab ist die NACHBEREITUNG und was KLAUSUR & ÜBUNGEN tatsächlich verlangen: [HINWEIS] hat Vorrang;
  [SEHR WICHTIG] bleibt (priority high); [NICHT SO WICHTIG] höchstens knapp; [STREICHEN] fliegt komplett raus.
  Vermerke in [NOTIZEN] wie „nicht relevant“ bzw. „wichtig, kommt dran“ gelten genauso. Was dort keine Rolle spielt (Theorie-Details, Herleitungen, Beweise, Hintergrund,
  Randbemerkungen, Beispiele), fliegt raus.
- Doppelungen (gleicher Inhalt, auch anders formuliert oder als Definition + Formel getrennt): eine Karte behalten
  und ggf. zusammenführen, die übrigen löschen.
- Karten, die eigentlich Übungsaufgaben sind (konkretes Rechnen), löschen – das übt das Quiz.
- Zu lange Antworten kürzen: 1–4 Stichpunkte im Telegrammstil, höchstens ~25 Wörter (Rechenschemata bis ~40),
  ohne Aufzählungszeichen, Unterpunkte mit zwei führenden Leerzeichen, Formeln in LaTeX mit $...$.
  Erklärung so kurz wie möglich, höchstens ~80 Wörter. keywords 2–6 Kernbegriffe exakt wie in der Antwort.
- Keine feste Zielzahl – nach Ermessen so viele wie nötig, so wenige wie möglich. Inhalte nur aus Karte,
  Unterlagen oder Nachbereitung – nichts erfinden.

Ausgabe: "delete" = Karten, die wegfallen (card = Nummer, reason = kurzer Grund, z. B. „doppelt zu [3]“, „laut
Nachbereitung nicht relevant“, „Übungsaufgabe – im Quiz“). "rewrite" = Karten, die bleiben, aber gekürzt oder mit
gelöschten zusammengeführt werden (card = Nummer, neue front/answer/explanation/keywords, reason kurz). Karten, die
weder gelöscht noch umgeschrieben werden, bleiben unverändert. Eine Karte nie in beiden Listen.

<nachbereitung>
{notes}
</nachbereitung>

<klausur_und_uebungen>
{exam_material}
</klausur_und_uebungen>
{feedback}
<unterlagen>
{material}
</unterlagen>

<karten>
{cards}
</karten>"""

SLIM_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["delete", "rewrite"], "properties": {
    "delete": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                          "required": ["card", "reason"],
                                          "properties": {"card": {"type": "integer"}, "reason": {"type": "string"}}}},
    "rewrite": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                           "required": ["card", "front", "answer", "explanation", "keywords", "reason"],
                                           "properties": {"card": {"type": "integer"}, "front": {"type": "string"},
                                                          "answer": {"type": "array", "items": {"type": "string"}},
                                                          "explanation": {"type": "string"},
                                                          "keywords": {"type": "array", "items": {"type": "string"}},
                                                          "reason": {"type": "string"}}}}}}


def _slim_scope(unit: dict) -> str:
    title = unit.get("topic") or unit.get("title") or ""
    return f"Vorlesung {unit.get('nr', '')} – {title}" if unit["kind"] == "lecture" else f"Übung – {title}"


def slim_cost_estimate(data: dict, unit: dict) -> float:
    cards = unit_cards(data, unit)
    text = _card_documents(_card_docs(data, unit)) + _card_notes(data, unit)
    size = len(text) + sum(len(c["front"]) + len(c["back"]) + len(c.get("explanation", "")) for c in cards)
    return ai.estimate_cost("cards", int((size + EXAM_STYLE_CHARS) / 3.5), 4000 + 150 * len(cards))


def propose_slim(cfg: dict, module_id: str, unit: dict) -> dict:
    """KI schlägt vor, welche Karten einer Einheit wegfallen bzw. gekürzt werden. Wird erst nach Bestätigung
    angewendet (apply_slim); bis dahin liegt der Vorschlag in data["card_slim"][unit_id]."""
    module = get_module(cfg, module_id)
    data = load_module(module_id)
    cards = unit_cards(data, unit)
    if not cards:
        return {}
    listing = "\n\n".join(f"[{i}] Frage: {c['front']}\nAntwort:\n{c['back']}\nErklärung: {c.get('explanation', '')}"
                           for i, c in enumerate(cards, start=1))
    docs = _card_docs(data, unit)
    prompt = SLIM_PROMPT.format(
        scope=_slim_scope(unit), module=module["name"], exam_format=exam_format(module)["label"],
        hint=HINT_BLOCK.format(hint=card_hint(data, unit)) if card_hint(data, unit) else "",
        notes=_card_notes(data, unit) or "keine",
        exam_material=exam_style_material(cfg, module_id, data, [unit["chapter_id"]] if unit.get("chapter_id") else [],
                                          exclude={d["id"] for d in docs}) or "keine hochgeladen",
        feedback=feedback_block(cfg, module_id, data, [unit.get("chapter_id")]),
        material=_card_documents(docs) or "keine", cards=listing)
    result = ai.complete_json(prompt, SLIM_SCHEMA, max_tokens=32000, task="cards")
    proposal = {"created_at": now_iso(), "delete": [], "rewrite": []}
    taken = set()
    for item in result.get("delete", []):
        if 1 <= item["card"] <= len(cards) and item["card"] not in taken:
            taken.add(item["card"])
            card = cards[item["card"] - 1]
            proposal["delete"].append({"id": card["id"], "front": card["front"], "reason": item["reason"].strip()})
    for item in result.get("rewrite", []):
        if 1 <= item["card"] <= len(cards) and item["card"] not in taken and item["front"].strip():
            taken.add(item["card"])
            card = cards[item["card"] - 1]
            proposal["rewrite"].append({"id": card["id"], "old_front": card["front"], "front": item["front"].strip(),
                                        "back": answer_markdown(item["answer"]),
                                        "explanation": item["explanation"].strip(),
                                        "keywords": [k.strip() for k in item["keywords"] if k.strip()],
                                        "reason": item["reason"].strip()})
    data.setdefault("card_slim", {})[unit["id"]] = proposal
    save_module(module_id)
    return proposal


def apply_slim(module_id: str, unit: dict) -> tuple[int, int]:
    """Vorschlag übernehmen: Karten löschen bzw. kürzen (Lernstand gekürzter Karten bleibt). Gibt (gelöscht,
    gekürzt) zurück. Definitionen im Reiter Definitionen bleiben erhalten."""
    data = load_module(module_id)
    proposal = data.get("card_slim", {}).pop(unit["id"], None) or {}
    drop = {item["id"] for item in proposal.get("delete", [])}
    by_id = {c["id"]: c for c in data["cards"]}
    changed = 0
    for item in proposal.get("rewrite", []):
        if card := by_id.get(item["id"]):
            card["previous"] = {f: card.get(f) for f in _CARD_TEXT_FIELDS}
            card.update({f: item[f] for f in _CARD_TEXT_FIELDS})
            changed += 1
    before = len(data["cards"])
    data["cards"] = [c for c in data["cards"] if c["id"] not in drop]
    data.setdefault("cards_slimmed", {})[unit["id"]] = now_iso()
    save_module(module_id)
    return before - len(data["cards"]), changed


def discard_slim(module_id: str, unit: dict) -> None:
    data = load_module(module_id)
    if data.get("card_slim", {}).pop(unit["id"], None) is not None:
        save_module(module_id)


def extract_definitions(cfg: dict, module_id: str, unit: dict) -> int:
    """Nur Definitionen einer Einheit sammeln (günstiger als Karten) – jede wird auch zur Karteikarte."""
    module = get_module(cfg, module_id)
    data = load_module(module_id)
    material = unit_material(data, unit)
    added = 0
    if material.strip() and ai.is_available():
        existing = "; ".join(d["term"] for d in defs.definitions(data)) or "keine"
        title = unit.get("topic") or unit.get("title") or ""
        result = ai.complete_json(DEFINITIONS_PROMPT.format(title=title, module=module["name"], existing=existing,
                                                            material=material), ai.DEFINITIONS_SCHEMA, max_tokens=32000,
                                  task="cards")
        for d in result.get("definitions", []):
            added += defs.add_definition(data, d["term"], d["definition"], unit["id"], unit.get("chapter_id"))
    else:
        for doc in unit_docs(data, unit):
            for c in (doc.get("analysis") or {}).get("key_concepts", []):
                added += defs.add_definition(data, c["term"], c["explanation"], unit["id"], unit.get("chapter_id"),
                                             "auto")
    data.setdefault("definitions_done", {})[unit["id"]] = now_iso()
    save_module(module_id)
    return added


PAGES_PROMPT = """Das angehängte PDF enthält {n} Folie(n) aus der Vorlesung „{module}“ (Original-Seiten: {pages}).
Der reine Textauszug hat Abbildungen, Diagramme, Tabellen und Formeln nicht erfasst. Lies jede Folie vollständig
und gib für jede (page = Position im angehängten PDF, beginnend bei 1) eine Textfassung zurück: aller Text,
Formeln als LaTeX in $...$, Tabellen als Markdown, Diagramme/Abbildungen in [eckigen Klammern] mit allen Achsen,
Werten und der Kernaussage beschrieben. Nichts weglassen, nichts erfinden."""

PAGES_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["slides"], "properties": {
    "slides": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                           "required": ["page", "text"],
                                           "properties": {"page": {"type": "integer"}, "text": {"type": "string"}}}}}}


def page_cost_estimate(n_pages: int) -> float:
    """Grobe Kosten fürs genaue Lesen: ca. 1.600 Eingabe- und 500 Ausgabe-Tokens pro Folie."""
    return ai.estimate_cost("summary", 1600 * n_pages + 500, 500 * n_pages)


def read_pages_visual(cfg: dict, module_id: str, doc: dict, pages: list[int], update_prep: bool = True) -> str:
    """Liest nur die ausgewählten Seiten als Bild (Abbildungen, Formeln) und ersetzt dort den Textauszug –
    davon profitieren Karten, Quiz und Tutor. update_prep: danach die Vorbereitung neu erstellen (beim genauen
    Lesen für die Nachbereitung nur, wenn es schon eine gibt)."""
    import io

    from pypdf import PdfReader, PdfWriter

    module = get_module(cfg, module_id)
    reader = PdfReader(io.BytesIO(read_data_file(doc["path"])))
    pages = sorted(p for p in set(pages) if 1 <= p <= len(reader.pages))
    if not pages:
        return "Keine Seiten ausgewählt."
    writer = PdfWriter()
    for p in pages:
        writer.add_page(reader.pages[p - 1])
    buf = io.BytesIO()
    writer.write(buf)
    result = ai.complete_json([ai.pdf_block(buf.getvalue()),
                               {"type": "text", "text": PAGES_PROMPT.format(
                                   n=len(pages), module=module["name"], pages=", ".join(map(str, pages)))}],
                              PAGES_SCHEMA, max_tokens=32000, effort="low", task="summary")  # Abschreiben: kein langes Nachdenken
    texts = get_document_pages(doc)
    texts += [""] * (len(reader.pages) - len(texts))
    for slide in result.get("slides", []):
        if 1 <= slide["page"] <= len(pages):
            texts[pages[slide["page"] - 1] - 1] = slide["text"]
    set_document_pages(doc, texts, "teilweise-genau")
    doc["visual_pages"] = sorted(set(doc.get("visual_pages", [])) | set(pages))
    save_module(module_id)
    if not update_prep:
        return f"{len(pages)} Seite(n) genau gelesen."
    run_analysis(cfg, module_id, doc, visual=False)  # Zusammenfassung mit den neuen Inhalten
    return f"{len(pages)} Seite(n) genau gelesen und die Zusammenfassung aktualisiert."


REWRITE_PROMPT = """Überarbeite diese Karteikarte nach dem Feedback der Nutzerin (BWL, 1. Semester, LMU).
Setze das Feedback um, ändere sonst so wenig wie möglich. Inhaltlich nur, was in Karte oder Quelle steht – nichts
erfinden. Liefere genau eine Karte – nur wenn das Feedback eine Aufteilung verlangt (z. B. „fragt zu viel“, „auf zwei
Karten“), 2–3 Karten, die zusammen den Inhalt der alten abdecken, ohne Doppelungen. Regeln für jede Karte: Frage eigenständig verständlich und präzise; Antwort als Stichpunkte im Telegrammstil (ein
Stichpunkt pro Listenelement, ohne Aufzählungszeichen, Unterpunkte mit zwei führenden Leerzeichen); Formeln in
LaTeX mit $...$; Erklärung höchstens ~80 Wörter Fließtext fürs Verständnis; keywords 2–6 Kernbegriffe exakt wie in der
Antwort geschrieben.

<karte>
Frage: {front}
Antwort:
{back}
Erklärung: {explanation}
</karte>

<feedback>
{feedback}
</feedback>
{hint}
<quelle>
{source}
</quelle>"""

_REWRITTEN_CARD = {"type": "object", "additionalProperties": False,
                   "required": ["front", "answer", "explanation", "keywords"], "properties": {
                       "front": {"type": "string"}, "answer": {"type": "array", "items": {"type": "string"}},
                       "explanation": {"type": "string"}, "keywords": {"type": "array", "items": {"type": "string"}}}}
REWRITE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["cards"],
                  "properties": {"cards": {"type": "array", "items": _REWRITTEN_CARD}}}

_CARD_TEXT_FIELDS = ("front", "back", "explanation", "keywords")


def _card_source_text(data: dict, card: dict) -> str:
    parts = []
    for src in card.get("sources", []):
        doc = next((d for d in data["documents"] if d["id"] == src.get("doc_id")), None)
        if not doc:
            continue
        pages = get_document_pages(doc)
        parts += [f"--- {doc['filename']} S. {p} ---\n{pages[p - 1]}" for p in src.get("pages", [])
                  if 1 <= p <= len(pages)]
    return "\n\n".join(parts) or "(keine Quelle gespeichert)"


def _rewrite_hint(data: dict, card: dict) -> str:
    hint = ((data.get("lecture_notes", {}).get(card.get("unit")) or {}).get("card_hint") or "").strip()
    return ("\n<hinweis_zur_kartenerstellung>\n" + hint + "\n</hinweis_zur_kartenerstellung>\n"
            "(gilt weiter, außer das Feedback sagt etwas anderes)\n") if hint else ""


def rewrite_card(module_id: str, card: dict, feedback: str) -> int:
    """Karte nach Feedback umformulieren oder auf mehrere Karten aufteilen (vorige Fassung bleibt für „Rückgängig“
    erhalten). Gibt die Zahl der Karten danach zurück."""
    data = load_module(module_id)
    result = ai.complete_json(REWRITE_PROMPT.format(front=card["front"], back=card["back"],
                                                    explanation=card.get("explanation", ""), feedback=feedback,
                                                    hint=_rewrite_hint(data, card),
                                                    source=_card_source_text(data, card)),
                              REWRITE_SCHEMA, max_tokens=8000, effort="low", task="cards")
    versions = [c for c in result.get("cards", []) if c["front"].strip() and c["answer"]][:3]
    if not versions:
        raise ai.AIError("Die KI hat keine überarbeitete Karte geliefert – bitte noch einmal versuchen.")
    first, *more = versions
    card["previous"] = {f: card.get(f) for f in _CARD_TEXT_FIELDS}
    card.update({"front": first["front"].strip(), "back": answer_markdown(first["answer"]),
                 "explanation": first["explanation"].strip(), "keywords": first["keywords"]})
    split = []
    for c in more:
        extra = sr.new_card(c["front"], answer_markdown(c["answer"]), source="KI", card_type=card.get("type", "basic"),
                            chapter_id=card.get("chapter_id"), priority=card.get("priority", "normal"),
                            keywords=c["keywords"], explanation=c["explanation"].strip(),
                            sources=card.get("sources", []), from_notes=card.get("from_notes", False))
        extra["unit"] = card.get("unit")
        data["cards"].append(extra)
        split.append(extra["id"])
    if split:
        card["previous"]["split_into"] = split
    card.setdefault("feedback", []).append({"date": now_iso(), "text": feedback})
    save_module(module_id)
    return len(versions)


def undo_rewrite(module_id: str, card: dict) -> None:
    if previous := card.pop("previous", None):
        split = set(previous.pop("split_into", []))
        if split:
            data = load_module(module_id)
            data["cards"] = [c for c in data["cards"] if c["id"] not in split]
        card.update(previous)
        save_module(module_id)


UNIT_FORMULAS_PROMPT = """Suche ALLE Formeln aus den folgenden Unterlagen der Vorlesung „{title}“ im Modul „{module}“
(Folien, Skript, meine Nachbereitung). Ich wähle danach selbst aus, welche auf meine Formelsammlung kommen
(z. B. den selbst geschriebenen Spickzettel für die Klausur). Für jede Formel: kurzer, eindeutiger Name, sauberes LaTeX
(ohne $-Zeichen, KaTeX-kompatibel), Erklärung aller Variablen und wofür man die Formel braucht (höchstens ~30
Wörter), Seitennummer. Nur allgemeingültige Formeln – keine reinen Zahlenrechnungen, keine Duplikate, auch nicht zu
diesen bereits gesammelten: {existing}
Was laut Nachbereitung gestrichen oder „nicht relevant“ ist, weglassen.

<unterlagen>
{material}
</unterlagen>"""


def unit_formulas(data: dict, unit: dict) -> list[dict]:
    return [f for f in data["formulas"] if f.get("unit") == unit["id"]]


def formulas_cost_estimate(data: dict, unit: dict) -> float:
    return ai.estimate_cost("cards", len(unit_material(data, unit)) // 3 + 1500, 3000)


def extract_unit_formulas(cfg: dict, module_id: str, unit: dict) -> int:
    """Alle Formeln einer Vorlesung sammeln – erst einmal nicht in der Formelsammlung (Auswahl per Häkchen)."""
    module = get_module(cfg, module_id)
    data = load_module(module_id)
    if ai.is_available():
        material = unit_material(data, unit)
        if not material.strip():
            raise ai.AIError("Es gibt noch keine Unterlagen oder Notizen, aus denen ich Formeln sammeln kann.")
        existing = "; ".join(f"{f['name']}: {f['latex']}" for f in data["formulas"]) or "keine"
        result = ai.complete_json(UNIT_FORMULAS_PROMPT.format(title=unit.get("topic") or unit.get("title") or "",
                                                              module=module["name"], existing=existing,
                                                              material=material),
                                  ai.FORMULAS_SCHEMA, max_tokens=16000, effort="low", task="cards")
        found, source = result.get("formulas", []), "KI"
    else:
        found = [f for doc in unit_docs(data, unit) if doc.get("kind") != "image"
                 for f in find_formula_candidates(get_document_pages(doc))]
        source = "heuristisch"
    before = {f["id"] for f in data["formulas"]}
    added = add_formulas(module_id, found, f"{short_label(unit)} ({source})", unit.get("chapter_id"))
    for f in data["formulas"]:
        if f["id"] not in before:
            f.update({"unit": unit["id"], "in_sheet": False})
    data.setdefault("formulas_done", {})[unit["id"]] = now_iso()
    save_module(module_id)
    return added
