from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_ROOT = PROJECT_ROOT / "output"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analyze a YouTube channel and export video performance files."
    )
    parser.add_argument("channel_url", help="YouTube channel URL to analyze")
    parser.add_argument(
        "--output-dir",
        default=str(OUTPUT_ROOT),
        help="Directory where analysis folders will be created",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional maximum number of videos to analyze",
    )
    return parser.parse_args()


def fetch_channel(channel_url: str, limit: int | None = None) -> dict[str, Any]:
    try:
        from yt_dlp import YoutubeDL
    except ModuleNotFoundError as exc:
        raise RuntimeError("Missing dependency: install yt-dlp with pip.") from exc

    ydl_opts: dict[str, Any] = {
        "extract_flat": False,
        "ignoreerrors": True,
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
    }

    if limit:
        ydl_opts["playlistend"] = limit

    with YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(channel_url, download=False)

    if not info:
        raise RuntimeError("yt-dlp did not return channel data.")

    return info


def collect_entries(info: dict[str, Any]) -> list[dict[str, Any]]:
    raw_entries = info.get("entries") or []
    entries = [entry for entry in raw_entries if entry]

    if not entries and info.get("id"):
        entries = [info]

    return entries


def normalize_video(entry: dict[str, Any]) -> dict[str, Any]:
    upload_date = format_upload_date(entry.get("upload_date") or entry.get("release_date"))
    duration_seconds = entry.get("duration")
    view_count = entry.get("view_count")

    return {
        "title": entry.get("title") or "Untitled",
        "url": video_url(entry),
        "date": upload_date,
        "views": int(view_count) if isinstance(view_count, int) else None,
        "duration": format_duration(duration_seconds),
        "duration_seconds": int(duration_seconds) if isinstance(duration_seconds, int) else None,
    }


def video_url(entry: dict[str, Any]) -> str:
    if entry.get("webpage_url"):
        return str(entry["webpage_url"])

    video_id = entry.get("id")
    if video_id:
        return f"https://www.youtube.com/watch?v={video_id}"

    return ""


def format_upload_date(value: Any) -> str | None:
    if not value:
        return None

    text = str(value)
    if re.fullmatch(r"\d{8}", text):
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"

    return text


def format_duration(seconds: Any) -> str | None:
    if not isinstance(seconds, int):
        return None

    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)

    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"

    return f"{minutes}:{secs:02d}"


def build_stats(videos: list[dict[str, Any]]) -> dict[str, Any]:
    view_values = [video["views"] for video in videos if isinstance(video.get("views"), int)]
    median_views = int(median(view_values)) if view_values else 0
    sorted_by_views = sorted(
        [video for video in videos if isinstance(video.get("views"), int)],
        key=lambda video: video["views"],
        reverse=True,
    )

    top_videos = sorted_by_views[:10]
    highlighted = [
        video
        for video in sorted_by_views
        if median_views and video["views"] >= median_views * 2
    ][:10]
    weak = [
        video
        for video in reversed(sorted_by_views)
        if median_views and video["views"] <= median_views * 0.5
    ][:10]

    return {
        "video_count": len(videos),
        "videos_with_views": len(view_values),
        "median_views": median_views,
        "top_videos": slim_videos(top_videos),
        "highlighted_videos": slim_videos(highlighted),
        "weak_videos": slim_videos(weak),
    }


def slim_videos(videos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "title": video["title"],
            "url": video["url"],
            "views": video["views"],
            "date": video["date"],
            "duration": video["duration"],
        }
        for video in videos
    ]


def safe_slug(value: str | None, fallback: str = "youtube_channel") -> str:
    if not value:
        return fallback

    slug = re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_").lower()
    return slug[:80] or fallback


def create_run_dir(output_dir: Path, channel_title: str | None) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = output_dir / f"{safe_slug(channel_title)}_{timestamp}"
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_dir


def write_outputs(
    run_dir: Path,
    channel_url: str,
    channel_info: dict[str, Any],
    videos: list[dict[str, Any]],
    stats: dict[str, Any],
) -> None:
    try:
        import pandas as pd
    except ModuleNotFoundError as exc:
        raise RuntimeError("Missing dependency: install pandas and openpyxl with pip.") from exc

    df = pd.DataFrame(videos)
    visible_columns = ["title", "url", "date", "views", "duration", "duration_seconds"]

    csv_path = run_dir / "videos.csv"
    excel_path = run_dir / "videos.xlsx"
    json_path = run_dir / "channel_analysis.json"
    summary_path = run_dir / "summary.txt"
    prompt_path = run_dir / "prompt_analysis.txt"

    df.to_csv(csv_path, index=False, columns=visible_columns)

    with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Videos", index=False, columns=visible_columns)
        pd.DataFrame([stats_summary_row(stats)]).to_excel(
            writer, sheet_name="Summary", index=False
        )
        pd.DataFrame(stats["top_videos"]).to_excel(
            writer, sheet_name="Top Videos", index=False
        )
        pd.DataFrame(stats["highlighted_videos"]).to_excel(
            writer, sheet_name="Highlighted", index=False
        )
        pd.DataFrame(stats["weak_videos"]).to_excel(
            writer, sheet_name="Weak", index=False
        )

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_url": channel_url,
        "channel": {
            "title": channel_info.get("title"),
            "id": channel_info.get("id"),
            "url": channel_info.get("webpage_url") or channel_url,
        },
        "stats": stats,
        "videos": videos,
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    summary_path.write_text(build_summary(channel_info, stats), encoding="utf-8")
    prompt_path.write_text(build_prompt(channel_info, channel_url, stats), encoding="utf-8")


def stats_summary_row(stats: dict[str, Any]) -> dict[str, Any]:
    return {
        "video_count": stats["video_count"],
        "videos_with_views": stats["videos_with_views"],
        "median_views": stats["median_views"],
        "top_video_count": len(stats["top_videos"]),
        "highlighted_video_count": len(stats["highlighted_videos"]),
        "weak_video_count": len(stats["weak_videos"]),
    }


def build_summary(channel_info: dict[str, Any], stats: dict[str, Any]) -> str:
    lines = [
        f"Channel: {channel_info.get('title') or 'Unknown'}",
        f"Videos analyzed: {stats['video_count']}",
        f"Videos with view data: {stats['videos_with_views']}",
        f"Median views: {stats['median_views']:,}",
        "",
        "Top videos:",
        *format_video_lines(stats["top_videos"]),
        "",
        "Highlighted videos (at least 2x median views):",
        *format_video_lines(stats["highlighted_videos"]),
        "",
        "Weak videos (at most 0.5x median views):",
        *format_video_lines(stats["weak_videos"]),
        "",
    ]
    return "\n".join(lines)


def format_video_lines(videos: list[dict[str, Any]]) -> list[str]:
    if not videos:
        return ["- No videos found for this category."]

    return [
        f"- {video['title']} | {video['views']:,} views | {video['date'] or 'no date'} | {video['url']}"
        for video in videos
    ]


def build_prompt(channel_info: dict[str, Any], channel_url: str, stats: dict[str, Any]) -> str:
    stats_json = json.dumps(stats, ensure_ascii=False, indent=2)
    return f"""Analyze this YouTube channel performance dataset.

Channel: {channel_info.get('title') or 'Unknown'}
Channel URL: {channel_url}

Use the following structured summary to identify:
1. Content patterns behind the top-performing videos.
2. Common traits in weak videos.
3. Topic opportunities for future videos.
4. Packaging recommendations for titles, formats, and durations.
5. Three concrete next-video ideas ranked by expected opportunity.

Data:
{stats_json}
"""


def main() -> int:
    args = parse_args()
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Fetching channel data from: {args.channel_url}")
    channel_info = fetch_channel(args.channel_url, args.limit)
    entries = collect_entries(channel_info)
    videos = [normalize_video(entry) for entry in entries]
    videos = [video for video in videos if video["url"]]

    if not videos:
        raise RuntimeError("No videos were found for the provided channel URL.")

    stats = build_stats(videos)
    run_dir = create_run_dir(output_dir, channel_info.get("title"))
    write_outputs(run_dir, args.channel_url, channel_info, videos, stats)

    print(f"Analyzed {len(videos)} videos.")
    print(f"Median views: {stats['median_views']:,}")
    print(f"Output directory: {run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
