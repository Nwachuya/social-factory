"""PragueKey (`https://praguekey.com`) — Full 5-Content-Type, >=90s Editorial Social Profile.

Covers all 5 PragueKey content types, each producing full-depth 95-120s (`230-270` words) 9:16 reels:
  1. `flats`         -> Zero-commission Prague flats (`editorial_broll_4scene` single + `editorial_broll_roundup` 4-flat board)
  2. `jobs`          -> English-speaking Prague jobs (`editorial_broll_4scene` single + `editorial_broll_roundup` 4-employer board)
  3. `lunch`         -> Today's daily Czech lunch specials in English (`editorial_broll_roundup`, 4 districts, soup + 2 mains, `immediate`)
  4. `events`        -> Upcoming English-friendly Prague events (`editorial_broll_roundup`, 4 events with full venue & visitor details, `immediate`)
  5. `tools`         -> Free statutory Czech calculators (`interactive_tool_demo` with in-DOM dropdowns & live inputs, `evergreen`)

Dedicated Slack Channel: `#praguekey` (resolved live from Softr `HQ -> projects`).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

PRAGUE = ZoneInfo("Europe/Prague")

from core.http_client import fetch_json_resilient
from core.mgr_gate import load_banned_tokens
from core.speech import (
    amount_currency_to_words,
    int_to_words,
    iso_date_to_words,
    truncate_word_boundary,
)
from projects.base import (
    BrandVisuals,
    CandidateItem,
    MgrRules,
    ProjectProfile,
    WebFlowConfig,
)

SITE_ORIGIN = "https://praguekey.com"

PK_FORBIDDEN_RE = re.compile(
    r"\b("
    r"bezrealitky|sreality|realingo|ulovdomov|idnes|bazos|expats\.cz|jobs\.cz|startupjobs|"
    r"menicka|goout|kudyznudy|prague\.eu|"
    r"cloudflare|workers\.dev|d1|kv|r2|astro|playwright|telegram\s+bot\s+api"
    r")\b",
    re.IGNORECASE,
)

PRAGUE_PEXELS = (
    "Prague architecture street",
    "European apartment interior daylight",
    "Prague historic city bridge",
    "modern European living room",
)

LAYOUT_SPOKEN = {
    "1+kk": "one-room studio",
    "1+1": "one-room flat with a separate kitchen",
    "2+kk": "two-room flat",
    "2+1": "two-room separate-kitchen flat",
    "3+kk": "three-room flat",
    "3+1": "three-room separate-kitchen flat",
    "4+kk": "four-room flat",
    "4+1": "four-room separate-kitchen flat",
}

INTERACTIVE_TOOLS: tuple[dict[str, Any], ...] = (
    {
        "slug": "tool-move-in-cost",
        "title": "Prague Move-In Cash and Deposit Limit Calculator",
        "url": f"{SITE_ORIGIN}/tools/move-in-cost/",
        "summary": "Calculate your day-one Prague signing cash, statutory three-month deposit ceiling, and zero-commission savings.",
        "voiceover": (
            "You can work out how much money you need to rent a flat in Prague by separating the first month's bills from the deposit.\n\n"
            "On Prague Key dot com, open the free Move-In Cost Calculator and choose your apartment layout, such as a two-room flat.\n\n"
            "Next, type in the monthly base rent at twenty-six thousand five hundred Czech crowns, add building service charges at three thousand eight hundred Czech crowns, "
            "and enter your monthly electricity and gas advance at one thousand five hundred Czech crowns.\n\n"
            "Under deposit, I’m choosing two months of base rent. That’s fifty-three thousand crowns. Add the first month’s rent and both advances and you’ll need eighty-four thousand eight hundred crowns before any agency fee.\n\n"
            "You can also compare a standard Prague agency fee of one month's rent plus twenty-one percent value-added tax against renting directly from an owner with zero commission.\n\n"
            "On a twenty-six thousand five hundred crown flat, skipping that agency commission keeps over thirty-two thousand Czech crowns in your pocket on move-in day, "
            "and you see your full upfront total converted into both Czech crowns and euros so you can prepare your bank transfer limit ahead of signing.\n\n"
            "Visit Prague Key dot com or follow the link in bio to run the numbers on any Prague flat before your viewing, verify your landlord in the Czech Land Registry, and turn on zero-commission flat alerts on Telegram or Web Push."
        ),
        "actions": [
            {"selector": "#layout-select", "value": "2kk", "pause_sec": 3.2},
            {"selector": "#rent-input", "value": "26500", "pause_sec": 3.4},
            {"selector": "#poplatky-input", "value": "3800", "pause_sec": 3.4},
            {"selector": "#energy-input", "value": "1500", "pause_sec": 3.2},
            {"selector": "#deposit-select", "value": "2", "pause_sec": 3.6},
            {"selector": "#agency-select", "value": "vat", "pause_sec": 3.6},
            {"selector": "#lease-select", "value": "najem", "pause_sec": 3.2},
        ],
    },
    {
        "slug": "tool-zivno-vs-employee",
        "title": "Czech Freelance Zivno vs Full-Time Employee Take-Home Calculator",
        "url": f"{SITE_ORIGIN}/tools/zivno-vs-employee/",
        "summary": "Compare net monthly Czech crowns in your pocket on a full-time employee contract versus a Czech Zivno trade license.",
        "voiceover": (
            "You can compare a Prague salary with a freelance rate by calculating what you keep each month. Start with the same amount on both sides so you can see the difference in deductions.\n\n"
            "On Prague Key dot com, open the free Zivno versus Employee Take-Home Calculator and enter a gross monthly figure such as ninety-five thousand Czech crowns.\n\n"
            "For a full-time Czech employment contract, your employer deducts income tax, social security, and public health insurance before your salary arrives, while also covering paid annual vacation days and statutory sick leave.\n\n"
            "Invoicing a customer under a Czech trade licence means you handle your own contributions. Check which expense allowance applies to your work and which tax arrangement you qualify for.\n\n"
            "Compare the two monthly estimates side by side. If you invoice for eleven months at that rate, your annual revenue is one million forty-five thousand crowns. Divide that by twelve to budget for a month without invoices. Allow for expenses you pay yourself, too.\n\n"
            "That side-by-side comparison lets you negotiate a contractor rate that genuinely compensates you for public holidays, vacation days, and self-paid social contributions before you sign an agreement.\n\n"
            "Visit Prague Key dot com or open the link in bio to compare your own Prague salary or contractor offer, and browse English-speaking Prague roles hiring without Czech fluency."
        ),
        "actions": [
            {"selector": "input[type='number']", "value": "95000", "pause_sec": 4.5},
        ],
    },
)


def _http_json(path: str) -> Any:
    return fetch_json_resilient(f"{SITE_ORIGIN}{path}", timeout_sec=25)


def _strip_source_prefix(text: str) -> str:
    s = PK_FORBIDDEN_RE.sub("", text or "")
    s = re.sub(r"\bSt\.\s+", "Saint ", s)
    s = s.replace("&amp;", "and").replace("&", "and").replace("—", ", ")
    return re.sub(r"\s+", " ", s).strip(" -_·")


def _clean_file_slug(prefix: str, raw_slug: str) -> str:
    cleaned = PK_FORBIDDEN_RE.sub("", raw_slug or "")
    cleaned = re.sub(r"[^a-zA-Z0-9-]+", "-", cleaned).strip("-").lower()
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    return f"{prefix}-{cleaned[:52]}" if cleaned else prefix


def _furnishing(flat):
    value = flat.get("furnished")
    if value in ("partly", "partial", "partly furnished"):
        return "partly furnished"
    if value in (True, "yes", "furnished"):
        return "furnished"
    return "unfurnished" if value in (False, "no", "unfurnished") else ""


def _district_num(raw: dict[str, Any], default: int = 1) -> int:
    for key in ("prague_num", "district_id"):
        val = str(raw.get(key) or "")
        m = re.search(r"\d+", val)
        if m:
            return int(m.group(0))
    return default


def _czk_words(amount: Any) -> str:
    try:
        val = float(amount or 0)
        if val <= 0:
            return "zero commission"
        return amount_currency_to_words(val, "CZK")
    except Exception:
        return ""


def _czk_disp(amount: Any) -> str:
    try:
        val = int(round(float(amount or 0)))
        return f"{val:,} CZK"
    except Exception:
        return "0 CZK"


def _spoken_layout(layout: str) -> str:
    raw = (layout or "").strip().lower()
    if raw in LAYOUT_SPOKEN:
        return LAYOUT_SPOKEN[raw]
    return raw.replace("+kk", " plus K K").replace("+", " plus ") or "apartment"


def _speakify_inline_tokens(text: str) -> str:
    """Expand inline 'CZK', 'm²', '+kk', and digits inside prose summaries so TTS never reads raw tickers."""
    s = _strip_source_prefix(text or "")
    s = re.sub(r"(\d),(\d{3})\b", r"\1\2", s)
    s = re.sub(
        r"\b(\d+)\s*CZK\b",
        lambda m: amount_currency_to_words(float(m.group(1)), "CZK"),
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"\b(\d+)\s*(?:m²|m2|sqm)(?=\s+(?:apartment|flat|studio|unit|room)\b)",
        lambda m: f"{int_to_words(int(m.group(1)))}-square-meter",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(
        r"\b(\d+)\s*(?:m²|m2|sqm)\b",
        lambda m: f"{int_to_words(int(m.group(1)))} square meters",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"\bwith a layout of (\d\+kk|\d\+1)\b", lambda m: f"configured as a {_spoken_layout(m.group(1))}", s, flags=re.IGNORECASE)
    for k, v in LAYOUT_SPOKEN.items():
        s = re.sub(rf"\b{re.escape(k)}\b", v, s, flags=re.IGNORECASE)
    _ord_sfx = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", 6: "sixth", 7: "seventh", 8: "eighth"}
    s = re.sub(
        r"\b(\d+)(?:st|nd|rd|th)\b",
        lambda m: _ord_sfx.get(int(m.group(1)), f"{int_to_words(int(m.group(1)))}th"),
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"\b(\d{1,4})\b", lambda m: int_to_words(int(m.group(1))), s)
    # Strip banned words or personification verbs if present in raw external descriptions
    s = re.sub(r"\bsits\s+on\b", "is located on", s, flags=re.IGNORECASE)
    s = re.sub(r"\boffers\b", "provides", s, flags=re.IGNORECASE)
    s = re.sub(r"\bfeatures\b", "has", s, flags=re.IGNORECASE)
    b_words, b_phrases = load_banned_tokens()
    for ph in b_phrases:
        if len(ph) >= 4:
            s = re.sub(rf"\b{re.escape(ph)}\b", "", s, flags=re.IGNORECASE)
    for bw in b_words:
        if len(bw) >= 3 and bw.lower() != "key":
            s = re.sub(rf"\b{re.escape(bw)}\b", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+([,.;?!])", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def _clean_en_sentence(text: str, max_chars: int = 220) -> str:
    cleaned = _strip_source_prefix(re.sub(r"\s+", " ", (text or "").replace("—", ", ").strip()))
    if not cleaned:
        return ""
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip() and s.strip()[-1] in ".!?"]
    if not sents:
        return truncate_word_boundary(cleaned, max_chars) + "."
    chosen: list[str] = []
    total = 0
    for s in sents:
        if "..." in s or "…" in s:
            continue
        if not chosen and len(s) <= 260:
            chosen.append(s)
            total += len(s)
        elif total + len(s) + 1 <= max_chars:
            chosen.append(s)
            total += len(s) + 1
        else:
            break
    return " ".join(chosen)


_EN_EVENT_KEYWORDS_RE = re.compile(
    r"\b(market|mass|carols|concert|tour|night|festival|exhibition|show|comedy|english|expat|theatre|theater|museum|jazz|live|party|workshop|display|square|church|cathedral|castle|walk|food|wine|beer|film|cinema|christmas|nativity|midnight|liturgy|opera|ballet|orchestra|meetup|quiz)\b",
    re.IGNORECASE,
)


def _is_english_event_title(title: str) -> bool:
    t = (title or "").strip()
    if not t or "„" in t or "“" in t or re.search(r"\b\d+\.\s*stolet", t, re.IGNORECASE):
        return False
    if t.isascii():
        return True
    return bool(_EN_EVENT_KEYWORDS_RE.search(t))


def _spoken_work_mode(work_mode: str) -> str:
    wm = (work_mode or "").strip()
    low = wm.lower()
    if low == "remote cz":
        return "remotely across Czechia"
    if low == "hybrid cz":
        return "on a hybrid schedule in Prague"
    if low in ("on-site", "onsite", "prague"):
        return "on-site in Prague"
    return f"in {wm}" if wm else "in Prague"


def _clean_spoken_dish(raw_dish: str) -> str:
    """Strip menu prefixes, raw weights/quantities ('1x', '150g'), and parenthetical ingredient dumps."""
    s = _strip_source_prefix(raw_dish or "")
    s = re.sub(r"^(?:combo\s+menu|menu\s+with\s+dessert|daily\s+menu|lunch\s+menu|menu)\s*:\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s*\([^)]*\)", "", s)
    courses = [
        c.strip(" ,;:-")
        for c in re.split(r"(?:,\s*)?(?:\b\d+\s*x\b|\b\d+\s*(?:g|kg|ml)\b)", s, flags=re.IGNORECASE)
        if c.strip(" ,;:-")
    ]
    if len(courses) >= 2:
        non_soup = [
            c for c in courses
            if not any(k in c.lower() for k in ("broth", "soup", "polévka", "dessert of the day", "dezert"))
        ]
        if non_soup:
            s = non_soup[0]
    s = re.sub(r"\b\d+\s*x\b", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\b\d+\s*(?:g|kg|ml|l|ks|pcs)\b", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\bfrom the grill\b", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+,", ",", s)
    s = re.sub(r",\s*,+", ", ", s)
    s = re.sub(r"\s+", " ", s).strip(" ,;:-")
    parts = [p.strip() for p in s.split(",") if len(p.strip()) >= 3]
    if len(parts) == 2 and len(parts[1]) <= 20 and not parts[1].lower().startswith(("with ", "and ")):
        s = f"{parts[0]} and {parts[1]}"
    out = truncate_word_boundary(s, 105) or "a daily Czech lunch dish"
    if out and not out.startswith(("PUB", "Czech", "French", "South", "Italian", "Thai", "English")):
        out = out[0].lower() + out[1:]
    return out


def _choose_auto_content_type(now: datetime, posted_keys: set[str]) -> list[str]:
    today_key = f"lunch-roundup-{now.strftime('%Y-%m-%d')}"
    if now.weekday() < 5 and 8 <= now.hour <= 10 and today_key not in posted_keys:
        return ["lunch", "flats", "jobs", "events", "tools"]
    cycle = ["flats", "jobs", "events", "flats_roundup", "tools", "jobs_roundup"]
    slot = (now.hour * 4 + now.minute // 15) % len(cycle)
    return cycle[slot:] + cycle[:slot]


def fetch_praguekey_candidates(posted_keys: set[str], content_type: str = "auto", *, review: bool = False) -> list[CandidateItem]:
    """Build prioritized PragueKey CandidateItems across all 5 content types."""
    now = datetime.now(timezone.utc)
    req_type = (content_type or "auto").strip().lower()
    if req_type == "auto":
        plan_order = _choose_auto_content_type(now, posted_keys)
    elif req_type == "flats":
        plan_order = ["flats", "flats_roundup"]
    elif req_type == "jobs":
        plan_order = ["jobs", "jobs_roundup"]
    else:
        plan_order = [req_type]

    out: list[CandidateItem] = []

    for slot_kind in plan_order:
        try:
            if slot_kind == "lunch":
                ldata = _http_json("/api/lunch-today")
                today = now.astimezone(PRAGUE).date().isoformat()
                if not ldata.get("menu_date") or (not review and (not ldata.get("is_today_board") or ldata.get("menu_date") != today)):
                    continue
                menu_date = str(ldata.get("menu_date") or now.strftime("%Y-%m-%d"))
                rkey = f"lunch-roundup-{menu_date}"
                if rkey in posted_keys:
                    continue
                items = [x for x in (ldata.get("items") or []) if x.get("mains_json") and x.get("menu_date") == menu_date]
                picked: list[dict[str, Any]] = []
                seen_d: set[int] = set()
                seen_places = set()
                for it in items:
                    try:
                        mains = json.loads(it["mains_json"]) if isinstance(it["mains_json"], str) else it["mains_json"]
                    except Exception:
                        mains = []
                    en_mains = [m for m in (mains or []) if m.get("name_en") and m.get("price_czk")]
                    if len(en_mains) < 2 or not it.get("venue_name") or it.get("place_id") in seen_places:
                        continue
                    d_id = int(it.get("district_id") or 0)
                    if d_id in seen_d or not d_id or not it.get("serving_hours"):
                        continue
                    seen_places.add(it["place_id"])
                    seen_d.add(d_id)
                    picked.append({**it, "_parsed_mains": en_mains})
                    if len(picked) == 4:
                        ends = [re.search(r"(\d{1,2}:\d\d)\s*$", p["serving_hours"]) for p in picked]
                        if all(ends):
                            cutoff = min(datetime.strptime(f"{menu_date} {m[1]}", "%Y-%m-%d %H:%M").replace(tzinfo=PRAGUE) for m in ends)
                            if review or cutoff > now + timedelta(minutes=20):
                                out.append(CandidateItem(
                                    item_key=rkey, slug=rkey if not out else rkey+"-alt",
                                    title=f"Today's English Lunch Menus in Prague ({menu_date})",
                                    url=f"{SITE_ORIGIN}/lunch/", content_type="lunch",
                                    video_format="editorial_broll_roundup", kind="roundup",
                                    delivery_urgency="review_only" if review else "immediate", valid_until=cutoff.astimezone(timezone.utc).isoformat(),
                                    meta={"menu_date": menu_date, "places": picked}))
                        picked, seen_d = [], set()
                        if len(out) == 2:
                            break

            elif slot_kind in ("flats", "flats_roundup"):
                fdata = _http_json("/api/flats-active")
                flats = [
                    f for f in (fdata.get("items") or fdata.get("flats") or [])
                    if f.get("slug") and f.get("commission_czk") in (0, "0") and int(f.get("rent_czk") or 0) > 0
                    and int(f.get("deposit_czk") or 0) > 0 and f.get("layout") and not f.get("furniture_buyout_czk")
                    and not (int(f.get("upfront_total_czk") or 0) and int(f["upfront_total_czk"]) !=
                             sum(int(f.get(k) or 0) for k in ("rent_czk","deposit_czk","utilities_czk","energy_separate_czk")))
                ]
                unposted = [f for f in flats if f"flat:{f['slug']}" not in posted_keys]
                if slot_kind == "flats":
                    for fl in unposted[:50]:
                        out.append(
                            CandidateItem(
                                item_key=f"flat:{fl['slug']}",
                                slug=_clean_file_slug("flat", str(fl["slug"])),
                                title=str(fl.get("title_en") or f"Zero-Commission {fl.get('layout') or ''} Flat in Prague {fl.get('prague_num') or ''}").strip(),
                                url=f"{SITE_ORIGIN}/flats/{fl['slug']}/",
                                content_type="flats",
                                video_format="editorial_broll_4scene",
                                kind="single",
                                delivery_urgency="scheduled_queue",
                                valid_until=(now + timedelta(days=14)).strftime("%Y-%m-%dT23:59:00Z"),
                                meta=fl,
                            )
                        )
                else:
                    rkey = f"flats-roundup-{now.strftime('%Y-%m-%d')}-{now.hour // 6}"
                    if rkey not in posted_keys and len(unposted) >= 4:
                        sorted_fl = sorted(
                            unposted,
                            key=lambda x: int(x.get("rent_czk") or 999999) + int(x.get("utilities_czk") or 0) + int(x.get("energy_separate_czk") or 0),
                        )
                        slices = [sorted_fl[:4]] + ([sorted_fl[4:8]] if len(sorted_fl) >= 8 else ([sorted_fl[1:5]] if len(sorted_fl) >= 5 else []))
                        for s_idx, top4 in enumerate(slices):
                            sfx = "" if s_idx == 0 else "-alt"
                            out.append(
                                CandidateItem(
                                    item_key=rkey,
                                    slug=f"{rkey}{sfx}",
                                    title="Direct-Owner Prague Flats With Zero Commission",
                                    url=f"{SITE_ORIGIN}/flats/",
                                    content_type="flats",
                                    video_format="editorial_broll_roundup",
                                    kind="roundup",
                                    delivery_urgency="scheduled_queue",
                                    valid_until=(now + timedelta(days=10)).strftime("%Y-%m-%dT23:59:00Z"),
                                    meta={"flats": top4},
                                )
                            )

            elif slot_kind in ("jobs", "jobs_roundup"):
                jdata = _http_json("/api/jobs-active")
                jobs = [
                    j for j in (jdata.get("items") or jdata.get("jobs") or [])
                    if j.get("slug") and str(j.get("czech_level")).lower() == "none" and j.get("company_name")
                    and j.get("title") and j.get("apply_url") and j.get("czech_level") is not None
                ]
                unposted_j = [j for j in jobs if f"job:{j['slug']}" not in posted_keys]
                if slot_kind == "jobs":
                    for jb in unposted_j[:50]:
                        out.append(
                            CandidateItem(
                                item_key=f"job:{jb['slug']}",
                                slug=_clean_file_slug("job", str(jb["slug"])),
                                title=str(jb.get("title") or "English Role in Prague").strip(),
                                url=f"{SITE_ORIGIN}/jobs/{jb['slug']}/",
                                content_type="jobs",
                                video_format="editorial_broll_4scene",
                                kind="single",
                                delivery_urgency="scheduled_queue",
                                valid_until=(now + timedelta(days=21)).strftime("%Y-%m-%dT23:59:00Z"),
                                meta=jb,
                            )
                        )
                else:
                    rkey = f"jobs-roundup-{now.strftime('%Y-%m-%d')}"
                    distinct_jobs: list[dict[str, Any]] = []
                    seen_companies: set[str] = set()
                    for jb in unposted_j:
                        co_key = str(jb.get("company_name") or "").strip().lower()
                        if co_key and co_key in seen_companies:
                            continue
                        if co_key:
                            seen_companies.add(co_key)
                        distinct_jobs.append(jb)
                        if len(distinct_jobs) == 8:
                            break
                    for start in (0, 4):
                        group = distinct_jobs[start:start+4]
                        if rkey in posted_keys or len(group) < 4:
                            continue
                        out.append(
                            CandidateItem(
                                item_key=rkey,
                                slug=rkey if not start else rkey+"-alt",
                                title="Prague Employers Hiring in English",
                                url=f"{SITE_ORIGIN}/jobs/",
                                content_type="jobs",
                                video_format="editorial_broll_roundup",
                                kind="roundup",
                                delivery_urgency="scheduled_queue",
                                valid_until=(now + timedelta(days=14)).strftime("%Y-%m-%dT23:59:00Z"),
                                meta={"jobs": group},
                            )
                        )

            elif slot_kind == "events":
                edata = _http_json("/api/events-upcoming")
                def end_time(event):
                    value = datetime.fromisoformat(event.get("ends_at") or event["starts_at"])
                    return (value if value.tzinfo else value.replace(tzinfo=PRAGUE)).astimezone(timezone.utc)
                raw_evts = [
                    e for e in (edata.get("items") or edata.get("events") or [])
                    if e.get("slug") and e.get("starts_at") and end_time(e) > now + timedelta(minutes=20)
                    and e.get("language_tag") in ("English","EN Subtitles","No Language Barrier") and e.get("price_czk") is not None
                ]
                en_evts = [e for e in raw_evts if _is_english_event_title(str(e.get("title") or ""))]
                evts = en_evts
                rkey = f"events-roundup-{now.strftime('%Y-%m-%d')}"
                if rkey not in posted_keys and len(evts) >= 3:
                    ev_slices = [evts[:4]] + ([evts[4:8]] if len(evts) >= 8 else ([evts[1:5]] if len(evts) >= 5 else []))
                    for s_idx, top4_e in enumerate(ev_slices):
                        sfx = "" if s_idx == 0 else "-alt"
                        earliest_end = min(map(end_time, top4_e))
                        out.append(
                            CandidateItem(
                                item_key=rkey,
                                slug=f"{rkey}{sfx}",
                                title="Upcoming English-Friendly Events in Prague",
                                url=f"{SITE_ORIGIN}/events/",
                                content_type="events",
                                video_format="editorial_broll_roundup",
                                kind="roundup",
                                delivery_urgency="immediate",
                                valid_until=earliest_end.isoformat(),
                                meta={"events": top4_e},
                            )
                        )

            elif slot_kind == "tools":
                for tool in INTERACTIVE_TOOLS:
                    tkey = f"tool:{tool['slug']}"
                    if tkey not in posted_keys:
                        out.append(
                            CandidateItem(
                                item_key=tkey,
                                slug=tool["slug"],
                                title=tool["title"],
                                url=tool["url"],
                                content_type="tools",
                                video_format="interactive_tool_demo",
                                kind="tool_demo",
                                delivery_urgency="evergreen",
                                valid_until="",
                                summary=tool["summary"],
                                meta=tool,
                            )
                        )
        except Exception:
            if req_type != "auto":
                raise
            continue

    return out


def _build_pk_captions(
    *,
    headline: str,
    line2: str,
    line3_short: str,
    url: str,
    linkedin_body: str,
    telegram_body: str,
) -> tuple[str, dict[str, str]]:
    l1 = truncate_word_boundary(_strip_source_prefix(headline), 86)
    l2 = truncate_word_boundary(_strip_source_prefix(line2), 126)
    l3 = truncate_word_boundary(_strip_source_prefix(line3_short), 64)
    unified = f"{l1}\n{l2}\n{l3}"
    x_cap = f"{truncate_word_boundary(f'{l1} · {l2}', 215)}\n{url}"
    return unified, {
        "telegram": f"{telegram_body.strip()}\n{url}",
        "instagram": unified,
        "facebook": unified,
        "x": x_cap,
        "linkedin": f"{linkedin_body.strip()}\n\n{url}",
    }


def build_praguekey_bundle(item: CandidateItem) -> dict[str, Any]:
    """Build >=90s (`235-270` spoken words) stage_spec + voiceover + 5-platform captions for any PragueKey content type."""
    ctype = item.content_type

    # 1. Single Zero-Commission Flat (`editorial_broll_4scene`, >=95s)
    if ctype == "flats" and item.video_format == "editorial_broll_4scene":
        fl = item.meta
        rent = int(fl.get("rent_czk") or 0)
        util = int(fl.get("utilities_czk") or 0) + int(fl.get("energy_separate_czk") or 0)
        dep = int(fl.get("deposit_czk") or rent)
        all_in = rent + util
        upfront = all_in + dep
        agency_saved = int(round(rent * 1.21))
        p_num = _district_num(fl, 2)
        d_name = f"Prague {p_num}"
        where_phrase = f"in Prague {int_to_words(p_num)}"
        layout = str(fl.get("layout") or "2+kk").strip()
        sqm = int(fl.get("sqm") or 0)
        title_clean = _strip_source_prefix(str(fl.get("title_en") or f"Direct {layout} Flat in Prague {p_num}"))
        furn_word = _furnishing(fl)
        price_basis_label = "Listed costs" if util else "Base rent"
        size = f"You have {int_to_words(sqm)} square meters of floor space. " if sqm else ""
        charges = (f"Allow another {_czk_words(util)} a month for the listed charges. "
                   f"That brings the monthly figure to {_czk_words(all_in)}." if util else
                   "Ask the owner for a breakdown of utilities. You’ll need those figures to work out your full monthly budget.")
        s1 = (
            f"You can rent this {_spoken_layout(layout)} {where_phrase} directly from the owner with zero commission. "
            f"{size}Base rent is {_czk_words(rent)} a month. {charges}"
        )
        s2 = (
            f"The owner asks for a refundable deposit of {_czk_words(dep)}. "
            f"Add that to the first month’s listed costs and you get {_czk_words(upfront)}. "
            "Keep any separate electricity bills outside that calculation until you know the monthly advance. "
            "If you’re comparing this flat with one at the same rent through an agency, check the fee in writing. "
            f"At one month’s rent plus twenty-one percent tax, you’d pay about {_czk_words(agency_saved)} extra."
        )
        furniture = f"The owner describes the apartment as {furn_word}. " if furn_word else ""
        s3 = (
            f"{furniture}At the viewing, ask which appliances you can keep and which ones belong to the current tenant. "
            "Check the address and unit number against the lease. You can look up the registered owner in the Czech Land Registry. "
            "Ask for the exact deposit return timeline and how final utility bills are settled. "
            "On move-in day, photograph the meter readings and record any damage with the owner. Keep a signed copy of that record."
        )
        s4 = (
            "Use the link in bio to open Prague Key dot com. You can read the rental details in English and copy a Czech message to request a viewing. "
            "Add your preferred viewing time and the date you want to move in. You can also set flat alerts for your district and budget."
        )

        segments = [("hook", s1), ("breakdown", s2), ("signals", s3), ("cta", s4)]
        util_disp = f"Listed charges {_czk_disp(util)}" if util > 0 else "Confirm utilities"
        unified, caps = _build_pk_captions(
            headline=f"{_czk_disp(all_in)}/mo {price_basis_label} · Zero Commission {layout} in Prague {p_num}",
            line2=f"{d_name}{f' · {sqm} sqm' if sqm else ''} · Rent {_czk_disp(rent)} · {util_disp} · Deposit {_czk_disp(dep)}",
            line3_short="English breakdown and Czech owner reply at praguekey.com",
            url=item.url,
            telegram_body=(
                f"Direct-owner {layout} in Prague {p_num} ({d_name}): {_czk_disp(all_in)}/mo ({price_basis_label.lower()}) with zero commission.\n"
                f"Rent {_czk_disp(rent)} · {util_disp} · Deposit {_czk_disp(dep)}."
            ),
            linkedin_body=(
                f"Zero-commission {layout} flat in Prague {p_num} ({d_name}): {_czk_disp(all_in)}/mo ({price_basis_label.lower()}, "
                f"rent {_czk_disp(rent)}, {util_disp.lower()}, deposit {_czk_disp(dep)}). "
                "English lease checks and a polite Czech viewing message are ready on PragueKey."
            ),
        )

        stage_spec = {
            "top_tag": f"PRAGUE {p_num} · ZERO COMMISSION",
            "pexels_queries": PRAGUE_PEXELS,
            "hero_image_url": str(fl.get("lead_image_url") or "").replace("&amp;", "&"),
            "hero_stat_label": f"{price_basis_label.upper()} MONTHLY (ZERO COMMISSION)",
            "hero_stat": f"{_czk_disp(all_in)}/mo",
            "hero_kicker": f"PRAGUE {p_num} · {layout.upper()}{f' · {sqm} SQM' if sqm else ''}",
            "hero_title": truncate_word_boundary(title_clean, 72),
            "hero_sub": "Rent directly from the owner",
            "breakdown_kicker": "SIGNING & MONTHLY MATH",
            "breakdown_heading": "Every Crown Itemized Upfront",
            "breakdown_summary": _clean_en_sentence(str(fl.get("summary_en") or ""), 135),
            "breakdown_items": [
                f"Monthly base rent: {_czk_disp(rent)}",
                util_disp,
                f"Refundable deposit: {_czk_disp(dep)}",
                "Agency commission: Zero Commission (direct owner)",
            ],
            "signals_kicker": "LEASE & APARTMENT FACTS",
            "signals_heading": "Verified English Summary",
            "signal_tags": [
                f"Prague {p_num}",
                layout.upper(),
                *([f"{sqm} sqm"] if sqm else []),
                "Zero Commission",
                "Czech Reply Ready",
            ],
            "signal_highlight_label": "FIRST MONTH’S LISTED COSTS + DEPOSIT",
            "signal_highlight_value": _czk_disp(upfront),
            "signal_notes": [
                "Polite Czech viewing message ready to copy for the owner.",
                "Verify registered owner free in the Czech Land Registry before paying.",
            ],
            "cta_kicker": "PRAGUE ZERO-COMMISSION FLATS",
            "cta_heading": "Message direct Prague owners first",
            "cta_sub": "Get zero-commission flat alerts in English via Telegram or Web Push on PragueKey.",
            "cta_button": "Open flat on PragueKey",
            "cta_foot": "Check the link in bio or visit praguekey.com",
            "segments": segments,
        }
        return {
            "project": "praguekey",
            "content_type": "flats",
            "video_format": "editorial_broll_4scene",
            "kind": "single",
            "delivery_urgency": item.delivery_urgency,
            "valid_until": item.valid_until,
            "slug": item.slug,
            "title": title_clean,
            "url": item.url,
            "voiceover_script": "\n\n".join(s for _, s in segments),
            "caption": unified,
            "captions": caps,
            "stage_spec": stage_spec,
        }

    # 2. Single English Job (`editorial_broll_4scene`, >=95s)
    if ctype == "jobs" and item.video_format == "editorial_broll_4scene":
        jb = item.meta
        company = _strip_source_prefix(str(jb.get("company_name") or "Prague Employer").strip())
        role = _strip_source_prefix(str(jb.get("title") or "English Role").strip())
        role_spoken = role.split(",")[0].strip() or role
        p_num = _district_num(jb, 1)
        s_min = int(jb.get("salary_min_czk") or 0)
        s_max = int(jb.get("salary_max_czk") or 0)
        work_mode = str(jb.get("work_mode") or "Prague").strip()
        raw_contract = str(jb.get("contract_type") or "Full-time").strip()
        contract = re.sub(r"\bHPP(?:\s+employee)?\b", "full-time employee", raw_contract, flags=re.IGNORECASE).strip()
        has_sal = s_max > 0 or s_min > 0
        if s_min > 0 and s_max > s_min:
            sal_disp = f"{_czk_disp(s_min)} - {_czk_disp(s_max)}/mo"
            sal_spoken = f"The employer lists monthly pay between {int_to_words(s_min)} and {_czk_words(s_max)}."
        elif has_sal:
            sal_disp = f"{_czk_disp(s_max or s_min)}/mo"
            sal_spoken = f"Monthly pay is {'up to' if s_max else 'at least'} {_czk_words(s_max or s_min)}."
        else:
            sal_disp = "English Workplace"
            sal_spoken = "Ask the recruiter for the monthly salary range during your application."

        mode = work_mode.casefold()
        if "remote" in mode:
            setup = "Ask whether you need to live in Czechia throughout your contract and how you’ll collect your equipment."
        elif "hybrid" in mode:
            setup = "Ask which days you’ll spend on site and whether you can choose those days yourself."
        else:
            setup = "Confirm the exact work address and your usual start time so you can plan your commute."
        s1 = (
            f"{re.sub(r'(?i) s[.]r[.]o[.]?$', '', company)} is hiring for the {role_spoken} position. You can apply in English. "
            f"{sal_spoken}"
        )
        s2 = (
            f"You’d work {_spoken_work_mode(work_mode)} under a {contract} agreement. "
            f"You’ll find this opening under Prague {int_to_words(p_num)} on the jobs page. {setup} "
            "You don’t need to speak Czech for this position. "
            "During pay discussions, ask which portion you earn each month and how much depends on a bonus. "
            "You can estimate your take-home pay on Prague Key dot com. Enter your gross monthly salary and compare what you keep after tax and insurance."
        )
        visa_raw = str(jb.get("visa_sponsorship") or "").lower()
        if visa_raw == "employee_or_blue_card":
            visa_line = (
                "If you need a Czech Employee Card or an E U Blue Card, ask which documents the employer will prepare and your earliest start date."
            )
        else:
            visa_line = (
                "If you need a work permit, ask the recruiter about sponsorship and confirm your earliest possible start date before you make plans to move."
            )
        role_sum = _speakify_inline_tokens(_clean_en_sentence(str(jb.get("summary_en") or ""), 220))
        s3 = (
            f"{role_sum} {visa_line} "
            "For your application, choose an example from a previous job that matches one of those responsibilities. Explain what you personally did and how you measured your results. "
            "Include a short example you can discuss in the interview without sharing confidential documents."
        ).strip()
        s4 = (
            "Follow the link in bio to Prague Key dot com and open the employer’s application page. Check the documents you need to send with your resume. "
            "You can also set up English job alerts by category on Telegram or Web Push."
        )

        segments = [("hook", s1), ("breakdown", s2), ("signals", s3), ("cta", s4)]
        unified, caps = _build_pk_captions(
            headline=f"{role} at {company}",
            line2=f"{sal_disp + ' · ' if has_sal else ''}No Czech required · {work_mode}",
            line3_short="Direct English job link at praguekey.com (link in bio)",
            url=item.url,
            telegram_body=f"Hiring in English: {role} at {company} · {sal_disp} · {work_mode}.",
            linkedin_body=f"You can apply in English for the {role} position at {company} ({work_mode}{f', {sal_disp}' if has_sal else ''}).",
        )
        stage_spec = {
            "top_tag": "ENGLISH JOB · PRAGUE",
            "pexels_queries": ("modern tech office Europe", "software office collaboration", "Prague city architecture"),
            "hero_stat_label": "MONTHLY COMPENSATION" if has_sal else "LANGUAGE REQUIREMENT",
            "hero_stat": (f"Up to {_czk_disp(s_max)}" if s_max else f"From {_czk_disp(s_min)}") if has_sal else "No Czech Needed",
            "hero_kicker": f"{company.upper()} · {work_mode.upper()}",
            "hero_title": truncate_word_boundary(role, 70),
            "hero_sub": f"{work_mode} · {contract.title()}",
            "breakdown_kicker": "ROLE & PAY SNAPSHOT",
            "breakdown_heading": f"Working at {truncate_word_boundary(company, 32)}",
            "breakdown_summary": _clean_en_sentence(str(jb.get("summary_en") or ""), 140),
            "breakdown_items": [
                f"Employer: {company}",
                f"Work setup: {work_mode} ({contract})",
                "Czech requirement: None (English workplace)",
                *([f"Gross monthly band: {sal_disp}"] if has_sal else []),
            ],
            "signals_kicker": "CONTRACT & VISA DETAILS",
            "signals_heading": "Before You Apply",
            "signal_tags": ["English Workplace", f"Listed under Prague {p_num}", work_mode, truncate_word_boundary(contract.title(), 24)],
            "signal_highlight_label": "DIRECT APPLICATION",
            "signal_highlight_value": "Direct Employer Link",
            "signal_notes": [
                "Ask about Employee Card or EU Blue Card documents." if visa_raw == "employee_or_blue_card" else "Ask about work permit requirements.",
                "Check net take-home pay in PragueKey's free Zivno vs Employee Calculator.",
            ],
            "cta_kicker": "PRAGUE ENGLISH JOBS",
            "cta_heading": "Apply directly in English",
            "cta_sub": "Browse verified English-speaking Prague roles and set job alerts on PragueKey.",
            "cta_button": "Open job on PragueKey",
            "cta_foot": "Check the link in bio or visit praguekey.com",
            "segments": segments,
        }
        return {
            "project": "praguekey",
            "content_type": "jobs",
            "video_format": "editorial_broll_4scene",
            "kind": "single",
            "delivery_urgency": item.delivery_urgency,
            "valid_until": item.valid_until,
            "slug": item.slug,
            "title": f"{role} at {company}",
            "url": item.url,
            "voiceover_script": "\n\n".join(s for _, s in segments),
            "caption": unified,
            "captions": caps,
            "stage_spec": stage_spec,
        }

    # 3. Interactive Statutory Calculator Demo (`interactive_tool_demo`, >=95s)
    if ctype == "tools" and item.video_format == "interactive_tool_demo":
        tl = item.meta
        unified, caps = _build_pk_captions(
            headline=item.title,
            line2="Free English Prague calculator with Czech Civil Code limits",
            line3_short="Run your own numbers free at praguekey.com (link in bio)",
            url=item.url,
            telegram_body=f"Free Prague expat calculator: {item.title}: {item.summary}",
            linkedin_body=f"{item.title}: {item.summary}",
        )
        return {
            "project": "praguekey",
            "content_type": "tools",
            "video_format": "interactive_tool_demo",
            "kind": "tool_demo",
            "delivery_urgency": item.delivery_urgency,
            "valid_until": "",
            "slug": item.slug,
            "title": item.title,
            "url": item.url,
            "voiceover_script": str(tl["voiceover"]),
            "caption": unified,
            "captions": caps,
            "demo_actions": list(tl.get("actions") or []),
        }

    # 4. Full-Depth Multi-Card Editorial Boards (`lunch`, `events`, `jobs_roundup`, `flats_roundup` — >=95s)
    cards: list[dict[str, Any]] = []
    segments: list[tuple[str, str]] = []

    if ctype == "lunch":
        places = item.meta["places"][:4]
        menu_date = item.meta["menu_date"]
        count_word = int_to_words(len(places))
        segments.append(
            (
                "cover",
                f"Here are today's lunch menus from {count_word} Prague districts. I’ll give you the prices in Czech crowns so you can decide whether to add soup to your order.",
            )
        )
        for idx, pl in enumerate(places, 1):
            mains = pl["_parsed_mains"]
            dish1 = _clean_spoken_dish(str(mains[0].get("name_en") or "daily Czech lunch special"))
            price1 = int(mains[0]["price_czk"])
            v_name = _strip_source_prefix(str(pl.get("venue_name") or pl.get("place_name") or f"Prague {pl.get('district_id', 1)} Kitchen").strip())
            d_id = int(pl.get("district_id") or 1)
            soup_en = _clean_spoken_dish(str(pl.get("soup_en") or "")) if pl.get("soup_en") else ""
            soup_czk = int(pl.get("soup_czk") or 0)
            hours_raw = str(pl.get("serving_hours") or "").strip()

            location = f"{v_name} in Prague {int_to_words(d_id)}"
            if soup_en and soup_czk > 0:
                soup_part = (
                    f"At {location}, you can start with {soup_en} for {_czk_words(soup_czk)}.",
                    f"Over at {location}, the chefs serve {soup_en} for {_czk_words(soup_czk)}.",
                    f"If you’re near {location}, try the {soup_en} for {_czk_words(soup_czk)}.",
                    f"Our last stop is {location}. You’ll pay {_czk_words(soup_czk)} for {soup_en}.",
                )[idx-1]
            elif soup_en:
                soup_part = f"At {location}, you can start your meal with {soup_en}."
            else:
                soup_part = f"At {location}, you can choose between these lunch dishes."

            if len(mains) >= 2:
                dish2 = _clean_spoken_dish(str(mains[1].get("name_en") or ""))
                price2 = int(mains[1]["price_czk"])
                second_part = (
                    f". For {_czk_words(price2)}, you can order {dish2} instead.",
                    f". Your other option is {dish2} for {_czk_words(price2)}.",
                    f". They also serve {dish2} for {_czk_words(price2)}.",
                    f". If you prefer {dish2}, that’s {_czk_words(price2)}.",
                )[idx-1]
            else:
                second_part = ". If you’d like soup with your meal, ask whether you pay for it separately or as part of a set menu."

            segments.append(
                (
                    f"item_{idx}",
                    f"{soup_part} " + (
                        f"For the main course, you can get {dish1} for {_czk_words(price1)}",
                        f"You’ll pay {_czk_words(price1)} for {dish1}",
                        f"The chefs serve {dish1} for {_czk_words(price1)}",
                        f"For {_czk_words(price1)}, you can have {dish1}",
                    )[idx-1] + second_part,
                )
            )
            cards.append(
                {
                    "rank": f"0{idx}",
                    "badge": f"PRAGUE {d_id}",
                    "eyebrow": f"{v_name} · {hours_raw}" if hours_raw else v_name,
                    "title": truncate_word_boundary(dish1[0].upper() + dish1[1:], 76),
                    "teaser_left": truncate_word_boundary(v_name, 18),
                    "teaser_right": _czk_disp(price1),
                    "metrics": [("MAIN COURSE", _czk_disp(price1)), ("DISTRICT", f"Prague {d_id}")],
                    "summary": f"{soup_en.capitalize()} · {_czk_disp(soup_czk)}" if soup_en and soup_czk else soup_en,
                }
            )
        segments.append(
            (
                "cta",
                "Use the link in bio to open Prague Key dot com and choose your district. You can compare the English descriptions with the Czech names on the menu. "
                "At the table, show the server the Czech name of the dish you picked and ask about any ingredients you need to avoid.",
            )
        )
        headline = "Today's English Lunch Menus in Prague"
        top_tag = "TODAY'S LUNCH · PRAGUE"
        cover_sub = f"Daily Czech polední menus translated into plain English ({menu_date})."
        cta_btn = "Open today's lunch board"
        pexels_q = ("restaurant lunch plate", "European cafe lunch", "chef plating lunch", "Prague cafe street")

    elif ctype == "events":
        events = item.meta["events"][:4]
        today_iso = datetime.now(PRAGUE).date().isoformat()
        count_word = int_to_words(len(events))
        segments.append(
            (
                "cover",
                f"Here are {count_word} English-friendly events happening across Prague where you can join without speaking Czech, along with exact venues, ticket costs, and visitor notes.",
            )
        )
        for idx, ev in enumerate(events, 1):
            ev_title = _strip_source_prefix(str(ev.get("title") or "Prague Event").strip())
            venue = _strip_source_prefix(str(ev.get("venue_name") or "Prague Venue").strip())
            p_num = _district_num(ev, 1)
            price_val = int(ev.get("price_czk") or 0)
            price_disp = "Free Entry" if price_val <= 0 else _czk_disp(price_val)
            price_phrase = "entry is free for visitors" if price_val <= 0 else f"tickets cost {_czk_words(price_val)}"
            start_day = str(ev.get("starts_at") or "")[:10]
            end_day = str(ev.get("ends_at") or start_day)[:10]
            if start_day and start_day < today_iso and end_day >= today_iso:
                date_phrase = f"running through {iso_date_to_words(end_day)}"
                date_card = f"Through {end_day}"
            elif start_day:
                date_phrase = f"scheduled for {iso_date_to_words(start_day)}"
                date_card = start_day
            else:
                date_phrase = "open this week"
                date_card = "This week"

            if re.fullmatch(r"(Prague|Praha) \d+", venue, re.I):
                where_spoken = f"in Prague {int_to_words(p_num)}"
                eyebrow_txt = f"Prague {p_num}"
            elif venue.lower() in ev_title.lower():
                where_spoken = f"in Prague {int_to_words(p_num)}"
                eyebrow_txt = f"{venue} · Prague {p_num}"
            else:
                where_spoken = f"at {venue} in Prague {int_to_words(p_num)}"
                eyebrow_txt = f"{venue} · Prague {p_num}"

            ev_detail = {
                "EN Subtitles": "You can follow the film with English subtitles.",
                "English": "You can take part in English.",
                "No Language Barrier": "You can attend without speaking Czech.",
            }.get(ev.get("language_tag"), "Check the organizer’s programme for language details.")
            ev_detail += " " + (
                "Check whether you need to book a particular entry slot or can arrive at any hour.",
                "If you’re meeting friends, agree on an entrance and leave time to find it.",
                "Check whether you need to reserve a place even if you plan to pay at the door.",
                "Allow time for the trip home and check the last tram on your route.",
            )[idx - 1]
            ev_title = re.sub(r"\s*\(English Subtitles[^)]*\)", "", ev_title, flags=re.I)
            if venue.lower() not in ev_title.lower() and not re.fullmatch(r"(Prague|Praha) \d+", venue, re.I):
                where_spoken = f"at {venue} in Prague {int_to_words(p_num)}"
            price_phrase = price_phrase[0].upper() + price_phrase[1:]
            segments.append(
                (
                    f"item_{idx}",
                    f"{ev_title} {where_spoken} is {date_phrase}. {price_phrase}. {ev_detail}",
                )
            )
            cards.append(
                {
                    "rank": f"0{idx}",
                    "badge": price_disp.upper(),
                    "eyebrow": eyebrow_txt,
                    "title": truncate_word_boundary(ev_title, 76),
                    "teaser_left": truncate_word_boundary(ev_title, 18),
                    "teaser_right": price_disp,
                    "metrics": [("ENTRY", price_disp), ("DATE", date_card)],
                    "summary": ev_detail,
                }
            )
        segments.append(
            (
                "cta",
                "If you plan to visit more than one venue, compare the addresses and allow time for the trip between them. "
                "Use the link in bio to open Prague Key dot com. Choose your district and check the organizer’s details for the event you want to attend.",
            )
        )
        headline = "Upcoming English-Friendly Events in Prague"
        top_tag = "PRAGUE EVENTS"
        cover_sub = "Markets, concerts, and local gatherings for English speakers in Prague."
        cta_btn = "See Prague events"
        pexels_q = PRAGUE_PEXELS

    elif ctype == "jobs":
        jobs = item.meta["jobs"][:4]
        count_word = int_to_words(len(jobs))
        segments.append(
            (
                "cover",
                f"You can apply in English for these jobs with {count_word} Prague employers. Compare the monthly pay and where you’ll work.",
            )
        )
        for idx, jb in enumerate(jobs, 1):
            role = _strip_source_prefix(str(jb.get("title") or "English Role").strip())
            role_spoken = role.split(",")[0].strip() or role
            comp = _strip_source_prefix(str(jb.get("company_name") or "Prague Company").strip())
            p_num = _district_num(jb, 1)
            s_min = int(jb.get("salary_min_czk") or 0)
            s_max = int(jb.get("salary_max_czk") or 0)
            work_mode = str(jb.get("work_mode") or "Prague").strip()
            sal_disp = f"Up to {_czk_disp(s_max)}" if s_max > 0 else "English Office"
            if s_min > 0 and s_max > s_min:
                pay_clause = f"Monthly pay ranges from {int_to_words(s_min)} to {_czk_words(s_max)}."
            elif s_max > 0:
                pay_clause = f"You can earn up to {_czk_words(s_max)} per month."
            else:
                pay_clause = "Ask about the monthly salary during your application."

            at_comp = "" if comp.lower()[:18] in role_spoken.lower() else f" at {comp}"
            jb_sum = _speakify_inline_tokens(_clean_en_sentence(str(jb.get("summary_en") or ""), 150))
            workplace = _spoken_work_mode(work_mode)
            segments.append(
                (
                    f"item_{idx}",
                    f"You’d work {workplace} as {'an' if role_spoken[0].lower() in 'aeiou' else 'a'} {role_spoken}{at_comp}. {pay_clause} {jb_sum}".strip(),
                )
            )
            cards.append(
                {
                    "rank": f"0{idx}",
                    "badge": f"PRAGUE {p_num}",
                    "eyebrow": comp,
                    "title": truncate_word_boundary(role, 74),
                    "teaser_left": truncate_word_boundary(comp, 18),
                    "teaser_right": sal_disp,
                    "metrics": [("COMPENSATION", sal_disp), ("SETUP", work_mode)],
                    "summary": _clean_en_sentence(str(jb.get("summary_en") or ""), 135),
                }
            )
        segments.append(
            (
                "cta",
                "While comparing salaries, check whether the employer includes bonuses in the figure. If you need a permit, ask about sponsorship and the start date. "
                "Follow the link in bio to Prague Key dot com and choose a role to open the employer’s application page.",
            )
        )
        headline = f"{len(jobs)} Prague Employers Hiring in English"
        top_tag = "PRAGUE ENGLISH JOBS"
        cover_sub = "Direct employer openings in Prague where daily work is in English."
        cta_btn = "Browse English jobs"
        pexels_q = ("modern tech office Europe", "office laptop coding", "Prague city skyline", "business meeting Europe")

    else:  # flats_roundup
        flats = item.meta["flats"][:4]
        count_word = int_to_words(len(flats))
        segments.append(
            (
                "cover",
                f"You can rent these {count_word} Prague flats directly from the owners with zero commission. As we go through them, listen for the deposit. That’s the amount you’ll need on top of your first month’s rent.",
            )
        )
        for idx, fl in enumerate(flats, 1):
            rent = int(fl.get("rent_czk") or 0)
            util = int(fl.get("utilities_czk") or 0) + int(fl.get("energy_separate_czk") or 0)
            dep = int(fl.get("deposit_czk") or rent)
            all_in = rent + util
            sqm = int(fl.get("sqm") or 0)
            furn = _furnishing(fl)
            f_art = "an" if furn == "unfurnished" else "a"
            basis_metric = "LISTED MONTHLY" if util > 0 else "BASE MONTHLY"
            p_num = _district_num(fl, 2)
            d_name = f"Prague {p_num}"
            where_spoken = f"in Prague {int_to_words(p_num)}"
            layout = str(fl.get("layout") or "2+kk").strip()
            t_clean = _strip_source_prefix(str(fl.get("title_en") or f"Direct {layout} in {d_name}").strip())
            size = f"{int_to_words(sqm)} square meters" if sqm else ""
            home = " ".join(filter(None, (f_art, furn, _spoken_layout(layout))))
            opening = (
                f"Let’s start {where_spoken}. The owner is renting out {home}.",
                f"If you’re looking {where_spoken}, you can rent {home}.",
                f"Our next stop is Prague {int_to_words(p_num)}. Here you’ll find {home}.",
                f"The last option is {home} {where_spoken}.",
            )[idx-1]
            if size:
                opening += " " + (f"You get {size} of floor space.", f"The floor area is {size}.",
                                   f"You have {size} here.", f"In total, you get {size}.")[idx-1]

            if util > 0:
                price_detail = (
                    f"Base rent is {_czk_words(rent)}. With {_czk_words(util)} in listed charges, you pay {_czk_words(all_in)} per month. The deposit is {_czk_words(dep)}."
                )
            else:
                price_detail = (
                    f"The owner asks for {_czk_words(rent)} a month in rent and {_czk_words(dep)} as a deposit.",
                    f"Rent is {_czk_words(rent)} a month. You’ll need another {_czk_words(dep)} for the deposit.",
                    f"For the first month, budget {_czk_words(rent)} for rent plus {_czk_words(dep)} for the deposit.",
                    f"You’d pay {_czk_words(rent)} in rent each month. The refundable deposit is {_czk_words(dep)}.",
                )[idx-1]
            segments.append(
                (
                    f"item_{idx}",
                    f"{opening} {price_detail}",
                )
            )
            cards.append(
                {
                    "rank": f"0{idx}",
                    "badge": "ZERO COMMISSION",
                    "eyebrow": d_name,
                    "title": truncate_word_boundary(t_clean, 74),
                    "teaser_left": f"P{p_num} {layout.upper()}",
                    "teaser_right": f"{_czk_disp(all_in)}/mo",
                    "metrics": [(basis_metric, f"{_czk_disp(all_in)}/mo"), ("COMMISSION", "Zero Commission")],
                    "summary": f"Base rent {_czk_disp(rent)} · Deposit {_czk_disp(dep)}",
                }
            )
        segments.append(
            (
                "cta",
                "Where I’ve quoted base rent alone, ask the owner for the monthly utility estimates. Check whether you’ll pay for electricity or gas directly. "
                "Open Prague Key dot com through the link in bio and copy a Czech message to arrange a viewing.",
            )
        )
        headline = f"{len(flats)} Direct-Owner Prague Flats With Zero Commission"
        top_tag = "ZERO COMMISSION FLATS"
        cover_sub = "Direct-owner Prague rentals with itemized utilities and Czech owner replies."
        cta_btn = "See zero-commission flats"
        pexels_q = PRAGUE_PEXELS

    teaser_summary = " · ".join(f"{c['teaser_left']} ({c['teaser_right']})" for c in cards)
    if len(teaser_summary) > 126:
        teaser_summary = " · ".join(f"{c['rank']}: {c['teaser_right']}" for c in cards)
    unified, caps = _build_pk_captions(
        headline=headline,
        line2=teaser_summary,
        line3_short="Full English details at praguekey.com (link in bio)",
        url=item.url,
        telegram_body=f"{headline}\n" + "\n".join(f"{c['rank']}. {c['eyebrow']}: {c['title']} ({c['teaser_right']})" for c in cards),
        linkedin_body=f"{headline}: {teaser_summary}.",
    )

    stage_spec = {
        "top_tag": top_tag,
        "cover_kicker": top_tag,
        "headline": headline,
        "cover_sub": cover_sub,
        "pexels_queries": pexels_q,
        "cards": cards,
        "cta_kicker": "PRAGUE IN ENGLISH",
        "cta_heading": "Get Prague alerts in English",
        "cta_sub": "Zero-commission flats, today's English lunch menus, English jobs, and local events on Telegram and Web Push.",
        "cta_button": cta_btn,
        "cta_foot": "Check the link in bio or visit praguekey.com",
        "segments": segments,
    }
    return {
        "project": "praguekey",
        "content_type": ctype,
        "video_format": "editorial_broll_roundup",
        "kind": "roundup",
        "delivery_urgency": item.delivery_urgency,
        "valid_until": item.valid_until,
        "slug": item.slug,
        "title": headline,
        "url": item.url,
        "voiceover_script": "\n\n".join(s for _, s in segments),
        "caption": unified,
        "captions": caps,
        "stage_spec": stage_spec,
    }


def _validate_praguekey_bundle(bundle: dict[str, Any]) -> list[str]:
    errs: list[str] = []
    vo = str(bundle.get("voiceover_script") or "")
    if bundle.get("content_type") == "lunch" and not vo.startswith("Here are today's"):
        errs.append("Lunch must open with today's menu")
    if bundle.get("files", {}).get("video_mp4") and bundle.get("valid_until") and bundle.get("delivery_urgency") != "review_only":
        if datetime.fromisoformat(bundle["valid_until"]) <= datetime.now(timezone.utc):
            errs.append("Expired before delivery")
    if re.search(r"\bCZK\b", vo):
        errs.append("Voiceover contains raw 'CZK' ticker instead of spoken 'Czech crowns'")
    if re.search(r"\b\d\+kk\b", vo, re.IGNORECASE):
        errs.append("Voiceover contains raw '+kk' layout code instead of spoken words")
    if "zero czech crowns" in vo.lower():
        errs.append("Voiceover says 'zero Czech crowns' instead of 'zero commission'")
    word_count = len(re.findall(r"[A-Za-z0-9']+", vo))
    if word_count < 225:
        errs.append(f"Voiceover too short for >=90s video ({word_count} words < 225 minimum)")
    caps = bundle.get("captions") or {}
    if not str(caps.get("telegram") or "").strip():
        errs.append("PragueKey bundle is missing its 'telegram' caption")
    if bundle.get("content_type") in ("lunch", "events") and not str(bundle.get("valid_until") or "").strip():
        errs.append("Time-sensitive PragueKey 'lunch'/'events' bundle must set 'valid_until'")
    return errs


PK_VISUALS = BrandVisuals(
    domain_label="praguekey.com",
    logo_html=f'<img src="{SITE_ORIGIN}/assets/mascot-logo.webp" alt="">',
    font_head_links=(
        '<link rel="preconnect" href="https://api.fontshare.com" crossorigin>'
        '<link href="https://api.fontshare.com/v2/css?f[]=chillax@500,600,700&display=swap" rel="stylesheet">'
    ),
    font_display="'Chillax', -apple-system, BlinkMacSystemFont, sans-serif",
    font_body="'Chillax', -apple-system, BlinkMacSystemFont, sans-serif",
    dark_bg="#141824",
    dark_scrim="rgba(16, 20, 30, 0.66)",
    dark_accent="#5bb8ff",
    dark_signal="#f5d142",
    light_bg="#f8f6ef",
    light_scrim="rgba(248, 246, 239, 0.76)",
    light_accent="#1d5bbf",
    light_signal="#b86e00",
    cta_bg="#f5d142",
    cta_ink="#141824",
)

PROFILE = ProjectProfile(
    project_id="praguekey",
    brand_name="PragueKey",
    spoken_domain="Prague Key dot com",
    site_origin=SITE_ORIGIN,
    slack_channel="praguekey",  # resolved live from Softr HQ -> projects (`slack_channel_id`)
    enabled=False,
    active_platforms=("telegram", "instagram", "facebook", "x", "linkedin"),
    supported_content_types=("flats", "jobs", "lunch", "events", "tools"),
    domain_pronunciations={
        "praguekey.com": "PragueKey dot com",
        "Prague Key": "PragueKey",
        "Živno": "Zivno",
    },
    cta_hint_tokens=("praguekey dot com", "link in bio"),
    visuals=PK_VISUALS,
    web_flow=WebFlowConfig(
        hero_selector="main h1, h1",
        invalid_h1_substrings=("page not found", "404"),
        wait_until_h1_not_loading=True,
        cta_selector=".btn--primary, .nav-link--alerts, button[type='submit']",
        hero_hold_sec=4.5,
        trailing_tail_sec=2.2,
        burn_karaoke_captions=True,
        theme_storage_key="pk_theme",
        theme_html_attr="data-theme",
        accent_hex="#F5D142",
    ),
    mgr_rules=MgrRules(
        required_spoken_phrases=("prague key dot com",),
        forbidden_spoken_substrings=("undisclosed", "whatsapp", "flat sniper", "zero czech crowns"),
        forbidden_caption_substrings=("undisclosed", "whatsapp", "flat sniper"),
        forbidden_regex=PK_FORBIDDEN_RE,
        min_duration_sec=90.0,
        max_duration_sec=168.0,
        custom_validator=_validate_praguekey_bundle,
        ai_rubric_instructions=(
            "In narration, require spoken currency: 'Czech crowns' is correct for CZK and 'Czech crown' for one. "
            "On screen and in captions use CZK. These representations are equivalent. Compare amounts numerically. "
            "A jobs directory district is a search filter, not a confirmed work address. "
            "Read the script as speech. Require natural clauses, varied transitions and one clear next action. "
            "Reject awkward fragments, repeated sentence templates, unnecessary pauses and unsupported promises. "
            "For flats, compare furnishing and district against the title and recompute the listed subtotal. "
            "A deposit is not monthly rent. Never infer zero utilities. For jobs, distinguish salary bounds "
            "and work location from office address. For lunch require the opening Here are today's and check "
            "each restaurant separately. For events distinguish subtitles from spoken language. "
            "For calculators distinguish illustrative inputs from the viewer's own circumstances.\n"
            "- Zero-commission Prague flats (4-scene or 4-flat board), English Prague jobs, today's English lunch menus, upcoming events, and free statutory calculators.\n"
            "- Note: When a roundup caption lists 4 items in compact summary form while the 90s+ voiceover explains additional context (deposits, soups, second main courses, or agency-fee savings), that extra spoken depth is REQUIRED and must NOT be penalized as a caption mismatch.\n"
            "Also reject the following defects:\n"
            "1. Disclosing upstream Czech scraped portals (bezrealitky, sreality, realingo, menicka, etc.) or tech stack (Cloudflare, Astro, D1).\n"
            "2. Raw unexpanded 'CZK' or '+kk' left in voiceover_script, or saying 'zero Czech crowns' instead of 'zero commission'.\n"
            "3. Mid-word truncation, missing 'Prague Key dot com' spoken CTA, inanimate personification ('the flat sits'), or mentioning WhatsApp."
        ),
    ),
    fetch_candidates=fetch_praguekey_candidates,
    build_bundle=build_praguekey_bundle,
)
