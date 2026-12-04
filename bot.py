import os, json, time, urllib.parse, requests
from datetime import datetime, timezone

GEMINI_KEY = os.environ["GEMINIAPIKEY"]
NVIDIA_KEY = os.environ["NVIDIAKEY"]
IG_TOKEN = os.environ["IGACCESSTOKEN"]
IG_USER_ID = os.environ["IGUSERID"]
GRAPH_URL = "https://facebook.com"
STATE_FILE = "state.json"

# Customize your niche and daily posting hour (UTC). Note: 13:00 UTC = 6:30 PM IST
NICHE = "tech, AI productivity, and futuristic gadgets"
POST_HOUR_UTC = 13 

def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r") as f:
            return json.load(f)
    return {"last_post_date": "", "replied_comments": []}

def save_state(state):
    # Keep only the last 200 replied comment IDs to keep the file tiny
    state["replied_comments"] = state["replied_comments"][-200:]
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)

def ask_ai(prompt):
    # 1. Try Google Gemini first
    try:
        r = requests.post(
            f"https://googleapis.com{GEMINI_KEY}",
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=25
        )
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception as e:
        print(f"Gemini failed ({e}), falling back to NVIDIA NIM...")

    # 2. Fallback to NVIDIA NIM
    r = requests.post(
        "https://nvidia.com",
        headers={"Authorization": f"Bearer {NVIDIA_KEY}"},
        json={
            "model": "meta/llama-3.1-70b-instruct",
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 300
        },
        timeout=25
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"].strip()

def create_and_publish_post(state):
    now = datetime.now(timezone.utc)
    today_str = now.strftime("%Y-%m-%d")

    if state["last_post_date"] == today_str or now.hour < POST_HOUR_UTC:
        print("Skipping post (already posted today or before scheduled hour).")
        return

    print("Generating new Instagram post...")
    image_prompt = ask_ai(f"Write a short, vivid 12-word visual prompt for an aesthetic Instagram square photo about {NICHE}. Output ONLY the visual prompt, no quotes.")
    caption = ask_ai(f"Write an engaging, punchy Instagram caption (2-3 sentences + 5 relevant hashtags) matching this image idea: '{image_prompt}'. Output ONLY the caption.")

    # Free public image URL generated on the fly (required by Meta Graph API)
    encoded_prompt = urllib.parse.quote(image_prompt)
    image_url = f"https://pollinations.ai{encoded_prompt}?width=1080&height=1080&nologo=true"

    # Step A: Create IG Media Container
    c_res = requests.post(
        f"{GRAPH_URL}/{IG_USER_ID}/media",
        params={"image_url": image_url, "caption": caption, "access_token": IG_TOKEN}
    ).json()

    if "id" not in c_res:
        print("Error creating media container:", c_res)
        return

    creation_id = c_res["id"]
    print(f"Container created ({creation_id}). Waiting 15s for Instagram to process image...")
    time.sleep(15)

    # Step B: Publish Media Container
    p_res = requests.post(
        f"{GRAPH_URL}/{IG_USER_ID}/media_publish",
        params={"creation_id": creation_id, "access_token": IG_TOKEN}
    ).json()

    if "id" in p_res:
        print("Successfully published post ID:", p_res["id"])
        state["last_post_date"] = today_str
    else:
        print("Error publishing post:", p_res)

def reply_to_comments(state):
    print("Checking recent posts for new comments...")
    media_res = requests.get(
        f"{GRAPH_URL}/{IG_USER_ID}/media",
        params={"fields": "id,caption", "limit": 5, "access_token": IG_TOKEN}
    ).json()

    for post in media_res.get("data", []):
        comments_res = requests.get(
            f"{GRAPH_URL}/{post['id']}/comments",
            params={"fields": "id,text,username", "access_token": IG_TOKEN}
        ).json()

        for comment in comments_res.get("data", []):
            cid = comment["id"]
            if cid in state["replied_comments"]:
                continue

            user_text = comment.get("text", "")
            print(f"New comment from @{comment.get('username')}: {user_text}")
            reply_text = ask_ai(f"Write a friendly, natural 1-sentence Instagram reply to this comment on our post: '{user_text}'. Output ONLY the reply text.")

            r_res = requests.post(
                f"{GRAPH_URL}/{cid}/replies",
                params={"message": reply_text, "access_token": IG_TOKEN}
            ).json()

            if "id" in r_res:
                print(f"Replied successfully: {reply_text}")
                state["replied_comments"].append(cid)
            else:
                print("Failed to reply:", r_res)

if __name__ == "__main__":
    bot_state = load_state()
    create_and_publish_post(bot_state)
    reply_to_comments(bot_state)
    save_state(bot_state)
