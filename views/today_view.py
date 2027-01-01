"""Heute: Termine, fällige To-dos, Karteikarten und Klausur-Lernplan auf einen Blick."""

from __future__ import annotations

import re
from datetime import timedelta

import streamlit as st

from utils import dayplan, exam_plan, mastery, notify, planner, timelog
from utils import spaced_repetition as sr
from utils.config import WEEKDAYS, get_module
from utils.storage import (in_timetable, days_until_exam, get_schedule, lecture_breaks, load_extra, load_module, load_settings,
                           load_todos, planning_end, semester_dates, today)
from views import cards_center
from views.common import pause_controls, today_button, open_training, park_button, parked_list, NEXT_GROUP, grouped, group_header, prio_button, timer_button, kind_icon, todo_text, custom_todo_form, delete_custom_todo, goto, micon, open_todo, open_unit, todo_module, toggle_todo


def _safe(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z]", "_", text)


def _open_event(cfg: dict, ev: dict) -> None:
    from utils import units

    module = get_module(cfg, ev["module_id"])
    unit_id = units.unit_for_event(cfg, module, load_module(module["id"]), ev.get("type", ""), ev["date"])
    open_unit(module["id"], unit_id)


def _todo_row(cfg: dict, t: dict, modules_data: dict, state: dict, now, with_kind: bool = False) -> None:
    module = todo_module(cfg, t)
    key = f"today_{t['key']}"
    st.session_state[key] = planner.todo_done(t, modules_data, state)
    with st.container(key=f"tdrow_{module['id']}_today_{_safe(t['key'])}"):
        c0, c1, c2, c3, c4, c5, c6 = st.columns([0.5, 8, 3, 0.8, 0.8, 0.8, 0.8], vertical_alignment="center")
        c0.checkbox("Erledigt", key=key, on_change=toggle_todo, args=(t, key), label_visibility="collapsed")
        c1.button(f"**{module['short']}** · " + (f"{kind_icon(t.get('label') or t['kind'])} " if with_kind else "") + todo_text(t),
                  key=f"open_{key}", type="tertiary", icon=micon(module), on_click=open_todo, args=(t,),
                  help=t["title"])
        due = ("fällig " if t.get("planned") or t.get("late") else "") + planner.format_due(t["due"], now)
        if t.get("planned"):
            due += f" · geplant {t['planned']:%d.%m.}"
        if t.get("moved"):
            due += " · von heute verschoben"
        c2.markdown(f"<span class='small-muted'>{due}</span>",
                    unsafe_allow_html=True)
        if t.get("custom"):
            c2.button("", key=f"del_{key}", icon=":material/delete:", type="tertiary", help="Löschen",
                      on_click=delete_custom_todo, args=(t["key"],))
        prio_button(c3, t["key"], key)
        park_button(c4, t, key, now)
        timer_button(c5, t, key)
        today_button(c6, t, key, now)


def render(cfg: dict) -> None:
    now = today()
    sem_start, sem_end = semester_dates(cfg)
    breaks = lecture_breaks(cfg)
    modules_data = {m["id"]: load_module(m["id"]) for m in cfg["modules"]}
    state = load_todos()
    if err := notify.ensure_scheduled(cfg, now):
        st.caption(err)

    st.title(f":material/today: Heute · {WEEKDAYS[now.weekday()]}, {now:%d.%m.}")

    # --- Kennzahlen ------------------------------------------------------------
    schedule = get_schedule(cfg)
    monday = planner.monday_of(now)
    # offene Aufgaben früherer Wochen wandern mit (nicht nur die letzte Woche)
    todos = planner.overdue_before(cfg, modules_data, schedule, monday, sem_start, sem_end,
                                   load_settings()["learning"], state, breaks)
    todos += planner.generate_todos(cfg, modules_data, schedule, monday, sem_start, sem_end,
                                    load_settings()["learning"], breaks)
    tomorrow, after = now + timedelta(days=1), now + timedelta(days=2)
    if planner.monday_of(after) != monday:  # Samstag/Sonntag: morgen/übermorgen gehört zur nächsten Woche
        todos += planner.generate_todos(cfg, modules_data, schedule, planner.monday_of(after), sem_start,
                                        sem_end, load_settings()["learning"], breaks)
    todos += planner.custom_todos(state, end=after)
    plan = dayplan.plan(cfg)
    todos += plan["all_todos"]  # alles Eingeplante, auch mit späterer Frist
    seen, open_todos, parked, next_day, day_after, later = set(), [], [], [], [], []
    for t in todos:
        if t["key"] in seen or t["kind"] in ("Wiederholung", "Klausurvorbereitung"):
            continue
        seen.add(t["key"])
        if planner.todo_done(t, modules_data, state):
            continue
        if planner.is_parked(state, t["key"]):
            if t["due"] <= now:
                parked.append(t)
            continue
        if t["key"] in plan["late"]:
            t = {**t, "late": True}
        if t["key"] in plan["moved"]:
            t = {**t, "moved": True}
        day = dayplan.planned_day(plan, t)
        if day <= now:
            open_todos.append(t)
        elif day == tomorrow:
            next_day.append(t)
        elif day == after:
            day_after.append(t)
        elif t["due"] <= now:
            later.append({**t, "planned": day})
    open_todos.sort(key=lambda t: (t["due"], t["module_id"] or "", t.get("step", 9)))
    new_min = int(load_settings()["learning"].get("new_per_day", sr.DEFAULT_NEW_PER_DAY))
    card_plan = {mid: sr.daily_plan(d["cards"], days_until_exam(mid), new_min) for mid, d in modules_data.items()}
    due_cards = {mid: p["reviews"] + p["new"] for mid, p in card_plan.items()}
    c1, c2, c3 = st.container(key="kpis").columns(3)
    paused = sum(p["minutes"] for p in timelog.pauses(now, now))
    c3.metric("Heute gelernt", timelog.format_minutes(timelog.day_totals(now, now).get(now, 0)),
              help=f"Pausen heute: {timelog.format_minutes(paused)}" if paused else None)
    c1.metric("Offene To-dos", len(open_todos),
              help="Überfällig und heute fällig")
    if planner.LEARNING_V2:
        c2.metric("Überfällig", sum(1 for t in open_todos if t["due"] < now))
    else:
        c2.metric("Karteikarten heute", sum(due_cards.values()),
                  help=f"{sum(p['reviews'] for p in card_plan.values())} Wiederholungen + "
                  f"{sum(p['new'] for p in card_plan.values())} neue Karten")

    if planner.LEARNING_V2:  # ohne Lernstand-Spalte: Termine und To-dos über die ganze Breite
        left, right = st.container(key="todaymain"), None
    else:
        left, right = st.columns([3, 2], gap="large")
    with left:
        # --- Tagesplan als Zeitleiste ------------------------------------------------
        if planner.EXAM_PREP_V2:
            from views import today_timeline

            today_timeline.render(cfg, plan)
            pause_controls("today")

        # --- Termine ---------------------------------------------------------------
        st.subheader(":material/event: Termine heute")
        events = [e for e in planner.week_events(schedule, monday) if e["date"] == now and in_timetable(e)
                  and not planner.lecture_cancelled(cfg, e)
                  and sem_start <= now <= planning_end(cfg) and not planner.break_for(now, breaks)]
        if not events:
            st.caption("Heute keine Veranstaltungen.")
        for i, ev in enumerate(events):
            module = get_module(cfg, ev["module_id"])
            with st.container(key=f"tdrow_{module['id']}_ev_{i}"):
                c1, c2, c3 = st.columns([3, 2, 0.5], vertical_alignment="center")
                c1.button(f"**{module['short']}** · {ev.get('type', '')}", key=f"today_ev_{i}", type="tertiary",
                          icon=micon(module), on_click=_open_event, args=(cfg, ev))
                c2.caption(f"{ev.get('start', '')}–{ev.get('end', '')} · {ev.get('room', '')}")
                timer_button(c3, {"key": f"termin:{module['id']}:{now.isoformat()}:{ev.get('start', '')}",
                                  "module_id": module["id"], "kind": "Vorlesungen",
                                  "short": f"{ev.get('type', 'Vorlesung')} {module['short']}"}, f"ev_{i}")

        # --- Quiz: Tagesziel je Modul (kein Rückstand) -------------------------------
        if planner.QUIZ_REPLACES_CHECKS:
            st.subheader(":material/quiz: Quiz heute")
            with st.container(horizontal=True, gap="small", key="quizgoals"):
                for module in cfg["modules"]:
                    n = mastery.answered_on(modules_data[module["id"]], now)
                    reached = n >= mastery.DAILY_GOAL
                    st.button(f"{module['short']} {n}/{mastery.DAILY_GOAL}", key=f"quizgoal_{module['id']}",
                              icon=":material/check_circle:" if reached else micon(module),
                              type="primary" if reached else "secondary", on_click=open_training,
                              args=(module["id"],))

        # --- To-dos ----------------------------------------------------------------
        h1, h2 = st.columns([3, 2], vertical_alignment="bottom")
        h1.subheader(":material/checklist: To-dos")
        with h2:
            custom_todo_form(cfg, "today_new", now)
        if not open_todos:
            st.caption("Nichts offen – stark!")
        for name, items in grouped(open_todos):
            group_header(name, len(items))
            for t in items:
                _todo_row(cfg, t, modules_data, state, now, with_kind=name == NEXT_GROUP)
        later.sort(key=lambda t: (t["planned"], t["due"]))
        for title, items_of_day in (("Morgen", next_day), ("Übermorgen", day_after), ("Später", later)):
            if not items_of_day:
                continue
            st.subheader(f":material/event_upcoming: {title}")
            for name, items in grouped(items_of_day):
                group_header(name, len(items))
                for t in items:
                    _todo_row(cfg, t, modules_data, state, now, with_kind=name == NEXT_GROUP)
        parked_list(cfg, parked, "today")

        # --- Klausur-Lernplan --------------------------------------------------------
        conf = load_extra("exam_plan").get("settings", {})
        start_date = exam_plan.start_of(conf)
        if now >= start_date and not planner.EXAM_PREP_V2:  # neu: Klausur-To-dos stehen direkt bei den To-dos
            st.subheader(":material/event_note: Klausur-Lernplan heute")
            plan = exam_plan.build_plan(cfg, modules_data, state, start_date, now,
                                        conf.get("weekday_blocks", 2), conf.get("weekend_blocks", 3))
            items = plan["days"][0]["items"] if plan["days"] and plan["days"][0]["date"] == now else []
            if not items:
                st.caption("Heute steht nichts aus dem Klausurplan an.")
            for item in items:
                if item["kind"] == "Klausur":
                    st.error(f"Klausur {get_module(cfg, item['module_id'])['short']} – viel Erfolg!")
                    continue
                key = exam_plan.plan_key(item["module_id"], item["id"])
                wkey = f"todayplan_{key}"
                st.session_state[wkey] = bool(state.get(key))
                module = get_module(cfg, item["module_id"])
                with st.container(key=f"tdrow_{module['id']}_plan_{_safe(key)}"):
                    st.checkbox(f"**{module['short']}** · {item['title']}", key=wkey, on_change=toggle_todo,
                                args=({"key": key, "module_id": module["id"]}, wkey))
            st.button("Ganzen Plan ansehen", key="today_plan", type="tertiary", icon=":material/arrow_forward:",
                      on_click=goto, args=("examplan",))

    if right is None:
        return
    with right:
        # --- Karteikarten ------------------------------------------------------------
        st.subheader(":material/style: Karteikarten")
        if not any(due_cards.values()):
            st.caption("Heute ist nichts fällig.")
        for module in cfg["modules"]:
            n = due_cards[module["id"]]
            if n:
                with st.container(key=f"tdrow_{module['id']}_cards"):
                    c1, c2 = st.columns([3, 2], vertical_alignment="center")
                    p = card_plan[module["id"]]
                    c1.markdown(f"{micon(module)} **{module['short']}** · {p['reviews']} wiederholen"
                                + (f" + {p['new']} neu" if p["new"] else ""))
                    c2.button("Lernen", key=f"learn_{module['id']}", on_click=cards_center.learn_due, args=(cfg, module["id"]),
                              width="stretch")
