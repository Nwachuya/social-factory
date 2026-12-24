"""Starter template for enrolling a new project (`findmeatool`, `agentmink`, `diliguard`, etc.)."""

from __future__ import annotations

import re
from typing import Any

from projects.base import BrandVisuals, CandidateItem, MgrRules, ProjectProfile, WebFlowConfig

SITE_ORIGIN = "https://example.com"


def fetch_candidates(posted_keys: set[str], content_type: str = "auto") -> list[CandidateItem]:
    _ = (posted_keys, content_type)
    return []


def build_bundle(item: CandidateItem) -> dict[str, Any]:
    segments = [
        ("hook", f"Here is how {item.title} works in practice."),
        ("breakdown", item.summary or "Verified facts extracted directly from the live listing."),
        ("signals", "Check every key specification before making a decision."),
        ("cta", "Visit Example dot com and check the link in bio."),
    ]
    unified = f"{item.title}\nFull details at example.com (link in bio)"
    return {
        "project": "template",
        "content_type": item.content_type,
        "video_format": "editorial_broll_4scene",
        "kind": "single",
        "delivery_urgency": item.delivery_urgency,
        "valid_until": item.valid_until,
        "slug": item.slug,
        "title": item.title,
        "url": item.url,
        "voiceover_script": " ".join(s for _, s in segments),
        "caption": unified,
        "captions": {
            "youtube_title": item.title[:95],
            "youtube": unified,
            "instagram": unified,
            "facebook": unified,
            "x": f"{item.title}\n{item.url}"[:278],
            "linkedin": f"{item.title}\n\n{item.summary}\n\n{item.url}",
        },
        "stage_spec": {
            "top_tag": "LIVE BRIEF",
            "hero_title": item.title,
            "hero_sub": "Example Brand",
            "breakdown_items": [item.summary or "Verified point 1"],
            "signal_tags": ["Verified"],
            "cta_button": "Visit example.com",
            "segments": segments,
        },
    }


PROFILE = ProjectProfile(
    project_id="template",
    brand_name="Example Brand",
    spoken_domain="Example dot com",
    site_origin=SITE_ORIGIN,
    slack_channel="social-template",
    enabled=False,
    domain_pronunciations={"example.com": "Example dot com"},
    cta_hint_tokens=("example dot com", "link in bio"),
    visuals=BrandVisuals(domain_label="example.com"),
    web_flow=WebFlowConfig(),
    mgr_rules=MgrRules(
        required_spoken_phrases=("example dot com",),
        forbidden_regex=re.compile(r"\b(nobody tells you|nobody mentions)\b", re.IGNORECASE),
    ),
    fetch_candidates=fetch_candidates,
    build_bundle=build_bundle,
)
