# Channel tools — Scripture & Discipleship YouTube polish

Scripted, repeatable channel cleanup for Dr. Phil Heath's channel. No manual
point-and-click for the repetitive parts; everything is dry-run by default and
idempotent, so the whole setup can be torn down and recreated from this repo.

## What it does

| Script | Effect |
|---|---|
| `make_thumbnails.py` | Generates consistent 1280×720 thumbnails (brand bar, series colour, title) for every video in `../state.json` |
| `make_banner.py` | Generates the 2560×1440 channel banner (`samples/banner-mock.jpg`) in the book palette, text inside the centre safe area |
| `make_watermark.py` | Generates the square transparent cross/serpent watermark (`samples/watermark.png`) |
| `plan.py` | **Dry-run report** of every metadata/playlist/thumbnail change + quota estimate. No credentials, no writes |
| `apply.py` | Applies the plan via YouTube Data API v3 — metadata, thumbnails, series playlists, channel description/keywords, **banner** (`channelBanners.insert` → `brandingSettings.image.bannerExternalUrl`) and **watermark** (`watermarks.set`). Writes only with `--apply --i-understand-this-writes-to-youtube` |

Series classification, colours, tags and the book footer live in `config.json`
(no secrets in it — safe to commit).

## Setup (recreate from scratch)

1. Clone the repo, `cd channel-tools`, `pip install -r requirements.txt`
   (Python 3.11+; Pillow only needed for thumbnails).
2. Dry-run first, always:
   ```
   python3 make_thumbnails.py --contact-sheet   # preview the look
   python3 make_banner.py                       # banner
   python3 make_watermark.py                    # watermark
   python3 plan.py                              # review report.md
   python3 apply.py                             # prints what WOULD change
   ```
3. Credentials (only for applying): an OAuth token JSON for the channel
   account with scope `https://www.googleapis.com/auth/youtube` (full manage).
   ⚠️ The existing pipeline token only has `youtube.upload` — enough to upload,
   **not** enough for `videos.update`, playlists or `channels.update`.
   Re-consent once with the wider scope:
   `python3 reauth.py --client-secrets PATH_TO_client_secret.json`
   (browser sign-in as scripturediscipleshipministry@gmail.com; saves
   `youtube_token_full.json`). Provide it via `--token-file PATH`
   or env var `YOUTUBE_TOKEN_JSON`. Never commit it (see `.gitignore`).
   Optionally replace the GitHub Actions `YOUTUBE_TOKEN_JSON` secret with the
   full-scope token — it still covers uploads.
4. Apply: `python3 apply.py --apply --i-understand-this-writes-to-youtube --token-file PATH`
   Use `--skip metadata,thumbnails,playlists,channel,banner,watermark` to run a subset (e.g. `--skip banner,watermark` on metadata-only re-runs to save 100 quota units). Banner/watermark re-runs re-upload the same generated images — same visual result, new opaque URL.
   Re-running is safe; backlog videos are picked up automatically once uploaded.

Quota: a full pass over ~32 videos is roughly 4,800 of the 10,000 daily units.

## Teardown

Delete the local token file, revoke the app at
myaccount.google.com/permissions, delete `thumbnails/`, `report.md`, `plan.json`.
Nothing here holds state — `../state.json` plus `config.json` fully recreate it.

## What the API can and cannot do

**Scriptable (done here):** video title/description/tags/category,
`recordingDetails.recordingDate` set to the Facebook live date
(`state.json` `upload_date`, midday UTC since no time-of-day is recorded;
manual uploads not in state fall back to YouTube `publishedAt`), custom
thumbnails (channel must be phone-verified), playlists + ordering, channel
description and keywords, book link in every description and the channel
description, **banner image** (`channelBanners.insert` of the generated
2560×1440 banner, then `channels.update` with
`brandingSettings.image.bannerExternalUrl`), and **watermark**
(`watermarks.set`, square transparent PNG, timing in `config.json`).

**One-time manual setup in YouTube Studio (no API):**
- About-section links (add the book link there once)
- Profile picture/avatar — **no API endpoint exists**; Studio-only upload
- Home-tab layout sections / featured video for non-subscribers
- End screens and cards (per-video, Studio only)
- Community posts, channel trailer selection

Suggested one-time manual pass (~15 min): book link in About links, profile
photo, featured book-reading video, end screen template pointing at the
Leadership playlist. After that, these scripts keep everything consistent.

## Branding (Dec 16, 2026)

Palette/motif taken from Phil's book *Treasure and Genius in Genesis* cover
(user direction): parchment cream `#F4ECD8` to light-green gradient, wood
brown `#4A3520`, dark brown text `#38271A`, serpent/olive green `#66713A`,
deep green `#3F6B4F`, bronze-brown `#7A5C2E`, taupe `#8A7A5C`. Motif: wooden
cross with green serpent at its base. Cover verified via publisher/Facebook/
Instagram promo images; Amazon page returned 403, so hexes are a design
translation of the cover colours, not pixel samples. Full note in
`config.json` under `branding`. Sample thumbnails: `samples/contact-sheet.jpg`;
banner: `samples/banner-mock.jpg`, watermark: `samples/watermark.png` (regenerate with the scripts above;
generated JPGs are not committed).

## Decisions still open (user/Phil)

- Thumbnail style: text-only template vs. Phil's photo on the right third
- Playlist groupings/names (Leadership / Book Readings / Romans 12 / Archive)
- Whether unlisted videos go public in batches once polished
