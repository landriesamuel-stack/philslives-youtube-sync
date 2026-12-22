"""Static guards for the GUI upload section (docs/index.html).

Phil uploads in the GUI itself (Samuel, Dec 21, 2026): 1/many files,
browser OAuth upload-only scope, Unlisted always, no token in the page,
no manual YouTube Studio step.
"""
from pathlib import Path

HTML = (Path(__file__).resolve().parent.parent / "docs" / "index.html").read_text(
    encoding="utf-8")


def test_file_picker_accepts_many_videos_and_drag_drop():
    assert 'id="upload-files" type="file" accept="video/*" multiple' in HTML
    assert 'id="drop-zone"' in HTML
    assert "external hard drive" in HTML


def test_browser_oauth_upload_only_scope_and_client_id_slot():
    assert "https://accounts.google.com/gsi/client" in HTML
    assert "https://www.googleapis.com/auth/youtube.upload" in HTML
    assert "GOOGLE_OAUTH_CLIENT_ID" in HTML
    # Full-manage scope must not sneak into the browser flow.
    assert 'scope: YOUTUBE_UPLOAD_SCOPE' in HTML
    assert '"https://www.googleapis.com/auth/youtube"' not in HTML


def test_uploads_are_unlisted_with_predetermined_logic():
    assert 'privacyStatus: "unlisted"' in HTML
    assert 'privacyStatus: "public"' not in HTML
    assert "uploadType=resumable" in HTML
    assert "recordingDate" in HTML
    assert "Treasure and Genius in Genesis" in HTML


def test_no_manual_studio_upload_step():
    assert "studio.youtube.com" not in HTML
    assert "Create</strong> (top right)" not in HTML


def test_filename_parser_and_override_fields():
    assert "parsePhilFilename" in HTML
    assert "facebookViews" in HTML and "upload-playlist" in HTML
    assert "upload-views" in HTML
    assert "Source file: " in HTML  # raw filename sampled for correction
    assert "won\\'t stop the upload" in HTML  # ambiguous never blocks


def test_no_couldnt_copy_upload_list_or_matching():
    # Samuel Dec 21 2026: the four Couldn't-copy teachings are in the
    # past — no upload-first list, no match dropdown. Every upload is
    # a new teaching; nightly adoption reconciles silently by title.
    assert "Please upload these first" not in HTML
    assert "Which teaching is this?" not in HTML
    assert "upload-match" not in HTML
    assert "couldnt-copy-box" not in HTML


def test_month_names_not_shadowed_by_parser_map():
    # friendlyDate MONTHS array must not be redeclared by the filename
    # parser's month-number map (rendered "undefined 17, 2026").
    assert HTML.count("var MONTHS =") == 1
    assert "var MONTH_NUM =" in HTML


def test_no_edit_send_flow_or_samuel_dependent_copy():
    # Samuel Dec 21 2026: remove "Send my changes to Samuel" — Phil
    # should focus on teaching. No draft editing UI feeding it, and
    # public-launch copy must not pin the step on Samuel.
    assert "Send my changes" not in HTML
    assert "send-changes-btn" not in HTML
    assert "edit-title" not in HTML and "edit-desc" not in HTML
    assert "studio-drafts" not in HTML
    assert "until Samuel opens" not in HTML
    assert "Samuel will open them" not in HTML
    assert "so Samuel can check it first" not in HTML
    assert "until the teachings" in HTML and "are opened up" in HTML
    assert "they'll be opened up when everything is ready" in HTML


def test_no_detail_panel_simple_list_only():
    # Samuel Dec 21 2026: strip to Add a teaching + simple list, no
    # detail panel. Rows open YouTube directly.
    assert "detail-panel" not in HTML and "renderDetail" not in HTML
    assert "youtube-nocookie.com/embed" not in HTML
    assert "Tidy the title" not in HTML and "For Samuel" not in HTML
    assert 'id="add-teaching"' in HTML and 'id="repo-video-list"' in HTML
    assert "data-yt" in HTML


def test_no_couldnt_copy_rows_filter_or_badges_in_list():
    # Samuel Dec 21 2026: leave the past in the past — the list shows
    # only teachings on YouTube. Dead-lettered records stay in
    # state.json for silent pipeline reconciliation, never in the GUI.
    assert "Couldn't copy" not in HTML
    assert "data-filter" not in HTML
    assert "badge" not in HTML
    assert "older ones" not in HTML and "Facebook wouldn't release" not in HTML
    assert 'item.youtube_id !== "local_backlog"' in HTML


def test_playlist_chips_and_per_row_upload_dropdown():
    # Samuel Dec 21 2026: Phil sees which playlist(s) each video is
    # in; uploads are a row per video, each with its own playlist
    # dropdown pre-selected by filename logic (1+3 same, 2 different).
    assert "playlist-chip" in HTML and "Playlist: " in HTML
    assert "item.playlists" in HTML  # verified membership from state
    assert "(to confirm)" in HTML  # seeded, not fabricated
    assert "inferPlaylist(item.title" in HTML
    assert 'class="upload-playlist"' in HTML
    assert "item.playlist === p ? \" selected\"" in HTML
    assert "each with its own playlist" in HTML or "its own playlist choice" in HTML


def test_create_new_playlist_from_gui():
    # Samuel Dec 21 2026: Phil can create a playlist in the GUI —
    # row dropdown "+ New playlist…" + standalone button. Needs
    # youtube.force-ssl (upload-only scope cannot insert playlists),
    # requested incrementally so uploads work before Samuel adds it
    # to the consent screen. New playlists are Unlisted.
    assert "+ New playlist" in HTML and "__new__" in HTML
    assert 'id="new-playlist-btn"' in HTML
    assert "youtube.force-ssl" in HTML
    assert "youtube/v3/playlists?part=snippet,status" in HTML
    assert 'privacyStatus: "unlisted"' in HTML
    assert 'privacyStatus: "public"' not in HTML
    assert "PLAYLISTS.push(name)" in HTML  # appears in all dropdowns


def test_wake_lock_and_leave_warning_during_uploads():
    # Samuel Dec 21 2026 option 1: screen stays awake + beforeunload
    # warning while uploading; both released when queue done.
    assert 'navigator.wakeLock.request("screen")' in HTML
    assert "visibilitychange" in HTML and "acquireWakeLock" in HTML
    assert "beforeunload" in HTML and "uploadsInProgress()" in HTML
    assert "Keep this page open until each one says Done" in HTML
    assert "your screen will stay awake" in HTML
    assert "releaseWakeLock()" in HTML


def test_upload_row_layout_and_silent_resignin():
    # Samuel Dec 21 2026: row fits (playlist full width, new-playlist
    # inline below, views compact); silent re-sign-in via consent flag
    # only (never token storage), prompt none, refresh before expiry.
    assert 'class="upload-playlist-label"' in HTML
    assert 'class="upload-views-label"' in HTML
    assert ".upload-new-playlist-name" in HTML
    assert 'prompt: "none"' in HTML
    assert "philGuiConsented" in HTML
    assert "ensureFreshToken" in HTML and "scheduleTokenRefresh" in HTML
    assert "localStorage.setItem(CONSENT_FLAG" in HTML
    assert "localStorage.setItem(\"accessToken" not in HTML
