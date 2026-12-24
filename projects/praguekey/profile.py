"""PragueKey (`https://praguekey.com`) profile for Central Social Factory (`#praguekey` C0D0TU1G5DW).

Covers all 5 PragueKey content types with format-matched visual production & delivery tags:
  1. `flats`  -> `editorial_broll_4scene` (1 zero-fee flat w/ photo) & `editorial_broll_roundup` (Top 3 zero-fee flats)
  2. `jobs`   -> `editorial_broll_4scene` (1 English job) & `editorial_broll_roundup` (Top 3 no-Czech-needed jobs)
  3. `lunch`  -> `editorial_broll_roundup` (Top 3 weekday English lunch specials; `delivery_urgency="immediate"`, `valid_until` today 14:30)
  4. `events` -> `editorial_broll_roundup` (Top 3 upcoming English-friendly Prague events; `valid_until` set)
  5. `tools`  -> `interactive_tool_demo` (live mobile cursor adjusting CZK inputs on statutory Prague calculators; `delivery_urgency="evergreen"`)
"""

from __future__ import annotations

import json
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

from core.speech import amount_currency_to_words, int_to_words, iso_date_to_words, truncate_word_boundary
from projects.base import BrandVisuals, CandidateItem, MgrRules, ProjectProfile, WebFlowConfig

SITE_ORIGIN = "https://praguekey.com"

# Sourcing-moat, tech-stack, WhatsApp/Meta, and gimmicky-name OpSec guard
PK_FORBIDDEN_RE = re.compile(
    r"\b(bezrealitky|sreality|realingo|ulovdomov|bazos|sbazar|realitymix|menicka|"
    r"astro|cloudflare|wrangler|sqlite|d1|r2|turnstile|whatsapp|flat sniper|reverse-bid)\b",
    re.IGNORECASE,
)

PRAGUE_PEXELS = (
    "Prague architecture aerial",
    "Prague city streets daylight",
    "European historic apartment street",
    "modern cafe Prague Europe",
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
        "title": "Prague Move-In Cash & Deposit Limit Calculator",
        "url": f"{SITE_ORIGIN}/tools/move-in-cost/",
        "summary": "Check your exact day-one Prague signing cash, statutory three-month deposit ceiling, and zero-fee savings.",
        "voiceover": (
            "When you rent a flat in Prague, you can check your exact day-one signing cash on Prague Key dot com.\n\n"
            "Open the free Move-In Cost Calculator, enter the monthly rent and building utilities, "
            "and switch between direct-owner and agency listings.\n\n"
            "You see whether the requested deposit exceeds Czechia's three-month statutory ceiling, "
            "along with your upfront total in crowns and euros.\n\n"
            "Visit Prague Key dot com, or use the link in bio, to run your own flat numbers."
        ),
        "actions": [
            {"selector": "#rent-input", "value": "26500", "pause_sec": 1.6},
            {"selector": "#poplatky-input", "value": "3800", "pause_sec": 1.5},
        ],
    },
    {
        "slug": "tool-zivno-vs-employee",
        "title": "Czech Freelance Zivno vs Full-Time Employee Take-Home Calculator",
        "url": f"{SITE_ORIGIN}/tools/zivno-vs-employee/",
        "summary": "Compare net monthly Czech crowns in your pocket on a full-time HPP contract versus a Czech Zivno trade license.",
        "voiceover": (
            "When you compare a full-time Prague job offer against a contractor rate, Czech social and health deposits shift your take-home pay.\n\n"
            "On Prague Key dot com, open the free Zivno versus Employee Calculator, and enter your gross monthly offer.\n\n"
            "You see your exact net monthly take-home pay side by side under current Czech tax bands.\n\n"
            "Visit Prague Key dot com, or use the link in bio, to compare your offer."
        ),
        "actions": [
            {"selector": "input[type='number']", "value": "95000", "pause_sec": 1.8},
        ],
    },
    {
        "slug": "tool-deposit-return-checker",
        "title": "Prague Security Deposit Return & Interest Checker",
        "url": f"{SITE_ORIGIN}/tools/deposit-return-checker/",
        "summary": "Check what your Prague landlord can and cannot deduct from your deposit at move-out under the Czech Civil Code.",
        "voiceover": (
            "When you prepare to hand back the keys on a Prague flat, you can check your deposit return rights on Prague Key dot com.\n\n"
            "Open the free Deposit Return Checker to review normal wear-and-tear rules, utility settlement deadlines, "
            "and statutory deposit interest under Czech law.\n\n"
            "Visit Prague Key dot com, or use the link in bio, to check your lease terms."
        ),
        "actions": [
            {"selector": "input[type='number']", "value": "50000", "pause_sec": 1.8},
        ],
    },
    {
        "slug": "tool-rent-increase-checker",
        "title": "Prague Rent Increase Cap Checker",
        "url": f"{SITE_ORIGIN}/tools/rent-increase-checker/",
        "summary": "Verify whether a proposed Prague rent hike stays within the Czech Civil Code three-year twenty-percent cap.",
        "voiceover": (
            "When a Prague landlord sends a rent increase notice, you can verify whether the increase stays within the Czech Civil Code cap.\n\n"
            "On Prague Key dot com, enter your current rent and the proposed rent in the free Rent Increase Checker to see the statutory ceiling.\n\n"
            "Visit Prague Key dot com, or use the link in bio, to verify your lease."
        ),
        "actions": [
            {"selector": "input[type='number']", "value": "24000", "pause_sec": 1.8},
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
    s = s.replace("&amp;", "and").replace("&", "and").replace("—", " - ")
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


def _district_num(obj: dict[str, Any], default: int = 1) -> int:
    for k in ("district_id", "prague_num"):
        raw = str(obj.get(k) or "").strip()
        m = re.search(r"\d+", raw)
        if m:
            return int(m.group(0))
    return default


def _czk_words(amount: Any) -> str:
    try:
        val = float(amount or 0)
        if val <= 0:
            return "zero Czech crowns"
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


def _clean_en_sentence(text: str, max_chars: int = 185) -> str:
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
        if not chosen and len(s) <= 250:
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
        return "remote across Czechia"
    if low == "hybrid cz":
        return "hybrid in Prague"
    if low in ("on-site", "onsite", "prague"):
        return "on-site in Prague"
    return f"{wm} mode" if wm else "Prague"


def _clean_spoken_dish(raw_dish: str) -> str:
    """Strip menu prefixes, raw weights/quantities ('1x', '150g'), and long parenthetical ingredient dumps."""
    s = _strip_source_prefix(raw_dish or "")
    s = re.sub(r"^(?:menu\s+with\s+dessert|daily\s+menu|lunch\s+menu|menu)\s*:\s*", "", s, flags=re.IGNORECASE)
    # Remove parentheticals like '(ground beef patty in a homemade onion bun...)'
    s = re.sub(r"\s*\([^)]*\)", "", s)
    # If multi-course ('1x meat broth..., 150g ginger beef cubes..., 1x dessert...'), pick the main weighted course or non-soup course
    courses = [c.strip(" ,;:-") for c in re.split(r"(?:,\s*)?(?:\b\d+\s*x\b|\b\d+\s*(?:g|kg|ml)\b)", s, flags=re.IGNORECASE) if c.strip(" ,;:-")]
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
    if len(parts) == 2 and len(parts[1]) <= 18 and not parts[1].lower().startswith(("with ", "and ")):
        s = f"{parts[0]} and {parts[1]}"
    return truncate_word_boundary(s, 105) or "daily Czech lunch special"


def _choose_auto_content_type(now: datetime, posted_keys: set[str]) -> list[str]:
    """Return ordered content-type priority for this run slot."""
    today_key = f"lunch-roundup-{now.strftime('%Y-%m-%d')}"
    # Weekday morning 08:00-11:15 UTC (09:00-12:15 CET) -> lead with today's English lunch board
    if now.weekday() < 5 and 8 <= now.hour <= 10 and today_key not in posted_keys:
        return ["lunch", "flats", "jobs", "events", "tools"]
    cycle = ["flats", "jobs", "events", "flats_roundup", "tools", "jobs_roundup"]
    slot = (now.timetuple().tm_yday * 12 + (now.hour // 2)) % len(cycle)
    ordered = cycle[slot:] + cycle[:slot]
    return ordered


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
                    if d_id in seen_d and len(items) > 6:
                        continue
                    seen_d.add(d_id)
                    picked.append({**it, "_parsed_mains": en_mains})
                    if len(picked) == 3:
                        break
                if len(picked) == 3:
                    valid_until = f"{menu_date}T13:30:00Z"
                    out.append(
                        CandidateItem(
                            item_key=rkey,
                            slug=rkey,
                            title=f"Today's English Lunch Specials in Prague ({menu_date})",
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
                                title=str(fl.get("title_en") or f"Zero-Fee {fl.get('layout') or ''} Flat in Prague {fl.get('prague_num') or ''}").strip(),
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
                    if rkey not in posted_keys and len(unposted) >= 3:
                        sorted_fl = sorted(
                            unposted,
                            key=lambda x: int(x.get("rent_czk") or 999999) + int(x.get("utilities_czk") or 0) + int(x.get("energy_separate_czk") or 0),
                        )
                        slices = [sorted_fl[:3]] + ([sorted_fl[3:6]] if len(sorted_fl) >= 6 else ([sorted_fl[1:4]] if len(sorted_fl) >= 4 else []))
                        for s_idx, top3 in enumerate(slices):
                            sfx = "" if s_idx == 0 else "-alt"
                            out.append(
                                CandidateItem(
                                    item_key=rkey,
                                    slug=f"{rkey}{sfx}",
                                    title="Top 3 Zero-Agency-Fee Flats Open in Prague",
                                    url=f"{SITE_ORIGIN}/flats/",
                                    content_type="flats",
                                    video_format="editorial_broll_roundup",
                                    kind="roundup",
                                    delivery_urgency="scheduled_queue",
                                    valid_until=(now + timedelta(days=10)).strftime("%Y-%m-%dT23:59:00Z"),
                                    meta={"flats": top3},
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
                        if len(distinct_jobs) == 3:
                            break
                    if len(distinct_jobs) < 3:
                        distinct_jobs = unposted_j[:3]
                    if rkey not in posted_keys and len(distinct_jobs) >= 3:
                        out.append(
                            CandidateItem(
                                item_key=rkey,
                                slug=rkey,
                                title="Top 3 English-Speaking Jobs Hiring in Prague",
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
                evts = en_evts if len(en_evts) >= 3 else raw_evts
                rkey = f"events-roundup-{now.strftime('%Y-%m-%d')}"
                if rkey not in posted_keys and len(evts) >= 3:
                    top3_e = evts[:3]
                    earliest_end = min(
                        str(e.get("ends_at") or e.get("starts_at") or (now + timedelta(days=5)).isoformat())[:10]
                        for e in top3_e
                    )
                    out.append(
                        CandidateItem(
                            item_key=rkey,
                            slug=rkey,
                            title="3 English-Friendly Events Happening in Prague",
                            url=f"{SITE_ORIGIN}/events/",
                            content_type="events",
                            video_format="editorial_broll_roundup",
                            kind="roundup",
                            delivery_urgency="immediate",
                            valid_until=f"{earliest_end}T22:00:00Z",
                            meta={"events": top3_e},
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
    l2 = truncate_word_boundary(_strip_source_prefix(line2), 124)
    l3 = truncate_word_boundary(_strip_source_prefix(line3_short), 66)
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
    """Build stage_spec + voiceover + 5-platform captions (Telegram, IG, FB, X, LinkedIn) for any PragueKey content type."""
    ctype = item.content_type

    # 1. Single Zero-Fee Flat (`editorial_broll_4scene`)
    if ctype == "flats" and item.video_format == "editorial_broll_4scene":
        fl = item.meta
        rent = int(fl.get("rent_czk") or 0)
        util = int(fl.get("utilities_czk") or 0) + int(fl.get("energy_separate_czk") or 0)
        dep = int(fl.get("deposit_czk") or rent)
        all_in = rent + util
        p_num = _district_num(fl, 2)
        d_name = str(fl.get("district_name") or f"Prague {p_num}").strip()
        area_spoken = _primary_area_spoken(d_name, p_num)
        loc_spoken = f"Prague {int_to_words(p_num)}, {area_spoken}," if area_spoken else f"Prague {int_to_words(p_num)}"
        layout = str(fl.get("layout") or "2+kk").strip()
        sqm = int(fl.get("sqm") or 0)
        title_clean = _strip_source_prefix(str(fl.get("title_en") or f"Direct {layout} Flat in Prague {p_num}"))

        # NOTE: _spoken_layout("2+kk") already ends in "flat"/"studio" — never append "flat" a second time!
        price_basis_label = "All-In" if util > 0 else "Base Rent"
        loc_clause = f"in {area_spoken}, Prague {int_to_words(p_num)}" if area_spoken else f"in Prague {int_to_words(p_num)}"
        if util > 0:
            s1 = (
                f"A zero-commission {_spoken_layout(layout)} is open for rent {loc_clause}. "
                f"The monthly total comes to {_czk_words(all_in)}, all-in."
            )
            s2 = (
                f"Base rent is {_czk_words(rent)}, building utilities add {int_to_words(util)} crowns, "
                f"and the refundable deposit is {_czk_words(dep)}."
            )
        else:
            s1 = (
                f"A zero-commission {_spoken_layout(layout)} is open for rent {loc_clause}. "
                f"Monthly base rent is {_czk_words(rent)}, with utilities billed separately."
            )
            s2 = (
                f"You pay zero agency fee to the owner, metered utilities are settled separately, "
                f"and the refundable deposit is {_czk_words(dep)}."
            )
        furn_txt = "comes furnished" if fl.get("furnished") in (1, True, "furnished", "yes") else "comes unfurnished"
        sqm_clause = f"covers {int_to_words(sqm)} square meters, " if sqm > 0 else ""
        s3 = (
            f"The apartment {sqm_clause}{furn_txt}, and you get an English lease summary with a polite Czech message ready for the owner."
        )
        s4 = (
            "Visit Prague Key dot com to read the full breakdown, and turn on flat alerts on Telegram or Web Push."
        )

        segments = [("hook", s1), ("breakdown", s2), ("signals", s3), ("cta", s4)]
        util_disp = f"Utilities {_czk_disp(util)}" if util > 0 else "Utilities metered separately"
        unified, caps = _build_pk_captions(
            headline=f"{_czk_disp(all_in)}/mo {price_basis_label} · 0 CZK Fee {layout} in Prague {p_num}",
            line2=f"{d_name}{f' · {sqm} sqm' if sqm else ''} · Rent {_czk_disp(rent)} · {util_disp}",
            line3_short="Full English breakdown & Czech owner reply at praguekey.com (link in bio)",
            url=item.url,
            telegram_body=(
                f"Direct-owner {layout} in Prague {p_num} ({d_name}): {_czk_disp(all_in)}/mo ({price_basis_label.lower()}) with 0 CZK agency fee.\n"
                f"Rent {_czk_disp(rent)} · {util_disp} · Deposit {_czk_disp(dep)}."
            ),
            linkedin_body=(
                f"New zero-agency-fee {layout} flat in Prague {p_num} ({d_name}): {_czk_disp(all_in)}/mo ({price_basis_label.lower()}, "
                f"rent {_czk_disp(rent)}, {util_disp.lower()}, deposit {_czk_disp(dep)}). "
                "Includes full English lease checks and a polite Czech viewing message."
            ),
        )

        stage_spec = {
            "top_tag": f"PRAGUE {p_num} · 0 CZK FEE",
            "pexels_queries": PRAGUE_PEXELS,
            "hero_image_url": str(fl.get("lead_image_url") or "").replace("&amp;", "&"),
            "hero_stat_label": "ALL-IN MONTHLY COST (0 CZK AGENCY FEE)",
            "hero_stat": f"{_czk_disp(all_in)}/mo",
            "hero_kicker": f"PRAGUE {p_num} · {layout.upper()}{f' · {sqm} SQM' if sqm else ''}",
            "hero_title": truncate_word_boundary(title_clean, 72),
            "hero_sub": f"{d_name} · Direct Owner Listing",
            "breakdown_kicker": "SIGNING & MONTHLY MATH",
            "breakdown_heading": "Every Crown Itemized Upfront",
            "breakdown_summary": _clean_en_sentence(str(fl.get("summary_en") or ""), 135),
            "breakdown_items": [
                f"Monthly base rent: {_czk_disp(rent)}",
                f"Utilities & building services: {_czk_disp(util)}",
                f"Refundable deposit: {_czk_disp(dep)}",
                "Agency commission: 0 CZK (direct owner)",
            ],
            "signals_kicker": "LEASE & APARTMENT FACTS",
            "signals_heading": "Verified English Summary",
            "signal_tags": [
                f"Prague {p_num}",
                layout.upper(),
                *( [f"{sqm} sqm"] if sqm else [] ),
                "0 CZK Agency Fee",
                "Czech Reply Included",
            ],
            "signal_highlight_label": "TOTAL DAY-ONE SIGNING CASH",
            "signal_highlight_value": _czk_disp(int(fl.get("upfront_total_czk") or (all_in + dep))),
            "signal_notes": [
                "Includes a ready-to-send polite Czech message for the owner.",
                "Verify registered owner free in the Czech Land Registry before paying.",
            ],
            "cta_kicker": "INSTANT PRAGUE FLAT ALERTS",
            "cta_heading": "Message direct Prague owners first",
            "cta_sub": "Get instant zero-commission flat alerts in English via Telegram or Web Push on PragueKey.",
            "cta_button": "Open flat & get Prague alerts",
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

    # 2. Single English Job (`editorial_broll_4scene`)
    if ctype == "jobs" and item.video_format == "editorial_broll_4scene":
        jb = item.meta
        company = _strip_source_prefix(str(jb.get("company_name") or "Prague Employer").strip())
        role = _strip_source_prefix(str(jb.get("title") or "English Role").strip())
        p_num = _district_num(jb, 1)
        s_min = int(jb.get("salary_min_czk") or 0)
        s_max = int(jb.get("salary_max_czk") or 0)
        work_mode = str(jb.get("work_mode") or "Prague").strip()
        raw_contract = str(jb.get("contract_type") or "Full-time").strip()
        contract = re.sub(r"\bHPP(?:\s+employee)?\b", "full-time employee", raw_contract, flags=re.IGNORECASE).strip()
        has_sal = s_max > 0 or s_min > 0
        sal_disp = f"{_czk_disp(s_max or s_min)}/mo" if has_sal else "English Team"
        sal_spoken = f"paying up to {_czk_words(s_max or s_min)} per month" if has_sal else "for English speakers with no Czech required"

        role_spoken = role.split(",")[0].strip() or role
        sal_sentence = f"Pay goes up to {_czk_words(s_max or s_min)} a month." if has_sal else "Everyday work runs in English, with no Czech required."
        s1 = f"{company}, in Prague {int_to_words(p_num)}, is hiring a {role_spoken}. {sal_sentence}"
        s2 = f"This is a {contract} role, {_spoken_work_mode(work_mode)}, and workplace communication runs in English."
        visa_raw = str(jb.get("visa_sponsorship") or "").lower()
        visa_line = "Visa and E U Blue Card support are noted on the listing." if "blue" in visa_raw or "visa" in visa_raw or "employee" in visa_raw else "Full contract details and application steps are on the listing."
        s3 = f"{_clean_en_sentence(str(jb.get('summary_en') or ''), 135)} {visa_line}".strip()
        s4 = "Visit Prague Key dot com to open the direct employer application, and turn on English job alerts."

        segments = [("hook", s1), ("breakdown", s2), ("signals", s3), ("cta", s4)]
        unified, caps = _build_pk_captions(
            headline=f"{role} at {company} (Prague {p_num})",
            line2=f"{sal_disp + ' · ' if has_sal else ''}No Czech required · {work_mode}",
            line3_short="Direct English job details at praguekey.com (link in bio)",
            url=item.url,
            telegram_body=f"Hiring in English: {role} at {company} (Prague {p_num}) · {sal_disp} · {work_mode}.",
            linkedin_body=f"{company} is hiring an English-speaking {role} in Prague {p_num} ({work_mode}{f', up to {sal_disp}' if has_sal else ''}).",
        )
        stage_spec = {
            "top_tag": "ENGLISH JOB · PRAGUE",
            "pexels_queries": ("modern tech office Europe", "Prague city architecture"),
            "hero_stat_label": "MONTHLY COMPENSATION" if has_sal else "LANGUAGE REQUIREMENT",
            "hero_stat": sal_disp if has_sal else "No Czech Needed",
            "hero_kicker": f"{company.upper()} · PRAGUE {p_num}",
            "hero_title": truncate_word_boundary(role, 70),
            "hero_sub": f"{work_mode} · {contract.title()}",
            "breakdown_kicker": "ROLE SNAPSHOT",
            "breakdown_heading": f"Working at {truncate_word_boundary(company, 32)}",
            "breakdown_summary": _clean_en_sentence(str(jb.get("summary_en") or ""), 140),
            "breakdown_items": [
                f"Company: {company} (Prague {p_num})",
                f"Work setup: {work_mode}",
                "Czech requirement: None (English workplace)",
                *( [f"Pay band: {_czk_disp(s_min)} to {_czk_disp(s_max)}"] if (s_min and s_max) else [] ),
            ],
            "signals_kicker": "CONTRACT & VISA DETAILS",
            "signals_heading": "Before You Apply",
            "signal_tags": ["English Workplace", f"Prague {p_num}", work_mode, truncate_word_boundary(contract.title(), 24)],
            "signal_highlight_label": "DIRECT APPLICATION",
            "signal_highlight_value": "Verified Employer Page",
            "signal_notes": [visa_line, "Compare net pay in PragueKey's free Zivno vs Employee Calculator."],
            "cta_kicker": "PRAGUE ENGLISH JOBS",
            "cta_heading": "Apply directly in English",
            "cta_sub": "Browse verified English-first Prague roles and set instant job alerts on PragueKey.",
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

    # 3. Interactive Statutory Calculator Demo (`interactive_tool_demo`)
    if ctype == "tools" and item.video_format == "interactive_tool_demo":
        tl = item.meta
        unified, caps = _build_pk_captions(
            headline=item.title,
            line2="Free English Prague calculator with live Czech statutory limits",
            line3_short="Run your own numbers free at praguekey.com (link in bio)",
            url=item.url,
            telegram_body=f"Free Prague expat tool: {item.title}: {item.summary}",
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

    # 4. Top-3 Editorial Roundups (`lunch`, `flats`, `jobs`, `events`)
    ordinals = ("one", "two", "three")
    cards: list[dict[str, Any]] = []
    segments: list[tuple[str, str]] = []

    if ctype == "lunch":
        places = item.meta["places"]
        menu_date = item.meta["menu_date"]
        segments.append(("cover", "Here are three Prague daily lunch specials, translated into plain English."))
        for idx, pl in enumerate(places[:3], 1):
            main_dish = pl["_parsed_mains"][0]
            dish_en = _clean_spoken_dish(str(main_dish.get("name_en") or "Daily Czech lunch special"))
            price = int(main_dish.get("price_czk") or 189)
            v_name = _strip_source_prefix(str(pl.get("venue_name") or pl.get("place_name") or f"Prague {pl.get('district_id', 1)} Kitchen").strip())
            d_id = int(pl.get("district_id") or 1)
            soup_en = _strip_source_prefix(str(pl.get("soup_en") or "").strip())
            segments.append(
                (
                    f"item_{idx}",
                    f"Number {ordinals[idx - 1]}. {v_name}, in Prague {int_to_words(d_id)}, is serving {dish_en}, for {_czk_words(price)}.",
                )
            )
            cards.append(
                {
                    "rank": f"0{idx}",
                    "badge": f"PRAGUE {d_id}",
                    "eyebrow": v_name,
                    "title": truncate_word_boundary(dish_en, 76),
                    "teaser_left": truncate_word_boundary(v_name, 22),
                    "teaser_right": _czk_disp(price),
                    "metrics": [("MAIN PRICE", _czk_disp(price)), ("DISTRICT", f"Prague {d_id}")],
                    "summary": f"Soup: {truncate_word_boundary(soup_en, 95)}" if soup_en else "Translated into English with EU allergen tags.",
                }
            )
        segments.append(("cta", "Visit Prague Key dot com to browse the full English lunch board across all twenty-two Prague districts."))
        headline = "Top 3 English Lunch Specials in Prague"
        top_tag = "DAILY LUNCH · PRAGUE"
        cover_sub = f"Czech polední menu picks in English ({menu_date})."
        cta_btn = "Open English lunch board"
        pexels_q = ("restaurant lunch plate", "European cafe lunch")

    elif ctype == "events":
        events = item.meta["events"]
        today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        segments.append(("cover", "Here are three English-friendly events taking place in Prague."))
        for idx, ev in enumerate(events[:3], 1):
            ev_title = _strip_source_prefix(str(ev.get("title") or "Prague Event").strip())
            venue = _strip_source_prefix(str(ev.get("venue_name") or "Prague Venue").strip())
            p_num = _district_num(ev, 1)
            price_val = int(ev.get("price_czk") or 0)
            price_disp = "Free Entry" if price_val <= 0 else _czk_disp(price_val)
            price_sentence = "Entry is free" if price_val <= 0 else f"Tickets are {_czk_words(price_val)}"
            start_day = str(ev.get("starts_at") or "")[:10]
            end_day = str(ev.get("ends_at") or start_day)[:10]
            if start_day and start_day < today_iso and end_day >= today_iso:
                date_clause = f", running through {iso_date_to_words(end_day)}."
                date_card = f"Through {end_day}"
            elif start_day:
                date_clause = f", on {iso_date_to_words(start_day)}."
                date_card = start_day
            else:
                date_clause = "."
                date_card = "Upcoming"
            if venue.lower().startswith("prague ") or venue.lower() == f"praha {p_num}":
                where_spoken = f", in Prague {int_to_words(p_num)}."
                eyebrow_txt = f"Prague {p_num}"
            else:
                where_spoken = f", at {venue}, in Prague {int_to_words(p_num)}."
                eyebrow_txt = f"{venue} · Prague {p_num}"
            segments.append(
                (
                    f"item_{idx}",
                    f"Number {ordinals[idx - 1]}. {ev_title}{where_spoken} {price_sentence}{date_clause}",
                )
            )
            cards.append(
                {
                    "rank": f"0{idx}",
                    "badge": price_disp.upper(),
                    "eyebrow": eyebrow_txt,
                    "title": truncate_word_boundary(ev_title, 76),
                    "teaser_left": truncate_word_boundary(ev_title, 22),
                    "teaser_right": price_disp,
                    "metrics": [("ENTRY", price_disp), ("DATE", date_card)],
                    "summary": _clean_en_sentence(str(ev.get("summary_en") or ""), 135),
                }
            )
        segments.append(("cta", "Visit Prague Key dot com to see upcoming English-friendly events across Prague."))
        headline = "3 English-Friendly Events in Prague"
        top_tag = "PRAGUE EVENTS"
        cover_sub = "Markets, live music, and local picks for English speakers."
        cta_btn = "See Prague events"
        pexels_q = PRAGUE_PEXELS

    elif ctype == "jobs":
        jobs = item.meta["jobs"]
        segments.append(("cover", "Here are three Prague employers hiring in English, with no Czech required."))
        for idx, jb in enumerate(jobs[:3], 1):
            role = _strip_source_prefix(str(jb.get("title") or "English Role").strip())
            role_spoken = role.split(",")[0].strip() or role
            comp = _strip_source_prefix(str(jb.get("company_name") or "Prague Company").strip())
            p_num = _district_num(jb, 1)
            s_max = int(jb.get("salary_max_czk") or jb.get("salary_min_czk") or 0)
            sal_disp = f"Up to {_czk_disp(s_max)}" if s_max > 0 else "No Czech Needed"
            sal_spoken = f" Pay goes up to {_czk_words(s_max)} a month." if s_max > 0 else ""
            at_comp = "" if comp.lower()[:18] in role_spoken.lower() else f" at {comp}"
            segments.append(
                (
                    f"item_{idx}",
                    f"Number {ordinals[idx - 1]}. {role_spoken}{at_comp}, in Prague {int_to_words(p_num)}.{sal_spoken}",
                )
            )
            cards.append(
                {
                    "rank": f"0{idx}",
                    "badge": f"PRAGUE {p_num}",
                    "eyebrow": comp,
                    "title": truncate_word_boundary(role, 74),
                    "teaser_left": truncate_word_boundary(comp, 20),
                    "teaser_right": sal_disp,
                    "metrics": [("COMPENSATION", sal_disp), ("MODE", str(jb.get("work_mode") or "Prague"))],
                    "summary": _clean_en_sentence(str(jb.get("summary_en") or ""), 135),
                }
            )
        segments.append(("cta", "Visit Prague Key dot com to open direct employer links, and turn on English job alerts."))
        headline = "Top 3 English Jobs Hiring in Prague"
        top_tag = "PRAGUE ENGLISH JOBS"
        cover_sub = "Verified Prague roles where everyday work runs in English."
        cta_btn = "Browse English jobs"
        pexels_q = ("modern tech office Europe", "Prague city skyline")

    else:  # flats roundup
        flats = item.meta["flats"]
        segments.append(("cover", "Here are three zero-commission Prague flats available directly from owners."))
        for idx, fl in enumerate(flats[:3], 1):
            rent = int(fl.get("rent_czk") or 0)
            util = int(fl.get("utilities_czk") or 0) + int(fl.get("energy_separate_czk") or 0)
            all_in = rent + util
            basis_spoken = "a month, all-in" if util > 0 else "a month, base rent"
            basis_metric = "ALL-IN MONTHLY" if util > 0 else "BASE MONTHLY"
            p_num = _district_num(fl, 2)
            d_name = str(fl.get("district_name") or f"Prague {p_num}").strip()
            area_spoken = _primary_area_spoken(d_name, p_num)
            loc_spoken = f"in {area_spoken}, Prague {int_to_words(p_num)}," if area_spoken else f"in Prague {int_to_words(p_num)},"
            layout = str(fl.get("layout") or "2+kk").strip()
            t_clean = _strip_source_prefix(str(fl.get("title_en") or f"Direct {layout} in {d_name}").strip())
            segments.append(
                (
                    f"item_{idx}",
                    f"Number {ordinals[idx - 1]}. A {_spoken_layout(layout)} {loc_spoken} at {_czk_words(all_in)} {basis_spoken}.",
                )
            )
            cards.append(
                {
                    "rank": f"0{idx}",
                    "badge": "0 CZK FEE",
                    "eyebrow": f"Prague {p_num} · {d_name}",
                    "title": truncate_word_boundary(t_clean, 74),
                    "teaser_left": f"P{p_num} {layout.upper()}",
                    "teaser_right": f"{_czk_disp(all_in)}/mo",
                    "metrics": [(basis_metric, f"{_czk_disp(all_in)}/mo"), ("AGENCY FEE", "0 CZK")],
                    "summary": _clean_en_sentence(str(fl.get("summary_en") or ""), 135),
                }
            )
        segments.append(("cta", "Visit Prague Key dot com to message direct owners in Czech, and turn on flat alerts on Telegram or Web Push."))
        headline = "Top 3 Zero-Agency-Fee Flats Open in Prague"
        top_tag = "0 CZK FEE FLATS"
        cover_sub = "Direct-owner Prague rentals with itemized utilities and Czech owner replies."
        cta_btn = "See all 0-CZK-fee flats"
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
        "cta_kicker": "LIVE IN PRAGUE IN ENGLISH",
        "cta_heading": "Get instant Prague alerts",
        "cta_sub": "Zero-fee flats, daily English lunch menus, English jobs, and local events on Telegram and Web Push.",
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
        hero_hold_sec=3.5,
        trailing_tail_sec=2.0,
        burn_karaoke_captions=True,
        theme_storage_key="pk_theme",
        theme_html_attr="data-theme",
        accent_hex="#F5D142",
    ),
    mgr_rules=MgrRules(
        required_spoken_phrases=("prague key dot com",),
        forbidden_spoken_substrings=("undisclosed", "whatsapp", "flat sniper"),
        forbidden_caption_substrings=("undisclosed", "whatsapp", "flat sniper"),
        forbidden_regex=PK_FORBIDDEN_RE,
        custom_validator=_validate_praguekey_bundle,
        ai_rubric_instructions=(
            "VALID PRAGUEKEY CONTENT TYPES (approve 4-5 when factual, friendly, and clear):\n"
            "- Zero-fee Prague flats (4-scene or Top-3 roundup), English Prague jobs, weekday English lunch roundups, upcoming events, and free statutory calculators.\n"
            "STRICT REJECTION DEFECTS (score 1-3 ONLY if present):\n"
            "1. Disclosing upstream Czech scraped portals (bezrealitky, sreality, realingo, menicka, etc.) or tech stack (Cloudflare, Astro, D1).\n"
            "2. Raw unexpanded 'CZK' or '+kk' left in voiceover_script instead of spoken words.\n"
            "3. Mid-word truncation, missing 'Prague Key dot com' spoken CTA, or mentioning WhatsApp."
        ),
    ),
    fetch_candidates=fetch_praguekey_candidates,
    build_bundle=build_praguekey_bundle,
)
