#!/usr/bin/env python3
"""Opt-in Agnes text, image, and vision benchmark. Never publishes content."""
import base64
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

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


def image_type(data):
    if data.startswith(bytes([137, 80, 78, 71, 13, 10, 26, 10])):
        return ".png", "image/png"
    if data.startswith(bytes([255, 216, 255])):
        return ".jpg", "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp", "image/webp"
    raise RuntimeError("Agnes image response is not a recognized PNG, JPEG, or WebP file")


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
    if len(data) < 100 or len(data) > 25 * 1024 * 1024:
        raise RuntimeError("Unexpected image size: " + str(len(data)) + " bytes")
    extension, mime = image_type(data)
    destination = destination.with_suffix(extension)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    return len(data), source_format, destination, mime


def run_text(client):
    started = time.monotonic()
    response = client.chat.completions.create(
        model=TEXT_MODEL, messages=[{"role": "user", "content": TEXT_PROMPT}],
        temperature=0.7,
    )
    content = response.choices[0].message.content
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Text model returned empty/non-text content")
    return {"capability": "text_generation", "model": TEXT_MODEL, "status": "success",
            "seconds_elapsed": round(time.monotonic() - started, 2), "output": content.strip()}


def run_image(client):
    started = time.monotonic()
    response = client.images.generate(
        model=IMAGE_MODEL, prompt=IMAGE_PROMPT, size="1K",
        extra_body={"ratio": "9:16", "response_format": "url"},
    )
    image = response.data[0]
    size, source_format, path, mime = write_image(image, OUT / "agnes-image-2.5-flash.png")
    return ({"capability": "image_generation", "model": IMAGE_MODEL, "status": "success",
             "seconds_elapsed": round(time.monotonic() - started, 2),
             "file": path.name, "bytes": size, "source_format": source_format}, path, mime)


def run_vision(client, image_path, mime=None):
    """Analyze the downloaded artifact itself, avoiding expiring provider-hosted URLs."""
    if not image_path or not Path(image_path).is_file():
        return {"capability": "image_understanding", "model": TEXT_MODEL, "status": "skipped",
                "reason": "No locally downloaded image artifact is available"}
    raw = Path(image_path).read_bytes()
    if not mime:
        _, mime = image_type(raw)
    if len(raw) > 25 * 1024 * 1024:
        raise RuntimeError("Image artifact exceeds 25 MB vision benchmark limit")
    data_url = "data:" + mime + ";base64," + base64.b64encode(raw).decode("ascii")
    started = time.monotonic()
    response = client.chat.completions.create(
        model=TEXT_MODEL,
        messages=[{"role": "user", "content": [
            {"type": "text", "text": "Describe the composition, visible objects, lighting, and obvious visual defects. Do not guess hidden details."},
            {"type": "image_url", "image_url": {"url": data_url}},
        ]}],
        max_tokens=500,
    )
    content = response.choices[0].message.content
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Vision model returned empty/non-text content")
    return {"capability": "image_understanding", "model": TEXT_MODEL, "status": "success",
            "seconds_elapsed": round(time.monotonic() - started, 2),
            "output": content.strip(), "input_source": "local_base64_data_url"}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    key = os.getenv("AGNES_API_KEY", "").strip()
    results = []
    if os.getenv("AGNES_BENCHMARK_ALLOW_GENERATION") != "1":
        results.append({"capability": "Agnes Omnimodal", "status": "skipped",
                        "reason": "Agnes generation is not explicitly enabled"})
    elif not key:
        results.append({"capability": "Agnes Omnimodal", "status": "skipped",
                        "reason": "AGNES_API_KEY is not configured"})
    else:
        base_url = os.getenv("AGNES_BASE_URL", "https://apihub.agnes-ai.com").rstrip("/")
        if not base_url.endswith("/v1"):
            base_url += "/v1"
        from openai import OpenAI
        client = OpenAI(api_key=key, base_url=base_url, timeout=120, max_retries=1)
        image_path, image_mime = None, None
        try:
            results.append(run_text(client))
        except Exception as exc:
            results.append({"capability": "text_generation", "model": TEXT_MODEL,
                            "status": "failed", "reason": type(exc).__name__ + ": " + str(exc)[:400]})
        try:
            image_result, image_path, image_mime = run_image(client)
            results.append(image_result)
        except Exception as exc:
            results.append({"capability": "image_generation", "model": IMAGE_MODEL,
                            "status": "failed", "reason": type(exc).__name__ + ": " + str(exc)[:400]})
        try:
            results.append(run_vision(client, image_path, image_mime))
        except Exception as exc:
            results.append({"capability": "image_understanding", "model": TEXT_MODEL,
                            "status": "failed", "reason": type(exc).__name__ + ": " + str(exc)[:400]})

    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "provider": "Agnes AI",
              "tested_capabilities": ["text_generation", "image_generation", "image_understanding"],
              "not_yet_verified": ["image-to-video reference payload and character consistency",
                                   "video generation with synchronized audio",
                                   "standalone text-to-speech or voice cloning",
                                   "account-specific free quota, billing, and concurrency"],
              "results": results,
              "note": "Capability smoke test, not production quality certification. Confirm pricing and quotas in the Agnes console."}
    (OUT / "agnes-omnimodal.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = ["# Agnes Omnimodal benchmark", "", "Generated: " + report["generated_at"], ""]
    for item in results:
        lines.extend(["## " + item.get("capability", "Agnes"),
                      "- Model: " + item.get("model", "—"),
                      "- Status: " + item.get("status", ""),
                      "- Time: " + str(item.get("seconds_elapsed", "—")) + " seconds",
                      "- File: " + item.get("file", "—"),
                      "- Note: " + item.get("reason", "—"), ""])
        if item.get("output"):
            lines.extend(["### Output", "", item["output"], ""])
    lines.extend(["## Not yet verified", *["- " + x for x in report["not_yet_verified"]], ""])
    (OUT / "agnes-omnimodal.md").write_text("\n".join(lines), encoding="utf-8")
    for item in results:
        print(json.dumps({k: v for k, v in item.items() if k != "output"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
