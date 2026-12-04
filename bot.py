import io
import json
import os
import time
from datetime import datetime, timezone

import requests
from PIL import Image

GEMINI_KEY = os.environ["GEMINIAPIKEY"].strip()
NVIDIA_KEY = os.environ["NVIDIAKEY"].strip()
POLLINATIONS_KEY = os.environ["POLLINATIONSKEY"].strip()
IG_TOKEN = os.environ["IGACCESSTOKEN"].strip()
IG_USER_ID = os.environ["IGUSERID"].strip()

GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/"
    "models/gemini-4-hydrogen:generateContent"
)
NVIDIA_ENDPOINT = "https://integrate.api.nvidia.com/v1/chat/completions"
GRAPH_URL = "https://graph.facebook.com"

STATE_FILE = "state.json"
NICHE = "tech, AI productivity, and futuristic gadgets"
POST_HOUR_UTC = 13  # 6:30 PM IST


def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    return {"last_post_date": "", "replied_comments": []}


def save_state(state):
    state["replied_comments"] = state["replied_comments"][-200:]
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def ask_ai(prompt):
    try:
        r = requests.post(
            GEMINI_ENDPOINT,
            headers={"x-goog-api-key": GEMINI_KEY},
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=30,
        )
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError) as e:
        print(f"Gemini failed ({e}); trying NVIDIA NIM.")

    r = requests.post(
        NVIDIA_ENDPOINT,
        headers={"Authorization": f"Bearer {NVIDIA_KEY}"},
        json={
            "model": "meta/llama-3.1-70b-instruct",
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 300,
        },
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"].strip()


def generate_public_image(prompt):
    r = requests.post(
        "https://gen.pollinations.ai/v1/images/generations",
        headers={"Authorization": f"Bearer {POLLINATIONS_KEY}"},
        json={
            "prompt": prompt,
            "model": "tongyi-mai/z-image-turbo",
            "size": "1024x1024",
            "response_format": "url",
        },
        timeout=120,
    )
    r.raise_for_status()
    url = r.json()["data"][0]["url"]

    r = requests.get(url, timeout=60)
    r.raise_for_status()

    # Instagram requires JPEG images.
    with Image.open(io.BytesIO(r.content)) as image:
        jpeg = io.BytesIO()
        image.convert("RGB").save(jpeg, format="JPEG", quality=95)

    r = requests.post(
        "https://media.pollinations.ai/upload",
        headers={"Authorization": f"Bearer {POLLINATIONS_KEY}"},
        files={"file": ("post.jpg", jpeg.getvalue(), "image/jpeg")},
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["url"]


def graph_request(method, path, **kwargs):
    r = requests.request(
        method,
        f"{GRAPH_URL}/{path}",
        headers={"Authorization": f"Bearer {IG_TOKEN}"},
        timeout=30,
        **kwargs,
    )
    r.raise_for_status()
    result = r.json()
    if "error" in result:
        raise RuntimeError(f"Instagram API error: {result['error']}")
    return result


def create_and_publish_post(state):
    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")

    if state["last_post_date"] == today or now.hour < POST_HOUR_UTC:
        print("Skipping post (already posted today or before scheduled hour).")
        return

    image_prompt = ask_ai(
        f"Write a short, vivid 12-word visual prompt for an aesthetic "
        f"Instagram square photo about {NICHE}. "
        "Output ONLY the visual prompt, no quotes."
    )
    caption = ask_ai(
        f"Write an engaging, punchy Instagram caption "
        f"(2-3 sentences + 5 relevant hashtags) matching this image idea: "
        f"'{image_prompt}'. Output ONLY the caption."
    )
    image_url = generate_public_image(image_prompt)

    container = graph_request(
        "POST",
        f"{IG_USER_ID}/media",
        data={"image_url": image_url, "caption": caption},
    )
    creation_id = container["id"]

    for _ in range(12):
        status = graph_request(
            "GET", creation_id, params={"fields": "status_code"}
        )["status_code"]

        if status == "FINISHED":
            break
        if status in {"ERROR", "EXPIRED"}:
            raise RuntimeError(
                f"Instagram container {creation_id} status: {status}"
            )
        time.sleep(5)
    else:
        raise TimeoutError(
            f"Instagram container {creation_id} did not finish processing"
        )

    post = graph_request(
        "POST",
        f"{IG_USER_ID}/media_publish",
        data={"creation_id": creation_id},
    )
    state["last_post_date"] = today
    save_state(state)
    print(f"Successfully published post ID: {post['id']}")


def reply_to_comments(state):
    print("Checking recent posts for new comments...")
    media = graph_request(
        "GET",
        f"{IG_USER_ID}/media",
        params={"fields": "id,caption", "limit": 5},
    )

    for post in media.get("data", []):
        comments = graph_request(
            "GET",
            f"{post['id']}/comments",
            params={"fields": "id,text,username"},
        )

        for comment in comments.get("data", []):
            cid = comment["id"]
            if cid in state["replied_comments"]:
                continue

            text = comment.get("text", "")
            reply = ask_ai(
                f"Write a friendly, natural 1-sentence Instagram reply "
                f"to this comment on our post: '{text}'. "
                "Output ONLY the reply text."
            )
            graph_request("POST", f"{cid}/replies", data={"message": reply})
            state["replied_comments"].append(cid)
            save_state(state)
            print(f"Replied to comment {cid}: {reply}")


if __name__ == "__main__":
    bot_state = load_state()
    create_and_publish_post(bot_state)
    reply_to_comments(bot_state)
