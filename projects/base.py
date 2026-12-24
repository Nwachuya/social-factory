"""Declarative per-project contract for the Central Social Factory.

Every enrolled project defines:
  1. `slack_channel` -> its own dedicated, unique Slack channel (e.g. "social-openittenders" or "C0...")
  2. `fetch_candidates()` -> how to read fresh unposted live items from its public feed/API
  3. `build_copy(item)` -> project-specific spoken voiceover + platform captions
  4. `web_flow` -> exact mobile camera choreography for its website (selectors, theme, holds, karaoke overlay)
  5. `mgr_rules` -> project-specific @mgr-reviewer pass/fail gates + AI rubric prompt
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Pattern


@dataclass
class CandidateItem:
    """Normalized live item from any project's feed, sitemap, or API."""

    item_key: str
    slug: str
    title: str
    url: str
    summary: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class WebFlowConfig:
    """Camera & UI choreography for recording a project's live mobile page (9:16)."""

    mode: str = "live_page"  # "live_page" or "broll_card"
    hero_selector: str = "main h1, h1"
    invalid_h1_substrings: tuple[str, ...] = ("404", "page not found")
    dismiss_selectors: tuple[str, ...] = ()
    cta_selector: str = "button[type='submit'], a.btn-primary, .cta-primary"
    hero_hold_sec: float = 5.0
    trailing_tail_sec: float = 2.0
    burn_karaoke_captions: bool = True
    theme_storage_key: str = ""
    theme_html_attr: str = "data-theme"
    accent_hex: str = "#F59E0B"
    pexels_queries: tuple[str, ...] = ("modern software office", "city architecture")


@dataclass
class MgrRules:
    """Project-specific @mgr-reviewer hard conditions and AI grading rubric."""

    required_spoken_phrases: tuple[str, ...] = ()
    forbidden_spoken_substrings: tuple[str, ...] = ("undisclosed", "tbd")
    forbidden_caption_substrings: tuple[str, ...] = ("undisclosed",)
    forbidden_regex: Pattern[str] | None = None
    enforce_global_banned_yaml: bool = True
    require_url_on_x_and_linkedin: bool = True
    forbid_url_on_short_video_platforms: bool = True
    min_duration_sec: float = 16.0
    max_duration_sec: float = 105.0
    min_pass_score: int = 4
    ai_rubric_instructions: str = ""
    custom_validator: Callable[[dict[str, Any]], list[str]] | None = None


@dataclass
class ProjectProfile:
    """Complete plug-in definition for one brand/website inside Social Factory."""

    project_id: str
    brand_name: str
    spoken_domain: str
    site_origin: str
    slack_channel: str  # Dedicated channel name (e.g. "social-openittenders") or Slack ID ("C0...")
    slack_channel_env: str = ""  # Optional env override (e.g. "SLACK_CH_OPENITTENDERS")
    enabled: bool = True
    domain_pronunciations: dict[str, str] = field(default_factory=dict)
    cta_hint_tokens: tuple[str, ...] = ()
    voice: str = "en-US-AvaMultilingualNeural"
    web_flow: WebFlowConfig = field(default_factory=WebFlowConfig)
    mgr_rules: MgrRules = field(default_factory=MgrRules)
    fetch_candidates: Callable[[set[str]], list[CandidateItem]] = lambda _posted: []
    build_copy: Callable[[CandidateItem], dict[str, Any]] = lambda _item: {}
    on_approved_hook: Callable[[CandidateItem, dict[str, Any]], None] | None = None
