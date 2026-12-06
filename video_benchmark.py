#!/usr/bin/env python3
"""Opt-in cloud video provider benchmark. Never publishes or edits production Reels."""
import argparse
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "build" / "video-benchmark"
PROMPT = (
    "Vertical 9:16 cinematic documentary shot, 5 seconds. A tiny lone astronaut "
    "stands on the edge of a vast dark lunar crater at blue hour; the camera makes "
    "a slow controlled push-in while fine lunar dust drifts across the foreground, "
    "Earth hangs large and luminous on the horizon. Photorealistic, physically "
    "plausible movement, coherent stable subject, rich cinematic lighting, "
    "high detail. One continuous shot, no cuts, no text, no logos, no watermark."
)
TIMEOUT = (15, 120)


def safe_error(response):
    try:
        data = response.json()
        message = data.get("error") or data.get("message") or data.get("detail")
        if isinstance(message, dict):
            message = message.get("message") or message.get("type")
        if isinstance(message, str):
            return message[:500]
    except (ValueError, requests.RequestException):
        pass
    return f"HTTP {response.status_code}"


def download_video(url, destination, headers=None):
    response = requests.get(url, headers=headers or {}, stream=True, timeout=(15, 180))
    response.raise_for_status()
    content_type = response.headers.get("content-type", "").lower()
    if "video" not in content_type and "octet-stream" not in content_type:
        raise RuntimeError(f"Provider returned unexpected content type: {content_type or 'missing'}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    with destination.open("wb") as handle:
        for chunk in response.iter_content(1024 * 1024):
            if chunk:
                total += len(chunk)
                if total > 250 * 1024 * 1024:
                    raise RuntimeError("Video exceeded 250 MB benchmark safety limit")
                handle.write(chunk)
    if total < 10_000:
        destination.unlink(missing_ok=True)
        raise RuntimeError("Downloaded video is unexpectedly small")
    return total


def run_agnes():
    if os.getenv("AGNES_BENCHMARK_ALLOW_GENERATION") != "1":
        return {"provider": "Agnes", "model": "agnes-video-2.5-flash", "status": "skipped", "reason": "Agnes generation is not explicitly enabled"}
    key = os.getenv("AGNES_API_KEY", "").strip()
    if not key:
        return {"provider": "Agnes", "model": "agnes-video-2.5-flash", "status": "skipped", "reason": "AGNES_API_KEY is not configured"}
    base = os.getenv("AGNES_BASE_URL", "https://apihub.agnes-ai.com").rstrip("/")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    payload = {
        "model": "agnes-video-2.5-flash",
        "prompt": PROMPT,
        "mode": "text",
        "seconds": "5",
        "size": "720P",
        "aspect_ratio": "9:16",
    }
    started = time.monotonic()
    response = requests.post(f"{base}/v1/videos", headers=headers, json=payload, timeout=TIMEOUT)
    if response.status_code >= 400:
        raise RuntimeError(f"Agnes create failed: {safe_error(response)}")
    data = response.json()
    video_id = data.get("video_id") or data.get("id")
    if not isinstance(video_id, str) or not video_id:
        raise RuntimeError("Agnes response did not include video_id")
    deadline = time.monotonic() + int(os.getenv("VIDEO_BENCHMARK_TIMEOUT", "900"))
    while time.monotonic() < deadline:
        poll = requests.get(
            f"{base}/agnesapi",
            params={"video_id": video_id, "model_name": "agnes-video-2.5-flash"},
            headers=headers,
            timeout=TIMEOUT,
        )
        if poll.status_code == 429:
            time.sleep(20)
            continue
        if poll.status_code >= 400:
            raise RuntimeError(f"Agnes poll failed: {safe_error(poll)}")
        status_data = poll.json()
        status = str(status_data.get("status", "")).lower()
        if status in {"completed", "succeeded", "success"}:
            url = status_data.get("url")
            if not isinstance(url, str) or not url.startswith("https://"):
                raise RuntimeError("Agnes completed response did not contain an HTTPS video URL")
            size = download_video(url, OUT / "agnes-video-2.5-flash.mp4")
            return {
                "provider": "Agnes", "model": "agnes-video-2.5-flash", "status": "success",
                "seconds_elapsed": round(time.monotonic() - started, 1),
                "file": "agnes-video-2.5-flash.mp4", "bytes": size,
                "provider_status": status,
            }
        if status in {"failed", "error", "cancelled", "canceled"}:
            raise RuntimeError(f"Agnes generation status: {status}; {str(status_data.get('error', ''))[:300]}")
        time.sleep(12)
    raise TimeoutError("Agnes generation exceeded benchmark timeout")


def run_replicate():
    token = os.getenv("REPLICATE_API_TOKEN", "").strip()
    if not token:
        return {"provider": "Replicate", "model": "minimax/video-01", "status": "skipped", "reason": "REPLICATE_API_TOKEN is not configured"}
    if os.getenv("VIDEO_BENCHMARK_ALLOW_PAID") != "1":
        return {"provider": "Replicate", "model": "minimax/video-01", "status": "skipped", "reason": "Potentially billable API test not explicitly enabled"}
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    started = time.monotonic()
    response = requests.post(
        "https://api.replicate.com/v1/models/minimax/video-01/predictions",
        headers={**headers, "Prefer": "wait=60"},
        json={"input": {"prompt": PROMPT}},
        timeout=(15, 90),
    )
    if response.status_code >= 400:
        raise RuntimeError(f"Replicate create failed: {safe_error(response)}")
    data = response.json()
    poll_url = (data.get("urls") or {}).get("get")
    if not isinstance(poll_url, str) or not poll_url.startswith("https://api.replicate.com/"):
        raise RuntimeError("Replicate response did not contain a valid polling URL")
    deadline = time.monotonic() + int(os.getenv("VIDEO_BENCHMARK_TIMEOUT", "900"))
    while time.monotonic() < deadline:
        status = data.get("status")
        if status == "succeeded":
            output = data.get("output")
            if isinstance(output, list):
                output = output[0] if output else None
            if isinstance(output, dict):
                output = output.get("url")
            if not isinstance(output, str) or not output.startswith("https://"):
                raise RuntimeError("Replicate succeeded without an HTTPS output URL")
            size = download_video(output, OUT / "replicate-minimax-video-01.mp4")
            return {
                "provider": "Replicate", "model": "minimax/video-01", "status": "success",
                "seconds_elapsed": round(time.monotonic() - started, 1),
                "file": "replicate-minimax-video-01.mp4", "bytes": size,
                "provider_status": status,
            }
        if status in {"failed", "canceled"}:
            detail = data.get("error") or status
            raise RuntimeError(f"Replicate generation failed: {str(detail)[:500]}")
        time.sleep(8)
        poll = requests.get(poll_url, headers=headers, timeout=TIMEOUT)
        if poll.status_code >= 400:
            raise RuntimeError(f"Replicate poll failed: {safe_error(poll)}")
        data = poll.json()
    raise TimeoutError("Replicate generation exceeded benchmark timeout")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--providers", default="agnes,replicate")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    providers = [item.strip().lower() for item in args.providers.split(",") if item.strip()]
    for provider in providers:
        try:
            if provider == "agnes":
                result = run_agnes()
            elif provider == "replicate":
                result = run_replicate()
            else:
                result = {"provider": provider, "status": "skipped", "reason": "Unknown or not yet verified provider adapter"}
        except Exception as exc:
            result = {"provider": provider, "status": "failed", "reason": f"{type(exc).__name__}: {str(exc)[:500]}"}
        results.append(result)
        print(json.dumps(result, ensure_ascii=False))
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "prompt": PROMPT,
        "format": {"aspect_ratio": "9:16", "target_seconds": 5, "target_resolution": "720p"},
        "results": results,
        "review_note": "Compare motion, prompt adherence, visual artifacts, composition, temporal consistency, and watermark manually. No provider is auto-selected.",
    }
    (OUT / "benchmark.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    lines = [
        "# Cloud video benchmark",
        "",
        f"Generated: {report['generated_at']}",
        "",
        "**Shared prompt:** " + PROMPT,
        "",
        "| Provider | Model | Status | Time (s) | File | Size (MB) | Notes |",
        "|---|---|---:|---:|---|---:|---|",
    ]
    for item in results:
        lines.append(
            f"| {item.get('provider')} | {item.get('model', '')} | {item.get('status')} "
            f"| {item.get('seconds_elapsed', '')} | {item.get('file', '')} "
            f"| {round(item.get('bytes', 0) / 1_000_000, 2) if item.get('bytes') else ''} "
            f"| {(item.get('reason') or '').replace('|', '/')} |"
        )
    lines += ["", "## Human review", "", "- Motion naturalness and continuity", "- Prompt adherence and scene composition", "- Flicker, morphing, anatomy, and other artifacts", "- Portrait framing and usable crop", "- Visible watermark or branding", "- Provider latency and reported billing in provider console", ""]
    (OUT / "benchmark.md").write_text("\n".join(lines), encoding="utf-8")
    if not any(item.get("status") == "success" for item in results):
        print("No video was generated. Check provider secrets and workflow inputs.")


if __name__ == "__main__":
    main()
