# Umsetzungsplan: Umbau der Lern-App (Quiz, Wissensstand, Fokus, Fristen, Kalender, Klausurvorbereitung)

Stand: 12.12.2026 · Status: **freigegeben** (12.12.2026). Alle Etappen (1–9) umgesetzt.

**Deine Antworten:** F7 – Statistik: Dienstag der Woche nach der Donnerstags-Vorlesung. F9 – zweiter Durchgang der
Übungsblätter startet am **26.12.2026**. F13 – keine Zusatz-Komponente: Lernblöcke werden per Klick verschoben.
Alle anderen Vorschläge (F1–F6, F8, F10–F12, F14–F20) angenommen.

---

## 0. Was ich im Code vorgefunden habe

| Bereich | Heute | Datei(en) |
|---|---|---|
| Speicher | Je Modul eine JSON-Datei, gespiegelt in dein privates GitHub-Daten-Repo (jede Änderung = eigene Version) | `utils/storage.py`, `utils/cloud_sync.py` |
| Minithemen | Entstehen beim Upload (Sonnet), je Vorlesung `data["topics"][VL]`, mit Titel, Kurzinhalt (`summary`), Folien, Wichtigkeit (hoch/normal/niedrig) | `utils/topics.py` |
| Wissensstand | Je Minithema FSRS + Stufe (Single → Multiple Choice) + kompletter Verlauf jeder Antwort mit Selbstbewertung schwer/mittel/einfach und Quelle (Check/Training) | `utils/mastery.py` |
| Fragen | Fragenspeicher je Modul (SC/MC, Tipps, Begründung je Option), jede Frage höchstens 3-mal, Pakete à 6 | `utils/question_bank.py`, `utils/sessions.py` |
| Checks | Check 1 / Check 2 je Vorlesung (~30 Min), eigene Seite, eigene To-dos | `views/check_center.py`, `utils/sessions.py` |
| Wochentraining | 5/10/15 Fragen, Auswahl nach Problemen → Übungsschwächen → Wiederholung (60 %), eigene To-dos | `views/training_center.py`, `sessions.plan_training` |
| To-dos & Fristen | 6 Schritte je Vorlesung: Upload, Nacharbeit (+2 T.), Check 1 (+4), Blatt (+6), Check 2 (+8), Training (+10) | `utils/planner.py` |
| Übungs-Rückmeldung | Lief gut / Ging so / Lief schlecht je Blatt (`exercise_feedback[blatt]`), wird Minithemen zugeordnet (Haiku) | `utils/units.py`, `sessions.map_feedback` |
| Wochenablauf-Karten | 5 Modul-Blöcke in der Wochenübersicht, 1 Wochen-Block im Kopf der Modulseite | `views/progress.py`, `views/dashboard.py`, `views/module_view.py` |
| Heute | Fälliges + „Morgen“ | `views/today_view.py` |
| Notizen | Modul-Reiter „Notizen“: Felder „Organisatorisches“ und „Freie Notizen“ (`general_notes`), dazu alte Kapitel-Notizen (`data["notes"]`) und ausgeblendete Tutoriumsfragen | `views/module_tabs/notes.py` |
| Lernzeit | Timer je To-do (Heute/Wochenübersicht), Seite mit Diagrammen (Achse schon in Stunden, Rest in Minuten) | `utils/timelog.py`, `views/time_view.py` |
| Klausur-Lernplan | Feste Kapitel-Blöcke à 90 Min ab 26.12., 2 Altklausuren je Modul | `utils/exam_plan.py`, `views/exam_plan_view.py` |
| Backup | Automatisches Backup vor Migrationen (`data/backups/…`) existiert schon und hat sich bewährt | `utils/migration.py` |

**Wichtig:** Deine echten Daten liegen nur im Daten-Repo, nicht hier. Ich kann sie von hier aus nicht lesen.
Alles, was deine vorhandenen Fragen oder Zeiten auswertet, läuft deshalb in der App selbst (siehe 1.6 und 10).

---

## 1. Datensicherheit (gilt für jede Etappe)

1. **Backup zuerst:** Neue Migration `learning_version = 3`. Bevor sie etwas ändert, kopiert sie alle JSONs
   (Module, todos, timelog, Einstellungen, Klausurplan) nach `data/backups/vor-umbau-3_<Zeit>/` – genau wie beim
   letzten Umbau. Der Ordner landet auch im Daten-Repo.
2. **Nichts wird gelöscht, nur ergänzt:** Checks, Wochentrainings, Antworten, Bewertungen, Rückmeldungen, Zeiten
   und Notizen bleiben Byte für Byte erhalten. Neue Dinge (Punkte, Fokus, Analyse, Kalender) bekommen eigene Felder.
3. **Gegenprobe:** Nach der Migration wird geprüft, dass Anzahl Fragen, Antworten, Sessions, Rückmeldungen und
   Zeiteinträge gleich geblieben sind. Sonst wird nichts gespeichert.
4. **Zurück möglich:** Ein Schalter (wie `LEARNING_V2`) lässt die alte Oberfläche wiederherstellen, solange wir testen.

---

## 2. Die Änderungen im Einzelnen

### 2.1 Quiz ersetzt Checks und Wochentraining (Punkt 1)
- Reiter „Checks“ verschwindet aus der Navigation, aus den Vorlesungsseiten und aus dem Ablauf. Alle Checks bleiben
  gespeichert und zählen weiter für den Wissensstand (Verlauf, FSRS, Problemthemen). Unter Einstellungen →
  „Ausgeblendet“ kannst du alte Checks noch ansehen.
- Reiter „Wochentraining“ heißt „Quiz“. Ablauf wie bisher: Modul wählen, 5/10/15 Fragen, Fokus-Modus,
  Selbstbewertung, Tipps, „Fehler melden“.
- **Keine To-dos mehr** für Check 1, Check 2 und Wochentraining. Bereits erledigte Häkchen bleiben in todos.json.
- **Tagesziel je Modul:** Zähler „3/5“ auf Heute, Quiz-Seite und Seitenleiste. Jede beantwortete Quizfrage zählt.
  Kein Rückstand: Der Zähler beginnt jeden Tag bei 0. Mehr als 5 ist jederzeit möglich (z. B. „12/5“, grün).
- **Fragenformat bleibt:** Vorhandene Fragen (SC/MC) werden unverändert wiederverwendet.
- **Inhalt:** alle Minithemen der Vorlesungen, die du schon bearbeitet hast (siehe Frage F5).
- **Auswahl der Fragen (neu, ohne KI):** Für jedes Minithema eine Dringlichkeit aus
  1. Fokus (aus deiner Analyse: Altklausur > Aufgabenblatt > nur Vorlesung, siehe 2.3),
  2. Wissensstand (wie viele Punkte fehlen noch bis „sicher“, FSRS fällig, letzte Antwort falsch),
  3. Abdeckung bis zur Klausur: Die App rechnet je Modul aus, wie viele Quiz-Tage bis zur Klausur bleiben, und
     sorgt dafür, dass jedes noch nicht sichere Minithema rechtzeitig drankommt (lange nicht gefragt → steigt).
  Die bewährten Regeln bleiben: Übungsschwächen „lief schlecht“ zuerst, nie zwei falsche am selben Tag, höchstens
  zwei Fragen derselben Vorlesung hintereinander.
- **Zeit:** Beim Start eines Quiz läuft der Timer automatisch (Kategorie „Quiz“), „Pausieren“ und „Beenden“ stoppen
  ihn, „Weiter“ startet ihn wieder.

### 2.2 Wissensstand mit Punkten (Punkt 2)
- Bewertungen schwer / mittel / einfach bleiben unverändert.
- Neu: **Punkte je Minithema, 3 Punkte = sicher.** Jedes „einfach“ im Quiz = 1 Punkt. „Sicher“ aus einer Aufgabe =
  1 Punkt (einmalig je Minithema, siehe F1). Das FSRS-System für die Wiederholungsabstände läuft im Hintergrund weiter,
  bestimmt aber nicht mehr, was „sicher“ heißt.
- Die Punkte werden **aus dem gespeicherten Verlauf berechnet**, nicht separat gespeichert. Dadurch zählen alle
  bisherigen „einfach“-Antworten aus Checks und Wochentraining sofort mit, und nichts kann auseinanderlaufen.
- Anzeige: Statt „neu / unsicher / wird sicher / sicher“ künftig „0/3 · 1/3 · 2/3 · sicher“ in den Wissensstand-Chips.

### 2.3 Fokus je Modul (Punkt 3)
- Neuer Bereich im Modul (Reiter „Fokus“ oder oben im Reiter „Wissensstand“, siehe F17):
  1. Großes Textfeld für deine Analysen (Altklausuren, Aufgabenblätter, Vorlesung), frei beschreibbar, wird gespeichert.
  2. Darunter alle Minithemen mit Fokus-Stufe, per Klick änderbar:
     **Altklausur** (am stärksten) · **Aufgabenblatt** · **Vorlesung** · optional **Raus** (nicht abfragen).
- Knopf „Fokus aus Analyse vorschlagen“: **eine** Haiku-Anfrage je Modul (Analyse + Liste der Minithemen mit Titel und
  Kurzinhalt, keine PDFs) → Vorschlag für jedes Minithema. Läuft nur, wenn du die Analyse geändert hast
  (Prüfsumme) und du klickst. Neue Minithemen aus späteren Vorlesungen bekommen beim nächsten Klick ihren Vorschlag.
- **Deine Klicks gewinnen immer:** Jede von dir geänderte Stufe wird als „von dir gesetzt“ markiert und von keinem
  späteren Vorschlag überschrieben.
- Zusätzlich zählt weiter, was die App schon weiß: „kommt im Blatt dran“ (Zuordnung der Übungsblätter) hebt ein
  Minithema mindestens auf „Aufgabenblatt“, falls du nichts anderes gesetzt hast.

### 2.4 Antwortoptionen gleich ausführlich (Punkt 1, letzter Spiegelstrich)
- **Neue Fragen:** Regel im Fragen-Prompt: alle Optionen gleich lang (±20 %), gleich detailliert, gleicher Satzbau;
  keine Signalwörter („immer“, „nie“) nur in falschen Optionen. Danach eine kostenlose Prüfung im Code (Längen
  vergleichen): fällt die richtige Option auf, wird die Frage aussortiert und neu erzeugt.
- **Vorhandene Fragen:** Zuerst prüft die App ohne KI alle gespeicherten Fragen (richtige Option deutlich die längste,
  bei MC die richtigen deutlich länger als die falschen, auffällige Wörter). Ergebnis: Liste „auffällige Fragen“ je
  Modul unter Einstellungen. Für die auffälligen Fragen erzeugt die KI auf Klick Umformulierungen (nur die Optionen
  werden umgeschrieben, Reihenfolge und richtige Antwort bleiben gleich, damit deine bisherigen Antworten stimmen).
  Du siehst alt und neu nebeneinander und übernimmst einzeln oder alle. Die alte Fassung bleibt in der Frage gespeichert.

### 2.5 Fristen im Wochenplan (Punkt 4)
- Upload und Nacharbeit werden **ein To-do**: „Vorlesung X nacharbeiten (inkl. Upload)“, fällig 2 Tage nach dem
  Termin, nur wenn die Vorlesung stattfindet (ausgefallene Termine, Ferien → kein To-do). Erledigt, wenn die
  Nacharbeit gespeichert ist (Upload ist ein Teilschritt davon). Alte Häkchen bleiben gültig.
- Übungsblätter mit den neuen Fälligkeiten aus deiner Tabelle (Bezugspunkt: siehe F7).

### 2.6 Zweiter Durchgang Übungsblätter (Punkt 5)
- Jedes Übungsblatt (außer VWL Tutorium) bekommt automatisch ein zweites To-do „Blatt X – 2. Durchgang“, eingeplant
  in der Klausurvorbereitung (siehe 2.10).
- Auf der Übungsseite: Schalter „2. Durchgang einplanen“ (an = Standard), damit kannst du einzelne Blätter abwählen.
- Für den 2. Durchgang ein zweites, gleiches Rückmelde-Schema (Lief gut / Ging so / Lief schlecht). Das erste
  bleibt unverändert, beide werden angezeigt. Der 2. Durchgang wird ebenfalls den Minithemen zugeordnet (eine
  Haiku-Anfrage je Blatt, wie heute) und fließt in Fokus/Quiz ein.

### 2.7 Ansichten (Punkt 6)
- Wochenübersicht: die 5 Modul-Blöcke (Wochenablauf-Karten) entfallen.
- Modulseite: der Wochen-Block im Kopf entfällt.
- Heute: nach „Morgen“ ein Abschnitt „Übermorgen“.
- Neuer Reiter „Notizen“ in der Seitenleiste: je Modul ein Abschnitt mit einem Textfeld. Die vorhandenen Notizen je
  Modul (Organisatorisches + Freie Notizen + alte Kapitel-Notizen) werden einmalig zu einem Text zusammengeführt
  (mit kleinen Zwischenüberschriften, damit nichts verloren geht). Die Original-Felder bleiben im Hintergrund
  gespeichert. Der Modul-Reiter „Notizen“ entfällt.

### 2.8 Timer (Punkt 7)
- Neue Kategorie „Vorlesungen“ (für Zeit in der Vorlesung selbst, frei oder per Knopf beim Termin auf Heute).
- Start-Knopf auf jeder Aufgabenseite: Vorlesungsseite (Nacharbeit/Upload), Übungsseite (1. und 2. Durchgang),
  Quiz (automatisch), Klausurvorbereitungs-To-dos, eigene To-dos.
- Lernzeit-Seite: Tagessumme unter jedem Tag (Einträge nach Tag gruppiert). Alle Zeiten ab 60 Min als „1 h 25 min“,
  alle Diagramm-Achsen in Stunden.

### 2.9 Kalender in der Wochenübersicht (Punkt 8)
- **Kein eigener Server nötig.** Die App läuft auf share.streamlit.io bereits auf einem Server; der kann deinen
  öffentlichen iCloud-Link selbst abrufen (lesend, z. B. alle 15 Min zwischengespeichert). `webcal://` wird intern
  zu `https://`. Neue Bibliotheken: `icalendar` und `recurring-ical-events` (für Wiederholungstermine).
- Der Link wird unter Einstellungen eingetragen und in deinen Einstellungen im **privaten Daten-Repo** gespeichert,
  nicht im Code-Repo (siehe F12).
- Wochenkalender (Mo–So, Stundenraster) zeigt: Lernzeiten aus deinem Apple-Kalender (Hintergrund), Vorlesungen und
  Übungen aus dem Stundenplan, die festen Termine unten, Klausuren, und die eingeplanten Lernblöcke.
- **Automatische Verteilung (ohne KI):** Die offenen To-dos werden nach Frist und Priorität in die Lernzeiten gelegt.
  Blocklänge = voraussichtliche Dauer laut Zeiterfassung (Mittelwert der letzten Einträge derselben Aufgabenart
  und desselben Moduls; z. B. „Mathe Übungsblatt“). Fehlt eine Zeit, fragt die App einmal nach einem Startwert
  (kleines Formular je Aufgabenart × Modul); sobald echte Zeiten da sind, ersetzen sie den Startwert.
  Die tägliche Quiz-Zeit (5 Fragen × 5 Module) wird als eigener Block reserviert.
- **Selbst anordnen:** Blöcke per Ziehen verschieben (siehe F13 zur Technik) oder per Klick „verschieben auf …“.
  Von dir verschobene Blöcke bleiben, wo du sie hingelegt hast.
- **Übrig:** Unter dem Kalender „Passt nicht in deine Lernzeiten: …“ mit Summe in Stunden.
- Ersatz, falls der Link fehlt oder nicht lädt: Lernzeiten direkt in der App eintragen (Wochenmuster + Ausnahmen).
- Feste Termine aus deiner Liste kommen in `config.json` → Kalender (kein privater Link, nur Datum/Uhrzeit/Titel).
  Für die ExRW-Übungsklausur zwei Optionen mit Auswahl „Option 1 / Option 2“; bis du wählst, werden beide angezeigt
  und die Zeit beider Optionen freigehalten.

### 2.10 Reiter Klausurvorbereitung (Punkt 9)
- Seite „Klausur-Lernplan“ heißt „Klausurvorbereitung“. Der genannte Erklärtext und die 90-Minuten-Blöcke entfallen.
- **Übersicht je Modul:** x von y Minithemen sicher (Balken), aufklappbar: Liste der noch nicht sicheren Minithemen
  mit Punktestand und Fokus.
- **To-dos je Modul** (erscheinen ab dem eingeplanten Tag auch im Wochenplan, mit Timer):
  - Altklausuren 1–5 (Knopf „auf 10 erweitern“),
  - 2. Durchgang der Übungsblätter (siehe 2.6),
  - Statistik: Cheat Sheet erstellen · R-Outputs lesen lernen
  - Mathe: Rechenregeln lernen
  - ExRW: Moodle-Quiz üben
  - I&F: Formeln üben, die nicht in der Formelsammlung stehen · Moodle-Quiz machen
  - VWL: KI-Quiz machen
- **Verteilung ab 26.01.2027** bis zum Tag vor der jeweiligen Klausur (I&F 08.02., VWL 09.02., Mathe 12.02.,
  ExRW 15.02., Statistik 17.02.), nach Klausurreihenfolge gewichtet, mit den Lernzeiten aus dem Kalender und den
  Dauern aus der Zeiterfassung. Ohne KI, wird bei jedem Öffnen neu gerechnet.
- **Machbarkeits-Rechnung** oben auf der Seite: benötigte Stunden je Modul vs. verfügbare Lernzeit bis zur Klausur.
  Ist es zu eng, Vorschlag, welche Blöcke früher starten (z. B. „2. Durchgang Mathe ab 07.01.“).

**Vorab-Schätzung (grob, ohne deine echten Zeiten):**

| Posten | Menge | Annahme | Stunden |
|---|---|---|---|
| Altklausuren | 5 × 5 Module | je ~2 h inkl. Korrektur | ~50 h |
| 2. Durchgang Blätter | ~66 Blätter (ohne VWL-Tut.) | je ~1–1,5 h | ~66–100 h |
| Zusatz-To-dos | 8 | je ~2 h | ~16 h |
| Quiz | 25 Fragen/Tag | ~40 Min/Tag | ~15 h |
| **Summe** | | | **~150–180 h** |
| Verfügbar 26.01.–17.02. | 23 Tage × 6 h | | **~138 h** |

Dazu kommt: Bis 06.02. laufen noch Vorlesungen mit Nacharbeit und Blättern, und I&F/VWL sind schon am 8./9.02.
dran – für sie bleiben nur ~13 Tage. **Es wird also zu eng.** Mein Vorschlag: Den 2. Durchgang der Übungsblätter
schon ab 07.01.2027 (nach den Ferien, in kleinen Portionen) oder sogar in den Weihnachtsferien beginnen, zuerst
I&F und VWL. Die App rechnet das mit deinen echten Zeiten genau nach.

---

## 3. Datenmodell (neue Felder, alles nur ergänzt)

| Wo | Neues Feld | Inhalt |
|---|---|---|
| Modul-JSON | `focus_analysis` | `{text, updated_at, hash}` – dein Analyse-Text |
| Modul-JSON | `focus` | `{minithema_id: {level: "altklausur"/"blatt"/"vorlesung"/"raus", by: "ai"/"user", at}}` |
| Modul-JSON | `focus_ai_hash` | Prüfsumme der Analyse beim letzten Vorschlag (nur neu auswerten bei Änderung) |
| Modul-JSON | `exercise_feedback2[blatt]` | Rückmeldung 2. Durchgang (gleiches Schema wie `exercise_feedback`) |
| Modul-JSON | `second_round_off` | Liste abgewählter Blätter |
| Modul-JSON | `question_reviews[frage]` | Vorschlag neue Optionen, Status, alte Fassung |
| Modul-JSON | `notes_merged` | zusammengeführter Notiztext (alte Felder bleiben) |
| Modul-JSON | `exam_prep` | `{altklausuren: 5 oder 10}` |
| sessions | `kind: "training"` | bleibt; neue Quiz-Durchgänge ebenso (`label` „Quiz“) – keine Umbenennung in den Daten |
| todos.json | Schlüssel bleiben | neue Schlüssel für Nacharbeit-kombiniert, 2. Durchgang, Klausur-To-dos |
| timelog.json | Kategorie „Vorlesungen“, „Quiz“ | bestehende Einträge unverändert |
| settings | `calendar_url`, `study_times` (Ersatz), `duration_defaults` | privat im Daten-Repo |
| extra `calendar_plan` | `{block_id: {day, start, pinned}}` | von dir verschobene Blöcke |
| config.json | `app.events` | deine festen Termine |

Punkte und Tagesziel-Zähler werden **berechnet**, nicht gespeichert (aus `mastery[...].history` bzw. den
Antworten der Quiz-Sessions des Tages).

---

## 4. Betroffene Dateien

| Etappe | Dateien |
|---|---|
| Migration/Backup | `utils/migration.py`, `app.py` |
| Quiz & Ziel | `views/common.py` (PAGES, Etiketten), `views/training_center.py`, `views/session_ui.py`, `utils/sessions.py`, `utils/planner.py`, `views/progress.py`, `views/module_tabs/ablauf.py`, `views/module_tabs/lecture_page.py`, `views/check_center.py` (nur noch Archiv), `views/archive_view.py`, `views/today_view.py`, `app.py` (Seitenleiste) |
| Punkte | `utils/mastery.py`, `views/progress.py` |
| Fokus | neu `utils/focus.py`, neu `views/module_tabs/focus_tab.py`, `utils/sessions.py`, `utils/ai.py` (Aufgabe „focus“) |
| Optionen | `utils/question_bank.py`, neu `views/question_review.py` |
| Fristen | `utils/planner.py`, `config.json` (`deadlines`) |
| 2. Durchgang | `utils/units.py`, `views/module_tabs/exercise_page.py`, `utils/sessions.py`, `utils/planner.py` |
| Ansichten/Notizen | `views/dashboard.py`, `views/module_view.py`, `views/today_view.py`, neu `views/notes_view.py`, `views/common.py` |
| Timer | `utils/timelog.py`, `views/time_view.py`, `views/common.py`, Aufgabenseiten |
| Kalender | neu `utils/calendar_feed.py`, neu `utils/scheduler.py`, `views/dashboard.py`, `views/settings_view.py`, `requirements.txt`, `config.json` |
| Klausurvorbereitung | `utils/exam_plan.py` (neu geschrieben, alter Plan bleibt als Datei), `views/exam_plan_view.py`, `utils/planner.py` |
| Überall | `tests/`, `CLAUDE.md` |

---

## 5. Reihenfolge (Etappen – nach jeder testest du)

| Etappe | Inhalt | Risiko |
|---|---|---|
| **E1** | Backup + Migration v3 (nur Backup und Notizen zusammenführen), Ansichten: Modul-Blöcke weg, Wochen-Block weg, „Übermorgen“, Reiter „Notizen“ | gering |
| **E2** | Timer: Kategorie Vorlesungen, Start-Knöpfe auf Aufgabenseiten, Tagessummen, „1 h 25 min“, Achsen in Stunden | gering |
| **E3** | Fristen neu + kombiniertes Nacharbeit-To-do; Checks/Training keine To-dos mehr | mittel |
| **E4** | Quiz statt Checks/Wochentraining, Tagesziel 5/Modul, Punkte (3 = sicher), Timer im Quiz | mittel–hoch |
| **E5** | Fokus je Modul (Textfeld, Stufen, KI-Vorschlag) → fließt in die Quiz-Auswahl; Optionen-Prüfung neuer Fragen | mittel |
| **E6** | Prüfung vorhandener Fragen auf auffällige Optionen + Vorschläge zum Übernehmen | gering (nur auf Klick) |
| **E7** | Zweiter Durchgang Übungsblätter | gering |
| **E8** | Kalender (iCloud-Link, Stundenplan, feste Termine, Lernblöcke, Übrig-Liste) | mittel |
| **E9** | Klausurvorbereitung neu (Übersicht, Altklausuren, Zusatz-To-dos, Verteilung ab 26.01., Machbarkeit) | mittel |

E7 kann bei Bedarf vor E5 rutschen, falls du früher mit dem 2. Durchgang anfangen willst.

---

## 6. API-Tokens (Punkt 10)

Ohne KI laufen: Zeiterfassung, Fristen, To-dos, Kalender, Verteilung, Punkte, Tagesziel, Übersichten,
Machbarkeit, die Längenprüfung der Optionen und die Quiz-Auswahl. Folien werden wie bisher **nur einmal** beim
Upload gelesen; Fragen bekommen nur die gespeicherten Kurzinhalte und die Folientexte der nötigen Minithemen,
nie die PDFs. Fragen entstehen in Paketen und werden bis zu 3-mal wiederverwendet.

**Grobe Schätzung (Tokens):**

| Schritt | Wie oft | Eingabe | Ausgabe | Modell |
|---|---|---|---|---|
| Fokus-Vorschlag | 1× je Modul + bei Änderung | ~10–15 Tsd. | ~3–5 Tsd. | Haiku |
| Optionen vorhandener Fragen umschreiben | einmalig, nur auffällige (geschätzt 100–300 Fragen) | ~150–400 Tsd. gesamt | ~60–150 Tsd. gesamt | Sonnet (oder Haiku, siehe F16) |
| 2. Durchgang zuordnen | 1× je Blatt (~66) | ~5–8 Tsd. je Blatt | ~1 Tsd. | Haiku |
| **Neue Quizfragen** | laufend | ~15 Tsd. je Paket (Systemprompt gecacht) | ~3–4 Tsd. je Paket | Sonnet |

Quiz pro Woche: 25 Fragen/Tag ≈ 175 Fragen/Woche. Durch Wiederverwendung (max. 3×) und vorhandenen Vorrat schätze
ich anfangs ~60–100 neue Fragen/Woche ≈ 10–17 Pakete ≈ **150–250 Tsd. Eingabe + 35–70 Tsd. Ausgabe pro Woche**,
später weniger, weil der Vorrat wächst. Neue Vorlesungen (Upload, Minithemen) kosten wie bisher.

**Am teuersten:** das Erzeugen neuer Quizfragen (Sonnet, große Ausgabe mit Tipps und Begründungen) – mit Abstand.
Danach einmalig das Umschreiben der auffälligen Optionen. Sparmöglichkeit: Fragen auf Vorrat nachts/auf Klick
erzeugen statt beim Quizstart, und „Tipps“ erst bei Bedarf erzeugen (heute schon möglich, spart ~25 % Ausgabe).

---

## 7. Offene Fragen

Zu jeder Frage steht mein Vorschlag – ein „ok“ reicht, wenn er passt.

**Wissensstand / Punkte**
- **F1** Was ist „Sicher in einer Aufgabe“? (a) Nacharbeit-Zusammenfassung „SICHER“, (b) Übungsblatt-Rückmeldung
  „Lief gut“ für die Aufgabe, (c) beides. *Vorschlag: beides, zusammen höchstens 1 Punkt je Minithema.*
- **F2** Zählen die bisherigen „einfach“-Antworten aus Checks und Wochentraining rückwirkend? *Vorschlag: ja.*
- **F3** Zählt „einfach“ auch, wenn die Antwort falsch war oder ein Tipp benutzt wurde? *Vorschlag: nein, nur richtig
  und ohne Tipp.*
- **F4** Kann ein Minithema wieder unsicher werden (z. B. durch „schwer“ oder eine falsche Antwort nach „sicher“)?
  *Vorschlag: Punkte bleiben, aber eine falsche Antwort zieht 1 Punkt ab; FSRS fragt sichere Themen trotzdem
  gelegentlich zur Wiederholung.*

**Quiz**
- **F5** Ab wann gehört ein Minithema in den Quiz-Pool: sobald der Upload fertig ist (Minithemen da) oder erst, wenn
  die Nacharbeit gespeichert ist? *Vorschlag: ab Upload, damit nichts fehlt, auch bei Vorlesungen ohne Nacharbeit.*
- **F6** Ein laufender, halb fertiger Check: als Quiz zu Ende machen oder verwerfen (Antworten bleiben)?
  *Vorschlag: Antworten bleiben, der Rest wird nicht mehr angeboten.*

**Fristen**
- **F7** Worauf beziehen sich „derselben Woche“ / „Folgewoche“? Bei Statistik ist die Vorlesung donnerstags – „Dienstag
  derselben Woche“ läge vor der Vorlesung. *Vorschlag: Bezug ist die Woche, in der das Blatt veröffentlicht wird bzw.
  die zugehörige Vorlesung stattfindet; für Statistik also der Dienstag nach der Donnerstags-Vorlesung.* Bitte kurz
  bestätigen oder je Modul korrigieren.
- **F8** Upload + Nacharbeit als **ein** To-do: gilt es als erledigt, wenn die Nacharbeit gespeichert ist?
  *Vorschlag: ja.*

**Zweiter Durchgang / Klausurvorbereitung**
- **F9** Zweiter Durchgang erst ab 26.01. oder früher (siehe Rechnung oben)? *Vorschlag: ab 07.01., I&F und VWL zuerst.*
- **F10** Altklausuren: Sind schon je Modul 5 hochgeladen (Reiter Dateien, Typ „Altklausur“)? Sollen die Altklausur-
  To-dos auf die hochgeladenen Dateien verweisen? *Vorschlag: ja, sonst „Altklausur 1–5“ ohne Datei.*
- **F11** Der alte Klausur-Lernplan (90-Min-Blöcke, Erledigt-Häkchen) – nur ausblenden, Daten behalten? *Vorschlag: ja.*

**Kalender**
- **F12** Darf der iCloud-Link in deinen Einstellungen im privaten Daten-Repo liegen (nicht im Code-Repo)? Alternative:
  Streamlit-Secrets (musst du dann selbst auf share.streamlit.io eintragen). *Vorschlag: Daten-Repo, Feld in den
  Einstellungen.*
- **F13** Blöcke per Ziehen anordnen geht in Streamlit nur mit einer Zusatzkomponente (`streamlit-calendar`,
  ein Kalender wie in Google/Apple). Einverstanden? Sonst Verschieben per Klick. *Vorschlag: Komponente, mit
  Klick-Verschieben als Ersatz auf dem Handy.*
- **F14** Startwerte für Dauern: Soll ich sie jetzt mit dir festlegen (z. B. Nacharbeit 90 Min, Übungsblatt 120 Min,
  Altklausur 120 Min) oder fragt die App bei Bedarf? *Vorschlag: App fragt, mit diesen Werten vorausgefüllt.*
- **F15** Dein Apple-Kalender enthält nur die Lernzeiten? Oder auch andere Termine, die keine Lernzeit sind?
  *Vorschlag: alles aus diesem Kalender = Lernzeit.*

**Sonstiges**
- **F16** Umschreiben der auffälligen Optionen mit Sonnet (beste Qualität) oder Haiku (günstiger)?
  *Vorschlag: Sonnet, ist einmalig.*
- **F17** Fokus-Bereich: eigener Modul-Reiter „Fokus“ oder oben im Reiter „Wissensstand“? *Vorschlag: eigener Reiter.*
- **F18** Notizen: Die „eigenen Notizen“ auf den Upload-Seiten der Vorlesungen steuern die Minithemen – sollen die
  auch in den Reiter „Notizen“ (nur zum Lesen) oder bleiben sie nur bei der Vorlesung? *Vorschlag: bleiben bei der
  Vorlesung.*
- **F19** Modul-Ablauf: Statt 6 Schritt-Pillen künftig „Nacharbeit (inkl. Upload) · Übungsblatt · 2. Durchgang“
  plus Punktestand der Vorlesung? *Vorschlag: ja.*
- **F20** Start-Knopf „bei jeder Aufgabe“: Reichen Vorlesungsseite, Übungsseite, Quiz, Klausur-To-dos und eigene
  To-dos? *Vorschlag: ja.*
