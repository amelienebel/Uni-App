"""Reiter „Priorität“ → „CSV importieren“: Klausuranalyse ohne KI, mit Vorschau vor dem Speichern."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from utils import csv_import, mtlabel, points
from utils.storage import load_module

STATUS = {"new": "neu", "changed": "geändert", "same": "unverändert", "missing": "nicht zuzuordnen",
          "name": "Name weicht ab"}


def _table(rows: list[dict], height: int | None = None) -> None:
    kw = {"height": height} if height else {}
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", **kw)


def _prio(p: str | None) -> str:
    return points.PRIO_LABELS.get(p, "–")


def _numbers(s: dict) -> None:
    f, e, r, p = s["file"], s["effective"], s["reco"], s["planned"]
    rows = [{"": "Minithemen laut Datei", "Gesamt": s["mts"], **{_prio(k): v for k, v in f.items()}},
            {"": "Minithemen, wie sie gelten", "Gesamt": s["mts"], **{_prio(k): v for k, v in e.items()}}]
    _table(rows)
    st.markdown(f"**Übungsaufgaben:** {s['tasks']} · " + " · ".join(f"{k} {v}" for k, v in r.items())
                + f"  \n**Im Plan für den 2. Durchgang:** {p['wiederholen'] + p['optional']} "
                  f"(wiederholen {p['wiederholen']} · optional {p['optional']})")


def render(cfg: dict, module_id: str) -> None:
    ver = st.session_state.get(f"csv_ver_{module_id}", 0)
    done = st.session_state.pop(f"csv_msg_{module_id}", None)
    with st.expander("CSV importieren", icon=":material/table_view:", expanded=bool(done)):
        if done:
            st.success(done)
        ups = st.file_uploader("Minithemen und Übungsaufgaben (CSV)", type=["csv"], accept_multiple_files=True,
                               key=f"csv_up_{module_id}_{ver}")
        word = st.file_uploader("Analyse als Dokument ablegen (Word)", type=["docx"],
                                key=f"csv_word_{module_id}_{ver}")
        if word and st.button("Word-Datei unter „Dateien“ speichern", key=f"csv_word_go_{module_id}",
                              icon=":material/save:"):
            st.success(f"{word.name}: {csv_import.save_docx(module_id, word.name, word.getvalue())}")
        data = load_module(module_id)
        rows: dict[str, list[dict]] = {}
        for up in ups or []:
            try:
                kind, items = csv_import.read(up.getvalue())
            except csv_import.CsvError as exc:
                st.error(f"{up.name}: {exc}")
                return
            if kind in rows:
                st.error("Zwei Dateien der gleichen Art – bitte nur eine je Art hochladen.")
                return
            rows[kind] = items
        if rows:
            _preview(cfg, module_id, data, rows)
        elif any(t.get("source") == "csv" for t in data.get("analysis_tasks") or []) or done:
            _numbers(csv_import.summary(cfg, module_id, data))


def _preview(cfg: dict, module_id: str, data: dict, rows: dict[str, list[dict]]) -> None:
    acc_key = f"csv_accept_{module_id}"
    accept = set(st.session_state.get(acc_key, []))
    pv = csv_import.preview(cfg, module_id, data, rows.get("mts"), rows.get("tasks"), accept)
    st.markdown("#### Vorschau")
    count = lambda items, s: sum(x["status"] == s for x in items)  # noqa: E731
    own = [m for m in pv["mts"] if m["own"] and m["mt_id"]]
    _table([{"": label, "Gesamt": len(items), **{STATUS[s]: count(items, s) for s in STATUS}}
            for label, items in (("Minithemen", pv["mts"]), ("Übungsaufgaben", pv["tasks"])) if items])

    by_name = [m for m in pv["mts"] if m["differs"]]
    if by_name:
        with st.expander(f"Name weicht ab ({len(by_name)})", expanded=True):
            labels = {m["key"]: f"{m['key']} · Datei: {m['name']} · App: {m['title']}" for m in by_name}
            _table([{"MT": m["key"], "Datei": m["name"], "App": m["title"], "Priorität": _prio(m["new"]["analysis"])}
                    for m in by_name])
            st.multiselect("Trotzdem übernehmen", list(labels), format_func=labels.get, key=acc_key)
    missing = [m for m in pv["mts"] if m["status"] == "missing"]
    if missing or pv["bad"]:
        with st.expander(f"Nicht zuzuordnen ({len(missing) + len(pv['bad'])})", expanded=True):
            _table([{"Zeile": f"{m['key']} · {m['name']}", "Grund": "Nummer gibt es in der App nicht"}
                    for m in missing] + [{"Zeile": b["zeile"], "Grund": b["grund"]} for b in pv["bad"]])
    if own:
        with st.expander(f"Von Hand geänderte Prioritäten, bleiben ({len(own)})", expanded=True):
            _table([{"MT": m["key"], "Minithema": m["title"], "Deine Priorität": _prio(m["own"]),
                     "Datei": _prio(m["new"]["analysis"])} for m in own])
    for status in ("new", "changed"):
        items = [m for m in pv["mts"] if m["status"] == status]
        if items:
            with st.expander(f"Minithemen {STATUS[status]} ({len(items)})"):
                _table([{"MT": m["key"], "Minithema": m["title"], "Bisher": _prio(m["old"]["analysis"]),
                         "Priorität": _prio(m["new"]["analysis"]), "Themenblock": m["new"]["block"],
                         "Teilthema": m["new"]["teilthema"], "Beleg": m["new"]["beleg"]} for m in items], 380)
    ok = _tasks(pv)
    if pv["mts"]:
        _points(data, pv)
    st.markdown("**Stand nach dem Speichern**")
    _numbers(csv_import.summary(cfg, module_id, csv_import.after(data, pv)))
    n = csv_import.changes(pv)
    if not n:
        st.success("Alles schon auf diesem Stand – es gibt nichts zu speichern.")
    elif st.button(f"Speichern ({n} Einträge)", key=f"csv_go_{module_id}", type="primary", width="stretch",
                   icon=":material/save:", disabled=not ok):
        n = csv_import.apply(module_id, pv)
        st.session_state[f"csv_msg_{module_id}"] = f"Gespeichert: {n} Einträge neu oder geändert."
        st.session_state[f"csv_ver_{module_id}"] = st.session_state.get(f"csv_ver_{module_id}", 0) + 1
        st.session_state[f"prio_ver_{module_id}"] = st.session_state.get(f"prio_ver_{module_id}", 0) + 1
        st.session_state.pop(acc_key, None)
        st.rerun()


def _tasks(pv: dict) -> bool:
    """Zuordnung Aufgabe → Teil des Blatts. False = eine Aufgabe käme mehrfach vor (dann nicht speichern)."""
    if not pv["tasks"]:
        return True
    info = {t["key"]: t for t in pv["tasks"]}
    double = [p for p in pv["parts"] if len(p["units"]) > 1]
    none = [p for p in pv["parts"] if not p["units"]]
    once = len(pv["parts"]) - len(double) - len(none)
    with st.expander(f"Aufgaben und Blätter · {once} von {len(pv['parts'])} genau einmal zugeordnet", expanded=True):
        _table([{"Aufgabe": f"{p['blatt']}.{p['aufgabe'].removeprefix('A')}",
                 "Gehört zu": " + ".join(p["units"]) or "Blatt nicht in der App",
                 "Zusatzaufgabe": "ja" if p["outside"] else "",
                 "Empfehlung": info[(p["blatt"], p["aufgabe"])]["new"]["empfehlung"],
                 "Klausurnähe": info[(p["blatt"], p["aufgabe"])]["new"]["naehe"],
                 "Status": STATUS[info[(p["blatt"], p["aufgabe"])]["status"]],
                 "Minithemen": info[(p["blatt"], p["aufgabe"])]["new"]["mts"],
                 "Nicht in der App": ", ".join(info[(p["blatt"], p["aufgabe"])]["missing_refs"])}
                for p in pv["parts"]], 380)
    unread = [t for t in pv["tasks"] if t["no_refs"]]
    if unread:
        st.warning("MT-Nummern nicht lesbar: " + ", ".join(f"{b}.{a.removeprefix('A')}" for b, a in
                                                           (t["key"] for t in unread)))
    if double:
        st.error("Mehrfach zugeordnet: " + ", ".join(f"{p['blatt']}.{p['aufgabe'].removeprefix('A')}" for p in double))
    return not double


def _points(data: dict, pv: dict) -> None:
    diff = csv_import.points_diff(data, pv)
    if diff is None:
        st.warning("Dieses Modul nutzt noch das alte Punktesystem. Die Prioritäten wirken erst nach der Umstellung "
                   "(Einstellungen → Umstellung Punkte).")
        return
    st.markdown(f"**Punkte:** {diff['up']} steigen · {diff['down']} sinken · {diff['same']} bleiben gleich")
    if diff["top"]:
        with st.expander(f"Größte Änderungen ({len(diff['top'])})", expanded=True):
            _table([{"Minithema": mtlabel.label(data, r["mt"]), "Bisher": r["old"], "Neu": r["new"],
                     "Änderung": f"{r['diff']:+d}", "Priorität": f"{_prio(r['old_prio'])} → {_prio(r['new_prio'])}"}
                    for r in diff["top"]])
