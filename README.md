# Phil's Lives — YouTube Sync & Metadata Studio

Archive and metadata workflow for Dr. Phil Heath's teachings and **Treasure and Genius in Genesis** (`https://a.co/d/j6uewR5`), paired with the **Scripture & Discipleship with Dr. Phil Heath** YouTube channel and Studio web UI.

**Nothing in this project runs on Samuel's PC.** There is no local script, no
Windows scheduled task, and no archive folder to maintain. Everything runs on
GitHub:

| Piece | Where it runs |
|---|---|
| Facebook → YouTube sync | GitHub Actions (`.github/workflows/sync.yml`), nightly 7:00 PM NST (22:30 UTC), plus manual dispatch |
| Metadata Studio GUI | GitHub Pages from `docs/index.html` + `state.json` (`.github/workflows/pages.yml`) |
| Channel polish (thumbnails, banner, metadata, playlists) | GitHub Actions, manual dispatch (`.github/workflows/channel-tools.yml`), dry-run by default |
| Video state | `state.json` in this repo, committed by the sync workflow |

## Live Studio UI
- **GitHub Pages:** `https://landriesamuel-stack.github.io/philslives-youtube-sync/`
- **Source UI:** `docs/index.html`

Phil's edits in the Studio are saved on his own device and sent to Samuel by
email ("Send my changes to Samuel"); they never touch Samuel's PC either.

## Phil uploads in the GUI itself

Samuel's decision (Dec 21, 2026): the GUI lets Phil upload 1 or many
videos — local or external-drive files, picker or drag-and-drop — and
predetermined logic gets them on YouTube **Unlisted** (standard
title/description/book link, recording date, category/tags; thumbnail,
playlist and list reconciliation in the nightly sync). Phil does not
manually upload in YouTube Studio, and nothing touches Samuel's PC.

Transport: the static Pages GUI cannot hold a YouTube token, so it uses
Google Identity Services in Phil's browser (ministry account sign-in,
upload-only scope `https://www.googleapis.com/auth/youtube.upload`) and
the YouTube Data API resumable upload direct from his browser to Google.
No server. The nightly sync's adoption pass (`manual_adoption.py`, run at
the start of `github_pipeline.py`) is the fallback/reconciliation: channel
uploads missing from `state.json` are matched to dead-lettered
"Couldn't copy" records by normalized title (date disambiguates),
clearing the dead-letter flags, or adopted as new `yt-<id>` records, then
polished (normalized metadata/book link, recording date, branded
thumbnail, existing series playlist). **Privacy is never changed** — no
update body carries a status part, and no playlist is created. Idempotent;
`DRY_RUN=1` reports adoption with no writes; `ADOPT_MANUAL_UPLOADS=0`
disables the adoption pass.

**Filename logic** (Samuel, Dec 21 2026): Phil's filename is
`<date> <Teaching Name> <views>` — leading date is the Facebook live
date, teaching name is the title and picks the playlist (series keywords
in `channel-tools/config.json`, fallback Teachings), trailing number is
the Facebook live view count when downloaded (stripped from the title,
kept as `facebook_views`). `filename_parser.py` + the GUI mirror
(`parsePhilFilename`) parse common date shapes best-effort; no samples
exist yet, so every upload logs its raw filename + parse in the
description (`Source file: ...`) and adoption stores
`source_filename`/`filename_parse`/`facebook_views`/`playlist` in state
for sampling and parser correction. Ambiguous parses show Phil plain
confirmation fields (title/date/playlist/views editable) and never block.

**One-time setup Samuel must approve/do before GUI uploads switch on:**
in the existing `scripture-discipleship-youtube` Google Cloud project,
create (or reuse) a **Web** OAuth client with authorized JavaScript
origin `https://landriesamuel-stack.github.io`, then paste its client ID
into `GOOGLE_OAUTH_CLIENT_ID` in `docs/index.html` (marked with a
comment). The OAuth consent screen is already published to Production;
the `youtube.upload` scope may need adding to the consent screen's scope
list. Until the client ID is set, the GUI shows "Uploads aren't switched
on yet" and browsing/editing work as before. Phil's first sign-in shows
Google's consent screen for upload-only access — he approves once.

## Credentials
Secrets live only in GitHub Actions secrets — never in this repo and never as
files on anyone's computer:

- `YOUTUBE_TOKEN_JSON` — OAuth token for the channel account (full YouTube
  manage scope; also covers uploads)
- `FB_COOKIES_TXT` — Facebook session cookies for Live discovery

If the YouTube token ever needs re-consent, Muse runs
`channel-tools/reauth.py` off-PC and puts the result straight into the
`YOUTUBE_TOKEN_JSON` Actions secret. Do not download token files to a PC.

## Repository Structure
- `docs/index.html` — Metadata Studio web interface for Phil.
- `state.json` — Tracked video catalog and sync state (the 4 dead-lettered
  videos that Facebook will not release are kept here, excluded from the queue).
- `github_pipeline.py` — The sync pipeline; run by GitHub Actions only.
- `manual_adoption.py` — Adopts Phil's GUI uploads into state.
- `docs/phil-cheat-sheet.md` — Plain-steps cheat sheet for Phil.
- `channel-tools/` — Channel polish scripts; run by the channel-tools workflow.
- `new_urls.txt` — Optional seed list of Facebook video URLs for discovery.
- `.github/workflows/` — Sync, Pages deploy, and channel-tools workflows.

## Changing anything
Pull requests only — never push straight to `main`. Merging a PR that touches
`docs/**` or `state.json` redeploys the Studio automatically.
