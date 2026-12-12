"""Seite „Notizen“: je Modul ein Textfeld (aus den früheren Modul-Notizen zusammengeführt, siehe migration)."""

from __future__ import annotations

import streamlit as st

from utils.storage import load_module, now_iso, save_module
from views.common import micon, page_title


def notes_of(data: dict) -> dict:
    notes = data.setdefault("notes_merged", {})
    notes.setdefault("text", "")
    return notes


def render(cfg: dict) -> None:
    page_title("Notizen", "sticky_note_2")
    for module in cfg["modules"]:
        module_id = module["id"]
        data = load_module(module_id)
        notes = notes_of(data)
        with st.container(border=True, key=f"notes_{module_id}"):
            st.markdown(f"#### {micon(module)} {module['name']}")
            with st.form(f"notes_form_{module_id}", border=False):
                text = st.text_area("Notizen", notes["text"], height=220, label_visibility="collapsed")
                if st.form_submit_button("Speichern", type="primary"):
                    notes.update({"text": text, "updated_at": now_iso()})
                    save_module(module_id)
                    st.toast(f"Notizen {module['short']} gespeichert.")
            if notes["text"].strip():
                with st.expander("Vorschau (mit Formeln)"):
                    st.markdown(notes["text"])
