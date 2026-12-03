
import os
import csv
import re
import time
import requests
import pandas as pd

from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlparse
from dotenv import load_dotenv


# ==========================================
# 1. PROJECT CONFIGURATION
# ==========================================

project_root = Path(__file__).resolve().parents[2]
load_dotenv(project_root / ".env")

token = os.getenv("INSTAGRAM_ACCESS_TOKEN")
ig_id = os.getenv("INSTAGRAM_BUSINESS_ID")
version = os.getenv("INSTAGRAM_API_VERSION")

if not all([token, ig_id, version]):
    raise SystemExit("Missing Instagram credentials.")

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

PAGE_SIZE = 25
MAX_PAGES = 100

url = f"https://graph.facebook.com/{version}/{ig_id}"

headers = {
    "Authorization": f"Bearer {token}"
}


# ==========================================
# 2. LOAD RESEARCH ENTITIES
# ==========================================

entities = pd.read_csv(
    project_root / "data/raw/entities.csv"
)


def extract_instagram_username(profile_url):

    if pd.isna(profile_url):
        return None

    parsed = urlparse(str(profile_url).strip())

    if parsed.hostname not in {
        "instagram.com", "www.instagram.com"
    }:
        return None

    username = parsed.path.strip("/")

    if not re.fullmatch(r"[A-Za-z0-9_.]+", username):
        return None

    return username


# ==========================================
# 3. OUTPUT CONFIGURATION
# ==========================================

output_path = (
    project_root / "data/raw/instagram_api_posts.csv"
)

output_path.parent.mkdir(parents=True, exist_ok=True)

columns = [
    "entity_name",
    "platform",
    "post_url",
    "published_at",
    "collected_at",
    "views",
    "likes",
    "comments",
    "shares",
    "entity_type",
    "post_id",
    "username",
    "caption",
    "caption_length",
    "hashtags",
    "hashtag_count",
    "media_type",
    "followers_count"
]

collected_at = datetime.now(timezone.utc).isoformat()

rows = []
seen_posts = set()
incomplete_accounts = []


# ==========================================
# 4. API REQUEST FUNCTION
# ==========================================

def fetch_page(username, cursor=None):

    media_field = f"media.limit({PAGE_SIZE})"

    if cursor:
        media_field += f".after({cursor})"

    fields = (
        f"business_discovery.username({username})"
        "{username,followers_count,media_count,"
        f"{media_field}"
        "{id,caption,like_count,comments_count,"
        "timestamp,media_type,permalink}}"
    )

    for attempt in range(3):

        try:
            response = requests.get(
                url,
                params={"fields": fields},
                headers=headers,
                timeout=30
            )

            if response.status_code == 429 or (
                response.status_code >= 500
            ):
                time.sleep(2 ** (attempt + 1))
                continue

            if not response.ok:
                error = response.json().get("error", {})

                print(
                    f"API error: HTTP {response.status_code}, "
                    f"code {error.get('code', 'unknown')}"
                )

                return None

            return response.json().get(
                "business_discovery"
            )

        except (requests.RequestException, ValueError):
            print(f"Request failed. Attempt {attempt + 1}")
            time.sleep(2 ** (attempt + 1))

    return None


# ==========================================
# 5. COLLECT POSTS
# ==========================================

for _, entity in entities.iterrows():

    entity_name = entity["name"]
    entity_type = entity["type"]

    username = extract_instagram_username(
        entity["instagram_url"]
    )

    if not username:
        print(f"Skipping {entity_name}: invalid URL")
        incomplete_accounts.append(entity_name)
        continue

    print(f"\nFetching posts for {entity_name}...")

    cursor = None
    seen_cursors = set()
    account_count = 0
    completed = False

    for page in range(1, MAX_PAGES + 1):

        account_data = fetch_page(username, cursor)

        if account_data is None:
            print("Collection interrupted.")
            break

        followers = account_data.get("followers_count", "")

        media = account_data.get("media", {})
        posts = media.get("data", [])

        if not posts:
            completed = True
            break

        print(f"Page {page}: {len(posts)} posts retrieved")

        for post in posts:

            post_id = post.get("id")
            timestamp = post.get("timestamp")

            if not post_id or not timestamp:
                continue

            published_at = datetime.fromisoformat(
                timestamp.replace("Z", "+00:00")
            )

            # Only retain posts within the research period
            if not start_date <= published_at < end_date:
                continue

            # Prevent duplicate posts within this run
            if post_id in seen_posts:
                continue

            seen_posts.add(post_id)

            caption = post.get("caption") or ""

            hashtags = re.findall(
                r"(?<!\w)#(\w+)", caption
            )

            row = {
                "entity_name": entity_name,
                "platform": "Instagram",
                "post_url": post.get("permalink", ""),
                "published_at": published_at.isoformat(),
                "collected_at": collected_at,
                "views": "",
                "likes": post.get("like_count", ""),
                "comments": post.get("comments_count", ""),
                "shares": "",
                "entity_type": entity_type,
                "post_id": post_id,
                "username": username,
                "caption": caption,
                "caption_length": len(caption),
                "hashtags": "|".join(hashtags),
                "hashtag_count": len(hashtags),
                "media_type": post.get("media_type", ""),
                "followers_count": followers
            }

            rows.append(row)
            account_count += 1

        # Retrieve the next page using its cursor
        paging = media.get("paging", {})

        next_cursor = paging.get(
            "cursors", {}
        ).get("after")

        if not paging.get("next"):
            completed = True
            break

        if not next_cursor or next_cursor in seen_cursors:
            print("Missing or repeated pagination cursor.")
            break

        seen_cursors.add(next_cursor)
        cursor = next_cursor

        time.sleep(1)

    if not completed:
        incomplete_accounts.append(entity_name)
        print("Warning: account collection may be incomplete.")

    print(
        f"{entity_name}: "
        f"{account_count} posts within date range"
    )


# ==========================================
# 6. SAVE DATASET
# ==========================================

if not rows:
    raise SystemExit("No Instagram posts collected.")

write_header = (
    not output_path.exists()
    or output_path.stat().st_size == 0
)

# Prevent mixing old and new CSV formats
if not write_header:
    with output_path.open(
        "r", encoding="utf-8-sig", newline=""
    ) as file:

        existing_columns = next(csv.reader(file), [])

        if existing_columns != columns:
            raise SystemExit(
                "CSV schema has changed. "
                "Rename the old CSV before running again."
            )

with output_path.open(
    "a", newline="", encoding="utf-8"
) as file:

    writer = csv.DictWriter(file, fieldnames=columns)

    if write_header:
        writer.writeheader()

    writer.writerows(rows)

print("\n==========================================")
print("INSTAGRAM COLLECTION SUMMARY")
print("==========================================")
print(f"Total posts collected: {len(rows)}")
print(f"Start date: {start_date.date()}")
print(f"End date: {(end_date - timedelta(days=1)).date()}")
print(f"Output: {output_path}")

if incomplete_accounts:
    print("Incomplete accounts:", ", ".join(incomplete_accounts))
else:
    print("All accounts completed pagination.")
