"""Guarded: set Book Readings playlist to unlisted (Samuel approved Dec 26, 2026).
Only 'Treasure and Genius in Genesis — Book Readings' on channel
UC0ztfGYuHvd1TbU1OaRNlfQ. Asserts title+channel, updates privacy only,
preserving title/description. Verifies other managed playlists unchanged
(count+privacy) and reports read-only status of two 2020 archive videos.
No other visibility changes, no deletes. Idempotent.
"""
import time
from apply import get_service
from common import CONFIG

CHANNEL_ID = "UC0ztfGYuHvd1TbU1OaRNlfQ"
TARGET = "Treasure and Genius in Genesis — Book Readings"
EXPECTED = {  # name: count
    "Romans — Complete": 18, "Romans 12 — Living the Faith": 14,
    "Leadership": 3, "Teachings": 4, "Archive Teachings (2020)": 3,
    TARGET: 6,
}
CHECK_VIDEOS = ["GA8tu25fy9U", "WAJECi6hl40"]

def playlists(yt):
    out, page = {}, None
    while True:
        r = yt.playlists().list(part="snippet,status,contentDetails", mine=True,
                                maxResults=50, pageToken=page).execute()
        for i in r.get("items", []):
            out[i["snippet"]["title"]] = i
        page = r.get("nextPageToken")
        if not page: break
    return out

def report(pls, label):
    print(f"--- {label} ---")
    for name, exp in EXPECTED.items():
        p = pls.get(name)
        assert p, f"managed playlist missing: {name}"
        cnt = p["contentDetails"]["itemCount"]
        priv = p["status"]["privacyStatus"]
        print(f"  {name}: count={cnt} (expected {exp}) privacy={priv} id={p['id']}")
        assert p["snippet"]["channelId"] == CHANNEL_ID, f"{name} channel mismatch"
        assert cnt == exp, f"{name} count {cnt} != {exp}; aborting"

def main():
    yt = get_service(None)
    pls = playlists(yt)
    report(pls, "before")
    target = pls[TARGET]
    assert target["snippet"]["title"] == TARGET
    if target["status"]["privacyStatus"] == "unlisted":
        print("Already unlisted; nothing to change.")
    else:
        print(f"Setting {TARGET} ({target['id']}) "
              f"{target['status']['privacyStatus']} -> unlisted")
        yt.playlists().update(part="snippet,status", body={
            "id": target["id"],
            "snippet": {"title": TARGET,
                        "description": target["snippet"].get("description", "")},
            "status": {"privacyStatus": "unlisted"},
        }).execute()
        for _ in range(12):
            pls = playlists(yt)
            if pls[TARGET]["status"]["privacyStatus"] == "unlisted": break
            time.sleep(5)
    pls = playlists(yt)
    report(pls, "after")
    assert pls[TARGET]["status"]["privacyStatus"] == "unlisted", "still not unlisted"
    for name in EXPECTED:
        if name != TARGET:
            assert pls[name]["status"]["privacyStatus"] == "unlisted", \
                f"{name} privacy changed unexpectedly: {pls[name]['status']}"
    print("Verified: Book Readings unlisted; other managed playlists unlisted, counts unchanged.")
    # Read-only check of two 2020 archive videos
    for vid in CHECK_VIDEOS:
        r = yt.videos().list(part="snippet,status,contentDetails", id=vid).execute()
        items = r.get("items", [])
        if not items:
            print(f"CHECK {vid}: NOT FOUND via API (deleted or inaccessible)")
        else:
            i = items[0]
            print(f"CHECK {vid}: exists title={i['snippet']['title']!r} "
                  f"channel={i['snippet']['channelId']} "
                  f"privacy={i['status']['privacyStatus']} "
                  f"uploadStatus={i['status'].get('uploadStatus')} "
                  f"duration={i['contentDetails']['duration']}")

if __name__ == "__main__":
    main()
