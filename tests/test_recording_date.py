import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "channel-tools"))
from common import load_videos, recording_date

def test_facebook_date_midday_utc():
    assert recording_date({"upload_date": "2026-12-16"}) == "2026-12-16T12:00:00Z"

def test_manual_upload_falls_back_to_published_at():
    assert recording_date({}, published_at="2026-11-09T15:04:05Z") == "2026-11-09T15:04:05Z"
    assert recording_date({"upload_date": "unknown"}, published_at="2026-11-09T15:04:05Z") == "2026-11-09T15:04:05Z"

def test_missing_date_is_none_not_wrong():
    assert recording_date({}) is None
    assert recording_date({"upload_date": "Dec 16"}) is None

def test_all_uploaded_have_facebook_dates():
    uploaded = [v for v in load_videos() if v["uploaded"]]
    assert uploaded and all(recording_date(v) for v in uploaded)
