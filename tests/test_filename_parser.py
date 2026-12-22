"""Filename parser variants (Samuel, Dec 21 2026): leading date =
Facebook live date, teaching name = title/playlist, trailing number =
Facebook views. No real samples yet — first uploads get sampled via
the description sample line and the parser corrected from those."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from filename_parser import parse_filename, parse_sample_line, sample_line


def test_iso_date_title_views():
    p = parse_filename("2026-11-17 Part II Where there is no vision 342.mp4")
    assert p["date"] == "2026-11-17"
    assert p["title"] == "Part II Where there is no vision"
    assert p["facebook_views"] == 342
    assert p["playlist"] == "Leadership"
    assert not p["ambiguous"]


def test_underscore_and_compact_dates():
    assert parse_filename("2026_11_16_Leadership 4 Where there is no vision_128.mp4")["date"] == "2026-11-16"
    p = parse_filename("20261113 The Tree of Life reading from my book 87.mov")
    assert p["date"] == "2026-11-13" and p["facebook_views"] == 87
    assert p["playlist"] == "Treasure and Genius in Genesis — Book Readings"


def test_dmy_and_mdy():
    assert parse_filename("17-11-2026 Teaching Name 10.mp4")["date"] == "2026-11-17"
    assert parse_filename("11-17-2026 Teaching Name 10.mp4")["date"] == "2026-11-17"
    p = parse_filename("05-11-2026 Teaching Name 10.mp4")  # ambiguous
    assert p["date"] == "2026-11-05" and p["ambiguous"]


def test_month_name_dates():
    assert parse_filename("Nov 12 2026 Leadership 3 Isolation 456.mp4")["date"] == "2026-11-12"
    assert parse_filename("November 12, 2026 Leadership 3 Isolation 456.mp4")["date"] == "2026-11-12"
    assert parse_filename("12 Nov 2026 Leadership 3 Isolation 456.mp4")["date"] == "2026-11-12"
    assert parse_filename("2026 Nov 12 Leadership 3 Isolation 456.mp4")["date"] == "2026-11-12"


def test_views_formats():
    assert parse_filename("2026-11-17 Teaching (1,234 views).mp4")["facebook_views"] == 1234
    assert parse_filename("2026-11-17 Teaching - 98 views.mp4")["facebook_views"] == 98
    assert parse_filename("2026-11-17 Teaching 1.2K.mp4")["facebook_views"] == 1200
    p = parse_filename("2026-11-17 Teaching Name.mp4")
    assert p["facebook_views"] is None and p["ambiguous"]


def test_part_number_not_views():
    p = parse_filename("2026-11-18 Where there is no vision Part 3.mp4")
    assert p["title"].endswith("Part 3") and p["facebook_views"] is None
    p = parse_filename("2026-11-18 Teaching on Psalm 23.mp4")
    assert p["title"].endswith("Psalm 23") and p["facebook_views"] is None


def test_playlist_fallback_and_archive():
    assert parse_filename("2026-12-01 A brand new teaching 12.mp4")["playlist"] == "Teachings"
    assert parse_filename("2020-04-18 Old session teaching 12.mp4")["playlist"] == "Archive Teachings (2020)"
    assert parse_filename("2026-11-24 Let Love be without hypocrisy 77.mp4")["playlist"] == "Romans 12 — Living the Faith"


def test_no_date_never_blocks():
    p = parse_filename("Leadership teaching 55.mp4")
    assert p["date"] is None and p["title"] == "Leadership teaching"
    assert p["facebook_views"] == 55 and p["ambiguous"]


def test_sample_line_round_trip():
    p = parse_filename("2026-11-17 Part II Where there is no vision 342.mp4")
    desc = "Teaching...\n" + sample_line(p)
    s = parse_sample_line(desc)
    assert s["source_filename"] == p["source_filename"]
    assert s["date"] == "2026-11-17" and s["facebook_views"] == 342
    assert s["playlist"] == "Leadership"
    assert parse_sample_line("no sample here") is None
