import sys, collections, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "channel-tools"))
from common import load_videos, playlists_for, CONFIG

def test_managed_counts_after_dedupe():
    vs = [v for v in load_videos() if v["uploaded"] and v["youtube_id"] != "-e-xS8mff4w"]
    counts = collections.Counter(n for v in vs for n in playlists_for(v))
    assert counts["Romans — Complete"] == 18
    assert counts["Romans 12 — Living the Faith"] == 14
    assert counts["Treasure and Genius in Genesis — Book Readings"] == 6
    assert counts["Leadership"] == 3

def test_new_playlists_unlisted():
    src = (pathlib.Path(__file__).parent.parent / "channel-tools" / "apply.py").read_text()
    assert '"privacyStatus": "unlisted"' in src
    assert '"privacyStatus": "public"' not in src
