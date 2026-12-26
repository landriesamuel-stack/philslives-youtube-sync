"""Shared helpers: state loading, series classification, metadata normalization.

No credentials, no network. Safe to run anywhere.
"""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
CONFIG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))


def load_videos(state_path=None):
    path = Path(state_path) if state_path else REPO / "state.json"
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    videos = data.get("videos", data)
    out = []
    for fb_id, entry in videos.items():
        e = dict(entry)
        e["fb_id"] = fb_id
        e["uploaded"] = e.get("youtube_id") not in (None, "", "local_backlog")
        out.append(e)
    return sorted(out, key=lambda e: (e.get("upload_date") or "9999", e.get("title") or ""))


def classify(entry):
    if entry.get("playlist"):
        for series in CONFIG["series"]:
            if series["name"] == entry["playlist"]:
                return series
    title = (entry.get("title") or "").lower()
    date = entry.get("upload_date") or ""
    for series in CONFIG["series"]:
        if any(p in title for p in series["patterns"]):
            return series
    if date.startswith("2020"):
        return next(s for s in CONFIG["series"] if s["name"].startswith("Archive"))
    return CONFIG["series"][-1]


def playlists_for(entry):
    """All managed playlists a video belongs in: its series plus any
    master playlists named in that series' also_in (e.g. Romans 12 videos
    also sit in the Romans — Complete master)."""
    series = classify(entry)
    names = [series["name"]]
    for extra in series.get("also_in", []):
        if extra not in names:
            names.append(extra)
    return names


def short_title(entry, limit=64):
    """Thumbnail-sized title: strip series boilerplate and trailing fragments."""
    t = entry.get("title") or "Teaching"
    t = re.sub(r"\s*\(20\d\d-\d\d-\d\d\)\s*$", "", t)
    t = re.split(r"\s+[—–-]\s+(?:A\s+)?[Rr]eading from", t)[0]
    t = re.split(r":\s*A reading from", t)[0]
    t = t.strip(" .")
    if len(t) > limit:
        cut = t[:limit].rsplit(" ", 1)[0].rstrip(" ,;:")
        t = cut + "…" if len(cut) > 25 else t[:limit]
    return t


def normalized_title(entry):
    """Consistent YouTube title: cleaned, <=100 chars, no date suffix duplication."""
    t = re.sub(r"\s+", " ", entry.get("title") or "Scripture & Discipleship Teaching").strip()
    t = t.replace("..", ".").replace(" .", ".")
    if len(t) > 100:
        t = t[:100].rsplit(" ", 1)[0].rstrip(" ,;:-.")
    return t


def normalized_description(entry):
    """Guarantee the book footer (with link) exactly once; keep curated text."""
    desc = (entry.get("description") or "").strip()
    book = CONFIG["book"]
    footer = (
        "\n\n—\n"
        f"{CONFIG['channel_name']}\n"
        f"📖 \"{book['title']}\" by Dr. Phil Heath: {book['url']}\n"
        "Available on Amazon and audio platforms."
    )
    # Strip any existing footer variants so re-runs don't stack them.
    desc = re.sub(r"\n+—\nScripture & Discipleship.*$", "", desc, flags=re.S).strip()
    desc = desc.replace(book["url"], "").strip()
    # Filename provenance (Samuel Dec 21 2026): keep Facebook views +
    # raw filename sample in the description so uploads can be sampled
    # and the filename parser corrected. Idempotent: strip old lines.
    desc = re.sub(r"\n*Facebook live views when downloaded:.*$", "", desc, flags=re.M).strip()
    desc = re.sub(r"\n*Source file:.*$", "", desc, flags=re.M).strip()
    prov = []
    if entry.get("facebook_views") is not None:
        prov.append(f"Facebook live views when downloaded: {entry['facebook_views']}")
    if entry.get("source_filename"):
        fp = entry.get("filename_parse") or {}
        prov.append(
            "Source file: {name} | Parsed: date={date}; title={title}; "
            "facebook_views={views}; playlist={playlist}".format(
                name=entry["source_filename"], date=fp.get("date") or entry.get("upload_date") or "",
                title=fp.get("title") or entry.get("title") or "",
                views=entry.get("facebook_views", ""),
                playlist=entry.get("playlist") or ""))
    if prov:
        desc = desc + "\n\n" + "\n".join(prov)
    date = entry.get("upload_date") or ""
    if date and "Originally" not in desc[:80] and "archive date" not in desc.lower()[:200]:
        desc = f"Originally streamed live on Facebook on {date}.\n\n{desc}"
    return (desc + footer).strip()[:4900]


def tags_for(entry):
    series = classify(entry)
    tags = list(CONFIG["default_tags"])
    if series["name"] not in ("Teachings",):
        tags.append(series["name"].split(" — ")[0])
    # YouTube: <=500 chars total across tags.
    out, total = [], 0
    for tag in tags:
        if total + len(tag) + 1 <= 480:
            out.append(tag)
            total += len(tag) + 1
    return out


def recording_date(entry, published_at=None):
    """RFC3339 recordingDate for videos.update recordingDetails.

    Source of truth is the Facebook live date in state.json (`upload_date`,
    YYYY-MM-DD; no time-of-day is recorded, so midday UTC is used to keep
    the calendar date stable in every timezone). Manual uploads not in
    state.json have no Facebook date: fall back to the YouTube
    snippet.publishedAt passed in by the caller. Returns None when neither
    is available/parseable, so the caller can report a missing date
    instead of writing a wrong one.
    """
    date = (entry or {}).get("upload_date") or ""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        return f"{date}T12:00:00Z"
    if published_at and re.match(r"\d{4}-\d{2}-\d{2}T", published_at):
        return published_at
    return None
