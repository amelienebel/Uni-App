"""Lernzeiten aus dem Apple-Kalender (öffentlicher iCloud-Link, nur lesend) – ohne KI.

- Der Link steht in den Einstellungen (settings["calendar_url"], liegt im privaten Daten-Repo, nie im Code).
- `webcal://` wird zu `https://`; abgerufen wird höchstens alle 15 Minuten (Zwischenspeicher).
- Alles aus diesem Kalender zählt als Lernzeit (F15).
- Ohne Link (oder wenn er nicht lädt): Wochenmuster aus den Einstellungen (settings["study_times"]),
  Voreinstellung täglich 09:00–15:00 (ca. 6 Stunden).
"""

from __future__ import annotations

import re
import threading
import time as _time
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Berlin")
CACHE_SECONDS = 15 * 60
DEFAULT_PATTERN = "09:00-15:00"
TIMEOUT = 8
RETRY_SECONDS = 120    # nach einem Fehler so lange nicht erneut warten (sonst hängt jede Seite am Abruf)
_cache: dict[str, tuple[float, bytes]] = {}
_failed: dict[str, tuple[float, Exception]] = {}
_loading: set[str] = set()
_parsed: dict[tuple, list[dict]] = {}


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if url.lower().startswith("webcal://"):
        url = "https://" + url[len("webcal://"):]
    return url


def fetch(url: str) -> bytes:
    """ICS-Datei laden (mit Zwischenspeicher). Ist der Stand älter als 15 Min., kommt sofort der alte Stand und der
    neue wird im Hintergrund geholt – die Seite wartet nur beim allerersten Abruf. Wirft Exception, wenn es noch keinen
    Stand gibt und der Abruf scheitert."""
    url = normalize_url(url)
    hit = _cache.get(url)
    failed = _failed.get(url)
    blocked = failed is not None and _time.time() - failed[0] < RETRY_SECONDS
    if hit:
        if _time.time() - hit[0] >= CACHE_SECONDS and not blocked and url not in _loading:
            _loading.add(url)
            threading.Thread(target=_refresh, args=(url,), name="kalender", daemon=True).start()
        return hit[1]
    if blocked:
        raise failed[1]
    return _download(url)


def _download(url: str) -> bytes:
    import requests

    try:
        resp = requests.get(url, timeout=TIMEOUT)
        resp.raise_for_status()
    except Exception as exc:
        _failed[url] = (_time.time(), exc)
        raise
    _failed.pop(url, None)
    _cache[url] = (_time.time(), resp.content)
    return resp.content


def _refresh(url: str) -> None:
    try:
        _download(url)
    except Exception:  # noqa: BLE001 – alter Stand bleibt, nächster Versuch später
        pass
    finally:
        _loading.discard(url)


def _events(ics: bytes, first: date, last: date) -> list[dict]:
    """`parse` mit Zwischenspeicher (Wiederholungen auszurechnen dauert)."""
    key = (hash(ics), first, last)
    if key not in _parsed:
        if len(_parsed) >= 12:
            _parsed.clear()
        _parsed[key] = parse(ics, first, last)
    return _parsed[key]


def _to_local(value, default_day: date) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(TZ).replace(tzinfo=None) if value.tzinfo else value
    if isinstance(value, date):
        return datetime.combine(value, time(0, 0))
    return datetime.combine(default_day, time(0, 0))


def parse(ics: bytes, first: date, last: date) -> list[dict]:
    """Termine (auch Wiederholungen) zwischen first und last: [{start, end, title}] in Ortszeit."""
    import icalendar
    import recurring_ical_events

    cal = icalendar.Calendar.from_ical(ics)
    out = []
    for ev in recurring_ical_events.of(cal).between(first, last + timedelta(days=1)):
        start = _to_local(ev.get("DTSTART").dt, first)
        end_prop = ev.get("DTEND")
        end = _to_local(end_prop.dt, first) if end_prop else start + timedelta(hours=1)
        if not isinstance(ev.get("DTSTART").dt, datetime):  # ganztägig → keine Lernzeit
            continue
        out.append({"start": start, "end": end, "title": str(ev.get("SUMMARY") or "Lernzeit")})
    out.sort(key=lambda e: e["start"])
    return out


def parse_pattern(text: str) -> list[tuple[time, time]]:
    """„09:00-12:00, 13:00-16:00“ → Zeitfenster; leer/„-“ = frei."""
    out = []
    for a, b in re.findall(r"(\d{1,2}[:.]\d{2})\s*[-–]\s*(\d{1,2}[:.]\d{2})", text or ""):
        ta, tb = (time.fromisoformat(x.replace(".", ":").zfill(5)) for x in (a, b))
        if tb > ta:
            out.append((ta, tb))
    return out


def pattern(settings: dict) -> list[str]:
    """Wochenmuster Mo–So (Text je Tag)."""
    saved = settings.get("study_times") or []
    return [(saved[i] if i < len(saved) else DEFAULT_PATTERN) for i in range(7)]


def windows(settings: dict, first: date, last: date) -> tuple[dict[date, list[tuple[datetime, datetime]]], str]:
    """Lernzeit-Fenster je Tag und Quelle („kalender“ / „muster“ / „fehler: …“)."""
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    out: dict[date, list[tuple[datetime, datetime]]] = {d: [] for d in days}
    url = settings.get("calendar_url") or ""
    if url:
        try:
            for ev in _events(fetch(url), first, last):
                day = ev["start"].date()
                if day in out and ev["end"] > ev["start"]:
                    out[day].append((ev["start"], min(ev["end"], datetime.combine(day, time(23, 59)))))
            return {d: _merge(w) for d, w in out.items()}, "kalender"
        except Exception as exc:  # noqa: BLE001 – Link falsch/offline → Wochenmuster
            source = f"fehler: {exc.__class__.__name__}"
    else:
        source = "muster"
    pat = pattern(settings)
    for d in days:
        out[d] = [(datetime.combine(d, a), datetime.combine(d, b)) for a, b in parse_pattern(pat[d.weekday()])]
    return out, source


def _merge(ws: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    ws = sorted(ws)
    merged: list[list[datetime]] = []
    for a, b in ws:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged]


def subtract(ws: list[tuple[datetime, datetime]], busy: list[tuple[datetime, datetime]]
             ) -> list[tuple[datetime, datetime]]:
    """Lernfenster ohne belegte Zeiten (Vorlesungen, feste Termine, Klausuren)."""
    free = list(ws)
    for b0, b1 in busy:
        nxt = []
        for a, b in free:
            if b1 <= a or b0 >= b:
                nxt.append((a, b))
                continue
            if a < b0:
                nxt.append((a, b0))
            if b1 < b:
                nxt.append((b1, b))
        free = nxt
    return [(a, b) for a, b in free if (b - a).total_seconds() >= 15 * 60]


def minutes(ws: list[tuple[datetime, datetime]]) -> int:
    return int(sum((b - a).total_seconds() for a, b in ws) // 60)
