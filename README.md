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
- `channel-tools/` — Channel polish scripts; run by the channel-tools workflow.
- `new_urls.txt` — Optional seed list of Facebook video URLs for discovery.
- `.github/workflows/` — Sync, Pages deploy, and channel-tools workflows.

## Changing anything
Pull requests only — never push straight to `main`. Merging a PR that touches
`docs/**` or `state.json` redeploys the Studio automatically.
