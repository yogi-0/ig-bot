"""Compliant cross-platform trend intelligence for original short-form content.

Sources are limited to official APIs and public RSS feeds. Instagram references
are metadata-only: source videos, scripts, captions, and audio are never copied.
"""
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests
import xml.etree.ElementTree as ET

MEDIA_FIELDS = "id,caption,media_type,permalink,timestamp,like_count,comments_count"
DEFAULT_HASHTAGS = (
    "reels", "aitools", "artificialintelligence", "technology",
    "psychology", "science", "history", "business", "productivity",
)
REDDIT_FEEDS = (
    "technology", "science", "todayilearned", "AskReddit",
    "India", "Entrepreneur", "artificial",
)
STOPWORDS = {
    "about", "after", "again", "also", "because", "being", "between",
    "could", "first", "from", "have", "into", "just", "more", "most",
    "other", "over", "said", "some", "than", "that", "their", "there",
    "these", "they", "this", "those", "through", "under", "very", "what",
    "when", "where", "which", "while", "with", "would", "your", "will",
    "were", "been", "being", "have", "has", "how", "why", "what", "who",
    "today", "latest", "video", "videos", "watch", "explained", "news",
}


def normalize_hashtag(value):
    value = str(value or "").strip().lstrip("#").lower()
    if not re.fullmatch(r"[a-z0-9_]{2,50}", value):
        raise ValueError(f"Invalid Instagram hashtag: {value!r}")
    return value


def parse_news_rss(xml_content, limit=10, source="news_rss"):
    root = ET.fromstring(xml_content)
    items = []
    for item in root.findall("./channel/item")[:limit]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if title and link:
            items.append({
                "source": source,
                "title": title[:240],
                "url": link,
                "published": (item.findtext("pubDate") or "").strip(),
            })
    return items


def parse_atom_feed(xml_content, limit=20, source="reddit_rss"):
    import xml.etree.ElementTree as ET

    root = ET.fromstring(xml_content)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    items = []
    for entry in root.findall("atom:entry", ns)[:limit]:
        title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
        link_node = entry.find("atom:link", ns)
        link = link_node.get("href", "") if link_node is not None else ""
        published = (
            entry.findtext("atom:published", default="", namespaces=ns)
            or entry.findtext("atom:updated", default="", namespaces=ns)
        )
        if title and link:
            items.append({
                "source": source,
                "title": title[:240],
                "url": link,
                "published": published,
            })
    return items


def fetch_google_trends(http_get=requests.get):
    response = http_get(
        "https://trends.google.com/trending/rss",
        params={"geo": "IN"},
        headers={"User-Agent": "ig-bot-trend-research/1.0"},
        timeout=(10, 30),
    )
    response.raise_for_status()
    return parse_news_rss(response.content, limit=30, source="google_trends_india")


def fetch_reddit_trends(http_get=requests.get, subreddits=REDDIT_FEEDS):
    items, errors = [], []
    for subreddit in subreddits:
        try:
            response = http_get(
                f"https://www.reddit.com/r/{subreddit}/.rss",
                headers={"User-Agent": "ig-bot-trend-research/1.0 (RSS reader)"},
                timeout=(10, 20),
            )
            response.raise_for_status()
            items.extend(parse_atom_feed(response.content, limit=20, source=f"reddit:r/{subreddit}"))
        except (requests.RequestException, ValueError, ET.ParseError):
            errors.append({"source": f"reddit:r/{subreddit}", "error": "FeedUnavailable"})
    return items, errors


def _duration_seconds(value):
    match = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value or "")
    if not match:
        return None
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def fetch_youtube_popular(api_key, http_get=requests.get, region_code="IN", limit=50):
    """Use YouTube Data API's public mostPopular chart; no scraping."""
    if not api_key:
        return [], [{"source": "youtube", "error": "YOUTUBE_API_KEY not configured"}]
    response = http_get(
        "https://youtube.googleapis.com/youtube/v3/videos",
        params={
            "part": "snippet,statistics,contentDetails",
            "chart": "mostPopular",
            "regionCode": region_code,
            "maxResults": min(50, max(1, int(limit))),
            "key": api_key,
        },
        timeout=(10, 30),
    )
    response.raise_for_status()
    items = []
    now = datetime.now(timezone.utc)
    for video in response.json().get("items", []):
        snippet = video.get("snippet") or {}
        stats = video.get("statistics") or {}
        video_id = video.get("id")
        if not video_id:
            continue
        published = snippet.get("publishedAt")
        age_hours = None
        if published:
            posted = datetime.fromisoformat(published.replace("Z", "+00:00"))
            age_hours = max(1.0, (now - posted.astimezone(timezone.utc)).total_seconds() / 3600)
        views = max(0, int(stats.get("viewCount") or 0))
        likes = max(0, int(stats.get("likeCount") or 0))
        comments = max(0, int(stats.get("commentCount") or 0))
        duration = _duration_seconds((video.get("contentDetails") or {}).get("duration", ""))
        items.append({
            "source": "youtube_most_popular_in",
            "title": str(snippet.get("title", ""))[:240],
            "channel": str(snippet.get("channelTitle", ""))[:120],
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "published": published or "",
            "view_count": views,
            "like_count": likes,
            "comments_count": comments,
            "duration_seconds": duration,
            "short_candidate": duration is not None and duration <= 90,
            "views_per_hour": round(views / age_hours, 2) if age_hours else None,
            "engagement_rate": round((likes + comments) / views, 5) if views else None,
        })
    items.sort(
        key=lambda item: (
            item.get("views_per_hour") or 0,
            item.get("engagement_rate") or 0,
        ),
        reverse=True,
    )
    return items, []


def load_manual_references(path):
    path = Path(path)
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, list):
        raise ValueError("trend_sources.json must contain a JSON array")
    results = []
    for entry in data[:50]:
        if not isinstance(entry, dict):
            continue
        url = str(entry.get("url", "")).strip()
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname not in {
            "instagram.com", "www.instagram.com"
        }:
            continue
        if not re.match(r"^/(reel|reels|p|tv)/[A-Za-z0-9_-]+/?$", parsed.path):
            continue
        title = str(entry.get("title", "")).strip()
        caption = str(entry.get("caption", "")).strip()
        notes = str(entry.get("notes", "")).strip()
        results.append({
            "source": "manual_reference",
            "title": title[:240] or "Manually submitted Instagram reference",
            "url": url,
            "caption_excerpt": caption[:600],
            "notes": notes[:500],
        })
    return results


def discover_instagram_hashtags(graph_get, user_id, hashtags, per_hashtag=10):
    """Read public hashtag top-media metadata via the official Graph API."""
    candidates = []
    errors = []
    for raw_tag in hashtags:
        try:
            tag = normalize_hashtag(raw_tag)
            found = graph_get(
                "ig_hashtag_search",
                params={"user_id": user_id, "q": tag},
            )
            hashtag_id = found["data"][0]["id"]
            page = graph_get(
                f"{hashtag_id}/top_media",
                params={"user_id": user_id, "fields": MEDIA_FIELDS, "limit": per_hashtag},
            )
            for media in page.get("data", []):
                permalink = media.get("permalink")
                if not permalink:
                    continue
                timestamp = media.get("timestamp")
                age_hours = None
                if timestamp:
                    posted = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
                    if posted.tzinfo is not None:
                        age_hours = max(
                            1.0,
                            (datetime.now(timezone.utc) - posted.astimezone(timezone.utc)).total_seconds() / 3600,
                        )
                likes = max(0, int(media.get("like_count") or 0))
                comments = max(0, int(media.get("comments_count") or 0))
                interactions = likes + 2 * comments
                velocity = round(interactions / age_hours, 2) if age_hours else None
                candidates.append({
                    "source": "instagram_graph_api",
                    "hashtag": tag,
                    "media_id": str(media.get("id", "")),
                    "title": (media.get("caption") or "").strip()[:240] or f"Top media for #{tag}",
                    "caption_excerpt": (media.get("caption") or "").strip()[:600],
                    "url": permalink,
                    "timestamp": timestamp,
                    "like_count": likes,
                    "comments_count": comments,
                    "interaction_score": interactions,
                    "interaction_velocity_per_hour": velocity,
                    "media_type": media.get("media_type", ""),
                })
        except (KeyError, IndexError, TypeError, ValueError, RuntimeError, OSError, requests.RequestException) as exc:
            errors.append({"hashtag": str(raw_tag), "error": type(exc).__name__})
    candidates.sort(
        key=lambda item: (
            item.get("interaction_velocity_per_hour") or 0,
            item.get("interaction_score") or 0,
        ),
        reverse=True,
    )
    return candidates, errors


def build_topic_opportunities(collections, limit=15):
    """Find recurring terms/phrases across sources without copying source wording."""
    signals = {}
    for source, items in collections.items():
        for item in items:
            title = str(item.get("title", ""))
            words = [
                word for word in re.findall(r"[a-zA-Z][a-zA-Z0-9'-]{1,}", title.lower())
                if len(word) >= 2 and word not in STOPWORDS
            ]
            phrases = set(words)
            phrases.update(" ".join(words[index:index + 2]) for index in range(len(words) - 1))
            for phrase in phrases:
                entry = signals.setdefault(phrase, {"sources": set(), "mentions": 0, "examples": []})
                entry["sources"].add(source)
                entry["mentions"] += 1
                if len(entry["examples"]) < 3 and title not in entry["examples"]:
                    entry["examples"].append(title[:180])
    ranked = []
    for phrase, entry in signals.items():
        source_count = len(entry["sources"])
        if len(phrase) < 5:
            continue
        score = source_count * 20 + min(entry["mentions"], 10) * 2 + (5 if " " in phrase else 0)
        ranked.append({
            "topic": phrase,
            "score": score,
            "source_count": source_count,
            "sources": sorted(entry["sources"]),
            "mentions": entry["mentions"],
            "evidence_titles": entry["examples"],
            "original_reel_angle": (
                f"Explain what people misunderstand about {phrase}, show one useful example, "
                "and give a practical takeaway. Verify the facts independently."
            ),
        })
    ranked.sort(key=lambda item: (item["score"], item["mentions"]), reverse=True)
    return ranked[:limit]


def add_historical_signals(report, history_path, max_snapshots=30):
    """Compare this run with saved snapshots and append a compact history record."""
    history_path = Path(history_path)
    history_path.parent.mkdir(parents=True, exist_ok=True)
    history = []
    if history_path.exists():
        with history_path.open(encoding="utf-8") as file:
            for line in file:
                try:
                    record = json.loads(line)
                    if isinstance(record, dict) and isinstance(record.get("topics"), list):
                        history.append(record)
                except json.JSONDecodeError:
                    continue
    history = history[-max_snapshots:]
    previous = {}
    seen_in_runs = {}
    for snapshot in history:
        snapshot_topics = {}
        for item in snapshot.get("topics", []):
            topic = str(item.get("topic", "")).strip().lower()
            if topic:
                snapshot_topics[topic] = int(item.get("score", 0))
                seen_in_runs[topic] = seen_in_runs.get(topic, 0) + 1
        previous = snapshot_topics

    for item in report.get("topic_opportunities", []):
        topic = item["topic"].lower()
        prior_score = previous.get(topic)
        item["historical_runs"] = seen_in_runs.get(topic, 0)
        item["previous_score"] = prior_score
        item["score_change"] = item["score"] - prior_score if prior_score is not None else None
        if prior_score is None:
            item["momentum"] = "new"
        elif item["score"] > prior_score:
            item["momentum"] = "rising"
        else:
            item["momentum"] = "recurring"

    record = {
        "generated_at": report.get("generated_at", datetime.now(timezone.utc).isoformat()),
        "topics": [
            {"topic": item["topic"], "score": item["score"], "source_count": item["source_count"]}
            for item in report.get("topic_opportunities", [])
        ],
    }
    with history_path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record, ensure_ascii=False) + "\n")
    report["historical_context"] = {
        "snapshots_analyzed": len(history),
        "snapshots_retained": min(len(history) + 1, max_snapshots),
        "history_file": history_path.name,
    }
    return report


def build_discovery_report(instagram, news, manual, errors, generated_at=None,
                           youtube=None, trends=None, reddit=None):
    """Return cross-platform trend report; source media is never downloaded."""
    youtube = youtube or []
    trends = trends or []
    reddit = reddit or []
    collections = {
        "instagram": instagram,
        "youtube": youtube,
        "google_trends": trends,
        "reddit": reddit,
        "google_news": news,
        "manual_references": manual,
    }
    return {
        "generated_at": generated_at or datetime.now(timezone.utc).isoformat(),
        "niche": "mixed",
        "method": "Instagram Graph API + YouTube Data API + Google Trends RSS + Reddit RSS + Google News RSS + manual references",
        "copyright_policy": "Metadata and links for research only. Do not download, reuse, or imitate source media, scripts, captions, or audio.",
        "ranking_note": "Cross-source topic scores indicate repeated attention, not guaranteed virality. YouTube statistics are public video metrics; Instagram values are limited to fields returned by Meta.",
        "instagram_candidates": instagram,
        "youtube_candidates": youtube,
        "google_trends": trends,
        "reddit_discussions": reddit,
        "news_candidates": news,
        "manual_references": manual,
        "topic_opportunities": build_topic_opportunities(collections),
        "source_errors": errors,
    }


def render_markdown(report):
    lines = [
        "# Cross-platform viral-content intelligence",
        "",
        f"Generated: {report['generated_at']}",
        "",
        "Mixed-niche research across permitted public sources. This report stores metadata and links; it does not download or repost source media.",
        "",
        "## Best topic opportunities across sources",
        "",
    ]
    opportunities = report.get("topic_opportunities", [])
    if not opportunities:
        lines.append("Not enough cross-source signals yet. Run discovery again after configuring more sources.")
    for index, item in enumerate(opportunities, 1):
        lines.extend([
            f"{index}. **{item['topic']}** — score {item['score']}; {item['source_count']} source groups; {item['mentions']} mentions; momentum: {item.get('momentum', 'untracked')}",
            f"   - Sources: {', '.join(item['sources'])}",
            f"   - Original Reel angle: {item['original_reel_angle']}",
            f"   - Evidence: {' | '.join(item['evidence_titles'])}",
        ])
    lines.extend(["", "## YouTube India popular videos", ""])
    for index, item in enumerate(report.get("youtube_candidates", [])[:20], 1):
        duration = item.get("duration_seconds")
        label = "short candidate (≤90s)" if item.get("short_candidate") else f"{duration}s" if duration is not None else "duration unavailable"
        lines.append(
            f"{index}. **{item['title']}** — {item.get('view_count', 0):,} views; "
            f"{item.get('views_per_hour') or 0:,.0f} views/hour; {label}"
        )
        lines.append(f"   - Channel: {item.get('channel', '')}; [Watch]({item.get('url', '#')})")
    lines.extend(["", "## Instagram hashtag candidates", ""])
    candidates = report["instagram_candidates"]
    if not candidates:
        lines.append("No Instagram candidates returned. Check API permissions, hashtag availability, and token configuration.")
    for index, item in enumerate(candidates, 1):
        velocity = item.get("interaction_velocity_per_hour")
        signal = f"{item.get('interaction_score', 0)} weighted interactions"
        if velocity is not None:
            signal += f", {velocity}/hour"
        lines.extend([
            f"{index}. **{item['title']}**",
            f"   - Hashtag: #{item.get('hashtag', '')}; signal: {signal}",
            f"   - Reference: {item['url']}",
        ])
    for heading, key in (("Google Trends India", "google_trends"), ("Reddit discussions", "reddit_discussions"), ("Google News", "news_candidates")):
        lines.extend(["", f"## {heading}", ""])
        for item in report.get(key, [])[:20]:
            lines.append(f"- [{item['title']}]({item.get('url', '#')})")
        if not report.get(key):
            lines.append("No results returned.")
    lines.extend(["", "## Manually submitted Instagram references", ""])
    for item in report["manual_references"]:
        lines.append(f"- [{item['title']}]({item['url']}) — {item.get('notes', '')}")
    if not report["manual_references"]:
        lines.append("No manual references supplied.")
    lines.extend(["", "## API/source issues", ""])
    if report["source_errors"]:
        for error in report["source_errors"]:
            lines.append(f"- {error.get('source', error.get('hashtag', 'source'))}: {error['error']}")
    else:
        lines.append("None reported.")
    lines.extend([
        "",
        "## Editorial rule",
        "",
        "Use repeated topic signals to choose subjects and broad storytelling lessons. Create new scripts, examples, visuals, and narration. Do not copy source captions, scripts, footage, creator identity, or audio.",
        "",
    ])
    return "\n".join(lines)
