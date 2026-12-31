"""Open IT Tenders (`https://openittenders.com`) profile for Central Social Factory (`#openittenders`).

Produces animated 9:16 Pexels B-roll reels (never plain scroll recordings):
  1. `single`  -> `editorial_broll_4scene` (4-scene tender deep-dive: Hook -> Deliverables -> Gates/Stack -> 3-Day Trial CTA)
  2. `roundup` -> `editorial_broll_roundup` (Top 3 open IT tenders by market)
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from core.http_client import fetch_json_resilient
from core.mgr_gate import load_banned_tokens
from core.speech import amount_currency_to_words, int_to_words, iso_date_to_words, truncate_word_boundary
from projects.base import BrandVisuals, CandidateItem, MgrRules, ProjectProfile, WebFlowConfig

SITE_ORIGIN = "https://openittenders.com"
SNAPSHOT_URL = f"{SITE_ORIGIN}/api/public/active-snapshot"

OIT_LOGO_SVG = (
    '<svg viewBox="0 0 384 288" width="22" height="16.5" aria-hidden="true">'
    '<path fill="currentColor" fill-rule="evenodd" d="M 86 0 L 384 0 L 384 46 L 340 46 L 340 288 '
    'L 294 288 L 294 46 L 172 46 L 172 202 A 86 86 0 0 1 86 288 A 86 86 0 0 1 0 202 L 0 86 '
    'A 86 86 0 0 1 86 0 Z M 86 46 A 40 40 0 0 0 46 86 L 46 202 A 40 40 0 0 0 126 202 L 126 86 '
    'A 40 40 0 0 0 86 46 Z" />'
    '<rect x="210" y="84" width="46" height="204" fill="var(--accent)" />'
    "</svg>"
)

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

REGION_META = {
    "UK": ("UK", "the United Kingdom", ("London skyline aerial", "modern software office")),
    "US": ("US", "the United States", ("New York skyline aerial", "Washington DC architecture")),
    "IE": ("Ireland", "Ireland", ("Dublin city architecture", "software engineering office")),
    "AU": ("Australia", "Australia", ("Sydney skyline", "Melbourne city architecture")),
    "CA": ("Canada", "Canada", ("Toronto skyline", "Vancouver city aerial")),
    "EU": ("European", "Europe", ("European city skyline", "modern corporate architecture")),
}

CLOSERS = (
    "Visit Open I T Tenders dot com and start your three-day free trial to open the full qualification brief and official buyer portal link.",
    "Go to Open I T Tenders dot com and start your three-day free trial for the full deliverables breakdown, mandatory gates, and submission link.",
    "Head to Open I T Tenders dot com and start your three-day free trial to inspect the full bid brief and receive daily matched alerts.",
)


def _clean_spoken_title(title: str, buyer: str = "") -> str:
    t = (title or "").replace("_", " ").replace("&amp;", "and").replace("&", "and").replace("—", " - ").strip()
    t = re.sub(r"\b([Ee])-([fF]fective)\b", "Effective", t)
    t = re.sub(r"^[A-Z]{2}-[A-Za-z\s]{2,28}:\s*", "", t)
    t = re.sub(r"^(?:[A-Za-z]{1,6}[-/\s]?\d[\w/-]*|\d[\w/-]{3,})\s*(?:[-:/–—]\s*|\s+)", "", t)
    if buyer and len(buyer.strip()) >= 4:
        t = re.sub(rf"\s+(?:for|by|at|with|-|–|—)\s+{re.escape(buyer.strip())}\s*$", "", t, flags=re.IGNORECASE)
    # Only replace spaced separator dashes (` - `, ` – `), never intra-word hyphens (`cloud-hosted`, `multi-year`)
    t = re.sub(r"\s+[-–—]+\s+", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" -:;")
    return t or "Public Sector Software and Cloud Contract"


def _clean_complete_sentence(text: str, max_chars: int = 200) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "").replace("&amp;", "and").replace("&", "and").replace("—", ", ").strip())
    cleaned = re.sub(r"\b[A-Z]{2,6}[-/]?\d{3,6}\b\s*[-:–]?\s*", "", cleaned).strip()
    # Strip any sentence containing raw http(s):// or www. portal URLs (prevents portal leaks & 'HTTPS forward slash' speech)
    raw_sents = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+", cleaned)
        if s.strip() and not re.search(r"(?:https?://|www\.|\.[a-z]{2,3}/)", s, re.IGNORECASE)
    ]
    cleaned = " ".join(raw_sents)
    cleaned = re.sub(r"\bchanges\b", "updates", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bchange\b", "update", cleaned, flags=re.IGNORECASE)
    b_words, b_phrases = load_banned_tokens()
    for ph in b_phrases:
        if len(ph) >= 4:
            cleaned = re.sub(rf"\b{re.escape(ph)}\b", "", cleaned, flags=re.IGNORECASE)
    for bw in b_words:
        if len(bw) >= 3:
            cleaned = re.sub(rf"\b{re.escape(bw)}\b", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+([,.;?!])", r"\1", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return ""
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip() and s.strip()[-1] in ".!?"]
    if not sents:
        return truncate_word_boundary(cleaned, max_chars) + "."
    out: list[str] = []
    total = 0
    for s in sents:
        if "..." in s or "…" in s:
            continue
        if not out and len(s) <= 270:
            out.append(s)
            total += len(s)
        elif total + len(s) + 1 <= max_chars:
            out.append(s)
            total += len(s) + 1
        else:
            break
    return " ".join(out)


def fetch_openittenders_candidates(posted_keys: set[str], content_type: str = "auto") -> list[CandidateItem]:
    now = datetime.now(timezone.utc)
    data = fetch_json_resilient(SNAPSHOT_URL, timeout_sec=25)

    tenders = [
        t for t in (data.get("tenders") or [])
        if t.get("slug")
        and t.get("title")
        and not t.get("is_closed")
        and not NON_ENGLISH_RE.search(f"{t.get('title','')} {t.get('summary','')}")
        and (not isinstance(t.get("days_remaining"), (int, float)) or t["days_remaining"] >= 4)
    ]

    req_mode = (content_type or "auto").strip().lower()
    want_roundup = req_mode == "roundup" or (req_mode == "auto" and (now.hour // 2) % 3 == 2)

    candidates: list[CandidateItem] = []

    if want_roundup:
        for mkt in ("UK", "US", "CA", "IE", "AU", "EU"):
            rkey = f"roundup-{mkt.lower()}-{now.strftime('%Y-%m-%d')}"
            if rkey in posted_keys:
                continue
            m_pool = [t for t in tenders if str(t.get("region") or "").upper() == mkt]
            if len(m_pool) >= 3:
                picked_t = m_pool[:3]
                candidates.append(
                    CandidateItem(
                        item_key=rkey,
                        slug=rkey,
                        title=f"Open {mkt} Public IT Contracts Accepting Proposals",
                        url=f"{SITE_ORIGIN}/region/{mkt.lower()}/",
                        content_type="tenders_roundup",
                        video_format="editorial_broll_roundup",
                        kind="roundup",
                        delivery_urgency="scheduled_queue",
                        valid_until=(now + timedelta(days=7)).strftime("%Y-%m-%dT23:59:00Z"),
                        meta={"market": mkt, "tenders": picked_t},
                    )
                )

    for t in tenders:
        slug = str(t["slug"]).strip()
        if slug in posted_keys:
            continue
        dl = str(t.get("deadline_at") or "")[:10]
        valid_until = f"{dl}T23:59:00Z" if len(dl) == 10 else (now + timedelta(days=14)).strftime("%Y-%m-%dT23:59:00Z")
        candidates.append(
            CandidateItem(
                item_key=slug,
                slug=slug,
                title=str(t["title"]).strip(),
                url=f"{SITE_ORIGIN}/tender/{slug}/",
                content_type="tenders",
                video_format="editorial_broll_4scene",
                kind="single",
                delivery_urgency="scheduled_queue",
                valid_until=valid_until,
                summary=str(t.get("summary") or "").strip(),
                meta=t,
            )
        )
    return candidates


def build_openittenders_bundle(item: CandidateItem) -> dict[str, Any]:
    slot = datetime.now(timezone.utc).hour // 2
    closer = CLOSERS[slot % len(CLOSERS)]

    if item.video_format == "editorial_broll_roundup":
        mkt = str(item.meta["market"]).upper()
        m_label, m_spoken, pexels_q = REGION_META.get(mkt, ("Public Sector", "the public sector", ("modern software office",)))
        t_list = item.meta["tenders"][:3]
        leads = ("First", "Second", "Third")
        segments: list[tuple[str, str]] = [
            (
                "cover",
                f"Here are open public technology contracts in {m_spoken} where software, cloud, cyber, and digital agencies can submit proposals on official government procurement portals.",
            )
        ]
        cards: list[dict[str, Any]] = []
        for idx, t in enumerate(t_list, 1):
            buyer = str((t.get("buyer") or {}).get("name") or "Public Buyer").replace("—", "-").replace("&", "and").strip()
            if buyer.isupper() and len(buyer) > 6:
                buyer = buyer.title()
            c_title = _clean_spoken_title(str(t.get("title") or ""), buyer)
            b_obj = t.get("budget") or {}
            amt = float(b_obj.get("amount") or 0) if b_obj.get("amount") else 0.0
            curr = str(b_obj.get("currency") or "EUR").upper()
            b_disp = f"{curr} {int(round(amt)):,}" if amt > 0 else "Active Bid"
            b_spoken = f"valued at {amount_currency_to_words(amt, curr)}" if amt > 0 else "open for supplier bids"
            dl = str(t.get("deadline_at") or "")[:10]
            dl_spoken = f" The contracting authority accepts submissions until {iso_date_to_words(dl)}." if dl else ""
            sum_line = _clean_complete_sentence(str(t.get("summary") or ""), 155)
            days = t.get("days_remaining")
            badge = f"{int(days)} DAYS LEFT" if isinstance(days, (int, float)) and days > 0 else "OPEN BID"
            segments.append(
                (
                    f"item_{idx}",
                    f"{leads[idx - 1]}, {buyer} has published a notice for {c_title}, {b_spoken}.{dl_spoken} {sum_line}".strip(),
                )
            )
            cards.append(
                {
                    "rank": f"0{idx}",
                    "badge": badge,
                    "eyebrow": f"{buyer} · {mkt}",
                    "title": truncate_word_boundary(c_title, 74),
                    "teaser_left": truncate_word_boundary(buyer, 20),
                    "teaser_right": b_disp,
                    "metrics": [("VALUE", b_disp), ("CLOSES", dl or "Open")],
                    "summary": _clean_complete_sentence(str(t.get("summary") or ""), 135),
                }
            )
        segments.append(
            (
                "cta",
                f"On Open I T Tenders dot com, you can inspect extracted technical deliverables, mandatory security certifications, and direct buyer submission portals across six English-speaking public markets. {closer}",
            )
        )
        headline = f"Open {m_label} Public IT Contracts Accepting Bids"
        teaser_entries: list[str] = []
        for c in cards:
            entry = f"{c['teaser_left']} ({c['teaser_right']})"
            candidate_line = " · ".join([*teaser_entries, entry])
            if len(candidate_line) <= 132:
                teaser_entries.append(entry)
        teaser_line = " · ".join(teaser_entries) if teaser_entries else f"{cards[0]['teaser_left']} ({cards[0]['teaser_right']})"
        unified = f"{truncate_word_boundary(headline, 86)}\n{teaser_line}\nFull briefs at openittenders.com (link in bio)"
        stage_spec = {
            "top_tag": f"{m_label.upper()} ROUNDUP",
            "cover_kicker": f"{m_label.upper()} PUBLIC IT TENDERS",
            "headline": headline,
            "cover_sub": "Verified software, cloud, cyber, and AI contracts accepting proposals.",
            "pexels_queries": pexels_q,
            "cards": cards,
            "cta_kicker": "FULL BRIEF & PORTAL LINKS",
            "cta_heading": "Open extracted bid briefs & buyer portals",
            "cta_sub": "Deliverables, mandatory security gates, and matched daily alerts across 6 English markets.",
            "cta_button": "Start 3-day free trial",
            "cta_foot": "Share with an agency partner who bids on public contracts",
            "segments": segments,
        }
        return {
            "project": "openittenders",
            "content_type": "tenders_roundup",
            "video_format": "editorial_broll_roundup",
            "kind": "roundup",
            "delivery_urgency": item.delivery_urgency,
            "valid_until": item.valid_until,
            "slug": item.slug,
            "title": headline,
            "url": item.url,
            "voiceover_script": "\n\n".join(s for _, s in segments),
            "caption": unified,
            "captions": {
                "youtube_title": truncate_word_boundary(headline, 95),
                "youtube": unified,
                "instagram": unified,
                "facebook": unified,
                "x": f"{truncate_word_boundary(f'{headline} · {teaser_line}', 215)}\n{item.url}",
                "linkedin": f"{headline}:\n{teaser_line}\n\nInspect the extracted briefs: {item.url}",
            },
            "stage_spec": stage_spec,
        }

    # Single Tender 4-Scene Deep-Dive (`editorial_broll_4scene`)
    t = item.meta
    buyer = str((t.get("buyer") or {}).get("name") or "A public sector buyer").replace("—", "-").replace("&", "and").strip()
    if buyer.isupper() and len(buyer) > 6:
        buyer = buyer.title()
    region_code = str(t.get("region") or t.get("country_code") or "UK").upper()
    m_label, spoken_market, pexels_q = REGION_META.get(region_code, ("Public", "the public sector", ("modern software office",)))
    clean_title = _clean_spoken_title(item.title, buyer)

    budget = t.get("budget") or {}
    amt = float(budget.get("amount") or 0) if budget.get("amount") else 0.0
    curr = str(budget.get("currency") or "EUR").upper()
    spoken_budget = amount_currency_to_words(amt, curr) if amt > 0 else ""
    visual_budget = f"{curr} {int(round(amt)):,}" if amt > 0 else ""

    deadline_raw = str(t.get("deadline_at") or "").strip()
    spoken_deadline = iso_date_to_words(deadline_raw)
    visual_deadline = deadline_raw[:10] if len(deadline_raw) >= 10 else ""
    days = t.get("days_remaining")
    days_badge = f"{int(days)} DAYS LEFT" if isinstance(days, (int, float)) and days > 0 else "OPEN TENDER"

    bp = t.get("brief_preview") or {}
    first_deliv = _clean_complete_sentence(str(bp.get("first_deliverable") or ""), 175)
    summary_sent = _clean_complete_sentence(item.summary, 185)
    deliv_cnt = int(bp.get("deliverables_count") or 0)
    gates_cnt = int(bp.get("mandatory_gates_count") or 0)
    qs_cnt = int(bp.get("questions_count") or 0)
    docs_cnt = int(bp.get("documents_count") or 0)
    tech_list = [str(x).strip() for x in (bp.get("tech_stack_preview") or []) if str(x).strip()]
    cat_tags = [str(c).replace("-", " ").title() for c in ((t.get("taxonomy") or {}).get("categories") or [])[:3] if c]

    s1 = (
        f"{buyer} in {spoken_market} has opened a {spoken_budget} public technology contract for {clean_title}. "
        "Qualified IT, cloud, cyber, and digital delivery consultancies can review the extracted qualification brief before allocating bid-writing hours."
        if spoken_budget
        else f"{buyer} in {spoken_market} has opened a public technology contract for {clean_title}. "
        "Qualified IT, cloud, cyber, and digital delivery consultancies can review the extracted qualification brief before allocating bid-writing hours."
    )
    scope_body = " ".join(x for x in (first_deliv, summary_sent) if x).strip()
    if not scope_body:
        scope_body = f"The contracting authority is soliciting qualified supplier proposals covering implementation, delivery milestones, and support for {clean_title}."
    s2 = (
        f"The technical scope covers {scope_body[0].lower() + scope_body[1:] if len(scope_body) > 1 and not scope_body[:2].isupper() else scope_body} "
        "Reading the structured deliverable summary first lets your bid and engineering leads verify technical fit before downloading a multi-part procurement archive."
    )
    s3_parts = [
        f"From the official specification documents, we extracted {int_to_words(max(deliv_cnt, 1))} core deliverables and {int_to_words(max(gates_cnt, 1))} mandatory compliance and eligibility gates so your commercial director can qualify insurance thresholds, security clearances, and past-performance requirements upfront."
    ]
    if spoken_deadline:
        s3_parts.append(f"The contracting authority accepts formal submissions until {spoken_deadline}.")
    s3 = " ".join(s3_parts)
    s4 = (
        "During your three-day free trial on Open I T Tenders dot com, you get direct access to the contracting authority submission portal, "
        f"every extracted deliverable and mandatory gate, and daily or Monday digest alerts matched to your agency across the United Kingdom, United States, Ireland, Canada, Australia, and Europe. {closer}"
    )

    segments = [("hook", s1), ("breakdown", s2), ("signals", s3), ("cta", s4)]

    line1 = truncate_word_boundary(f"{visual_budget + ' · ' if visual_budget else ''}{clean_title}", 112)
    line2 = truncate_word_boundary(f"Buyer: {buyer} ({region_code})", 80)
    line3 = (
        f"Closes {visual_deadline} · Full brief at openittenders.com (link in bio)"
        if visual_deadline
        else "Full qualification brief at openittenders.com (link in bio)"
    )
    unified_caption = f"{line1}\n{line2}\n{line3}"
    x_head = f"{line1}\n{line2}" + (f" · Closes {visual_deadline}" if visual_deadline else "")
    x_caption = f"{truncate_word_boundary(x_head, 215)}\n{item.url}"
    linkedin_caption = (
        f"{buyer} ({region_code}) published an open public-sector IT tender for {clean_title}"
        f"{f' valued at {visual_budget}' if visual_budget else ''}"
        f"{f', closing {visual_deadline}' if visual_deadline else ''}.\n\n"
        f"Review the extracted deliverables, eligibility gates, and buyer portal details: {item.url}"
    )
    yt_suffix = f" ({region_code} Public IT Tender)"
    yt_title = f"{truncate_word_boundary(clean_title, 98 - len(yt_suffix))}{yt_suffix}"

    breakdown_rows = []
    if first_deliv:
        breakdown_rows.append(truncate_word_boundary(first_deliv, 95))
    if deliv_cnt > 1:
        breakdown_rows.append(f"+{deliv_cnt - 1} additional deliverables extracted in full brief")
    if gates_cnt > 0:
        breakdown_rows.append(f"{gates_cnt} mandatory eligibility & security gates verified")
    if docs_cnt > 0 or qs_cnt > 0:
        breakdown_rows.append(
            f"{qs_cnt} buyer clarification questions & {max(docs_cnt, 1)} tender pack documents"
            if qs_cnt
            else f"{docs_cnt} primary specification documents linked"
        )
    if not breakdown_rows:
        breakdown_rows.append("Structured deliverables, eligibility gates, and buyer portal link")

    stage_spec = {
        "top_tag": f"LIVE {m_label.upper()} TENDER",
        "pexels_queries": pexels_q,
        "hero_stat_label": "ESTIMATED CONTRACT VALUE" if visual_budget else "",
        "hero_stat": visual_budget,
        "hero_kicker": f"{region_code} · {days_badge}",
        "hero_title": truncate_word_boundary(clean_title, 76),
        "hero_sub": f"{buyer} · {m_label}",
        "breakdown_kicker": "EXTRACTED BID BRIEF",
        "breakdown_heading": f"What {truncate_word_boundary(buyer, 28)} Needs",
        "breakdown_summary": truncate_word_boundary(summary_sent, 130),
        "breakdown_items": breakdown_rows,
        "signals_kicker": "QUALIFICATION & TIMELINE",
        "signals_heading": "Before You Write a Proposal",
        "signal_tags": (tech_list + cat_tags + [region_code])[:5],
        "signal_highlight_label": "SUBMISSION DEADLINE",
        "signal_highlight_value": f"{visual_deadline} ({days_badge.title()})" if visual_deadline else days_badge.title(),
        "signal_notes": [
            "Direct contracting authority submission link included in your 3-day trial.",
            "Matched daily alerts across UK, US, Ireland, Canada, Australia, and EU.",
        ],
        "cta_kicker": "FULL BRIEF & BUYER PORTAL",
        "cta_heading": "Open official portal link & full bid brief",
        "cta_sub": "Start your 3-day free trial on Open IT Tenders to inspect every deliverable and mandatory gate.",
        "cta_button": "Start 3-day free trial",
        "cta_foot": "Share with an agency partner who builds systems like this",
        "segments": segments,
    }

    return {
        "project": "openittenders",
        "content_type": "tenders",
        "video_format": "editorial_broll_4scene",
        "kind": "single",
        "delivery_urgency": item.delivery_urgency,
        "valid_until": item.valid_until,
        "slug": item.slug,
        "title": clean_title,
        "url": item.url,
        "voiceover_script": " ".join(s for _, s in segments),
        "caption": unified_caption,
        "captions": {
            "youtube_title": yt_title,
            "youtube": unified_caption,
            "instagram": unified_caption,
            "facebook": unified_caption,
            "x": x_caption,
            "linkedin": linkedin_caption,
        },
        "stage_spec": stage_spec,
    }


OIT_VISUALS = BrandVisuals(
    domain_label="openittenders.com",
    logo_html=OIT_LOGO_SVG,
    dark_bg="#0b0f17",
    dark_scrim="rgba(11, 15, 23, 0.60)",
    dark_accent="#2694bc",
    dark_signal="#f59e0b",
    light_bg="#f6f5f1",
    light_scrim="rgba(246, 245, 241, 0.74)",
    light_accent="#0b4f6c",
    light_signal="#b45309",
    cta_bg="#f59e0b",
    cta_ink="#0b0f17",
)

def _write_openittenders_copy(item: CandidateItem, visual_bundle: dict[str, Any]) -> dict[str, Any]:
    from projects.openittenders.writer import write_openittenders_copy

    return write_openittenders_copy(
        item,
        visual_bundle,
        mgr_rules=PROFILE.mgr_rules,
        domain_pronunciations=PROFILE.domain_pronunciations,
    )


PROFILE = ProjectProfile(
    project_id="openittenders",
    brand_name="Open IT Tenders",
    spoken_domain="Open I T Tenders dot com",
    site_origin=SITE_ORIGIN,
    slack_channel="openittenders",  # resolved live from Softr HQ -> projects (`slack_channel_id`)
    enabled=True,
    active_platforms=("youtube", "instagram", "facebook", "x", "linkedin"),
    supported_content_types=("tenders", "roundup"),
    domain_pronunciations={
        "openittenders.com": "Open I T Tenders dot com",
        "Open IT Tenders": "Open I T Tenders",
    },
    cta_hint_tokens=("three-day free trial", "open i t tenders dot com"),
    visuals=OIT_VISUALS,
    web_flow=WebFlowConfig(
        hero_selector="main h1",
        invalid_h1_substrings=("open public it tenders, curated daily", "page not found"),
        cta_selector="#inlineTrialSubmit, a.btn-primary",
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
            "- 4-scene single tender (with or without disclosed budget) and 3-contract market roundup across UK, US, CA, IE, AU, and EU.\n"
            "- CURRENCY REPRESENTATION EQUIVALENCE: On screen cards and written captions use currency codes and digits (e.g. 'GBP 61,818', 'USD 450,000', 'EUR 300,000', 'CAD 250,000', 'AUD 500,000'), while the spoken Voiceover Script spells the exact same number out in English words ('sixty-one thousand eight hundred and eighteen pounds', 'four hundred and fifty thousand U S dollars', 'three hundred thousand euros'). These representations are 100% equivalent — NEVER penalize or reject for screen currency ticker vs spoken currency words when the numeric amount matches!\n"
            "- Note: Writing bare brand domain 'openittenders.com (link in bio)' on the final line of Unified Caption is REQUIRED and must NEVER be treated as a leaked URL (only full 'http://' or 'https://' links are forbidden in Unified Caption).\n"
            "STRICT REJECTION DEFECTS (score 1-3, decision='REJECTED' ONLY if present):\n"
            "1. Non-English tender words (German, French, Dutch, Welsh, etc.).\n"
            "2. Mid-word truncation, unclosed parenthesis, or cut-off sentence.\n"
            "3. Raw procurement reference codes, underscores, or unexpanded currency tickers ('GBP') left inside the spoken Voiceover Script.\n"
            "4. Tech-stack/backend OpSec disclosure, outbound buyer portal URL leaked, or prescriptive Go/No-Go verdict.\n"
            "5. Missing 3-day free trial CTA, or full 'https://' link placed inside Unified Caption.\n"
            "If none of these 5 defects exist, APPROVE with score 4 or 5."
        ),
    ),
    fetch_candidates=fetch_openittenders_candidates,
    build_bundle=build_openittenders_bundle,
    write_copy=_write_openittenders_copy,
)
