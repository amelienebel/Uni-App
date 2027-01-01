"""Kalender in der Wochenübersicht (Umbau 3, E8): Lernzeiten, Vorlesungen, feste Termine, Lernblöcke – ohne KI."""

from __future__ import annotations

from datetime import date

import streamlit as st

from utils import dayplan, scheduler, timelog
from utils.config import WEEKDAYS_SHORT, get_module
from views.common import is_mobile, kind_badge, md_escape, plan_action

TYPE_ICON = {"lecture": "school", "event": "event", "exam": "history_edu", "quiz": "quiz", "block": "schedule",
             "pause": "coffee"}


def _move(key: str, wkey: str) -> None:
    day = st.session_state[f"{wkey}_d"]
    start = st.session_state[f"{wkey}_t"]
    scheduler.pin(key, day, start)


def _entry(cfg: dict, e: dict, days: list[date], wkey: str) -> None:
    mid = e.get("module_id")
    short = get_module(cfg, mid)["short"] if mid and mid in {m["id"] for m in cfg["modules"]} else ""
    box = f"calblk_{mid}_{wkey}" if mid else f"calblk_{'pause' if e['type'] == 'pause' else 'none'}_{wkey}"
    with st.container(border=True, key=box):
        times = f"{e['start']:%H:%M}–{e['end']:%H:%M}"
        title = e["title"] + (f" ({e['part']})" if e.get("part") else "")
        head = f":material/{TYPE_ICON[e['type']]}: **{times}**"
        st.markdown(head)
        text = f"{'**' + short + '** · ' if short else ''}{md_escape(title)}"
        action = plan_action(e)
        if action:  # Antippen öffnet Vorlesung, Übungsblatt, Quiz …
            st.button(text, key=f"calopen_{wkey}", type="tertiary", on_click=action[0], args=action[1])
        else:
            st.markdown(text)
        if e.get("todo") and e["todo"].get("due"):
            due = f"fällig {e['todo']['due']:%d.%m.}"
            st.markdown(f"<span class='small-muted'>{due}</span>",
                        unsafe_allow_html=True)
        t = e.get("todo")
        if not t:
            return
        st.markdown(kind_badge(t.get("label") or t["kind"]))
        c1, c2 = st.columns(2)
        pop = c1.popover("", icon=":material/edit_calendar:", help="Verschieben", key=f"calpop_{wkey}",
                         on_change="rerun")
        if pop.open:  # Auswahl erst beim Öffnen aufbauen (schnellere Seite)
            with pop:
                st.selectbox("Tag", days, key=f"{wkey}_d", index=days.index(e["start"].date()),
                             format_func=lambda d: f"{WEEKDAYS_SHORT[d.weekday()]} {d:%d.%m.}")
                st.time_input("Beginn", e["start"].time(), key=f"{wkey}_t", step=900)
                st.button("Verschieben", key=f"{wkey}_go", type="primary", on_click=_move, args=(t["key"], wkey))
        if e.get("pinned"):
            c2.button("", key=f"calauto_{wkey}", icon=":material/auto_mode:", help="Wieder automatisch planen",
                      on_click=scheduler.unpin, args=(t["key"],))


def render(cfg: dict, monday: date, todos: list[dict] | None = None, now: date | None = None) -> None:
    plan = dayplan.week(cfg, monday)
    days = list(plan["days"])
    st.subheader(":material/calendar_view_week: Kalender")
    if plan["source"].startswith("fehler"):
        st.warning("Kalender-Link lädt nicht – Wochenmuster aus den Einstellungen.")
    elif plan["source"] != "kalender":
        st.caption("Lernzeit aus dem Wochenmuster (Einstellungen)")

    def day_head(d: date) -> str:
        study = sum(int((b - a).total_seconds() // 60) for a, b in plan["windows"][d])
        free = sum(int((b - a).total_seconds() // 60) for a, b in plan["free"][d])
        text = f"**{WEEKDAYS_SHORT[d.weekday()]} {d:%d.%m.}**"
        if study:
            text += f"  \n<span class='small-muted'>Lernzeit {timelog.format_minutes(study)}" \
                    + (f" · frei {timelog.format_minutes(free)}" if free else "") + "</span>"
        return text

    colors = " ".join(f"[class*='st-key-calblk_{m['id']}_'] {{border-left: 4px solid {m['color']};}}"
                      for m in cfg["modules"])
    st.markdown("<style>.st-key-calgrid p, .st-key-calgrid span {font-size: 0.8rem; line-height: 1.3;} "
                "[class*='st-key-calblk_'] {padding: 6px 8px; gap: 4px;} "
                "[class*='st-key-calopen_'] button {padding: 0; min-height: 0; text-align: left; "
                "justify-content: flex-start;} "
                "[class*='st-key-calopen_'] button div {justify-content: flex-start; text-align: left;} "
                "[class*='st-key-calopen_'] button p {white-space: normal; text-decoration: underline; "
                "text-decoration-color: rgba(128,128,128,0.5); text-underline-offset: 3px;} "
                "[class*='st-key-calblk_pause_'] {opacity: 0.55; background: rgba(128,128,128,0.12);} "
                f"{colors}</style>", unsafe_allow_html=True)
    grid = st.container(key="calgrid")
    if is_mobile():
        for d in days:
            if not plan["days"][d] and not plan["windows"][d]:
                continue
            grid.markdown(day_head(d), unsafe_allow_html=True)
            with grid:
                for i, e in enumerate(plan["days"][d]):
                    _entry(cfg, e, days, f"{d:%m%d}_{i}")
    else:
        cols = grid.columns(7, gap="small")
        for col, d in zip(cols, days):
            with col:
                st.markdown(day_head(d), unsafe_allow_html=True)
                for i, e in enumerate(plan["days"][d]):
                    _entry(cfg, e, days, f"{d:%m%d}_{i}")
    if plan["leftover"]:
        total = sum(m for _, m in plan["leftover"])
        with st.expander(f"Passt nicht in deine Lernzeiten · {timelog.format_minutes(total)}",
                         icon=":material/warning:"):
            for t, minutes in plan["leftover"]:
                mid = t.get("module_id")
                short = get_module(cfg, mid)["short"] + " · " if mid and mid in {m["id"] for m in cfg["modules"]} \
                    else ""
                st.markdown(f"{short}{t.get('short') or t['title']} · {timelog.format_minutes(minutes)} · "
                            f"fällig {t['due']:%d.%m.}")
