"""Declarative per-project contract for the Central Social Factory.

Supports 3 visual video formats across multiple content types per project:
  1. `editorial_broll_4scene`: 4-scene animated deep-dive over continuous Pexels B-roll
  2. `editorial_broll_roundup`: Top-3 / Top-5 animated countdown over Pexels B-roll
  3. `interactive_tool_demo`: Live mobile UI cursor interaction (strictly for interactive calculators/tools)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Pattern


@dataclass
class BrandVisuals:
    """Brand logo, typography, and dark/light stage tokens for 9:16 editorial reels."""

    domain_label: str = "example.com"
    logo_html: str = ""
    font_head_links: str = (
        '<link rel="preconnect" href="https://fonts.googleapis.com">'
        '<link href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,600;6..72,700'
        '&family=Plus+Jakarta+Sans:wght@500;600;700;800&display=swap" rel="stylesheet">'
    )
    font_display: str = "'Newsreader', Georgia, serif"
    font_body: str = "'Plus Jakarta Sans', -apple-system, sans-serif"
    dark_bg: str = "#0b0f17"
    dark_scrim: str = "rgba(11, 15, 23, 0.62)"
    dark_accent: str = "#38bdf8"
    dark_signal: str = "#f59e0b"
    light_bg: str = "#f6f5f1"
    light_scrim: str = "rgba(246, 245, 241, 0.74)"
    light_accent: str = "#0b4f6c"
    light_signal: str = "#b45309"
    cta_bg: str = "#f59e0b"
    cta_ink: str = "#0b0f17"


@dataclass
class CandidateItem:
    """Normalized live production unit (single item, Top-N roundup, or interactive tool demo)."""

    item_key: str
    slug: str
    title: str
    url: str
    content_type: str = "general"  # e.g. "tenders", "flats", "jobs", "lunch", "events", "tools"
    video_format: str = "editorial_broll_4scene"  # "editorial_broll_4scene" | "editorial_broll_roundup" | "interactive_tool_demo"
    kind: str = "single"  # "single" | "roundup" | "tool_demo"
    delivery_urgency: str = "scheduled_queue"  # "immediate" | "scheduled_queue" | "evergreen"
    valid_until: str = ""  # ISO-8601 expiry timestamp (empty = evergreen)
    summary: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class WebFlowConfig:
    """Interactive mobile UI choreography for `interactive_tool_demo` calculator/tool reels."""

    hero_selector: str = "main h1, h1"
    invalid_h1_substrings: tuple[str, ...] = ("404", "page not found")
    wait_until_h1_not_loading: bool = True
    dismiss_selectors: tuple[str, ...] = ()
    cta_selector: str = "button[type='submit'], a.btn-primary, .btn--primary"
    hero_hold_sec: float = 4.0
    trailing_tail_sec: float = 2.0
    burn_karaoke_captions: bool = True
    theme_storage_key: str = ""
    theme_html_attr: str = "data-theme"
    accent_hex: str = "#F59E0B"


@dataclass
class MgrRules:
    """Project-specific @mgr-reviewer hard conditions and AI grading rubric."""

    required_spoken_phrases: tuple[str, ...] = ()
    forbidden_spoken_substrings: tuple[str, ...] = ("undisclosed", "tbd", "zero czech crowns")
    forbidden_caption_substrings: tuple[str, ...] = ("undisclosed",)
    forbidden_regex: Pattern[str] | None = None
    enforce_global_banned_yaml: bool = True
    require_url_on_x_and_linkedin: bool = True
    forbid_url_on_short_video_platforms: bool = True
    min_duration_sec: float = 90.0
    max_duration_sec: float = 168.0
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
    slack_channel: str  # Dedicated channel ID ("C0...") or name ("openittenders", "praguekey")
    enabled: bool = True
    active_platforms: tuple[str, ...] = ("youtube", "instagram", "facebook", "x", "linkedin")
    supported_content_types: tuple[str, ...] = ("general",)
    domain_pronunciations: dict[str, str] = field(default_factory=dict)
    cta_hint_tokens: tuple[str, ...] = ()
    voice: str = "en-US-AvaMultilingualNeural"
    visuals: BrandVisuals = field(default_factory=BrandVisuals)
    web_flow: WebFlowConfig = field(default_factory=WebFlowConfig)
    mgr_rules: MgrRules = field(default_factory=MgrRules)
    fetch_candidates: Callable[[set[str], str], list[CandidateItem]] = lambda _posted, _ctype="auto": []
    build_bundle: Callable[[CandidateItem], dict[str, Any]] = lambda _item: {}
    on_approved_hook: Callable[[CandidateItem, dict[str, Any]], None] | None = None
    write_copy: Callable[[CandidateItem, dict[str, Any]], dict[str, Any]] | None = None
