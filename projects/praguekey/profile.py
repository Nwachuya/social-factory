"""PragueKey (`https://praguekey.com`) — Full 5-Content-Type, >=90s Editorial Social Profile.

Covers all 5 PragueKey content types, each producing full-depth 95-120s (`230-270` words) 9:16 reels:
  1. `flats`         -> Zero-commission Prague flats (`editorial_broll_4scene` single + `editorial_broll_roundup` 4-flat board)
  2. `jobs`          -> English-speaking Prague jobs (`editorial_broll_4scene` single + `editorial_broll_roundup` 4-employer board)
  3. `lunch`         -> Today's daily Czech lunch specials in English (`editorial_broll_roundup`, 4 districts, soup + 2 mains, `immediate`)
  4. `events`        -> Upcoming English-friendly Prague events (`editorial_broll_roundup`, 4 events with full venue & visitor details, `immediate`)
  5. `tools`         -> Free statutory Czech calculators (`interactive_tool_demo` with in-DOM dropdowns & live inputs, `evergreen`)

Dedicated Slack Channel: `#praguekey` (`C0D0TU1G5DW`, synced in Softr `HQ -> projects`).
"""

from __future__ import annotations

import json
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

from core.mgr_gate import load_banned_tokens
from core.speech import (
    amount_currency_to_words,
    int_to_words,
    iso_date_to_words,
    normalize_for_speech,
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
    r"cloudflare|workers?|d1|kv|r2|astro|playwright|telegram\s+bot\s+api"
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
    "1+1": "one-bedroom separate-kitchen flat",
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
            "Before you sign a lease or wire money to a landlord in Prague, you want to know the exact signing cash leaving your bank account on day one.\n\n"
            "On Prague Key dot com, open the free Move-In Cost Calculator and choose your apartment layout, such as a two-room flat.\n\n"
            "Next, type in the monthly base rent at twenty-six thousand five hundred Czech crowns, add building service charges at three thousand eight hundred Czech crowns, "
            "and enter your monthly electricity and gas advance at one thousand five hundred Czech crowns.\n\n"
            "Under the deposit selector, pick two months of net rent, or test a higher amount to see how Czech Civil Code Section twenty-two fifty-four caps any residential security deposit at three times the monthly rent.\n\n"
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
            "When you receive two job offers in Prague, one as a full-time employee and another on a Czech Zivno trade license, the higher gross number on paper does not always put more money in your bank account.\n\n"
            "On Prague Key dot com, open the free Zivno versus Employee Take-Home Calculator and enter a gross monthly figure such as ninety-five thousand Czech crowns.\n\n"
            "For a full-time Czech employment contract, your employer deducts income tax, social security, and public health insurance before your salary arrives, while also covering paid annual vacation days and statutory sick leave.\n\n"
            "On a Czech Zivno trade license, you apply the sixty-percent flat expense deduction or join the monthly lump-sum tax band, and you pay your own mandatory monthly social and health insurance deposits directly.\n\n"
            "Inside the calculator, you see both net monthly take-home figures side by side under current twenty twenty-six Czech thresholds, along with the effective tax percentage and annual net difference in Czech crowns.\n\n"
            "That side-by-side comparison lets you negotiate a contractor rate that genuinely compensates you for public holidays, vacation days, and self-paid social contributions before you sign an agreement.\n\n"
            "Visit Prague Key dot com or open the link in bio to compare your own Prague salary or contractor offer, and browse English-speaking Prague roles hiring without Czech fluency."
        ),
        "actions": [
            {"selector": "input[type='number']", "value": "95000", "pause_sec": 4.5},
        ],
    },
)


def _http_json(path: str) -> Any:
    req = urllib.request.Request(
        f"{SITE_ORIGIN}{path}",
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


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


def _primary_area_spoken(district_name: str, p_num: int) -> str:
    raw = str(district_name or "").replace("&amp;", "and").strip()
    if not raw or raw.lower() == f"prague {p_num}":
        return ""
    first = re.split(r"[,&/]", raw)[0].strip()
    return first if len(first) >= 3 else ""


def _district_num(raw: dict[str, Any], default: int = 1) -> int:
    for key in ("district_id", "prague_num"):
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
    slot = (now.timetuple().tm_yday * 12 + (now.hour // 2)) % len(cycle)
    return cycle[slot:] + cycle[:slot]


def fetch_praguekey_candidates(posted_keys: set[str], content_type: str = "auto") -> list[CandidateItem]:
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
                if req_type == "auto" and not ldata.get("is_today_board"):
                    continue
                menu_date = str(ldata.get("menu_date") or now.strftime("%Y-%m-%d"))
                rkey = f"lunch-roundup-{menu_date}"
                if rkey in posted_keys:
                    continue
                items = [x for x in (ldata.get("items") or []) if x.get("mains_json")]
                picked: list[dict[str, Any]] = []
                seen_d: set[int] = set()
                for it in items:
                    try:
                        mains = json.loads(it["mains_json"]) if isinstance(it["mains_json"], str) else it["mains_json"]
                    except Exception:
                        mains = []
                    en_mains = [m for m in (mains or []) if m.get("name_en") and m.get("price_czk")]
                    if not en_mains:
                        continue
                    d_id = int(it.get("district_id") or 0)
                    if d_id in seen_d and len(items) > 8:
                        continue
                    seen_d.add(d_id)
                    picked.append({**it, "_parsed_mains": en_mains})
                    if len(picked) == 4:
                        break
                if len(picked) >= 3:
                    valid_until = f"{menu_date}T13:30:00Z"
                    out.append(
                        CandidateItem(
                            item_key=rkey,
                            slug=rkey,
                            title=f"Today's English Lunch Menus in Prague ({menu_date})",
                            url=f"{SITE_ORIGIN}/lunch/",
                            content_type="lunch",
                            video_format="editorial_broll_roundup",
                            kind="roundup",
                            delivery_urgency="immediate",
                            valid_until=valid_until,
                            meta={"menu_date": menu_date, "places": picked},
                        )
                    )

            elif slot_kind in ("flats", "flats_roundup"):
                fdata = _http_json("/api/flats-active")
                flats = [
                    f for f in (fdata.get("items") or fdata.get("flats") or [])
                    if f.get("slug") and int(f.get("commission_czk") or 0) == 0 and int(f.get("rent_czk") or 0) > 0
                ]
                unposted = [f for f in flats if f"flat:{f['slug']}" not in posted_keys]
                if slot_kind == "flats":
                    for fl in unposted[:8]:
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
                    if j.get("slug") and str(j.get("czech_level") or "none").lower() in ("none", "basic", "")
                ]
                unposted_j = [j for j in jobs if f"job:{j['slug']}" not in posted_keys]
                if slot_kind == "jobs":
                    for jb in unposted_j[:6]:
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
                        if len(distinct_jobs) == 4:
                            break
                    if len(distinct_jobs) < 3:
                        distinct_jobs = unposted_j[:4]
                    if rkey not in posted_keys and len(distinct_jobs) >= 3:
                        out.append(
                            CandidateItem(
                                item_key=rkey,
                                slug=rkey,
                                title="Prague Employers Hiring in English",
                                url=f"{SITE_ORIGIN}/jobs/",
                                content_type="jobs",
                                video_format="editorial_broll_roundup",
                                kind="roundup",
                                delivery_urgency="scheduled_queue",
                                valid_until=(now + timedelta(days=14)).strftime("%Y-%m-%dT23:59:00Z"),
                                meta={"jobs": distinct_jobs},
                            )
                        )

            elif slot_kind == "events":
                edata = _http_json("/api/events-upcoming")
                now_iso = now.strftime("%Y-%m-%d")
                raw_evts = [
                    e for e in (edata.get("items") or edata.get("events") or [])
                    if e.get("slug") and str(e.get("ends_at") or e.get("starts_at") or "9999")[:10] >= now_iso
                ]
                en_evts = [e for e in raw_evts if _is_english_event_title(str(e.get("title") or ""))]
                evts = en_evts if len(en_evts) >= 4 else raw_evts
                rkey = f"events-roundup-{now.strftime('%Y-%m-%d')}"
                if rkey not in posted_keys and len(evts) >= 3:
                    ev_slices = [evts[:4]] + ([evts[4:8]] if len(evts) >= 8 else ([evts[1:5]] if len(evts) >= 5 else []))
                    for s_idx, top4_e in enumerate(ev_slices):
                        sfx = "" if s_idx == 0 else "-alt"
                        earliest_end = min(
                            str(e.get("ends_at") or e.get("starts_at") or (now + timedelta(days=5)).isoformat())[:10]
                            for e in top4_e
                        )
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
                                valid_until=f"{earliest_end}T22:00:00Z",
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
        upfront = int(fl.get("upfront_total_czk") or (all_in + dep))
        agency_saved = int(round(rent * 1.21))
        p_num = _district_num(fl, 2)
        d_name = str(fl.get("district_name") or f"Prague {p_num}").strip()
        area_spoken = _primary_area_spoken(d_name, p_num)
        where_phrase = f"in {area_spoken}, Prague {int_to_words(p_num)}" if area_spoken else f"in Prague {int_to_words(p_num)}"
        layout = str(fl.get("layout") or "2+kk").strip()
        sqm = int(fl.get("sqm") or 0)
        title_clean = _strip_source_prefix(str(fl.get("title_en") or f"Direct {layout} Flat in Prague {p_num}"))
        furn_word = "furnished" if fl.get("furnished") in (1, True, "furnished", "yes") else "unfurnished"
        furn_art = "a" if furn_word == "furnished" else "an"
        price_basis_label = "All-In" if util > 0 else "Base Rent"

        sqm_phrase = f" covering {int_to_words(sqm)} square meters" if sqm > 0 else ""
        if util > 0:
            s1 = (
                f"A direct owner has listed {furn_art} {furn_word} {_spoken_layout(layout)} {where_phrase} with zero commission. "
                f"You get a private residential lease{sqm_phrase}, and your monthly total is {_czk_words(all_in)} all-in."
            )
            s2 = (
                f"Looking at the monthly breakdown, base rent is {_czk_words(rent)} and building utilities are {_czk_words(util)} per month. "
                f"The refundable security deposit is {_czk_words(dep)}, bringing your day-one signing cash to {_czk_words(upfront)}. "
                f"Because you rent directly from the owner with zero commission instead of paying a Prague agency one month's rent plus twenty-one percent value-added tax, "
                f"you keep roughly {_czk_words(agency_saved)} in your own bank account on move-in day."
            )
        else:
            s1 = (
                f"A direct owner has listed {furn_art} {furn_word} {_spoken_layout(layout)} {where_phrase} with zero commission. "
                f"You get a private residential lease{sqm_phrase}, and your monthly base rent is {_czk_words(rent)} with metered utilities billed separately."
            )
            s2 = (
                f"Looking at your move-in math, monthly base rent is {_czk_words(rent)}, building and energy meters are settled based on consumption, "
                f"and the refundable security deposit is {_czk_words(dep)}, bringing your day-one signing cash with the owner to {_czk_words(upfront)}. "
                f"Because you rent directly from the owner with zero commission instead of paying a Prague agency one month's rent plus twenty-one percent value-added tax, "
                f"you keep roughly {_czk_words(agency_saved)} in your own bank account at signing."
            )

        spoken_sum = _speakify_inline_tokens(_clean_en_sentence(str(fl.get("summary_en") or ""), 210))
        s3 = (
            f"{spoken_sum} "
            "Before you transfer any deposit, you can verify the registered property owner in the Czech Land Registry using the English checklist on the listing page, "
            "and copy a polite Czech viewing message introducing yourself to the landlord."
        ).strip()
        s4 = (
            "Direct-owner flats in central Prague receive inquiries quickly once published. "
            "Visit Prague Key dot com or open the link in bio to inspect the English lease breakdown, copy the Czech owner reply, "
            "and turn on zero-commission flat alerts by district and budget on Telegram or Web Push."
        )

        segments = [("hook", s1), ("breakdown", s2), ("signals", s3), ("cta", s4)]
        util_disp = f"Utilities {_czk_disp(util)}" if util > 0 else "Utilities metered separately"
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
            "hero_sub": f"{d_name} · Direct Owner Listing",
            "breakdown_kicker": "SIGNING & MONTHLY MATH",
            "breakdown_heading": "Every Crown Itemized Upfront",
            "breakdown_summary": _clean_en_sentence(str(fl.get("summary_en") or ""), 135),
            "breakdown_items": [
                f"Monthly base rent: {_czk_disp(rent)}",
                f"Utilities: {_czk_disp(util)}" if util > 0 else "Utilities: metered separately",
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
            "signal_highlight_label": "TOTAL DAY-ONE SIGNING CASH",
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
            sal_spoken = f"The published gross monthly pay band ranges from {_czk_words(s_min)} up to {_czk_words(s_max)}."
        elif has_sal:
            sal_disp = f"{_czk_disp(s_max or s_min)}/mo"
            sal_spoken = f"The published monthly compensation reaches up to {_czk_words(s_max or s_min)}."
        else:
            sal_disp = "English Workplace"
            sal_spoken = "You work in an English-speaking Prague office where Czech fluency is not required."

        s1 = (
            f"{company} in Prague {int_to_words(p_num)} is hiring a {role_spoken} for its English-speaking engineering and product operations. "
            f"{sal_spoken}"
        )
        s2 = (
            f"You work {_spoken_work_mode(work_mode)} on a {contract} contract, and all day-to-day meetings, code reviews, and written documentation are conducted in English without a Czech language requirement. "
            "Before you interview, you can plug that monthly gross figure into the free Zivno versus Employee Take-Home Calculator on Prague Key dot com to see your exact net Czech crowns after income tax, social security, and public health insurance."
        )
        visa_raw = str(jb.get("visa_sponsorship") or "").lower()
        if "blue" in visa_raw or "visa" in visa_raw or "employee" in visa_raw:
            visa_line = (
                "For international candidates relocating or transferring residency within Czechia, the employer notes support for Czech Employee Cards and E U Blue Cards on the role."
            )
        else:
            visa_line = (
                "You apply directly on the employer's hiring page with zero recruiter middleman, and you can verify contract type and onboarding requirements in plain English before submitting your resume."
            )
        role_sum = _speakify_inline_tokens(_clean_en_sentence(str(jb.get("summary_en") or ""), 220))
        s3 = (
            f"{role_sum} {visa_line} "
            "On the Prague Key dot com listing page, you also see the employer's Czech company registration details, "
            "Prague district location, and contract structure before you spend an evening tailoring your application."
        ).strip()
        s4 = (
            "Visit Prague Key dot com or follow the link in bio to open the direct employer application page, "
            "compare net monthly take-home pay between an employment contract and a Czech Zivno trade license, "
            "and turn on English-speaking Prague job alerts by role category on Telegram or Web Push."
        )

        segments = [("hook", s1), ("breakdown", s2), ("signals", s3), ("cta", s4)]
        unified, caps = _build_pk_captions(
            headline=f"{role} at {company} (Prague {p_num})",
            line2=f"{sal_disp + ' · ' if has_sal else ''}No Czech required · {work_mode}",
            line3_short="Direct English job link at praguekey.com (link in bio)",
            url=item.url,
            telegram_body=f"Hiring in English: {role} at {company} (Prague {p_num}) · {sal_disp} · {work_mode}.",
            linkedin_body=f"{company} is hiring an English-speaking {role} in Prague {p_num} ({work_mode}{f', {sal_disp}' if has_sal else ''}).",
        )
        stage_spec = {
            "top_tag": "ENGLISH JOB · PRAGUE",
            "pexels_queries": ("modern tech office Europe", "software office collaboration", "Prague city architecture"),
            "hero_stat_label": "MONTHLY COMPENSATION" if has_sal else "LANGUAGE REQUIREMENT",
            "hero_stat": f"Up to {_czk_disp(s_max or s_min)}" if has_sal else "No Czech Needed",
            "hero_kicker": f"{company.upper()} · PRAGUE {p_num}",
            "hero_title": truncate_word_boundary(role, 70),
            "hero_sub": f"{work_mode} · {contract.title()}",
            "breakdown_kicker": "ROLE & PAY SNAPSHOT",
            "breakdown_heading": f"Working at {truncate_word_boundary(company, 32)}",
            "breakdown_summary": _clean_en_sentence(str(jb.get("summary_en") or ""), 140),
            "breakdown_items": [
                f"Employer: {company} (Prague {p_num})",
                f"Work setup: {work_mode} ({contract})",
                "Czech requirement: None (English workplace)",
                *([f"Gross monthly band: {sal_disp}"] if has_sal else []),
            ],
            "signals_kicker": "CONTRACT & VISA DETAILS",
            "signals_heading": "Before You Apply",
            "signal_tags": ["English Workplace", f"Prague {p_num}", work_mode, truncate_word_boundary(contract.title(), 24)],
            "signal_highlight_label": "DIRECT APPLICATION",
            "signal_highlight_value": "Direct Employer Link",
            "signal_notes": [
                " Czech Employee Card / EU Blue Card noted." if ("blue" in visa_raw or "visa" in visa_raw or "employee" in visa_raw) else "Direct employer hiring portal.",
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
            "delivery_urgency": "evergreen",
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
    transitions = ("First on today's board", "Second", "Third", "Fourth")
    cards: list[dict[str, Any]] = []
    segments: list[tuple[str, str]] = []

    if ctype == "lunch":
        places = item.meta["places"][:4]
        menu_date = item.meta["menu_date"]
        count_word = int_to_words(len(places))
        segments.append(
            (
                "cover",
                f"Here are today's English lunch menus across {count_word} Prague districts, translated from Czech polední menu boards so you know exact dishes, soups, and prices before you walk in.",
            )
        )
        for idx, pl in enumerate(places, 1):
            mains = pl["_parsed_mains"]
            dish1 = _clean_spoken_dish(str(mains[0].get("name_en") or "daily Czech lunch special"))
            price1 = int(mains[0].get("price_czk") or 189)
            v_name = _strip_source_prefix(str(pl.get("venue_name") or pl.get("place_name") or f"Prague {pl.get('district_id', 1)} Kitchen").strip())
            d_id = int(pl.get("district_id") or 1)
            soup_en = _clean_spoken_dish(str(pl.get("soup_en") or "")) if pl.get("soup_en") else ""
            soup_czk = int(pl.get("soup_czk") or 0)
            hours_raw = str(pl.get("serving_hours") or "11:00 to 14:30").strip()

            lead = transitions[idx - 1]
            if soup_en and soup_czk > 0:
                soup_part = f"you can begin with {soup_en} for {_czk_words(soup_czk)}. "
            elif soup_en:
                soup_part = f"daily soup on the menu is {soup_en}. "
            else:
                soup_part = "lunch service runs during standard midday hours with EU allergen tags translated into English. "

            if len(mains) >= 2:
                dish2 = _clean_spoken_dish(str(mains[1].get("name_en") or ""))
                price2 = int(mains[1].get("price_czk") or price1)
                second_part = f", or you can order {dish2} for {_czk_words(price2)}."
            else:
                second_part = ", served fresh during the midday weekday lunch window between eleven in the morning and half past two in the afternoon."

            segments.append(
                (
                    f"item_{idx}",
                    f"{lead}, at {v_name} in Prague {int_to_words(d_id)}, {soup_part}"
                    f"For your main course, the kitchen prepares {dish1} for {_czk_words(price1)}{second_part}",
                )
            )
            cards.append(
                {
                    "rank": f"0{idx}",
                    "badge": f"PRAGUE {d_id}",
                    "eyebrow": f"{v_name} · {hours_raw}",
                    "title": truncate_word_boundary(dish1[0].upper() + dish1[1:], 76),
                    "teaser_left": truncate_word_boundary(v_name, 18),
                    "teaser_right": _czk_disp(price1),
                    "metrics": [("MAIN COURSE", _czk_disp(price1)), ("DISTRICT", f"Prague {d_id}")],
                    "summary": f"Soup: {truncate_word_boundary(soup_en[0].upper() + soup_en[1:], 92)}" if soup_en else f"Served {hours_raw} with English allergen tags.",
                }
            )
        segments.append(
            (
                "cta",
                "Every weekday morning, Prague Key dot com translates fresh Czech lunch boards across all twenty-two Prague districts with dietary and EU allergen labels. "
                "Visit Prague Key dot com or open the link in bio to check restaurants near your office or flat today.",
            )
        )
        headline = "Today's English Lunch Menus in Prague"
        top_tag = "TODAY'S LUNCH · PRAGUE"
        cover_sub = f"Daily Czech polední menus translated into plain English ({menu_date})."
        cta_btn = "Open today's lunch board"
        pexels_q = ("restaurant lunch plate", "European cafe lunch", "chef plating lunch", "Prague cafe street")

    elif ctype == "events":
        events = item.meta["events"][:4]
        today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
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

            if venue.lower().startswith("prague ") or venue.lower() == f"praha {p_num}":
                where_spoken = f"in Prague {int_to_words(p_num)}"
                eyebrow_txt = f"Prague {p_num}"
            elif venue.lower() in ev_title.lower():
                where_spoken = f"in Prague {int_to_words(p_num)}"
                eyebrow_txt = f"{venue} · Prague {p_num}"
            else:
                where_spoken = f"at {venue} in Prague {int_to_words(p_num)}"
                eyebrow_txt = f"{venue} · Prague {p_num}"

            ev_detail = _speakify_inline_tokens(_clean_en_sentence(str(ev.get("summary_en") or ""), 190))
            if not ev_detail:
                ev_detail = "Organizers welcome international residents and visitors without any Czech language barrier."
            elif len(ev_detail.split()) < 16:
                ev_detail = f"{ev_detail} Organizers welcome English-speaking residents and visitors with no Czech fluency required."

            lead = ("First up", "Second", "Third", "Fourth")[idx - 1]
            segments.append(
                (
                    f"item_{idx}",
                    f"{lead} is {ev_title} {where_spoken}, where {price_phrase} and the program is {date_phrase}. {ev_detail}",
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
                    "summary": _clean_en_sentence(str(ev.get("summary_en") or ""), 135),
                }
            )
        segments.append(
            (
                "cta",
                "On Prague Key dot com, every event listing also shows exact nearest metro or tram stops, ticket booking links, and language barrier ratings so you know what to expect before heading across town. "
                "Visit Prague Key dot com or follow the link in bio to filter upcoming English-friendly markets, concerts, exhibitions, and local gatherings by Prague district and free entry.",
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
                f"Here are {count_word} distinct Prague employers hiring English speakers right on their direct company portals, with no Czech fluency required for everyday work.",
            )
        )
        for idx, jb in enumerate(jobs, 1):
            role = _strip_source_prefix(str(jb.get("title") or "English Role").strip())
            role_spoken = role.split(",")[0].strip() or role
            comp = _strip_source_prefix(str(jb.get("company_name") or "Prague Company").strip())
            p_num = _district_num(jb, 1)
            s_min = int(jb.get("salary_min_czk") or 0)
            s_max = int(jb.get("salary_max_czk") or s_min or 0)
            work_mode = str(jb.get("work_mode") or "Prague").strip()
            sal_disp = f"Up to {_czk_disp(s_max)}" if s_max > 0 else "English Office"
            if s_min > 0 and s_max > s_min:
                pay_clause = f"paying between {_czk_words(s_min)} and {_czk_words(s_max)} per month"
            elif s_max > 0:
                pay_clause = f"paying up to {_czk_words(s_max)} per month"
            else:
                pay_clause = "operating in English without a Czech requirement"

            at_comp = "" if comp.lower()[:18] in role_spoken.lower() else f" at {comp}"
            jb_sum = _speakify_inline_tokens(_clean_en_sentence(str(jb.get("summary_en") or ""), 150))
            lead = ("First", "Second", "Third", "Fourth")[idx - 1]
            segments.append(
                (
                    f"item_{idx}",
                    f"{lead}, you can apply for {role_spoken}{at_comp} in Prague {int_to_words(p_num)}, working {_spoken_work_mode(work_mode)} and {pay_clause}. {jb_sum}".strip(),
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
                "Before your first interview, you can also compare full-time employee versus Czech Zivno net take-home pay on Prague Key dot com. "
                "Visit Prague Key dot com or open the link in bio for direct employer links and English job alerts.",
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
                f"Here are {count_word} direct-owner apartments open for rent across Prague with zero commission, so you deal directly with the landlord instead of paying a one-month agency fee.",
            )
        )
        for idx, fl in enumerate(flats, 1):
            rent = int(fl.get("rent_czk") or 0)
            util = int(fl.get("utilities_czk") or 0) + int(fl.get("energy_separate_czk") or 0)
            dep = int(fl.get("deposit_czk") or rent)
            all_in = rent + util
            sqm = int(fl.get("sqm") or 0)
            furn = "furnished" if fl.get("furnished") in (1, True, "furnished", "yes") else "unfurnished"
            f_art = "a" if furn == "furnished" else "an"
            basis_metric = "ALL-IN MONTHLY" if util > 0 else "BASE MONTHLY"
            p_num = _district_num(fl, 2)
            d_name = str(fl.get("district_name") or f"Prague {p_num}").strip()
            area_spoken = _primary_area_spoken(d_name, p_num)
            where_spoken = f"in {area_spoken}, Prague {int_to_words(p_num)}" if area_spoken else f"in Prague {int_to_words(p_num)}"
            layout = str(fl.get("layout") or "2+kk").strip()
            t_clean = _strip_source_prefix(str(fl.get("title_en") or f"Direct {layout} in {d_name}").strip())
            sqm_bits = f" with {int_to_words(sqm)} square meters" if sqm > 0 else ""

            if util > 0:
                price_detail = (
                    f"at {_czk_words(all_in)} per month all-in, combining {_czk_words(rent)} base rent with {_czk_words(util)} for utilities and a refundable deposit of {_czk_words(dep)}."
                )
            else:
                price_detail = (
                    f"at {_czk_words(rent)} per month base rent with metered utilities settled separately, and a refundable deposit of {_czk_words(dep)}."
                )

            lead = ("First", "Second", "Third", "Fourth")[idx - 1]
            segments.append(
                (
                    f"item_{idx}",
                    f"{lead}, an owner has listed {f_art} {furn} {_spoken_layout(layout)}{sqm_bits} {where_spoken} {price_detail}",
                )
            )
            cards.append(
                {
                    "rank": f"0{idx}",
                    "badge": "ZERO COMMISSION",
                    "eyebrow": f"Prague {p_num} · {d_name}",
                    "title": truncate_word_boundary(t_clean, 74),
                    "teaser_left": f"P{p_num} {layout.upper()}",
                    "teaser_right": f"{_czk_disp(all_in)}/mo",
                    "metrics": [(basis_metric, f"{_czk_disp(all_in)}/mo"), ("COMMISSION", "Zero Commission")],
                    "summary": _clean_en_sentence(str(fl.get("summary_en") or ""), 135),
                }
            )
        segments.append(
            (
                "cta",
                "Each listing on Prague Key dot com gives you an itemized signing-cash total, Czech Land Registry owner verification steps, and a polite Czech viewing message ready to copy. "
                "Visit Prague Key dot com or open the link in bio and turn on zero-commission flat alerts on Telegram or Web Push.",
            )
        )
        headline = f"{len(flats)} Direct-Owner Prague Flats With Zero Commission"
        top_tag = "ZERO COMMISSION FLATS"
        cover_sub = "Direct-owner Prague rentals with itemized utilities and Czech owner replies."
        cta_btn = "See zero-commission flats"
        pexels_q = PRAGUE_PEXELS

    teaser_summary = " · ".join(f"{c['teaser_left']} ({c['teaser_right']})" for c in cards)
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
    slack_channel="C0D0TU1G5DW",  # #praguekey (synced in Softr HQ -> projects)
    enabled=True,
    active_platforms=("telegram", "instagram", "facebook", "x", "linkedin"),
    supported_content_types=("flats", "jobs", "lunch", "events", "tools"),
    domain_pronunciations={
        "praguekey.com": "Prague Key dot com",
        "PragueKey": "Prague Key",
        "Živno": "Zivno",
    },
    cta_hint_tokens=("prague key dot com", "link in bio"),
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
            "VALID PRAGUEKEY CONTENT TYPES (approve 4-5 when factual, natural, >=210 words, and zero-personification):\n"
            "- Zero-commission Prague flats (4-scene or 4-flat board), English Prague jobs, today's English lunch menus, upcoming events, and free statutory calculators.\n"
            "- Note: When a roundup caption lists 4 items in compact summary form while the 90s+ voiceover explains additional context (deposits, soups, second main courses, or agency-fee savings), that extra spoken depth is REQUIRED and must NOT be penalized as a caption mismatch.\n"
            "STRICT REJECTION DEFECTS (score 1-3 ONLY if present):\n"
            "1. Disclosing upstream Czech scraped portals (bezrealitky, sreality, realingo, menicka, etc.) or tech stack (Cloudflare, Astro, D1).\n"
            "2. Raw unexpanded 'CZK' or '+kk' left in voiceover_script, or saying 'zero Czech crowns' instead of 'zero commission'.\n"
            "3. Mid-word truncation, missing 'Prague Key dot com' spoken CTA, inanimate personification ('the flat sits'), or mentioning WhatsApp."
        ),
    ),
    fetch_candidates=fetch_praguekey_candidates,
    build_bundle=build_praguekey_bundle,
)
