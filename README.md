# Central Social Factory (`22_socialFactory`)

One central `$0` 9:16 video studio powered by **one single `SLACK_BOT_TOKEN`**, delivering each enrolled brand's approved reels into **that brand's own dedicated Slack channel** (`#social-openittenders`, `#social-findmeatool`, `#social-praguekey`).

## How It Works (in Plain English)

1. **One Slack Connection (`SLACK_BOT_TOKEN`), Separate Channel Per Project:**
   - You connect Slack **once** in `22_socialFactory` (`SLACK_BOT_TOKEN` with `channels:read`, `channels:manage`, `channels:join`, `chat:write`, `files:write`).
   - Every enrolled project declares its own dedicated `slack_channel` (such as `"social-openittenders"` or `"social-findmeatool"`). If that channel doesn't exist yet when you enroll a new project, the bot auto-creates and joins it.
   - `registry.py` blocks any two projects from sharing the same channel, so your Make.com / n8n workflow watching `#social-<project>` never mixes brands.
2. **Silent In-Runner `@mgr-reviewer` + Pure JSON Posts:**
   - `@mgr-reviewer` checks every reel privately inside the runner before touching Slack (with 1 automatic retry if Attempt 1 fails).
   - Every message posted into a project's channel is pure parseable JSON (`"status": "approved"` with the `.mp4` attached, or `"status": "failed_qa"` on 2 consecutive failures), so Make.com / n8n filters `status = approved` with zero broken JSON runs.

## Quick Commands

```bash
# List enrolled project profiles and their dedicated Slack channels
python3 factory.py list-projects

# Resolve or auto-create a project's dedicated Slack channel
python3 factory.py ensure-channel --project openittenders

# Dry-run copy + @mgr rules on a live Open IT Tenders notice
python3 factory.py run --project openittenders --dry-run --skip-video

# Full local 1080x1920 MP4 dry-run (renders MP4 locally without posting to Slack)
python3 factory.py run --project openittenders --dry-run

# Run unit tests
python3 -m unittest discover -s tests -v
```

## Central Secrets (Configured Once Only)

| Secret / Variable | Purpose |
|---|---|
| `SLACK_BOT_TOKEN` | Single central Slack Bot token (`channels:read`, `channels:manage`, `channels:join`, `chat:write`, `files:write`) |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | Primary comma-separated LLM key/model slots |
| `GROQ_API_KEY` / `GROQ_MODEL` | Fallback comma-separated LLM key/model slots |
| `PEXELS_API_KEY` | Optional Pexels key for B-roll roundup reels |
