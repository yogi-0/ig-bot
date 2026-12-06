#!/usr/bin/env python3
"""Opt-in cloud video provider benchmark. Never publishes or edits production Reels."""
import argparse
import json
import os
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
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
TRANSIENT_HTTP = {408, 409, 425, 429, 500, 502, 503, 504}


def response_data(response):
    try:
        value = response.json()
        return value if isinstance(value, dict) else {}
    except (ValueError, requests.RequestException):
        return {}


def safe_error(response):
    data = response_data(response)
    message = data.get("error") or data.get("message") or data.get("detail")
    if isinstance(message, dict):
        message = message.get("message") or message.get("type")
    return str(message)[:500] if message else "HTTP " + str(response.status_code)


def is_queue_full(message):
    value = str(message).lower()
    return any(term in value for term in ("queue is full", "queue full", "capacity exceeded", "too many requests"))


def retry_delay(response, attempt):
    value = response.headers.get("Retry-After") if response is not None else None
    if value:
        try:
            return min(90.0, max(1.0, float(value)))
        except ValueError:
            try:
                seconds = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
                return min(90.0, max(1.0, seconds))
            except (TypeError, ValueError, OverflowError):
                pass
    return min(60.0, 5.0 * (2 ** attempt))


def post_agnes_with_queue_retry(url, headers, payload):
    max_retries = max(0, min(8, int(os.getenv("AGNES_VIDEO_MAX_RETRIES", "6"))))
    for attempt in range(max_retries + 1):
        response = requests.post(url, headers=headers, json=payload, timeout=TIMEOUT)
        message = safe_error(response) if response.status_code >= 400 else ""
        data = response_data(response)
        embedded_error = data.get("error") or data.get("message")
        retryable = response.status_code in TRANSIENT_HTTP or is_queue_full(message) or (
            response.status_code < 400 and is_queue_full(embedded_error)
        )
        if retryable and attempt < max_retries:
            delay = retry_delay(response, attempt)
            print(json.dumps({"event": "agnes_video_create_retry", "attempt": attempt + 1,
                              "max_retries": max_retries, "http_status": response.status_code,
                              "reason": str(message or embedded_error)[:180],
                              "sleep_seconds": round(delay, 1)}))
            time.sleep(delay)
            continue
        if response.status_code >= 400:
            raise RuntimeError("Agnes create failed after " + str(attempt) + " retries: " + message)
        if retryable:
            raise RuntimeError("Agnes video queue remained full after " + str(attempt) + " retries")
        if embedded_error and not find_video_id(data):
            raise RuntimeError("Agnes create returned an error: " + str(embedded_error)[:500])
        return response, data, attempt
    raise RuntimeError("Agnes create retry loop ended unexpectedly")


def nested_dict(data, key):
    value = data.get(key) if isinstance(data, dict) else None
    return value if isinstance(value, dict) else {}


def find_video_id(data):
    candidates = [data.get("video_id"), data.get("id"), data.get("task_id"),
                  nested_dict(data, "data").get("video_id"),
                  nested_dict(data, "data").get("id"),
                  nested_dict(data, "result").get("video_id"),
                  nested_dict(data, "result").get("id")]
    for value in candidates:
        if isinstance(value, (str, int)) and str(value).strip():
            return str(value)
    return None


def find_video_url(data):
    candidates = [data.get("video_url"), data.get("url"), data.get("output_url"),
                  data.get("download_url"), data.get("output")]
    for key in ("data", "result", "video", "output"):
        child = data.get(key)
        if isinstance(child, dict):
            candidates.extend([child.get("video_url"), child.get("url"),
                               child.get("output_url"), child.get("download_url")])
        elif isinstance(child, list):
            candidates.extend(child)
    for value in candidates:
        if isinstance(value, dict):
            value = value.get("video_url") or value.get("url")
        if isinstance(value, str) and value.startswith("https://"):
            return value
    return None


def download_video(url, destination, headers=None):
    response = requests.get(url, headers=headers or {}, stream=True, timeout=(15, 180))
    response.raise_for_status()
    content_type = response.headers.get("content-type", "").lower()
    if "video" not in content_type and "octet-stream" not in content_type:
        raise RuntimeError("Provider returned unexpected content type: " + (content_type or "missing"))
    destination.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    with destination.open("wb") as handle:
        for chunk in response.iter_content(1024 * 1024):
            if chunk:
                total += len(chunk)
                if total > 250 * 1024 * 1024:
                    raise RuntimeError("Video exceeded 250 MB benchmark safety limit")
                handle.write(chunk)
    if total < 10000:
        destination.unlink(missing_ok=True)
        raise RuntimeError("Downloaded video is unexpectedly small")
    return total


def run_agnes():
    if os.getenv("AGNES_BENCHMARK_ALLOW_GENERATION") != "1":
        return {"provider": "Agnes", "model": "agnes-video-2.5-flash", "status": "skipped",
                "reason": "Agnes generation is not explicitly enabled"}
    key = os.getenv("AGNES_API_KEY", "").strip()
    if not key:
        return {"provider": "Agnes", "model": "agnes-video-2.5-flash", "status": "skipped",
                "reason": "AGNES_API_KEY is not configured"}
    base = os.getenv("AGNES_BASE_URL", "https://apihub.agnes-ai.com").rstrip("/")
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    payload = {"model": "agnes-video-2.5-flash", "prompt": PROMPT, "mode": "text",
               "seconds": "5", "size": "720P", "aspect_ratio": "9:16"}
    started = time.monotonic()
    response, data, retries = post_agnes_with_queue_retry(base + "/v1/videos", headers, payload)
    video_id = find_video_id(data)
    if not video_id:
        raise RuntimeError("Agnes create response did not include video_id/id/task_id")
    request_id = response.headers.get("x-request-id") or response.headers.get("request-id")
    deadline = time.monotonic() + int(os.getenv("VIDEO_BENCHMARK_TIMEOUT", "900"))
    poll_count, poll_delay, last_status = 0, 8, "unknown"
    while time.monotonic() < deadline:
        poll = requests.get(base + "/agnesapi",
                            params={"video_id": video_id, "model_name": "agnes-video-2.5-flash"},
                            headers=headers, timeout=TIMEOUT)
        poll_count += 1
        if poll.status_code in TRANSIENT_HTTP:
            time.sleep(retry_delay(poll, min(poll_count, 4)))
            continue
        if poll.status_code >= 400:
            raise RuntimeError("Agnes poll failed: " + safe_error(poll))
        status_data = response_data(poll)
        status = str(status_data.get("status") or nested_dict(status_data, "data").get("status") or "").lower()
        last_status = status or last_status
        url = find_video_url(status_data)
        if url and status in ("", "completed", "complete", "succeeded", "success", "finished", "done"):
            size = download_video(url, OUT / "agnes-video-2.5-flash.mp4")
            return {"provider": "Agnes", "model": "agnes-video-2.5-flash", "status": "success",
                    "seconds_elapsed": round(time.monotonic() - started, 1),
                    "file": "agnes-video-2.5-flash.mp4", "bytes": size,
                    "provider_status": status or "url_returned", "video_id": video_id,
                    "request_id": request_id, "create_retry_count": retries, "poll_count": poll_count}
        if status in ("failed", "error", "cancelled", "canceled"):
            detail = status_data.get("error") or status_data.get("message") or status
            raise RuntimeError("Agnes generation status: " + status + "; " + str(detail)[:300])
        time.sleep(poll_delay)
        poll_delay = min(30, int(poll_delay * 1.4))
    raise TimeoutError("Agnes generation timed out; video_id=" + video_id +
                       "; last_status=" + last_status + "; polls=" + str(poll_count))


def run_replicate():
    token = os.getenv("REPLICATE_API_TOKEN", "").strip()
    if not token:
        return {"provider": "Replicate", "model": "minimax/video-01", "status": "skipped",
                "reason": "REPLICATE_API_TOKEN is not configured"}
    if os.getenv("VIDEO_BENCHMARK_ALLOW_PAID") != "1":
        return {"provider": "Replicate", "model": "minimax/video-01", "status": "skipped",
                "reason": "Potentially billable API test not explicitly enabled"}
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    started = time.monotonic()
    response = requests.post("https://api.replicate.com/v1/models/minimax/video-01/predictions",
                             headers={**headers, "Prefer": "wait=60"},
                             json={"input": {"prompt": PROMPT}}, timeout=(15, 90))
    if response.status_code >= 400:
        raise RuntimeError("Replicate create failed: " + safe_error(response))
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
                output = output.get("url") or output.get("video_url")
            if not isinstance(output, str) or not output.startswith("https://"):
                raise RuntimeError("Replicate succeeded without an HTTPS output URL")
            size = download_video(output, OUT / "replicate-minimax-video-01.mp4")
            return {"provider": "Replicate", "model": "minimax/video-01", "status": "success",
                    "seconds_elapsed": round(time.monotonic() - started, 1),
                    "file": "replicate-minimax-video-01.mp4", "bytes": size, "provider_status": status}
        if status in ("failed", "canceled"):
            raise RuntimeError("Replicate generation failed: " + str(data.get("error") or status)[:500])
        time.sleep(8)
        poll = requests.get(poll_url, headers=headers, timeout=TIMEOUT)
        if poll.status_code >= 400:
            raise RuntimeError("Replicate poll failed: " + safe_error(poll))
        data = poll.json()
    raise TimeoutError("Replicate generation exceeded benchmark timeout")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--providers", default="agnes,replicate")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    for provider in [item.strip().lower() for item in args.providers.split(",") if item.strip()]:
        try:
            if provider == "agnes":
                result = run_agnes()
            elif provider == "replicate":
                result = run_replicate()
            else:
                result = {"provider": provider, "status": "skipped", "reason": "Unknown provider adapter"}
        except Exception as exc:
            result = {"provider": provider, "status": "failed",
                      "reason": type(exc).__name__ + ": " + str(exc)[:500]}
        results.append(result)
        print(json.dumps(result, ensure_ascii=False))
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "prompt": PROMPT,
              "format": {"aspect_ratio": "9:16", "target_seconds": 5, "target_resolution": "720p"},
              "results": results,
              "review_note": "Compare motion, prompt adherence, artifacts, temporal consistency, and watermark manually. No provider is auto-selected."}
    (OUT / "benchmark.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    lines = ["# Cloud video benchmark", "", "Generated: " + report["generated_at"], "",
             "**Shared prompt:** " + PROMPT, "",
             "| Provider | Model | Status | Time (s) | File | Size (MB) | Notes |",
             "|---|---|---:|---:|---|---:|---|"]
    for item in results:
        lines.append("| " + str(item.get("provider")) + " | " + str(item.get("model", "")) +
                     " | " + str(item.get("status")) + " | " + str(item.get("seconds_elapsed", "")) +
                     " | " + str(item.get("file", "")) + " | " +
                     str(round(item.get("bytes", 0) / 1000000, 2) if item.get("bytes") else "") +
                     " | " + str(item.get("reason", "")).replace("|", "/") + " |")
    lines.extend(["", "## Human review", "", "- Motion naturalness and continuity",
                  "- Prompt adherence and composition", "- Flicker, morphing, and other artifacts",
                  "- Portrait framing and crop", "- Visible watermark or branding",
                  "- Provider latency and billing shown in provider console", ""])
    (OUT / "benchmark.md").write_text("\n".join(lines), encoding="utf-8")
    if not any(item.get("status") == "success" for item in results):
        print("No video was generated. Check provider secrets and workflow inputs.")


if __name__ == "__main__":
    main()
