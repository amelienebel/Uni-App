"""Reiter „Priorität“ → „CSV importieren“: Klausuranalyse ohne KI, mit Vorschau vor dem Speichern."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from utils import csv_import, mtlabel, points, sheet_numbers, task_names
from utils.storage import load_module

STATUS = {"new": "neu", "changed": "geändert", "same": "unverändert", "missing": "nicht zuzuordnen",
          "name": "Name weicht ab"}


def _table(rows: list[dict], height: int | None = None) -> None:
    kw = {"height": height} if height else {}
    if rows and "Aufgabe" in rows[0]:
        kw["column_config"] = {"Aufgabe": st.column_config.TextColumn(width=140)}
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
    _wrong_names(cfg, module_id)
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
    _missing_sheets(cfg, module_id, data, pv)
    ok = _tasks(pv)
    _stale(module_id, pv)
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


def _wrong_names(cfg: dict, module_id: str) -> None:
    """Falsch gelesene Aufgaben in schon eingefügten Rückmeldungen: Liste, Korrektur erst auf Klick."""
    if n := st.session_state.pop(f"names_msg_{module_id}", None):
        st.success(f"{n} Aufgaben korrigiert.")
    data = load_module(module_id)
    rows = task_names.wrong(cfg, module_id, data)
    if not rows:
        return
    with st.expander(f"Falsch gelesene Aufgaben in Rückmeldungen ({len(rows)})", expanded=True,
                     icon=":material/rule:"):

        def shown(r: dict, key: str) -> str:
            name = task_names.label(data, r["ex"], key)
            return key if name == key or name.startswith("Blatt") else f"{key} (= {name})"

        _table([{"Bisher": shown(r, r["old"]), "Richtig": task_names.label(data, r["ex"], r["new"]),
                 "Zeile": r["line"], "Durchgang": r["rnd"], "Übung": r["ex"]["title"]} for r in rows])
        if st.button(f"Korrigieren ({len(rows)})", key=f"names_fix_{module_id}", icon=":material/check:"):
            st.session_state[f"names_msg_{module_id}"] = task_names.fix(cfg, module_id)
            st.rerun()


def _missing_sheets(cfg: dict, module_id: str, data: dict, pv: dict) -> None:
    """Blätter ohne Übung von Hand zuordnen → Blattnummer an der Übung."""
    if n := st.session_state.pop(f"sheets_msg_{module_id}", None):
        st.success(f"{n} Blattnummern gespeichert.")
    sheets = list(dict.fromkeys(p["blatt"] for p in pv["parts"] if not p["units"]))
    if not sheets:
        return
    exs = {ex["id"]: sheet_numbers.label(ex) for ex in sheet_numbers.exercises(cfg, module_id, data)}
    with st.container(border=True):
        st.markdown(f"**Blätter ohne Übung ({len(sheets)})**")
        wanted: list[tuple[str, str]] = []
        for nr in sheets:
            c1, c2 = st.columns([1, 4], vertical_alignment="center")
            c1.markdown(f"Blatt {nr}")
            uid = c2.selectbox(f"Übung zu Blatt {nr}", ["", *exs], key=f"sheet_for_{module_id}_{nr}",
                               format_func=lambda u: exs.get(u, "Nicht zuordnen"), label_visibility="collapsed")
            if uid:
                wanted.append((uid, nr))
        taken = {ex["id"]: sheet_numbers.current(ex) for ex in sheet_numbers.exercises(cfg, module_id, data)}
        err = None
        if len({u for u, _ in wanted}) < len(wanted):
            err = "Eine Übung ist für zwei Blätter ausgewählt."
        elif full := [u for u, _ in wanted if taken[u]]:
            err = f"„{exs[full[0]]}“ – bitte eine andere Übung wählen."
        elif wanted:
            err = sheet_numbers.problem(cfg, module_id, data, dict(wanted))
        if err:
            st.error(err)
        if st.button("Zuordnung speichern", key=f"sheets_go_{module_id}", icon=":material/save:",
                     disabled=not wanted or bool(err)):
            st.session_state[f"sheets_msg_{module_id}"] = sheet_numbers.save(cfg, module_id, dict(wanted))
            st.rerun()


def _stale(module_id: str, pv: dict) -> None:
    """Gespeicherte Aufgaben, die nicht in der Datei stehen: bleiben, bis sie hier ausgewählt werden."""
    if n := st.session_state.pop(f"stale_msg_{module_id}", None):
        st.success(f"{n} alte Aufgaben gelöscht.")
    if not pv["stale"]:
        return
    items = {csv_import.task_key(t): t for t in pv["stale"]}
    with st.expander(f"Schon gespeichert, aber nicht in der Datei ({len(items)})", expanded=True):
        _table([{"Aufgabe": task_names.label_task(t), "Empfehlung": t.get("empfehlung", ""),
                 "Grund": t.get("grund", ""), "Minithemen": t.get("mts", "")} for t in items.values()])
        chosen = st.multiselect("Löschen", list(items), key=f"stale_{module_id}",
                                format_func=lambda k: task_names.label_task(items[k]))
        if st.button(f"Ausgewählte löschen ({len(chosen)})", key=f"stale_go_{module_id}", icon=":material/delete:",
                     disabled=not chosen):
            st.session_state[f"stale_msg_{module_id}"] = csv_import.remove_tasks(module_id, set(chosen))
            st.rerun()


def _tasks(pv: dict) -> bool:
    """Zuordnung Aufgabe → Teil des Blatts. False = eine Aufgabe käme mehrfach vor (dann nicht speichern)."""
    if not pv["tasks"]:
        return True
    info = {t["key"]: t for t in pv["tasks"]}
    names = {k: task_names.label_task(t["new"]) for k, t in info.items()}
    double = [p for p in pv["parts"] if len(p["units"]) > 1]
    none = [p for p in pv["parts"] if not p["units"]]
    once = len(pv["parts"]) - len(double) - len(none)
    with st.expander(f"Aufgaben und Blätter · {once} von {len(pv['parts'])} genau einmal zugeordnet", expanded=True):
        _table([{"Aufgabe": names[(p["blatt"], p["aufgabe"])],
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
        st.warning("MT-Nummern nicht lesbar: " + "; ".join(names[t["key"]] for t in unread))
    if double:
        st.error("Mehrfach zugeordnet: " + "; ".join(names[(p["blatt"], p["aufgabe"])] for p in double))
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
