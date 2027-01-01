# Amelies Lern-App (Streamlit, BWL 1. Semester LMU)

Nutzerin ist Nicht-Programmiererin: Antworten auf Deutsch, einfach erklärt. Nach jeder Änderung: testen,
committen, auf den Arbeits-Branch pushen und sagen, dass sie auf share.streamlit.io „Reboot app“ drücken muss.

**WICHTIG – sonst kommt nichts in der App an:** Die App auf share.streamlit.io läuft vom Branch
`claude/streamlit-bwl-learning-platform-c129um` (Standard-Branch des Repos). Jede fertige, getestete Änderung
zusätzlich dorthin bringen: `git fetch origin claude/streamlit-bwl-learning-platform-c129um`, den Branch in den
Arbeits-Branch mergen (Konflikte lösen, erneut testen), dann
`git push origin HEAD:claude/streamlit-bwl-learning-platform-c129um`. Die Nutzerin hat das ausdrücklich so
gewünscht (dauerhafte Erlaubnis). Erst danach „Reboot app“ sagen. Nie force-pushen.
Keine Secrets (API-Key, GitHub-Token, App-Passwort) ins Repo.

## Aufbau
- `app.py` – Login, Seitenleiste (Navigation als Buttons, darunter direkt die Module mit Farbe/Symbol – kein eigener
  Punkt „Module“), Routing über `PAGES` in `views/common.py`,
  Zurück-Button oben auf jeder Seite (Verlauf in `views/common.py`: `track_history`/`go_back`, Reiter mit `on_change="rerun"`).
  Seite/Modul/Einheit stehen in der Adresse (`?seite=…&modul=…&einheit=…`); ein kleines Skript (`st.html`, Container
  `watchdog`) lädt die Seite neu, wenn nach einer Pause „Verbindung verloren“ hängen bleibt (nur wenn `/_stcore/health`
  antwortet) und setzt das Cookie `lernapp_mobile` (`common.is_mobile`: Wochenübersicht auf dem Handy als Liste).
  `.streamlit/config.toml`: `disconnectedSessionTTL` 8 h, `websocketPingInterval` 25. Design-CSS in `app.py`
  (Kacheln für Kennzahlen `kpis`, Pillen-Reiter, Handy: To-do-Zeilen und Wochen-Navigation `weeknav` kompakt).
- `config.json` – Module (Farbe, Material-Symbol, Stundenplan, Kapitel inkl. `nr`, Vorlesungen, Übungen, Fristen-Wochentage `deadlines`,
  Klausurformat `exam_format`: mc_multi / sc4 / open / mixed, VWL und I&F = open (freie Aufgaben) → Karten-Prompt und Quiz), Kalender.
  Mathe-Tutorium: Raum M 110 (Hauptgebäude, Geschw.-Scholl-Pl. 1); `storage.ROOM_MOVES` korrigiert alte Räume auch im
  gespeicherten Stundenplan. Im Stundenplan stehen nur Vorlesungen (`storage.in_timetable`: keine Übungen/Tutorien), und er steht nur noch
  auf „Heute“ (Wochenübersicht ohne Raster, nur Klausur-/Kalender-Hinweise und Aufgabenliste); Übungsblätter,
  To-dos und Modulseite bleiben. I&F-Kapitel mit `nr` (k1 = 1, k2 = 3 … k4 = 5, syllabus_version 3).
- `utils/` – `storage.py` (JSON in `data/`, Cloud-Sync), `cloud_sync.py` (GitHub-Repo, PDFs werden erst bei Bedarf geladen),
  `units.py` (Vorlesungen/Übungen = Einheiten), `planner.py` (To-dos, Fristen), `learning.py` (Folienanalyse, Karten
  inkl. Abdeckung jeder Seite und Prüfdurchgang, Definitionen, Seiten mit Abbildungen genau lesen),
  `spaced_repetition.py` (FSRS mit Klausurtermin: Zielquote, Endspurt, neue Karten pro Tag), `ai.py` (Anthropic, Modell pro Aufgabe in `TASKS`),
  `textbook.py` (Lehrbuch, nur für Tutor), `exam_tasks.py` (Aufgaben aus Altklausuren auslesen, je Aufgabe die
  nötigen Vorlesungen), `script.py` (ganzes Skript im Reiter Dateien → je Vorlesung ihr Teil laut
  „Skript 1.1–1.4“ im Thema; fließt in die Vorbereitung ein, ohne Folien Vorbereitung nur aus dem Skript), `definitions.py`, `exam_plan.py` (Klausur-Lernplan ab 26.12. – vorerst nicht anfassen, wird später gemeinsam angesehen), `weakness.py`, `notify.py` (ntfy-Push).
- `views/` – `today_view.py` (ohne Klausur-Countdown und Schwachstellen) und `dashboard.py` (Wochenübersicht mit eigener
  Zeile „Karteikarten“, ohne Lernfahrplan; beide mit eigenen To-dos in todos.json → `_custom`),
  `cards_center.py` (Karteikarten: Lernstand, Empfehlung, freie Auswahl mit Filtern wie „schwach“, Liste aller Karten
  zum Bearbeiten/Löschen, Focus Mode ohne Seitenleiste mit Zurück und Feedback-Button → KI formuliert um; Enter im
  Antwortfeld löst auf; „Lernen“ auf Heute/Wochenplan/Modulseiten öffnet direkt den Focus Mode via `start_focus`),
  `quiz_center.py` (Quiz: Fragen zu gewählten Vorlesungen, Focus Mode Frage für Frage, Mehr Infos, Tutor-Rückfragen),
  Formelsammlung entfernt (keine Seite, Modul-Reiter heißt nur „Notizen“, kein Formel-Schritt; `formulas.py`/
  `formulas_tab.py` und die Daten bleiben ungenutzt erhalten; Notizen ohne „Fragen fürs Tutorium“, Daten bleiben), `settings_view.py` (mit Reitern
  Export und Backup aus `export_view.py`), Abhak-Knöpfe statt Kästchen (`common.done_button`: grün mit Haken / gestrichelt offen; Ablauf, Vorlesungs- und
  Übungsseite). Übungsseite nur Blatt, Musterlösung, „Rückmeldung zum Blatt“ (Lief gut / Ging so / Lief schlecht,
  Felder good/mid/bad, `units.exercise_feedback`, data["exercise_feedback"][unit_id]; kein Chat-Prompt, keine Fragen
  fürs Tutorium, keine eigene Lösung, keine Karten), Kasten „Kommt im Blatt dran“ je Minithema mit Aufgaben und
  Bewertung (Punkt grün/orange/rot, `mastery.exercise_rating`; Warnung, wenn der Blatttext nicht lesbar ist). Die Rückmeldung fließt über `learning.feedback_block` in Karten,
  Ausdünnen und Quiz ein und über `exams.weak_points` in die Korrektur (Quiz-Freitext, Klausuraufgaben). Priorität einer Karte
  direkt an der Karte umstellbar (`study.priority_picker`: Focus Mode und Durchsehen). `module_view.py` (Reiter Ablauf / Lernen & Klausur /
  Definitionen / Dateien / Notizen), `module_tabs/` (Vorlesungs- und Übungsseiten, Lernen mit Reiter Klausuraufgaben (`exam_tasks_tab`: echte
  Altklausur-Aufgaben nur zu den gewählten, schon gehörten Vorlesungen, Auswerten/Korrigieren/Tipp/Tutor), Tutor …).

## Neues Lernsystem (`planner.LEARNING_V2 = True`, seit 07.11.2026; Plan: `UMSETZUNGSPLAN.md`)
Pro Vorlesung 6 Schritte (seit 10.11.2026): 1 Upload → 2 Nacharbeit → 3 Check 1 → 4 Übungsblatt → 5 Check 2 →
6 Wochentraining. Kein Aufholplan mehr (`catchup.py` gelöscht, Nutzerin plant selbst). `False` stellt das alte
Karteikarten-/Quiz-System mit allen Lernständen wieder her (Code bleibt; Tests dafür mit Fixture `old_system`).
- **Daten bleiben:** `utils/migration.py` läuft einmal pro Modul (`learning_version = 2`): Backup aller JSONs nach
  `data/backups/vor-lernsystem-2_<Zeit>/` (Cloud-Sync lädt `backups/` nur bei Bedarf), Karten bleiben Byte für Byte in
  `cards` (nur Markierung `cards_archived` mit Prüfsumme), Gegenprobe, sonst nichts speichern. Vorher schon
  nachbereitete Vorlesungen → `legacy_lectures` (kein Check-To-do, nur Wochentraining). Alte Karten nur noch unter
  Einstellungen → Ausgeblendet (`views/archive_view.py`); Umrechnung Gar nicht/Etwas → schwer, Gut → mittel,
  Perfekt → einfach (`mastery.ARCHIVE_GRADE`). Karten nie löschen.
- **Upload** (Reiter „Upload“, Schlüssel weiterhin `nachbereitet`; `views/module_tabs/nacharbeiten.py`): KEIN
  Folienraster – 1 Umfang & Hinweise: je Foliendatei „Von/Bis Folie“ und „Genau lesen“ Alle / Nur mit Abbildungen /
  Keine plus „Nicht genau lesen (Folien)“ als Bereichsliste (`notes.scopes[doc] = {from, to, read, text_only}`,
  `topics.exact_candidates`, `parse_pages`), Wichtig (`emphasized`), Streichen (`skip`), Sonstiger Hinweis
  (`card_hint`, Vorrang), eigene Notizen; automatisch ausgelassene Folien (Titel/Orga, schon in früheren VL –
  `topics.suggest_exclusions`, `doc.excluded_slides`) nur als Liste mit „Doch lesen“ · 2 „Nacharbeiten abschließen“
  liest die ausgewählten Folien gründlich (Haiku, `topics.read_all`, Pakete à 12, bei abgeschnittener Antwort
  `ai.TruncatedError` → Paket halbieren; jedes Paket sofort gespeichert, „Weiter lesen“) und erstellt die Minithemen
  (`topics.create_topics`, Sonnet; lange Unterlagen in Abschnitten à 60 Seiten, zu lang → halbieren; ordnet alte
  Karten zu → `archive_map`; Definitionen → Reiter Definitionen ohne Karte) = Upload erledigt. Ausgelassen wird NUR, was sie ausgeschlossen hat; Beispiele nie abfragen, außer
  sie sagt es. Kein Tutor, kein Lehrbuch, keine Klausuraufgaben im neuen System.
- **Nacharbeit** (Reiter „Nacharbeit“, `utils/nacharbeit.py`, Schlüssel `nacharbeit`): Vorlesung im externen
  Claude-Chat mit dem Tutor-Prompt (`nacharbeit.TUTOR_PROMPT`, Popover zum Kopieren) nacharbeiten, Zusammenfassung
  (SICHER / WACKELIG / NICHT VERSTANDEN / NICHT GESCHAFFT / ALS NÄCHSTES ÜBEN) einfügen → data["nacharbeit"][VL],
  Haiku ordnet sie den Minithemen zu (`map_summary` → `mastery.apply_nacharbeit`: sicher → Einstieg MC, sonst SC und
  offen bis zur sicheren richtigen Antwort; `mastery.weak_notes` fließt in neue Fragen und die Korrektur ein).
- **Check 1 / Check 2** (Reiter „Checks“, Seite „Checks“): `sessions.halves` verteilt die Minithemen gemischt auf
  beide Checks (seit 28.11.2026: je Thema abwechselnd, zufällig aber fest je Vorlesung, Unterschied höchstens 1, Check 1
  bei Gleichstand eins mehr, je Check Folienreihenfolge; nach Check 1 bleibt dessen Auswahl fest, `part_ids`);
  Fragen eines Checks in zufälliger Reihenfolge; jedes Minithema der Hälfte
  kommt genau einmal dran, alles in ~30 Min (`CHECK_MINUTES`, `sessions._fit_minutes`: zu lang → Freitext → MC → SC).
  Nur wenn Zeit bleibt: zweite Frage für Schwaches aus Nacharbeit/Übung, Übungsstoff, in Check 2 Probleme aus Check 1,
  dann Auffüllen bis 15 (max. 3 je Minithema). Taschenrechner und Notizblatt gelten immer als vorhanden
  (`question_bank.TOOLS`, keine Schalter mehr). Selbstbewertung nach „Zurück“ änderbar (`sessions.rerate`: Stand
  vor der Frage aus `item.mastery_before` wiederherstellen, neu buchen; Schnappschüsse fertiger Sessions werden beim
  nächsten Start entfernt). Neue Fragen nach Folienreihenfolge gepackt (gleiche Folien nur einmal je Paket);
  genaues Lesen der Folien mit effort low; Voreinstellung „Genau lesen“ = Nur mit Abbildungen
  (`topics.READ_DEFAULT`; alte gespeicherte „Alle“ ohne `read_v` 2 gelten als Nur mit Abbildungen). Session hat `part`; alte Checks ohne `part` = ganze Vorlesung
  (`sessions.single_check` → keine Nacharbeit-/Check-2-To-dos). Check 2 fällig am Tag nach dem Übungsblatt
  (`planner.check2_due` = `step_due(…, "check2")`).
- **Wissensstand je Minithema** (`utils/mastery.py`): FSRS je Minithema, Leiter Single → Multiple Choice (seit
  01.12.2026 keine Freitext-/Zahl-Fragen mehr: `mastery.top_level` = mc, `question_bank.question_type` nur sc/mc;
  bei Multiple Choice kein Hinweis, wie viele richtig sind – weder in der Oberfläche noch in der Frage), falsch → Stufe runter, Tipp benutzt → zählt wie schwer, Übungs-Rückmeldung
  „schlecht“ → sofort fällig (`sessions.map_feedback`, Haiku). Archiv nur Hinweis (Reihenfolge, Einstieg MC bei
  „sicher“), gilt nicht als abgefragt.
- **Fragenspeicher** (`utils/question_bank.py`): Frage höchstens 3-mal, mind. 1 andere Session dazwischen; Klausurstil-
  Profil je Modul (einmal erzeugt) + Regeln im gecachten Systemprompt; nur Folien der benötigten Minithemen; neue
  Fragen in Paketen à 6 (`sessions.generate_batched`, jedes Paket sofort gespeichert, abgeschnitten → halbieren,
  Fortschrittsbalken), inkl. 3 Tipps, Begründung je Option, Musterlösung. Optionen werden nach dem Erzeugen gemischt
  (`question_bank.shuffle_options`: Single Choice 25 % je Position); Multiple Choice verlangt je Frage zufällig
  1–5 richtige (`richtige=k` in der Auftragszeile); Prompt verbietet Buchstaben-/Positionsverweise. Kein Formel-Tippen:
  Rechnen nur als Rechenweg-Auswahl oder Kopfrechnen mit glattem Ergebnis (Zahlfeld, exakt); Taschenrechner/Notizblatt
  immer vorhanden. Freitext bewertet Haiku (`grade_text`).
- **Sessions** (`utils/sessions.py`, Ansicht `views/session_ui.py`, Fokus-Modus): Checks siehe oben (~30 Min je 15
  Fragen); Wochentraining 5/10/15 Fragen, fortlaufend nummeriert, Auswahl (`sessions.training_focus`): Probleme aus
  Checks (letzte Antwort falsch/teilweise/schwer, `mastery.is_problem`) → Übungs-Schwächen → offene Nacharbeit →
  offen aus Checks; 60 % reserviert für Wiederholung (`REVIEW_SHARE` 0,6: 5 → 3, 10 → 6, 15 → 9; Rest auffüllbar; fällig laut FSRS → nie gefragt aus alten VL → schwächste). Selbstbewertung Schwer (rot) /
  Mittel (orange) / Einfach (grün), auch nach falscher Antwort. Seiten: `views/check_center.py` (PAGES["cards"]),
  `views/training_center.py` (PAGES["quiz"]).
- **To-dos** (`planner.generate_todos` → `planner.lecture_steps_todos`, `units.open_tasks`): je VL in fester
  Reihenfolge Upload (step 1, Schlüssel `…:nachbereitet`), Nacharbeit (2, `…:nacharbeit`), „Vorlesung X [Modul]
  Check 1“ (3, `…:check`), Übungsblatt (4), Check 2 (5, `…:check2`), Wochentraining (6, je Vorlesung, Schlüssel am
  Blatt `…:ex:…:training`, ohne Blatt `…:vl:…:training`; erst ab Umstellung; ein Training hakt alle offenen
  Trainings-To-dos des Moduls ab, die schon begonnen haben).
- **Fristen** (seit 14.11.2026, `planner.step_due`, `STEP_DAYS`): Upload am festen Upload-Tag
  (`deadlines.upload_weekday`: Mathe/ExRW Mo, VWL/I&F Di, Statistik Do), dann +2 Nacharbeit, +4 Check 1,
  +6 Übungsblatt, +8 Check 2, +10 Wochentraining (Mathe: Mi, Fr, So, Di, Do der Folgewoche). Blatt ↔ Vorlesung:
  `planner.sheet_lectures` (mit Kapitel: erste freie VL desselben Kapitels vor der Besprechung; ohne Kapitel: letzte
  freie VL vor der Besprechungswoche, z. B. I&F Blatt 1 → VL 27.10.); Blätter ohne Vorlesung behalten die alte Frist
  (`_old_exercise_due`, alte Wochentage `review_weekday`/`exercise_weekday` nur noch fürs alte System).
- **Frühere Vorlesungen** (`legacy_lectures`, vor der Umstellung nachbereitet): Nacharbeit und Check 1/2 freiwillig
  möglich (Schritt-Pille „optional“, gepunktet, anklickbar; Seite Checks → Abschnitt „Frühere Vorlesungen“), ohne
  To-do und ohne Frist.
- **Übungsblatt + Rückmeldung → Minithemen** (`sessions.map_feedback`, eine Haiku-Anfrage): Text von Blatt und
  Musterlösung (`sheet_docs`, max. 18 000 Zeichen) + Rückmeldung + alle Minithemen bis zur Vorlesung des Blatts (die
  des Blatts mit *, `exercise_scope`). Aufgaben → `mastery.set_exercise_hits` (mastery[mt]["exercise_hits"]), auch über
  mehrere Vorlesungen hinweg; Rückmeldung → `exercise_flags` (kind gut/mittel/schlecht: schlecht → sofort fällig, max. Single Choice;
  mittel → in 2 Tagen fällig, max. MC; beide offen bis zur sicheren richtigen Antwort; gut → Einstieg MC). Übungsstoff
  kommt häufiger dran: Abstand nach jeder Antwort × `mastery.EXERCISE_INTERVAL` (0,6). Neu zuordnen, wenn Rückmeldung oder Dateien sich ändern
  oder `FEEDBACK_MAP_VERSION` (4) steigt (`needs_exercise_mapping`, beim Check-/Trainingsstart und Knopf auf der
  Übungsseite, Kasten „Kommt im Blatt dran“). Übungsstoff zählt mehr (`mastery.in_exercise`): zweite Frage im Check,
  zuerst beim Auffüllen, Schwerpunkt „blatt“ im Wochentraining (nicht sicher), bevorzugt bei Wiederholung; neue
  Fragen im Stil der Aufgaben (`question_bank.generate`); Symbol in den Wissensstand-Chips.
- **Wochenablauf-Karten** (`progress.week_board`/`week_boards`/`week_cycle`): je Modul die Vorlesungen, deren Schritte
  in die Woche fallen (Upload diese Woche und Vorwoche), Schritt-Pillen anklickbar, Zähler erledigt/hängt, „Aus
  früheren Wochen“ (überfällige Schritte älterer VL, aufklappbar). Modulseite: statt Kasten „Nächstes To-do /
  Nächster Termin“; Wochenübersicht: alle 5 Module über dem Stundenplan (umbrechend, CSS `wkboards_`, `board_`).
- Heute ohne Lernstand-Spalte (volle Breite, `todaymain`). Bulk-Upload archiviert (nicht in `PAGES`, Code bleibt).
- Modul: Ablauf mit anklickbaren Schritt-Pillen je VL (`progress.step_buttons`, 6 Schritte: Upload/Nacharbeit/Check 1/2
  öffnen den Reiter der Vorlesung, ein angefangener Check läuft direkt weiter, Übungsblatt öffnet das Blatt, Wochentraining die Seite), auch
  im Kopf der Vorlesungsseite; Reiter „Wissensstand“ (statt Lernen & Klausur, mit Altklausuren). Keine Emojis in der
  Oberfläche (Material-Symbole statt ✓ ○ ↩ ↔ ◀ ▶). Keine Kostenangaben („ca. x Cent“) in der Oberfläche.
- Aufgabenarten überall mit Etikett (`common.kind_badge`/`KIND_STYLE`: Upload blau, Nacharbeit gelb, Check 1/2
  violett, Übungsblatt orange, Wochentraining grün; Gruppen in `common.GROUPS` in Schrittreihenfolge), To-dos haben `short`/`chip`. Offene Aufgaben früherer Wochen wandern mit
  (`planner.overdue_before`, `carried` → bei heute; auch eigene To-dos). Kein „Fortschritt pro Modul“ in der
  Wochenübersicht. Check/Training/Frage-Ansicht in Modulfarbe (CSS-Schlüssel `ckrow_`, `ckhead_`, `trhead_`, `qcard_`,
  `sesshead_` in `app.py`).
- Eine Foliendatei für mehrere Termine (z. B. ExRW 2.11.–7.12.): Umfang je Datei und Vorlesung (`notes.scopes`,
  `topics.doc_range`, im Formular „Von/Bis Folie“); endet der Umfang vor dem Dateiende, bietet die nächste VL
  „Weiter ab Folie x“ an → `doc.shared_units` + Bereich ab x (`topics.accept_carry`, `is_shared`); Raster zeigt bei
  übernommenen Dateien erst ab dieser Folie; Wiederholungs-Erkennung vergleicht eine Datei nie mit sich selbst.
- Mathe: Blatt n gehört zu Einheit/Vorlesung n (Blatt 3 → Einheit 3 Selbststudium); `exercise_chapters_version` in
  config.json verwirft einmalig von Hand gesetzte Blatt-Kapitel. Blatt-Frist = Sonntag der Vorlesungswoche (siehe
  Fristen; `exercise_shift_days: -7` gilt nur noch für Blätter ohne Vorlesung und im alten System).
- Quiz-Antworten: jede Option als eigener Block (`quiz_center.option_breakdown`, CSS `opt_hit/wrong/missed/neutral`),
  Erklärung in Absätzen (`quiz_center.paragraphs`; Prompt verlangt 2–4 Absätze). Feedback je Frage
  (`session_ui._feedback` → `sessions.question_feedback`): „Fehler“ lässt Claude die Frage gegen die Folien prüfen,
  korrigiert sie und wertet die Antwort neu (Freitext: nicht gewertet, `item.void`); gemeldete Fragen werden nicht
  wiederverwendet, Hinweise fließen in neue Fragen zum Minithema ein (`sessions.feedback_notes`).
- Heute/Wochenplan: To-dos mit Priorität stehen oben unter „Als Nächstes“ (1 zuerst, mit Aufgaben-Symbol), der Rest
  darunter je Tag nach Kategorie (`common.grouped`: Nacharbeiten, Check, Übungsblatt, Wochentraining, Sonstiges;
  `common.prio_button`, todos.json → `_prio`, Antippen öffnet Auswahl 1 / 2 / 3 / keine – Popover OHNE eigenen
  `key`, sonst öffnet er nicht; Key am umgebenden Container).
- **Lernzeit** (seit 01.12.2026, Seite `PAGES["time"]`, `views/time_view.py`, `utils/timelog.py`, data/timelog.json):
  Start/Stopp-Knopf je To-do (`common.timer_button`, Heute und Wochenübersicht), immer nur ein Timer, unter 1 Min.
  verworfen, max. 12 Std.; laufender Timer auch in der Seitenleiste; Seite mit freiem Timer, Nachtragen, Zeitraum,
  Kennzahlen, Diagramme je Tag (Semester: je Woche)/Modul/Aufgabenart, Tabelle je Aufgabe, Einträge ändern/löschen.
  Keine KI, kostet nichts. Stundenplan kompakt (Container
  `ttgrid`, eine Zeile „Modul Art / Zeit“, leere Zeitblöcke der Woche ausgeblendet, Raum nur beim Drüberfahren).
- **VWL-Tutoriumsblätter** (`config.json` → `tutorial_sheets_from: 1`, `planner.tutorial_sheets`/`tutorial_key`/
  `tutorial_title`): Tutoriumsblatt n gehört zum Übungsblatt mit Index n (Tut 1 ↔ Übung 2, Tut 4 ↔ Übung 5), eigene
  Einheit `tut:<Woche>:<Index>` (`tutorial: True`, gleiche Vorlesung und Frist wie das Übungsblatt, Schlüssel
  `…:ex:…:tut`), eigenes To-do (Etikett Übungsblatt, Chip „Tut n“), Seite wie Übungsblatt (Rückmeldung, Zuordnung zu
  Minithemen). Schritt-Pille Übungsblatt ist erst erledigt, wenn beide Blätter gelöst sind.
- **I&F-Blätter eine Vorlesung später** (`deadlines.sheet_lecture_offset: 1` → `planner.sheet_lectures`, Blatt 2 → VL
  10.11., Frist 16.11.); `training_windows` nutzt `shifted=False`, damit die Trainings-Schlüssel gleich bleiben.
  VWL-Übungstitel ohne „/Tutorium“.
- Blatt/Musterlösung hochladen ordnet NICHT automatisch zu (Nutzerin will erst Rückmeldung eintragen; Zuordnung beim
  Speichern der Rückmeldung oder per Knopf „Zuordnen“).
- Eigene Modellwahl „Fragen für Checks & Wochentraining“ (`ai.TASKS["questions"]`, `question_bank.generate`).
- **Heute** zeigt heute Fälliges und Überfälliges, darunter eigener Abschnitt „Morgen“ (am Sonntag aus der
  nächsten Woche).
- **Zurückstellen** (`common.park_button`/`set_parked`/`parked_list`, todos.json → `_parked`, `planner.is_parked`):
  überfällige To-dos mit Pause-Knopf aus Heute und Wochenübersicht nehmen; dort unten aufklappbar „Zurückgestellt“
  mit Zurückholen; auf den Wochenablauf-Karten unter „Aus früheren Wochen“ je Schritt ein Pause-Knopf und
  „Alle zurückstellen“ (`progress.lecture_steps(with_keys=True)`); im Modul bleiben sie als graue Schritt-Pille (Status `parked`) anklickbar und zählen nicht als „hängt“.
- **Nacharbeit-Minithemen:** Popover „Minithemen für den Chat“ (`nacharbeit.minitopic_list`, MT 1, MT 2 … in der
  gleichen Reihenfolge wie beim Zuordnen); der Tutor-Prompt verlangt [MT n · Folie X–Y] je Stichpunkt und jedes
  Minithema genau einmal; `MAP_PROMPT` übernimmt MT-Nummern direkt. Nicht erwähnte Minithemen werden grau gelistet.
- Falsch hochgeladene Vorlesung verschieben: Upload-Reiter → „In andere Vorlesung verschieben“ (`utils/move.py`:
  Dateien, Hinweise, Minithemen, Wissensstand, Fragen, Definitionen, Checks, Nacharbeit, Erledigt-Stand; Verweise alter Karten
  im Quellmodul werden gelöst).
- Check/Training: „Zurück“ zeigt frühere Fragen nur zum Lesen (`session_ui._view`), „Weiter“ führt zur aktuellen.
- **Blatt-Rückmeldung & Selbstbewertung (seit 23.11.2026, `mastery.record`):** falsch/schwer nie am selben Tag
  wieder (mind. 1 Tag); offene Blatt-Schwäche begrenzt den Abstand (`FLAG_MAX_INTERVAL`: schlecht 2, ging so 4 Tage)
  und die Stufe (`FLAG_CAP`), gilt erst nach sicheren richtigen Antworten ohne Tipp an verschiedenen Tagen als
  bearbeitet (`FLAG_SURE_NEEDED`: schlecht 2, ging so 1; falsch → von vorn); erneutes Zuordnen übernimmt den
  Bearbeitet-Stand (gleiches Blatt + Art). Einstieg: schwächste Einschätzung aus Nacharbeit/Blatt zählt. Check 2:
  Blatt-Schwächen (auch aus der Hälfte von Check 1) zuerst als Zusatzfragen (`sessions._flag_rank`); Wochentraining:
  „lief schlecht“ vor Problemen aus Checks (`uebung_schlecht`).
- Antwortmöglichkeiten als große Karten (Container `ansopts_L_…` mit Buchstaben, `ansopts_N_…` ohne; CSS in `app.py`,
  Farbe `--optc` aus `qcard_`). To-do-Kästchen in `tdrow_` als runde Abhak-Kreise (nur CSS).
- Wochenablauf-Karten: „Aus früheren Wochen“ ohne Wochentrainings (`progress.week_cycle`).
- Wochentraining-Pille (`progress.lecture_steps`) wird nie grün, solange Check 2 offen ist, und zählt nur Trainings ab
  dem Tag von Check 2. Das Abhaken der To-dos (`sessions._mark_todos`) bleibt wie früher (Nutzerin wollte es so).
- **Erledigt-Stand schützen:** `storage.load_todos` liest todos.json neu, wenn eine andere Sitzung sie geändert hat
  (mtime), damit veraltete Tabs/Geräte keine Häkchen überschreiben. Einstellungen → Backup → „Erledigt-Stand
  wiederherstellen“ (`export_view.todo_history_section`): Versionen von todos.json aus dem Verlauf des
  Daten-Repos (`cloud_sync.file_history`/`file_version`), `storage.merge_todos` ergänzt nur (erledigt,
  zurückgestellt, Priorität), entfernt nie etwas.
- Mathe VL 8 vorverlegt auf 23.11. (30.11. entfällt): `storage.LECTURE_MOVES` verschiebt gespeicherte Daten und
  To-do-Schlüssel einmalig (`lecture_moves` in den Moduldaten); `planner.lecture_cancelled` blendet Vorlesungstermine
  ohne Eintrag im Kursplan auf „Heute“ aus.

## Umbau 3 (Plan: `UMBAU_PLAN.md`, freigegeben 12.12.2026, in Etappen)
- **E1 (fertig):** `migration.ensure_umbau` (einmal, `umbau_version = 3`): Backup nach `data/backups/vor-umbau-3_<Zeit>/`,
  dann nur neue Felder (Prüfsumme über alle alten Felder, sonst nichts speichern). Notizen je Modul zusammengeführt in
  `notes_merged` (`general_notes` todo/text + alte Kapitel-Notizen `data["notes"]`; Originale bleiben) → eigene Seite
  `PAGES["notes"]` (`views/notes_view.py`), Modul-Reiter „Notizen“ entfernt (`views/module_tabs/notes.py` bleibt
  ungenutzt). Wochenablauf-Karten aus Wochenübersicht und Modulkopf entfernt (Code in `progress.py` bleibt).
  Heute: nach „Morgen“ auch „Übermorgen“. Tests: `tests/test_umbau.py`.
  Notizen-Seite ohne Formel-Vorschau (Nutzerin: unnötig).
- **E2 (fertig):** Zeit überall `timelog.format_minutes` („45 min“, „1 h 25 min“, „2 h“), Diagramm-Achsen in Stunden,
  Tagessumme als Zahl über jedem Balken, Einträge je Tag mit Tagessumme (Lernzeit-Seite), „Gelernt: …“ unter jedem
  Tag der Wochenübersicht (`timelog.day_totals`). Kategorie „Vorlesungen“ (`time_view.FREE_KINDS`; Timer-Knopf bei
  jedem Termin auf Heute). `common.task_timer`: beschrifteter Start/Stopp-Knopf auf Vorlesungsseite (Upload, solange
  offen, sonst Nacharbeit) und Übungsseite (Schlüssel = To-do-Schlüssel). Sessions (Check/Wochentraining, später Quiz):
  `session_ui.open_session` startet den Timer `session:<id>`, Pause/Fertig/Ende stoppt ihn (`timelog.stop_if`).
- Tagessummen gut sichtbar: Wochenübersicht in der Tagesüberschrift („· gelernt 2 h 10 min“), Heute Kennzahl
  „Heute gelernt“, Lernzeit-Seite „Je Tag“ = ein Aufklapper je Tag mit Summe im Titel (Einträge darin, `_entry_row`).
- **E3 (fertig):** `planner.QUIZ_REPLACES_CHECKS = True`: je Vorlesung nur noch EIN To-do „Vorlesung X nacharbeiten
  (inkl. Upload)“ (Art Nacharbeit, fällig Termin + 2 Tage, `NACHARBEIT_DAYS`; Schlüssel `…:nacharbeit`, bei
  `legacy_lectures`/`single_check` `…:nachbereitet` – `planner.nacharbeit_field`); Öffnen führt zum Upload-Reiter,
  solange der Upload offen ist. Keine To-dos mehr für Upload, Check 1/2, Wochentraining (`False` = altes System, Tests
  mit monkeypatch). Übungsblatt-Fristen ab der Woche der zugehörigen Vorlesung (`config.json` → `deadlines.sheet_due`
  `{weekday, weeks}`, VWL `tutorial_due`; `planner.sheet_due_rule`): Mathe Di Folgewoche, ExRW Do, I&F Mi Folgewoche,
  VWL Übung Sa, VWL Tutorium Mo Folgewoche, Statistik Di nach der Do-Vorlesung. (Mathe seit 01.01.2027 anders, siehe unten.) Blätter ohne Vorlesung: alte Frist.
- **E4 (fertig):** Seite „Quiz“ (`PAGES["quiz"]`, `training_center._render_quiz`) ersetzt Checks und Wochentraining;
  Seite Checks nicht mehr in der Navigation (Code/Daten bleiben, Key `cards` bleibt), Reiter „Checks“ der Vorlesung
  ausgeblendet. Quiz = Session `kind: "training"`, Label „Quiz n Modul“, 5/10/15 Fragen, Auswahl
  `sessions.plan_quiz` (ohne KI): alle Minithemen der Vorlesungen mit Minithemen (`quiz_lectures`, ab Upload),
  Reihenfolge Blatt „schlecht“ → Probleme (fällig) → neue (Quote `NEW_SHARE` 0,4, mehr wenn sonst bis zur Klausur
  nicht alle drankommen) → fällige Wiederholung → nicht sicher (Gewicht × fehlende Punkte, lange nicht gefragt) → Rest;
  heute schon Gefragtes nur zuletzt; Gewicht `utils/focus.py` (Altklausur 3 / Blatt 2 / Vorlesung 1 / raus 0;
  Etappe 5 ergänzt Analyse). **Punkte** (`mastery.points`, aus dem Verlauf berechnet, `POINTS_MODE`): „einfach“ +
  richtig + ohne Tipp = +1, falsch = −1, max. 3 = sicher; Nacharbeit „sicher“ oder Blatt „lief gut“ = 1 Punkt vorab;
  alte Antworten aus Checks/Wochentraining zählen mit. Status: neu / unsicher (0) / wird sicher (1–2) / sicher (3),
  Legende `STATUS_LABELS`, Chips zeigen „x/3 Punkte“. **Tagesziel** `mastery.answered_on` (Quiz-Antworten heute,
  `DAILY_GOAL` 5): Zähler auf Quiz-Seite, Heute („Quiz heute“, Knöpfe je Modul) und in der Seitenleiste. Modul-Ablauf:
  nur noch Pillen „Nacharbeit“ · „Übungsblatt“. Timer-Art der Sessions „Quiz“ (Gruppe „Quiz“ in `common.GROUPS`).
- **E5 (fertig):** Modul-Reiter „Fokus“ (`views/module_tabs/focus_tab.py`, `utils/focus.py`): Textfeld „Analyse“
  (data["focus_analysis"] mit Hash), Knopf „Fokus aus Analyse vorschlagen“ (Haiku, nur aktiv, wenn Analyse geändert
  oder neue Minithemen: `focus.needs_suggestion`), Tabelle aller Minithemen mit Stufe Altklausur / Aufgabenblatt /
  Vorlesung / Raus (data["focus"][mt] = {level, by, ai_level}); Klick der Nutzerin = `by: user`, wird nie
  überschrieben, „Von dir“ abwählen → zurück zum Vorschlag. Ohne Eintrag: Aufgabenblatt, wenn im Blatt, sonst
  Vorlesung. Neue Fragen: Regel im Systemprompt, richtige Antwort nicht an Länge/Detailgrad/Signalwörtern erkennbar;
  kostenlose Prüfung `question_bank.option_issues` → beim 1. Versuch neu erzeugen, beim 2. behalten mit `option_flag`
  (wird nicht wiederverwendet, erscheint in „Fragen prüfen“).
- **E6 (fertig):** Einstellungen → Reiter „Fragen prüfen“ (`views/review_view.py`, `utils/question_review.py`): je
  Modul auffällige Auswahlfragen ohne KI (`option_issues` oder `option_flag`), Knopf „Vorschläge erstellen“ (Sonnet,
  Pakete à 8, nur Optionen + option_notes umformuliert, gleiche Anzahl/Reihenfolge/richtige Positionen) →
  data["question_reviews"][qid] (status proposed/accepted/discarded); Bisher/Vorschlag nebeneinander, Übernehmen /
  Verwerfen / Alle übernehmen; alte Fassung bleibt in q["options_before"]. Nichts ändert sich ohne Klick.
- **E7 (fertig):** 2. Durchgang aller Übungsblätter außer VWL-Tutorium (`units.has_second_round`/`second_round_on`/
  `second_round_key` = `<plan_key>:r2`), auf der Übungsseite Kasten „2. Durchgang“ (Schalter „Einplanen“ →
  data["second_round_off"], Timer, Erledigt mit geplantem Tag) + eigene Rückmeldung data["exercise_feedback2"]
  (`units.exercise_feedback_round`, die erste bleibt); `sessions.map_feedback(…, rnd=2)` ordnet sie zu (Flags mit
  exercise_id `<blatt>#2`, „lief gut“ schließt offene Schwächen des 1. Durchgangs), `needs_second_mapping`.
- **E8 (fertig):** Kalender unten in der Wochenübersicht (`views/calendar_view.py`, `utils/scheduler.py`,
  `utils/calendar_feed.py`): Lernzeit aus dem iCloud-Link (Einstellungen → Kalender, settings["calendar_url"], nur im
  Daten-Repo; webcal → https, 15 Min. Zwischenspeicher, `icalendar` + `recurring-ical-events`, alles = Lernzeit,
  ganztägige Termine nicht), sonst/bei Fehler Wochenmuster settings["study_times"] (Voreinstellung 09:00–15:00).
  Minus Vorlesungen (Stundenplan), feste Termine (config.json → app.events; ExRW-Übungsklausur mit Wahl
  settings["event_choices"], bis zur Wahl beide), Klausurtage. Je Tag Quiz-Block (40 Min.), dann offene To-dos nach
  Frist/Priorität (Dauer `exam_prep.estimate`: Mittel der letzten 5 Zeiten derselben Art, möglichst desselben Moduls,
  sonst Startwert settings["duration_defaults"]; lange Aufgaben aufgeteilt „1/2“; 2. Durchgang/Altklausuren nie vor
  ihrem Start, `not_before`). Verschieben per Klick (Popover Tag + Beginn → extra „calendar_plan“ pins, Knopf
  „Wieder automatisch“). „Passt nicht in deine Lernzeiten“ mit Summe. Handy: Liste je Tag. CSS `calgrid`, `calblk_`.
- **E9 (fertig):** `planner.EXAM_PREP_V2 = True`: Seite „Klausurvorbereitung“ (`PAGES["examplan"]`,
  `views/exam_prep_view.py`, alter Plan `exam_plan_view.py`/`exam_plan.py` bleibt, Heute-Abschnitt „Klausur-Lernplan“
  aus): Kennzahlen Noch nötig / Freie Lernzeit bis zur letzten Klausur / Passt nicht, Aufklapper „Dauern“
  (Startwerte), je Modul (nach Klausurdatum) x von y Minithemen sicher + „Noch nicht sicher“ (Punkte, Fokus), To-dos
  mit geplantem Tag, Timer, Abhaken; Altklausuren 5 ↔ 10 (data["exam_prep"]["altklausuren"], Titel mit hochgeladener
  Altklausur-Datei). `utils/exam_prep.py`: Items (2. Durchgang ab 26.12. bzw. nach der Blatt-Frist; Altklausuren und
  Zusatz-To-dos aus config.json → module["exam_prep"]["extra"] ab 26.01.2027; Frist = Tag vor der Klausur), Verteilung
  früheste Frist zuerst in die freie Zeit (Lernzeit − Termine − Quiz − fällige reguläre To-dos), zu spät → `late`
  (rot), Ergebnis zwischengespeichert (Signatur). To-dos über `planner.generate_todos(with_prep=True)` →
  `exam_prep.todos_between` auch auf Heute/Wochenübersicht (Arten „2. Durchgang“, „Altklausur“, „Klausur-Extra“;
  Klick auf `…:prep:…` öffnet die Seite). Alte To-dos „Altklausur unter Zeitdruck“ aus.
- Lernzeit-Diagramm „Je Tag“: Tagessumme zweizeilig unter jeder Säule (Achsenbeschriftung `Tag|Summe`).
- Antworten: Statistik-Blatt fällig am Dienstag nach der Donnerstags-Vorlesung; 2. Durchgang Übungsblätter ab
  26.12.2026; Kalender OHNE Drag-&-Drop-Komponente (F13: Blöcke per Klick verschieben); alle übrigen Vorschläge im Plan angenommen.

## Teil 2 (Plan: `TEIL2_PLAN.md`, Antworten dort unter „Entscheidungen“, in Etappen)
- **E1 (fertig):** ExRW-Vorlesung 18.01.2027 fällt aus, Rest +1 Woche (bis 08.02.), Übungsblätter und
  Extra-Sessions ebenso; `storage.LECTURE_MOVES` verschiebt auch Einheiten-IDs `ex:<Woche>:<Index>` (Backup
  `data/backups/vor-terminen-<Modul>_<Zeit>/` vorher, spätere Termine zuerst). ExRW-Übungsklausur 10.02. (8–10) /
  11.02. (16–18). Vorbereiten statt Nacharbeit (`module.prepare` {from, days_before}, `planner.prepares`/
  `review_word`/`nacharbeit_due`): gleicher Schlüssel `…:nacharbeit`, Art „Nacharbeit“, To-do-Feld `label`
  „Vorbereiten“ (Etikett/Pille/Reiter/Erledigt-Knopf). Q&A-Termine ohne Nacharbeit (`lectures[].no_review`, Pille
  „optional“). VWL-Tutoriumsblätter mit festen Fristen (`deadlines.tutorial_due_dates`). Mathe-Puffer-To-do entfernt.
  Kalender in der Wochenübersicht oben; Satz zum Apple-Kalender und „KI aktiv …“ entfernt. Termine bis zur letzten
  Klausur sichtbar (`storage.planning_end`), Semesterende nur Information. Tests: `tests/test_teil2.py`.
- **E2 (fertig):** Neues Punktesystem `utils/points.py` (0–12, Start 2; Tabelle `QUIZ_POINTS`, Tipp ohne Einfluss,
  „teilweise“ 0; Nacharbeit sicher +1/wackelig 0/unklar −1; Blatt je Blatt und Durchgang schwächste gut +1/mittel
  0/schlecht −1; aus dem Verlauf berechnet, neue Antworten speichern `history[].pts`; Verfall −1 je 14 Tage, Prio 1
  10 Tage, nur auf/über dem Ziel und erst ab `points_v2.since`). Gilt je Modul nur, wenn `data["points_v2"]["active"]`
  (`mastery.points/status/sure_at/points_label` delegieren, sonst alte 0–3). Priorität `data["priority"][mt] =
  {own, analysis, block, source}` (eigene > Analyse > Block > Prio 2), Ziele/Faktoren in settings["points"]
  (Einstellungen → „Umstellung Punkte“, `views/points_view.py`: Vorschau je Modul/MT, Umstellen mit Backup
  `vor-punkte_<Zeit>` + `points_archive` (alte Punkte, Fokus-Kopie) + vorläufige Priorität aus dem Fokus
  (`FOCUS_PRIO`), Prüfsumme; „Rückgängig“ = `switch_off` (Antworten bleiben), „Backup wiederherstellen“ =
  `restore_backup` (vorher Backup des jetzigen Stands)). Quiz: `sessions.plan_quiz_v2` (Gewicht Faktor × max(Ziel −
  Punkte, 0,5), Blatt „schlecht“ → neue (Quote) → Gewicht, heute Gefragtes zuletzt, Tendenz ExRW Single / Mathe
  Multiple `TENDENCY`), Freies Üben (`sessions.start_free`, Quiz-Seite). Fragen: `qb.reusable_v2` (14 Tage oder 20
  andere Antworten, keine Obergrenze, `qb.blocked` = gemeldet/auffällig), neue Fragen dürfen bis zu 2 schwache
  Minithemen derselben VL mitprüfen (`minitopic_ids`, `main_mt`, MC `option_mts`; `qb.scored_mts`: MC je MT alle
  Aussagen richtig, SC Neben-MT halbe Punkte zur Null gerundet; `sessions._book` je MT mit Schnappschüssen
  `mastery_before_extra`, `rerate` entsprechend). Modul-Reiter „Priorität“ (früher Fokus): aktiv → Tabelle mit
  Analyse-/eigener Priorität und Punkten, sonst alter Fokus. Klausurvorbereitung: sicher = Ziel erreicht.
- **E3a (fertig, Teil 1 von Etappe 3):** Feste MT-Nummern `mt["nr"]` (Text, je Vorlesung; `topics.ensure_numbers`
  beim Laden über `storage._freeze_mt_numbers`, erstes Mal mit Backup `vor-mt-nummern-<Modul>_<Zeit>`; Reihenfolge wie
  bisher „Minithemen für den Chat“, ausgeblendete danach; neue = nächste freie, `nr_max` je Vorlesung, Neu-Erstellen
  der Minithemen behält Nummern; `topics.by_nr`/`mt_nr`; Nacharbeit-Liste und -Zuordnung nutzen sie). Import der
  Analyse ohne KI (`utils/analysis_import.py`: Word-Datei per python-docx oder Text aus dem Analysefeld; Tabellen
  Minithemen / Themenblöcke / Übungsaufgaben am Kopf erkannt; `preview` speichert nichts: je MT Name Analyse vs. App
  (`name_matches`), mehrere Zeilen → höhere Prio + Markierung, MT ohne Zeile → häufigste Prio des Blocks der
  nächsten Zeile (`from_block`), nicht lesbare Zeilen, nicht gefundene MT; `apply` mit Backup `vor-analyse-…`, nur
  ausgewählte MT, nur `analysis` (+ block/teilthema/beleg), eigene nie; `data["blocks"]`, `data["analysis_tasks"]`
  für später). Vorausgewählt nur passende Namen. Reiter „Priorität“: Aufklapper „Analyse importieren“, Tabelle mit
  MT, Block, Beleg, „ohne Analyse“/„(Fokus)“/„(Block)“, Analysestand. Auswahl in zwei Stufen nach Klausuranteil der
  Blöcke (`analysis_import.block_shares`, `sessions._by_blocks`). Klausurvorbereitung „Je Themenblock x von y sicher“.
  I&F-Blatt „Tutorium: Q&A“ entfällt (`exercises[].removed`, Nummern der anderen bleiben).
  Import-Vorschau bearbeitbar (seit 19.12.): eine Zeile je Analyse-Verweis (`preview` → `items` mit status
  ok/name/missing/block, reines JSON), Entwurf `data["analysis_draft"]` = {pv, edits, winners} (Zwischenspeicher, gilt
  nirgends bis „Übernehmen“, „Verwerfen“ löscht ihn; `analysis_import.rows/edit/set_winner/save_draft`): je Zeile
  Übernehmen, Markiert, Zuordnung (alle MT „V2 MT 45 · Titel“ oder „ignorieren“; dazu Aufklapper „Zuordnung ändern“
  mit Vorlesung + Suche), Prio, Block, „Gilt“ bei doppelten Zeilen (Voreinstellung höhere Prio), Hinweis „von mir
  geändert“; Filter + Vorlesung; Alle/keine/sichtbare auswählen; Priorität für markierte Zeilen. `apply`: je MT die
  geltende Zeile, `analysis` = Wert der Analyse, in der Vorschau geänderte Prio → `own` (ein späterer Import ändert sie
  nie), unveränderte Analyse-Prio wird beim nächsten Import aktualisiert.
- **E3b (fertig):** Nacharbeit ohne KI (`nacharbeit.parse`/`apply_parsed`: `[MT n · Folie …]` unter den
  Überschriften, Nummern der Vorlesung; Vorschau mit Stufe/MT änderbar, Entwurf `draft` bis „Änderungen speichern“,
  dann `edits`; Zeilen ohne Nummer werden gezeigt, nicht geraten; `map_summary` (Haiku) bleibt ungenutzt; NICHT
  GESCHAFFT = `offen`, keine Punkte, graue Pille „nicht bearbeitet“ `mastery.not_worked`, CSS `mt-nb`).
  Übungsblatt-Einfügen (`utils/sheet_paste.py`, data["sheet_paste"][blatt | blatt#2]): Zeilen Lief gut/Ging so/Lief
  schlecht, Aufgabe, [V2 MT 45, V7 MT 3], Hilfe; Stufe `stage_for` (niedrigere gewinnt, fehlende Hilfe = mittel) →
  exercise_flags gut/mittel/schlecht mit Kennung des Durchgangs (alte Einträge vorher in `replaced_flags`); nur
  Zeilen ohne Nummer/[kein MT] per Haiku (`map_missing`, Markierung „KI“); Aufgaben je MT aus den Zeilen + Aufgaben-
  tabelle der Analyse (`analysis_tasks`, `sheet_nr`); mit Einfügen keine große Haiku-Zuordnung mehr
  (`needs_exercise_mapping` False). Alte drei Felder nur noch lesend („Frühere Rückmeldung“). `task_stages` = Stufe je
  Aufgabe im 1. Durchgang (für 3.10).
  2. Durchgang je Aufgabe (`utils/second_round.py`): Empfehlung aus `analysis_tasks` + Regel `recommend` (unsicher →
  wiederholen, mittel → mind. optional, sicher → Analyse; ohne Analyse optional), eigene Wahl
  data["second_round_tasks"][blatt][aufgabe] (Spalte „Von dir“ abwählen = zurück zum Vorschlag), Tabelle im Kasten
  „2. Durchgang“. `exam_prep.module_items`: festes Item nur mit „wiederholen“-Aufgaben (Schlüssel wie bisher
  `…:r2`, Dauer × Anteil `share`), „optional“ als `…:r2:opt` mit `optional: True` nur in Restzeit (nie überfällig,
  zählt nicht in „Noch nötig“); ohne bekannte Aufgaben ganzes Blatt wie bisher.
  Klausurprofil (`question_bank.exam_profile`, Haiku, max. ~800 Wörter mit „Typische Fallen“): Quelle = Fließtext
  der importierten Word-Datei (data["analysis_prose"]) oder Textfeld „Analyse“; neu nur bei geänderter Prüfsumme
  (data["exam_profile"]), beim Erzeugen neuer Fragen im Systemprompt (`PROFILE_RULE`); Aufklapper „Klausurprofil“
  im Reiter Priorität. Teilen (`utils/split.py`): Vorschläge ohne KI (> 8 Folien oder ≥ 2 Analyse-Zeilen,
  `priority[mt]["themes"]` beim Import), Aufklapper „Minithemen teilen“ (Teile, Titel, Folien), Backup
  `vor-teilen-…`, Teile „12a/12b“ direkt hinter dem Original mit Kopie von Wissensstand/Priorität, Original
  ausgeblendet (`split_into`, Fragen bleiben), `points.status` des Originals = sicher erst, wenn alle Teile sicher.
  Zusammenlegen kommt später.
- **Korrekturen A–E (fertig, 19.12.):** A: Fokus-Stufen gelten nirgends als Priorität (`storage._drop_focus_priority`
  beim Laden: source fokus → alter Wert in `fokus_prio`), ohne Analyse Prio 2 „ohne Analyse“. B: nach der Umstellung
  „Ziel erreicht“ statt „sicher“ (`mastery.sure_word`/`status_label`), Reiter Priorität nur noch neue Tabelle (alte
  Fokus-Tabelle, „Von dir“, Zähler und Knopf „Fokus aus Analyse vorschlagen“ entfernt). C: Teilimport – nur
  Vorlesungen aus der Datei (`contained`), Kopf „Enthält / Bleiben unverändert“, „ohne Zeile“ nur für enthaltene VL,
  Blöcke ergänzen/überschreiben mit Änderungsliste (`block_changes`), Aufgaben nur für Blätter der Datei,
  Klausurprofil nur nach Häkchen (`update_profile`, bei Teilimport gefragt). D: Verfall je Priorität
  (settings["points"]["decay"] 1:7 / 2:10 / 3:14 / streichen:21, Einstellungen → Ziele und Faktoren), rückwirkend,
  nach jeder weiteren Frist −1, auch unter dem Ziel, aber nie mehr als 2 unter das Ziel (`points.FLOOR_BELOW`) und nie
  unter 0; nie gefragte Minithemen verfallen nicht (seit 19.12.), Tabelle „überfällig“ in „Umstellung Punkte“
  (`points.overdue_summary`). E: Spalte „Name in der App“ in der Import-Vorschau.

## Teil 2, Etappe 4: Tagesplan (fertig, 19.12.)
- `utils/dayplan.py`: EIN Planer für Heute, Wochenübersicht, Kalender und Klausurvorbereitung (keine KI). `plan(cfg)`
  ab jetzt bis zur letzten Klausur, zwischengespeichert in `st.session_state["_dayplan"]` je Minute und
  `storage.WRITES` (jede Speicherung → neu). Kern `allocate` (rein, getestet): je Tag 1. laufender Timer, „Heute
  machen“ (todos.json → `_today` = {key: Tag}, `set_today`, Knopf `common.today_button`), Fälliges (früheste Frist,
  darf den Tag füllen) · 2. Rest nach To-do-Priorität und Frist, max. 50 % je Modul, nie zweimal dasselbe Modul
  hintereinander, 2. Durchgang/Altklausur eines Moduls nicht an zwei Tagen hintereinander (wenn vermeidbar), Stücke
  ≥ 30 Min. · 3. Quiz-Block 40 Min. am Tagesende (entfällt ohne Zeit, Titel mit Zahl überfälliger Minithemen) ·
  4. „optional“ nur in Restzeit. Dauer `planned_minutes` = `exam_prep.estimate` × 1,1 (5 Min.). Pausen 30 Min. nach
  3 Std. am Stück und nach 6 Std. insgesamt (Typ `pause`, grau `calblk_pause_`). Heute: nur Zeit ab jetzt (5-Min.-
  Raster), heutige Lernzeit zählt für die Pausen. Verschobene Blöcke (`scheduler.pins`) bleiben fest. Ergebnis
  `day_of`/`last_day`/`late`/`moved` („von heute verschoben“). `exam_prep.schedule` liest die Tage daraus
  (`week_plan` und die alte Verteilung ungenutzt), Kalender `dayplan.week`. Heute: Abschnitte nach geplantem Tag
  (Heute/Morgen/Übermorgen, „Später“ für Überfälliges mit späterem Plan), Frist rot bei Verspätung. Wochenübersicht:
  `_placement` nimmt den geplanten Tag (nach eigener Planung `_plan`). Tests: `tests/test_teil2.py` (dayplan).
- **Nachträge 20.12.:** Normale To-dos werden NIE vor ihre Frist gezogen (nur „Heute machen“); frei verteilt wird
  nur die Klausurvorbereitung (`Item.flexible`); alles, was frei bleibt, ist Quiz (ohne Obergrenze, mit Pausen,
  `_Day.place(None, …)`). Überfälliges nicht mehr rot, „fällig dd.mm.“ grau (Heute, Woche, Kalender,
  Klausurvorbereitung). Heute: Zeitleiste „Tagesplan“ oben (`views/today_timeline.py`, HTML, laufender Timer
  hervorgehoben, Handy/schmal untereinander per Cookie und `@media`). Feste MT-Bezeichnung „V2 MT 45“ überall über
  `utils/mtlabel.py` (`ref`/`label`/`copy_text`: je Zeile „V2 MT 45 Name“, nach Vorlesung, ohne ausgeblendete):
  Chips, Quiz, Wissensstand, Priorität (eine Spalte „MT“), Import-Vorschau, Nacharbeit, Übungsblatt,
  Klausurvorbereitung, Freies Üben. Vorlesungsreiter „Minithemen“ (Kopieren via `st.code`), im Modulkopf Popover
  „Alle Minithemen“; Nacharbeit ohne Tutor-Prompt (nur „Minithemen kopieren“; `TUTOR_PROMPT` ungenutzt).
  Wissensstand: Aufklapper „Punkte je Minithema“ (Suche, Sortieren nach Vorlesung/Punkte/Priorität, „6/10“,
  Priorität, zuletzt gefragt). VWL-Tutorium (`points.is_tutorial`: exercise_id „tut:…“): gut +1, sonst 0, je Tag
  höchstens einmal; zählt nicht für `mastery.in_exercise` (Klausurnähe). Quiz: je Minithema der Frage Auswahl
  Prio 1/2/3/Streichen neben „V2 MT 45“ (`session_ui._prio_pickers` → `points.set_own` = eigene Priorität).

## CSV-Import der Klausuranalyse (fertig, 29.12.2026)
- Reiter „Priorität“ → „CSV importieren“ (`utils/csv_import.py`, `views/module_tabs/csv_import_section.py`), für jedes
  Modul, ohne KI; der Word-Import bleibt daneben. Zwei Dateien (`;`, UTF-8, an der Kopfzeile erkannt): Minithemen
  (Schlüssel V + MT) → `priority[mt]` analysis/block/teilthema/beleg, nie `own`; Übungsaufgaben (Blatt + Aufgabe) →
  `analysis_tasks` mit `source: "csv"`. Vorschau (neu/geändert/unverändert/nicht zuzuordnen/Name weicht ab/von Hand
  geändert, Aufgabe → Blatt-Teil, Punkte vorher/nachher mit den 10 größten Änderungen), erst dann Speichern: Backup
  `vor-csv-<Modul>_<Zeit>`, Prüfsumme über alle übrigen Felder; ohne Änderungen wird nichts gespeichert. Abweichende Namen
  nur nach Auswahl „Trotzdem übernehmen“ (`same_name`: nur Schreibweise von Formeln darf abweichen). Unbekannte
  Nummern werden nur gelistet, nie angelegt. Verfall gilt rückwirkend mit den neuen Prioritäten (Wunsch der Nutzerin).
- Word-Datei als Dokument: Typ „analyse“ (`csv_import.save_docx`), nur Datei ohne Text, nie an die KI.
- „Streichen“ im Quiz (`sessions.plan_quiz_v2`, alle Module mit neuen Punkten): erst wenn alle Prio 1–3 mindestens einmal
  gefragt wurden, dann höchstens eine Frage je Quiz am Ende; Freies Üben unverändert.
- Geteilte Blätter („(A1–A4)“ / „(A5–A9)“): `planner._sheet_parts` → `ex["sheet_part"]`, `sheet_paste.in_part`;
  Zusatzaufgaben außerhalb der Bereiche gehören zum letzten Teil – jede Aufgabe genau einmal.
- 2. Durchgang bei CSV-Aufgaben (`second_round.planned_csv`): wiederholen immer; optional nur bei Klausurnähe mittel
  UND „unsicher“; gering und überspringen nie automatisch. Von Hand über „Im Plan“ auf der Übungsseite. Module ohne CSV
  behalten die alte Regel. Optionale Aufgaben erst nach den schon freigegebenen „wiederholen“ des Moduls
  (`dayplan.allocate`). Einheiten ohne Blattnummer nach CSV-Import nur auf Wunsch (`second_round_on`).
- Das Repo ist öffentlich: Analyse-Dateien der Nutzerin nie einchecken. Tests: `tests/test_csv_import.py`.

## Blattnummern und Aufgabennamen (fertig, 30.12.2026)
- `utils/sheet_numbers.py`: Blattnummer je Übung als eigenes Feld – Vorgabe `config.json` → `exercises[].sheet_no` (ExRW
  1–9), eigene Eingabe `data["sheet_numbers"][ex_id]` (Vorrang, "" = leer), gesetzt in `units.exercises` als
  `ex["sheet_no"]`; `sheet_paste.sheet_nr` nimmt zuerst dieses Feld, sonst den Namen. Je Modul eindeutig, geteilte Blätter
  laufen nur über den Namen, Tutoriumsblätter haben keine. Eingabe: Übungsseite (Popover „Blattnummer“) und CSV-Vorschau
  („Blätter ohne Übung“). Erste Änderung je Modul mit Backup `vor-blattnummern-…`.
- `utils/task_names.py`: Beginnt „Grund“ mit „Aufgabe 1-3:“/„Aufgabe 2.1:“, heißt die Aufgabe überall so, sonst „Blatt 3,
  Aufgabe 1“. Nur Anzeige, Schlüssel bleibt Blatt + „A1“. Rückmeldungen lesen solche Namen richtig (`read`); vorher
  gespeicherte behalten die alte Lesart, bis die Nutzerin in der Liste „Falsch gelesene Aufgaben in Rückmeldungen“ (Reiter
  Priorität, bisher/richtig) auf „Korrigieren“ klickt (`fix`, Backup, `data["task_names_ok"]`). Nie ohne Klick ändern.
- CSV-Vorschau: gespeicherte Aufgaben, die nicht in der Datei stehen, werden gezeigt und nur nach Auswahl gelöscht
  (`csv_import.remove_tasks`, Backup). Tests: `tests/test_sheet_numbers.py`. Backups der Nutzerin nie ins Repo.

## Pausen, Stabilität, anklickbarer Plan (fertig, 01.01.2027)
- **Mathe-Blätter** sind am Tag nach der Besprechung fällig (`deadlines.sheet_due: {"after_session": 1}`): Blatt 11 → 12.01.,
  Blatt 12 → 19.01. Blatt 13 gibt es nicht (`removed`), stattdessen Termin „Mathe Fragestunde“ 25.01. 14–16 Uhr.
- **Pausen** (`timelog.start_pause/end_pause/add_pause`, data/timelog.json → `pause`, `pauses`): `common.pause_controls`
  auf Heute, Lernzeit und (wenn Timer/Pause läuft) in der Seitenleiste; stoppt den Timer, „Weiter“ nimmt ihn wieder auf.
  Zählt nie als Lernzeit. `timelog.break_state` (rein) liefert dem Tagesplan Lernzeit seit der letzten Pause, heute
  insgesamt und Zahl der Pausen (ab 25 Min., auch aus kurzen zusammen, oder Lücke ohne Timer ab 30 Min.).
- **Anklicken:** Zeitleiste auf Heute und Kalender der Woche (`common.plan_action`); Übungsseite mit „Alle Minithemen“ zum
  Kopieren; Ablauf mit Umschalter „Nach Thema“ (Standard) / „Alle Vorlesungen“ / „Alle Übungen“.
- **Stabilität:** Moduldaten, Einstellungen und Extras liegen nur EINMAL im Speicher des Servers (`storage._SHARED`, alle
  Sitzungen teilen dasselbe Objekt; Datei von außen geändert → neu gelesen). Vorher hielt jedes Neuladen eine eigene
  Kopie 8 Std. lang fest (gemessen ~37 MB, jetzt ~2,5 MB). Nie wieder pro Sitzung kopieren. Kalender-Abruf: alter
  Stand sofort, neuer im Hintergrund, nach Fehler 2 Min. Ruhe. „Verschieben“-Popover bauen ihren Inhalt erst beim
  Öffnen (`on_change="rerun"`, `pop.open`, mit `key`). Nichts Langsames (Netz, viele Auswahlfelder) in den Seitenaufbau.

## Regeln für KI-Inhalte
- Karteikarten nur aus Folien/Skript + Nachbereitung; Altklausuren und Übungsblätter des Moduls fließen immer als
  Maßstab ein (`learning.exam_style_material`), was relevant ist. Kurze Karten, Anzahl nach Ermessen (keine feste
  Zahl, so wenige wie möglich, bei dichtem Stoff auch bis ~30), Antwort ≤ ~25 Wörter, Erklärung höchstens ~80 Wörter,
  keine Doppelungen, keine Theorie-Details/Herleitungen – Rechnen und
  Anwenden übt das Quiz (Typ „Übungsaufgaben“, Stil der Übungen/Altklausuren). Nachbereitung entscheidet: „Hinweis zur
  Kartenerstellung“ hat höchste Priorität (im Karten-Prompt ganz oben und als Erinnerung am Ende, auch beim
  Nachholen, Ausdünnen und Umformulieren; Feld hervorgehoben), „Sehr wichtig“ → high, „Nicht so wichtig“ → low oder keine Karte, „Streichen“ →
  keine Karte, nicht Erwähntes ohne Klausurbezug → überspringen. Keine Karten,
  die Beispiele abfragen; jede Definitionskarte → auch Reiter Definitionen. Lehrbuch nur im Tutor. Jede Seite: Karte
  oder Grund fürs Überspringen. „Karten ausdünnen“ (`learning.propose_slim`/`apply_slim`) räumt bestehende Karten
  einer Einheit auf – erst Vorschlag, dann Übernehmen.
- Karten entstehen nur auf Klick (nach der Nachbereitung), nie automatisch.
- Modelle (Nutzung sparen, Qualität halten): Haiku für Lesen, Zusammenfassen, Klausurstil-Profil, Zuordnen, Bewerten
  (`summary`/`check`, models_version 4 setzt beide einmalig auf Haiku); Sonnet bleibt für Minithemen, Fragen und
  Fehlerprüfung gemeldeter Fragen. Zusammenfassung Haiku 5.5, Karten Sonnet 5.5, Tutor Sonnet 5.5, Antwort-/Kartenprüfung Haiku 5.5
  (änderbar in den Einstellungen). Kein Opus (aus `ai.MODELS` entfernt, gespeicherte Opus-Wahl → Sonnet, models_version 3).
- Quiz: jede Frage hat `hint` (Tipp zum Aufklappen: Zeichen/Notation, Ansatz, ohne Lösung; fehlt er, holt „Tipp
  anzeigen“ ihn per Haiku) und `option_notes` (je Option richtig/falsch + warum, `quiz_center.option_breakdown`).
  Freitext: „Korrigieren lassen“ → `exams.grade_answer`/`show_grading` mit errors (was falsch · warum · richtig).
- Nachbereiten (Reiter der Vorlesung, Schritte in `lecture_page._review_tab`): 1 · Notizen mit „Sehr wichtig“,
  „Nicht so wichtig“, „Streichen“, „Hinweis zur Kartenerstellung“ (Felder in `units.NOTE_FIELDS`; Schlüssel
  emphasized/briefly/skip/card_hint – kein Feld für genannte Beispiele) · 2 · Seiten genau lesen
  (`_exact_read`, beliebige Seiten, Abbildungsseiten vorausgewählt, `read_pages_visual(update_prep=False)`) ·
  3 · Karteikarten erstellen (auf Klick, Abdeckung, prüfen, ausdünnen) · 4 · Karten durchsehen
  (`study.browse_cards`: einzeln durchblättern oder Liste; Feedback → `learning.rewrite_card`, kann auf 2–3 Karten
  aufteilen, Rückgängig entfernt die Teilkarten; bearbeiten, löschen) · „Nachbereitung abschließen“ → Reiter Lernen
  (nur noch Abfrage, Quiz, Tutor). Kein Abtippen der Papier-Mitschrift mehr; bei „Seiten genau lesen“ werden die
  Folien mit Abbildungen als Bild gezeigt (`lecture_page._page_previews`).
- Mathe: Einheit 3 (Selbststudium) ist eine eigene Einheit (`"self_study": true`, Datum 20.10.) mit eigener Seite.
- **Vorbereiten (abgeschaltet, `planner.PREP_ENABLED = False`)** – auf Wunsch der Nutzerin vorerst entfernt, Code
  komplett erhalten; `True` stellt alles wieder her: Reiter „Vorbereiten“ (`lecture_page._prep_tab`,
  `common.lecture_tabs()`), To-dos „Vorlesung vorbereiten“ (`planner.generate_todos`, `units.open_tasks`), Häkchen
  „Vorbereitet“ (Ablauf, Vorlesungskopf, Kapitelstatus im Wochenplan), Frist in den Einstellungen, Zusammenfassung
  automatisch nach dem Upload (`files.uploader`, `bulk_upload`). So funktionierte sie: Haiku, effort low; Must-Watch
  (2–3 Folien), Tabelle Folie | Begriff | Kurzerklärung | Worauf achten, Zusammenfassung entlang der Folien als
  Stichpunkte (3–6 verständliche Unterpunkte, ergänzend zur Folie, ohne Vorwissen verständlich), 5 Quizfragen im
  Klausurformat – kein Fließtext, alles mit Foliennummer. Entstand erst, nachdem bei Seiten mit Abbildungen gewählt war,
  welche genau gelesen werden (`learning.pending_figures`), ohne Abbildungen direkt nach dem Upload; Skript-Teil der
  Vorlesung floss ein. Legte Formel-Vorschläge in `formula_inbox` ab (Reiter Formeln & Notizen). Tests dafür setzen
  `PREP_ENABLED` per monkeypatch auf True.
- Vermerke in den Notizen („nicht relevant“, „kommt dran“) und die Kategorien gelten für Karten, Ausdünnen und Quiz.
- Quiz: Themenschwerpunkte nach Häufigkeit/Punkten in den Altklausuren (plus letzte Klausur-Analyse), aber nur Stoff
  aus dem Kontext (bereits gehörte/gewählte Vorlesungen).
- Keine erklärenden Hinweistexte in der Oberfläche ergänzen (Nutzerin hat sie bewusst entfernen lassen).
- PDFs zuerst nur als Text lesen; Seiten mit Abbildungen vorschlagen, genau lesen nur nach Auswahl.

## Testen
- `ruff check --select F,E9 --line-length 120 .`
- `python -m pytest tests -q` (Schnelltest: alle Seiten und Module öffnen; räumt `data/` selbst auf)
- Abhängigkeiten installiert der SessionStart-Hook (`.claude/hooks/session-start.sh`) in Cloud-Sitzungen automatisch.
