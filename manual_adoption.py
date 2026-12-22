"""Adopt Phil's GUI uploads into state.json (fallback/reconciliation).

Samuel's decision (Dec 21, 2026): Phil uploads 1 or many videos in the
Metadata Studio GUI itself (browser OAuth, direct to YouTube Unlisted,
predetermined logic) — not manually in YouTube Studio and not through
Samuel's PC (nothing loads from Samuel's PC anymore). This pass runs in
the nightly sync to reconcile those uploads into state and polish them.

The nightly sync therefore checks the channel's uploads playlist for videos
that are not in state.json yet and adopts them:

* A manual upload whose normalized title matches a dead-lettered
  ("Couldn't copy") record clears that record: dead-letter flags removed,
  youtube_id recorded, curated title/description/date kept.
* Any other manual upload is adopted as a new record keyed ``yt-<id>``.
* Privacy is never changed. Phil is told to upload Unlisted; whatever
  privacy a video already has is recorded, never flipped.
* Idempotent: a youtube_id already in state is skipped, so re-runs and
  overlapping runs adopt nothing twice.
* Dry-run safe: ``adopt_manual_uploads(..., dry_run=True)`` reports what
  would happen without mutating state; ``polish_adopted(..., dry_run=True)``
  makes no YouTube writes.

Polish (metadata / recording date / thumbnail / playlist) reuses the
channel-tools patterns in ``channel-tools/common.py`` and
``channel-tools/make_thumbnails.py``. Playlists are only joined when they
already exist — this module never creates a playlist (channel-tools
creates them public; staging stays unlisted until Samuel says go).
"""
import copy
import re
import sys
import tempfile
import unicodedata

from filename_parser import parse_sample_line
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
CHANNEL_TOOLS = REPO_ROOT / "channel-tools"

_DATE_SUFFIX_RE = re.compile(r"\s*\(\d{4}-\d{2}-\d{2}\)\s*$")
_DATE_TOKEN_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


def _load_channel_tools():
    """Import channel-tools/common.py (+ make_thumbnails) despite the
    hyphenated directory name."""
    if str(CHANNEL_TOOLS) not in sys.path:
        sys.path.insert(0, str(CHANNEL_TOOLS))
    import common  # channel-tools/common.py

    return common


def normalize_title(title: str) -> str:
    """Title comparison key: case/punctuation/quote/whitespace-insensitive,
    trailing ``(YYYY-MM-DD)`` date suffix ignored (pipeline titles carry
    one; Phil copies the plain title from the GUI)."""
    t = unicodedata.normalize("NFKC", title or "")
    t = _DATE_SUFFIX_RE.sub("", t)
    t = t.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    t = re.sub(r"[^a-z0-9]+", " ", t.lower())
    return re.sub(r"\s+", " ", t).strip()


def _manual_dates(video: dict) -> set:
    """Dates a manual upload itself declares (title/description tokens).
    published_at is the upload day, not the teaching date, so it is not
    used to disambiguate matches."""
    text = f"{video.get('title') or ''}\n{video.get('description') or ''}"
    return set(_DATE_TOKEN_RE.findall(text))


def match_dead_lettered(known: dict, video: dict):
    """Return (state_key, ambiguous_keys) for a manual upload.

    Exact normalized-title match against dead-lettered records only.
    If several dead-lettered records share the title, a date declared in
    the upload's title/description must single one out; otherwise the
    match is ambiguous and nothing is cleared (adopting the wrong record
    would lose a teaching silently).
    """
    wanted = normalize_title(video.get("title") or "")
    if not wanted:
        return None, []
    candidates = [
        key
        for key, entry in known.items()
        if entry.get("dead_lettered")
        and normalize_title(entry.get("title") or "") == wanted
    ]
    if len(candidates) == 1:
        return candidates[0], []
    if not candidates:
        return None, []
    dates = _manual_dates(video)
    dated = [k for k in candidates if (known[k].get("upload_date") or "") in dates]
    if len(dated) == 1:
        return dated[0], []
    return None, candidates


def _status_for(privacy: str) -> str:
    return "Draft / Unlisted" if privacy == "unlisted" else f"Manual upload ({privacy or 'unknown privacy'})"


def _store_filename_sample(entry, video):
    """Sample Phil's raw filename + GUI parse into state (Samuel,
    Dec 21 2026: no samples yet, correct the parser from real uploads).
    Curated title/date are NOT overwritten here; facebook_views and
    playlist from the filename are recorded as metadata."""
    sample = parse_sample_line(video.get("description") or "")
    if not sample:
        return None
    entry["source_filename"] = sample["source_filename"]
    entry["filename_parse"] = sample
    if sample.get("facebook_views") is not None:
        entry["facebook_views"] = sample["facebook_views"]
    if sample.get("playlist"):
        entry["playlist"] = sample["playlist"]
    return sample


def adopt_manual_uploads(state: dict, channel_videos: list, *, dry_run: bool = False,
                         now: str = None) -> dict:
    """Adopt channel uploads missing from state. Pure state logic.

    ``channel_videos``: dicts with youtube_id, title, description,
    published_at, privacy (and optionally duration_sec).
    Returns a report: {"matched": [...], "adopted": [...],
    "skipped_known": [...], "ambiguous": [...]} where matched/adopted
    entries are {"key", "youtube_id", "title"}.
    With dry_run=True the state is not mutated.
    """
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    work = copy.deepcopy(state) if dry_run else state
    known = work.setdefault("videos", {})
    known_yt_ids = {
        entry.get("youtube_id")
        for entry in known.values()
        if entry.get("youtube_id") not in (None, "", "local_backlog")
    }
    report = {"matched": [], "adopted": [], "skipped_known": [], "ambiguous": []}

    for video in channel_videos:
        yt_id = video.get("youtube_id")
        if not yt_id:
            continue
        if yt_id in known_yt_ids:
            report["skipped_known"].append(yt_id)
            continue

        key, ambiguous = match_dead_lettered(known, video)
        if ambiguous:
            report["ambiguous"].append(
                {"youtube_id": yt_id, "title": video.get("title") or "",
                 "candidates": ambiguous}
            )
            continue

        privacy = video.get("privacy") or ""
        if key is not None:
            entry = known[key]
            entry["youtube_id"] = yt_id
            for flag in ("dead_lettered", "dead_letter_reason", "dead_letter_date"):
                entry.pop(flag, None)
            entry["status"] = _status_for(privacy)
            entry["source"] = "gui_upload"
            _store_filename_sample(entry, video)
            entry["adopted_at"] = now
            entry["last_synced"] = now
            # Curated title/description/upload_date in state win over
            # whatever Phil typed in Studio; polish pushes them back.
            report["matched"].append(
                {"key": key, "youtube_id": yt_id, "title": entry.get("title") or ""}
            )
        else:
            key = f"yt-{yt_id}"
            if key in known:  # adopted by an earlier run under this key
                report["skipped_known"].append(yt_id)
                continue
            published = (video.get("published_at") or "")[:10]
            entry = {
                "youtube_id": yt_id,
                "title": (video.get("title") or "").strip(),
                "description": (video.get("description") or "").strip(),
                "status": _status_for(privacy),
                "source": "gui_upload",
                "adopted_at": now,
                "last_synced": now,
            }
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", published):
                entry["upload_date"] = published
            if video.get("duration_sec"):
                entry["duration_sec"] = video["duration_sec"]
            sample = _store_filename_sample(entry, video)
            if sample and sample.get("date"):
                entry["upload_date"] = sample["date"]
            if sample and sample.get("title"):
                entry["title"] = sample["title"]
            known[key] = entry
            report["adopted"].append(
                {"key": key, "youtube_id": yt_id, "title": entry["title"]}
            )
        known_yt_ids.add(yt_id)

    return report


def _parse_duration(iso: str):
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return None
    h, mins, s = (int(g or 0) for g in m.groups())
    return h * 3600 + mins * 60 + s or None


def fetch_channel_uploads(youtube) -> list:
    """All uploads on the token's channel (already pinned/verified by the
    pipeline), newest first, with privacy + duration."""
    ch = youtube.channels().list(part="contentDetails", mine=True).execute()
    items = ch.get("items") or []
    if not items:
        return []
    uploads_playlist = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]

    video_ids, page = [], None
    while True:
        resp = youtube.playlistItems().list(
            part="contentDetails", playlistId=uploads_playlist,
            maxResults=50, pageToken=page,
        ).execute()
        video_ids.extend(
            i["contentDetails"]["videoId"] for i in resp.get("items", [])
        )
        page = resp.get("nextPageToken")
        if not page:
            break

    videos = []
    for start in range(0, len(video_ids), 50):
        resp = youtube.videos().list(
            part="snippet,status,contentDetails",
            id=",".join(video_ids[start:start + 50]),
        ).execute()
        by_id = {i["id"]: i for i in resp.get("items", [])}
        for yt_id in video_ids[start:start + 50]:
            item = by_id.get(yt_id)
            if not item:
                continue
            snippet = item.get("snippet") or {}
            videos.append({
                "youtube_id": yt_id,
                "title": snippet.get("title") or "",
                "description": snippet.get("description") or "",
                "published_at": snippet.get("publishedAt") or "",
                "privacy": (item.get("status") or {}).get("privacyStatus") or "",
                "duration_sec": _parse_duration(
                    (item.get("contentDetails") or {}).get("duration") or ""
                ),
            })
    return videos


def _note_membership(known, key, series):
    entry = known.get(key)
    if entry is not None and series not in entry.setdefault("playlists", []):
        entry["playlists"].append(series)


def fetch_playlist_membership(youtube) -> dict:
    """Actual playlist membership from YouTube: {youtube_id: [names]}.

    Reads every playlist on the channel (paged) and its items (paged).
    This is the verified source for the GUI's playlist chips; the GUI
    only seeds from series rules until this data lands in state.
    """
    membership = {}
    page = None
    playlists = []
    while True:
        resp = youtube.playlists().list(
            part="snippet", mine=True, maxResults=50, pageToken=page).execute()
        playlists.extend(
            (i["id"], (i.get("snippet") or {}).get("title") or "")
            for i in resp.get("items", []))
        page = resp.get("nextPageToken")
        if not page:
            break
    for playlist_id, name in playlists:
        if not name:
            continue
        page = None
        while True:
            try:
                resp = youtube.playlistItems().list(
                    part="contentDetails", playlistId=playlist_id,
                    maxResults=50, pageToken=page).execute()
            except Exception:
                break  # empty/new playlist can list as 404
            for item in resp.get("items", []):
                yt_id = (item.get("contentDetails") or {}).get("videoId")
                if yt_id and name not in membership.setdefault(yt_id, []):
                    membership[yt_id].append(name)
            page = resp.get("nextPageToken")
            if not page:
                break
    return membership


def record_playlist_membership(state: dict, membership: dict, *,
                               now: str = None) -> int:
    """Write verified membership into state entries. Returns #changed.

    Only uploaded entries are touched; a video in no playlist gets an
    empty list (verified none), distinct from a missing field (unknown,
    GUI seeds + labels unconfirmed). Order follows first-seen playlist
    order from the API, deduped.
    """
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    changed = 0
    for entry in state.get("videos", {}).values():
        yt_id = entry.get("youtube_id")
        if yt_id in (None, "", "local_backlog"):
            continue
        names = list(dict.fromkeys(membership.get(yt_id, [])))
        if entry.get("playlists") != names:
            entry["playlists"] = names
            changed += 1
        entry["playlist_checked_at"] = now
    return changed


def polish_adopted(youtube, state: dict, report: dict, *, dry_run: bool = False,
                   media_factory=None) -> list:
    """Standard polish for newly adopted videos only: normalized
    title/description/tags/category, recording date, branded thumbnail,
    series playlist (existing playlists only). Privacy is never sent in
    any update body, so staging visibility cannot flip here.
    Returns human-readable action lines; failures are lines, not raises,
    so one bad video never blocks the nightly sync."""
    common = _load_channel_tools()
    known = state.get("videos", {})
    targets = report.get("matched", []) + report.get("adopted", [])
    lines = []
    if not targets:
        return lines

    playlists = {}
    if not dry_run:
        try:
            resp = youtube.playlists().list(part="snippet", mine=True, maxResults=50).execute()
            playlists = {i["snippet"]["title"]: i["id"] for i in resp.get("items", [])}
        except Exception as e:  # playlist polish is best-effort
            lines.append(f"  !! playlist list failed: {e}")

    for target in targets:
        entry = dict(known.get(target["key"]) or {})
        yt_id = target["youtube_id"]
        series = entry.get("playlist") or common.classify(entry)["name"]
        rec_date = common.recording_date(entry)
        if dry_run:
            lines.append(
                f"  would polish {yt_id} [{series}] recordingDate={rec_date or 'MISSING'} "
                f"{common.normalized_title(entry)[:70]}"
            )
            continue
        try:
            current = youtube.videos().list(
                part="snippet,recordingDetails", id=yt_id).execute()
            if not current.get("items"):
                lines.append(f"  !! polish {yt_id} not found, skipping")
                continue
            item = current["items"][0]
            snippet = dict(item.get("snippet") or {})
            snippet.update(
                title=common.normalized_title(entry),
                description=common.normalized_description(entry),
                tags=common.tags_for(entry),
                categoryId=common.CONFIG["category_id"],
            )
            # No "status" part: privacy stays exactly as Phil left it.
            body = {"id": yt_id, "snippet": snippet}
            part = "snippet"
            if rec_date:
                details = dict(item.get("recordingDetails") or {})
                details["recordingDate"] = rec_date
                body["recordingDetails"] = details
                part = "snippet,recordingDetails"
            youtube.videos().update(part=part, body=body).execute()
            lines.append(f"  polish metadata ok {yt_id} recordingDate={rec_date}")
        except Exception as e:
            lines.append(f"  !! polish metadata failed {yt_id}: {e}")

        # Branded thumbnail, generated on the runner (never a PC).
        try:
            import make_thumbnails  # channel-tools/make_thumbnails.py

            if media_factory is None:
                from googleapiclient.http import MediaFileUpload

                media_factory = MediaFileUpload
            with tempfile.TemporaryDirectory() as tmp:
                thumb = Path(tmp) / f"{yt_id}.jpg"
                make_thumbnails.make(entry, thumb)
                youtube.thumbnails().set(
                    videoId=yt_id,
                    media_body=media_factory(str(thumb), mimetype="image/jpeg"),
                ).execute()
            lines.append(f"  polish thumbnail ok {yt_id}")
        except Exception as e:
            lines.append(f"  !! polish thumbnail failed {yt_id}: {e}")

        # Series playlist: join only if it already exists.
        playlist_id = playlists.get(series)
        if not playlist_id:
            lines.append(f"  polish playlist: '{series}' does not exist yet, not creating it")
            continue
        try:
            existing_ids, page = set(), None
            while True:
                resp = youtube.playlistItems().list(
                    part="contentDetails", playlistId=playlist_id,
                    maxResults=50, pageToken=page).execute()
                existing_ids.update(
                    i["contentDetails"]["videoId"] for i in resp.get("items", []))
                page = resp.get("nextPageToken")
                if not page:
                    break
            if yt_id in existing_ids:
                lines.append(f"  polish playlist: {yt_id} already in {series}")
                _note_membership(known, target["key"], series)
            else:
                youtube.playlistItems().insert(part="snippet", body={"snippet": {
                    "playlistId": playlist_id,
                    "resourceId": {"kind": "youtube#video", "videoId": yt_id},
                }}).execute()
                lines.append(f"  polish playlist: added {yt_id} -> {series}")
                _note_membership(known, target["key"], series)
        except Exception as e:
            lines.append(f"  !! polish playlist failed {yt_id} -> {series}: {e}")

    return lines
