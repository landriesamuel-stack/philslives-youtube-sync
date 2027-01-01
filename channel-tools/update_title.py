"""Guarded: update one video's title (Samuel approved Jan 1, 2027).

Generic reuse: workflow_dispatch mode=update-title with video_id + new_title.
Asserts the video is on Phil's channel, changes ONLY snippet.title
(description/tags/category/default languages are sent back exactly as
fetched; status and recordingDetails are not sent, so privacy and
recording date are untouched), re-fetches to verify title + privacy +
description/tags/category/recordingDetails unchanged, then patches the
matching state.json entry so a later channel-tools apply cannot revert
the title. Idempotent.
"""
import argparse
import json
import time

from apply import get_service
from common import REPO

CHANNEL_ID = "UC0ztfGYuHvd1TbU1OaRNlfQ"
STATE = REPO / "state.json"
# Snippet fields videos.update accepts; everything else is read-only.
WRITABLE_SNIPPET = ("title", "description", "tags", "categoryId",
                    "defaultLanguage", "defaultAudioLanguage")


def fetch(yt, video_id):
    r = yt.videos().list(part="snippet,status,recordingDetails",
                         id=video_id).execute()
    items = r.get("items", [])
    assert len(items) == 1, f"video {video_id} not found via API"
    return items[0]


def patch_state(video_id, new_title):
    data = json.loads(STATE.read_text(encoding="utf-8-sig"))
    hits = [e for e in data.get("videos", {}).values()
            if e.get("youtube_id") == video_id]
    assert len(hits) == 1, f"state.json entries for {video_id}: {len(hits)}"
    old = hits[0].get("title")
    hits[0]["title"] = new_title
    STATE.write_text(json.dumps(data, indent=2, ensure_ascii=True),
                     encoding="utf-8")
    print(f"state.json title: {old!r} -> {new_title!r}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video-id", required=True)
    ap.add_argument("--new-title", required=True)
    args = ap.parse_args()
    new_title = args.new_title.strip()
    assert new_title and len(new_title) <= 100, "title must be 1-100 chars"
    assert "<" not in new_title and ">" not in new_title, "no angle brackets"

    yt = get_service(None)
    before = fetch(yt, args.video_id)
    snip = before["snippet"]
    assert snip["channelId"] == CHANNEL_ID, \
        f"channel mismatch: {snip['channelId']} != {CHANNEL_ID}"
    privacy = before["status"]["privacyStatus"]
    print(f"before: title={snip['title']!r} privacy={privacy} "
          f"channel={snip['channelId']}")

    if snip["title"] == new_title:
        print("Title already set; nothing to change on YouTube.")
    else:
        body_snippet = {k: snip[k] for k in WRITABLE_SNIPPET if k in snip}
        body_snippet["title"] = new_title
        yt.videos().update(part="snippet",
                           body={"id": args.video_id,
                                 "snippet": body_snippet}).execute()
        print(f"updated title -> {new_title!r}")

    after = None
    for _ in range(12):
        after = fetch(yt, args.video_id)
        if after["snippet"]["title"] == new_title:
            break
        time.sleep(5)
    assert after["snippet"]["title"] == new_title, \
        f"title still {after['snippet']['title']!r}"
    assert after["status"]["privacyStatus"] == privacy, "privacy changed"
    for k in ("description", "tags", "categoryId"):
        assert after["snippet"].get(k) == snip.get(k), f"{k} changed"
    assert after.get("recordingDetails") == before.get("recordingDetails"), \
        "recordingDetails changed"
    print(f"verified: title={after['snippet']['title']!r} "
          f"privacy={after['status']['privacyStatus']} "
          f"description/tags/category/recordingDetails unchanged")
    patch_state(args.video_id, new_title)


if __name__ == "__main__":
    main()
