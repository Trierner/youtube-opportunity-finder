# YouTube Opportunity Finder

MVP CLI tool for analyzing a YouTube channel and exporting video performance files.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Usage

```bash
python analyze_channel.py "URL_DEL_CANAL"
```

If your system does not expose `python`, use `python3` instead.

Optional limit for quicker test runs:

```bash
python analyze_channel.py "URL_DEL_CANAL" --limit 25
```

## Output

Each run creates a timestamped folder inside `output/` containing:

- `videos.csv`: title, URL, date, views, duration, description, and tags when available.
- `videos.xlsx`: Excel workbook with video data, summary, top videos, highlighted videos, and weak videos.
- `channel_analysis.json`: structured channel data, stats, and videos.
- `summary.txt`: readable summary with median views, top videos, highlighted videos, and weak videos.
- `prompt_analysis.txt`: Spanish Claude-style prompt with channel metadata, stats, and the full video list.

## Notes

- The tool uses `yt-dlp` to extract channel/video metadata.
- Channel home URLs are expanded into the videos/shorts tabs so navigation tabs are not treated as videos.
- Highlighted videos are defined as videos with at least 3x the channel median views.
- Weak videos are defined as videos with at most 0.5x the channel median views.
- Some channels or videos may hide fields such as views, dates, or durations.
