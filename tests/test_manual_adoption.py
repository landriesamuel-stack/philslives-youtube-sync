"""Offline tests for Phil's GUI upload adoption (no network).

Run: python -m pytest tests/test_manual_adoption.py
"""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from manual_adoption import (
    adopt_manual_uploads,
    fetch_channel_uploads,
    fetch_playlist_membership,
    match_dead_lettered,
    normalize_title,
    polish_adopted,
    record_playlist_membership,
)

NOW = "2026-12-22T02:30:00Z"


def dead_state():
    return {"videos": {
        "2291817114999634": {
            "youtube_id": "local_backlog", "title": "Part II: Where there is no vision.",
            "description": "curated", "upload_date": "2026-11-17",
            "status": "Dead-lettered", "dead_lettered": True,
            "dead_letter_reason": "no video found", "dead_letter_date": "2026-12-18",
        },
        "111": {"youtube_id": "known123", "title": "Already there",
                "upload_date": "2026-12-01", "status": "Draft / Unlisted"},
    }}


def manual(yt_id="philUpload1", title="Part II: Where there is no vision",
           privacy="unlisted", **kw):
    v = {"youtube_id": yt_id, "title": title, "description": "",
         "published_at": "2026-12-22T01:00:00Z", "privacy": privacy}
    v.update(kw)
    return v


def test_normalize_title_ignores_case_punctuation_and_date_suffix():
    assert normalize_title('Part II: Where there is no vision.') == \
        normalize_title("part ii where there is no vision (2026-11-17)")
    assert normalize_title("“Tree of Life” — Trees") == "tree of life trees"


def test_match_clears_dead_letter_and_keeps_curated_metadata():
    state = dead_state()
    report = adopt_manual_uploads(state, [manual()], now=NOW)
    assert [m["key"] for m in report["matched"]] == ["2291817114999634"]
    entry = state["videos"]["2291817114999634"]
    assert entry["youtube_id"] == "philUpload1"
    assert not entry.get("dead_lettered")
    assert "dead_letter_reason" not in entry and "dead_letter_date" not in entry
    assert entry["title"].endswith("vision.") and entry["description"] == "curated"
    assert entry["upload_date"] == "2026-11-17"
    assert entry["status"] == "Draft / Unlisted"
    assert entry["source"] == "gui_upload"


def test_privacy_is_recorded_never_flipped():
    state = dead_state()
    adopt_manual_uploads(state, [manual(privacy="public")], now=NOW)
    assert state["videos"]["2291817114999634"]["status"] == "Manual upload (public)"


def test_unmatched_upload_adopted_as_new_record():
    state = dead_state()
    report = adopt_manual_uploads(
        state, [manual(yt_id="newOne", title="A brand new teaching",
                       duration_sec=600)], now=NOW)
    assert [a["key"] for a in report["adopted"]] == ["yt-newOne"]
    entry = state["videos"]["yt-newOne"]
    assert entry["youtube_id"] == "newOne"
    assert entry["upload_date"] == "2026-12-22"
    assert entry["duration_sec"] == 600


def test_idempotent_known_and_second_run():
    state = dead_state()
    adopt_manual_uploads(state, [manual()], now=NOW)
    snapshot = copy.deepcopy(state)
    report = adopt_manual_uploads(
        state, [manual(), manual(yt_id="known123", title="Already there")], now=NOW)
    assert report["matched"] == [] and report["adopted"] == []
    assert sorted(report["skipped_known"]) == ["known123", "philUpload1"]
    assert state == snapshot


def test_dry_run_reports_without_mutating():
    state = dead_state()
    snapshot = copy.deepcopy(state)
    report = adopt_manual_uploads(state, [manual()], dry_run=True, now=NOW)
    assert len(report["matched"]) == 1
    assert state == snapshot


def test_ambiguous_title_needs_date_to_disambiguate():
    state = dead_state()
    state["videos"]["222"] = {
        "youtube_id": "local_backlog", "title": "Part II: Where there is no vision.",
        "upload_date": "2026-11-10", "dead_lettered": True,
    }
    key, ambiguous = match_dead_lettered(state["videos"], manual())
    assert key is None and sorted(ambiguous) == ["222", "2291817114999634"]
    report = adopt_manual_uploads(state, [manual()], now=NOW)
    assert report["matched"] == [] and len(report["ambiguous"]) == 1
    # A declared date singles one out.
    key, ambiguous = match_dead_lettered(
        state["videos"], manual(description="Originally 2026-11-17"))
    assert key == "2291817114999634" and ambiguous == []


class _Req:
    def __init__(self, resp):
        self.resp = resp

    def execute(self):
        return self.resp


class FakeYouTube:
    """Minimal uploads-playlist + polish surface; records every write."""

    def __init__(self):
        self.writes = []

    def channels(self):
        outer = self

        class C:
            def list(self, **kw):
                return _Req({"items": [{"contentDetails": {
                    "relatedPlaylists": {"uploads": "UUuploads"}}}]})
        return C()

    def playlistItems(self):
        outer = self

        class P:
            def list(self, **kw):
                if kw["playlistId"] == "UUuploads":
                    return _Req({"items": [
                        {"contentDetails": {"videoId": "philUpload1"}}]})
                return _Req({"items": []})

            def insert(self, **kw):
                outer.writes.append(("playlistItems.insert", kw))
                return _Req({})
        return P()

    def videos(self):
        outer = self

        class V:
            def list(self, **kw):
                if "contentDetails" in kw.get("part", ""):
                    return _Req({"items": [{
                        "id": "philUpload1",
                        "snippet": {"title": "Part II: Where there is no vision",
                                    "description": "", "publishedAt": "2026-12-22T01:00:00Z"},
                        "status": {"privacyStatus": "unlisted"},
                        "contentDetails": {"duration": "PT12M4S"},
                    }]})
                return _Req({"items": [{"snippet": {"title": "x", "description": ""},
                                         "recordingDetails": {}}]})

            def update(self, **kw):
                outer.writes.append(("videos.update", kw))
                return _Req({})
        return V()

    def playlists(self):
        class P:
            def list(self, **kw):
                return _Req({"items": [
                    {"id": "PLleadership", "snippet": {"title": "Leadership"}}]})
        return P()

    def thumbnails(self):
        outer = self

        class T:
            def set(self, **kw):
                outer.writes.append(("thumbnails.set", kw))
                return _Req({})
        return T()


def test_fetch_channel_uploads_shape():
    videos = fetch_channel_uploads(FakeYouTube())
    assert videos == [{
        "youtube_id": "philUpload1",
        "title": "Part II: Where there is no vision",
        "description": "",
        "published_at": "2026-12-22T01:00:00Z",
        "privacy": "unlisted",
        "duration_sec": 724,
    }]


def test_polish_never_sends_privacy_and_joins_existing_playlist():
    state = dead_state()
    report = adopt_manual_uploads(state, [manual()], now=NOW)
    yt = FakeYouTube()
    lines = polish_adopted(yt, state, report, media_factory=lambda *a, **k: object())
    updates = [kw for name, kw in yt.writes if name == "videos.update"]
    assert len(updates) == 1
    assert "status" not in updates[0]["body"]  # privacy untouched
    assert updates[0]["body"]["recordingDetails"]["recordingDate"] == "2026-11-17T12:00:00Z"
    assert "a.co/d/j6uewR5" in updates[0]["body"]["snippet"]["description"]
    inserts = [kw for name, kw in yt.writes if name == "playlistItems.insert"]
    assert inserts and inserts[0]["body"]["snippet"]["playlistId"] == "PLleadership"
    assert any("thumbnail ok" in line or "thumbnail failed" in line for line in lines)


def test_polish_dry_run_writes_nothing():
    state = dead_state()
    report = adopt_manual_uploads(state, [manual()], now=NOW)
    yt = FakeYouTube()
    lines = polish_adopted(yt, state, report, dry_run=True)
    assert yt.writes == []
    assert lines and "would polish philUpload1" in lines[0]


def test_filename_sample_stored_views_playlist():
    state = dead_state()
    desc = ("Teaching\n\nFacebook live views when downloaded: 342\n"
            "Source file: 2026-11-17 Part II Where there is no vision 342.mp4 | "
            "Parsed: date=2026-11-17; title=Part II Where there is no vision; "
            "facebook_views=342; playlist=Leadership")
    adopt_manual_uploads(state, [manual(description=desc)], now=NOW)
    entry = state["videos"]["2291817114999634"]
    assert entry["facebook_views"] == 342
    assert entry["playlist"] == "Leadership"
    assert entry["source_filename"].endswith("342.mp4")
    assert entry["filename_parse"]["date"] == "2026-11-17"
    # Curated title/date still win on a matched record.
    assert entry["title"].endswith("vision.") and entry["upload_date"] == "2026-11-17"


def test_new_upload_uses_filename_date_title():
    state = {"videos": {}}
    desc = ("Source file: 2026-12-01 New teaching 12.mp4 | Parsed: "
            "date=2026-12-01; title=New teaching; facebook_views=12; playlist=Teachings")
    adopt_manual_uploads(state, [manual(yt_id="new1", title="New teaching",
                                       description=desc)], now=NOW)
    entry = state["videos"]["yt-new1"]
    assert entry["upload_date"] == "2026-12-01"
    assert entry["facebook_views"] == 12 and entry["playlist"] == "Teachings"


def test_record_playlist_membership_verified_vs_unknown():
    state = dead_state()
    changed = record_playlist_membership(
        state, {"known123": ["Leadership", "Teachings"]}, now=NOW)
    assert changed == 1
    assert state["videos"]["111"]["playlists"] == ["Leadership", "Teachings"]
    assert state["videos"]["111"]["playlist_checked_at"] == NOW
    # Dead-lettered/unknown stays unknown (no field), not fabricated.
    assert "playlists" not in state["videos"]["2291817114999634"]
    # Verified-in-none is an empty list; re-run is idempotent.
    assert record_playlist_membership(state, {}, now=NOW) == 1
    assert state["videos"]["111"]["playlists"] == []
    assert record_playlist_membership(state, {}, now=NOW) == 0


def test_fetch_playlist_membership_shape():
    class YT(FakeYouTube):
        def playlistItems(self):
            outer = self
            class P:
                def list(self, **kw):
                    if kw["playlistId"] == "PLleadership":
                        return _Req({"items": [
                            {"contentDetails": {"videoId": "philUpload1"}},
                            {"contentDetails": {"videoId": "known123"}}]})
                    return _Req({"items": []})
                def insert(self, **kw):
                    outer.writes.append(("playlistItems.insert", kw))
                    return _Req({})
            return P()
    assert fetch_playlist_membership(YT()) == {
        "philUpload1": ["Leadership"], "known123": ["Leadership"]}
