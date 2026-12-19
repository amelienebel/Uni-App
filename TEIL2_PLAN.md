# Umsetzungsplan Teil 2 (18.12.2026, Etappen 1, 2 und 3a umgesetzt)

Nichts davon ist umgesetzt. Offene Fragen stehen am Ende (F1 bis F24). Wo ich eine Antwort brauche, steht im Text
„→ F…“. Wo ein Vorschlag von mir steht, gilt er nur, wenn du ihn freigibst.

## Entscheidungen (Antworten vom 18.12.2026)
- F1: ExRW-Übungsblätter (Case 3.1–3.5, 4.1–4.3, Probeklausur) je eine Woche später; Online-Tutorien
  (15.01., 22.01., 29.01., 05.02.) und Donnerstags-Übungen bleiben. F2: Extra-Sessions ab 18.01. wie die Vorlesungen
  verschoben (2 → 25.01., 3 → 01.02.).
- F3: „Vorbereiten“ für ExRW ab 11.01.; Review Session 08.02. ohne. Q&A-/Wiederholungstermine aller Module ohne
  Nacharbeit (`no_review`: ExRW 08.02., I&F 19.01., VWL 02.02.). F4: intern Art „Nacharbeit“.
- F5: VWL-Tutoriumsblätter 9 → 28.12., 10 → 04.01., 11 → 25.01., 12 → 01.02., 13 → 06.02.
- F6: Tipp ohne Einfluss – nur Einschätzung und richtig/falsch zählen. F7: Mindestgewicht Faktor × 0,5. F8: Verfall nur für Themen auf oder über
  dem Ziel, ab der Umstellung. F9: ja.
- F10: Leiter bleibt; ExRW mehr Single Choice, Mathe mehr Multiple Choice.
- F11: vorläufig Altklausur = 1, Blatt = 2, Vorlesung = 3, Raus = Streichen, bis der Import ersetzt.
- F12: ganzer Fokus-Mechanismus (Stufen + „Von dir“) entfällt; der Reiter bleibt für Analyse-Text, Import und
  Prioritätsübersicht. Karten-Priorität nicht betroffen.
- F13: zur Null runden (+4 → +2, +2 → +1, −2 → −1, −1 → 0). F14: bevorzugt gleiche Vorlesung/Block, über Blöcke
  erlaubt, wenn die Klausur das macht. F15: 0 Punkte. F16: Karten zählen nicht.
- F17: feste Nummern, „12a/12b“. F18: ja, Minithemen ohne Zeile in der Vorschau markiert.
- F19: V7 hat eigene MT (bis ca. 60). Feste Zuordnung (Priorität der V7-Zeile gilt für beide):
  V7 MT 1–4 = V6 MT 19–24 (Vektoren) · V7 MT 5–9 = V6 MT 25–27 (LGS) · V7 MT 10, 11 = V6 MT 28, 29 (Skalarprodukt) ·
  V7 MT 13 = V6 MT 30, 31 (Norm) · V7 MT 16, 17 = V6 MT 32–34 (Abstand) · V7 MT 18 = V6 MT 34 (orthogonal) ·
  V7 MT 20, 21 = V6 MT 35, 36 (Winkel).
- F20: Häufigkeit z. B. „neu 3 von 3; alt 9 von 9“, Punkte z. B. „30 (6 Aufgaben: WS24 A12, A13; …)“. Klausurpunkte,
  wo bekannt, sonst bestimmt „neu n von m“ den Anteil.
- I&F-Blatt „Tutorium: Q&A“ entfällt (Fragestunde ohne Aufgaben). Etappe 3 freigegeben: Import wiederholbar, Vorschau mit Namen und Abweichungen, eigene Prio nie überschrieben, MT ohne Zeile = häufigste Prio des Blocks (markiert), Module ohne Analyse Prio 2 „ohne Analyse“.
- F21: nur der Apple-Kalender-Satz entfällt. F22: ja.
- F23: gleiche Art im selben Modul → gleiche Art in allen Modulen → Startwert.
- F24: Quiz-Block flexibel am Ende des Tages, rutscht nicht auf morgen, entfällt ohne Zeit.
- Zusätze: (1) „Umstellung Punkte“ kann rückgängig gemacht werden (Backup wiederherstellen). (2) MT-Nummern einmalig
  eingefroren und dauerhaft fest; neue Minithemen nächste freie Nummer, ausgeblendete behalten ihre; alle Exporte für
  die Chats nutzen sie. (3) Import-Vorschau: je Zeile Name aus der Analyse und Name in der App, Abweichungen markiert,
  nichts davon automatisch übernommen. (4) Planung bis zu den Klausurterminen (`storage.planning_end`), Semesterende
  bleibt Information.

## 0. Was ich im Code vorgefunden habe (Ist-Stand)

| Bereich | Heute | Wo |
|---|---|---|
| Punkte | 0 bis 3, „sicher“ ab 3. Werden **bei jedem Anzeigen neu aus dem Verlauf berechnet**, nicht gespeichert. Einfach + richtig + ohne Tipp = +1, falsch = −1. Nacharbeit „sicher“ oder Blatt „lief gut“ = 1 Punkt vorab. | `utils/mastery.py` (`points`) |
| Verlauf je Minithema | **Jede einzelne Antwort ist gespeichert**: Datum, Quelle (Check/Training/Quiz), Frage-ID, richtig/falsch/teilweise, Einschätzung, Tipps. | `data["mastery"][mt]["history"]` |
| Nacharbeit | Letzte Einstufung je Minithema (sicher/wackelig/unklar/offen) mit Datum. Die Zuordnung macht heute **Haiku**, obwohl die MT-Nummern schon im Text stehen. | `mastery[mt]["nacharbeit"]`, `utils/nacharbeit.py` |
| Übungsblatt-Rückmeldung | Drei Freitextfelder (Lief gut / Ging so / Lief schlecht), 1. und 2. Durchgang getrennt. **Haiku** liest Blatt + Musterlösung + Rückmeldung und setzt je Minithema gut/mittel/schlecht und die Aufgaben. | `exercise_feedback`, `exercise_feedback2`, `mastery[mt]["exercise_flags"]`, `["exercise_hits"]` |
| „Fokus“ | Reiter „Fokus“ je Modul: Stufe Altklausur / Aufgabenblatt / Vorlesung / Raus je Minithema, Häkchenspalte „Von dir“, KI-Vorschlag aus dem Analyse-Text. Steuert das Gewicht im Quiz. | `utils/focus.py`, `views/module_tabs/focus_tab.py`, `data["focus"]`, `data["focus_analysis"]` |
| Fragen | Eine Frage gehört zu **genau einem** Minithema. Höchstens 3-mal benutzt, dann „ausgemustert“. Multiple Choice wird alles-oder-nichts gewertet. | `utils/question_bank.py` |
| MT-Nummern | Werden **nicht gespeichert**. „MT 5“ ist einfach das 5. Minithema der Vorlesung in der Liste (ohne ausgeblendete). Blendet man ein Minithema aus, rutschen die Nummern. | `nacharbeit.minitopic_list` |
| Tagesplanung | Kalender in der Wochenübersicht: Lernzeit minus Termine, Quiz-Block 40 Min., dann To-dos nach Frist. Dauer = Mittel der letzten 5 Zeiten (gleiche Art, möglichst gleiches Modul), **ohne** 10 % Aufschlag, **ohne** Pausen, **ohne** Mischen. Klausurvorbereitung hat eine eigene, zweite Verteilung. Heute/Wochenliste zeigen To-dos nach **Frist**, nicht nach Plan. | `utils/scheduler.py`, `utils/exam_prep.py` |
| Deine Daten | Liegen im Cloud-Speicher (Daten-Repo), **nicht** hier in meiner Umgebung. Ich kann deine echten Antworten von hier aus nicht sehen. Den Vorher-Nachher-Vergleich muss deshalb die App selbst anzeigen (siehe Etappe 2). | `utils/cloud_sync.py` |

## Grundregeln für alle Etappen

- **Vor jeder Migration ein Backup** aller JSON-Dateien nach `data/backups/vor-teil-2-<Etappe>_<Zeit>/`, genau wie bei den
  früheren Umbauten. Danach wird nur **ergänzt**, nichts gelöscht. Eine Prüfsumme über alle alten Felder stellt
  sicher, dass sich nichts Altes verändert hat. Stimmt sie nicht, wird nichts gespeichert.
- Alte Felder (`focus`, `exercise_feedback`, `nacharbeit`, `history`, Fragen) bleiben unverändert stehen.
- Keine erklärenden Hinweistexte in der Oberfläche, keine Emojis, keine Kostenangaben (wie bisher).
- Nach jeder Etappe: Tests, Commit, Push auf den Arbeits-Branch und den App-Branch, dann sage ich dir „Reboot app“.

---

## Etappe 1: Termine und Ansichten (Abschnitte 6 und 7)

Keine Migration der Lerndaten. Ein Backup lege ich trotzdem an, weil To-do-Schlüssel verschoben werden.

**Ansichten**
- Wochenübersicht: Der Kalender rückt nach oben, direkt unter die Wochen-Navigation, über „Aufgaben dieser Woche“
  (`views/dashboard.py`).
- „Lernzeit aus deinem Apple-Kalender“ entfällt (`views/calendar_view.py`). Die Warnung bei einem kaputten Link und
  „Wochenmuster“ bleiben → F21.
- „KI aktiv · …“ in der Seitenleiste entfällt (`app.py`). „Kein API-Key – Offline-Modus“ bleibt.

**ExRW-Vorlesungen** (`config.json`, `storage.LECTURE_MOVES`)
| Thema | bisher | neu |
|---|---|---|
| Jahresabschluss II | 11.01. | 11.01. (bleibt) |
| Unternehmensanalyse | 18.01. | **25.01.** |
| Ext. RW jenseits des Jahresabschlusses | 25.01. | **01.02.** |
| Review Session / Q&A | 01.02. | **08.02.** |

Am 18.01. fällt die Vorlesung aus. Schon gespeicherte Daten zu diesen Terminen und die Erledigt-Häkchen wandern mit,
in umgekehrter Reihenfolge (sonst würden sich 25.01. und 01.02. überschreiben). Dafür gibt es schon einen Mechanismus,
der bei Mathe VL 8 verwendet wurde.
Achtung: Das Semesterende steht in `config.json` auf dem 06.02. Die App plant nach diesem Tag keine Vorlesungs-To-dos.
Ich setze es auf den 08.02., damit die letzte ExRW-Vorlesung ihr To-do bekommt. Andere Module betrifft das nicht.
Offen: Was passiert mit den ExRW-Übungen und den Extra-Sessions? → F1, F2

**ExRW-Übungsklausur:** Option 1 am 10.02., 8–10 Uhr; Option 2 am 11.02., 16–18 Uhr. Deine Wahl bleibt
gespeichert (`event_choices`), bis zur Wahl stehen beide im Kalender.

**ExRW „Vorbereiten“ statt Nacharbeit**
- Gilt für alle ExRW-Vorlesungen ab 11.01. Bei den schon gehaltenen Vorlesungen bleibt die Nacharbeit, wie sie
  war → F3.
- To-do „Vorlesung X vorbereiten (inkl. Upload)“, fällig 2 Tage **vor** der Vorlesung (Samstag). Der Reiter heißt bei
  diesen Vorlesungen „Vorbereiten“. Inhalt wie bei der Nacharbeit: Upload, Minithemen, Tutor-Prompt, Einfügefeld,
  gleiche Bewertung.
- Intern behalte ich den Schlüssel `…:nacharbeit` und die Art „Nacharbeit“. So bleiben Erledigt-Stand und
  Zeitmessung gleich, nur Etikett und Titel sagen „Vorbereiten“ → F4.
- Das alte, abgeschaltete „Vorbereiten“ (`PREP_ENABLED`) hat damit nichts zu tun und bleibt aus.

**VWL-Tutoriumsblätter**
Heute ist Tutoriumsblatt 9 am **21.12.** fällig. Neu ist es am **28.12.** fällig. Die Fristen der weiteren Blätter
verschieben sich entsprechend. Wie genau, brauche ich von dir → F5.

**Mathe:** Das To-do „Puffer-Termin Vorlesung Mo 11.01.“ entfällt (Eintrag aus `tasks` in `config.json`).

**Tests:** Neue Fristen und Termine je Modul, kein Daten- oder Häkchenverlust beim Verschieben.
**Tokens:** keine.

---

## Etappe 2: Punktesystem und Migration (Abschnitt 1)

### 2.1 Neues Punktesystem (`utils/mastery.py`, neu `utils/points.py`)
- Start 2, Minimum 0, Maximum 12.
- Quiz: Punkte nach deiner Tabelle (richtig/falsch × einfach/mittel/schwer).
- Tipp benutzt: Bisher zählt eine richtige Antwort mit Tipp wie „schwer“. Vorschlag: Das bleibt so (also 0
  Punkte) → F6.
- Nacharbeit / Vorbereiten / Übungsblatt: sicher +1, mittel 0, unsicher −1. Höchstens einmal je Minithema und
  Eingabe. Erwähnen mehrere Zeilen dasselbe Minithema, zählt die schwächere Stufe.
- Die Punkte werden weiter **aus dem Verlauf berechnet** und nicht als feste Zahl gespeichert. Jede neue Antwort
  speichert zusätzlich ihren Punktwert („pts“) im Verlauf. So ändert eine spätere Regeländerung alte Antworten nicht.
- **Zielpunkte und Faktoren** stehen in den Einstellungen (Reiter „Lernen“) und lassen sich ändern:
  Ziel 10/7/4/2, Faktor 3/2/1/0,5 für Prio 1/2/3/Streichen.
- **Fragenauswahl:** Gewicht = Faktor × (Ziel − Punkte). Sichere Themen bekommen ein Mindestgewicht, Vorschlag:
  Faktor × 0,5 → F7.
- **Verfall:** Ist ein Thema sicher und kam 14 Tage lang (Prio 1: 10 Tage) keine Frage, sinkt es um 1 Punkt.
  Vorschlag: alle weiteren 14 Tage ohne Frage noch einmal −1, aber nur, solange das Thema auf oder über dem Ziel
  liegt. Der Verfall wird aus den Daten berechnet, es gibt keinen Hintergrund-Job. Er zählt erst ab dem Tag der
  Umstellung, nicht rückwirkend → F8.
- Status-Anzeige: „x/Ziel Punkte“ statt „x/3“. Die Stufen „neu / unsicher / wird sicher / sicher“ bleiben, die
  Grenzen richten sich nach dem Ziel → F9.
- Die Leiter Single Choice → Multiple Choice bleibt wie bisher → F10.
- Das Tagesziel von 5 Quizfragen bleibt.

### 2.2 Fokus entfällt
- Reiter „Fokus“, Häkchen „Von dir“, Knopf „Fokus aus Analyse vorschlagen“, `focus.weight` in der Fragenauswahl
  und die Fokus-Anzeige in der Klausurvorbereitung werden entfernt.
- `data["focus"]` und `data["focus_analysis"]` bleiben in den Daten stehen und kommen zusätzlich ins Backup. Dein
  Analyse-Text wird in Etappe 3 weiterverwendet.
- Bis zum Import in Etappe 3 sind alle Minithemen „ohne Analyse“ = Prio 2. Ein jetzt „rausgenommenes“ Thema käme
  dadurch wieder dran → F11 (Vorschlag: deine eigenen Fokus-Klicks einmalig als eigene Priorität übernehmen).
- Was mit „Fokus-Häkchen“ genau gemeint ist → F12.

### 2.3 Fragen: Wiederverwendung und Wertung (`utils/question_bank.py`, `utils/sessions.py`)
- **Wiederverwendung neu:** Eine Frage kommt wieder, sobald seit ihrer letzten Verwendung 14 Tage vergangen sind
  **oder** 20 andere Fragen desselben Moduls beantwortet wurden. Die Grenze „höchstens 3-mal“ fällt weg.
  Ausgemusterte alte Fragen kommen dadurch wieder in den Pool. Gemeldete oder auffällige Fragen bleiben draußen.
- **Vorrat:** Je Minithema werden Fragen nur bei Bedarf erzeugt: wenn keine Frage frei ist, die die Regel erfüllt.
  Eine neue Frage darf eine alte variieren (die alte Frage geht als Vorlage mit). Alte Fragen bleiben unverändert.
- **Neues Fragenformat** (nur für neue Fragen): `minitopic_ids` (eins oder mehrere), `main_mt` (Hauptminithema),
  bei Multiple Choice zusätzlich je Aussage a–e ein Minithema (`option_mts`). Alte Fragen behalten `minitopic_id`
  und werden gewertet wie bisher: ein Minithema, volle Punkte.
- **Wertung Multiple Choice:** je Minithema: richtig, wenn alle seine Aussagen richtig gesetzt sind. Deine
  Einschätzung gilt für die ganze Frage. Punkte höchstens einmal je Minithema und Frage.
- **Wertung Single Choice mit mehreren Minithemen:** Hauptminithema volle Punkte, die anderen die Hälfte. Wie bei
  ungeraden Minuspunkten gerundet wird → F13.
- Die Fragenauswahl legt mehrere Minithemen nur dann in eine Frage, wenn sie aus derselben Vorlesung oder demselben
  Themenblock kommen → F14.
- Neben dem Hauptminithema darf eine neue Frage auch andere, gerade schwache Minithemen mitprüfen. Die App sagt
  Claude, welche das sein dürfen. Claude muss in der Antwort für jede Aussage das Minithema angeben. Fehlt das,
  wird die Frage neu erzeugt.

### 2.4 Freies Üben (Seite „Quiz“)
Neuer Bereich „Freies Üben“: Modul, Priorität(en) oder einzelne Minithemen wählen, 5/10/15 Fragen. Das geht auch,
wenn alles sicher ist. Die Antworten zählen normal für die Punkte.

### 2.5 Migration der Erfahrung
Ergebnis der Prüfung: **Es liegen Einzelantworten vor** (richtig/falsch, Einschätzung, Tipp, Datum, Frage-ID). Für die
Quizantworten brauche ich also keine Näherung, sondern rechne neu:
1. Start 2.
2. Alle Ereignisse eines Minithemas nach Datum durchgehen:
   - jede Quiz-, Check- oder Trainingsantwort nach der neuen Tabelle,
   - „teilweise richtig“ (alte Freitextfragen): Vorschlag 0 Punkte → F15,
   - Nacharbeit: sicher +1, wackelig 0, nicht verstanden −1, nicht geschafft keine Wertung,
   - alte Übungsrückmeldung je Blatt und Durchgang: gut +1, mittel 0, schlecht −1 (die schwächste je Blatt).
3. Nach jedem Schritt auf 0 bis 12 begrenzen.

Alte Karteikarten (Archiv) zählen wie bisher nicht → F16.

**Vorher-Nachher-Vergleich vor der Umstellung:** Deine Daten liegen nur in der Cloud. Deshalb baue ich zuerst eine
Vorschau in die App, unter Einstellungen → „Umstellung Punkte“. Sie zeigt je Modul:
- Anzahl Minithemen, „sicher“ alt (3/3) gegen „sicher“ neu (Ziel 7, solange alle Prio 2 sind), Durchschnittspunkte
  alt und neu, Verteilung (0–3 / 4–6 / 7–9 / 10–12),
- aufklappbar je Minithema: alte Punkte, neue Punkte und woher sie kommen (z. B. „5 Antworten, Nacharbeit
  wackelig, Blatt 3 gut“).

Erst mit dem Knopf „Umstellen“ läuft die Migration: Backup, dann alte Punkte und Fokuswerte nach
`data["points_archive"]` (mit Datum), dann das neue System aktivieren. Vorher ändert sich nichts.

**Tests:** Punktetabelle, Grenzen 0/12, Wertung bei mehreren Minithemen, Wiederverwendung (14 Tage / 20 Fragen),
Neuberechnung aus einem Beispielverlauf, Prüfsumme der Migration, Freies Üben.
**Tokens:** Migration und Punkte: keine. Fragen: wie bisher Sonnet in Paketen à 6 Fragen (ca. 10.000–25.000
Eingabe-Tokens je Paket, je nach Folien, ca. 6.000–8.000 Ausgabe-Tokens). Mehrere Minithemen je Frage machen die
Anfrage etwas länger (+5–10 %). Weil Fragen nicht mehr nach 3 Einsätzen ausgemustert werden, brauchst du auf Dauer
eher **weniger** neue Fragen.

---

## Etappe 3: Prioritäten, Import und Bewertung (Abschnitte 2 bis 4), Pilot Mathe

### 3.1 Feste MT-Nummern (Voraussetzung)
Damit „V2 MT 45“ immer dasselbe Minithema meint, bekommt jedes Minithema bei der Migration eine **feste Nummer je
Vorlesung** (`mt["nr"]`). Sie entspricht genau der Nummer, die die App heute im Popover „Minithemen für den Chat“
anzeigt. Danach ändert sich die Nummer nicht mehr, auch nicht beim Ausblenden. Neue Minithemen bekommen die nächste
freie Nummer. Teile eines geteilten Minithemas heißen „12a“, „12b“ → F17.

### 3.2 Datenfelder je Minithema
`data["priority"][mt] = {analysis: "1"|"2"|"3"|"streichen"|None, own: … oder None, beleg, quelle, block, teilthema,
imported_at}`. Es gilt die eigene Priorität, sonst die Analyse, sonst die Priorität des Blocks, sonst Prio 2
„ohne Analyse“ → F18.
Je Modul: `data["blocks"][name] = {klausurpunkte, haeufigkeit, teilthemen, anteil}` und
`data["exam_profile"] = {text, hash}` (das verdichtete Klausurprofil).

### 3.3 Oberfläche
- Der Reiter „Fokus“ wird zum Reiter **„Prioritäten“**: Analyse-Textfeld (dein bisheriger Text steht drin),
  Import-Vorschau, Tabelle aller Minithemen mit Spalten VL, MT, Thema, Block, Analyse-Prio, eigene Prio (per Klick
  änderbar), Beleg, Quelle, Punkte. Oben steht der Analysestand („Vorlesung 1 bis 7 analysiert, 8 bis 11 nicht“).
- Die eigene Priorität lässt sich auch in der Minithemen-Liste der Vorlesung (Reiter Upload) per Klick ändern.
- Klausurvorbereitung: je Themenblock „6 von 9 Minithemen sicher“.
- Minithemen „ohne Analyse“ tragen ein kleines Etikett.

### 3.4 Import (ohne KI)
Ein tolerantes Einlesen (`utils/analysis_import.py`) erkennt im Textfeld drei Tabellen am Kopf bzw. an der
Spaltenzahl:
1. Minithemen: `Vorlesung | MT-Nummer(n) | Thema | Themenblock | Teilthema | Priorität | Beleg`
2. Themenblöcke: `Themenblock | Klausurpunkte | Häufigkeit | Teilthemen`
3. Übungsaufgaben: `Blatt | Aufgabe | MT-Nummer(n) | Klausurnähe | Empfehlung | Grund | Beleg`

Toleranz: `|`, Tabulator oder mehrere Leerzeichen als Trenner; Markdown-Tabellen mit `|---|`; „V2“, „V02“, „2“;
„Prio 1“, „1“, „Streichen“; Bereiche „1, 3, 5–11“ mit Bindestrich oder Gedankenstrich; „V3 MT 25, 33; V2 MT 56“;
„[kein MT]“.

Vor dem Übernehmen zeigt die Vorschau:
- Prioritäten, die sich ändern würden (alt → neu), und neue Einträge,
- nicht lesbare Zeilen (wörtlich),
- Zeilen ohne passendes Minithema (z. B. „V8 MT 40“ gibt es nicht).

Erst „Übernehmen“ speichert. Der Import ändert nur die Analyse-Priorität der enthaltenen Zeilen, nie deine eigene
Priorität. Er lässt sich jederzeit wiederholen, auch nur für einzelne Vorlesungen. Der Prosa-Text der Analyse
bleibt im Feld.

**Feste Zuordnung Mathe (Vorschlag):** In `config.json` je Modul eine Umleitungstabelle, z. B.
`"mathe": [{"steht_bei": "V7 MT 19–36", "gehoert_zu": "V6 MT 19–36"}]`. Die Vorschau zeigt jede umgeleitete Zeile mit
dem Titel des Ziel-Minithemas, damit du prüfen kannst, ob es passt. Weil ich deine Analyse und die Mathe-Minithemen
nicht sehe, brauche ich ein Beispiel → F19.

### 3.5 Klausurprofil (einmal je Modul) – umgesetzt 19.12.
Haiku verdichtet den Prosa-Teil der Analyse (Aufbau der Klausur, typische Fallen, Widersprüche) zu einem Profil von
höchstens ca. 800 Wörtern, mit einer Liste „typische Fallen“. Es wird nur neu erstellt, wenn sich der Text ändert
(Prüfsumme). Neue Fragen bekommen das Profil statt des ganzen Analysetexts mit. Die typischen Fallen dienen als
Vorlage für falsche Aussagen. Das bisherige Stilprofil aus Altklausuren und Blättern bleibt zusätzlich bestehen.
**Tokens:** ca. 5.000–15.000 Eingabe- und 1.500 Ausgabe-Tokens je Modul, nur bei einer Textänderung.

### 3.6 Themenblöcke und Auswahl in zwei Stufen
- Klausuranteil je Block: aus den Klausurpunkten (Anteil an der Summe). Wo Punkte fehlen, aus der Häufigkeit
  → F20.
- Hat ein Modul Blöcke, wird erst ein Block gewählt (Gewicht = Anteil × mittlere Lücke seiner Minithemen), dann ein
  Minithema darin (Faktor × Lücke). Ohne Blöcke gilt die Formel aus Etappe 2.

### 3.7 Zu große Minithemen teilen – umgesetzt 19.12. (ohne KI-Prüfung)
- Vorschlag ohne KI zuerst: Minithemen mit vielen Folien (z. B. mehr als 8) oder mit mehreren Teilthemen aus der
  Analyse gelten als „zu groß“, solche mit einer halben Folie als „zu klein“.
- Optional eine einmalige KI-Prüfung je Modul (Haiku: Titel, Kurzinhalt und Folienanzahl aller Minithemen).
  **Tokens:** ca. 8.000–15.000 Eingabe- und 2.000–3.000 Ausgabe-Tokens je Modul.
- Du bestätigst jede Teilung einzeln. Die Teile übernehmen die Punkte und den Verlauf des Originals. Das Original
  wird ausgeblendet (nicht gelöscht) und gilt als sicher, wenn alle Teile sicher sind. Alte Fragen bleiben beim
  Original gespeichert, die Teile bekommen bei Bedarf neue Fragen. Zusammenlegen ist optional und kommt später.

### 3.8 Nacharbeit / Vorbereiten einfügen (ohne KI) – umgesetzt 19.12.
- Die App liest die Zeilen `[MT n · Folie X–Y]` unter SICHER / WACKELIG / NICHT VERSTANDEN / NICHT GESCHAFFT selbst.
  Die Nummern gelten für die Vorlesung, bei der du einfügst. Haiku wird dafür nicht mehr gebraucht. Nur Zeilen ohne
  lesbare MT-Nummer werden gezeigt und nicht geraten.
- Vorschau je Zeile: Zeile, Minithemen, Stufe, Begründung. Zuordnung und Stufe sind änderbar, dann Speichern.
- NICHT GESCHAFFT: keine Punkte. Vorschlag: In den Listen und im Wissensstand bekommt das Minithema eine graue Pille
  „nicht bearbeitet“, im Quiz wird es wie ein neues Thema bevorzugt, bis die erste Antwort kommt.
- Minithemen der Vorlesung, die in der Zusammenfassung gar nicht vorkommen, stehen grau darunter (wie heute).

### 3.9 Übungsblatt einfügen – umgesetzt 19.12.
- Neues Einfügefeld auf der Übungsseite, für den 1. und den 2. Durchgang getrennt. Die drei alten Felder bleiben
  gespeichert und werden darunter zum Lesen angezeigt → F22.
- Zeilen mit „Lief gut / Ging so / Lief schlecht“, Aufgabe, `[V2 MT 45, V7 MT 3]`, Thema/Fehler, Grund, Hilfe. Die
  Stufe ergibt sich nach deiner Regel (die niedrigere Stufe gewinnt, fehlende Hilfe = mittel).
- Nur Zeilen mit „[kein MT]“ oder ohne Nummer ordnet Haiku zu, mit den Minithemen der betroffenen Vorlesungen. In der
  Vorschau sind sie markiert. **Tokens:** ca. 2.000–6.000 Eingabe- und 500 Ausgabe-Tokens je Einfügen, und nur, wenn
  es solche Zeilen gibt.
- Die Aufgaben je Minithema („Kommt im Blatt dran“) kommen künftig aus diesen Zeilen und aus der Aufgabentabelle der
  Analyse. Die bisherige große Haiku-Zuordnung (Blatttext bis 18.000 Zeichen) braucht es für neue Rückmeldungen nicht
  mehr. Für alte bleibt sie gespeichert.
- **Altes Feedback übertragen (Vorschlag):** Die schon gespeicherte Zuordnung (gut/mittel/schlecht je Minithema
  und Blatt) gilt als Bewertung: gut = sicher, mittel = mittel, schlecht = unsicher. Sie fließt in Etappe 2 in die
  Punkte ein. Die alten Texte bleiben sichtbar. Für die Einstufung im 2. Durchgang bekommt jede Aufgabe die
  schwächste Stufe der Minithemen, die laut alter Zuordnung in ihr vorkamen.

### 3.10 Zweiter Durchgang je Aufgabe – umgesetzt 19.12.
- Empfehlung je Aufgabe aus der Aufgabentabelle (wiederholen / optional / überspringen). Feste Regel mit deiner
  Bewertung aus dem 1. Durchgang: unsicher → „wiederholen“, mittel → mindestens „optional“, sicher → Empfehlung der
  Analyse. Aufgaben ohne Analyse: „optional“ mit Etikett „ohne Analyse“.
- Auf der Übungsseite steht im Kasten „2. Durchgang“ je Aufgabe eine Auswahl. Deine Änderung wird als „von dir“
  gespeichert, und ein neuer Import überschreibt sie nie.
- To-dos (Vorschlag): je Blatt ein To-do „2. Durchgang Blatt 5: A2, A4“ nur mit den „wiederholen“-Aufgaben. Die
  Dauer richtet sich nach dem Anteil dieser Aufgaben am Blatt. Ein zweites To-do „optional: A1, A3“ wird nur bei
  Restzeit eingeplant. Hat ein Blatt keine „wiederholen“-Aufgabe, gibt es kein festes To-do. Der Schalter
  „Einplanen“ bleibt als Möglichkeit, ein ganzes Blatt abzuschalten.

**Reihenfolge:** zuerst Mathe (Import, Zuordnung, Blöcke, Teilen, Bewertung). Die anderen Module bekommen dieselben
Funktionen, du importierst dort erst, wenn Mathe sauber läuft.

---

## Etappe 4: Tagesplan (Abschnitt 5) – umgesetzt 19.12.2026

Ein einziger Planer (`utils/dayplan.py`) ersetzt die beiden heutigen Verteilungen (Kalender der Wochenübersicht und
Klausurvorbereitung). Heute, Wochenübersicht, Kalender und Klausurvorbereitung zeigen alle diesen Plan. Keine KI.

1. **Dauer** = Erfahrungswert × 1,1, auf 5 Minuten gerundet. Erfahrungswert = Mittel der letzten 5 Messungen
   derselben Art im selben Modul. Fehlen sie: dieselbe Art in allen Modulen, dann der Startwert aus den
   Einstellungen → F23. Neue Messungen gehen sofort ein.
2. **Pausen:** nach 3 Stunden Lernen am Stück 30 Minuten Pause, nach 6 Stunden insgesamt 1 Stunde (also eine zweite
   halbe Stunde). Die Pause belegt Zeit im Lernzeitfenster und erscheint im Kalender grau. Sie zählt nicht als
   Lernzeit.
3. **Mischen:** Hintereinander nie zweimal dasselbe Modul, wenn es sich vermeiden lässt. Je Tag höchstens ca. 50 %
   der Zeit für ein Modul, außer eine Frist erzwingt mehr. 2. Durchgänge und Altklausuren desselben Moduls nicht an
   zwei Tagen hintereinander, wenn es Alternativen gibt.
4. **Nie überziehen:** Erst die festen Fristen (früheste zuerst), dann der Rest nach Priorität und Frist. Was nicht
   in die Lernzeit des Tages passt (nach Abzug der Pausen), rutscht auf den nächsten Tag. Das Etikett „fällig 12.01.“
   bleibt sichtbar, verspätete Fristen sind rot.
5. **Neu berechnen:** bei jedem Öffnen. Für heute zählt nur die Lernzeit ab jetzt. Läuft ein Timer länger als
   geplant, rutscht der Rest nach hinten. Bist du schneller fertig, rückt etwas nach.
6. **Auf heute holen:** Knopf „Heute machen“ an To-dos kommender Tage (gespeichert in todos.json → `_today`). Sie
   stehen oben bei heute, und was nicht mehr passt, rutscht mit Vermerk auf morgen.

Der Quiz-Block (40 Min.) und deine manuell verschobenen Blöcke bleiben → F24.
Heute und die Wochenübersicht ordnen To-dos dann nach **geplantem Tag** statt nach Fälligkeit.

**Tests:** Tag nie über Kapazität, Pausen, Mischen, Übertrag mit Vermerk, „Heute machen“, Neuberechnung.
**Tokens:** keine.

---

## Token-Übersicht

| Wo | Modell | Wann | ca. Tokens |
|---|---|---|---|
| Punkte, Migration, Planung, Kalender, Übersichten, Import, Nacharbeit-Einlesen | – | – | 0 |
| Klausurprofil | Haiku | einmal je Modul und Textänderung | 6.000–16.000 |
| Prüfung zu großer Minithemen (optional) | Haiku | einmal je Modul | 10.000–18.000 |
| Übungsblatt: Zeilen ohne MT | Haiku | nur wenn es solche Zeilen gibt | 2.500–6.500 |
| Neue Fragen | Sonnet (wie bisher) | nur wenn der Vorrat leer ist | 16.000–33.000 je 6 Fragen |
| **Wegfall** Nacharbeit-Zuordnung | Haiku | bisher je Einfügen | −3.000 bis −8.000 |
| **Wegfall** große Blatt-Zuordnung (neue Rückmeldungen) | Haiku | bisher je Rückmeldung | −6.000 bis −10.000 |

## Betroffene Dateien (Überblick)
`config.json`, `app.py`, `utils/storage.py`, `utils/planner.py`, `utils/migration.py`, `utils/mastery.py`, neu
`utils/points.py`, `utils/question_bank.py`, `utils/sessions.py`, `utils/focus.py` (wird stillgelegt), neu
`utils/analysis_import.py`, `utils/nacharbeit.py`, `utils/units.py`, `utils/exam_prep.py`, `utils/scheduler.py`, neu
`utils/dayplan.py`, `views/dashboard.py`, `views/calendar_view.py`, `views/today_view.py`, `views/training_center.py`,
`views/session_ui.py`, `views/settings_view.py`, `views/exam_prep_view.py`, `views/module_view.py`,
`views/module_tabs/focus_tab.py` (wird zu Prioritäten), `views/module_tabs/nacharbeiten.py`,
`views/module_tabs/exercise_page.py`, `views/module_tabs/lecture_page.py`, Tests in `tests/test_teil2.py`, `CLAUDE.md`.

## Offene Fragen
Die Fragen F1 bis F24 stehen in der Chat-Nachricht zu diesem Plan.
