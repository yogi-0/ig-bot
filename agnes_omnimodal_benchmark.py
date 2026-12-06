#!/usr/bin/env python3
"""Opt-in Agnes text, image, and vision benchmark. Never publishes content."""
import base64
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from openai import OpenAI

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "build" / "video-benchmark"
TEXT_MODEL = "agnes-2.5-flash"
IMAGE_MODEL = "agnes-image-2.5-flash"
IMAGE_PROMPT = (
    "Premium cinematic vertical 9:16 editorial photograph for an educational Instagram "
    "Reel: a lone astronaut beside a vast lunar crater, Earth visible on the horizon, "
    "dramatic natural light, realistic lunar surface detail, clear central subject, "
    "strong depth, no typography, labels, logos, or watermark."
)
TEXT_PROMPT = (
    "Write a 3-scene, 20-second Hinglish Instagram Reel script about one surprising but "
    "verifiable fact about the Moon. Hindi words MUST be in Devanagari; English technical "
    "terms remain in Latin script. Return JSON with title and exactly three scene strings. "
    "Avoid invented statistics and explain the fact simply."
)


def write_image(image, destination):
    if getattr(image, "url", None):
        response = requests.get(image.url, timeout=(15, 120))
        response.raise_for_status()
        data = response.content
        source_format = "url"
    elif getattr(image, "b64_json", None):
        data = base64.b64decode(image.b64_json, validate=True)
        source_format = "b64_json"
    else:
        raise RuntimeError("Agnes image response contained neither URL nor b64_json")
    if len(data) < 10_000 or len(data) > 25 * 1024 * 1024:
        raise RuntimeError(f"Unexpected image size: {len(data)} bytes")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    return len(data), source_format


def run_text(client):
    started = time.monotonic()
    response = client.chat.completions.create(
        model=TEXT_MODEL,
        messages=[{"role": "user", "content": TEXT_PROMPT}],
        temperature=0.7,
    )
    content = response.choices[0].message.content
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Text model returned empty/non-text content")
    return {
        "capability": "text_generation", "model": TEXT_MODEL, "status": "success",
        "seconds_elapsed": round(time.monotonic() - started, 2), "output": content.strip(),
    }


def run_image(client):
    started = time.monotonic()
    response = client.images.generate(
        model=IMAGE_MODEL,
        prompt=IMAGE_PROMPT,
        size="1K",
        extra_body={"ratio": "9:16", "response_format": "url"},
    )
    image = response.data[0]
    path = OUT / "agnes-image-2.5-flash.png"
    size, source_format = write_image(image, path)
    return ({
        "capability": "image_generation", "model": IMAGE_MODEL, "status": "success",
        "seconds_elapsed": round(time.monotonic() - started, 2),
        "file": path.name, "bytes": size, "source_format": source_format,
    }, getattr(image, "url", None))


def run_vision(client, image_url):
    if not image_url:
        return {
            "capability": "image_understanding", "model": TEXT_MODEL, "status": "skipped",
            "reason": "Image response was base64; vision URL test requires a public image URL",
        }
    started = time.monotonic()
    response = client.chat.completions.create(
        model=TEXT_MODEL,
        messages=[{"role": "user", "content": [
            {"type": "text", "text": "Describe the composition, visible objects, lighting, and obvious visual defects. Do not guess hidden details."},
            {"type": "image_url", "image_url": {"url": image_url}},
        ]}],
        max_tokens=500,
    )
    content = response.choices[0].message.content
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Vision model returned empty/non-text content")
    return {
        "capability": "image_understanding", "model": TEXT_MODEL, "status": "success",
        "seconds_elapsed": round(time.monotonic() - started, 2), "output": content.strip(),
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    key = os.getenv("AGNES_API_KEY", "").strip()
    results = []
    if os.getenv("AGNES_BENCHMARK_ALLOW_GENERATION") != "1":
        results.append({"capability": "Agnes Omnimodal", "status": "skipped", "reason": "Agnes generation is not explicitly enabled"})
    elif not key:
        results.append({
            "capability": "Agnes Omnimodal", "status": "skipped",
            "reason": "AGNES_API_KEY is not configured",
        })
    else:
        base_url = os.getenv("AGNES_BASE_URL", "https://apihub.agnes-ai.com").rstrip("/")
        if not base_url.endswith("/v1"):
            base_url += "/v1"
        client = OpenAI(api_key=key, base_url=base_url, timeout=120, max_retries=1)
        image_url = None
        try:
            results.append(run_text(client))
        except Exception as exc:
            results.append({"capability": "text_generation", "model": TEXT_MODEL,
                            "status": "failed", "reason": f"{type(exc).__name__}: {str(exc)[:400]}"})
        try:
            image_result, image_url = run_image(client)
            results.append(image_result)
        except Exception as exc:
            results.append({"capability": "image_generation", "model": IMAGE_MODEL,
                            "status": "failed", "reason": f"{type(exc).__name__}: {str(exc)[:400]}"})
        try:
            results.append(run_vision(client, image_url))
        except Exception as exc:
            results.append({"capability": "image_understanding", "model": TEXT_MODEL,
                            "status": "failed", "reason": f"{type(exc).__name__}: {str(exc)[:400]}"})

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "provider": "Agnes AI",
        "tested_capabilities": ["text_generation", "image_generation", "image_understanding"],
        "not_yet_verified": [
            "image-to-video reference payload and character consistency",
            "video generation with synchronized audio",
            "standalone text-to-speech or voice cloning",
            "account-specific free quota, billing, and concurrency",
        ],
        "results": results,
        "note": "Capability smoke test, not production quality certification. Confirm pricing and quotas in the Agnes console.",
    }
    (OUT / "agnes-omnimodal.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = ["# Agnes Omnimodal benchmark", "", f"Generated: {report['generated_at']}", ""]
    for item in results:
        lines.extend([f"## {item.get('capability', 'Agnes')}",
                      f"- Model: {item.get('model', '—')}",
                      f"- Status: {item.get('status')}",
                      f"- Time: {item.get('seconds_elapsed', '—')} seconds",
                      f"- File: {item.get('file', '—')}",
                      f"- Note: {item.get('reason', '—')}", ""])
        if item.get("output"):
            lines.extend(["### Output", "", item["output"], ""])
    lines.extend(["## Not yet verified", *[f"- {x}" for x in report["not_yet_verified"]], ""])
    (OUT / "agnes-omnimodal.md").write_text("\n".join(lines), encoding="utf-8")
    for item in results:
        print(json.dumps({k: v for k, v in item.items() if k != "output"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
