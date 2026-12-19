"""Einstellungen → „Umstellung Punkte“ (Teil 2): Vorher/Nachher je Modul, Umstellen, Rückgängig, Ziele/Faktoren."""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

from utils import migration, points
from utils.storage import load_module, load_settings, save_settings


def _config_form() -> None:
    settings = load_settings()
    cfg = points.config(settings)
    with st.expander("Ziele und Faktoren"):
        with st.form("points_cfg"):
            cols = st.columns(4)
            targets, factors, decay = {}, {}, {}
            for col, p in zip(cols, points.PRIOS):
                col.markdown(f"**{points.PRIO_LABELS[p]}**")
                targets[p] = col.number_input("Ziel", 0, points.MAX, int(cfg["targets"][p]), key=f"pt_t_{p}")
                factors[p] = col.number_input("Faktor", 0.0, 10.0, float(cfg["factors"][p]), 0.5, key=f"pt_f_{p}")
                decay[p] = col.number_input("Verfall nach Tagen", 1, 90, int(cfg["decay"][p]), key=f"pt_d_{p}")
            gap = st.number_input("Mindestlücke bei erreichtem Ziel", 0.0, 5.0, float(cfg["min_gap"]), 0.5)
            if st.form_submit_button("Speichern", type="primary"):
                settings["points"] = {"targets": targets, "factors": factors, "min_gap": gap,
                                      "decay": {k: int(v) for k, v in decay.items()}}
                save_settings(settings)
                st.rerun()


def _overdue(datas: dict, modules: list[dict]) -> None:
    """Wie viele Minithemen gerade über der Verfallsfrist liegen (je Priorität), um die Fristen zu prüfen."""
    cfg = points.config()
    rows = []
    for m in modules:
        data = datas[m["id"]]
        if not points.active(data):
            continue
        summary = points.overdue_summary(data, cfg=cfg)
        rows.append({"Modul": m["short"], **{f"{points.PRIO_LABELS[p]} ({summary[p]['frist']} T.)":
                                             f"{summary[p]['overdue']} / {summary[p]['total']}"
                                             + (f" · {summary[p]['lost']} Verfall" if summary[p]["lost"] else "")
                                             for p in points.PRIOS}})
    if rows:
        st.markdown("**Überfällig (Frist ohne Frage verstrichen)**")
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def _module_preview(module: dict, data: dict) -> None:
    pv = points.preview(data)
    if not pv["count"]:
        st.caption("Noch keine Minithemen.")
        return
    c = st.columns(4)
    c[0].metric("Minithemen", pv["count"])
    c[1].metric("Sicher bisher / Ziel erreicht neu", f"{pv['old_sure']} / {pv['new_sure']}")
    c[2].metric("Ø Punkte bisher (0–3)", pv["old_avg"])
    c[3].metric("Ø Punkte neu (0–12)", pv["new_avg"])
    st.caption("Verteilung neu: " + " · ".join(f"{k}: {v}" for k, v in pv["bands"].items()))
    with st.expander("Je Minithema"):
        df = pd.DataFrame([{"Minithema": r["mt"]["title"], "Prio": points.PRIO_LABELS[r["prio"]],
                            "Bisher": f"{r['old']}/3", "Neu": f"{r['new']}/{r['target']}",
                            "Herkunft": " · ".join(f"{e['text']} {e['delta']:+d}" for e in r["log"]) or "–"}
                           for r in pv["rows"]])
        st.dataframe(df, hide_index=True, width="stretch")


def render(cfg: dict) -> None:
    if msg := st.session_state.pop("pts_msg", None):
        getattr(st, msg[0])(msg[1])
    modules = cfg["modules"]
    datas = {m["id"]: load_module(m["id"]) for m in modules}
    on = [m["id"] for m in modules if points.active(datas[m["id"]])]
    _config_form()
    if not on:
        if st.button("Umstellen", type="primary", icon=":material/swap_horiz:", key="pts_on"):
            backup = migration.make_backup(f"vor-punkte_{datetime.now():%Y-%m-%d_%H%M%S}",
                                           reason="Backup vor der Umstellung auf das neue Punktesystem (Teil 2)")
            try:
                n = points.switch_on([m["id"] for m in modules], backup)
                st.session_state["pts_msg"] = ("success", f"Umgestellt ({n} Module). Backup: {backup}")
            except RuntimeError as exc:
                st.session_state["pts_msg"] = ("error", str(exc))
            st.rerun()
    else:
        info = datas[on[0]].get("points_v2") or {}
        st.success(f"Neues Punktesystem aktiv seit {info.get('since', '')} · Backup: {info.get('backup', '–')}")
        c1, c2 = st.columns(2)
        if c1.button("Rückgängig (Antworten bleiben)", icon=":material/undo:", key="pts_off", width="stretch"):
            points.switch_off(on)
            st.session_state["pts_msg"] = ("success", "Altes Punktesystem wieder aktiv.")
            st.rerun()
        with c2.popover("Backup wiederherstellen", icon=":material/restore:", width="stretch"):
            st.warning("Alle Lerndaten der Module werden auf den Stand vor der Umstellung gesetzt. Antworten seit "
                       "der Umstellung fehlen danach (sie landen vorher in einem eigenen Backup).")
            if st.button("Ja, Backup wiederherstellen", type="primary", key="pts_restore"):
                n = points.restore_backup(info.get("backup", ""))
                st.session_state["pts_msg"] = (("success", f"{n} Moduldateien wiederhergestellt.") if n else
                                               ("error", "Backup nicht gefunden."))
                st.rerun()
        _overdue(datas, modules)
    for module in modules:
        with st.expander(module["name"], expanded=False):
            _module_preview(module, datas[module["id"]])
