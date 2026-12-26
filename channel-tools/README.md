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

## How to run it (nothing runs on a PC)

These scripts run on GitHub Actions, not on Samuel's computer. Dispatch the
**Channel tools (polish)** workflow (`.github/workflows/channel-tools.yml`):

1. `mode: dry-run` (default) — generates thumbnails/banner/watermark on the
   runner, prints `report.md` and the apply plan. No credentials, no writes.
2. Review the run log.
3. `mode: apply` — same generation, then `apply.py` writes to YouTube using
   the `YOUTUBE_TOKEN_JSON` Actions secret. Use the `skip` input
   (e.g. `banner,watermark`) to run a subset and save quota.
   Re-running is safe; backlog videos are picked up automatically once uploaded.

Credentials: the token lives only in the `YOUTUBE_TOKEN_JSON` GitHub Actions
secret (full `https://www.googleapis.com/auth/youtube` manage scope; it also
covers uploads). Never download it to a PC and never commit it (see
`.gitignore`). If it ever needs re-consent, Muse runs `reauth.py` off-PC
(browser sign-in as scripturediscipleshipministry@gmail.com) and puts the
result straight into the Actions secret.

Quota: a full pass over ~32 videos is roughly 4,800 of the 10,000 daily units.

## Teardown

Delete the `YOUTUBE_TOKEN_JSON` Actions secret and revoke the app at
myaccount.google.com/permissions. Generated thumbnails/report/plan exist only
on the workflow runner and are discarded with it.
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
generated JPGs are not committed; the workflow regenerates them).

## Decisions still open (user/Phil)

- Thumbnail style: text-only template vs. Phil's photo on the right third
- Playlist groupings/names (Leadership / Book Readings / Romans 12 / Archive)
- Whether unlisted videos go public in batches once polished

## Playlist structure (Dec 26, 2026)

- **Romans — Complete** is the master playlist for Romans teachings;
  **Romans 12 — Living the Faith** is its chapter playlist (videos sit in both).
- A chapter playlist is created only once a chapter has at least 3 videos;
  below that, videos live in the book master / Teachings catch-all.
- New playlists are created **unlisted** while the channel is staged.
  apply.py reconciles managed playlists (the series in config.json) to the
  classified membership and never touches unmanaged playlists such as
  Phil's manual "Romans highlights".
