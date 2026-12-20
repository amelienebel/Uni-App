"""Feste MT-Bezeichnung „V2 MT 45“ überall (Teil 2, Nachtrag) – nie die Listenposition. Ohne KI."""

from __future__ import annotations

from utils import topics

_cache: dict = {}


def lec_numbers(data: dict) -> dict[str, int]:
    """Vorlesungs-ID → Nummer der Vorlesung im Modul (wie in der Analyse: V1, V2 …)."""
    from utils import storage, units
    from utils.config import get_module, load_config

    mid = data.get("module_id")
    key = (mid, id(data), storage.WRITES[0])
    if _cache.get("key") != key:
        try:
            cfg = load_config()
            lecs = units.all_units(cfg, get_module(cfg, mid), data)[0]
            nums = {lec["id"]: lec["nr"] for lec in lecs}
        except (KeyError, TypeError):
            nums = {}
        _cache.update(key=key, nums=nums)
    return _cache["nums"]


def ref(data: dict, mt: dict) -> str:
    """„V2 MT 45“ (feste Nummer)."""
    lec = mt.get("lecture_id") or topics_lecture(data, mt["id"])
    nr = lec_numbers(data).get(lec, "?")
    return f"V{nr} MT {topics.mt_nr(mt)}"


def label(data: dict, mt: dict) -> str:
    """„V2 MT 45 Name“."""
    return f"{ref(data, mt)} {mt.get('title', '')}".strip()


def topics_lecture(data: dict, mt_id: str) -> str | None:
    for lec_id, entry in (data.get("topics") or {}).items():
        for t in entry.get("topics", []):
            if any(m.get("id") == mt_id for m in t.get("minitopics", [])):
                return lec_id
    return None


def copy_text(data: dict, lec_ids: list[str] | None = None) -> str:
    """Alle sichtbaren Minithemen, je Zeile „V2 MT 45 Name“, nach Vorlesung gruppiert (Reihenfolge = Nummer)."""
    nums = lec_numbers(data)
    lecs = lec_ids if lec_ids is not None else sorted((data.get("topics") or {}), key=lambda x: nums.get(x, 999))
    blocks = []
    for lec_id in lecs:
        mts = [m for m in topics.minitopics(data, lec_id) if not m.get("excluded")]
        if not mts:
            continue
        mts.sort(key=lambda m: topics._nr_key(topics.mt_nr(m)))
        blocks.append("\n".join(label(data, {**m, "lecture_id": lec_id}) for m in mts))
    return "\n\n".join(blocks)
