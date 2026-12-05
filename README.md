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

Reel scripts can be generated in English, Hindi, or a mixed style. Set the following
repository Actions variables (Settings → Secrets and variables → Actions → Variables):

- `REEL_LANGUAGE`: `mixed` (default), `english`, or `hindi`.
- `REEL_VOICE_EN`: Edge TTS voice for Latin-script scenes (default: `en-US-AriaNeural`).
- `REEL_VOICE_HI`: Edge TTS voice for Devanagari scenes (default: `hi-IN-SwaraNeural`).

Set these variables to the voice IDs only (for example, `en-US-AriaNeural`), not the descriptive text from this table. If a non-ID value is supplied, the bot warns and falls back to the default voice.

Each spoken scene is synthesized separately. The renderer uses measured scene durations
to switch the on-screen caption in sync with its voiceover. Use the manual `preview`
mode first; it creates an artifact and does not publish to Instagram.

## Manual publishing approval

The `preview` mode only generates a Reel artifact and never publishes. After reviewing
that artifact, start a separate manual workflow run using `image` or `reel` and type
exactly `APPROVE` into the `publish_approval` input. Publishing is blocked if that
confirmation is absent. Do not put access tokens or API keys in workflow inputs.
