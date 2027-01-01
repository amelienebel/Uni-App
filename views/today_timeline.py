"""Heute: Tagesplan als Zeitleiste (Teil 2, Nachtrag) – nebeneinander, am Handy untereinander, Antippen öffnet die
Aufgabe. Ohne KI."""

from __future__ import annotations

from datetime import datetime

import streamlit as st

from utils import timelog
from views.common import is_mobile, md_escape, plan_action

PX_PER_MIN = 2.4
TYPE_LABEL = {"lecture": "Vorlesung", "event": "Termin", "exam": "Klausur", "quiz": "Quiz", "pause": "Pause"}

CSS = """
.st-key-tlrow {flex-wrap: nowrap !important; overflow-x: auto; align-items: stretch; gap: 3px !important;
  padding: 4px 0 10px 0;}
[class*='st-key-tlseg_'] {flex: 0 0 auto; border-radius: 8px; padding: 6px 8px; background: rgba(128,128,128,0.08);
  border-top: 5px solid rgba(128,128,128,0.6); min-height: 96px; overflow: hidden;}
[class*='st-key-tlseg_'] button {padding: 0; min-height: 0; width: 100%; height: 100%; align-items: flex-start;
  justify-content: flex-start; text-align: left;}
[class*='st-key-tlseg_'] button div {justify-content: flex-start; text-align: left;}
[class*='st-key-tlseg_'] p {font-size: 0.82rem; line-height: 1.3; margin: 0; white-space: normal;
  overflow-wrap: anywhere;}
[class*='st-key-tlseg_'] button strong {text-decoration: underline; text-decoration-color: rgba(128,128,128,0.5);
  text-underline-offset: 3px;}
[class*='st-key-tlseg_'] [data-testid='stMarkdownContainer'] {margin-bottom: 0;}
[class*='st-key-tlseg_pause_'] {background: rgba(128,128,128,0.18); opacity: 0.75;}
[class*='st-key-tlseg_fixed_'] {background: rgba(128,128,128,0.14);}
[class*='st-key-tlseg_now_'] {outline: 2px solid rgba(128,128,128,0.6); outline-offset: -2px;}
[class*='st-key-tlseg_run_'] {outline: 3px solid #2E9D5B; outline-offset: -3px; opacity: 1;}
.st-key-tllist {gap: 4px !important;}
.st-key-tllist [class*='st-key-tlseg_'] {min-height: 0; border-top: none; border-left: 5px solid rgba(128,128,128,0.6);}
@media (max-width: 640px) {
  .st-key-tlrow {flex-direction: column;}
  .st-key-tlrow [class*='st-key-tlseg_'] {width: 100% !important; min-height: 0;}
}
"""


def _seg(cfg: dict, e: dict, i: int, now: datetime, running_key: str | None, width) -> str:
    """Ein Abschnitt als Knopf (bzw. Text, wenn es nichts zu öffnen gibt). Rückgabe: CSS für die Modulfarbe."""
    m = {x["id"]: x for x in cfg["modules"]}.get(e.get("module_id"))
    runs = e.get("running") or bool(running_key and e.get("key") == running_key)
    state = "run" if runs else "pause" if e["type"] == "pause" else "now" if e["start"] <= now < e["end"] \
        else "fixed" if e["type"] in ("lecture", "event", "exam") else "task"
    name = (f"{m['short']} · " if m else "") + (e.get("title") or TYPE_LABEL.get(e["type"], ""))
    if e.get("part"):
        name += f" ({e['part']})"
    sub = []
    t = e.get("todo")
    if t and t.get("due") and e.get("late"):
        sub.append(f"fällig {t['due']:%d.%m.}")
    if runs:
        sub.append("läuft")
    elif e["type"] not in ("block", "pause", "quiz"):
        sub.append(TYPE_LABEL.get(e["type"], ""))
    minutes = int((e["end"] - e["start"]).total_seconds() // 60)
    text = f"{e['start']:%H:%M}–{e['end']:%H:%M} · {timelog.format_minutes(minutes)}  \n**{md_escape(name)}**" \
        + (f"  \n{' · '.join(sub)}" if sub else "")
    key = f"tlseg_{state}_{i}"
    with st.container(key=key, width=width):
        action = plan_action(e)
        if action:
            st.button(text, key=f"tlopen_{i}", type="tertiary", width="stretch", on_click=action[0], args=action[1])
        else:
            st.markdown(text)
    return f".st-key-{key} {{border-color: {m['color']} !important;}}" if m else ""


def render(cfg: dict, plan: dict) -> None:
    now = timelog.now()
    entries = sorted(plan["days"].get(now.date(), []), key=lambda e: e["start"])
    running = timelog.running()
    running_key = running.get("key") if running else None
    st.subheader(":material/view_timeline: Tagesplan")
    if not entries:
        st.caption("Heute ist nichts eingeplant.")
        return
    mobile = is_mobile()
    with st.container(key="tllist") if mobile else st.container(key="tlrow", horizontal=True):
        rules = []
        for i, e in enumerate(entries):
            minutes = max(1, int((e["end"] - e["start"]).total_seconds() // 60))
            rules.append(_seg(cfg, e, i, now, running_key,
                              "stretch" if mobile else int(max(minutes * PX_PER_MIN, 104))))
    st.markdown(f"<style>{CSS}{' '.join(rules)}</style>", unsafe_allow_html=True)
