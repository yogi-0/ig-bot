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
