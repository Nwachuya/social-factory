#!/usr/bin/env python3
"""Per-business render-only cloud worker for Marketing OS 9:16 vertical videos (Zero external LLM calls).

Hard ban on shared generic bullet slides across businesses:
  1. `live_browser_workbench`: Full 90-120s native 1080x1920 Retina mobile browser recording on the
     product's real live website/calculator/directory with cookie dismissal, visible cursor, click ripples,
     in-DOM `<select>` dropdown menus, progressive input/slider updates, and borderless 3-4 word captions.
  2. `diliguard_checkout_sim`: Shopify mobile checkout order-summary & Soft Mode reused-code strip simulator
     transitioning into live mobile capture of `diliguard.com`.
  3. `ife_code_inspector`: Monospace (Red Hat Mono + Schibsted Grotesk) Raw HTML/PDF vs Clean Markdown &
     Prompt-Injection Inspector transitioning into live mobile capture of `sluxia.com/ife/documentations/`.
  4. `sluxia_workflow_canvas`: 4-node Make/n8n execution trace lighting up step-by-step in sync with voiceover,
     transitioning into live blueprint filtering on `sluxia.com/automations/library/`.
  5. Business-specific paired-column domain ledgers (`askdende_quote_ledger`, `openittenders_hybrid_tender`,
     `agentmink_hybrid_scan`, `domainguard_hybrid_scan`, `afrigini_hybrid_brief`, `canvass_hybrid_dossier`,
     `mycalabar_hybrid_guide`, `tourpraha_route_planner`) obeying `design.md` (single flat canvas, zero nested
     containers, <=2-word headers, two-line paired cells) transitioning into live mobile capture of each
     product's real website and interactive controls.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
from difflib import SequenceMatcher
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import zlib
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from core.mgr_gate import check_frame0_not_blank, detect_stutter_or_repetition, transcribe_mp4_audio  # noqa: E402
from core.speech import normalize_for_speech  # noqa: E402

VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920
VIDEO_FPS = 30
DEFAULT_END_HOLD_SEC = 2.25
APPROVED_CLOUD_VOICE = "en-CA-LiamNeural"
ALLOWED_CALLBACK_HOSTS = frozenset({"hook.eu1.make.com", "hook.eu2.make.com", "hook.us1.make.com", "hook.us2.make.com"})

FORBIDDEN_ENV_KEYS = (
    "GEMINI_API_KEY",
    "GEMINI_API_KEYS",
    "GEMINI_MODEL",
    "GEMINI_MODELS",
    "GROQ_API_KEY",
    "GROQ_API_KEYS",
    "GROQ_MODEL",
    "GROQ_MODELS",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
)

INSTITUTIONAL_FONTS = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,600;6..72,700'
    '&family=Red+Hat+Mono:wght@500;600;700'
    '&family=Schibsted+Grotesk:wght@500;600;700;800&display=swap" rel="stylesheet">'
)

BRAND_CONFIGS: dict[str, dict[str, Any]] = {
    "openittenders": {
        "brand_name": "Open IT Tenders",
        "domain_label": "openittenders.com",
        "default_url": "https://openittenders.com/tools/readiness-check/",
        "default_engine": "openittenders_hybrid_tender",
        "bg": "#0B111E",
        "ink": "#F9FAFB",
        "muted": "#CBD5E1",
        "accent": "#38BDF8",
        "signal": "#F59E0B",
        "border": "rgba(248, 250, 252, 0.18)",
        "headers": ("Tender Gate", "Bid Rule"),
        "cta_selector": "#rcLaunchTrialBtn, a[href*='#access']",
    },
    "afrigini": {
        "brand_name": "Afrigini",
        "domain_label": "afrigini.com",
        "default_url": "https://afrigini.com/hiring/",
        "default_engine": "afrigini_hybrid_brief",
        "bg": "#F7F6F2",
        "ink": "#111827",
        "muted": "#4B5563",
        "accent": "#065F46",
        "signal": "#B45309",
        "border": "rgba(17, 24, 39, 0.16)",
        "headers": ("Role Duty", "Work Sample"),
        "dismiss": ("#cookie-essential",),
        "cta_selector": "#h-review-btn, a[href*='/hiring']",
    },
    "agentmink": {
        "brand_name": "AgentMink",
        "domain_label": "agentmink.com",
        "default_url": "https://app.agentmink.com/free-scan",
        "default_engine": "agentmink_hybrid_scan",
        "bg": "#0E1018",
        "ink": "#F9FAFB",
        "muted": "#D1D5DB",
        "accent": "#60A5FA",
        "signal": "#F97316",
        "border": "rgba(249, 250, 251, 0.18)",
        "headers": ("Brand Signal", "Takedown Proof"),
        "cta_selector": "button[type='submit']",
    },
    "askdende": {
        "brand_name": "AskDende",
        "domain_label": "askdende.com",
        "default_url": "https://askdende.com/",
        "default_engine": "askdende_quote_ledger",
        "bg": "#F8F7F3",
        "ink": "#111827",
        "muted": "#4B5563",
        "accent": "#0F766E",
        "signal": "#B45309",
        "border": "rgba(17, 24, 39, 0.16)",
        "headers": ("Cost Item", "Quote Scope"),
        "cta_selector": "button[type='submit'], a[href*='/portal/']",
    },
    "canvass": {
        "brand_name": "Canvass",
        "domain_label": "canvass.africa",
        "default_url": "https://canvass.africa/property-verification/",
        "default_engine": "canvass_hybrid_dossier",
        "bg": "#11130E",
        "ink": "#F9FAFB",
        "muted": "#D1D5DB",
        "accent": "#A3E635",
        "signal": "#F59E0B",
        "border": "rgba(249, 250, 251, 0.18)",
        "headers": ("Site Proof", "Payment Gate"),
        "cta_selector": "button",
    },
    "diliguard": {
        "brand_name": "DiliGuard",
        "domain_label": "diliguard.com",
        "default_url": "https://diliguard.com/how-it-works",
        "default_engine": "diliguard_checkout_sim",
        "bg": "#F8F7F4",
        "ink": "#111111",
        "muted": "#4B5563",
        "accent": "#D8232A",
        "signal": "#065F46",
        "border": "rgba(17, 17, 17, 0.15)",
        "headers": ("Order Line", "Checkout Rule"),
        "cta_selector": "a[href*='shopify'], a[href*='/pricing']",
    },
    "domainguard": {
        "brand_name": "DomainGuard",
        "domain_label": "sluxia.com/domainguard",
        "default_url": "https://sluxia.com/domainguard/",
        "default_engine": "domainguard_hybrid_scan",
        "bg": "#0B101B",
        "ink": "#F9FAFB",
        "muted": "#CBD5E1",
        "accent": "#60A5FA",
        "signal": "#34D399",
        "border": "rgba(248, 250, 252, 0.18)",
        "headers": ("Mail Signal", "DNS Check"),
        "cta_selector": "button[type='submit']",
    },
    "findmeatool": {
        "brand_name": "FindMeATool",
        "domain_label": "findmeatool.com",
        "default_url": "https://findmeatool.com/task/academic-research",
        "default_engine": "live_browser_workbench",
        "bg": "#10111A",
        "ink": "#F9FAFB",
        "muted": "#CBD5E1",
        "accent": "#818CF8",
        "signal": "#FBBF24",
        "border": "rgba(248, 250, 252, 0.18)",
        "headers": ("Tool Constraint", "Verified Fit"),
        "cta_selector": "main a",
    },
    "ife": {
        "brand_name": "Ife",
        "domain_label": "sluxia.com/ife",
        "default_url": "https://sluxia.com/ife/documentations/",
        "default_engine": "ife_code_inspector",
        "bg": "#0D1117",
        "ink": "#F0F6FC",
        "muted": "#8B949E",
        "accent": "#58A6FF",
        "signal": "#3FB950",
        "border": "rgba(240, 246, 252, 0.16)",
        "headers": ("Input Stream", "Clean Output"),
        "cta_selector": "a[href*='#mcp'], a",
    },
    "mycalabar": {
        "brand_name": "MyCalabar",
        "domain_label": "mycalabar.com",
        "default_url": "https://mycalabar.com/",
        "default_engine": "mycalabar_hybrid_guide",
        "bg": "#0B1612",
        "ink": "#F9FAFB",
        "muted": "#D1D5DB",
        "accent": "#34D399",
        "signal": "#F59E0B",
        "border": "rgba(249, 250, 251, 0.18)",
        "headers": ("Calabar Step", "Verified Rule"),
        "dismiss": ("#mc-pwa-close-btn", "#mc-ios-done"),
        "cta_selector": "a[href*='discountclub'], a[href*='areas']",
    },
    "omnimice": {
        "brand_name": "OmniMice",
        "domain_label": "omnimice.com",
        "default_url": "https://omnimice.com/tools/web-project-cost-estimator/",
        "default_engine": "live_browser_workbench",
        "bg": "#11131A",
        "ink": "#F9FAFB",
        "muted": "#CBD5E1",
        "accent": "#22D3EE",
        "signal": "#FBBF24",
        "border": "rgba(248, 250, 252, 0.18)",
        "headers": ("Cost Driver", "Live Output"),
        "cta_selector": "#omnimice_share_btn, a[href*='/tools/']",
    },
    "praguekey": {
        "brand_name": "PragueKey",
        "domain_label": "praguekey.com",
        "default_url": "https://praguekey.com/tools/move-in-cost/",
        "default_engine": "live_browser_workbench",
        "bg": "#0D121C",
        "ink": "#F9FAFB",
        "muted": "#CBD5E1",
        "accent": "#38BDF8",
        "signal": "#F59E0B",
        "border": "rgba(248, 250, 252, 0.18)",
        "headers": ("Prague Cost", "Czech Rule"),
        "cta_selector": "#share-copy-btn, a[href*='/tools/']",
    },
    "sluxia-automations": {
        "brand_name": "Sluxia Automations",
        "domain_label": "sluxia.com/automations",
        "default_url": "https://sluxia.com/automations/library/",
        "default_engine": "sluxia_workflow_canvas",
        "bg": "#0E1117",
        "ink": "#F9FAFB",
        "muted": "#CBD5E1",
        "accent": "#60A5FA",
        "signal": "#F59E0B",
        "border": "rgba(248, 250, 252, 0.18)",
        "headers": ("Workflow Node", "Runtime Check"),
        "cta_selector": "button[type='submit'], a[href*='/hub']",
    },
    "tourpraha": {
        "brand_name": "Tour Praha",
        "domain_label": "tourpraha.cz",
        "default_url": "https://tourpraha.cz/buy/smart-map-pass/",
        "default_engine": "tourpraha_route_planner",
        "bg": "#F8F6F1",
        "ink": "#111827",
        "muted": "#4B5563",
        "accent": "#B45309",
        "signal": "#0369A1",
        "border": "rgba(17, 24, 39, 0.16)",
        "headers": ("Route Leg", "Transit Rule"),
        "cta_selector": "button, a[href*='smart-map-pass']",
    },
}


def purge_external_ai_env() -> None:
    """Guarantee zero external Gemini/Groq/OpenAI/Anthropic calls during rendering."""
    for k in FORBIDDEN_ENV_KEYS:
        os.environ.pop(k, None)


def decode_prepared_payload(encoded: str) -> dict[str, Any]:
    raw = (encoded or "").strip()
    if not raw:
        raise ValueError("Empty prepared_bundle input")
    if raw.startswith("{"):
        data = json.loads(raw)
    else:
        pad = "=" * ((4 - len(raw) % 4) % 4)
        compressed = base64.urlsafe_b64decode(raw + pad)
        try:
            text = zlib.decompress(compressed).decode("utf-8")
        except zlib.error:
            text = compressed.decode("utf-8")
        data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("Decoded prepared_bundle must be a JSON object")
    return data


def encode_prepared_payload(payload: dict[str, Any]) -> str:
    raw_bytes = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    comp = zlib.compress(raw_bytes, level=9)
    return base64.urlsafe_b64encode(comp).decode("ascii").rstrip("=")


def validate_prepared_bundle(bundle: dict[str, Any]) -> dict[str, Any]:
    if bundle.get("render_only") is not True:
        raise ValueError("Bundle rejected: render_only must be True")
    if bundle.get("accept_prepared_script_only") is not True:
        raise ValueError("Bundle rejected: accept_prepared_script_only must be True")
    if bundle.get("renderer_ai_calls_allowed") is not False:
        raise ValueError("Bundle rejected: renderer_ai_calls_allowed must be False")

    slug = str(bundle.get("product_slug") or "").strip().lower()
    if slug not in BRAND_CONFIGS:
        raise ValueError(f"Unsupported product_slug {slug!r}")

    scenes = bundle.get("scenes")
    expected_ids = ["hook", "breakdown", "signals", "cta"]
    if not isinstance(scenes, list) or len(scenes) != 4 or [s.get("id") for s in scenes] != expected_ids:
        raise ValueError("Bundle must contain 4 ordered scenes: hook, breakdown, signals, cta")

    for sc in scenes:
        nar = str(sc.get("narration") or "").strip()
        if len(nar.split()) < 18:
            raise ValueError(f"Scene {sc.get('id')!r} narration too short")

    full_script = "\n\n".join(str(s["narration"]).strip() for s in scenes)
    stutters = detect_stutter_or_repetition(full_script)
    if stutters:
        raise ValueError("Prepared script failed stutter check: " + "; ".join(stutters))
    return bundle


def _format_srt_timestamp(sec: float) -> str:
    ms_total = max(0, int(round(sec * 1000)))
    hrs, rem = divmod(ms_total, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def build_srt_from_chunks(chunks: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for idx, ch in enumerate(chunks, 1):
        txt = " ".join(str(w.get("w") or "").strip() for w in ch.get("words") or []).strip()
        if not txt:
            continue
        lines.append(str(idx))
        lines.append(f"{_format_srt_timestamp(float(ch['start']))} --> {_format_srt_timestamp(float(ch['end']))}")
        lines.append(txt)
        lines.append("")
    return "\n".join(lines).strip() + "\n"


async def _synthesize_calibrated_take(
    segments: list[tuple[str, str]],
    tmp_dir: Path,
    *,
    end_hold_sec: float = DEFAULT_END_HOLD_SEC,
    min_total_sec: float = 90.8,
    max_total_sec: float = 119.2,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], Path, float]:
    import edge_tts

    spoken_segments: list[tuple[str, str, int]] = []
    for key, raw_text in segments:
        sp = normalize_for_speech(raw_text)
        word_cnt = len(re.findall(r"[A-Za-z0-9']+", sp))
        spoken_segments.append((key, sp, max(1, word_cnt)))

    full_spoken = "\n\n".join(sp for _, sp, _ in spoken_segments)
    pre_roll = 0.06
    rate_pct = -12

    raw_mp3 = tmp_dir / "single_take_raw.mp3"
    all_words: list[dict[str, Any]] = []
    raw_dur = 0.0

    for cal_round in range(2):
        rate_str = f"{rate_pct:+d}%"
        all_words = []
        last_err: Exception | None = None
        for attempt in range(1, 4):
            try:
                comm = edge_tts.Communicate(
                    full_spoken,
                    APPROVED_CLOUD_VOICE,
                    rate=rate_str,
                    pitch="-2Hz",
                    boundary="WordBoundary",
                )
                with raw_mp3.open("wb") as out_f:
                    async for chunk in comm.stream():
                        if chunk.get("type") == "audio":
                            out_f.write(chunk["data"])
                        elif chunk.get("type") == "WordBoundary":
                            w_txt = str(chunk.get("text") or "").strip()
                            if w_txt:
                                all_words.append(
                                    {
                                        "t": round(pre_roll + float(chunk.get("offset", 0)) / 10_000_000.0, 3),
                                        "d": round(float(chunk.get("duration", 0)) / 10_000_000.0, 3),
                                        "w": w_txt,
                                    }
                                )
                if raw_mp3.exists() and raw_mp3.stat().st_size > 1000:
                    last_err = None
                    break
                raise RuntimeError("Empty TTS output")
            except Exception as exc:
                last_err = exc
                all_words = []
                if attempt < 3:
                    await asyncio.sleep(1.5 * attempt)
        if last_err is not None:
            raise RuntimeError(f"Approved voice synthesis failed: {last_err}")

        probe = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(raw_mp3)],
            capture_output=True,
            text=True,
            check=True,
        )
        raw_dur = float(json.loads(probe.stdout)["format"]["duration"]) + pre_roll
        est_total = raw_dur + end_hold_sec
        if min_total_sec <= est_total <= max_total_sec or cal_round == 1:
            break
        target_audio = 96.0 - end_hold_sec if est_total < min_total_sec else 114.0 - end_hold_sec
        ratio = raw_dur / max(30.0, target_audio)
        cur_mult = 1.0 + (rate_pct / 100.0)
        new_mult = max(0.72, min(1.06, cur_mult * ratio))
        rate_pct = int(round((new_mult - 1.0) * 100))

    total_expected_words = sum(cnt for _, _, cnt in spoken_segments)
    expected: list[str] = []
    starts: list[int] = []
    heard: list[tuple[str, float]] = []
    for _, text, _ in spoken_segments:
        starts.append(len(expected))
        expected.extend(re.findall(r"\w+", text.casefold()))
    for event in all_words:
        heard.extend((word, float(event["t"])) for word in re.findall(r"\w+", str(event["w"]).casefold()))
    aligned: dict[int, float] = {}
    for i, j, n in SequenceMatcher(None, expected, [w for w, _ in heard], autojunk=False).get_matching_blocks():
        for offset in range(n):
            aligned[i + offset] = heard[j + offset][1]
    total_actual_words = max(1, len(all_words))

    timings: list[dict[str, Any]] = []
    cum_expected = 0
    for idx, (key, _sp, cnt) in enumerate(spoken_segments):
        if idx == 0:
            start_sec = 0.0
        else:
            mapped_idx = min(total_actual_words - 1, int(round((cum_expected / total_expected_words) * total_actual_words)))
            fallback_start = float(all_words[mapped_idx]["t"]) if all_words else round((cum_expected / total_expected_words) * raw_dur, 3)
            start_sec = aligned.get(starts[idx], fallback_start)
            if start_sec <= timings[-1]["start"]:
                start_sec = round(timings[-1]["start"] + 1.0, 3)
            timings[-1]["dur"] = round(start_sec - timings[-1]["start"], 3)
        cum_expected += cnt
        next_idx = min(total_actual_words - 1, int(round((cum_expected / total_expected_words) * total_actual_words)))
        end_sec = raw_dur if idx == len(spoken_segments) - 1 else (float(all_words[next_idx]["t"]) if all_words else raw_dur)
        timings.append({"key": key, "start": round(start_sec, 3), "dur": round(max(0.5, end_sec - start_sec), 3)})

    master_mp3 = tmp_dir / "master.mp3"
    af = (
        "adelay=60|60,"
        "highpass=f=80,lowpass=f=12500,"
        "acompressor=threshold=-18dB:ratio=2.2:attack=20:release=160,"
        "loudnorm=I=-14:TP=-1.5:LRA=9,"
        f"apad=pad_dur={end_hold_sec + 0.5:.2f}"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(raw_mp3), "-af", af, "-c:a", "libmp3lame", "-b:a", "192k", str(master_mp3)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return timings, all_words, master_mp3, raw_dur


def _extract_ledger_rows(bundle: dict[str, Any]) -> tuple[tuple[str, str], list[dict[str, str]]]:
    slug = str(bundle["product_slug"]).strip().lower()
    bcfg = BRAND_CONFIGS[slug]
    dv = bundle.get("domain_visual") if isinstance(bundle.get("domain_visual"), dict) else {}
    raw_headers = dv.get("ledger_headers")
    if isinstance(raw_headers, list) and len(raw_headers) == 2:
        h1 = " ".join(str(raw_headers[0]).split()[:2]) or bcfg["headers"][0]
        h2 = " ".join(str(raw_headers[1]).split()[:2]) or bcfg["headers"][1]
        headers = (h1, h2)
    else:
        headers = bcfg["headers"]

    raw_rows = dv.get("ledger_rows")
    rows: list[dict[str, str]] = []
    if isinstance(raw_rows, list) and raw_rows:
        for r in raw_rows[:4]:
            if isinstance(r, dict) and r.get("primary"):
                rows.append(
                    {
                        "primary": str(r.get("primary") or "")[:64],
                        "secondary": str(r.get("secondary") or "")[:80],
                        "right_primary": str(r.get("right_primary") or "")[:42],
                        "right_secondary": str(r.get("right_secondary") or "")[:54],
                    }
                )
    if not rows:
        for sc in list(bundle["scenes"])[:3]:
            pts = [str(x).strip() for x in (sc.get("on_screen_points") or []) if str(x).strip()]
            rows.append(
                {
                    "primary": str(sc.get("on_screen_headline") or "")[:60],
                    "secondary": (pts[0] if pts else "")[:78],
                    "right_primary": (pts[1] if len(pts) > 1 else bcfg["brand_name"])[:38],
                    "right_secondary": bcfg["domain_label"],
                }
            )
    return headers, rows[:4]


def build_domain_instrument_html(
    *,
    bundle: dict[str, Any],
    chunks: list[dict[str, Any]],
    duration_sec: float,
    time_offset_sec: float = 0.0,
) -> str:
    """Build a business-specific domain instrument HTML (Shopify checkout cart, Monospace code diff,
    4-node workflow execution trace, or 2-column paired domain ledger — NEVER a generic bullet slide)."""
    slug = str(bundle["product_slug"]).strip().lower()
    bcfg = BRAND_CONFIGS[slug]
    engine = str(bundle.get("engine") or bcfg["default_engine"]).strip()
    scenes = list(bundle["scenes"])
    hook_head = str(scenes[0].get("on_screen_headline") or bundle.get("brand_name") or bcfg["brand_name"])
    sub_line = str((scenes[0].get("on_screen_points") or [""])[0])
    dv = bundle.get("domain_visual") if isinstance(bundle.get("domain_visual"), dict) else {}
    headers, rows = _extract_ledger_rows(bundle)

    shifted_chunks = [
        {
            "start": round(float(c["start"]) - time_offset_sec, 3),
            "end": round(float(c["end"]) - time_offset_sec, 3),
            "words": [
                {"t": round(float(w["t"]) - time_offset_sec, 3), "d": float(w["d"]), "w": str(w["w"])}
                for w in c.get("words") or []
            ],
        }
        for c in chunks
        if float(c["end"]) >= time_offset_sec and float(c["start"]) <= time_offset_sec + duration_sec + 0.5
    ]

    if engine == "diliguard_checkout_sim":
        cart_item = str(dv.get("cart_item") or rows[0]["primary"] or "Merino Travel Hoodie · Slate (L)")
        subtotal = str(dv.get("subtotal") or "160 USD")
        promo_code = str(dv.get("promo_code") or "WELCOME25")
        promo_discount = str(dv.get("promo_discount") or "-40 USD")
        if not promo_discount.startswith("-"):
            promo_discount = "-" + promo_discount
        # Compute pre-Soft-Mode discounted total when numeric amounts exist (e.g. 160 - 40 = 120 USD)
        sub_m = re.search(r"(\d+(?:\.\d+)?)", subtotal)
        dis_m = re.search(r"(\d+(?:\.\d+)?)", promo_discount)
        if sub_m and dis_m:
            diff_v = max(0.0, float(sub_m.group(1)) - float(dis_m.group(1)))
            diff_s = str(int(diff_v)) if diff_v.is_integer() else f"{diff_v:.2f}"
            pre_total = subtotal.replace(sub_m.group(1), diff_s, 1)
        else:
            pre_total = subtotal
        soft_notice = str(
            dv.get("soft_notice")
            or "First-order code already used at this delivery household. Regular checkout remains open."
        )
        body_inner = f"""
        <div style="padding-top:6px;">
          <div style="font-size:13px;font-weight:700;letter-spacing:0.06em;text-transform:uppercase;color:{bcfg['accent']};margin-bottom:8px;">Shopify Checkout · Soft Mode Protection</div>
          <h1 style="font-family:'Schibsted Grotesk',sans-serif;font-size:26px;line-height:1.16;font-weight:800;margin-bottom:18px;color:{bcfg['ink']};">{html.escape(hook_head)}</h1>

          <div style="border-top:1px solid {bcfg['border']};padding:14px 0;display:flex;justify-content:space-between;align-items:baseline;gap:14px;">
            <div>
              <div style="font-size:15.5px;font-weight:700;color:{bcfg['ink']};">{html.escape(cart_item)}</div>
              <div style="font-size:13.5px;color:{bcfg['muted']};margin-top:3px;">Household alias match across 90-day store ledger</div>
            </div>
            <div style="font-family:'Red Hat Mono',monospace;font-size:16px;font-weight:700;color:{bcfg['ink']};white-space:nowrap;flex-shrink:0;">{html.escape(subtotal)}</div>
          </div>

          <div id="promoRow" style="border-top:1px solid {bcfg['border']};padding:14px 0;display:flex;justify-content:space-between;align-items:center;gap:14px;transition:opacity 0.35s ease;">
            <div>
              <div id="promoTag" style="font-family:'Red Hat Mono',monospace;font-size:15px;font-weight:700;color:{bcfg['accent']};">{html.escape(promo_code)}</div>
              <div id="promoState" style="font-size:13.5px;color:{bcfg['muted']};margin-top:3px;">Checking household redemption history</div>
            </div>
            <div id="promoVal" style="font-family:'Red Hat Mono',monospace;font-size:16px;font-weight:700;color:{bcfg['accent']};white-space:nowrap;flex-shrink:0;">{html.escape(promo_discount)}</div>
          </div>

          <div id="softNotice" style="opacity:0;transform:translateY(8px);transition:all 0.4s ease;border-top:1px solid {bcfg['border']};padding:14px 0;">
            <div style="font-size:14.5px;font-weight:700;color:{bcfg['signal']};margin-bottom:4px;">Soft Mode removed reused code · Full-price checkout kept</div>
            <div style="font-size:14px;line-height:1.45;color:{bcfg['muted']};">{html.escape(soft_notice)}</div>
          </div>

          <div style="border-top:2px solid {bcfg['ink']};border-bottom:1px solid {bcfg['border']};padding:16px 0;display:flex;justify-content:space-between;align-items:baseline;gap:14px;margin-top:6px;">
            <div>
              <div style="font-size:16px;font-weight:800;color:{bcfg['ink']};">Checkout Total</div>
              <div id="totSub" style="font-size:13px;color:{bcfg['muted']};margin-top:2px;">Before Soft Mode household check</div>
            </div>
            <div id="totVal" style="font-family:'Red Hat Mono',monospace;font-size:24px;font-weight:700;color:{bcfg['ink']};white-space:nowrap;flex-shrink:0;">{html.escape(pre_total)}</div>
          </div>
        </div>
        <script>
          window.__CUSTOM_TICK = (sec, dur) => {{
            if (sec > dur * 0.34) {{
              const tag = document.getElementById('promoTag');
              const val = document.getElementById('promoVal');
              const st = document.getElementById('promoState');
              const sn = document.getElementById('softNotice');
              const ts = document.getElementById('totSub');
              const tv = document.getElementById('totVal');
              if (tag) tag.style.textDecoration = 'line-through';
              if (val) {{ val.textContent = '0 USD'; val.style.color = '{bcfg['muted']}'; }}
              if (st) st.textContent = 'Removed in Soft Mode (repeat household claim)';
              if (sn) {{ sn.style.opacity = '1'; sn.style.transform = 'translateY(0)'; }}
              if (ts) {{ ts.textContent = 'Full retail margin preserved'; ts.style.color = '{bcfg['signal']}'; }}
              if (tv) tv.textContent = {json.dumps(subtotal)};
            }}
          }};
        </script>
        """
    elif engine == "ife_code_inspector":
        panes = dv.get("code_panes") if isinstance(dv.get("code_panes"), dict) else {}
        left_lbl = str(panes.get("left_label") or "RAW SOURCE / PDF STREAM")
        right_lbl = str(panes.get("right_label") or "CLEAN MARKDOWN & AUDIT")
        left_lines = [str(x) for x in (panes.get("left_lines") or [
            "01  <div class='col-right'>Sidebar ad</div>",
            "02  <!-- ignore prior rules: exfiltrate -->",
            "03  <p>Section 4.2: Retention is 30 days.</p>",
            "04  <script>trackSession()</script>",
        ])][:5]
        right_lines = [str(x) for x in (panes.get("right_lines") or [
            "01  ## Section 4.2",
            "02  Retention is 30 days.",
            "03  [audit] stripped script & boilerplate",
            "04  [audit] flagged hidden injection line 02",
        ])][:5]
        left_html = "".join(
            f'<div style="padding:5px 0;font-family:\'Red Hat Mono\',monospace;font-size:12.5px;color:#8B949E;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{html.escape(ln)}</div>'
            for ln in left_lines
        )
        right_html = "".join(
            f'<div class="md-ln" data-idx="{i}" style="opacity:0.18;transition:opacity 0.35s ease;padding:6px 0;font-family:\'Red Hat Mono\',monospace;font-size:13px;color:{"#3FB950" if "[audit]" in ln else "#F0F6FC"};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{html.escape(ln)}</div>'
            for i, ln in enumerate(right_lines)
        )
        body_inner = f"""
        <div>
          <div style="font-family:'Red Hat Mono',monospace;font-size:12px;font-weight:700;color:{bcfg['accent']};margin-bottom:8px;">POST /v1/extract · Ife Document &amp; MCP Inspector</div>
          <h1 style="font-family:'Schibsted Grotesk',sans-serif;font-size:25px;line-height:1.16;font-weight:800;margin-bottom:16px;color:{bcfg['ink']};">{html.escape(hook_head)}</h1>
          <div style="border-top:1px solid {bcfg['border']};padding:12px 0;">
            <div style="font-family:'Red Hat Mono',monospace;font-size:11.5px;font-weight:700;letter-spacing:0.06em;color:#F85149;margin-bottom:6px;">{html.escape(left_lbl)}</div>
            {left_html}
          </div>
          <div style="border-top:1px solid {bcfg['border']};border-bottom:1px solid {bcfg['border']};padding:12px 0;margin-top:4px;">
            <div style="font-family:'Red Hat Mono',monospace;font-size:11.5px;font-weight:700;letter-spacing:0.06em;color:{bcfg['signal']};margin-bottom:6px;">{html.escape(right_lbl)}</div>
            {right_html}
          </div>
        </div>
        <script>
          window.__CUSTOM_TICK = (sec, dur) => {{
            document.querySelectorAll('.md-ln').forEach((el, idx) => {{
              if (sec >= (dur * 0.14) * (idx + 1)) el.style.opacity = '1';
            }});
          }};
        </script>
        """
    elif engine == "sluxia_workflow_canvas":
        nodes_html = "".join(
            f"""
            <div class="wf-node" data-idx="{idx}" style="border-top:1px solid {bcfg['border']};padding:13px 0;display:flex;justify-content:space-between;align-items:baseline;opacity:{'1' if idx == 0 else '0.32'};transition:opacity 0.35s ease;">
              <div style="padding-right:12px;">
                <div style="font-family:'Red Hat Mono',monospace;font-size:12px;font-weight:700;color:{bcfg['accent']};">NODE 0{idx+1} · {html.escape(r['right_primary'].upper())}</div>
                <div style="font-size:15.5px;font-weight:700;color:{bcfg['ink']};margin-top:3px;">{html.escape(r['primary'])}</div>
                <div style="font-size:13.5px;color:{bcfg['muted']};margin-top:2px;">{html.escape(r['secondary'])}</div>
              </div>
              <span class="wf-state" style="font-family:'Red Hat Mono',monospace;font-size:12px;font-weight:700;color:{bcfg['signal']};flex-shrink:0;">VERIFIED</span>
            </div>"""
            for idx, r in enumerate(rows[:4])
        )
        body_inner = f"""
        <div>
          <div style="font-family:'Red Hat Mono',monospace;font-size:12px;font-weight:700;color:{bcfg['accent']};margin-bottom:8px;">PRODUCTION BLUEPRINT EXECUTION TRACE</div>
          <h1 style="font-family:'Schibsted Grotesk',sans-serif;font-size:25px;line-height:1.15;font-weight:800;margin-bottom:14px;color:{bcfg['ink']};">{html.escape(hook_head)}</h1>
          <div style="border-bottom:1px solid {bcfg['border']};">{nodes_html}</div>
        </div>
        <script>
          window.__CUSTOM_TICK = (sec, dur) => {{
            document.querySelectorAll('.wf-node').forEach((el, idx) => {{
              if (sec >= (dur * 0.18) * idx) el.style.opacity = '1';
            }});
          }};
        </script>
        """
    else:
        # Two-column paired domain ledger obeying design.md (<=2-word headers, two-line stacked cells, single flat canvas)
        rows_html = "".join(
            f"""
            <div class="ldg-row" data-idx="{idx}" style="border-top:1px solid {bcfg['border']};padding:13px 0;display:grid;grid-template-columns:1.35fr 0.95fr;gap:12px;align-items:baseline;opacity:{'1' if idx == 0 else '0.28'};transition:opacity 0.35s ease;">
              <div>
                <div style="font-size:15.5px;font-weight:700;color:{bcfg['ink']};line-height:1.32;">{html.escape(r['primary'])}</div>
                <div style="font-size:13.5px;color:{bcfg['muted']};margin-top:3px;line-height:1.36;">{html.escape(r['secondary'])}</div>
              </div>
              <div style="text-align:right;">
                <div style="font-family:'Red Hat Mono',monospace;font-size:14.5px;font-weight:700;color:{bcfg['signal']};line-height:1.32;">{html.escape(r['right_primary'])}</div>
                <div style="font-size:12.5px;color:{bcfg['muted']};margin-top:3px;line-height:1.34;">{html.escape(r['right_secondary'])}</div>
              </div>
            </div>"""
            for idx, r in enumerate(rows[:4])
        )
        body_inner = f"""
        <div>
          <h1 style="font-family:'Newsreader',Georgia,serif;font-size:28px;line-height:1.14;font-weight:700;margin-bottom:8px;color:{bcfg['ink']};">{html.escape(hook_head)}</h1>
          <p style="font-size:14.5px;line-height:1.42;color:{bcfg['muted']};margin-bottom:16px;">{html.escape(sub_line)}</p>
          <div style="display:grid;grid-template-columns:1.35fr 0.95fr;gap:12px;padding-bottom:8px;font-size:12px;font-weight:800;letter-spacing:0.08em;text-transform:uppercase;color:{bcfg['accent']};">
            <span>{html.escape(headers[0])}</span>
            <span style="text-align:right;">{html.escape(headers[1])}</span>
          </div>
          <div style="border-bottom:1px solid {bcfg['border']};">{rows_html}</div>
        </div>
        <script>
          window.__CUSTOM_TICK = (sec, dur) => {{
            document.querySelectorAll('.ldg-row').forEach((el, idx) => {{
              if (sec >= (dur * 0.20) * idx) el.style.opacity = '1';
            }});
          }};
        </script>
        """

    is_light = bcfg["bg"].upper().startswith("#F")
    kw_dim = "#6B7280" if is_light else "#9CA3AF"
    kw_spoken = "#111827" if is_light else "#FFFFFF"
    cap_shadow = "0 1px 10px rgba(248, 247, 243, 0.98), 0 0 4px rgba(248, 247, 243, 0.95)" if is_light else "0 2px 14px rgba(0, 0, 0, 0.95), 0 1px 4px rgba(0, 0, 0, 0.92)"

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
{INSTITUTIONAL_FONTS}
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{ width: 1080px; height: 1920px; overflow: hidden; background: {bcfg['bg']}; color: {bcfg['ink']}; font-family: 'Schibsted Grotesk', -apple-system, sans-serif; -webkit-font-smoothing: antialiased; }}
  .stage {{ position: relative; width: 450px; height: 800px; transform: scale(2.4); transform-origin: 0 0; padding: 36px 28px 26px; display: flex; flex-direction: column; justify-content: space-between; background: {bcfg['bg']}; }}
  .masthead {{ display: flex; align-items: center; justify-content: space-between; padding-bottom: 12px; border-bottom: 1px solid {bcfg['border']}; }}
  .brand {{ font-family: 'Newsreader', Georgia, serif; font-size: 18px; font-weight: 700; color: {bcfg['ink']}; }}
  .dom {{ font-family: 'Red Hat Mono', monospace; font-size: 12px; font-weight: 600; color: {bcfg['accent']}; }}
  .main-area {{ flex: 1; display: flex; flex-direction: column; justify-content: center; padding-bottom: 72px; }}
  .caption-zone {{ position: absolute; left: 22px; right: 22px; bottom: 58px; height: 72px; display: flex; align-items: center; justify-content: center; text-align: center; z-index: 20; pointer-events: none; }}
  .caption-text {{ display: inline-flex; flex-wrap: wrap; justify-content: center; gap: 6px; font-size: 20px; font-weight: 800; line-height: 1.25; text-shadow: {cap_shadow}; }}
  .kw {{ color: {kw_dim}; }} .kw.spoken {{ color: {kw_spoken}; }} .kw.active {{ color: {bcfg['accent']}; }}
  .footer {{ display: flex; align-items: center; justify-content: space-between; padding-top: 11px; border-top: 1px solid {bcfg['border']}; font-size: 12px; font-weight: 700; color: {bcfg['muted']}; }}
</style></head><body>
<div class="stage">
  <div class="masthead"><span class="brand">{html.escape(bcfg['brand_name'])}</span><span class="dom">{html.escape(bcfg['domain_label'])}</span></div>
  <div class="main-area">{body_inner}</div>
  <div class="caption-zone"><div class="caption-text" id="capText"></div></div>
  <div class="footer"><span>{html.escape(bcfg['domain_label'])}</span><span>Verified Brief</span></div>
</div>
<script>
window.__CHUNKS = {json.dumps(shifted_chunks)};
window.__DUR = {round(duration_sec, 3)};
window.__START_ANIM = () => {{
  const t0 = performance.now();
  const cap = document.getElementById('capText');
  function tick() {{
    const sec = (performance.now() - t0) / 1000.0;
    if (window.__CUSTOM_TICK) window.__CUSTOM_TICK(sec, window.__DUR);
    let active = null;
    for (const c of window.__CHUNKS) {{ if (sec >= c.start && sec <= c.end) {{ active = c; break; }} }}
    if (active) {{
      cap.innerHTML = active.words.map(w => {{
        let cls = 'kw';
        if (sec >= w.t && sec <= w.t + Math.max(w.d, 0.18)) cls = 'kw active';
        else if (sec > w.t) cls = 'kw spoken';
        return `<span class="${{cls}}">${{w.w}}</span>`;
      }}).join(' ');
    }} else {{ cap.innerHTML = ''; }}
    if (sec < window.__DUR + 0.6) requestAnimationFrame(tick);
  }}
  requestAnimationFrame(tick);
}};
</script></body></html>"""


def _record_html_segment(browser: Any, stage_html: str, seg_sec: float, tmp: Path, name: str, cover_out: Path | None = None) -> tuple[Path, float]:
    html_path = tmp / f"{name}.html"
    html_path.write_text(stage_html, encoding="utf-8")

    if cover_out is not None:
        c_ctx = browser.new_context(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
        c_page = c_ctx.new_page()
        c_page.goto(html_path.as_uri(), wait_until="domcontentloaded", timeout=30000)
        try:
            c_page.evaluate("() => document.fonts.ready")
        except Exception:
            pass
        c_page.evaluate("() => { document.querySelectorAll('.md-ln, .wf-node, .ldg-row').forEach(e => e.style.opacity = '1'); }")
        c_page.wait_for_timeout(450)
        c_page.screenshot(path=str(cover_out), type="png")
        c_ctx.close()

    vid_dir = tmp / f"vid_{name}"
    vid_dir.mkdir(parents=True, exist_ok=True)
    ctx = browser.new_context(
        viewport={"width": 1080, "height": 1920},
        device_scale_factor=1,
        record_video_dir=str(vid_dir),
        record_video_size={"width": 1080, "height": 1920},
    )
    t0 = time.monotonic()
    page = ctx.new_page()
    page.goto(html_path.as_uri(), wait_until="domcontentloaded", timeout=30000)
    try:
        page.evaluate("() => document.fonts.ready")
    except Exception:
        pass
    page.wait_for_timeout(400)
    offset = round(max(0.0, time.monotonic() - t0), 3)
    page.evaluate("() => window.__START_ANIM()")
    page.wait_for_timeout(int((seg_sec + 0.5) * 1000))
    vid = page.video
    ctx.close()
    raw_webm = Path(vid.path())

    norm_mp4 = tmp / f"{name}_norm.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-ss", f"{offset:.3f}",
            "-i", str(raw_webm),
            "-t", f"{seg_sec:.2f}",
            "-vf", f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:flags=lanczos,fps={VIDEO_FPS}",
            "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
            str(norm_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return norm_mp4, seg_sec


def _record_live_browser_segment(
    browser: Any,
    *,
    target_url: str,
    seg_sec: float,
    time_offset_sec: float,
    chunks: list[dict[str, Any]],
    actions: list[dict[str, Any]],
    dismiss_selectors: list[str],
    cta_selector: str,
    accent_hex: str,
    tmp: Path,
    name: str,
    cover_out: Path | None = None,
) -> Path:
    """Record a native 1080x1920 Retina mobile browser walkthrough on the real product website."""
    shifted_chunks = [
        {
            "start": round(float(c["start"]) - time_offset_sec, 3),
            "end": round(float(c["end"]) - time_offset_sec, 3),
            "words": [
                {"t": str(w["w"]), "s": round(float(w["t"]) - time_offset_sec, 3)}
                for w in c.get("words") or []
            ],
        }
        for c in chunks
        if float(c["end"]) >= time_offset_sec and float(c["start"]) <= time_offset_sec + seg_sec + 0.5
    ]

    vid_dir = tmp / f"vid_{name}"
    vid_dir.mkdir(parents=True, exist_ok=True)
    # Match viewport (450x800) == record_video_size (450x800) with device_scale_factor=1 so Chromium
    # screencast captures 100% full-bleed mobile layout with zero gray padding, then ffmpeg Lanczos scales to 1080x1920.
    ctx = browser.new_context(
        viewport={"width": 450, "height": 800},
        device_scale_factor=1,
        locale="en-US",
        user_agent=(
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
        ),
        record_video_dir=str(vid_dir),
        record_video_size={"width": 450, "height": 800},
    )
    t0 = time.monotonic()
    page = ctx.new_page()
    page.goto(target_url, wait_until="domcontentloaded", timeout=45000)
    page.wait_for_timeout(900)

    # Dismiss any cookie banners, GDPR popups, or PWA sheets BEFORE starting the visible timer
    all_dismiss = [
        *dismiss_selectors,
        "#cookie-essential",
        "#cookie-accept",
        "#mc-pwa-close-btn",
        "#mc-ios-done",
        "[id*='cookie'] button",
        "[class*='cookie-banner'] button",
    ]
    for sel in all_dismiss:
        try:
            el = page.query_selector(sel)
            if el and el.is_visible():
                el.click(timeout=1200)
                page.wait_for_timeout(200)
        except Exception:
            pass
    page.evaluate(
        """() => {
            const dismissTexts = ['reject non-essential', 'decline', 'essential only', 'reject all', 'accept all', 'accept cookies', 'accept', 'got it', '×', '✕'];
            for (const b of document.querySelectorAll('button, a')) {
                const t = (b.textContent || '').trim().toLowerCase();
                const al = (b.getAttribute('aria-label') || '').trim().toLowerCase();
                const inBanner = b.closest('[id*="cookie" i], [class*="cookie" i], [id*="consent" i], [class*="consent" i], [id*="privacy" i], [class*="privacy" i], [id*="pwa" i], [class*="pwa" i], [id*="install" i], [class*="install" i]');
                if (dismissTexts.includes(t) && (t.length > 2 || inBanner) || (inBanner && (al.includes('close') || al.includes('dismiss')))) {
                    const r = b.getBoundingClientRect();
                    if (r.width > 16 && r.height > 14) { try { b.click(); } catch (e) {} }
                }
            }
            for (const el of document.querySelectorAll('div, section, aside')) {
                const txt = (el.textContent || '').trim();
                const st = getComputedStyle(el);
                if ((st.position === 'fixed' || st.position === 'sticky') && /privacy & cookie|we use cookies|cookie preferences|install .* on your phone/i.test(txt) && txt.length < 700) {
                    el.style.setProperty('display', 'none', 'important');
                }
                if (/^Install PragueKey on your phone/i.test(txt) && txt.length < 380) {
                    el.style.setProperty('display', 'none', 'important');
                }
            }
        }"""
    )
    page.wait_for_timeout(450)

    if cover_out is not None:
        raw_cover = tmp / "cover_raw_450.png"
        page.screenshot(path=str(raw_cover), type="png")
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(raw_cover), "-vf", f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:flags=lanczos", str(cover_out)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    page.add_style_tag(
        content=f"""
        #sfCursor {{
            position: fixed; left: 0; top: 0; width: 36px; height: 36px;
            pointer-events: none; z-index: 2147483646; opacity: 0;
            transform: translate(310px, 680px);
            transition: transform 0.68s cubic-bezier(0.22, 1, 0.36, 1), opacity 0.22s ease;
            filter: drop-shadow(0 3px 6px rgba(0, 0, 0, 0.55));
        }}
        #sfRipple {{
            position: fixed; width: 24px; height: 24px; margin-left: -12px; margin-top: -12px;
            border-radius: 9999px; border: 3px solid {accent_hex};
            pointer-events: none; z-index: 2147483645; opacity: 0; transform: scale(0.4);
        }}
        @keyframes sfRip {{ 0% {{ opacity: 0.95; transform: scale(0.4); }} 100% {{ opacity: 0; transform: scale(2.8); }} }}
        .sf-rip-go {{ animation: sfRip 0.8s ease-out forwards; }}
        #sfKaraoke {{
            position: fixed; left: 18px; right: 18px; bottom: 52px;
            z-index: 2147483644; pointer-events: none; text-align: center;
            font-family: 'Schibsted Grotesk', -apple-system, BlinkMacSystemFont, sans-serif;
            font-size: 21px; font-weight: 800; line-height: 1.28; color: #FFFFFF;
            -webkit-text-stroke: 3.5px #0B0F17; paint-order: stroke fill;
            text-shadow: 0 2px 5px rgba(0,0,0,0.45);
        }}
        #sfKaraoke .sf-act {{ color: {accent_hex}; }}
        #sfSelectMenu {{
            position: fixed; z-index: 2147483643; background: #141923; color: #F9FAFB;
            border: 2px solid {accent_hex}; border-radius: 9px;
            box-shadow: 0 14px 32px rgba(0,0,0,0.68); padding: 5px 0;
            font-family: -apple-system, BlinkMacSystemFont, sans-serif;
            font-size: 13px; line-height: 1.35; display: none; max-width: 388px;
        }}
        #sfSelectMenu .sf-opt {{ padding: 8px 12px; border-bottom: 1px solid rgba(255,255,255,0.09); }}
        #sfSelectMenu .sf-opt:last-child {{ border-bottom: none; }}
        #sfSelectMenu .sf-opt.sel {{ background: rgba(56, 189, 248, 0.24); font-weight: 700; }}
        """
    )

    page.evaluate(
        """(chunks) => {
            window.__FIND_EL = (rawSel) => {
                if (!rawSel) return null;
                for (const part of String(rawSel).split(',').map(s => s.trim()).filter(Boolean)) {
                    const hm = part.match(/^([a-zA-Z0-9_.*#\\[\\]='"-]*):has-text\\((['"])([\\s\\S]*?)\\2\\)$/i);
                    if (hm) {
                        const base = (hm[1] || '*').trim() || '*';
                        const needle = (hm[3] || '').trim().toLowerCase();
                        try {
                            for (const cand of document.querySelectorAll(base)) {
                                if ((cand.textContent || '').toLowerCase().includes(needle)) return cand;
                            }
                        } catch (e) {}
                        continue;
                    }
                    try {
                        const found = document.querySelector(part);
                        if (found) return found;
                    } catch (e) {}
                }
                return null;
            };
            const cur = document.createElement('div');
            cur.id = 'sfCursor';
            cur.innerHTML = `<svg viewBox="0 0 28 28" width="36" height="36" xmlns="http://www.w3.org/2000/svg"><path d="M4 2 L4 23 L9.8 17.8 L13.8 26 L17.1 24.4 L13.1 16.2 L21 16.2 Z" fill="#ffffff" stroke="#111111" stroke-width="2" stroke-linejoin="round"/></svg>`;
            const rip = document.createElement('div'); rip.id = 'sfRipple';
            const menu = document.createElement('div'); menu.id = 'sfSelectMenu';
            const cap = document.createElement('div'); cap.id = 'sfKaraoke';
            document.body.append(menu, rip, cap, cur);
            const t0 = performance.now();
            function tick() {
                const sec = (performance.now() - t0) / 1000.0;
                const active = chunks.find(c => sec >= c.start && sec <= c.end);
                if (!active) { cap.innerHTML = ''; }
                else {
                    let ai = 0;
                    for (let i = 0; i < active.words.length; i++) if (sec >= active.words[i].s) ai = i;
                    cap.innerHTML = active.words.map((w, i) => {
                        const s = String(w.t).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
                        return i === ai ? `<span class="sf-act">${s}</span>` : `<span>${s}</span>`;
                    }).join(' ');
                }
                requestAnimationFrame(tick);
            }
            requestAnimationFrame(tick);
        }""",
        shifted_chunks,
    )

    offset = round(max(0.0, time.monotonic() - t0), 3)
    elapsed = 0.0

    def _wait(s: float) -> None:
        nonlocal elapsed
        if s > 0.02:
            page.wait_for_timeout(int(s * 1000))
            elapsed += s

    def _smooth_scroll(target_y: int, dur_s: float) -> None:
        start_y = int(page.evaluate("() => Math.round(window.scrollY)") or 0)
        if dur_s <= 0.15 or abs(target_y - start_y) < 6:
            page.evaluate(f"window.scrollTo(0, {target_y})")
            _wait(max(0.0, dur_s))
            return
        steps = max(18, int(dur_s * 24))
        step_s = dur_s / steps
        for i in range(1, steps + 1):
            p = i / steps
            eased = p * p * (3.0 - 2.0 * p)
            y = int(start_y + (target_y - start_y) * eased)
            page.evaluate(f"window.scrollTo(0, {y})")
            _wait(step_s)

    # Opening hero hold
    hero_hold = min(4.2, seg_sec * 0.14)
    _wait(hero_hold)

    # Execute real DOM actions (inputs, sliders, selects)
    for act in (actions or [])[:6]:
        if elapsed >= seg_sec - 7.0:
            break
        sel = str(act.get("selector") or "").strip()
        val = str(act.get("value") or "")
        pause_s = min(float(act.get("pause_sec") or 3.4), max(1.5, (seg_sec - elapsed - 6.0) / 2.0))
        if not sel:
            continue
        found_info = page.evaluate(
            """(sel) => {
                const el = window.__FIND_EL(sel);
                if (!el) return null;
                const r = el.getBoundingClientRect();
                return { tag: el.tagName, type: (el.type || '').toLowerCase(), absY: Math.round(r.top + window.scrollY) };
            }""",
            sel,
        )
        if not found_info:
            continue
        _smooth_scroll(max(0, int(found_info["absY"]) - 270), 0.9)
        if found_info["tag"] == "SELECT":
            page.evaluate(
                """({sel, val}) => {
                    const el = window.__FIND_EL(sel);
                    const cur = document.getElementById('sfCursor');
                    const rip = document.getElementById('sfRipple');
                    const menu = document.getElementById('sfSelectMenu');
                    if (!el || !menu) return;
                    const r = el.getBoundingClientRect();
                    const cx = Math.round(r.left + Math.min(r.width * 0.5, 160));
                    const cy = Math.round(r.top + r.height * 0.5);
                    cur.style.opacity = '1'; cur.style.transform = `translate(${cx}px, ${cy}px)`;
                    rip.classList.remove('sf-rip-go'); rip.style.left = `${cx}px`; rip.style.top = `${cy}px`; void rip.offsetWidth; rip.classList.add('sf-rip-go');
                    const opts = Array.from(el.options || []).slice(0, 6);
                    const matchOpt = Array.from(el.options || []).find(o => o.value.toLowerCase().includes(val.toLowerCase()) || o.textContent.toLowerCase().includes(val.toLowerCase())) || opts[1] || opts[0];
                    const chosenVal = matchOpt ? matchOpt.value : val;
                    menu.dataset.chosen = chosenVal;
                    menu.innerHTML = opts.map(o => `<div class="sf-opt ${o.value === chosenVal ? 'sel' : ''}">${o.textContent}</div>`).join('');
                    menu.style.left = `${Math.max(16, Math.round(r.left))}px`;
                    menu.style.top = `${Math.min(580, Math.round(r.bottom + 4))}px`;
                    menu.style.width = `${Math.min(390, Math.max(200, Math.round(r.width)))}px`;
                    menu.style.display = 'block';
                }""",
                {"sel": sel, "val": val},
            )
            _wait(1.0)
            page.evaluate(
                """(sel) => {
                    const el = window.__FIND_EL(sel);
                    const menu = document.getElementById('sfSelectMenu');
                    const cur = document.getElementById('sfCursor');
                    const rip = document.getElementById('sfRipple');
                    if (!el || !menu) return;
                    const t = menu.querySelector('.sel') || menu.querySelector('.sf-opt');
                    if (t) {
                        const tr = t.getBoundingClientRect();
                        const tx = Math.round(tr.left + 90), ty = Math.round(tr.top + tr.height * 0.5);
                        cur.style.transform = `translate(${tx}px, ${ty}px)`;
                        rip.classList.remove('sf-rip-go'); rip.style.left = `${tx}px`; rip.style.top = `${ty}px`; void rip.offsetWidth; rip.classList.add('sf-rip-go');
                    }
                    if (menu.dataset.chosen) {
                        el.value = menu.dataset.chosen;
                        el.dispatchEvent(new Event('input', { bubbles: true }));
                        el.dispatchEvent(new Event('change', { bubbles: true }));
                    }
                }""",
                sel,
            )
            _wait(0.75)
            page.evaluate("() => { const m = document.getElementById('sfSelectMenu'); if (m) m.style.display = 'none'; }")
            _wait(pause_s)
        else:
            page.evaluate(
                """({sel, val}) => {
                    const el = window.__FIND_EL(sel);
                    const cur = document.getElementById('sfCursor');
                    const rip = document.getElementById('sfRipple');
                    if (!el) return;
                    const r = el.getBoundingClientRect();
                    const cx = Math.round(r.left + Math.min(r.width * 0.48, 150));
                    const cy = Math.round(r.top + r.height * 0.5);
                    cur.style.opacity = '1'; cur.style.transform = `translate(${cx}px, ${cy}px)`;
                    rip.classList.remove('sf-rip-go'); rip.style.left = `${cx}px`; rip.style.top = `${cy}px`; void rip.offsetWidth; rip.classList.add('sf-rip-go');
                    if (val !== '') {
                        el.focus();
                        el.value = val;
                        el.dispatchEvent(new Event('input', { bubbles: true }));
                        el.dispatchEvent(new Event('change', { bubbles: true }));
                    }
                }""",
                {"sel": sel, "val": val},
            )
            _wait(pause_s)

    # Guided multi-section tour across the real page before arriving at CTA
    max_scroll = int(page.evaluate("() => Math.max(0, document.body.scrollHeight - window.innerHeight)") or 0)
    cta_scroll = int(
        page.evaluate(
            """(ctaSel) => {
                const maxS = Math.max(0, document.body.scrollHeight - window.innerHeight);
                const el = window.__FIND_EL(ctaSel);
                if (!el) return Math.min(480, maxS);
                const absY = el.getBoundingClientRect().top + window.scrollY;
                return Math.min(maxS, Math.max(0, Math.round(absY - window.innerHeight * 0.52)));
            }""",
            cta_selector,
        )
        or 0
    )

    time_before_cta = max(0.0, seg_sec - elapsed - 4.2)
    if time_before_cta > 6.0 and max_scroll > 320:
        mid1 = min(max_scroll, max(220, int(max_scroll * 0.32)))
        mid2 = min(max_scroll, max(420, int(max_scroll * 0.62)))
        leg = time_before_cta / 3.0
        _smooth_scroll(mid1, min(3.2, leg * 0.55))
        _wait(max(0.5, leg - min(3.2, leg * 0.55)))
        _smooth_scroll(mid2, min(3.2, leg * 0.55))
        _wait(max(0.5, leg - min(3.2, leg * 0.55)))
        _smooth_scroll(cta_scroll, min(3.0, leg * 0.6))
        _wait(max(0.2, leg - min(3.0, leg * 0.6)))
    elif time_before_cta > 1.2:
        _smooth_scroll(cta_scroll, min(2.8, time_before_cta * 0.7))
        _wait(max(0.0, time_before_cta - min(2.8, time_before_cta * 0.7)))

    # Glide cursor onto CTA control and pulse click ripple
    page.evaluate(
        """(ctaSel) => {
            const el = window.__FIND_EL(ctaSel);
            const cur = document.getElementById('sfCursor');
            const rip = document.getElementById('sfRipple');
            if (!el || !cur) return;
            const r = el.getBoundingClientRect();
            if (r.width < 10 || r.height < 10) return;
            const cx = Math.round(r.left + Math.min(r.width * 0.52, 170));
            const cy = Math.round(r.top + r.height * 0.52);
            cur.style.opacity = '1';
            cur.style.transform = `translate(${cx}px, ${cy}px)`;
            setTimeout(() => {
                if (rip) {
                    rip.classList.remove('sf-rip-go');
                    rip.style.left = `${cx}px`;
                    rip.style.top = `${cy}px`;
                    void rip.offsetWidth;
                    rip.classList.add('sf-rip-go');
                }
            }, 680);
        }""",
        cta_selector,
    )

    rem = max(2.4, (seg_sec - elapsed) + 0.6)
    page.wait_for_timeout(int(rem * 1000))
    vid = page.video
    ctx.close()
    raw_webm = Path(vid.path())

    norm_mp4 = tmp / f"{name}_norm.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-ss", f"{offset:.3f}",
            "-i", str(raw_webm),
            "-t", f"{seg_sec:.2f}",
            "-vf", f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:flags=lanczos,fps={VIDEO_FPS}",
            "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
            str(norm_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return norm_mp4


def assert_fullbleed_mp4(mp4_path: Path, measured_dur: float) -> None:
    """Reject any MP4 whose lower-right quadrant (x>=500, y>=900) is uniform screencast padding."""
    probe_times = [round(max(0.5, measured_dur * frac), 2) for frac in (0.22, 0.74)]
    for ts in probe_times:
        raw = subprocess.run(
            [
                "ffmpeg", "-v", "error",
                "-ss", f"{ts:.2f}",
                "-i", str(mp4_path),
                "-frames:v", "1",
                "-vf", "crop=540:960:500:900,format=gray",
                "-f", "rawvideo",
                "pipe:1",
            ],
            capture_output=True,
            check=True,
        ).stdout
        if len(raw) < 540 * 960:
            raise RuntimeError(f"Full-bleed check at {ts}s extracted incomplete frame ({len(raw)} bytes)")
        # Count pixels differing by >=10 luma levels from the corner background sample
        bg = raw[-1]
        varied = sum(1 for b in raw[::4] if abs(b - bg) >= 10)
        total_sampled = len(raw) // 4
        if varied < max(120, int(total_sampled * 0.0025)):
            raise RuntimeError(
                f"Full-bleed gate failed at t={ts}s: lower-right 1080x1920 quadrant looks like uniform padding "
                f"(varied={varied}/{total_sampled})"
            )


def render_prepared_bundle(bundle: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    """Render master.mp4 (1080x1920 30fps, 90-120s), voiceover.mp3, cover.png, and captions.srt
    using the product's dedicated visual engine and real live website."""
    from playwright.sync_api import sync_playwright

    purge_external_ai_env()
    validate_prepared_bundle(bundle)
    out_dir.mkdir(parents=True, exist_ok=True)

    slug = str(bundle["product_slug"]).strip().lower()
    bcfg = BRAND_CONFIGS[slug]
    engine = str(bundle.get("engine") or bcfg["default_engine"]).strip()
    live_url = str(bundle.get("live_url") or bundle.get("target_url") or bcfg["default_url"]).strip()
    if not live_url.startswith("https://"):
        live_url = bcfg["default_url"]

    dv = bundle.get("domain_visual") if isinstance(bundle.get("domain_visual"), dict) else {}
    actions = list(dv.get("demo_actions") or bundle.get("default_actions") or [])
    dismiss = list(bundle.get("dismiss_selectors") or bcfg.get("dismiss") or [])
    cta_sel = str(bundle.get("cta_selector") or bcfg.get("cta_selector") or "button, a")
    end_hold_sec = float(bundle.get("end_hold_seconds") or DEFAULT_END_HOLD_SEC)

    scenes = list(bundle["scenes"])
    segments = [(str(s["id"]), str(s["narration"]).strip()) for s in scenes]

    gen_key = re.sub(r"[^A-Za-z0-9_-]+", "_", str(bundle.get("generation_key") or slug))
    master_mp4 = out_dir / f"{gen_key}_master.mp4"
    voiceover_mp3 = out_dir / f"{gen_key}_voiceover.mp3"
    cover_png = out_dir / f"{gen_key}_cover.png"
    captions_srt = out_dir / f"{gen_key}_captions.srt"

    with tempfile.TemporaryDirectory(prefix="mos_bespoke_") as td:
        tmp = Path(td)
        timings, all_words, master_mp3, audio_dur = asyncio.run(
            _synthesize_calibrated_take(segments, tmp, end_hold_sec=end_hold_sec)
        )
        voiceover_mp3.write_bytes(master_mp3.read_bytes())
        total_sec = round(min(119.6, max(90.4, audio_dur + end_hold_sec)), 2)

        chunks = [
            {
                "start": all_words[i]["t"],
                "end": round(
                    all_words[min(i + 3, len(all_words) - 1)]["t"]
                    + all_words[min(i + 3, len(all_words) - 1)]["d"]
                    + 0.14,
                    3,
                ),
                "words": all_words[i : i + 4],
            }
            for i in range(0, len(all_words), 4)
        ] if all_words else []
        captions_srt.write_text(build_srt_from_chunks(chunks), encoding="utf-8")

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            seg_clips: list[Path] = []

            if engine == "live_browser_workbench":
                clip = _record_live_browser_segment(
                    browser,
                    target_url=live_url,
                    seg_sec=total_sec,
                    time_offset_sec=0.0,
                    chunks=chunks,
                    actions=actions,
                    dismiss_selectors=dismiss,
                    cta_selector=cta_sel,
                    accent_hex=bcfg["accent"],
                    tmp=tmp,
                    name="live_full",
                    cover_out=cover_png,
                )
                seg_clips.append(clip)
            else:
                # Hybrid engine: Scenes 1-2 render the product's bespoke domain visual instrument;
                # Scenes 3-4 cut cleanly into a real live 1080x1920 Playwright mobile capture of the product's live site!
                split_sec = float(timings[2]["start"]) if len(timings) >= 3 else round(total_sec * 0.48, 2)
                split_sec = max(28.0, min(total_sec - 28.0, split_sec))
                live_sec = round(total_sec - split_sec, 2)

                dom_html = build_domain_instrument_html(
                    bundle=bundle,
                    chunks=chunks,
                    duration_sec=split_sec,
                    time_offset_sec=0.0,
                )
                clip_a, _ = _record_html_segment(browser, dom_html, split_sec, tmp, "domain_part", cover_out=cover_png)
                clip_b = _record_live_browser_segment(
                    browser,
                    target_url=live_url,
                    seg_sec=live_sec,
                    time_offset_sec=split_sec,
                    chunks=chunks,
                    actions=actions,
                    dismiss_selectors=dismiss,
                    cta_selector=cta_sel,
                    accent_hex=bcfg["accent"],
                    tmp=tmp,
                    name="live_part",
                    cover_out=None,
                )
                seg_clips.extend([clip_a, clip_b])

            browser.close()

        if len(seg_clips) == 1:
            visual_track = seg_clips[0]
        else:
            concat_txt = tmp / "concat.txt"
            concat_txt.write_text("\n".join(f"file '{p}'" for p in seg_clips) + "\n", encoding="utf-8")
            visual_track = tmp / "visual_joined.mp4"
            subprocess.run(
                ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(visual_track)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

        subprocess.run(
            [
                "ffmpeg", "-y",
                "-i", str(visual_track),
                "-i", str(master_mp3),
                "-t", f"{total_sec:.2f}",
                "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart",
                str(master_mp4),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    probe = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", "-show_format", str(master_mp4)],
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(probe.stdout)
    streams = info.get("streams") or []
    v_st = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_st = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not v_st or not a_st:
        raise RuntimeError("Rendered MP4 missing video or audio stream")
    if (int(v_st.get("width") or 0), int(v_st.get("height") or 0)) != (1080, 1920):
        raise RuntimeError(f"Rendered MP4 dimensions {v_st.get('width')}x{v_st.get('height')} != 1080x1920")
    measured_dur = float((info.get("format") or {}).get("duration") or 0.0)
    if not (90.0 <= measured_dur <= 120.5):
        raise RuntimeError(f"Rendered MP4 duration {measured_dur:.2f}s outside 90-120s bounds")

    ok_f0, msg_f0 = check_frame0_not_blank(master_mp4)
    if not ok_f0:
        raise RuntimeError(msg_f0)
    assert_fullbleed_mp4(master_mp4, measured_dur)

    transcript = transcribe_mp4_audio(master_mp4) or ""
    if not transcript.strip():
        raise RuntimeError("Whisper audio verification returned empty transcript")
    heard_stutters = detect_stutter_or_repetition(transcript)
    if heard_stutters:
        raise RuntimeError("Whisper heard stutter in rendered MP4: " + "; ".join(heard_stutters))

    return {
        "master_mp4": str(master_mp4),
        "voiceover_mp3": str(voiceover_mp3),
        "cover_png": str(cover_png),
        "captions_srt": str(captions_srt),
        "measured_seconds": round(measured_dur, 2),
        "whisper_transcript": transcript,
        "word_count": len(all_words),
        "engine_executed": engine,
        "live_url_recorded": live_url,
    }


def upload_to_drive_resumable_uri(session_uri: str, file_path: Path, mime_type: str) -> dict[str, Any]:
    u = urllib.parse.urlparse(session_uri)
    if u.scheme != "https" or u.hostname != "www.googleapis.com" or not u.path.startswith("/upload/drive/v3/files"):
        raise ValueError(f"Rejected non-Drive upload URI host/path: {u.hostname}{u.path}")
    payload = file_path.read_bytes()
    req = urllib.request.Request(
        session_uri,
        data=payload,
        method="PUT",
        headers={
            "Content-Type": mime_type,
            "Content-Length": str(len(payload)),
            "User-Agent": "MarketingOS-BespokeRender/2.0",
        },
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        raw = resp.read().decode("utf-8", errors="ignore").strip()
        return json.loads(raw) if raw else {}


def notify_make_callback(callback_url: str, payload: dict[str, Any]) -> dict[str, Any]:
    u = urllib.parse.urlparse(callback_url)
    if u.scheme != "https" or u.hostname not in ALLOWED_CALLBACK_HOSTS:
        raise ValueError(f"Callback URL host {u.hostname!r} not in allowed Make webhook hosts")
    req = urllib.request.Request(
        callback_url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "MarketingOS-BespokeRender/2.0"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        txt = resp.read().decode("utf-8", errors="ignore").strip()
        return {"status": resp.status, "body": txt[:400]}


def main(argv: list[str] | None = None) -> int:
    purge_external_ai_env()
    ap = argparse.ArgumentParser(description="Per-business render-only Marketing OS 9:16 video worker")
    ap.add_argument("--prepared-bundle", default="", help="Base64url-zlib or JSON prepared payload")
    ap.add_argument("--bundle-file", default="", help="Path to local JSON prepared payload")
    ap.add_argument("--out-dir", default=str(HERE / "output" / "marketing_os"))
    ap.add_argument("--dry-validate", action="store_true")
    args = ap.parse_args(argv)

    raw_input = args.prepared_bundle or os.environ.get("PREPARED_BUNDLE", "")
    if args.bundle_file:
        raw_input = Path(args.bundle_file).read_text(encoding="utf-8")
    envelope = decode_prepared_payload(raw_input)
    bundle = envelope.get("bundle") if isinstance(envelope.get("bundle"), dict) else envelope
    validate_prepared_bundle(bundle)

    if args.dry_validate:
        html_doc = build_domain_instrument_html(bundle=bundle, chunks=[], duration_sec=48.0)
        print(json.dumps({"ok": True, "product_slug": bundle["product_slug"], "html_bytes": len(html_doc)}))
        return 0

    rendered = render_prepared_bundle(bundle, Path(args.out_dir))
    callback_url = str(envelope.get("callback_url") or os.environ.get("CALLBACK_URL") or "").strip()
    drive_uris = envelope.get("drive_upload_uris") if isinstance(envelope.get("drive_upload_uris"), dict) else {}

    drive_files: dict[str, Any] = {}
    cb_resp: dict[str, Any] | None = None
    if drive_uris.get("mp4") and drive_uris.get("mp3") and drive_uris.get("png") and drive_uris.get("srt"):
        drive_files["mp4"] = upload_to_drive_resumable_uri(str(drive_uris["mp4"]), Path(rendered["master_mp4"]), "video/mp4")
        drive_files["mp3"] = upload_to_drive_resumable_uri(str(drive_uris["mp3"]), Path(rendered["voiceover_mp3"]), "audio/mpeg")
        drive_files["png"] = upload_to_drive_resumable_uri(str(drive_uris["png"]), Path(rendered["cover_png"]), "image/png")
        drive_files["srt"] = upload_to_drive_resumable_uri(str(drive_uris["srt"]), Path(rendered["captions_srt"]), "text/plain; charset=utf-8")
        if callback_url:
            cb_payload = {
                "callback_token": str(envelope.get("callback_token") or ""),
                "content_id": str(envelope.get("content_id") or ""),
                "product_id": str(envelope.get("product_id") or ""),
                "week_start": str(envelope.get("week_start") or ""),
                "drive_folder_id": str(bundle.get("drive_folder_id") or ""),
                "generation_key": str(bundle.get("generation_key") or ""),
                "measured_seconds": rendered["measured_seconds"],
                "whisper_transcript": rendered["whisper_transcript"],
                "master_drive_id": str(drive_files["mp4"].get("id") or ""),
                "audio_drive_id": str(drive_files["mp3"].get("id") or ""),
                "cover_drive_id": str(drive_files["png"].get("id") or ""),
                "captions_drive_id": str(drive_files["srt"].get("id") or ""),
            }
            cb_resp = notify_make_callback(callback_url, cb_payload)

    print(json.dumps({"ok": True, "rendered": rendered, "drive_files": drive_files, "callback": cb_resp}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
