"""Einstellungen & Klausurtermine, darunter Export und Backup."""

from __future__ import annotations

from datetime import date, time, timedelta

import pandas as pd
import requests
import streamlit as st

from utils import ai, notify, planner
from utils.config import WEEKDAYS, module_label
from utils.storage import (get_exam_date, get_schedule, load_settings, save_settings,
                           semester_dates)
from views import export_view

SETTINGS_TABS = [":material/tune: Allgemein", ":material/download: Export", ":material/backup: Backup",
                 ":material/inventory_2: Ausgeblendet", ":material/rule: Fragen prüfen",
                 ":material/swap_horiz: Umstellung Punkte"]


def render(cfg: dict) -> None:
    st.title(":material/settings: Einstellungen")
    if st.session_state.get("settings_tabs") not in SETTINGS_TABS:
        st.session_state.pop("settings_tabs", None)
    tabs = SETTINGS_TABS if planner.LEARNING_V2 else SETTINGS_TABS[:3]
    general, export, backup, *rest = st.tabs(tabs, key="settings_tabs", on_change="rerun")
    with general:
        _general(cfg)
    with export:
        export_view.export_section(cfg)
    with backup:
        export_view.backup_section()
    if rest:
        from views import archive_view

        with rest[0]:
            archive_view.render(cfg)
        if len(rest) > 1:
            from views import review_view

            with rest[1]:
                review_view.render(cfg)
        if len(rest) > 2:
            from views import points_view

            with rest[2]:
                points_view.render(cfg)


def _calendar(cfg: dict) -> None:
    """Kalender (Umbau 3, E8): iCloud-Link (nur in den privaten Einstellungen), Wochenmuster, Terminwahl."""
    from utils import calendar_feed

    settings = load_settings()
    st.subheader("Kalender")
    with st.form("calendar_form"):
        url = st.text_input("Link zum Apple-Kalender (Lernzeiten)", settings.get("calendar_url", ""),
                            type="password", placeholder="webcal://…")
        pat = calendar_feed.pattern(settings)
        cols = st.columns(7)
        week = [cols[i].text_input(WEEKDAYS[i][:2], pat[i], key=f"studypat_{i}") for i in range(7)]
        choices = settings.get("event_choices") or {}
        groups = {}
        for ev in cfg["app"].get("events", []):
            if ev.get("choice"):
                groups.setdefault(ev["choice"], []).append(ev)
        picks = {}
        for group, evs in groups.items():
            opts = [0] + [ev["option"] for ev in evs]
            labels = {0: "noch offen", **{ev["option"]: f"{ev['title']} · {ev['date'][8:10]}.{ev['date'][5:7]}. "
                                          f"{ev['start']}–{ev['end']}" for ev in evs}}
            picks[group] = st.radio(evs[0]["title"].split(" (")[0], opts, index=opts.index(int(choices.get(group, 0))),
                                    format_func=labels.get, horizontal=True, key=f"evchoice_{group}")
        if st.form_submit_button("Speichern", type="primary"):
            settings["calendar_url"] = url.strip()
            settings["study_times"] = [w.strip() for w in week]
            settings["event_choices"] = {g: int(v) for g, v in picks.items() if v}
            save_settings()
            st.rerun()
    if settings.get("calendar_url"):
        if st.button("Kalender testen", icon=":material/sync:"):
            try:
                n = len(calendar_feed.parse(calendar_feed.fetch(settings["calendar_url"]), date.today(),
                                            date.today() + timedelta(days=13)))
                st.success(f"{n} Lernzeiten in den nächsten 2 Wochen gefunden.")
            except Exception as exc:  # noqa: BLE001
                st.error(f"Kalender lädt nicht: {exc.__class__.__name__}")


def _general(cfg: dict) -> None:
    settings = load_settings()
    ids = [m["id"] for m in cfg["modules"]]

    # --- Klausurtermine -----------------------------------------------------
    st.subheader("Klausurtermine")
    st.caption("Je näher die Klausur, desto häufiger fragt dich die App die Lernkarten des Fachs ab.")
    with st.form("exam_form"):
        new_dates = {}
        for mid in ids:
            entry = settings["exam_dates"].get(mid) or {}
            c1, c2, c3, c4 = st.columns([3, 2, 1, 2])
            c1.markdown(f"**{module_label(cfg, mid)}**")
            d = c2.date_input("Datum", value=get_exam_date(mid), key=f"exam_d_{mid}", format="DD.MM.YYYY",
                              label_visibility="collapsed")
            t = c3.text_input("Uhrzeit", entry.get("time", ""), key=f"exam_t_{mid}", placeholder="10:00",
                              label_visibility="collapsed")
            r = c4.text_input("Raum", entry.get("room", ""), key=f"exam_r_{mid}", placeholder="Raum",
                              label_visibility="collapsed")
            new_dates[mid] = {"date": d.isoformat() if d else "", "time": t, "room": r}
        if st.form_submit_button("Klausurtermine speichern", type="primary"):
            settings["exam_dates"] = new_dates
            save_settings()
            st.success("Gespeichert.")
            st.rerun()

    # --- Semester -------------------------------------------------------------
    if planner.EXAM_PREP_V2:
        _calendar(cfg)
    st.subheader("Semester")
    start, end = semester_dates(cfg)
    with st.form("semester_form"):
        c1, c2 = st.columns(2)
        new_start = c1.date_input("Vorlesungsbeginn", start, format="DD.MM.YYYY")
        new_end = c2.date_input("Vorlesungsende", end, format="DD.MM.YYYY")
        if st.form_submit_button("Speichern"):
            if new_end <= new_start:
                st.error("Das Vorlesungsende muss nach dem Beginn liegen.")
            else:
                settings["semester_start"], settings["semester_end"] = new_start.isoformat(), new_end.isoformat()
                save_settings()
                st.success("Gespeichert.")

    # --- Stundenplan ----------------------------------------------------------
    st.subheader("Stundenplan")
    st.caption("Grundlage für Wochenübersicht und To-do-Fristen. Standardwerte stammen aus config.json – "
               "bitte an deinen LSF-Stundenplan anpassen.")
    names = {mid: module_label(cfg, mid, short=True) for mid in ids}
    rows = [{"Modul": names.get(e["module_id"], e["module_id"]), "Typ": e.get("type", "Vorlesung"),
             "Tag": WEEKDAYS[int(e.get("weekday", 0))], "Beginn": e.get("start", ""), "Ende": e.get("end", ""),
             "Raum": e.get("room", "")} for e in get_schedule(cfg)]
    edited = st.data_editor(
        pd.DataFrame(rows), num_rows="dynamic", hide_index=True, width="stretch", key="schedule_editor",
        column_config={
            "Modul": st.column_config.SelectboxColumn(options=list(names.values()), required=True),
            "Typ": st.column_config.SelectboxColumn(options=["Vorlesung", "Übung", "Tutorium", "Sonstiges"],
                                                    required=True),
            "Tag": st.column_config.SelectboxColumn(options=WEEKDAYS, required=True),
            "Beginn": st.column_config.TextColumn(help="Format HH:MM"),
            "Ende": st.column_config.TextColumn(help="Format HH:MM"),
        })
    c1, c2 = st.columns(2)
    if c1.button("Stundenplan speichern", type="primary"):
        name_to_id = {v: k for k, v in names.items()}
        schedule = []
        for _, row in edited.iterrows():
            if not row["Modul"] or not row["Tag"]:
                continue
            schedule.append({"module_id": name_to_id[row["Modul"]], "type": row["Typ"] or "Vorlesung",
                             "weekday": WEEKDAYS.index(row["Tag"]), "start": row["Beginn"] or "",
                             "end": row["Ende"] or "", "room": row["Raum"] or ""})
        settings["schedule"] = schedule
        save_settings()
        st.success("Stundenplan gespeichert.")
    if c2.button("Auf config.json zurücksetzen", icon=":material/undo:"):
        settings["schedule"] = None
        save_settings()
        st.rerun()

    # --- Lernparameter ----------------------------------------------------------
    st.subheader("Lernparameter")
    learning = settings["learning"]
    if planner.LEARNING_V2:
        _deadlines_caption(cfg)
    else:
        _card_params(cfg, learning)

    # --- Push-Erinnerungen & Podcast ----------------------------------------------
    st.subheader(":material/notifications: Push-Erinnerungen")
    conf = notify.settings()
    st.markdown(
        "Erinnerungen ans Karteikarten-Lernen kommen über die kostenlose App **ntfy** aufs Handy:\n"
        "1. Lade **ntfy** aus dem App Store (Symbol: weiße Glocke auf grünem Grund) und öffne sie.\n"
        "2. Tippe auf **+**, gib als Thema genau das hier ein und tippe auf **Subscribe**:")
    st.code(conf["topic"], language=None)
    st.caption("Das Thema ist dein persönlicher, zufälliger Kanal – gib es nicht weiter.")
    with st.form("notify_form"):
        c1, c2 = st.columns(2)
        enabled = c1.toggle("Tägliche Erinnerung aktiv", value=conf["enabled"])
        hh, mm = (int(x) for x in conf["time"].split(":"))
        at = c2.time_input("Uhrzeit", value=time(hh, mm), step=900)
        if st.form_submit_button("Speichern", type="primary"):
            conf.update({"enabled": enabled, "time": f"{at:%H:%M}", "scheduled": {}})
            save_settings()
            st.success("Gespeichert. Die Erinnerungen der nächsten Tage werden beim nächsten Öffnen eingeplant.")
    if st.button("Testnachricht senden", icon=":material/send:"):
        try:
            notify.send(conf["topic"], "Amelies Lern-App", "Es klappt! Ab jetzt erinnere ich dich ans Lernen.")
            st.success("Gesendet – kommt sie auf dem Handy an?")
        except requests.RequestException as exc:
            st.error(f"Senden fehlgeschlagen: {exc}")
    st.caption("Die App plant beim Öffnen immer die nächsten 3 Tage ein. Öffnest du sie länger nicht, pausieren die "
               "Erinnerungen. Es wird nur erinnert, wenn Karteikarten fällig sind.")

    # --- KI -----------------------------------------------------------------------
    st.subheader("KI-Einstellungen")
    if ai.is_available():
        st.success("API-Key aus `.env` geladen (wird aus Sicherheitsgründen nicht angezeigt).")
    else:
        st.warning("Kein API-Key gefunden. Lege im Projektordner eine Datei `.env` an:\n\n"
                   "```\nANTHROPIC_API_KEY=sk-ant-...\n```\n\nund starte die App neu. Ohne Key laufen "
                   "alle Funktionen im Offline-Modus (heuristische Analyse, keine Chats).")
    ai._settings()  # legt ggf. die Modellwahl pro Aufgabe an
    with st.form("ai_form"):
        models = list(ai.MODELS)
        chosen = {}
        cols = st.columns(2)
        for n, (task, (label, default)) in enumerate(ai.TASKS.items()):
            current = settings["ai"]["models"].get(task, default)
            chosen[task] = cols[n % 2].selectbox(label, models, index=models.index(current) if current in models
                                                 else models.index(default), format_func=ai.MODELS.get,
                                                 key=f"aimodel_{task}")
        efforts = list(ai.EFFORTS)
        effort = st.selectbox("Gründlichkeit (Effort)", efforts,
                              index=efforts.index(settings["ai"].get("effort", "medium"))
                              if settings["ai"].get("effort") in efforts else 1, format_func=ai.EFFORTS.get)
        visual = st.toggle("Folien immer komplett genau lesen (statt nur ausgewählte Seiten mit Abbildungen)",
                           value=bool(settings["ai"].get("visual_pdf")),
                           help="Aus (empfohlen): Zuerst wird nur der Text gelesen. Danach schlägt die App die Seiten "
                                "mit Abbildungen vor, und du entscheidest, welche genau gelesen werden.")
        if st.form_submit_button("Speichern"):
            settings["ai"].update({"models": chosen, "effort": effort, "visual_pdf": visual})
            save_settings()
            st.success("Gespeichert.")

    st.caption(f"Stand: {date.today():%d.%m.%Y} · Daten liegen lokal im Ordner `data/`.")


def _card_params(cfg: dict, learning: dict) -> None:
    with st.form("learning_form"):
        limit = st.number_input("Max. Wiederholungen pro Modul und Sitzung", 10, 500,
                                int(learning["daily_review_limit"]), step=10)
        new_min = st.number_input("Neue Karteikarten pro Modul und Tag (mindestens)", 0, 200,
                                  int(learning.get("new_per_day", 15)), step=5,
                                  help="Steht die Klausur näher, erhöht die App die Zahl automatisch, damit alle "
                                  "Karten eine Woche vor der Klausur eingeführt sind.")
        days = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
        lines = []
        for m in cfg["modules"]:
            dl = m.get("deadlines", {})
            if dl:
                lines.append(f"- **{m['short']}**: "
                             + (f"vorbereiten {days[dl['prep_weekday']]} · " if planner.PREP_ENABLED else "")
                             + "nachbereiten "
                             f"{days[dl['review_weekday']]} · Übungsblatt {days[dl['exercise_weekday']]}")
        st.caption("Feste Fristen (in config.json → deadlines):\n" + "\n".join(lines))
        if st.form_submit_button("Speichern"):
            learning.update({"daily_review_limit": int(limit), "new_per_day": int(new_min)})
            save_settings()
            st.success("Gespeichert.")


def _deadlines_caption(cfg: dict) -> None:
    days = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
    names = (("upload", "Upload"), ("nacharbeit", "Nacharbeit"), ("check1", "Check 1"), ("uebung", "Übungsblatt"),
             ("check2", "Check 2"), ("training", "Wochentraining"))
    lines = []
    for m in cfg["modules"]:
        wd = m.get("deadlines", {}).get("upload_weekday")
        if wd is None:
            continue
        start = date(2026, 11, 2) + timedelta(days=int(wd))
        parts = []
        for step, name in names:
            d = planner.step_due(m, start, step)
            parts.append(f"{name} {days[d.weekday()]}" + (" (Folgewoche)" if d >= date(2026, 11, 9) else ""))
        lines.append(f"- **{m['short']}**: " + " · ".join(parts))
    st.caption("Feste Fristen (in config.json → deadlines):\n" + "\n".join(lines))
