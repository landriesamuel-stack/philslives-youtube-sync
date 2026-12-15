# Phil's Lives — YouTube Sync & Metadata Studio

Archive and metadata workflow for Dr. Phil Heath's teachings and **Treasure and Genius in Genesis** (`https://a.co/d/j6uewR5`), paired with the **Scripture & Discipleship with Dr. Phil Heath** YouTube channel and Studio web UI.

## Live Studio UI
- **GitHub Pages:** `https://landriesamuel-stack.github.io/philslives-youtube-sync/`
- **Source UI:** `docs/index.html`

## Repository Structure
- `docs/index.html` — Metadata Studio web interface (search/filter, title character counter, playlist presets, description editor, `+ Book Footer` helper, and JSON/draft tools).
- `state.json` — Tracked video catalog and sync/backlog metadata state.
- `github_pipeline.py` — Pipeline script for processing URLs/metadata and updating sync state.
- `new_urls.txt` — Input list of new video URLs to process.
- `requirements.txt` — Python dependencies for the pipeline.
- `.github/workflows/` — GitHub Actions workflows, including GitHub Pages deployment.

## Local Workflow (Windows)
1. Keep local archive downloads, sidecar `.info.json` files, and `video_index.csv` under `C:\Users\sland\Downloads\PhilsLives\`.
2. Run pipeline and metadata updates inside `github_sync\`.
3. Stage, commit, and push changes to `main` to trigger GitHub Pages deployment.
