# Instagram bot update

Copy these files into the root of your bot repository, including `package-lock.json`.
If your repository already has a `.gitignore`, merge its entries instead of replacing it.
If it already has a `package.json` or `package-lock.json`, merge the Remotion
dependencies and regenerate the lockfile rather than overwriting existing dependencies.
Preserve your existing `state.json` and `model_stats.json` if present. Replace the existing bot workflow rather than
running both workflows, or both may reply to the same comments.

The workflow uses Instagram API with Facebook Login and GitHub Actions' Python 3.12.
Grant Actions read/write repository contents permission. Add the existing secrets
`IGACCESSTOKEN`, `IGUSERID`, and `GEMINIAPIKEY`. `NVIDIAKEY` is optional;
`GROQAPIKEY` is an optional additional fallback. `POLLINATIONSKEY` is required
for image posts. Confirm each provider's free allowance and configure spending
limits before enabling it: the bot cannot enforce external provider charges.
After disabling paid usage or setting hard spending limits with each provider,
set the repository Actions variable `FREE_TIER_CONFIRMED` to `1`. This is a
confirmation gate, not a way to enforce a provider's spending limit.

In Actions, run **Instagram bot** and choose `suggest`, `models`, `catalog`, `preview`, `image`,
`reel`, or `comments`. A topic is optional; when blank, the first Google News search result
is used. `suggest` prints headlines without posting. `preview` renders a Reel as
a downloadable Actions artifact without posting it; a subsequent `reel` run
generates a new Reel rather than publishing that preview. News search results are
topic suggestions, not verified viral or reach rankings. The hourly schedule
checks comments only; it does not publish posts. The bot permits one post per
UTC date. GitHub can delay or skip scheduled runs.

`catalog` queries the model-list endpoints of configured Gemini, Groq, and
NVIDIA providers, prints their IDs, and uploads `model_catalog.json` as an Actions
artifact. It lists what these endpoints return, not necessarily every model or
service offered by each provider. Gemini's catalog includes supported generation
methods; Groq and NVIDIA entries are not automatically filtered for chat capability.
Providers without keys are listed as skipped. If a provider fails, the workflow
fails but preserves results from the others in the artifact. A listed model is
not necessarily free, enabled for your account, or suitable for a task.
Discovery does not enable models for generation: add chosen IDs to the
appropriate `GEMINI_MODELS`, `GROQ_MODELS`, or `NVIDIA_MODELS` repository
variable only after checking suitability and provider spending limits.
Alternatively, run `python bot.py --mode catalog` locally with the same
environment variables; the result is written to `model_catalog.json`.

For each text request, the bot first sends a short, real generation request as a
health check; it switches models if the check takes over 3 seconds or fails.
The actual generation has a separate 90-second limit. Each model's recent
latency and success rate are tracked separately for captions, image prompts,
Reel scripts, and comment replies. Models are ranked using those observed
results; an occasional exploratory attempt lets other models be re-evaluated.
`models` prints the recorded statistics. Reel success includes JSON structure
validation, but the bot cannot automatically measure factual or creative
quality. Statistics are saved in `model_stats.json` and committed with state;
they contain model names and timings, but no prompts or API keys. Provider model
health checks are real API calls: they use quota and may incur charges, including
if a timed-out request continues on the provider's side.

Optional repository variables `AI_MODELS_CAPTION`, `AI_MODELS_IMAGE_PROMPT`,
`AI_MODELS_REEL_SCRIPT`, and `AI_MODELS_COMMENT_REPLY` restrict eligible models
for each task. Values are comma-separated provider/model names, for example
`gemini/gemini-4-hydrogen,groq/llama-3.3-70b-versatile`. Each model must also
be enabled in the provider's model list and have its API key configured. Leave a
task variable empty to allow all configured models.

Reels use a fixed Remotion animation template, Edge TTS voiceover, and Instagram's
resumable video upload. The on-screen scene text is shown in equal time blocks,
not synchronized word-level subtitles. No copyrighted music or Instagram music
library track is added. Reels are not AI-generated cinematic video. Remotion's
free license eligibility and Edge TTS's availability/terms must be checked.
For local rendering, `REMOTION_BROWSER_EXECUTABLE` can point to an installed
Chrome executable if the automatic browser download fails.

Text models can be configured through repository Actions variables `GEMINI_MODELS`,
`GROQ_MODELS`, and `NVIDIA_MODELS` as comma-separated model IDs. Availability, pricing, free quotas,
and permissions depend on your account. The defaults may stop working.

State is committed to the repository after a run, so it is visible to anyone
who can read that repository. `pending_publish` and `pending_replies` mark
requests whose outcomes may be uncertain. If a request fails after being sent,
check Instagram before removing its pending marker. A cancelled runner, failed
state push, concurrent repository updates, or lost response can still cause
uncertainty; don't rerun blindly. This is not an exactly-once system.

Comments are checked on the first page of the five newest posts. Replies are
generated automatically and should be monitored. Media and text are sent to
external providers. Keep API keys in GitHub Secrets, not in this repository.
