# Instagram Automation Bot

An Instagram bot that creates content, publishes posts and Reels, and replies to comments.

## Features

- Generates image posts and captions using AI.
- Creates faceless explainer Reels with animations and voiceovers.
- Suggests topics from Google News and discovers mixed-niche trend signals through permitted sources.
- Produces cross-platform trend intelligence from Instagram hashtag metadata, YouTube popular videos, Google Trends India, Reddit RSS, Google News RSS, and manually submitted Reel references.
- Groups recurring topics across sources and ranks original Reel opportunities with evidence links and suggested editorial angles.
- Stores up to 30 discovery snapshots and labels topics as new, rising, or recurring based on previous runs.
- Can run discovery daily at 08:00 IST through GitHub Actions (after this workflow is merged into the default branch).
- Replies to comments on your five most recent posts.
- Uses Gemini, Groq, and NVIDIA models with fallback and task-specific performance tracking.
- Lists available provider models without automatically enabling them.
- Runs through GitHub Actions, with hourly comment checks and manual posting modes.

## Limitations

- Instagram discovery depends on Meta API access, account eligibility, permissions, and hashtag availability. It ranks available interaction signals, not true reach or view-based virality.
- Reels use three scene-specific AI-generated illustrations with scene-dependent camera paths, layered depth treatment, animated word reveals, and a voice-first audio mix. They are not full AI-generated video clips unless an optional video-generation provider is added.
- AI provider usage can incur charges; configure spending limits.
- Publishing is limited to one post per UTC day.

## Viral-content discovery (cross-platform)

Run **discover** from GitHub Actions to build a broader trend-intelligence report. The system combines:

- **Instagram Graph API:** permitted hashtag search and top-media metadata. Requires an eligible professional account and Meta permissions; this is not an unrestricted Instagram Reels/Explore feed.
- **YouTube Data API:** India's `mostPopular` chart, public view/like/comment counts, view velocity, and duration. Videos of 90 seconds or less are marked as *short candidates*; the API does not guarantee they are Shorts or vertical videos.
- **Google Trends India RSS:** currently trending search topics.
- **Reddit RSS:** public discussions from technology, science, learning, India, entrepreneurship and AI communities.
- **Google News RSS:** current news topics.
- **Manual references:** optional Instagram Reel/post links and editorial notes in `trend_sources.json`. The bot stores these as references and never fetches their pages or downloads their media.

The report groups recurring keywords and phrases across sources, ranks cross-source topic opportunities, and suggests original editorial angles with supporting links. It also compares up to 30 previous discovery snapshots to label topics as new, rising, or recurring. Source-level candidate lists and API errors are included. Scores indicate repeated attention and available engagement signals, not guaranteed virality or Instagram reach. The daily workflow persists `discovery/history.jsonl` on the default branch after each scheduled run.

### Configure

1. Ensure the existing `IGUSERID` and `IGACCESSTOKEN` secrets are configured for a Meta-approved Instagram professional account with the required hashtag-search permissions.
2. Add a YouTube Data API key as the GitHub Actions secret `YOUTUBE_API_KEY`. YouTube discovery is skipped with a clear source warning if this key is absent. Public `videos.list` chart requests use an API key; see the [official YouTube API documentation](https://developers.google.com/youtube/v3/docs/videos/list).
3. Optionally set the `VIRAL_HASHTAGS` Actions variable as a comma-separated list. The default mixed set is `reels,aitools,artificialintelligence,technology,psychology,science,history,business,productivity`.
4. Optionally create `trend_sources.json` in the repository using this structure:

```json
[
  {
    "url": "https://www.instagram.com/reel/REPLACE_WITH_ID/",
    "title": "Why this Reel is interesting",
    "caption": "Optional short excerpt you are permitted to provide",
    "notes": "What to study: opening hook, pacing, or audience question"
  }
]
```

5. In **Actions → Instagram bot → Run workflow**, select `discover`. Download the `viral-discovery-report` artifact to review the results. After this workflow is merged into the default branch, a daily discovery run is scheduled for 08:00 IST; scheduled runs only collect and report trends.

### Originality and safety

Discovery is research, not reposting. The bot does not scrape Instagram webpages, bypass login or rate limits, download other creators' Reels, or reuse their audio, scripts, captions, or visuals. Cross-platform data is used to identify topics and audience questions; create new scripts with original wording, examples, and generated visuals. Any future Reel still follows the existing preview and explicit `APPROVE` publishing gate.

## Reel language and voice settings

Reel scripts can be generated in English, Hindi, or conversational Hinglish. For Hinglish,
Hindi words are written in Devanagari and English terms in Latin script so the speech model
can pronounce both naturally.

### Sarvam AI (recommended for Hinglish)

The bot supports Sarvam Bulbul v4 Flash. It uses code-mixed Hindi/English synthesis and
keeps Edge TTS as a fallback when no Sarvam key is configured.

1. Create an API key in the [Sarvam dashboard](https://dashboard.sarvam.ai/) and save it in
   GitHub Actions **Secrets** as `SARVAM_API_KEY` (never as a repository variable).
2. Set the following repository Actions variables (Settings → Secrets and variables → Actions → Variables):
   - `REEL_TTS_PROVIDER`: `auto` (default), `sarvam`, or `edge`. `auto` uses Sarvam when the key exists.
   - `SARVAM_TTS_MODEL`: defaults to `bulbul:v4-flash`.
   - `SARVAM_TTS_SPEAKER`: defaults to `ishita_enhi_companion`, a female English-Hindi voice. `ishita_enhi_stories` is not in Sarvam's current v4 voice catalog; if that old value is configured, the bot maps it to `ishita_enhi_companion`. Other valid code-mixed voices include `ishita_enhi_customer`, `ishita_enhi_customer_expressive`, `shalini_enhi_companion`, `simran_enhi_companion`, and `simran_enhi_customer`.
   - `SARVAM_TTS_PACE`: defaults to `1.0`.
   - `SARVAM_TTS_TEMPERATURE`: defaults to `0.7`.
   - `REEL_LANGUAGE`: `mixed` (default), `english`, or `hindi`.

Sarvam currently lists Bulbul v4 Flash at ₹2 per 1,000 characters on pay-as-you-go pricing;
check your dashboard for available starter credits and current account rates. API usage is
not guaranteed to remain free. See [Sarvam pricing](https://docs.sarvam.ai/api/getting-started/pricing).

### Retention-first Reel storytelling

Reel scripts follow a three-beat curiosity loop to encourage viewers to stay:
1. **Hook:** introduce a familiar belief or assumption (A), then tease a credible
   contradiction or overlooked alternative (B) without giving away the answer.
2. **Tension:** explain why A seems convincing, offer a concrete clue or example,
   and add a short mini-hook before the reveal.
3. **Payoff:** explain B, resolve the opening question, and finish with a useful takeaway.

The script generator considers multiple hook approaches before selecting one. It must
keep the contrast factual: no fabricated controversy, fake "only way" claims, or
unsupported statistics. When a topic has no genuine contradiction, it should use a
real nuance, exception, or overlooked alternative instead of forcing a false binary.
The three-scene format, Hindi/English script rules, and manual publishing approval
remain unchanged.

## AI explainer visuals

Reel previews now create a separate visual storyboard and generate one cinematic illustration
for each spoken scene using the existing Pollinations image API. Remotion renders a distinct
camera path for each scene (push-in, pull-back and vertical movement), a blurred depth plate
behind the main image, cinematic vignette/lighting treatment, scene-specific labels, and
progressive word-by-word caption reveals. The renderer still uses generated still images rather
than full AI video clips; these animation and compositing effects run on standard GitHub
Actions CPU runners and do not require a local NVIDIA GPU.

Voice clips are re-encoded and loudness-normalised before rendering to reduce level changes
between separately generated scene narrations. Optional background music is mixed after the
video render with voice-triggered ducking, a short fade-in/fade-out and final loudness
normalisation. To enable it, add a properly licensed audio file to the repository at
`assets/background.mp3`, or set the Actions variable `REEL_BACKGROUND_MUSIC` to another
repository-relative path. If the file is absent, the preview remains narration-only. The bot
does not download music or assume that a track is licensed for reuse. Keep music volume low
enough that the Hindi/Hinglish narration remains clearly intelligible.

The workflow needs the existing `POLLINATIONSKEY` secret and
`FREE_TIER_CONFIRMED=1` repository variable. A Reel preview makes three image-generation
requests in addition to its script, storyboard, and voice-generation calls. Check the
provider's current pricing and configure billing limits before enabling paid usage; a
preview does not publish to Instagram, but provider calls may still incur charges.

### Edge TTS fallback

If Sarvam is not configured, Edge TTS remains available with these optional variables:
- `REEL_VOICE_EN`: default `en-US-AriaNeural`.
- `REEL_VOICE_HI`: default `hi-IN-SwaraNeural`.

Each spoken scene is synthesized separately. The renderer uses measured scene durations
to switch the on-screen caption in sync with its voiceover. Use the manual `preview`
mode first; it creates an artifact and does not publish to Instagram.

## Manual publishing approval

The `preview` mode only generates a Reel artifact and never publishes. After reviewing
that artifact, start a separate manual workflow run using `image` or `reel` and type
exactly `APPROVE` into the `publish_approval` input. Publishing is blocked if that
confirmation is absent. Do not put access tokens or API keys in workflow inputs.



## Agnes Omnimodal benchmark

The separate **Cloud video provider benchmark** workflow also probes Agnes beyond video generation:

- **Text / vision-language:** `agnes-2.5-flash` for a short Devanagari-Hinglish Reel script and image understanding.
- **Image:** `agnes-image-2.5-flash` for a 1K, 9:16 scene image.
- **Video:** `agnes-video-2.5-flash` for a separate 720P text-to-video clip.
- Outputs include latency, model response, image/video artifacts, and a machine-readable report.

This is an isolated benchmark. It does not change the production Reel generator, TTS provider, or publishing workflow. It does not auto-select Agnes models. Video creation retries temporary queue saturation and transient HTTP failures with bounded exponential backoff (honoring Retry-After where supplied), records retry/poll counts and request IDs, and accepts common direct/nested video URL fields. The image-understanding probe analyzes the downloaded image using a base64 data URL instead of relying on a temporary provider-hosted URL. The workflow includes a **video-only retry** input so a busy video queue can be retried without paying to regenerate the text and image. Image-to-video reference consistency, synchronized audio-video, and standalone TTS remain unverified until their model-specific request schemas and actual outputs are tested.

Configure the GitHub Actions secret `AGNES_API_KEY`. The optional `AGNES_BASE_URL` variable defaults to `https://apihub.agnes-ai.com`; the script adds `/v1` for OpenAI-compatible text and image calls. The video adapter uses the API root. Both generation checkboxes default to off: enable `run_agnes_generation` only after confirming the selected models are free under your account, and leave `allow_paid_video_benchmark` unchecked for Agnes-only testing. Confirm current model access, free quotas, and billing in the Agnes Platform console before running; public promotions and limits can change.

## Cloud video provider benchmark

Run **Actions → Cloud video provider benchmark → Run workflow** to compare cloud-generated clips without changing the production Reel renderer. The benchmark uses one shared 5-second vertical prompt and saves MP4 clips plus JSON/Markdown metadata as a seven-day artifact.

### Configure provider access

- Add the Agnes API key as the repository Actions secret `AGNES_API_KEY`. The benchmark calls `agnes-video-2.5-flash` at 720P. Its free promotion is limited-time and must be confirmed in the Agnes console before running.
- Optionally add `REPLICATE_API_TOKEN`. Replicate is disabled by default because API free-run availability is not guaranteed. Enable the workflow's **allow paid video benchmark** input only if you accept possible charges.
- Never paste API keys into source code, workflow inputs, or chat.

The benchmark does not publish, does not touch production Reel assets, and does not automatically select a winner. Review the downloaded clips for motion quality, consistency, prompt adherence, portrait framing, artifacts, and watermarks. Provider pricing and quotas can change; check the provider console after each run.
