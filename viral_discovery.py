"""Compliant Instagram trend discovery.

Uses Instagram's official hashtag endpoints and RSS metadata. Manual Instagram
links are accepted as references but are never fetched, downloaded, or copied.
"""
import json
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlparse

import requests

MEDIA_FIELDS = "id,caption,media_type,permalink,timestamp,like_count,comments_count"
DEFAULT_HASHTAGS = (
    "reels", "aitools", "artificialintelligence", "technology",
    "psychology", "science", "history", "business", "productivity",
)


def normalize_hashtag(value):
    value = str(value or "").strip().lstrip("#").lower()
    if not re.fullmatch(r"[a-z0-9_]{2,50}", value):
        raise ValueError(f"Invalid Instagram hashtag: {value!r}")
    return value


def parse_news_rss(xml_content, limit=10):
    import xml.etree.ElementTree as ET

    root = ET.fromstring(xml_content)
    items = []
    for item in root.findall("./channel/item")[:limit]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if title and link:
            items.append({
                "source": "news_rss",
                "title": title[:240],
                "url": link,
                "published": (item.findtext("pubDate") or "").strip(),
            })
    return items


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


def build_discovery_report(instagram, news, manual, errors, generated_at=None):
    """Return metadata-only report; never downloads or republishes source media."""
    generated_at = generated_at or datetime.now(timezone.utc).isoformat()
    return {
        "generated_at": generated_at,
        "niche": "mixed",
        "method": "official Instagram Graph API hashtag metadata + RSS + manual references",
        "copyright_policy": "Reference metadata only. Do not download, reuse, or imitate source media, scripts, captions, or audio.",
        "ranking_note": "Instagram candidates are ranked by available public interactions and interaction velocity, not views or reach.",
        "instagram_candidates": instagram,
        "news_candidates": news,
        "manual_references": manual,
        "source_errors": errors,
    }


def render_markdown(report):
    lines = [
        "# Viral-content discovery report",
        "",
        f"Generated: {report['generated_at']}",
        "",
        "Mixed-niche trend research. This report stores source metadata and short excerpts only; it does not download or repost source media.",
        "",
        "## Instagram hashtag candidates",
        "",
    ]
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
            f"   - Caption excerpt: {item.get('caption_excerpt', '')[:300]}",
        ])
    lines.extend(["", "## News topics", ""])
    for item in report["news_candidates"]:
        lines.append(f"- [{item['title']}]({item['url']})")
    lines.extend(["", "## Manually submitted references", ""])
    for item in report["manual_references"]:
        lines.append(f"- [{item['title']}]({item['url']}) — {item.get('notes', '')}")
    if not report["manual_references"]:
        lines.append("No manual references supplied. Add permitted reference links to trend_sources.json.")
    lines.extend(["", "## API/source issues", ""])
    if report["source_errors"]:
        for error in report["source_errors"]:
            lines.append(f"- #{error['hashtag']}: {error['error']}")
    else:
        lines.append("None reported.")
    lines.extend([
        "",
        "## Editorial rule",
        "",
        "Use this report to identify broad topics, audience questions, and storytelling patterns. Write a new script with original examples and wording. Do not copy source captions, scripts, footage, creator identity, or audio.",
        "",
    ])
    return "\n".join(lines)
