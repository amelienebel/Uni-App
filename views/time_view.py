"""Lernzeit: laufender Timer, freier Timer, Statistiken (je Tag, Modul, Aufgabenart) und Liste aller Einträge."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import altair as alt
import pandas as pd
import streamlit as st

from utils import planner, timelog
from utils.config import WEEKDAYS, get_module
from utils.storage import semester_dates
from views.common import GROUPS, group_of, pause_controls

PERIODS = ["Diese Woche", "Letzte Woche", "Letzte 30 Tage", "Semester"]
OTHER = "Sonstiges"
LECTURES = "Vorlesungen"
FREE_KINDS = [name for name, _ in GROUPS] + [LECTURES, OTHER]


def _category(kind: str | None) -> str:
    if kind in FREE_KINDS:
        return kind
    i = group_of({"kind": kind or ""})
    return GROUPS[i][0] if i < len(GROUPS) else OTHER


def _module_name(cfg: dict, module_id: str | None) -> str:
    if not module_id:
        return "Ohne Modul"
    try:
        return get_module(cfg, module_id)["short"]
    except (KeyError, StopIteration, TypeError):
        return module_id


def _range(cfg: dict, period: str) -> tuple[date, date]:
    today = timelog.now().date()
    monday = planner.monday_of(today)
    if period == "Diese Woche":
        return monday, monday + timedelta(days=6)
    if period == "Letzte Woche":
        return monday - timedelta(days=7), monday - timedelta(days=1)
    if period == "Letzte 30 Tage":
        return today - timedelta(days=29), today
    start, end = semester_dates(cfg)
    return start, max(end, today)


def _running(cfg: dict) -> None:
    r = timelog.running()
    if not r:
        return
    start = datetime.fromisoformat(r["start"])
    with st.container(border=True, key="tmr_running"):
        c1, c2 = st.columns([5, 1.4], vertical_alignment="center")
        c1.markdown(f":material/timer: **{_module_name(cfg, r.get('module_id'))}** · {r.get('title') or r.get('kind')}  \n"
                    f"seit {start:%H:%M} Uhr · {timelog.format_minutes(timelog.elapsed_minutes(r['start']))}")
        c2.button("Stopp", key="tmr_stop_page", icon=":material/stop:", type="primary", width="stretch",
                  on_click=timelog.stop)


def _free_timer(cfg: dict) -> None:
    with st.popover("Timer ohne Aufgabe starten", icon=":material/play_arrow:"):
        ids = [None] + [m["id"] for m in cfg["modules"]]
        module_id = st.selectbox("Modul", ids, format_func=lambda m: _module_name(cfg, m), key="tmr_free_mod")
        kind = st.selectbox("Art", FREE_KINDS, index=len(FREE_KINDS) - 1, key="tmr_free_kind")
        title = st.text_input("Was lernst du?", key="tmr_free_title", placeholder="z. B. Altklausur 2023")
        if st.button("Starten", key="tmr_free_start", icon=":material/play_arrow:", type="primary"):
            timelog.start(f"frei:{timelog.now().isoformat()}", module_id, kind, title.strip() or kind)
            st.rerun()


def _manual(cfg: dict) -> None:
    with st.popover("Nachtragen", icon=":material/add:"):
        with st.form("tmr_manual", clear_on_submit=True, border=False):
            ids = [None] + [m["id"] for m in cfg["modules"]]
            module_id = st.selectbox("Modul", ids, format_func=lambda m: _module_name(cfg, m))
            kind = st.selectbox("Art", FREE_KINDS, index=len(FREE_KINDS) - 1)
            title = st.text_input("Was?")
            day = st.date_input("Tag", value=timelog.now().date(), format="DD.MM.YYYY")
            begin = st.time_input("Beginn", value=datetime.strptime("10:00", "%H:%M").time(), step=300)
            minutes = st.number_input("Minuten", min_value=1, max_value=720, value=30, step=5)
            if st.form_submit_button("Speichern", type="primary"):
                timelog.add_entry(module_id, kind, title.strip() or kind, day, begin, int(minutes))
                st.rerun()


def _charts(cfg: dict, rows: list[dict], first: date, last: date) -> None:
    colors = {m["short"]: m["color"] for m in cfg["modules"]}
    colors.setdefault("Ohne Modul", "#9AA3AF")
    df = pd.DataFrame([{"Tag": e["date"], "Modul": _module_name(cfg, e.get("module_id")),
                        "Art": _category(e.get("kind")), "Minuten": e["minutes"]} for e in rows])
    domain = [m for m in colors if m in set(df["Modul"])]
    scale = alt.Scale(domain=domain, range=[colors[m] for m in domain])

    weekly = (last - first).days > 40  # Semester: je Woche statt je Tag
    if weekly:
        df["Tag"] = df["Tag"].map(planner.monday_of)
        buckets = sorted({planner.monday_of(first + timedelta(days=i)) for i in range((last - first).days + 1)})
        label = lambda d: f"KW {d.isocalendar()[1]}"  # noqa: E731
    else:
        buckets = [first + timedelta(days=i) for i in range((last - first).days + 1)]
        label = lambda d: f"{WEEKDAYS[d.weekday()][:2]} {d:%d.%m.}"  # noqa: E731
    per_day = df.groupby(["Tag", "Modul"], as_index=False)["Minuten"].sum()
    totals = per_day.groupby("Tag")["Minuten"].sum().to_dict()
    # Achsenbeschriftung zweizeilig: Tag | Summe (Tagessumme steht unter jeder Säule)
    full = lambda d: f"{label(d)}|{timelog.format_minutes(totals[d]) if totals.get(d) else '–'}"  # noqa: E731
    per_day["Stunden"] = (per_day["Minuten"] / 60).round(2)
    per_day["Datum"] = per_day["Tag"].map(full)
    per_day["Zeit"] = per_day["Minuten"].map(timelog.format_minutes)
    order = [full(d) for d in buckets]
    st.markdown("**Je Woche**" if weekly else "**Je Tag**")
    bars = alt.Chart(per_day).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
        x=alt.X("Datum:N", sort=order, scale=alt.Scale(domain=order), title=None,
                axis=alt.Axis(labelAngle=0 if len(order) <= 7 else -45, labelExpr="split(datum.label, '|')",
                              labelFontSize=11, labelLineHeight=14)),
        y=alt.Y("sum(Stunden):Q", title="Stunden"),
        color=alt.Color("Modul:N", scale=scale, legend=alt.Legend(orient="bottom", title=None)),
        tooltip=[alt.Tooltip("Modul"), alt.Tooltip("Zeit:N", title="Zeit")],
    )
    st.altair_chart(bars.properties(height=280), use_container_width=True)

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Je Modul**")
        per_mod = df.groupby("Modul", as_index=False)["Minuten"].sum().sort_values("Minuten", ascending=False)
        per_mod["Zeit"] = per_mod["Minuten"].map(timelog.format_minutes)
        per_mod["Stunden"] = (per_mod["Minuten"] / 60).round(2)
        st.altair_chart(alt.Chart(per_mod).mark_bar(cornerRadiusEnd=3).encode(
            y=alt.Y("Modul:N", sort="-x", title=None), x=alt.X("Stunden:Q", title="Stunden"),
            color=alt.Color("Modul:N", scale=scale, legend=None), tooltip=["Modul", "Zeit"],
        ).properties(height=max(120, 36 * len(per_mod))), use_container_width=True)
    with c2:
        st.markdown("**Je Aufgabenart**")
        per_kind = df.groupby("Art", as_index=False)["Minuten"].sum()
        kind_order = [k for k in FREE_KINDS if k in set(per_kind["Art"])]
        per_kind["Zeit"] = per_kind["Minuten"].map(timelog.format_minutes)
        per_kind["Stunden"] = (per_kind["Minuten"] / 60).round(2)
        st.altair_chart(alt.Chart(per_kind).mark_bar(cornerRadiusEnd=3, color="#5B7FCC").encode(
            y=alt.Y("Art:N", sort=kind_order, title=None), x=alt.X("Stunden:Q", title="Stunden"),
            tooltip=["Art", "Zeit"],
        ).properties(height=max(120, 36 * len(per_kind))), use_container_width=True)

    by_task = df.assign(Was=[(e.get("title") or e.get("kind") or "") for e in rows]) \
        .groupby(["Modul", "Art", "Was"], as_index=False)["Minuten"].sum().sort_values("Minuten", ascending=False)
    by_task["Zeit"] = by_task["Minuten"].map(timelog.format_minutes)
    st.markdown("**Je Aufgabe**")
    st.dataframe(by_task[["Modul", "Art", "Was", "Zeit"]], hide_index=True, use_container_width=True)


def _entry_list(cfg: dict, rows: list[dict]) -> None:
    totals: dict[date, int] = {}
    for e in rows:
        totals[e["date"]] = totals.get(e["date"], 0) + int(e["minutes"])
    st.markdown("**Je Tag**")
    for day in sorted(totals, reverse=True):  # Tagessumme sichtbar, Einträge des Tages zum Aufklappen
        with st.expander(f"{WEEKDAYS[day.weekday()]}, {day:%d.%m.} · **{timelog.format_minutes(totals[day])}**",
                         icon=":material/timer:"):
            for e in (e for e in rows if e["date"] == day):
                _entry_row(cfg, e)


def _entry_row(cfg: dict, e: dict) -> None:
    start = datetime.fromisoformat(e["start"])
    c1, c2, c3 = st.columns([6, 1, 1], vertical_alignment="center")
    c1.markdown(f"**{_module_name(cfg, e.get('module_id'))}** · {e.get('title') or e.get('kind')}  \n"
                f"<span class='small-muted'>{WEEKDAYS[start.weekday()][:2]} {start:%d.%m.} · "
                f"{start:%H:%M} Uhr · {timelog.format_minutes(e['minutes'])}</span>",
                unsafe_allow_html=True)
    with c2.popover("", icon=":material/edit:", help="Dauer ändern"):
        minutes = st.number_input("Minuten", min_value=1, max_value=720, value=int(e["minutes"]),
                                  key=f"tmr_min_{e['id']}")
        st.button("Speichern", key=f"tmr_save_{e['id']}", type="primary", on_click=timelog.update_minutes,
                  args=(e["id"], minutes))
    c3.button("", key=f"tmr_del_{e['id']}", icon=":material/delete:", type="tertiary", help="Löschen",
              on_click=timelog.delete, args=(e["id"],))


def render(cfg: dict) -> None:
    st.title(":material/timer: Lernzeit")
    _running(cfg)
    with st.container(horizontal=True, gap="small"):
        _free_timer(cfg)
        _manual(cfg)
    pause_controls("time")

    period = st.segmented_control("Zeitraum", PERIODS, default=PERIODS[0], key="tmr_period",
                                  label_visibility="collapsed") or PERIODS[0]
    first, last = _range(cfg, period)
    rows = timelog.entries(first, last)
    total = sum(e["minutes"] for e in rows)
    days = len({e["date"] for e in rows})
    longest = max((e["minutes"] for e in rows), default=0)
    with st.container(key="kpis"):
        c1, c2, c3 = st.columns(3)
        c1.metric("Gesamt", timelog.format_minutes(total))
        c2.metric("Ø pro Lerntag", timelog.format_minutes(round(total / days)) if days else "–")
        c3.metric("Längste Einheit", timelog.format_minutes(longest) if longest else "–")
    if rows:
        _charts(cfg, rows, first, last)
        _entry_list(cfg, rows)
    else:
        st.caption("Noch keine Lernzeit in diesem Zeitraum.")
    _pause_list(timelog.pauses(first, last))


def _pause_list(rests: list[dict]) -> None:
    if not rests:
        return
    with st.expander(f"Pausen · {timelog.format_minutes(sum(p['minutes'] for p in rests))}", icon=":material/coffee:"):
        for p in rests:
            start = datetime.fromisoformat(p["start"])
            c1, c2 = st.columns([7, 1], vertical_alignment="center")
            c1.markdown(f"{WEEKDAYS[start.weekday()][:2]} {start:%d.%m.} · {start:%H:%M} Uhr · "
                        f"{timelog.format_minutes(p['minutes'])}")
            c2.button("", key=f"pause_del_{p['id']}", icon=":material/delete:", type="tertiary", help="Löschen",
                      on_click=timelog.delete_pause, args=(p["id"],))
