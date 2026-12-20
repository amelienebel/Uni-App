"""Heute: Tagesplan als Zeitleiste (Teil 2, Nachtrag) – nebeneinander, am Handy untereinander. Ohne KI."""

from __future__ import annotations

from datetime import datetime
from html import escape

import streamlit as st

from utils import timelog
from views.common import is_mobile

PX_PER_MIN = 2.4
TYPE_LABEL = {"lecture": "Vorlesung", "event": "Termin", "exam": "Klausur", "quiz": "Quiz", "pause": "Pause"}

CSS = """<style>
.tl-wrap {overflow-x: auto; padding: 4px 0 10px 0;}
.tl {display: flex; align-items: stretch; gap: 3px; min-height: 96px;}
.tl-seg {flex: 0 0 auto; border-radius: 8px; padding: 6px 8px; background: rgba(128,128,128,0.08);
  border-top: 5px solid var(--c); overflow: hidden; box-sizing: border-box; position: relative;}
.tl-seg .t {font-size: 0.75rem; opacity: 0.7; white-space: nowrap;}
.tl-seg .n {font-size: 0.85rem; font-weight: 600; line-height: 1.25; margin-top: 2px;}
.tl-seg .s {font-size: 0.72rem; opacity: 0.7; margin-top: 2px;}
.tl-gap {flex: 0 0 auto; border-left: 1px dashed rgba(128,128,128,0.35);}
.tl-pause {background: rgba(128,128,128,0.18); opacity: 0.7; border-top-color: rgba(128,128,128,0.5);}
.tl-fixed {background: rgba(128,128,128,0.14);}
.tl-now {box-shadow: 0 0 0 2px var(--c) inset;}
.tl-run {box-shadow: 0 0 0 3px var(--c) inset; background: rgba(128,128,128,0.16);}
.tl-list .tl-seg {width: 100% !important; margin-bottom: 4px; border-top: none; border-left: 5px solid var(--c);}
@media (max-width: 640px) {
  .tl {flex-direction: column; min-height: 0;}
  .tl-gap {display: none;}
  .tl-seg {width: 100% !important; border-top: none; border-left: 5px solid var(--c);}
}
</style>"""


def _seg(cfg: dict, e: dict, now: datetime, running_key: str | None, width: str) -> str:
    mods = {m["id"]: m for m in cfg["modules"]}
    m = mods.get(e.get("module_id"))
    color = m["color"] if m else "rgba(128,128,128,0.6)"
    cls = ["tl-seg"]
    if e["type"] == "pause":
        cls.append("tl-pause")
    elif e["type"] in ("lecture", "event", "exam"):
        cls.append("tl-fixed")
    if running_key and e.get("key") == running_key:
        cls.append("tl-run")
    elif e["start"] <= now < e["end"]:
        cls.append("tl-now")
    name = e.get("title") or TYPE_LABEL.get(e["type"], "")
    if e.get("part"):
        name += f" ({e['part']})"
    head = f"{m['short']} · " if m else ""
    sub = ""
    t = e.get("todo")
    if t and t.get("due") and e.get("late"):
        sub = f"fällig {t['due']:%d.%m.}"
    if running_key and e.get("key") == running_key:
        sub = (sub + " · " if sub else "") + "läuft"
    elif e["type"] not in ("block", "pause", "quiz"):
        sub = TYPE_LABEL.get(e["type"], "")
    minutes = int((e["end"] - e["start"]).total_seconds() // 60)
    return (f"<div class='{' '.join(cls)}' style='--c:{color};{width}'>"
            f"<div class='t'>{e['start']:%H:%M}–{e['end']:%H:%M} · {timelog.format_minutes(minutes)}</div>"
            f"<div class='n'>{escape(head + name)}</div>" + (f"<div class='s'>{escape(sub)}</div>" if sub else "")
            + "</div>")


def render(cfg: dict, plan: dict) -> None:
    now = timelog.now()
    entries = sorted(plan["days"].get(now.date(), []), key=lambda e: e["start"])
    running = timelog.running()
    running_key = running.get("key") if running else None
    st.subheader(":material/view_timeline: Tagesplan")
    if not entries:
        st.caption("Heute ist nichts eingeplant.")
        return
    if is_mobile():
        html = "".join(_seg(cfg, e, now, running_key, "") for e in entries)
        st.markdown(CSS + f"<div class='tl-list'>{html}</div>", unsafe_allow_html=True)
        return
    parts, prev = [], None
    for e in entries:
        if prev is not None and e["start"] > prev:
            gap = int((e["start"] - prev).total_seconds() // 60)
            parts.append(f"<div class='tl-gap' style='width:{min(gap, 60) * PX_PER_MIN / 2:.0f}px'></div>")
        minutes = max(1, int((e["end"] - e["start"]).total_seconds() // 60))
        parts.append(_seg(cfg, e, now, running_key, f"width:{max(minutes * PX_PER_MIN, 70):.0f}px"))
        prev = max(prev, e["end"]) if prev else e["end"]
    st.markdown(CSS + "<div class='tl-wrap'><div class='tl'>" + "".join(parts) + "</div></div>",
                unsafe_allow_html=True)
