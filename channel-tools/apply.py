"""Apply the plan via YouTube Data API v3. DRY-RUN BY DEFAULT.

Nothing is written unless BOTH flags are given:
    python3 apply.py --apply --i-understand-this-writes-to-youtube

Credentials: YOUTUBE_TOKEN_JSON environment variable only in normal use —
the channel-tools GitHub Actions workflow supplies it from Actions secrets,
so no token file ever sits on a PC. (--token-file remains as a break-glass
fallback for Muse's off-PC runs.) The token needs scope
https://www.googleapis.com/auth/youtube (full manage). This script never
prints token contents.

What it does, in order (each step skippable):
  1. videos.update   — normalized title/description/tags/category plus
                       recordingDetails.recordingDate = Facebook live date
                       from state.json upload_date (publishedAt fallback for
                       manual uploads; privacy untouched)
  2. thumbnails.set  — generated thumbnails (channel must be phone-verified)
  3. playlists       — create series playlists if missing, add videos in date order
  4. channelBanners.insert + channels.update — upload the generated
     2560x1440 banner, set brandingSettings.image.bannerExternalUrl, plus
     channel description + keywords incl. book
  5. watermarks.set  — square transparent cross/serpent watermark (optional)
Profile picture/avatar has NO YouTube Data API endpoint (Studio-only).
See README for other manual items: About links, layout, end screens.
"""
import argparse
import json
import os
import sys

from common import CONFIG, HERE, classify, load_videos, playlists_for, normalized_description, normalized_title, recording_date, tags_for

SCOPES = ["https://www.googleapis.com/auth/youtube"]

BANNER_PATH = HERE / CONFIG.get("branding", {}).get("banner_path", "samples/banner-mock.jpg")
WATERMARK_PATH = HERE / CONFIG.get("branding", {}).get("watermark_path", "samples/watermark.png")
# channelBanners.insert: 16:9, >=2048x1152 (2560x1440 recommended), <=6MiB, JPEG/PNG.
BANNER_MAX_BYTES = 6 * 1024 * 1024
# watermarks.set: square recommended 150-1920px, <=10MB, JPEG/PNG.
WATERMARK_MAX_BYTES = 10 * 1024 * 1024


def validate_image(path, *, max_bytes, min_size=None, exact_size=None, square=False):
    """Fail loudly before any write if an asset cannot be accepted."""
    path = _as_path(path)
    if not path.exists():
        raise FileNotFoundError(f"{path} missing (run make_banner.py / make_watermark.py)")
    size = path.stat().st_size
    if size > max_bytes:
        raise ValueError(f"{path.name} is {size} bytes, limit is {max_bytes}")
    try:
        from PIL import Image
        with Image.open(path) as img:
            dims = img.size
    except ImportError:
        return None  # Pillow optional; size check above still applied
    if exact_size and dims != exact_size:
        raise ValueError(f"{path.name} is {dims[0]}x{dims[1]}, expected {exact_size[0]}x{exact_size[1]}")
    if min_size and (dims[0] < min_size[0] or dims[1] < min_size[1]):
        raise ValueError(f"{path.name} is {dims[0]}x{dims[1]}, minimum is {min_size[0]}x{min_size[1]}")
    if square and dims[0] != dims[1]:
        raise ValueError(f"{path.name} is {dims[0]}x{dims[1]}, watermark must be square")
    return dims


def _as_path(path):
    from pathlib import Path
    return Path(path)


def upload_banner(yt, channel_id, banner_path=BANNER_PATH, media_factory=None):
    """channelBanners.insert -> returned url for bannerExternalUrl.

    Idempotent-ish: re-running re-uploads the same generated image and
    re-sets the same banner (new opaque URL, same visual result, 50 units).
    Skip with --skip banner to avoid the quota on metadata-only re-runs.
    """
    validate_image(banner_path, max_bytes=BANNER_MAX_BYTES, exact_size=(2560, 1440))
    if media_factory is None:
        from googleapiclient.http import MediaFileUpload

        media_factory = MediaFileUpload
    resp = yt.channelBanners().insert(
        channelId=channel_id,
        media_body=media_factory(str(banner_path), mimetype="image/jpeg"),
    ).execute()
    url = resp.get("url")
    if not url:
        raise RuntimeError(f"channelBanners.insert returned no url: {resp!r}")
    return url


def apply_watermark(yt, channel_id, watermark_path=WATERMARK_PATH, media_factory=None):
    """watermarks.set with the cross/serpent PNG; links to the channel itself.

    Timing from config branding.watermark_timing (default offsetFromStart 0,
    no durationMs = shown for the whole video). Re-running replaces the
    watermark with the same image (idempotent result, 50 units).
    """
    validate_image(watermark_path, max_bytes=WATERMARK_MAX_BYTES, square=True)
    if media_factory is None:
        from googleapiclient.http import MediaFileUpload

        media_factory = MediaFileUpload
    timing = dict(CONFIG.get("branding", {}).get(
        "watermark_timing", {"type": "offsetFromStart", "offsetMs": 0}))
    return yt.watermarks().set(
        channelId=channel_id,
        body={"timing": timing, "targetChannelId": channel_id},
        media_body=media_factory(str(watermark_path), mimetype="image/png"),
    ).execute()


def get_service(token_file):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    raw = open(token_file).read() if token_file else os.environ.get("YOUTUBE_TOKEN_JSON", "")
    if not raw.strip():
        sys.exit("No credentials: pass --token-file or set YOUTUBE_TOKEN_JSON.")
    creds = Credentials.from_authorized_user_info(json.loads(raw), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
    # httplib2 misreads ALL_PROXY (socks) in some environments, causing SSL
    # WRONG_VERSION_NUMBER; pin it to the https proxy explicitly when set.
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
        return build(
            "youtube", "v3",
            http=AuthorizedHttp(
                creds,
                http=httplib2.Http(
                    proxy_info=proxy_info,
                    ca_certs="/etc/ssl/certs/ca-certificates.crt",
                ),
            ),
        )
    return build("youtube", "v3", credentials=creds)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--i-understand-this-writes-to-youtube", action="store_true")
    ap.add_argument("--token-file")
    ap.add_argument("--skip", default="", help="comma list: metadata,thumbnails,playlists,channel,banner,watermark")
    args = ap.parse_args()
    write = args.apply and args.i_understand_this_writes_to_youtube
    skip = {s.strip() for s in args.skip.split(",") if s.strip()}

    videos = [v for v in load_videos() if v["uploaded"]]
    print(f"{'APPLYING' if write else 'DRY RUN'}: {len(videos)} uploaded videos")
    if not write:
        for v in videos:
            print(f"  would update {v['youtube_id']} [{', '.join(playlists_for(v))}] "
                  f"recordingDate={recording_date(v) or 'MISSING (publishedAt fallback at apply)'} "
                  f"{normalized_title(v)[:70]}")
        if "banner" not in skip:
            print(f"  would upload banner {BANNER_PATH} via channelBanners.insert, "
                  "then channels.update brandingSettings.image.bannerExternalUrl")
        if "watermark" not in skip:
            print(f"  would set watermark {WATERMARK_PATH} via watermarks.set")
        print("  profile picture: no API exists (Studio-only manual upload)")
        print("Re-run with --apply --i-understand-this-writes-to-youtube to write.")
        return

    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    yt = get_service(args.token_file)

    if "metadata" not in skip:
        for v in videos:
            current = yt.videos().list(
                part="snippet,status,recordingDetails", id=v["youtube_id"]).execute()
            if not current.get("items"):
                print(f"  !! {v['youtube_id']} not found, skipping")
                continue
            item = current["items"][0]
            snippet = item["snippet"]
            snippet.update(title=normalized_title(v), description=normalized_description(v),
                           tags=tags_for(v), categoryId=CONFIG["category_id"])
            # Created date = Facebook live date (state.json upload_date).
            # Manual uploads absent from state fall back to publishedAt.
            rec_date = recording_date(v, published_at=snippet.get("publishedAt"))
            body = {"id": v["youtube_id"], "snippet": snippet}
            part = "snippet"
            if rec_date:
                details = dict(item.get("recordingDetails") or {})
                details["recordingDate"] = rec_date
                body["recordingDetails"] = details
                part = "snippet,recordingDetails"
            else:
                print(f"  !! {v['youtube_id']} no Facebook date or publishedAt; "
                      "recordingDate left unset")
            try:
                yt.videos().update(part=part, body=body).execute()
                print(f"  metadata ok {v['youtube_id']} recordingDate={rec_date}")
            except HttpError as e:
                print(f"  !! metadata failed {v['youtube_id']}: {e.resp.status} {e._get_reason() if hasattr(e,'_get_reason') else ''}")

        # Manual uploads (on channel, absent from state.json): no Facebook
        # date exists, so recordingDate falls back to YouTube publishedAt.
        # recordingDetails-only update; their titles/descriptions untouched.
        try:
            ch = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]
            uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
            known = {v["youtube_id"] for v in videos}
            page = None
            while True:
                resp = yt.playlistItems().list(
                    part="contentDetails,snippet", playlistId=uploads,
                    maxResults=50, pageToken=page).execute()
                for item in resp.get("items", []):
                    vid = item["contentDetails"]["videoId"]
                    if vid in known:
                        continue
                    published = item["snippet"].get("publishedAt")
                    rec_date = recording_date({}, published_at=published)
                    if not rec_date:
                        print(f"  !! manual {vid} no publishedAt; recordingDate left unset")
                        continue
                    cur = yt.videos().list(part="recordingDetails", id=vid).execute()
                    details = {}
                    if cur.get("items"):
                        details = dict(cur["items"][0].get("recordingDetails") or {})
                    if details.get("recordingDate", "")[:10] == rec_date[:10]:
                        print(f"  manual {vid} recordingDate already {rec_date[:10]}")
                        continue
                    details["recordingDate"] = rec_date
                    try:
                        yt.videos().update(part="recordingDetails", body={
                            "id": vid, "recordingDetails": details}).execute()
                        print(f"  manual {vid} recordingDate={rec_date} (publishedAt fallback)")
                    except HttpError as e:
                        print(f"  !! manual {vid} recordingDate failed: {e.resp.status}")
                page = resp.get("nextPageToken")
                if not page:
                    break
        except HttpError as e:
            print(f"  !! manual-upload recordingDate pass failed: {e.resp.status}")

    if "thumbnails" not in skip:
        for v in videos:
            path = HERE / "thumbnails" / f"{v['youtube_id']}.jpg"
            if not path.exists():
                print(f"  !! no thumbnail for {v['youtube_id']} (run make_thumbnails.py)")
                continue
            try:
                yt.thumbnails().set(videoId=v["youtube_id"],
                                    media_body=MediaFileUpload(str(path), mimetype="image/jpeg")).execute()
                print(f"  thumbnail ok {v['youtube_id']}")
            except HttpError as e:
                print(f"  !! thumbnail failed {v['youtube_id']}: {e.resp.status}")

    if "playlists" not in skip:
        # Reconcile MANAGED playlists (config series) to classified
        # membership: create missing ones UNLISTED (channel is staged),
        # add missing videos, remove videos that no longer classify there.
        # Unmanaged playlists (e.g. Phil's manual "Romans highlights")
        # are never touched. Video privacy is never changed here.
        managed = [s["name"] for s in CONFIG["series"]]
        existing, page = {}, None
        while True:
            resp = yt.playlists().list(part="snippet,status", mine=True,
                                       maxResults=50, pageToken=page).execute()
            for item in resp.get("items", []):
                existing[item["snippet"]["title"]] = item
            page = resp.get("nextPageToken")
            if not page:
                break
        for name in managed:
            if name not in existing:
                created = yt.playlists().insert(part="snippet,status", body={
                    "snippet": {"title": name, "description":
                                f"{name} — {CONFIG['channel_name']}. "
                                f"Book: \"{CONFIG['book']['title']}\" {CONFIG['book']['url']}"},
                    "status": {"privacyStatus": "unlisted"},
                }).execute()
                existing[name] = created
                print(f"  playlist created (unlisted): {name}")
        desired = {name: [] for name in managed}
        for v in videos:  # date-ordered
            for name in playlists_for(v):
                desired[name].append(v["youtube_id"])
        for name in managed:
            pid = existing[name]["id"]
            items, page = [], None
            while True:
                try:
                    resp = yt.playlistItems().list(
                        part="contentDetails", playlistId=pid,
                        maxResults=50, pageToken=page).execute()
                except HttpError:
                    break  # empty/new playlist lists as 404
                items += resp.get("items", [])
                page = resp.get("nextPageToken")
                if not page:
                    break
            current = {i["contentDetails"]["videoId"]: i["id"] for i in items}
            for vid in desired[name]:
                if vid not in current:
                    try:
                        yt.playlistItems().insert(part="snippet", body={"snippet": {
                            "playlistId": pid,
                            "resourceId": {"kind": "youtube#video", "videoId": vid},
                        }}).execute()
                        print(f"  added {vid} -> {name}")
                    except HttpError as e:
                        print(f"  !! playlist add failed {vid} -> {name}: {e.resp.status}")
            for vid, item_id in current.items():
                if vid not in desired[name]:
                    try:
                        yt.playlistItems().delete(id=item_id).execute()
                        print(f"  removed {vid} from {name} (no longer classifies there)")
                    except HttpError as e:
                        print(f"  !! playlist remove failed {vid} from {name}: {e.resp.status}")
            print(f"  playlist {name}: {len(desired[name])} videos desired, "
                  f"privacy={existing[name].get('status', {}).get('privacyStatus')}")

    if "channel" not in skip or "banner" not in skip or "watermark" not in skip:
        mine = yt.channels().list(part="snippet,brandingSettings", mine=True).execute()["items"][0]
        channel_id = mine["id"]
    if "channel" not in skip or "banner" not in skip:
        book = CONFIG["book"]
        if "banner" not in skip:
            banner_url = upload_banner(yt, channel_id, media_factory=MediaFileUpload)
            mine.setdefault("brandingSettings", {}).setdefault("image", {})[
                "bannerExternalUrl"] = banner_url
            print("  banner uploaded via channelBanners.insert")
        if "channel" not in skip:
            mine.setdefault("brandingSettings", {}).setdefault("channel", {})["description"] = (
                f"{CONFIG['channel_name']} — Bible teaching and discipleship with Dr. Phil Heath.\n\n"
                f"📖 \"{book['title']}\" by Dr. Phil Heath: {book['url']}\n"
                "Available on Amazon and audio platforms.\n\n"
                "New teachings are archived here from Facebook Live."
            )
            mine.setdefault("brandingSettings", {}).setdefault("channel", {})["keywords"] = (
                '"Phil Heath" "Scripture and Discipleship" "Bible teaching" discipleship '
                '"Treasure and Genius in Genesis" Genesis Romans leadership'
            )
        # brandingSettings cannot be combined with other parts
        yt.channels().update(part="brandingSettings",
                             body={"id": channel_id,
                                   "brandingSettings": mine.get("brandingSettings", {})}).execute()
        print("  channel update ok (description/keywords/banner as selected; About links/profile pic are manual — see README)")

    if "watermark" not in skip:
        apply_watermark(yt, channel_id, media_factory=MediaFileUpload)
        print("  watermark ok via watermarks.set")

    print("Done. Re-running is safe: every step is idempotent "
          "(banner/watermark re-upload the same generated images).")


if __name__ == "__main__":
    main()
