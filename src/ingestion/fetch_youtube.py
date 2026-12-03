
import os
import csv
import re
import requests
import pandas as pd

from pathlib import Path
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse
from dotenv import load_dotenv


# ==========================================
# 1. PROJECT CONFIGURATION
# ==========================================

project_root = Path(__file__).resolve().parents[2]
load_dotenv(project_root / ".env")

api_key = os.getenv("YOUTUBE_API_KEY")

if not api_key:
    raise SystemExit("Missing YouTube API key.")

start_date = datetime.strptime(
    os.getenv("COLLECTION_START_DATE", "2026-09-01"),
    "%Y-%m-%d"
).replace(tzinfo=timezone.utc)

end_date = datetime.strptime(
    os.getenv("COLLECTION_END_DATE", "2026-11-30"),
    "%Y-%m-%d"
).replace(tzinfo=timezone.utc) + timedelta(days=1)

if start_date >= end_date:
    raise SystemExit("Invalid collection date range.")

BASE_URL = "https://www.googleapis.com/youtube/v3"
MAX_PAGES = 100

entities = pd.read_csv(
    project_root / "data/raw/entities.csv"
)

collected_at = datetime.now(timezone.utc).isoformat()

rows = []
seen_videos = set()
incomplete_accounts = []


# ==========================================
# 2. API REQUEST FUNCTION
# ==========================================

def youtube_request(endpoint, params):

    params = {**params, "key": api_key}

    try:
        response = requests.get(
            f"{BASE_URL}/{endpoint}",
            params=params,
            timeout=30
        )

        if not response.ok:
            raise RuntimeError(
                f"YouTube API error: HTTP {response.status_code}"
            )

        return response.json()

    except (requests.RequestException, ValueError):
        raise RuntimeError("YouTube API request failed.") from None


# ==========================================
# 3. RESOLVE YOUTUBE CHANNEL
# ==========================================

def get_channel(profile_url):

    if pd.isna(profile_url):
        return None

    parsed = urlparse(str(profile_url).strip())

    if parsed.hostname not in {
        "youtube.com", "www.youtube.com", "m.youtube.com"
    }:
        return None

    parts = parsed.path.strip("/").split("/")

    params = {
        "part": "snippet,contentDetails,statistics"
    }

    if parts[0].startswith("@"):
        params["forHandle"] = parts[0]

    elif len(parts) >= 2 and parts[0] == "user":
        params["forUsername"] = parts[1]

    elif len(parts) >= 2 and parts[0] == "channel":
        params["id"] = parts[1]

    else:
        return None

    result = youtube_request("channels", params)

    items = result.get("items", [])

    return items[0] if items else None


# ==========================================
# 4. DISCOVER UPLOADED VIDEOS
# ==========================================

def get_video_ids(playlist_id):

    video_ids = []
    page_token = None
    seen_tokens = set()

    for page in range(1, MAX_PAGES + 1):

        params = {
            "part": "contentDetails",
            "playlistId": playlist_id,
            "maxResults": 50
        }

        if page_token:
            params["pageToken"] = page_token

        result = youtube_request(
            "playlistItems", params
        )

        items = result.get("items", [])

        print(f"Page {page}: {len(items)} uploads found")

        for item in items:

            details = item.get("contentDetails", {})
            video_id = details.get("videoId")

            if video_id:
                video_ids.append(video_id)

        page_token = result.get("nextPageToken")

        if not page_token:
            return list(dict.fromkeys(video_ids)), True

        if page_token in seen_tokens:
            break

        seen_tokens.add(page_token)

    return list(dict.fromkeys(video_ids)), False


# ==========================================
# 5. FETCH VIDEO STATISTICS
# ==========================================

def get_video_details(video_ids):

    for i in range(0, len(video_ids), 50):

        batch = video_ids[i:i + 50]

        result = youtube_request(
            "videos",
            {
                "part": "snippet,statistics",
                "id": ",".join(batch)
            }
        )

        yield from result.get("items", [])


# ==========================================
# 6. COLLECT RESEARCH DATA
# ==========================================

for _, entity in entities.iterrows():

    entity_name = entity["name"]
    entity_type = entity["type"]

    print(f"\nFetching videos for {entity_name}...")

    try:
        channel = get_channel(entity["youtube_url"])

        if not channel:
            print("Channel could not be resolved.")
            incomplete_accounts.append(entity_name)
            continue

        playlist_id = channel["contentDetails"][
            "relatedPlaylists"
        ]["uploads"]

        channel_stats = channel.get("statistics", {})

        subscribers = (
            ""
            if channel_stats.get("hiddenSubscriberCount")
            else channel_stats.get("subscriberCount", "")
        )

        username = channel["snippet"].get(
            "customUrl", channel["id"]
        )

        print("Subscribers:", subscribers)

        video_ids, completed = get_video_ids(playlist_id)

        if not completed:
            incomplete_accounts.append(entity_name)
            print("Warning: pagination incomplete.")

        account_count = 0

        for video in get_video_details(video_ids):

            video_id = video["id"]

            snippet = video["snippet"]
            stats = video.get("statistics", {})

            published_at = datetime.fromisoformat(
                snippet["publishedAt"].replace("Z", "+00:00")
            )

            if not start_date <= published_at < end_date:
                continue

            if video_id in seen_videos:
                continue

            seen_videos.add(video_id)

            title = snippet.get("title", "")
            description = snippet.get("description", "")

            hashtags = re.findall(
                r"(?<!\w)#(\w+)",
                title + "\n" + description
            )

            row = {
                "entity_name": entity_name,
                "platform": "YouTube",
                "post_url": (
                    f"https://www.youtube.com/watch?v={video_id}"
                ),
                "published_at": published_at.isoformat(),
                "collected_at": collected_at,
                "views": stats.get("viewCount", ""),
                "likes": stats.get("likeCount", ""),
                "comments": stats.get("commentCount", ""),
                "shares": "",
                "entity_type": entity_type,
                "post_id": video_id,
                "username": username,
                "caption": description,
                "caption_length": len(description),
                "hashtags": "|".join(hashtags),
                "hashtag_count": len(hashtags),
                "media_type": "VIDEO",
                "followers_count": subscribers,
                "title": title
            }

            rows.append(row)
            account_count += 1

        print(
            f"{entity_name}: "
            f"{account_count} videos within date range"
        )

    except RuntimeError as error:
        print(error)
        incomplete_accounts.append(entity_name)


# ==========================================
# 7. SAVE DATASET
# ==========================================

if not rows:
    raise SystemExit("No YouTube videos collected.")

output_path = (
    project_root / "data/raw/youtube_api_posts.csv"
)

output_path.parent.mkdir(parents=True, exist_ok=True)

columns = list(rows[0].keys())

write_header = (
    not output_path.exists()
    or output_path.stat().st_size == 0
)

if not write_header:

    with output_path.open(
        "r", encoding="utf-8-sig", newline=""
    ) as file:

        existing_columns = next(csv.reader(file), [])

        if existing_columns != columns:
            raise SystemExit(
                "CSV schema changed. Rename the old CSV."
            )

with output_path.open(
    "a", newline="", encoding="utf-8"
) as file:

    writer = csv.DictWriter(
        file, fieldnames=columns
    )

    if write_header:
        writer.writeheader()

    writer.writerows(rows)

print("\n==========================================")
print("YOUTUBE COLLECTION SUMMARY")
print("==========================================")
print(f"Total videos collected: {len(rows)}")
print(f"Start date: {start_date.date()}")
print(f"End date: {(end_date - timedelta(days=1)).date()}")
print(f"Output: {output_path}")

if incomplete_accounts:
    print(
        "Incomplete accounts:",
        ", ".join(set(incomplete_accounts))
    )
else:
    print("All accounts completed pagination.")
