
import os
import csv
import requests
from datetime import datetime, timezone
from pathlib import Path
from dotenv import load_dotenv

# Project configuration
project_root = Path(__file__).resolve().parents[2]
load_dotenv(project_root / ".env")

token = os.getenv("INSTAGRAM_ACCESS_TOKEN")
ig_id = os.getenv("INSTAGRAM_BUSINESS_ID")
version = os.getenv("INSTAGRAM_API_VERSION")

if not all([token, ig_id, version]):
    raise SystemExit("Missing Instagram credentials.")

# Accounts to collect
accounts = {
    "Nike": "nike"
}

url = f"https://graph.facebook.com/{version}/{ig_id}"

headers = {
    "Authorization": f"Bearer {token}"
}

# Output configuration
output_path = project_root / "data/raw/instagram_api_posts.csv"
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
    "shares"
]

collected_at = datetime.now(timezone.utc).isoformat()
rows = []

# Fetch Instagram posts
for entity_name, username in accounts.items():

    print(f"Fetching Instagram posts for {entity_name}...")

    params = {
        "fields": (
            f"business_discovery.username({username})"
            "{username,followers_count,media_count,"
            "media.limit(25){id,caption,like_count,"
            "comments_count,timestamp,media_type,permalink}}"
        )
    }

    try:
        response = requests.get(
            url,
            params=params,
            headers=headers,
            timeout=30
        )
    except requests.RequestException:
        print(f"Network request failed for {username}.")
        continue

    if not response.ok:
        error = response.json().get("error", {})
        print(
            f"Failed to fetch {username}: "
            f"HTTP {response.status_code}, "
            f"API error code {error.get('code', 'unknown')}"
        )
        continue

    account_data = response.json().get(
        "business_discovery", {}
    )

    posts = account_data.get("media", {}).get("data", [])

    print("Followers:", account_data.get("followers_count"))
    print("Total posts:", account_data.get("media_count"))
    print("Posts retrieved:", len(posts))

    for post in posts:

        row = {
            "entity_name": entity_name,
            "platform": "Instagram",
            "post_url": post.get("permalink", ""),
            "published_at": post.get("timestamp", ""),
            "collected_at": collected_at,
            "views": "",
            "likes": post.get("like_count", ""),
            "comments": post.get("comments_count", ""),
            "shares": ""
        }

        rows.append(row)

# Save collected posts
if not rows:
    raise SystemExit("No Instagram posts were collected.")

write_header = (
    not output_path.exists()
    or output_path.stat().st_size == 0
)

with output_path.open(
    "a", newline="", encoding="utf-8"
) as file:

    writer = csv.DictWriter(file, fieldnames=columns)

    if write_header:
        writer.writeheader()

    writer.writerows(rows)

print(f"\nSuccessfully saved {len(rows)} Instagram posts.")
print(f"Output: {output_path}")
