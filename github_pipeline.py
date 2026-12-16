import json
import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload
from playwright.sync_api import sync_playwright

MAX_UPLOADS_PER_RUN = int(os.environ.get("MAX_UPLOADS_PER_RUN", "5"))
# Uploads stay unlisted until reviewed in Metadata Studio, regardless of
# the workflow env (which still says public).
DEFAULT_PRIVACY = "unlisted"

REPO_ROOT = Path(__file__).resolve().parent
STATE_FILE = REPO_ROOT / "state.json"
URLS_FILE = REPO_ROOT / "new_urls.txt"

PROFILE_PAGES = [
    "https://www.facebook.com/philip.heath.9212/videos",
    "https://www.facebook.com/philip.heath.9212/reels/",
]

VIDEO_URL_RE = re.compile(
    r"https?://(?:www\.|m\.)?facebook\.com/(?:[^/]+/videos/|watch/?\?v=|reel/)(\d+)"
)
ENGAGEMENT_PREFIX_RE = re.compile(
    r"^\s*(?:[\d,.]+[KMB]?\s+reactions?\s*[·•|-]\s*)?(?:[\d,.]+[KMB]?\s+comments?\s*[·•|-]\s*)?",
    re.IGNORECASE,
)

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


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
            try:
                page.goto(page_url, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(5000)
                for _ in range(3):
                    page.mouse.wheel(0, 2500)
                    page.wait_for_timeout(1500)

                hrefs = page.eval_on_selector_all(
                    "a[href]", "els => els.map(e => e.href)"
                )
                for href in hrefs:
                    m = VIDEO_URL_RE.search(href)
                    if m:
                        vid = m.group(1)
                        found[vid] = f"https://www.facebook.com/watch/?v={vid}"
            except Exception as e:
                errors.append(f"{page_url}: {e}")
                print(f"Warning scanning {page_url}: {e}")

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
        creds.refresh(Request())
    return build("youtube", "v3", credentials=creds)


def main():
    token_json_str = os.environ.get("YOUTUBE_TOKEN_JSON", "").strip()
    if not token_json_str:
        raise RuntimeError("Missing YOUTUBE_TOKEN_JSON secret.")

    cookie_text = os.environ.get("FB_COOKIES_TXT", "")

    if STATE_FILE.exists():
        state = json.loads(STATE_FILE.read_text(encoding="utf-8-sig"))
    else:
        state = {"videos": {}}

    discovered = scrape_video_links(cookie_text)

    if URLS_FILE.exists():
        for line in URLS_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            m = VIDEO_URL_RE.search(line)
            key = m.group(1) if m else line
            discovered[key] = line

    known = state.setdefault("videos", {})
    new_items = [(vid, url) for vid, url in discovered.items() if vid not in known]

    # Backlog entries already tracked in state but never uploaded.
    # Process oldest first, ahead of newly discovered videos, so the
    # archive drains instead of sitting at local_backlog forever.
    backlog_items = [
        (vid, discovered.get(vid) or f"https://www.facebook.com/watch/?v={vid}")
        for vid, entry in sorted(
            known.items(), key=lambda kv: kv[1].get("upload_date") or ""
        )
        if entry.get("youtube_id") in (None, "", "local_backlog")
    ]

    work_items = backlog_items + new_items

    if not work_items:
        print("No new Facebook videos found and backlog is empty.")
        return

    print(
        f"Backlog: {len(backlog_items)} video(s); new: {len(new_items)}. "
        f"Processing up to {MAX_UPLOADS_PER_RUN}..."
    )
    youtube = get_youtube_service(token_json_str)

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
                res = subprocess.run(cmd, check=False)
                if res.returncode == 0 and mp4_file.exists():
                    downloaded = True
                    break

            if not downloaded:
                print(f"Failed to download {vid}; skipping for retry next run.")
                continue

            info = json.loads(info_file.read_text(encoding="utf-8")) if info_file.exists() else {}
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
            media = MediaFileUpload(str(mp4_file), chunksize=8 * 1024 * 1024, resumable=True)
            request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

            response = None
            try:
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


if __name__ == "__main__":
    main()
