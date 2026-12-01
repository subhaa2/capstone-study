import os
import requests
from dotenv import load_dotenv

load_dotenv()

token = os.getenv("INSTAGRAM_ACCESS_TOKEN")
ig_id = os.getenv("INSTAGRAM_BUSINESS_ID")
version = os.getenv("INSTAGRAM_API_VERSION")

if not all([token, ig_id, version]):
    raise ValueError("Missing Instagram credentials")

url = f"https://graph.facebook.com/{version}/{ig_id}"

params = {
    "fields": (
        "business_discovery.username(nike)"
        "{username,followers_count,media_count}"
    )
}

headers = {
    "Authorization": f"Bearer {token}"
}

response = requests.get(
    url,
    params=params,
    headers=headers,
    timeout=30
)

if response.ok:
    print(response.json())
else:
    print("API request failed:", response.status_code)
    print(response.json())