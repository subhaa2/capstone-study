import os
import requests
import csv
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
from urllib.parse import urlparse, parse_qs

api_key = os.environ.get("YOUTUBE_API_KEY")

if not api_key:
    raise SystemExit("Set YOUTUBE_API_KEY before running this script.")

project_root = Path(__file__).resolve().parents[2]
sample_posts = pd.read_csv(
    project_root / "data/raw/sample_posts.csv"
)

def extract_video_id(url):
    parsed = urlparse(url)

    if parsed.hostname in {"youtu.be", "www.youtu.be"}:
        return parsed.path.strip("/").split("/")[0]

    return parse_qs(parsed.query).get("v", [""])[0]


youtube_samples = sample_posts[
    sample_posts["platform"].str.strip().str.lower() == "youtube"
]

video_ids = [
    extract_video_id(url)
    for url in youtube_samples["post_url"]
]

# Remove empty IDs and duplicates while preserving order.
video_ids = list(dict.fromkeys(
    video_id for video_id in video_ids if video_id
))

if not video_ids:
    raise SystemExit("No YouTube video IDs found in sample_posts.csv.")

if len(video_ids) > 50:
    raise SystemExit("Use at most 50 unique videos for this request.")

response = requests.get(
    "https://www.googleapis.com/youtube/v3/videos",
    params={
        "part": "snippet,statistics",
        "id": ",".join(video_ids),
        "key": api_key,
    },
    timeout=30,
)

if response.status_code != 200:
    raise SystemExit(
        f"YouTube request failed (HTTP {response.status_code}). "
        "Check your key, API access, and quota."
    )

items = response.json().get("items", [])

if not items:
    raise SystemExit("No video found for this ID.")

output_path = project_root / "data/raw/youtube_api_posts.csv"
output_path.parent.mkdir(parents=True, exist_ok=True)

write_header = (
    not output_path.exists() or output_path.stat().st_size == 0
)

collected_at = datetime.now(timezone.utc).isoformat()

with output_path.open("a", newline="", encoding="utf-8") as file:
    writer = None

    for video in items:
        stats = video["statistics"]

        row = {
            "entity_name": video["snippet"]["channelTitle"],
            "platform": "YouTube",
            "post_url": (
                f"https://www.youtube.com/watch?v={video['id']}"
            ),
            "published_at": video["snippet"]["publishedAt"],
            "collected_at": collected_at,
            "views": stats.get("viewCount", ""),
            "likes": stats.get("likeCount", ""),
            "comments": stats.get("commentCount", ""),
            "shares": "",
        }

        if writer is None:
            writer = csv.DictWriter(file, fieldnames=list(row))
            if write_header:
                writer.writeheader()

        writer.writerow(row)
        print("Saved:", video["snippet"]["title"])

print(f"Saved {len(items)} videos to {output_path}")

returned_ids = {video["id"] for video in items}
missing_ids = set(video_ids) - returned_ids

if missing_ids:
    print("Videos not returned:", ", ".join(sorted(missing_ids)))