"""Open IT Tenders (`https://openittenders.com`) profile for Central Social Factory.

Reads open enriched tenders straight from the public snapshot endpoint
(`https://openittenders.com/api/public/active-snapshot` — zero DB secrets required!),
maps Open IT Tenders' mobile walkthrough choreography (`#inlineTrialSubmit` / `#trial-access`),
and enforces Open IT Tenders' exact @mgr-reviewer OpSec & copy rules.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from datetime import datetime, timezone
from typing import Any

from core.speech import amount_currency_to_words, iso_date_to_words, truncate_word_boundary
from projects.base import CandidateItem, MgrRules, ProjectProfile, WebFlowConfig

SITE_ORIGIN = "https://openittenders.com"
SNAPSHOT_URL = f"{SITE_ORIGIN}/api/public/active-snapshot"

OPSEC_FORBIDDEN_RE = re.compile(
    r"\b(astro|github pages|github\.io|sqlite|python|node\.?js|cloudflare|d1|wrangler|"
    r"mcp|webhook|webhooks|ocds|unifiedtenderv1|uk_fts|uk_cf|eu_ted|au_austender|"
    r"ca_canadabuys|us_sam|scraper|scrapers|github actions|claude code|cursor|codex|"
    r"antigravity|go/no-go|go-no-go)\b",
    re.IGNORECASE,
)

NON_ENGLISH_RE = re.compile(
    r"\b(mae|wedi|gwasanaethau|oplossing|overheidsopdracht|dienstverlening|"
    r"beschaffung|ausschreibung|dienstleistungen|marché|fourniture|prestation)\b",
    re.IGNORECASE,
)

REGION_SPOKEN = {
    "UK": "the United Kingdom",
    "GB": "the United Kingdom",
    "US": "the United States",
    "IE": "Ireland",
    "AU": "Australia",
    "CA": "Canada",
    "EU": "Europe",
}

CLOSERS = (
    "Visit Open I T Tenders dot com and start your three-day free trial to open the full qualification brief and official buyer portal link.",
    "Go to Open I T Tenders dot com and start your three-day free trial for the full deliverables breakdown, mandatory gates, and submission link.",
    "Head to Open I T Tenders dot com and start your three-day free trial to inspect the full bid brief and receive daily matched alerts.",
)


def _clean_spoken_title(title: str, buyer: str = "") -> str:
    t = (title or "").replace("_", " ").strip()
    t = re.sub(r"^[A-Z]{2}-[A-Za-z\s]{2,28}:\s*", "", t)
    t = re.sub(r"^(?:[A-Za-z]{1,6}[-/\s]?\d[\w/-]*|\d[\w/-]{3,})\s*(?:[-:/–—]\s*|\s+)", "", t)
    if buyer and len(buyer.strip()) >= 4:
        t = re.sub(rf"\s+(?:for|by|at|with|-|–|—)\s+{re.escape(buyer.strip())}\s*$", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*[-–—]+\s*", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" -:;")
    return t or "Public Sector Software and Cloud Contract"


def _clean_complete_sentence(text: str, max_chars: int = 210) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "").replace("—", ", ").strip())
    cleaned = re.sub(r"\b[A-Z]{2,6}[-/]?\d{3,6}\b\s*[-:–]?\s*", "", cleaned).strip()
    if not cleaned:
        return ""
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip() and s.strip()[-1] in ".!?"]
    if not sents:
        return ""
    out: list[str] = []
    total = 0
    for s in sents:
        if "..." in s or "…" in s:
            continue
        if not out and len(s) <= 280:
            out.append(s)
            total += len(s)
        elif total + len(s) + 1 <= max_chars:
            out.append(s)
            total += len(s) + 1
        else:
            break
    return " ".join(out)


def fetch_openittenders_candidates(posted_keys: set[str]) -> list[CandidateItem]:
    """Fetch open, English-only tenders from the public snapshot excluding already-posted slugs."""
    url = f"{SNAPSHOT_URL}?v={int(datetime.now(timezone.utc).timestamp())}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    candidates: list[CandidateItem] = []
    for t in data.get("tenders") or []:
        slug = str(t.get("slug") or "").strip()
        title = str(t.get("title") or "").strip()
        if not slug or not title or slug in posted_keys or t.get("is_closed"):
            continue
        if NON_ENGLISH_RE.search(f"{title} {t.get('summary') or ''}"):
            continue
        days_rem = t.get("days_remaining")
        if isinstance(days_rem, (int, float)) and days_rem < 3:
            continue
        candidates.append(
            CandidateItem(
                item_key=slug,
                slug=slug,
                title=title,
                url=f"{SITE_ORIGIN}/tender/{slug}/",
                summary=str(t.get("summary") or "").strip(),
                meta=t,
            )
        )
    return candidates


def build_openittenders_copy(item: CandidateItem) -> dict[str, Any]:
    """Build solution-first, OpSec-clean spoken script and 5-platform captions."""
    t = item.meta
    buyer = str((t.get("buyer") or {}).get("name") or "A public sector buyer").strip()
    if buyer.isupper() and len(buyer) > 6:
        buyer = buyer.title()
    region_code = str(t.get("region") or t.get("country_code") or "UK").upper()
    spoken_market = REGION_SPOKEN.get(region_code, "the public sector")
    clean_title = _clean_spoken_title(item.title, buyer)

    budget = t.get("budget") or {}
    amt = budget.get("amount")
    curr = str(budget.get("currency") or "").upper()
    spoken_budget = ""
    visual_budget = ""
    if amt:
        try:
            f_amt = float(amt)
            if f_amt > 0:
                spoken_budget = amount_currency_to_words(f_amt, curr or "EUR")
                visual_budget = f"{curr or 'EUR'} {int(round(f_amt)):,}"
        except Exception:
            pass

    deadline_raw = str(t.get("deadline_at") or "").strip()
    spoken_deadline = iso_date_to_words(deadline_raw)
    visual_deadline = deadline_raw[:10] if len(deadline_raw) >= 10 else ""

    bp = t.get("brief_preview") or {}
    first_deliv = _clean_complete_sentence(str(bp.get("first_deliverable") or ""), max_chars=180)
    summary_sent = _clean_complete_sentence(item.summary, max_chars=190)

    slot = datetime.now(timezone.utc).hour // 2
    closer = CLOSERS[slot % len(CLOSERS)]

    # Solution-first spoken voiceover (Variant A with disclosed budget, Variant B without budget)
    parts: list[str] = []
    if spoken_budget:
        parts.append(
            f"{buyer} in {spoken_market} has opened a {spoken_budget} technology contract for {clean_title}."
        )
    else:
        parts.append(
            f"{buyer} in {spoken_market} has opened a public technology contract for {clean_title}."
        )

    if first_deliv:
        parts.append(f"The scope includes {first_deliv[0].lower() + first_deliv[1:] if first_deliv else ''}")
    elif summary_sent:
        parts.append(summary_sent)

    deliv_cnt = int(bp.get("deliverables_count") or 0)
    gates_cnt = int(bp.get("mandatory_gates_count") or 0)
    if deliv_cnt > 1 and gates_cnt > 0:
        parts.append(
            f"We extracted all {deliv_cnt} technical deliverables and {gates_cnt} mandatory eligibility gates so you can qualify the bid before writing a proposal."
        )

    if spoken_deadline:
        parts.append(f"Proposals close on {spoken_deadline}.")

    parts.append(closer)
    voiceover = " ".join(p.strip() for p in parts if p.strip()).replace("—", ", ")

    # Multi-line captions (word-boundary truncated; zero URLs on short-video platforms; direct URL on X & LinkedIn)
    line1 = truncate_word_boundary(f"{visual_budget + ' · ' if visual_budget else ''}{clean_title}", 112)
    line2 = truncate_word_boundary(f"Buyer: {buyer} ({region_code})", 80)
    line3 = (
        f"Closes {visual_deadline} · Full brief at openittenders.com (link in bio)"
        if visual_deadline
        else "Full qualification brief at openittenders.com (link in bio)"
    )
    unified_caption = f"{line1}\n{line2}\n{line3}"

    x_head = f"{line1}\n{line2}"
    if visual_deadline:
        x_head += f" · Closes {visual_deadline}"
    x_caption = f"{truncate_word_boundary(x_head, 215)}\n{item.url}"

    linkedin_caption = (
        f"{buyer} ({region_code}) published an open public-sector IT tender for {clean_title}"
        f"{f' valued at {visual_budget}' if visual_budget else ''}"
        f"{f', closing {visual_deadline}' if visual_deadline else ''}.\n\n"
        f"Review the extracted deliverables, eligibility gates, and buyer portal details: {item.url}"
    )

    yt_suffix = f" ({region_code} Public IT Tender)"
    yt_title = f"{truncate_word_boundary(clean_title, 98 - len(yt_suffix))}{yt_suffix}"

    return {
        "project": "openittenders",
        "kind": "single",
        "slug": item.slug,
        "title": clean_title,
        "url": item.url,
        "voiceover_script": voiceover,
        "caption": unified_caption,
        "captions": {
            "youtube_title": yt_title,
            "youtube": unified_caption,
            "instagram": unified_caption,
            "facebook": unified_caption,
            "x": x_caption,
            "linkedin": linkedin_caption,
        },
    }


def _notify_oit_d1_approved(item: CandidateItem, _bundle: dict[str, Any]) -> None:
    """Optional hook: if OIT_INTERNAL_SECRET is configured, also sync status='approved' to Open IT Tenders D1."""
    secret = os.environ.get("OIT_INTERNAL_SECRET", "").strip() or os.environ.get("INTERNAL_DIGEST_SECRET", "").strip()
    if not secret:
        return
    req = urllib.request.Request(
        f"{SITE_ORIGIN}/api/internal/social/status",
        data=json.dumps({"slug": item.slug, "status": "approved"}).encode("utf-8"),
        headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15):
            pass
    except Exception:
        pass


PROFILE = ProjectProfile(
    project_id="openittenders",
    brand_name="Open IT Tenders",
    spoken_domain="Open I T Tenders dot com",
    site_origin=SITE_ORIGIN,
    slack_channel="social-openittenders",
    slack_channel_env="SLACK_CH_OPENITTENDERS",
    enabled=True,
    domain_pronunciations={
        "openittenders.com": "Open I T Tenders dot com",
        "Open IT Tenders": "Open I T Tenders",
    },
    cta_hint_tokens=("three-day free trial", "open i t tenders dot com"),
    web_flow=WebFlowConfig(
        mode="live_page",
        hero_selector="main h1",
        invalid_h1_substrings=("open public it tenders, curated daily", "page not found"),
        cta_selector="#inlineTrialSubmit, a.btn-primary",
        hero_hold_sec=5.0,
        trailing_tail_sec=2.0,
        burn_karaoke_captions=True,
        theme_storage_key="ts-theme",
        theme_html_attr="data-theme",
        accent_hex="#F59E0B",
    ),
    mgr_rules=MgrRules(
        required_spoken_phrases=("open i t tenders dot com", "three-day free trial"),
        forbidden_spoken_substrings=("undisclosed", "open deadline", "go/no-go"),
        forbidden_caption_substrings=("undisclosed", "open deadline", "go/no-go"),
        forbidden_regex=OPSEC_FORBIDDEN_RE,
        ai_rubric_instructions=(
            "VALID APPROVED VARIATIONS (never deduct points for these):\n"
            "- Variant A (disclosed budget) and Variant B (unpriced US/CA/AU/EU/IE notices with no dollar figure).\n"
            "STRICT REJECTION DEFECTS (score 1-3, decision='REJECTED' ONLY if present):\n"
            "1. Non-English tender words (German, French, Dutch, Welsh, etc.).\n"
            "2. Mid-word truncation or cut-off sentence.\n"
            "3. Raw procurement reference codes, underscores, or unexpanded currency tickers ('GBP') in voiceover.\n"
            "4. Tech-stack/backend OpSec disclosure or prescriptive Go/No-Go verdict.\n"
            "5. Missing 3-day free trial CTA or URL leaked inside unified short-video caption.\n"
            "If none of these 5 defects exist, APPROVE with score 4 or 5."
        ),
    ),
    fetch_candidates=fetch_openittenders_candidates,
    build_copy=build_openittenders_copy,
    on_approved_hook=_notify_oit_d1_approved,
)
