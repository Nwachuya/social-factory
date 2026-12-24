# Agents.md — Central Social Factory (`22_socialFactory`)

Read `~/.agents/AGENTS.md`, `~/.agents/MEMORY.md`, and `~/.agents/skills/my-voice/SKILL.md` + `banned.yaml` before enrolling or editing any project profile.

## Architecture Rules

1. **Hub-and-Spoke Separation (1 Central `SLACK_BOT_TOKEN`, Zero Secrets in Product Repos):**
   - Keep `SLACK_BOT_TOKEN`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `PEXELS_API_KEY`, video rendering, QA, and deduplication strictly inside `22_socialFactory`.
   - Individual product repos (`Open IT Tenders`, `FindMeATool`, `PragueKey`, `AgentMink`, `Omnimice`, etc.) never need Slack apps, video workflows, or `social_status` database migrations.
2. **Strictly 1 Dedicated, Unique Slack Channel Per Enrolled Project:**
   - Every enrolled `ProjectProfile` MUST declare its own dedicated `slack_channel` (e.g. `"social-openittenders"`, `"social-findmeatool"`, `"social-praguekey"`).
   - Registry validation rejects missing or duplicate `slack_channel` assignments across projects.
   - Zero `#tasks`, `#reviews`, or `#ops` channels per project. All `@mgr-reviewer` QA and 1-attempt self-healing rework happen silently inside `factory.py` before Slack is touched.
3. **Pure Parseable JSON in Each Project's Dedicated Channel:**
   - Approved `.mp4` uploads carry raw JSON (`"status": "approved"`, `"project"`, `"brand"`, `"channel"`, `"mgr_score"`, `"caption"`, `"youtube_title"`, `"youtube_caption"`, `"instagram"`, `"facebook"`, `"linkedin"`, `"x"`).
   - Rare 2-attempt failures also post raw JSON (`"status": "failed_qa"`, `"project"`, `"reason"`, `"run_url"`) so Make.com / n8n scenarios filtering `status == "approved"` never fail `JSON.parse()`.
4. **Zero Hardcoded LLM Models & Zero GitHub Actions Video Artifacts:**
   - Read LLM model IDs strictly from `GEMINI_MODEL` and `GROQ_MODEL` environment variables.
   - Never add `actions/upload-artifact` for video outputs in `.github/workflows/`.
