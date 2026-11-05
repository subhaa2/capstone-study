from pathlib import Path

import pandas as pd
import streamlit as st

project_root = Path(__file__).resolve().parents[1]
posts = pd.read_csv(project_root / "data/raw/youtube_api_posts.csv")

posts["collected_at"] = pd.to_datetime(
    posts["collected_at"], utc=True, errors="raise"
)

# Keep the latest observation for each video.
posts = (
    posts.sort_values("collected_at")
    .drop_duplicates(subset=["platform", "post_url"], keep="last")
    .reset_index(drop=True)
)

st.caption("Showing the latest collected counts for each video.")

st.title("Social Media Engagement Dashboard")

brand = st.selectbox("Choose a brand or event", posts["entity_name"].unique())
filtered = posts[posts["entity_name"] == brand]

views, likes, comments = st.columns(3)

def format_total(column):
    total = filtered[column].sum(min_count=1)
    return "Unavailable" if pd.isna(total) else f"{total:,.0f}"


views.metric("Views", format_total("views"))
likes.metric("Likes", format_total("likes"))
comments.metric("Comments", format_total("comments"))

st.subheader("Posts")
st.dataframe(filtered, use_container_width=True)

st.subheader("Likes and comments by platform")

engagement = filtered.groupby("platform")[["likes", "comments"]].sum(min_count=1)

st.bar_chart(engagement)

st.subheader("YouTube engagement by brand")

youtube_posts = posts[posts["platform"] == "YouTube"]

brand_comparison = youtube_posts.groupby("entity_name")[
    ["likes", "comments"]
].mean()

st.bar_chart(brand_comparison)

st.caption(
    "Average likes and comments per collected YouTube post. "
    "Missing values are excluded. This small sample is exploratory."
)

st.subheader("YouTube sample size by brand")
st.dataframe(
    youtube_posts.groupby("entity_name")
    .size()
    .rename("Posts collected")
)

st.subheader("YouTube interactions per 100 views")

youtube_rates = youtube_posts.copy()

# Require views, likes, and comments to be available.
valid = (
    youtube_rates["views"].gt(0)
    & youtube_rates["likes"].notna()
    & youtube_rates["comments"].notna()
)

youtube_rates = youtube_rates.loc[valid].copy()

youtube_rates["Interactions per 100 views"] = (
    (youtube_rates["likes"] + youtube_rates["comments"])
    / youtube_rates["views"]
    * 100
)

brand_rates = youtube_rates.groupby("entity_name")[
    ["Interactions per 100 views"]
].mean()

st.bar_chart(brand_rates)

st.caption(
    "Mean of each video's (likes + comments) ÷ views × 100. "
    "Excludes videos with missing counts or zero views. "
    "This measures interactions relative to views, not unique people."
)