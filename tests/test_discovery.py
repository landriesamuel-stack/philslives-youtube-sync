"""Offline tests for discovery/ordering helpers (no credentials, no network).

Run: python -m pytest tests/  (or plain `python tests/test_discovery.py`)
Imports github_pipeline, which needs google/playwright packages installed
(they are in requirements.txt); the helpers under test are pure.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from github_pipeline import (
    SHARE_URL_RE,
    extract_video_ids,
    is_dead_lettered,
    select_work_items,
)


def test_extracts_all_url_shapes_newest_first():
    html = """
    <a href="https://www.facebook.com/philip.heath.9212/videos/1226927330282839">today</a>
    <a href="https://www.facebook.com/watch/?v=1683036166642377">yesterday</a>
    {"video_id":"1777615049968721"}
    <a href="https://www.facebook.com/reel/1180397891212458">reel</a>
    <a href="https://www.facebook.com/photo/?fbid=123456789&set=a.1">not a video</a>
    """
    assert extract_video_ids(html) == [
        "1226927330282839",
        "1683036166642377",
        "1777615049968721",
        "1180397891212458",
    ]


def test_dedupes_and_keeps_first_seen_order():
    text = "/videos/111111111 /videos/222222222 watch/?v=111111111"
    assert extract_video_ids(text) == ["111111111", "222222222"]


def test_share_link_recognised():
    assert SHARE_URL_RE.search("https://www.facebook.com/share/v/1D5iJCgTmY/")


def test_new_items_precede_backlog_under_cap():
    # Mirrors main(): work_items = new_items + backlog_items, cap 5.
    new_items = [("1226927330282839", "u")]
    backlog_items = [(str(i), "u") for i in range(17)]
    work = (new_items + backlog_items)[:5]
    assert work[0][0] == "1226927330282839"
    assert len(work) == 5


def test_backlog_selected_with_zero_discovery():
    # Run #8 regression: discovery finds nothing new, backlog must
    # still be selected, newest upload_date first, uploaded excluded.
    known = {
        "111": {"youtube_id": "local_backlog", "upload_date": "2026-12-01"},
        "222": {"youtube_id": None, "upload_date": "2026-12-10"},
        "333": {"youtube_id": "abc123", "upload_date": "2026-12-15"},
        "444": {"youtube_id": "", "upload_date": "2026-12-05"},
    }
    new_items, backlog_items = select_work_items(known, {})
    assert new_items == []
    assert [vid for vid, _ in backlog_items] == ["222", "444", "111"]
    assert all("watch/?v=" in url for _, url in backlog_items)


def test_new_before_backlog_and_discovered_url_reused():
    known = {"111": {"youtube_id": "local_backlog", "upload_date": "2026-12-01"}}
    discovered = {"999": "https://www.facebook.com/watch/?v=999",
                  "111": "https://www.facebook.com/philip.heath.9212/videos/111"}
    new_items, backlog_items = select_work_items(known, discovered)
    assert [vid for vid, _ in new_items] == ["999"]
    assert backlog_items[0][1].endswith("/videos/111")


def test_dead_lettered_excluded_from_backlog_but_new_still_first():
    # Dec 18, 2026: four stuck Nov 12-17 downloads dead-lettered. They
    # stay in state but never enter the queue; a fresh live still does.
    known = {
        "2291817114999634": {"youtube_id": "local_backlog",
                             "upload_date": "2026-11-17", "dead_lettered": True},
        "40009352835375112": {"youtube_id": "local_backlog",
                              "upload_date": "2026-11-16", "dead_lettered": True},
        "1466043422135139": {"youtube_id": "local_backlog",
                             "upload_date": "2026-11-13", "dead_lettered": True},
        "985381547964480": {"youtube_id": "local_backlog",
                            "upload_date": "2026-11-12", "dead_lettered": True},
        "555": {"youtube_id": "local_backlog", "upload_date": "2026-12-01"},
    }
    discovered = {"999": "https://www.facebook.com/watch/?v=999",
                  "2291817114999634": "https://www.facebook.com/watch/?v=2291817114999634"}
    new_items, backlog_items = select_work_items(known, discovered)
    assert [vid for vid, _ in new_items] == ["999"]
    assert [vid for vid, _ in backlog_items] == ["555"]


def test_only_dead_lettered_remaining_is_empty_queue():
    # Run #14 regression: only dead-lettered backlog remains, so the
    # queue is empty and main() exits green instead of failing loud.
    known = {
        "111": {"youtube_id": "local_backlog", "upload_date": "2026-11-17",
                "dead_lettered": True, "dead_letter_date": "2026-12-18"},
        "222": {"youtube_id": "abc123", "upload_date": "2026-12-17"},
    }
    new_items, backlog_items = select_work_items(known, {})
    assert new_items == [] and backlog_items == []
    assert is_dead_lettered(known["111"])
    assert not is_dead_lettered(known["222"])
    assert not is_dead_lettered({})


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
