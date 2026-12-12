"""Einstellungen → „Fragen prüfen“: auffällige Antwortoptionen finden, Vorschläge ansehen, übernehmen."""

from __future__ import annotations

import streamlit as st

from utils import ai
from utils import question_review as qr
from utils.config import module_label
from utils.storage import load_module


def _options(q_opts: list[str], right: set[int]) -> None:
    for i, o in enumerate(q_opts):
        icon = ":material/check_circle:" if i in right else ":material/radio_button_unchecked:"
        st.markdown(f"{icon} {o}")


def render(cfg: dict) -> None:
    modules = cfg["modules"]
    mid = st.selectbox("Modul", [m["id"] for m in modules], key="qr_module",
                       format_func=lambda i: module_label(cfg, i))
    data = load_module(mid)
    by_id = {q["id"]: q for q in data.get("questions", [])}
    proposals = {qid: r for qid, r in qr.pending(data).items() if qid in by_id}
    flagged = [q for q in qr.flagged(data) if q["id"] not in proposals]
    total = sum(1 for q in data.get("questions", []) if q.get("type") in ("sc", "mc") and not q.get("retired"))
    c1, c2, c3 = st.columns(3)
    c1.metric("Auswahlfragen", total)
    c2.metric("Auffällig", len(flagged) + len(proposals))
    c3.metric("Vorschläge offen", len(proposals))

    if flagged:
        if st.button(f"Vorschläge erstellen ({len(flagged)} Fragen)", key=f"qr_make_{mid}", type="primary",
                     icon=":material/auto_awesome:", disabled=not ai.is_available()):
            bar = st.progress(0.0)
            try:
                qr.propose(mid, [q["id"] for q in flagged], progress=bar.progress)
            except ai.AIError as exc:
                st.error(str(exc))
            else:
                st.rerun()
        with st.expander(f"Auffällige Fragen ({len(flagged)})"):
            for q in flagged:
                st.markdown(f"**{q['question']}**")
                st.caption(" · ".join(qr.issues(q)))
                _options(q["options"], set(q.get("correct_indices") or []))
                st.divider()

    if not proposals:
        return
    if st.button(f"Alle übernehmen ({len(proposals)})", key=f"qr_all_{mid}", icon=":material/done_all:"):
        for qid in proposals:
            qr.accept(mid, qid)
        st.rerun()
    for qid, r in proposals.items():
        q = by_id[qid]
        right = set(q.get("correct_indices") or [])
        with st.container(border=True, key=f"qr_item_{qid}"):
            st.markdown(f"**{q['question']}**")
            st.caption(" · ".join(qr.issues(q)))
            old, new = st.columns(2)
            with old:
                st.markdown("**Bisher**")
                _options(q["options"], right)
            with new:
                st.markdown("**Vorschlag**")
                _options(r["options"], right)
                if r.get("remaining"):
                    st.caption(" · ".join(r["remaining"]))
            b1, b2, _ = st.columns([1, 1, 2])
            if b1.button("Übernehmen", key=f"qr_ok_{qid}", type="primary", icon=":material/check:"):
                qr.accept(mid, qid)
                st.rerun()
            if b2.button("Verwerfen", key=f"qr_no_{qid}", icon=":material/close:"):
                qr.discard(mid, qid)
                st.rerun()
