"""Best-effort parser for Phil's downloaded Facebook Live filenames.

Samuel (Dec 21, 2026): Phil's filename determines YouTube playlist
placement. Shape, as described (no samples available yet — "We'll have
to sample the files he uploads and correct as necessary"):

    <date> <Teaching Name> <views>.<ext>

* Leading date = Facebook live date (recording date / ordering).
* Teaching Name = YouTube title; series keywords in it pick the playlist.
* Trailing number = Facebook live view count when Phil downloaded it.
  Stripped from the title, kept as ``facebook_views`` metadata.

Every GUI upload logs its raw filename + parsed fields into the YouTube
description (``Source file: ...`` line, see :func:`sample_line`), and
manual_adoption.py copies that into state.json, so the first real
uploads can be sampled and this parser corrected. Parsing never blocks
an upload: ambiguous results carry ``warnings`` and the GUI shows Phil
plain confirmation fields he can fix.

The GUI (docs/index.html, ``parsePhilFilename``) mirrors these rules.
Keep the two in sync; tests/test_filename_parser.py pins the variants.
"""
import json
import re
from datetime import date
from pathlib import Path

_CONFIG = json.loads(
    (Path(__file__).resolve().parent / "channel-tools" / "config.json")
    .read_text(encoding="utf-8"))
SERIES = _CONFIG["series"]
FALLBACK_PLAYLIST = "Teachings"

_MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun",
     "jul", "aug", "sep", "oct", "nov", "dec"])}
_MONTH_RE = (r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|"
             r"Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|"
             r"Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)")
_SEP = r"[\s\-_–—.:,]+"

# Words after which a trailing number is part of the teaching name
# (Part 2, Psalm 23, Chapter 12...), not a view count.
_KEEP_NUMBER_AFTER = {
    "part", "pt", "chapter", "ch", "psalm", "verse", "session",
    "volume", "vol", "number", "no", "romans", "genesis", "john",
    "matthew", "mark", "luke", "acts", "corinthians", "timothy",
}


def _valid(y, m, d):
    try:
        return date(int(y), int(m), int(d)).isoformat()
    except (ValueError, TypeError):
        return None


def _month_num(name):
    return _MONTHS.get((name or "")[:3].lower())


def _leading_date(stem):
    """Return (iso_date_or_None, rest, warnings)."""
    s = stem.strip()
    warnings = []

    # YYYY-MM-DD / YYYY_MM_DD / YYYY.MM.DD
    m = re.match(r"^(\d{4})[-_.](\d{1,2})[-_.](\d{1,2})(?=$|[\s\-_–—.:])", s)
    if m:
        iso = _valid(*m.groups())
        if iso:
            return iso, s[m.end():], warnings
        warnings.append("leading date looks like YYYY-MM-DD but is not a real date")

    # YYYYMMDD (optionally separated from the name)
    m = re.match(r"^(\d{4})(\d{2})(\d{2})(?=$|[\s\-_–—.:])", s)
    if m:
        iso = _valid(*m.groups())
        if iso:
            return iso, s[m.end():], warnings

    # DD-MM-YYYY / MM-DD-YYYY (also _ and . separators)
    m = re.match(r"^(\d{1,2})[-_.](\d{1,2})[-_.](\d{4})(?=$|[\s\-_–—.:])", s)
    if m:
        a, b, y = (int(g) for g in m.groups())
        if a > 12 and b <= 12:
            iso = _valid(y, b, a)          # DD-MM-YYYY, unambiguous
        elif b > 12 and a <= 12:
            iso = _valid(y, a, b)          # MM-DD-YYYY, unambiguous
        else:
            iso = _valid(y, b, a)          # assume DD-MM-YYYY (Canada)
            warnings.append(
                "date could be DD-MM-YYYY or MM-DD-YYYY; read as DD-MM-YYYY")
        if iso:
            return iso, s[m.end():], warnings
        warnings.append("leading numeric date is not a real date")

    # Mon DD YYYY / Month DD, YYYY / Mon-DD-YYYY etc.
    m = re.match(r"^" + _MONTH_RE + r"\.?" + _SEP + r"(\d{1,2})(?:st|nd|rd|th)?"
                 + _SEP + r"(\d{4})(?=$|[\s\-_–—.:])", s, re.I)
    if m:
        iso = _valid(m.group(3), _month_num(m.group(1)), m.group(2))
        if iso:
            return iso, s[m.end():], warnings

    # DD Mon YYYY
    m = re.match(r"^(\d{1,2})(?:st|nd|rd|th)?" + _SEP + _MONTH_RE + r"\.?"
                 + _SEP + r"(\d{4})(?=$|[\s\-_–—.:])", s, re.I)
    if m:
        iso = _valid(m.group(3), _month_num(m.group(2)), m.group(1))
        if iso:
            return iso, s[m.end():], warnings

    # YYYY Mon DD
    m = re.match(r"^(\d{4})" + _SEP + _MONTH_RE + r"\.?" + _SEP
                 + r"(\d{1,2})(?:st|nd|rd|th)?(?=$|[\s\-_–—.:])", s, re.I)
    if m:
        iso = _valid(m.group(1), _month_num(m.group(2)), m.group(3))
        if iso:
            return iso, s[m.end():], warnings

    warnings.append("no leading date found in filename")
    return None, s, warnings


def _trailing_views(rest):
    """Return (title, facebook_views_or_None, warnings)."""
    warnings = []
    s = rest.strip(" \t-_–—.:")
    if not s:
        return s, None, warnings

    # Explicit: "... (1,234 views)" / "[123 views]" / "- 123 views"
    m = re.search(r"[\s\-_–—(\[](\d[\d,]*)\s*(?:views?|watched)\)?\]?\s*$", s, re.I)
    if m:
        return s[:m.start()].strip(" -_–—"), int(m.group(1).replace(",", "")), warnings

    # Bare trailing number: "... Teaching Name 123" / "_123" / "-123",
    # thousands commas and a K suffix allowed (1.2K).
    m = re.search(r"^(.*?)[\s\-_–—]+(\d[\d,]*(?:\.\d+)?)([kK])?$", s)
    if m and m.group(1).strip():
        title = m.group(1).strip(" -_–—")
        last_word = re.split(r"[^A-Za-z]+", title)[-1].lower()
        if last_word in _KEEP_NUMBER_AFTER:
            warnings.append(
                f"trailing number kept in title (follows '{last_word}')")
            return s, None, warnings
        raw = m.group(2).replace(",", "")
        if m.group(3):
            views = int(round(float(raw) * 1000))
        elif "." in raw:
            return s, None, warnings  # e.g. a verse reference, not views
        else:
            views = int(raw)
        if 1900 <= views <= 2099 and not m.group(3):
            warnings.append(
                "trailing number looks like a year; read as Facebook views")
        return title, views, warnings

    warnings.append("no trailing Facebook view count found in filename")
    return s, None, warnings


def infer_playlist(title, iso_date=None):
    """Playlist from teaching-name series keywords (channel-tools config),
    2020 teachings to Archive, else Teachings. Existing playlists only —
    adoption never creates one."""
    t = (title or "").lower()
    for series in SERIES:
        if any(p in t for p in series.get("patterns", [])):
            return series["name"]
    if (iso_date or "").startswith("2020"):
        for series in SERIES:
            if series["name"].startswith("Archive"):
                return series["name"]
    return FALLBACK_PLAYLIST


def parse_filename(filename):
    """Parse one of Phil's filenames. Never raises.

    Returns dict: source_filename, date (ISO or None), title,
    facebook_views (int or None), playlist, warnings (list),
    ambiguous (bool — GUI should ask Phil to eyeball the fields).
    """
    raw = str(filename or "").strip()
    stem = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", raw)
    iso, rest, warnings = _leading_date(stem)
    rest = rest.strip(" \t-_–—.:")
    title, views, view_warnings = _trailing_views(rest)
    warnings += view_warnings
    title = re.sub(r"_+", " ", title)
    title = re.sub(r"\s+", " ", title).strip(" -_–—")
    if not title:
        title = "Scripture & Discipleship Teaching"
        warnings.append("no teaching name found in filename")
    return {
        "source_filename": raw,
        "date": iso,
        "title": title,
        "facebook_views": views,
        "playlist": infer_playlist(title, iso),
        "warnings": warnings,
        "ambiguous": bool(warnings),
    }


def sample_line(parsed):
    """Machine-readable provenance line for the YouTube description, so
    adoption can store the raw filename + parse in state for sampling."""
    views = parsed.get("facebook_views")
    return (
        "Source file: {name} | Parsed: date={date}; title={title}; "
        "facebook_views={views}; playlist={playlist}"
    ).format(
        name=parsed.get("source_filename") or "",
        date=parsed.get("date") or "",
        title=parsed.get("title") or "",
        views="" if views is None else views,
        playlist=parsed.get("playlist") or "",
    )


_SAMPLE_RE = re.compile(
    r"^Source file:\s*(?P<name>.*?)\s*\|\s*Parsed:\s*date=(?P<date>[^;]*);"
    r"\s*title=(?P<title>[^;]*);\s*facebook_views=(?P<views>[^;]*);"
    r"\s*playlist=(?P<playlist>.*?)\s*$", re.M)


def parse_sample_line(description):
    """Recover {source_filename, date, title, facebook_views, playlist}
    from a description sample line, or None."""
    m = _SAMPLE_RE.search(description or "")
    if not m:
        return None
    views = m.group("views").strip()
    return {
        "source_filename": m.group("name").strip(),
        "date": m.group("date").strip() or None,
        "title": m.group("title").strip(),
        "facebook_views": int(views) if views.isdigit() else None,
        "playlist": m.group("playlist").strip() or None,
    }
