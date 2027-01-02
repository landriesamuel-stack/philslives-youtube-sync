import json
import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload
from playwright.sync_api import sync_playwright

from manual_adoption import (
    adopt_manual_uploads,
    fetch_channel_uploads,
    fetch_playlist_membership,
    polish_adopted,
    record_playlist_membership,
)

MAX_UPLOADS_PER_RUN = int(os.environ.get("MAX_UPLOADS_PER_RUN", "5"))
# Uploads stay unlisted until reviewed in Metadata Studio, regardless of
# the workflow env (which still says public).
DEFAULT_PRIVACY = "unlisted"

REPO_ROOT = Path(__file__).resolve().parent
STATE_FILE = REPO_ROOT / "state.json"
URLS_FILE = REPO_ROOT / "new_urls.txt"

# Newest lives surface on the main timeline first; the /videos tab lags and
# reorders (run #6, Dec 16 2026: /videos + /reels found only 10 links and
# missed that morning's live). Scan timeline first so discovery order is
# newest-first, then the tabs for older/reel coverage.
PROFILE_PAGES = [
    # Dedicated past-lives list (Dec 25, 2026 audit: profile tabs are only
    # All/Photos/Reels signed-out, /videos loads blank; /live_videos may
    # redirect, but signed-in with cookies it is the live-only surface).
    "https://www.facebook.com/philip.heath.9212/live_videos",
    "https://www.facebook.com/philip.heath.9212",
    "https://www.facebook.com/philip.heath.9212/videos",
    "https://www.facebook.com/philip.heath.9212/reels/",
]

VIDEO_URL_RE = re.compile(
    r"https?://(?:www\.|m\.)?facebook\.com/(?:[^/]+/videos/|watch/?\?v=|reel/)(\d+)"
)
# IDs also appear in page JSON / query params without a clean anchor href.
VIDEO_ID_PATTERNS = [
    VIDEO_URL_RE,
    re.compile(r'"video_id"\s*:\s*"?(\d{6,})'),
    re.compile(r"[?&](?:v|story_fbid|video_id)=(\d{6,})"),
    re.compile(r"/videos/(\d{6,})"),
    re.compile(r"/reel/(\d{6,})"),
]
SHARE_URL_RE = re.compile(r"https?://(?:www\.|m\.)?facebook\.com/share/v/[\w-]+/?")


_VIDEO_ID_COMBINED_RE = re.compile(
    "|".join(f"(?:{p.pattern})" for p in VIDEO_ID_PATTERNS)
)


def extract_video_ids(text: str) -> list[str]:
    """Video IDs in first-seen (newest-first) order, de-duplicated."""
    seen: dict[str, None] = {}
    for m in _VIDEO_ID_COMBINED_RE.finditer(text or ""):
        vid = next(g for g in m.groups() if g)
        seen.setdefault(vid, None)
    return list(seen)
ENGAGEMENT_PREFIX_RE = re.compile(
    r"^\s*(?:[\d,.]+[KMB]?\s+reactions?\s*[·•|-]\s*)?(?:[\d,.]+[KMB]?\s+comments?\s*[·•|-]\s*)?",
    re.IGNORECASE,
)

SCOPES = ["https://www.googleapis.com/auth/youtube"]

# Uploads must land on Phil's channel, never whichever channel the token
# happens to own (Dec 16, 2026: 17 uploads went to Samuel's personal
# channel because no channel was pinned). Hard-fail on mismatch.
EXPECTED_CHANNEL_ID = os.environ.get(
    "EXPECTED_CHANNEL_ID", "UC0ztfGYuHvd1TbU1OaRNlfQ"
)


def clean_title(raw_title: str, upload_date_str: str) -> str:
    title = ENGAGEMENT_PREFIX_RE.sub("", raw_title or "").strip()
    title = re.sub(r"\s*\|\s*Philip Heath.*$", "", title, flags=re.IGNORECASE)
    title = re.sub(r"\s+", " ", title)
    if not title or title.lower().startswith("philip heath on reels"):
        title = "Scripture & Discipleship Teaching"

    suffix = f" ({upload_date_str})" if upload_date_str else ""
    max_body = 100 - len(suffix)
    if len(title) > max_body:
        trimmed = title[:max_body].rsplit(" ", 1)[0].rstrip(" ,;:-.|")
        title = trimmed if len(trimmed) > 20 else title[:max_body]
    return f"{title}{suffix}"


def build_description(info: dict, upload_date_str: str) -> str:
    raw_desc = (info.get("description") or info.get("title") or "").strip()
    raw_desc = ENGAGEMENT_PREFIX_RE.sub("", raw_desc).strip()
    header = (
        f"Originally streamed live on Facebook on {upload_date_str}.\n\n"
        if upload_date_str
        else ""
    )
    footer = (
        '\n\n—\nScripture & Discipleship with Dr. Phil Heath\n'
        'Author of "Treasure and Genius in Genesis" — Available on Amazon and audio platforms.'
    )
    return f"{header}{raw_desc}{footer}".strip()[:4900]


def netscape_to_playwright_cookies(raw_text: str) -> list[dict]:
    cookies = []
    for line in raw_text.splitlines():
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        domain, _, path, secure, expires, name, value = parts[:7]
        cookies.append(
            {
                "name": name,
                "value": value,
                "domain": domain,
                "path": path or "/",
                "secure": secure.upper() == "TRUE",
                "expires": int(expires) if expires.isdigit() and int(expires) > 0 else -1,
            }
        )
    return cookies


def scrape_video_links(cookie_text: str) -> dict[str, str]:
    found: dict[str, str] = {}
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
        )
        if cookie_text.strip():
            pw_cookies = netscape_to_playwright_cookies(cookie_text)
            if pw_cookies:
                context.add_cookies(pw_cookies)
                print(f"Loaded {len(pw_cookies)} Facebook cookies into Playwright.")

        page = context.new_page()
        for page_url in PROFILE_PAGES:
            print(f"Scanning {page_url} ...")
            before = len(found)
            try:
                page.goto(page_url, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(5000)
                # Collect after every scroll: Facebook virtualizes the feed,
                # so links scrolled past leave the DOM. Keep scrolling until
                # several rounds add nothing (older lives are secondary, but
                # three fixed scrolls was far too shallow).
                stale_rounds = 0
                for _ in range(15):
                    hrefs = page.eval_on_selector_all(
                        "a[href]", "els => els.map(e => e.href)"
                    )
                    ids = extract_video_ids("\n".join(hrefs))
                    ids += extract_video_ids(page.content())
                    added = 0
                    for vid in ids:
                        if vid not in found:
                            found[vid] = (
                                "https://www.facebook.com/"
                                f"philip.heath.9212/videos/{vid}"
                            )
                            added += 1
                    stale_rounds = stale_rounds + 1 if added == 0 else 0
                    if stale_rounds >= 3:
                        break
                    page.mouse.wheel(0, 3000)
                    page.wait_for_timeout(1800)
            except Exception as e:
                errors.append(f"{page_url}: {e}")
                print(f"Warning scanning {page_url}: {e}")
            print(f"  {page_url}: +{len(found) - before} new link(s)")

        browser.close()
    print(f"Discovered {len(found)} total video link(s) on profile.")
    if not found:
        # A profile with 32+ tracked videos never legitimately scrapes to zero;
        # zero means expired cookies, a login wall, or a Facebook change.
        # Fail loudly instead of exiting green with "No new videos".
        raise RuntimeError(
            "Scrape found 0 video links - Facebook cookies likely expired "
            f"or login wall hit. Errors: {errors or 'none'}"
        )
    return found


def get_youtube_service(token_json_str: str):
    token_data = json.loads(token_json_str)
    creds = Credentials.from_authorized_user_info(token_data, SCOPES)
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError as exc:
            raise RuntimeError(
                "YouTube OAuth token refresh failed: YOUTUBE_TOKEN_JSON is "
                "expired or revoked (Google Cloud Testing-mode refresh tokens "
                "expire after 7 days; PhilsLives Uploader must be In production, and tokens minted before switching to In production still expire after 7 days). Re-authorize via Cloud Shell using channel-tools/reauth.py --headless "
                "and update the YOUTUBE_TOKEN_JSON GitHub Actions secret."
            ) from exc
    # httplib2 misreads ALL_PROXY (socks) in some environments, causing
    # SSL failures; pin it to the https proxy + system CA when set
    # (same fix as channel-tools/apply.py, PR #5).
    proxy = os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
    if proxy:
        import urllib.parse

        import httplib2
        from google_auth_httplib2 import AuthorizedHttp

        u = urllib.parse.urlparse(proxy)
        proxy_info = httplib2.ProxyInfo(
            httplib2.socks.PROXY_TYPE_HTTP,
            u.hostname,
            u.port,
            proxy_user=urllib.parse.unquote(u.username) if u.username else None,
            proxy_pass=urllib.parse.unquote(u.password) if u.password else None,
        )
        youtube = build(
            "youtube",
            "v3",
            http=AuthorizedHttp(
                creds,
                http=httplib2.Http(
                    proxy_info=proxy_info,
                    ca_certs="/etc/ssl/certs/ca-certificates.crt",
                ),
            ),
        )
    else:
        youtube = build("youtube", "v3", credentials=creds)
    mine = youtube.channels().list(part="id,snippet", mine=True).execute()
    items = mine.get("items") or []
    actual = items[0]["id"] if items else None
    if actual != EXPECTED_CHANNEL_ID:
        title = items[0]["snippet"]["title"] if items else "none"
        raise RuntimeError(
            f"Token channel mismatch: token owns {actual} ({title}), "
            f"expected {EXPECTED_CHANNEL_ID} "
            "(Scripture & Discipleship with Dr. Phil Heath). "
            "Refusing to upload to the wrong channel."
        )
    print(f"Token channel verified: {actual}")
    return youtube, creds


def upload_video_requests(creds, body: dict, mp4_file: Path) -> dict:
    """Resumable upload via requests (httplib2 upload EOFs through some
    egress proxies; requests + system CA worked for channel-tools)."""
    import requests

    if not creds.valid:
        creds.refresh(Request())
    headers = {
        "Authorization": f"Bearer {creds.token}",
        "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Length": str(mp4_file.stat().st_size),
        "X-Upload-Content-Type": "video/mp4",
    }
    verify = "/etc/ssl/certs/ca-certificates.crt"
    init = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos"
        "?uploadType=resumable&part=snippet,status",
        headers=headers,
        json=body,
        verify=verify,
        timeout=60,
    )
    init.raise_for_status()
    session_url = init.headers["Location"]
    total = mp4_file.stat().st_size
    chunk = int(os.environ.get("UPLOAD_CHUNK_MB", "8")) * 1024 * 1024
    sent = 0
    with mp4_file.open("rb") as fh:
        while sent < total:
            data = fh.read(chunk)
            end = sent + len(data) - 1
            resp = requests.put(
                session_url,
                headers={
                    "Content-Length": str(len(data)),
                    "Content-Range": f"bytes {sent}-{end}/{total}",
                },
                data=data,
                verify=verify,
                timeout=300,
            )
            if resp.status_code in (200, 201):
                return resp.json()
            if resp.status_code != 308:
                resp.raise_for_status()
            sent = end + 1
            print(f"  Progress: {int(sent / total * 100)}%")
    raise RuntimeError("Upload ended without a final response")


def is_dead_lettered(entry: dict) -> bool:
    """Dead-lettered entries stay recorded in state (history/archive
    record intact) but are excluded from the work queue. Dec 18, 2026:
    four Nov 12-17, 2026 items whose downloads fail on every URL shape
    (yt-dlp 'No video found') were dead-lettered at the user's direction
    so they stop tripping the fail-loud guard on every run (run #14).
    Clear the flag in state.json to retry one."""
    return bool(entry.get("dead_lettered"))


def select_work_items(known: dict, discovered: dict) -> tuple[list, list]:
    """(new_items, backlog_items): fresh discoveries first, then tracked
    backlog newest-first. Backlog selection must never depend on
    discovery succeeding (run #8, Dec 16 2026: a no-op run uploaded
    nothing despite 20 backlog). Dead-lettered entries are never work
    items, so a run whose only remaining backlog is dead-lettered has
    an empty queue and exits green instead of failing loud."""
    new_items = [(vid, url) for vid, url in discovered.items() if vid not in known]
    backlog_items = [
        (vid, discovered.get(vid) or f"https://www.facebook.com/watch/?v={vid}")
        for vid, entry in sorted(
            known.items(),
            key=lambda kv: kv[1].get("upload_date") or "",
            reverse=True,
        )
        if entry.get("youtube_id") in (None, "", "local_backlog")
        and not is_dead_lettered(entry)
    ]
    return new_items, backlog_items


def main():
    token_json_str = os.environ.get("YOUTUBE_TOKEN_JSON", "").strip()
    if not token_json_str:
        raise RuntimeError("Missing YOUTUBE_TOKEN_JSON secret.")

    cookie_text = os.environ.get("FB_COOKIES_TXT", "")

    if STATE_FILE.exists():
        state = json.loads(STATE_FILE.read_text(encoding="utf-8-sig"))
    else:
        state = {"videos": {}}

    known = state.setdefault("videos", {})

    # Phil uploads in the GUI itself (Dec 21, 2026 decision);
    # adopt anything on the channel that state doesn't know yet, matching
    # dead-lettered "Couldn't copy" records by title. Runs before the
    # Facebook discovery/queue so a scrape failure or empty queue can
    # never block adoption, and an adopted record is never re-uploaded. Privacy is never changed.
    # DRY_RUN=1: report adoption only, write nothing anywhere.
    dry_run = os.environ.get("DRY_RUN") == "1"
    youtube = creds = None
    if os.environ.get("ADOPT_MANUAL_UPLOADS", "1") == "1" or dry_run:
        youtube, creds = get_youtube_service(token_json_str)
        channel_videos = fetch_channel_uploads(youtube)
        report = adopt_manual_uploads(state, channel_videos, dry_run=dry_run)
        for m in report["matched"]:
            print(f"{'Would adopt' if dry_run else 'Adopted'} GUI upload "
                  f"{m['youtube_id']} as Couldn't-copy record {m['key']}: {m['title']}")
        for a in report["adopted"]:
            print(f"{'Would adopt' if dry_run else 'Adopted'} GUI upload "
                  f"{a['youtube_id']} as new record {a['key']}: {a['title']}")
        for amb in report["ambiguous"]:
            print(f"WARNING: GUI upload {amb['youtube_id']} "
                  f"({amb['title']!r}) matches several Couldn't-copy records "
                  f"{amb['candidates']}; left unadopted - add its date to the "
                  "YouTube title/description or resolve in state.json.")
        if report["matched"] or report["adopted"]:
            for line in polish_adopted(youtube, state, report, dry_run=dry_run):
                print(line)
        else:
            print("No GUI uploads to adopt.")
        # Verified playlist membership for the GUI chips (Samuel,
        # Dec 21 2026): record which playlist(s) each video is in.
        # Best-effort: a fetch failure leaves prior state untouched.
        membership_changed = 0
        try:
            membership = fetch_playlist_membership(youtube)
            if dry_run:
                print(f"Playlist membership: {len(membership)} videos in playlists "
                      "(dry run, not recorded).")
            else:
                membership_changed = record_playlist_membership(state, membership)
                print(f"Playlist membership recorded for {len(membership)} videos "
                      f"({membership_changed} entries changed).")
        except Exception as e:
            print(f"WARNING: playlist membership fetch failed: {e}")
        if not dry_run and (report["matched"] or report["adopted"] or membership_changed):
            STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
        if dry_run:
            print("DRY_RUN=1: no state or YouTube writes made; stopping.")
            return


    # SKIP_DISCOVERY=1: re-upload/backlog-only runs (e.g. local batch with
    # no Facebook cookies) skip the profile scrape entirely.
    if os.environ.get("SKIP_DISCOVERY") == "1":
        print("SKIP_DISCOVERY=1: skipping Facebook profile scrape.")
        discovered = {}
    else:
        try:
            discovered = scrape_video_links(cookie_text)
        except Exception as e:
            # Discovery failure must not gate the backlog: tracked
            # backlog uploads proceed regardless. Only fatal when there
            # is no backlog either (nothing else the run could do).
            _, backlog_probe = select_work_items(state.get("videos", {}), {})
            if not backlog_probe:
                raise
            print(
                f"WARNING: discovery failed ({e}); continuing with "
                f"{len(backlog_probe)} backlog item(s) only."
            )
            discovered = {}

    if URLS_FILE.exists():
        for line in URLS_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            m = VIDEO_URL_RE.search(line)
            key = m.group(1) if m else line
            discovered[key] = line

    known = state.setdefault("videos", {})
    new_items, backlog_items = select_work_items(known, discovered)

    # Latest lives first (user priority Dec 16, 2026): new discoveries go
    # ahead of backlog so the batch cap can never starve a fresh live
    # behind archive uploads. Backlog fills the remaining slots.
    work_items = new_items + backlog_items
    if new_items:
        print(f"Newest new video first: {new_items[0][0]}")
    elif known:
        # Not fatal (Phil may not have streamed), but never silent: a run
        # with zero new discoveries is exactly how a missed live hides.
        latest_known = max(
            (e.get("upload_date") or "" for e in known.values()), default=""
        )
        print(
            "WARNING: no new videos discovered; latest tracked upload_date "
            f"is {latest_known or 'unknown'}. If Phil streamed since then, "
            "discovery missed it - check cookies / add the URL to new_urls.txt."
        )

    dead_lettered = [vid for vid, e in known.items() if is_dead_lettered(e)]
    if dead_lettered:
        print(
            f"Dead-lettered (recorded, excluded from queue): "
            f"{len(dead_lettered)} item(s): {', '.join(sorted(dead_lettered))}"
        )

    if not work_items:
        print("No new Facebook videos found and backlog is empty.")
        return

    print(
        f"Backlog: {len(backlog_items)} video(s); new: {len(new_items)}. "
        f"Processing up to {MAX_UPLOADS_PER_RUN}..."
    )
    if youtube is None:
        youtube, creds = get_youtube_service(token_json_str)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        cookies_path = tmp_dir / "fb_cookies.txt"
        has_cookies = bool(cookie_text.strip())
        if has_cookies:
            cookies_path.write_text(cookie_text, encoding="utf-8")

        processed = 0
        for vid, url in work_items:
            if processed >= MAX_UPLOADS_PER_RUN:
                print(f"Batch cap ({MAX_UPLOADS_PER_RUN}) reached; remaining items will run next schedule.")
                break

            out_tpl = str(tmp_dir / f"{vid}.%(ext)s")
            mp4_file = tmp_dir / f"{vid}.mp4"
            info_file = tmp_dir / f"{vid}.info.json"

            # Some archive IDs only resolve under the profile or reel URL
            # shapes, so fall through the known forms before giving up.
            candidate_urls = list(
                dict.fromkeys(
                    [
                        url,
                        f"https://www.facebook.com/philip.heath.9212/videos/{vid}",
                        f"https://www.facebook.com/watch/?v={vid}",
                        f"https://www.facebook.com/reel/{vid}",
                    ]
                )
            )
            downloaded = False
            for candidate in candidate_urls:
                cmd = [
                    "yt-dlp",
                    "--write-info-json",
                    "--merge-output-format", "mp4",
                    "-o", out_tpl,
                    candidate,
                ]
                if has_cookies:
                    cmd.extend(["--cookies", str(cookies_path)])
                # Opt-in for proxied local runs where yt-dlp's bundled CA
                # cannot verify the egress proxy chain. Never set in CI.
                if os.environ.get("YTDLP_NO_CHECK_CERTIFICATES") == "1":
                    cmd.append("--no-check-certificates")
                res = subprocess.run(cmd, check=False)
                if res.returncode == 0 and mp4_file.exists():
                    downloaded = True
                    break

            if not downloaded:
                print(f"Failed to download {vid}; skipping for retry next run.")
                continue

            info = json.loads(info_file.read_text(encoding="utf-8")) if info_file.exists() else {}
            # Share links (new_urls.txt) carry no numeric ID; adopt the real
            # ID yt-dlp resolved so state stays keyed by video ID.
            if not vid.isdigit() and str(info.get("id") or "").isdigit():
                vid = str(info["id"])
            raw_date = info.get("upload_date") or ""
            date_fmt = (
                f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}"
                if len(raw_date) == 8
                else ""
            )

            # Prefer curated metadata already in state (backlog entries
            # carry edited titles/descriptions from Metadata Studio).
            existing = known.get(vid) or {}
            yt_title = (existing.get("title") or "").strip()[:100] or clean_title(
                info.get("title") or info.get("fulltitle") or "", date_fmt
            )
            yt_desc = (existing.get("description") or "").strip() or build_description(
                info, date_fmt
            )

            print(f"Uploading {vid} -> '{yt_title}' ...")
            body = {
                "snippet": {
                    "title": yt_title,
                    "description": yt_desc,
                    "categoryId": "22",
                },
                "status": {
                    "privacyStatus": DEFAULT_PRIVACY,
                    "selfDeclaredMadeForKids": False,
                },
            }
            chunk_mb = int(os.environ.get("UPLOAD_CHUNK_MB", "8"))
            media = MediaFileUpload(
                str(mp4_file), chunksize=chunk_mb * 1024 * 1024, resumable=True
            )
            request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

            response = None
            try:
                if os.environ.get("UPLOAD_TRANSPORT") == "requests":
                    response = upload_video_requests(creds, body, mp4_file)
                else:
                    while response is None:
                        status, response = request.next_chunk()
                        if status:
                            print(f"  Progress: {int(status.progress() * 100)}%")
            except HttpError as e:
                if "uploadLimitExceeded" in str(e) or "quotaExceeded" in str(e):
                    print(
                        "YouTube daily upload limit reached; "
                        "remaining backlog will resume on the next run."
                    )
                    return
                raise

            yt_id = response["id"]
            print(f"  SUCCESS -> https://www.youtube.com/watch?v={yt_id}")

            entry = dict(existing)
            entry.update(
                {
                    "youtube_id": yt_id,
                    "title": yt_title,
                    "description": yt_desc,
                    "uploaded_at": datetime.now(timezone.utc).isoformat(),
                    "last_synced": datetime.now(timezone.utc).strftime(
                        "%Y-%m-%dT%H:%M:%SZ"
                    ),
                    "status": "Draft / Unlisted"
                    if DEFAULT_PRIVACY == "unlisted"
                    else DEFAULT_PRIVACY,
                }
            )
            if date_fmt and not entry.get("upload_date"):
                entry["upload_date"] = date_fmt
            known[vid] = entry
            STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")

            mp4_file.unlink(missing_ok=True)
            info_file.unlink(missing_ok=True)
            processed += 1

        if processed == 0:
            # Work existed but nothing uploaded (e.g. every download
            # failed). Never exit green on that - it is how run #8
            # silently no-oped with 20 backlog waiting.
            raise RuntimeError(
                f"0 of {len(work_items)} work item(s) uploaded "
                f"(new={len(new_items)}, backlog={len(backlog_items)}); "
                "see download failures above."
            )
        print(f"Uploaded {processed} video(s) this run.")


if __name__ == "__main__":
    main()
