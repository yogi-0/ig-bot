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
- Reels use three scene-specific AI-generated illustrations with cinematic camera motion, animated captions, and transitions; they are not full AI-generated video clips.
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
for each spoken scene using the existing Pollinations image API. Remotion crops the images
to portrait 9:16 and adds slow camera movement, layered gradients, scene labels, and
synchronized captions. The renderer uses generated still images rather than full AI video
clips, which keeps the workflow lighter and more cost-conscious.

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

