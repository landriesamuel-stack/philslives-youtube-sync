"""Dry-run planner (DEFAULT, no credentials, no writes anywhere).

Reads ../state.json and writes a review report of every change the apply
scripts WOULD make: titles, descriptions (book footer), tags, series/playlists,
thumbnails. Review the report, tweak config.json, re-run.

Usage: python3 plan.py [--out report.md]
"""
import argparse
import collections
import json

from common import HERE, classify, load_videos, normalized_description, normalized_title, tags_for


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE / "report.md"))
    args = ap.parse_args()
    videos = load_videos()
    uploaded = [v for v in videos if v["uploaded"]]
    by_series = collections.Counter(classify(v)["name"] for v in videos)

    lines = [
        "# Channel polish — dry-run report",
        "",
        f"Videos in state: {len(videos)} ({len(uploaded)} uploaded/unlisted, "
        f"{len(videos) - len(uploaded)} backlog). Nothing was changed.",
        "",
        "## Proposed playlists (by series)",
        "",
    ]
    for name, count in by_series.most_common():
        up = sum(1 for v in uploaded if classify(v)["name"] == name)
        lines.append(f"- **{name}** — {count} videos ({up} uploaded now)")
    lines += ["", "## Per-video changes (uploaded only)", ""]
    plan = []
    for v in uploaded:
        series = classify(v)
        new_title, new_desc, tags = normalized_title(v), normalized_description(v), tags_for(v)
        title_changed = new_title != (v.get("title") or "")
        desc_changed = new_desc != (v.get("description") or "").strip()
        plan.append({
            "youtube_id": v["youtube_id"], "series": series["name"],
            "title": new_title, "description": new_desc, "tags": tags,
            "thumbnail": f"thumbnails/{v['youtube_id']}.jpg",
        })
        lines += [
            f"### {v['youtube_id']} · {series['name']}",
            f"- Title: {'CHANGE → ' if title_changed else 'ok: '}{new_title}",
            f"- Description: {'book footer normalized' if desc_changed else 'already normalized'}",
            f"- Tags: {', '.join(tags)}",
            f"- Thumbnail: thumbnails/{v['youtube_id']}.jpg",
            "",
        ]
    lines += [
        "## Quota estimate if applied",
        "",
        f"- videos.update x{len(uploaded)} = {len(uploaded) * 50} units",
        f"- thumbnails.set x{len(uploaded)} = {len(uploaded) * 50} units",
        f"- playlists.insert x{len(by_series)} + playlistItems.insert x{len(uploaded)}"
        f" = {len(by_series) * 50 + len(uploaded) * 50} units",
        "- channelBanners.insert + channels.update = 100 units; watermarks.set = 50 units",
        "- Default daily quota is 10,000 units, so one full pass fits easily.",
        "- Profile picture: no API endpoint exists (Studio-only manual upload).",
        "",
        "Backlog videos get the same treatment automatically once uploaded,",
        "by re-running plan.py + apply.py (both are idempotent).",
    ]
    (HERE / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"Report: {args.out}\nMachine plan: {HERE / 'plan.json'}")


if __name__ == "__main__":
    main()
