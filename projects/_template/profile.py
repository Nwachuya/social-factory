"""Starter template for adding a new project (`findmeatool`, `praguekey`, `agentmink`, etc.).

To add a new project in ~5 minutes:
  1. Copy `projects/_template/` to `projects/<your_slug>/`
  2. Fill in `SITE_ORIGIN`, `fetch_candidates()`, `build_copy()`, `WebFlowConfig`, and `MgrRules`
  3. Register `PROFILE` in `projects/registry.py`
Zero Slack apps, zero per-repo GitHub Secrets, and zero database migrations needed.
"""

from __future__ import annotations

import re
from typing import Any

from projects.base import CandidateItem, MgrRules, ProjectProfile, WebFlowConfig

SITE_ORIGIN = "https://example.com"


def fetch_candidates(posted_keys: set[str]) -> list[CandidateItem]:
    """Fetch live items from your public JSON feed, RSS feed, or sitemap, skipping `posted_keys`."""
    _ = posted_keys
    return []


def build_copy(item: CandidateItem) -> dict[str, Any]:
    """Return solution-first voiceover_script + multi-platform captions."""
    unified = f"{item.title}\nFull details at example.com (link in bio)"
    return {
        "project": "template",
        "kind": "single",
        "slug": item.slug,
        "title": item.title,
        "url": item.url,
        "voiceover_script": (
            f"Here is how {item.title} works in practice. {item.summary} "
            "Visit Example dot com and check the link in bio to try it."
        ),
        "caption": unified,
        "captions": {
            "youtube_title": item.title[:98],
            "youtube": unified,
            "instagram": unified,
            "facebook": unified,
            "x": f"{item.title}\n{item.url}"[:278],
            "linkedin": f"{item.title}\n\n{item.summary}\n\n{item.url}",
        },
    }


PROFILE = ProjectProfile(
    project_id="template",
    brand_name="Example Brand",
    spoken_domain="Example dot com",
    site_origin=SITE_ORIGIN,
    slack_channel="social-template",
    enabled=False,  # Flip to True once registered in projects/registry.py
    domain_pronunciations={"example.com": "Example dot com"},
    cta_hint_tokens=("example dot com", "link in bio"),
    web_flow=WebFlowConfig(
        mode="live_page",
        hero_selector="main h1, h1",
        cta_selector="a.btn-primary, button[type='submit']",
        hero_hold_sec=5.0,
        trailing_tail_sec=2.0,
        burn_karaoke_captions=True,
    ),
    mgr_rules=MgrRules(
        required_spoken_phrases=("example dot com",),
        forbidden_regex=re.compile(r"\b(nobody tells you|nobody mentions)\b", re.IGNORECASE),
        ai_rubric_instructions=(
            "Approve (score 4-5) when the script opens directly on the concrete value, "
            "states verified facts accurately, and ends with a clear CTA."
        ),
    ),
    fetch_candidates=fetch_candidates,
    build_copy=build_copy,
)
