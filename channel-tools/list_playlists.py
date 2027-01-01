"""Read-only: list the channel's playlists (Samuel asked Jan 1, 2027).

Generic reuse: workflow_dispatch mode=list-playlists.
playlists.list(mine=True) only — no writes of any kind. Asserts every
playlist belongs to Phil's channel, prints name, privacy, video count
and ID, one per line, plus a JSON summary line for parsing.
"""
import json

from apply import get_service

CHANNEL_ID = "UC0ztfGYuHvd1TbU1OaRNlfQ"


def main():
    yt = get_service(None)
    playlists = []
    page = None
    while True:
        resp = yt.playlists().list(
            part="snippet,status,contentDetails", mine=True,
            maxResults=50, pageToken=page).execute()
        playlists.extend(resp.get("items", []))
        page = resp.get("nextPageToken")
        if not page:
            break
    rows = []
    for p in playlists:
        snip = p.get("snippet", {})
        assert snip.get("channelId") == CHANNEL_ID, \
            f"channel mismatch: {snip.get('channelId')} != {CHANNEL_ID}"
        row = {
            "id": p["id"],
            "title": snip.get("title"),
            "privacy": p.get("status", {}).get("privacyStatus"),
            "itemCount": p.get("contentDetails", {}).get("itemCount"),
        }
        rows.append(row)
        print(f"playlist: title={row['title']!r} privacy={row['privacy']} "
              f"videos={row['itemCount']} id={row['id']}")
    print(f"total playlists: {len(rows)}")
    print("PLAYLISTS_JSON=" + json.dumps(rows))


if __name__ == "__main__":
    main()
