"""Seite „Klausurvorbereitung“ (Umbau 3, E9): Machbarkeit, je Modul Wissensstand und To-dos – ohne KI."""

from __future__ import annotations

from datetime import date

import streamlit as st

from utils import mtlabel
from utils import exam_prep, focus, mastery, points, timelog, topics
from utils.config import WEEKDAYS_SHORT
from utils.storage import get_exam_date, load_module, load_settings, save_module, save_settings, today
from views.common import done_button, kind_badge, micon, open_unit, timer_button


def _hours(minutes: int) -> str:
    return timelog.format_minutes(int(minutes))


def _durations(cfg: dict) -> None:
    settings = load_settings()
    with st.expander("Dauern", icon=":material/timer:"):
        with st.form("prep_durations", border=False):
            kinds = list(exam_prep.DURATION_LABELS)
            cols = st.columns(3)
            values = {}
            for i, kind in enumerate(kinds):
                est, src = exam_prep.estimate(kind, None)
                values[kind] = cols[i % 3].number_input(
                    exam_prep.DURATION_LABELS[kind], 15, 480, exam_prep.default_minutes(kind, settings), step=15,
                    help=f"Aus deinen Zeiten: {_hours(est)}" if src == "zeiten" else None)
            if st.form_submit_button("Speichern", type="primary"):
                settings["duration_defaults"] = {k: int(v) for k, v in values.items()}
                save_settings()
                st.rerun()


def _set_alt(module_id: str, n: int) -> None:
    data = load_module(module_id)
    data.setdefault("exam_prep", {})["altklausuren"] = n
    save_module(module_id)


def _knowledge(data: dict) -> None:
    if points.active(data):
        _knowledge_v2(data)
        return
    mts = [m for m in topics.minitopics(data) if focus.level(data, m) != "raus"]
    if not mts:
        return
    sure = [m for m in mts if mastery.points(data, m) >= mastery.POINTS_SURE]
    st.progress(len(sure) / len(mts), text=f"{len(sure)} von {len(mts)} Minithemen sicher")
    rest = sorted((m for m in mts if m not in sure),
                  key=lambda m: (-focus.WEIGHTS[focus.level(data, m)], mastery.points(data, m)))
    if rest:
        with st.expander(f"Noch nicht sicher ({len(rest)})"):
            for m in rest:
                st.markdown(f"**{mtlabel.label(data, m)}** · {mastery.points(data, m)}/3 Punkte · "
                            f"{focus.LEVELS[focus.level(data, m)]}")


def _knowledge_v2(data: dict) -> None:
    """Teil 2: Ziel der Priorität erreicht; „Streichen“ zählt nicht mit."""
    cfg = points.config()
    mts = [m for m in topics.minitopics(data) if points.priority(data, m) != "streichen"]
    if not mts:
        return
    pts = {m["id"]: points.points(data, m, cfg=cfg) for m in mts}
    sure = [m for m in mts if pts[m["id"]] >= points.target(data, m, cfg)]
    st.progress(len(sure) / len(mts), text=f"{len(sure)} von {len(mts)} Minithemen Ziel erreicht")
    if data.get("blocks"):
        from utils import analysis_import

        shares = analysis_import.block_shares(data)
        groups: dict[str, list[dict]] = {}
        for m in mts:
            groups.setdefault(analysis_import.block_of(data, m) or "ohne Block", []).append(m)
        lines = []
        for name, items in sorted(groups.items(), key=lambda kv: -shares.get(kv[0], 0)):
            ok = sum(1 for m in items if pts[m["id"]] >= points.target(data, m, cfg))
            lines.append(f"**{name}** · {ok} von {len(items)} Ziel erreicht")
        with st.expander("Je Themenblock"):
            st.markdown("  \n".join(lines))
    rest = sorted((m for m in mts if m not in sure), key=lambda m: -points.weight(data, m, cfg, pts[m["id"]]))
    if rest:
        with st.expander(f"Ziel noch nicht erreicht ({len(rest)})"):
            for m in rest:
                st.markdown(f"**{mtlabel.label(data, m)}** · {pts[m['id']]}/{points.target(data, m, cfg)} Punkte · "
                            f"{points.PRIO_LABELS[points.priority(data, m)]}")


def _todo_row(cfg: dict, it: dict, plan: dict, now: date) -> None:
    key = it["key"]
    safe = key.replace(":", "_")
    day = plan["days"].get(key)
    with st.container(key=f"tdrow_{it['module_id']}_prep_{safe}"):
        c1, c2, c3, c4 = st.columns([5, 2, 2, 1], vertical_alignment="center")
        done_button(c1, it["title"], it["done"], {"key": key, "module_id": it["module_id"]}, f"prep_{safe}")
        if it["done"]:
            c2.caption("erledigt")
        elif day:
            late = key in plan["late"]
            text = f"{WEEKDAYS_SHORT[day.weekday()]} {day:%d.%m.} · {_hours(it['minutes'])}"
            c2.markdown(text + (f" · fällig {it['deadline']:%d.%m.}" if late else ""))
        c3.markdown(kind_badge(it["kind"]))
        if it.get("unit_id"):
            c4.button("", key=f"prepopen_{safe}", icon=":material/open_in_new:", help="Blatt öffnen",
                      on_click=open_unit, args=(it["module_id"], it["unit_id"]))
        elif not it["done"]:
            timer_button(c4, {**it, "short": it["title"]}, f"prep_{safe}")


def _module_block(cfg: dict, module: dict, plan: dict, feas: dict, now: date) -> None:
    mid = module["id"]
    data = load_module(mid)
    exam = get_exam_date(mid)
    its = [it for it in plan["items"] if it["module_id"] == mid]
    info = feas["modules"].get(mid, {})
    with st.container(border=True, key=f"prepmod_{mid}"):
        head = f"### {micon(module)} {module['short']}"
        if exam:
            head += f" · Klausur {WEEKDAYS_SHORT[exam.weekday()]} {exam:%d.%m.}"
        st.markdown(head)
        parts = []
        if info.get("needed"):
            parts.append(f"offen {_hours(info['needed'])}")
        if info.get("finish"):
            parts.append(f"fertig bis {info['finish']:%d.%m.}")
        if info.get("late"):
            parts.append(f"passt nicht: {_hours(info['late'])}")
        if parts:
            st.markdown(" · ".join(parts))
        _knowledge(data)
        done = sum(1 for it in its if it["done"])
        st.markdown(f"**To-dos** · {done}/{len(its)} erledigt")
        for kind in exam_prep.KINDS:
            group = [it for it in its if it["kind"] == kind]
            if not group:
                continue
            open_first = sorted(group, key=lambda it: (it["done"], plan["days"].get(it["key"]) or date.max))
            if kind == "2. Durchgang" and len(group) > 4:
                with st.expander(f"2. Durchgang Übungsblätter · {sum(1 for it in group if it['done'])}/{len(group)}"):
                    for it in open_first:
                        _todo_row(cfg, it, plan, now)
            else:
                for it in open_first:
                    _todo_row(cfg, it, plan, now)
        n = exam_prep.alt_count(data)
        if n < exam_prep.ALT_MAX:
            st.button(f"Altklausuren auf {exam_prep.ALT_MAX} erweitern", key=f"altmore_{mid}", type="tertiary",
                      icon=":material/add:", on_click=_set_alt, args=(mid, exam_prep.ALT_MAX))
        else:
            st.button(f"Zurück auf {exam_prep.ALT_DEFAULT} Altklausuren", key=f"altless_{mid}", type="tertiary",
                      icon=":material/remove:", on_click=_set_alt, args=(mid, exam_prep.ALT_DEFAULT))


def render(cfg: dict) -> None:
    now = today()
    st.title(":material/event_note: Klausurvorbereitung")
    plan = exam_prep.schedule(cfg, now)
    feas = exam_prep.feasibility(cfg)
    with st.container(key="kpis_prep"):
        c1, c2, c3 = st.columns(3)
        c1.metric("Noch nötig", _hours(feas["needed"]))
        c2.metric("Freie Lernzeit bis zur letzten Klausur", _hours(feas["available"]))
        c3.metric("Passt nicht", _hours(feas["late"]) if feas["late"] else "–")
    if feas["source"].startswith("fehler"):
        st.warning("Kalender-Link lädt nicht – gerechnet wird mit dem Wochenmuster aus den Einstellungen.")
    if feas["late"]:
        late = [f"{next(m['short'] for m in cfg['modules'] if m['id'] == mid)} {_hours(v['late'])}"
                for mid, v in feas["modules"].items() if v["late"]]
        st.warning("Zu eng: " + ", ".join(late))
    _durations(cfg)
    for module in sorted(cfg["modules"], key=lambda m: get_exam_date(m["id"]) or date.max):
        _module_block(cfg, module, plan, feas, now)
