"""One-off guarded delete of the Dec 21 GUI test-upload duplicate.

Samuel approved Dec 26, 2026: delete ONLY -e-xS8mff4w ("We are the
righteousness of Christ", GUI test upload, adopted Dec 22), keep the
original sync upload jbpFrUUrpj0. Every guard must pass before the
delete call; any mismatch aborts with nothing deleted. On success the
state entry yt--e-xS8mff4w is removed from ../state.json (the workflow
commits it). Idempotent: if the video and state entry are already gone,
reports so and exits 0.
"""
import json
import re
import sys
import time

from apply import get_service
from common import REPO

DELETE_ID = "-e-xS8mff4w"
KEEP_ID = "jbpFrUUrpj0"
CHANNEL_ID = "UC0ztfGYuHvd1TbU1OaRNlfQ"
EXPECTED_TITLE = "We are the righteousness of Christ"
EXPECTED_DURATION_SEC = 643
STATE_KEY = "yt--e-xS8mff4w"


def duration_sec(iso):
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return None
    h, mi, s = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + s


def fetch(yt, vid):
    resp = yt.videos().list(part="snippet,contentDetails,status", id=vid).execute()
    items = resp.get("items", [])
    return items[0] if items else None


def main():
    yt = get_service(None)
    state_path = REPO / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8-sig"))
    videos = state.get("videos", {})

    target = fetch(yt, DELETE_ID)
    if target is None and STATE_KEY not in videos:
        print(f"{DELETE_ID} already deleted and state entry gone; nothing to do.")
        return
    keep = fetch(yt, KEEP_ID)
    assert keep is not None, f"keep video {KEEP_ID} not found; aborting"
    assert keep["snippet"]["channelId"] == CHANNEL_ID, "keep video channel mismatch"
    assert duration_sec(keep["contentDetails"]["duration"]) == EXPECTED_DURATION_SEC, \
        "keep video duration mismatch"

    if target is not None:
        snip = target["snippet"]
        assert snip["channelId"] == CHANNEL_ID, f"channel {snip['channelId']} != {CHANNEL_ID}"
        assert snip["title"] == EXPECTED_TITLE, f"title {snip['title']!r} != {EXPECTED_TITLE!r}"
        dur = duration_sec(target["contentDetails"]["duration"])
        assert dur == EXPECTED_DURATION_SEC, f"duration {dur} != {EXPECTED_DURATION_SEC}"
        print(f"Guards pass: {DELETE_ID} {snip['title']!r} {dur}s on {CHANNEL_ID}; "
              f"keeping {KEEP_ID}. Deleting...")
        yt.videos().delete(id=DELETE_ID).execute()
        for _ in range(12):  # YouTube list is eventually consistent
            if fetch(yt, DELETE_ID) is None:
                break
            time.sleep(5)
        assert fetch(yt, DELETE_ID) is None, "video still present 60s after delete"
        print(f"Deleted {DELETE_ID}; verified gone. Keep {KEEP_ID} untouched.")
    else:
        print(f"{DELETE_ID} already gone from YouTube; cleaning state only.")

    if STATE_KEY in videos:
        assert videos[STATE_KEY].get("youtube_id") == DELETE_ID
        del videos[STATE_KEY]
        state_path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n",
                              encoding="utf-8")
        print(f"Removed state entry {STATE_KEY}.")
    uploaded = [v for v in videos.values()
                if v.get("youtube_id") not in (None, "", "local_backlog")]
    print(f"State now: {len(videos)} records, {len(uploaded)} uploaded.")


if __name__ == "__main__":
    main()
