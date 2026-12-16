"""Apply the plan via YouTube Data API v3. DRY-RUN BY DEFAULT.

Nothing is written unless BOTH flags are given:
    python3 apply.py --apply --i-understand-this-writes-to-youtube

Credentials: pass --token-file PATH to an OAuth token JSON for the channel
account (scripturediscipleshipministry@gmail.com), or set YOUTUBE_TOKEN_JSON.
The token needs scope https://www.googleapis.com/auth/youtube (full manage).
The existing pipeline token only has youtube.upload, which is NOT enough for
videos.update / playlists / channels.update — re-consent once with the wider
scope before first use. This script never prints token contents.

What it does, in order (each step skippable):
  1. videos.update   — normalized title/description/tags/category (privacy untouched)
  2. thumbnails.set  — generated thumbnails (channel must be phone-verified)
  3. playlists       — create series playlists if missing, add videos in date order
  4. channels.update — channel description + keywords incl. book (see README
                       for what the API cannot do: About links, layout, end screens)
"""
import argparse
import json
import os
import sys

from common import CONFIG, HERE, classify, load_videos, normalized_description, normalized_title, tags_for

SCOPES = ["https://www.googleapis.com/auth/youtube"]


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
    return build("youtube", "v3", credentials=creds)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--i-understand-this-writes-to-youtube", action="store_true")
    ap.add_argument("--token-file")
    ap.add_argument("--skip", default="", help="comma list: metadata,thumbnails,playlists,channel")
    args = ap.parse_args()
    write = args.apply and args.i_understand_this_writes_to_youtube
    skip = {s.strip() for s in args.skip.split(",") if s.strip()}

    videos = [v for v in load_videos() if v["uploaded"]]
    print(f"{'APPLYING' if write else 'DRY RUN'}: {len(videos)} uploaded videos")
    if not write:
        for v in videos:
            print(f"  would update {v['youtube_id']} [{classify(v)['name']}] {normalized_title(v)[:70]}")
        print("Re-run with --apply --i-understand-this-writes-to-youtube to write.")
        return

    from googleapiclient.http import MediaFileUpload

    yt = get_service(args.token_file)

    if "metadata" not in skip:
        for v in videos:
            current = yt.videos().list(part="snippet,status", id=v["youtube_id"]).execute()
            if not current.get("items"):
                print(f"  !! {v['youtube_id']} not found, skipping")
                continue
            snippet = current["items"][0]["snippet"]
            snippet.update(title=normalized_title(v), description=normalized_description(v),
                           tags=tags_for(v), categoryId=CONFIG["category_id"])
            yt.videos().update(part="snippet", body={"id": v["youtube_id"], "snippet": snippet}).execute()
            print(f"  metadata ok {v['youtube_id']}")

    if "thumbnails" not in skip:
        for v in videos:
            path = HERE / "thumbnails" / f"{v['youtube_id']}.jpg"
            if not path.exists():
                print(f"  !! no thumbnail for {v['youtube_id']} (run make_thumbnails.py)")
                continue
            yt.thumbnails().set(videoId=v["youtube_id"],
                                media_body=MediaFileUpload(str(path), mimetype="image/jpeg")).execute()
            print(f"  thumbnail ok {v['youtube_id']}")

    if "playlists" not in skip:
        existing = {}
        resp = yt.playlists().list(part="snippet", mine=True, maxResults=50).execute()
        for item in resp.get("items", []):
            existing[item["snippet"]["title"]] = item["id"]
        for v in videos:  # already date-ordered
            name = classify(v)["name"]
            if name not in existing:
                created = yt.playlists().insert(part="snippet,status", body={
                    "snippet": {"title": name, "description":
                                f"{name} — {CONFIG['channel_name']}. "
                                f"Book: \"{CONFIG['book']['title']}\" {CONFIG['book']['url']}"},
                    "status": {"privacyStatus": "public"},
                }).execute()
                existing[name] = created["id"]
                print(f"  playlist created: {name}")
            items = yt.playlistItems().list(part="contentDetails", playlistId=existing[name],
                                            maxResults=50).execute()
            if v["youtube_id"] not in {i["contentDetails"]["videoId"] for i in items.get("items", [])}:
                yt.playlistItems().insert(part="snippet", body={"snippet": {
                    "playlistId": existing[name],
                    "resourceId": {"kind": "youtube#video", "videoId": v["youtube_id"]},
                }}).execute()
                print(f"  added {v['youtube_id']} -> {name}")

    if "channel" not in skip:
        mine = yt.channels().list(part="snippet,brandingSettings", mine=True).execute()["items"][0]
        book = CONFIG["book"]
        mine["snippet"]["description"] = (
            f"{CONFIG['channel_name']} — Bible teaching and discipleship with Dr. Phil Heath.\n\n"
            f"📖 \"{book['title']}\" by Dr. Phil Heath: {book['url']}\n"
            "Available on Amazon and audio platforms.\n\n"
            "New teachings are archived here from Facebook Live."
        )
        mine.setdefault("brandingSettings", {}).setdefault("channel", {})["keywords"] = (
            '"Phil Heath" "Scripture and Discipleship" "Bible teaching" discipleship '
            '"Treasure and Genius in Genesis" Genesis Romans leadership'
        )
        yt.channels().update(part="snippet,brandingSettings", body=mine).execute()
        print("  channel description + keywords ok (About links/banner are manual — see README)")

    print("Done. Re-running is safe: every step is idempotent.")


if __name__ == "__main__":
    main()
