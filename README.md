# Instagram Automation Bot

An Instagram bot that creates content, publishes posts and Reels, and replies to comments.

## Features

- Generates image posts and captions using AI.
- Creates faceless explainer Reels with animations and voiceovers.
- Suggests topics from Google News.
- Replies to comments on your five most recent posts.
- Uses Gemini, Groq, and NVIDIA models with fallback and task-specific performance tracking.
- Lists available provider models without automatically enabling them.
- Runs through GitHub Actions, with hourly comment checks and manual posting modes.

## Limitations

- It does not find viral Instagram posts or comment on other accounts’ posts.
- Reels use animated templates, not cinematic AI-generated video.
- AI provider usage can incur charges; configure spending limits.
- Publishing is limited to one post per UTC day.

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
   - `SARVAM_TTS_SPEAKER`: defaults to `shubh_enhi_ads`, a code-mixed English/Hindi persona. You can audition other `enhi` personas in Sarvam's voice catalog.
   - `SARVAM_TTS_PACE`: defaults to `1.0`.
   - `SARVAM_TTS_TEMPERATURE`: defaults to `0.7`.
   - `REEL_LANGUAGE`: `mixed` (default), `english`, or `hindi`.

Sarvam currently lists Bulbul v4 Flash at ₹2 per 1,000 characters on pay-as-you-go pricing;
check your dashboard for available starter credits and current account rates. API usage is
not guaranteed to remain free. See [Sarvam pricing](https://docs.sarvam.ai/api/getting-started/pricing).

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

