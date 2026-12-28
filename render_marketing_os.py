#!/usr/bin/env python3
"""Render-only cloud worker for Marketing OS 9:16 vertical videos (Zero external LLM calls).

Accepts ONLY a pre-approved 4-scene JSON bundle prepared and audited by Make AI:
  - Enforces `render_only == True`, `accept_prepared_script_only == True`, `renderer_ai_calls_allowed == False`
  - Purges external LLM keys from process environment (`GEMINI_API_KEY`, `GROQ_API_KEY`, etc.)
  - Supports all 14 Marketing OS brands with flat-canvas typography (Newsreader + Plus Jakarta Sans),
    borderless 3-4 word synced captions, zero floating chapter pills, visible CTA cursor + click ripple,
    and 2.25s trailing hold
  - Synthesizes single-take voiceover (`en-CA-LiamNeural`, matching Cada's Canadian male profile) calibrated
    to land inside 90.0-120.0s total MP4 duration, mastered to -14 LUFS
  - Renders 1080x1920 30fps H.264/AAC `master.mp4`, `1080x1920` `cover.png`, and `captions.srt`
  - Stages private ephemeral release assets via `GITHUB_TOKEN` (zero `actions/upload-artifact` bloat) and
    notifies Make's `marketing_video_verify` webhook so Make AI Content Extractor verifies audio/cover,
    uploads to Google Drive, updates Softr, and deletes the staged assets immediately
"""

from __future__ import annotations

import argparse
import asyncio
import base64
from difflib import SequenceMatcher
import html
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from core.editorial_stage import fetch_pexels_portrait_video  # noqa: E402
from core.mgr_gate import check_frame0_not_blank, detect_stutter_or_repetition, transcribe_mp4_audio  # noqa: E402
from core.speech import normalize_for_speech  # noqa: E402
from projects.base import BrandVisuals  # noqa: E402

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

BRAND_CONFIGS: dict[str, dict[str, Any]] = {
    "openittenders": {
        "brand_name": "Open IT Tenders",
        "domain_label": "openittenders.com",
        "dark_bg": "#0b111e",
        "dark_accent": "#38bdf8",
        "dark_signal": "#f59e0b",
        "pexels_queries": ("government architecture", "software engineering office", "modern city skyline"),
    },
    "afrigini": {
        "brand_name": "Afrigini",
        "domain_label": "afrigini.com",
        "dark_bg": "#0c1412",
        "dark_accent": "#34d399",
        "dark_signal": "#fbbf24",
        "pexels_queries": ("modern coworking office", "business interview", "remote work desk"),
    },
    "agentmink": {
        "brand_name": "AgentMink",
        "domain_label": "agentmink.com",
        "dark_bg": "#0f1019",
        "dark_accent": "#60a5fa",
        "dark_signal": "#f97316",
        "pexels_queries": ("cybersecurity operations", "digital brand workspace", "corporate headquarters"),
    },
    "askdende": {
        "brand_name": "AskDende",
        "domain_label": "askdende.com",
        "dark_bg": "#0b1518",
        "dark_accent": "#2dd4bf",
        "dark_signal": "#f59e0b",
        "pexels_queries": ("modern medical clinic", "international airport terminal", "healthcare consultation"),
    },
    "canvass": {
        "brand_name": "Canvass",
        "domain_label": "canvass.africa",
        "dark_bg": "#12130e",
        "dark_accent": "#a3e635",
        "dark_signal": "#f59e0b",
        "pexels_queries": ("commercial warehouse logistics", "shipping containers port", "commercial building"),
    },
    "diliguard": {
        "brand_name": "DiliGuard",
        "domain_label": "diliguard.com",
        "dark_bg": "#0d111a",
        "dark_accent": "#38bdf8",
        "dark_signal": "#fb923c",
        "pexels_queries": ("ecommerce fulfillment warehouse", "online shopping checkout", "retail logistics"),
    },
    "domainguard": {
        "brand_name": "DomainGuard",
        "domain_label": "domainguard.sluxia.com",
        "dark_bg": "#0b101b",
        "dark_accent": "#60a5fa",
        "dark_signal": "#34d399",
        "pexels_queries": ("server room network", "business email workspace", "modern office desk"),
    },
    "findmeatool": {
        "brand_name": "FindMeATool",
        "domain_label": "findmeatool.com",
        "dark_bg": "#10111a",
        "dark_accent": "#818cf8",
        "dark_signal": "#fbbf24",
        "pexels_queries": ("research library workspace", "creative studio desk", "modern laptop office"),
    },
    "ife": {
        "brand_name": "Ife",
        "domain_label": "ife.sluxia.com",
        "dark_bg": "#0c1117",
        "dark_accent": "#38bdf8",
        "dark_signal": "#a3e635",
        "pexels_queries": ("document archive library", "technical engineering desk", "data center"),
    },
    "mycalabar": {
        "brand_name": "MyCalabar",
        "domain_label": "mycalabar.com",
        "dark_bg": "#0b1612",
        "dark_accent": "#34d399",
        "dark_signal": "#f59e0b",
        "pexels_queries": ("airport terminal departure", "commercial city street", "travel luggage airport"),
    },
    "omnimice": {
        "brand_name": "OmniMice",
        "domain_label": "omnimice.com",
        "dark_bg": "#11131a",
        "dark_accent": "#22d3ee",
        "dark_signal": "#fbbf24",
        "pexels_queries": ("creative designer workstation", "photography laptop editing", "minimalist studio desk"),
    },
    "praguekey": {
        "brand_name": "PragueKey",
        "domain_label": "praguekey.com",
        "dark_bg": "#0d121c",
        "dark_accent": "#38bdf8",
        "dark_signal": "#f59e0b",
        "pexels_queries": ("prague tram architecture", "european apartment interior", "historic city transit"),
    },
    "sluxia-automations": {
        "brand_name": "Sluxia Automations",
        "domain_label": "sluxia.com/automations",
        "dark_bg": "#0d1018",
        "dark_accent": "#60a5fa",
        "dark_signal": "#f59e0b",
        "pexels_queries": ("operations team office", "business analytics screen", "modern executive desk"),
    },
    "tourpraha": {
        "brand_name": "Tour Praha",
        "domain_label": "tourpraha.cz",
        "dark_bg": "#111218",
        "dark_accent": "#fbbf24",
        "dark_signal": "#38bdf8",
        "pexels_queries": ("prague old town architecture", "european train station", "historic city bridge"),
    },
}


def purge_external_ai_env() -> None:
    """Guarantee zero external Gemini/Groq/OpenAI/Anthropic calls during rendering."""
    for k in FORBIDDEN_ENV_KEYS:
        os.environ.pop(k, None)


def decode_prepared_payload(encoded: str) -> dict[str, Any]:
    """Decode a zlib+base64url (or raw JSON) prepared render payload."""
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
    """Compress and base64url-encode a prepared render payload for GitHub workflow_dispatch."""
    raw_bytes = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    comp = zlib.compress(raw_bytes, level=9)
    return base64.urlsafe_b64encode(comp).decode("ascii").rstrip("=")


def validate_prepared_bundle(bundle: dict[str, Any]) -> dict[str, Any]:
    """Validate strict render-only policy and 4-scene structure before rendering."""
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
        if not str(sc.get("on_screen_headline") or "").strip():
            raise ValueError(f"Scene {sc.get('id')!r} missing on_screen_headline")

    full_script = "\n\n".join(str(s["narration"]).strip() for s in scenes)
    stutters = detect_stutter_or_repetition(full_script)
    if stutters:
        raise ValueError("Prepared script failed stutter check: " + "; ".join(stutters))
    return bundle


def build_brand_visuals(slug: str, display_domain: str = "") -> tuple[str, BrandVisuals, tuple[str, ...]]:
    cfg = BRAND_CONFIGS[slug]
    dom = (display_domain or cfg["domain_label"]).strip()
    vis = BrandVisuals(
        domain_label=dom,
        dark_bg=cfg["dark_bg"],
        dark_scrim="rgba(11, 15, 23, 0.72)",
        dark_accent=cfg["dark_accent"],
        dark_signal=cfg["dark_signal"],
        cta_bg=cfg["dark_signal"],
        cta_ink="#0b0f17",
    )
    return cfg["brand_name"], vis, tuple(cfg["pexels_queries"])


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
    """Synthesize single-take audio with `en-CA-LiamNeural` and calibrate speech rate if needed to fit 90-120s."""
    import edge_tts

    spoken_segments: list[tuple[str, str, int]] = []
    for key, raw_text in segments:
        sp = normalize_for_speech(raw_text)
        word_cnt = len(re.findall(r"[A-Za-z0-9']+", sp))
        spoken_segments.append((key, sp, max(1, word_cnt)))

    full_spoken = "\n\n".join(sp for _, sp, _ in spoken_segments)
    pre_roll = 0.06
    rate_pct = -12  # 0.88x default cadence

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
        # Calibrate rate once if needed so 215-255 words always land inside 90-120s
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


def build_flat_stage_html(
    *,
    brand_name: str,
    visuals: BrandVisuals,
    scenes: list[dict[str, Any]],
    chunks: list[dict[str, Any]],
    timings: list[dict[str, Any]],
    total_sec: float,
    broll_uri: str = "",
    cover_phrase: str = "",
) -> str:
    """Build single-background 9:16 stage HTML with zero top-left pills and zero caption borders."""
    sc_map = {s["id"]: s for s in scenes}
    hook = sc_map["hook"]
    brk = sc_map["breakdown"]
    sig = sc_map["signals"]
    cta = sc_map["cta"]

    def _pts_html(items: list[Any], numbered: bool = False) -> str:
        clean = [str(x).strip() for x in (items or []) if str(x).strip()][:2]
        rows = []
        for idx, line in enumerate(clean, 1):
            prefix = f'<span style="color:var(--signal);font-weight:800;min-width:26px;">0{idx}</span>' if numbered else ""
            rows.append(
                f'<li style="padding:13px 0;border-top:1px solid var(--border);font-size:15.5px;line-height:1.44;color:var(--ink);display:flex;gap:10px;">'
                f"{prefix}<span>{html.escape(line)}</span></li>"
            )
        return "".join(rows)

    broll_el = f'<video id="brollVideo" src="{html.escape(broll_uri)}" autoplay muted loop playsinline></video>' if broll_uri else ""
    h_head = str(hook.get("on_screen_headline") or "")
    h_font = 25 if len(h_head) > 64 else (29 if len(h_head) > 42 else 33)

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
{visuals.font_head_links}
<style>
  :root {{
    --bg: {visuals.dark_bg}; --scrim: {visuals.dark_scrim}; --border: rgba(243, 244, 246, 0.22);
    --ink: #f9fafb; --ink-muted: #e5e7eb; --accent: {visuals.dark_accent}; --signal: {visuals.dark_signal};
    --kw-dim: #9ca3af; --kw-spoken: #ffffff; --kw-active: {visuals.dark_signal};
    --cap-shadow: 0 2px 14px rgba(0, 0, 0, 0.96), 0 1px 4px rgba(0, 0, 0, 0.92);
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{ width: 450px; height: 800px; overflow: hidden; background: var(--bg); color: var(--ink); font-family: {visuals.font_body}; -webkit-font-smoothing: antialiased; }}
  #brollVideo {{ position: fixed; inset: 0; width: 450px; height: 800px; object-fit: cover; z-index: 0; }}
  .scrim {{ position: fixed; inset: 0; background: var(--scrim); z-index: 1; }}
  .stage {{ position: relative; z-index: 2; width: 450px; height: 800px; padding: 38px 30px 28px; display: flex; flex-direction: column; justify-content: space-between; }}
  .masthead {{ display: flex; align-items: center; justify-content: space-between; padding-bottom: 13px; border-bottom: 1px solid var(--border); }}
  .wordmark {{ font-family: {visuals.font_display}; font-weight: 700; font-size: 17px; letter-spacing: 0.02em; color: var(--ink); }}
  .domain-top {{ font-size: 12px; font-weight: 700; color: var(--accent); }}
  .scene {{ position: absolute; left: 30px; right: 30px; top: 96px; bottom: 162px; display: flex; flex-direction: column; justify-content: center; opacity: 0; pointer-events: none; transition: opacity 0.32s ease; }}
  .scene.active {{ opacity: 1; }}
  h1, h2 {{ font-family: {visuals.font_display}; font-weight: 700; letter-spacing: -0.02em; color: var(--ink); }}
  .reveal {{ opacity: 0; transform: translateY(12px); transition: opacity 0.38s ease, transform 0.38s ease; }}
  .reveal.in {{ opacity: 1; transform: translateY(0); }}
  .btn-cta {{ display: inline-block; background: {visuals.cta_bg}; color: {visuals.cta_ink}; font-size: 17px; font-weight: 800; padding: 15px 24px; border-radius: 8px; }}
  .caption-zone {{ position: absolute; left: 24px; right: 24px; bottom: 64px; height: 78px; display: flex; align-items: center; justify-content: center; text-align: center; z-index: 10; }}
  .caption-text {{ display: inline-flex; flex-wrap: wrap; justify-content: center; gap: 6px; font-size: 19.5px; font-weight: 800; line-height: 1.26; text-shadow: var(--cap-shadow); }}
  .kw {{ color: var(--kw-dim); }} .kw.spoken {{ color: var(--kw-spoken); }} .kw.active {{ color: var(--kw-active); }}
  .footer {{ display: flex; align-items: center; justify-content: space-between; padding-top: 12px; border-top: 1px solid var(--border); font-size: 12px; font-weight: 700; color: var(--ink-muted); }}
  .progress-track {{ width: 112px; height: 4px; background: var(--border); border-radius: 2px; overflow: hidden; }}
  .progress-fill {{ height: 100%; width: 0%; background: var(--accent); }}
  #cursor {{ position: fixed; left: 0; top: 0; width: 38px; height: 38px; z-index: 99; opacity: 0; transform: translate(330px, 700px); transition: transform 0.7s cubic-bezier(0.22,1,0.36,1), opacity 0.25s ease; filter: drop-shadow(0 3px 6px rgba(0,0,0,0.5)); }}
  #ripple {{ position: fixed; width: 22px; height: 22px; margin: -11px 0 0 -11px; border-radius: 999px; border: 3px solid {visuals.cta_bg}; z-index: 98; opacity: 0; }}
  @keyframes rip {{ 0% {{ opacity: 0.95; transform: scale(0.4); }} 100% {{ opacity: 0; transform: scale(2.8); }} }}
  .rip-go {{ animation: rip 0.8s ease-out forwards; }}
</style></head><body>
{broll_el}
<div class="scrim"></div>
<div class="stage">
  <div class="masthead"><span class="wordmark">{html.escape(brand_name)}</span><span class="domain-top">{html.escape(visuals.domain_label)}</span></div>

  <div class="scene active" id="scene_hook">
    {f'<div style="font-size:12.5px;font-weight:800;letter-spacing:0.08em;text-transform:uppercase;color:var(--signal);margin-bottom:10px;">{html.escape(cover_phrase)}</div>' if cover_phrase else ''}
    <h1 style="font-size:{h_font}px;line-height:1.12;margin-bottom:18px;">{html.escape(h_head)}</h1>
    <ul style="list-style:none;">{_pts_html(hook.get('on_screen_points') or [], numbered=False)}</ul>
  </div>

  <div class="scene" id="scene_breakdown">
    <h2 class="reveal" data-step="b0" style="font-size:28px;line-height:1.14;margin-bottom:18px;">{html.escape(str(brk.get('on_screen_headline') or ''))}</h2>
    <ul class="reveal" data-step="b1" style="list-style:none;">{_pts_html(brk.get('on_screen_points') or [], numbered=True)}</ul>
  </div>

  <div class="scene" id="scene_signals">
    <h2 class="reveal" data-step="s0" style="font-size:28px;line-height:1.14;margin-bottom:18px;">{html.escape(str(sig.get('on_screen_headline') or ''))}</h2>
    <ul class="reveal" data-step="s1" style="list-style:none;">{_pts_html(sig.get('on_screen_points') or [], numbered=True)}</ul>
  </div>

  <div class="scene" id="scene_cta">
    <h1 class="reveal" data-step="c0" style="font-size:32px;line-height:1.1;margin-bottom:16px;">{html.escape(str(cta.get('on_screen_headline') or ''))}</h1>
    <ul class="reveal" data-step="c1" style="list-style:none;margin-bottom:22px;">{_pts_html(cta.get('on_screen_points') or [], numbered=False)}</ul>
    <div class="reveal" data-step="c2">
      <span class="btn-cta" id="ctaBtn">{html.escape(f'Open {visuals.domain_label}')}</span>
    </div>
  </div>

  <div class="caption-zone"><div class="caption-text" id="captionText" style="opacity:0;"></div></div>
  <div class="footer"><span>{html.escape(visuals.domain_label)}</span><div class="progress-track"><div class="progress-fill" id="prog"></div></div></div>
</div>
<div id="ripple"></div>
<div id="cursor"><svg viewBox="0 0 28 28" width="38" height="38" xmlns="http://www.w3.org/2000/svg"><path d="M4 2 L4 23 L9.8 17.8 L13.8 26 L17.1 24.4 L13.1 16.2 L21 16.2 Z" fill="#ffffff" stroke="#111111" stroke-width="2" stroke-linejoin="round"/></svg></div>
<script>
window.__CHUNKS = {json.dumps(chunks)};
window.__TIMINGS = {json.dumps(timings)};
window.__TOTAL = {round(total_sec, 3)};
window.__START_ANIM = () => {{
  const t0 = performance.now();
  const cap = document.getElementById('captionText');
  const prog = document.getElementById('prog');
  const fired = new Set();
  function tick() {{
    const sec = (performance.now() - t0) / 1000.0;
    prog.style.width = Math.min(100, (sec / window.__TOTAL) * 100).toFixed(1) + '%';
    let activeChunk = null;
    for (const ch of window.__CHUNKS) {{ if (sec >= ch.start && sec <= ch.end) {{ activeChunk = ch; break; }} }}
    if (activeChunk) {{
      cap.style.opacity = '1';
      cap.innerHTML = activeChunk.words.map(w => {{
        let cls = 'kw';
        if (sec >= w.t && sec <= w.t + Math.max(w.d, 0.16)) cls = 'kw active';
        else if (sec > w.t) cls = 'kw spoken';
        return `<span class="${{cls}}">${{w.w}}</span>`;
      }}).join(' ');
    }} else {{ cap.style.opacity = '0'; }}
    for (const seg of window.__TIMINGS) {{
      if (seg.key === 'breakdown' && sec >= seg.start && !fired.has('b0')) {{
        fired.add('b0');
        document.querySelectorAll('.scene').forEach(e => e.classList.remove('active'));
        const sc = document.getElementById('scene_breakdown');
        sc.classList.add('active');
        sc.querySelector('[data-step="b0"]')?.classList.add('in');
      }}
      if (seg.key === 'breakdown' && sec >= seg.start + 1.1 && !fired.has('b1')) {{
        fired.add('b1');
        document.getElementById('scene_breakdown')?.querySelector('[data-step="b1"]')?.classList.add('in');
      }}
      if (seg.key === 'signals' && sec >= seg.start && !fired.has('s0')) {{
        fired.add('s0');
        document.querySelectorAll('.scene').forEach(e => e.classList.remove('active'));
        const sc = document.getElementById('scene_signals');
        sc.classList.add('active');
        sc.querySelector('[data-step="s0"]')?.classList.add('in');
      }}
      if (seg.key === 'signals' && sec >= seg.start + 1.1 && !fired.has('s1')) {{
        fired.add('s1');
        document.getElementById('scene_signals')?.querySelector('[data-step="s1"]')?.classList.add('in');
      }}
      if (seg.key === 'cta' && sec >= seg.start && !fired.has('c0')) {{
        fired.add('c0');
        document.querySelectorAll('.scene').forEach(e => e.classList.remove('active'));
        const sc = document.getElementById('scene_cta');
        sc.classList.add('active');
        sc.querySelector('[data-step="c0"]')?.classList.add('in');
        sc.querySelector('[data-step="c1"]')?.classList.add('in');
        sc.querySelector('[data-step="c2"]')?.classList.add('in');
      }}
      if (seg.key === 'cta' && sec >= seg.start + 1.6 && !fired.has('c_cur')) {{
        fired.add('c_cur');
        const btn = document.getElementById('ctaBtn');
        const cur = document.getElementById('cursor');
        const r = btn.getBoundingClientRect();
        cur.style.opacity = '1';
        requestAnimationFrame(() => {{ cur.style.transform = `translate(${{Math.round(r.left + r.width*0.55)}}px, ${{Math.round(r.top + r.height*0.55)}}px)`; }});
      }}
      if (seg.key === 'cta' && sec >= seg.start + 2.3 && !fired.has('c_rip')) {{
        fired.add('c_rip');
        const btn = document.getElementById('ctaBtn');
        const rip = document.getElementById('ripple');
        const r = btn.getBoundingClientRect();
        rip.style.left = Math.round(r.left + r.width*0.55) + 'px';
        rip.style.top = Math.round(r.top + r.height*0.55) + 'px';
        rip.classList.add('rip-go');
      }}
    }}
    if (sec < window.__TOTAL + 0.5) requestAnimationFrame(tick);
  }}
  requestAnimationFrame(tick);
}};
</script></body></html>"""


def render_prepared_bundle(bundle: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    """Render master.mp4 (1080x1920 30fps, 90-120s), cover.png (1080x1920), and captions.srt."""
    from playwright.sync_api import sync_playwright

    purge_external_ai_env()
    validate_prepared_bundle(bundle)
    out_dir.mkdir(parents=True, exist_ok=True)

    slug = str(bundle["product_slug"]).strip().lower()
    brand_name, visuals, pexels_queries = build_brand_visuals(slug, str(bundle.get("display_domain") or ""))
    end_hold_sec = float(bundle.get("end_hold_seconds") or DEFAULT_END_HOLD_SEC)
    scenes = list(bundle["scenes"])
    segments = [(str(s["id"]), str(s["narration"]).strip()) for s in scenes]
    cover_phrase = str((bundle.get("cover") or {}).get("phrase") or "").strip()

    gen_key = re.sub(r"[^A-Za-z0-9_-]+", "_", str(bundle.get("generation_key") or slug))
    master_mp4 = out_dir / f"{gen_key}_master.mp4"
    voiceover_mp3 = out_dir / f"{gen_key}_voiceover.mp3"
    cover_png = out_dir / f"{gen_key}_cover.png"
    captions_srt = out_dir / f"{gen_key}_captions.srt"

    with tempfile.TemporaryDirectory(prefix="mos_render_") as td:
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

        broll_mp4 = fetch_pexels_portrait_video(pexels_queries, math.ceil(total_sec) + 2, tmp / "broll.mp4")
        stage_html = build_flat_stage_html(
            brand_name=brand_name,
            visuals=visuals,
            scenes=scenes,
            chunks=chunks,
            timings=timings,
            total_sec=total_sec,
            broll_uri=broll_mp4.as_uri() if broll_mp4 else "",
            cover_phrase=cover_phrase,
        )
        html_path = tmp / "stage.html"
        html_path.write_text(stage_html, encoding="utf-8")

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            # 1. Capture crisp 1080x1920 vertical cover PNG (device_scale_factor=2.4 on 450x800 -> exact 1080x1920!)
            cover_ctx = browser.new_context(viewport={"width": 450, "height": 800}, device_scale_factor=2.4)
            cover_page = cover_ctx.new_page()
            cover_page.goto(html_path.as_uri(), wait_until="domcontentloaded", timeout=30000)
            try:
                cover_page.evaluate("() => document.fonts.ready")
            except Exception:
                pass
            cover_page.wait_for_timeout(450)
            cover_page.screenshot(path=str(cover_png), type="png")
            cover_ctx.close()

            # 2. Record full animated 4-scene reel
            ctx = browser.new_context(
                viewport={"width": 450, "height": 800},
                device_scale_factor=1,
                record_video_dir=str(tmp),
                record_video_size={"width": 450, "height": 800},
            )
            t0 = time.monotonic()
            page = ctx.new_page()
            page.goto(html_path.as_uri(), wait_until="domcontentloaded", timeout=30000)
            try:
                page.evaluate("() => document.fonts.ready")
            except Exception:
                pass
            page.wait_for_timeout(450)
            load_offset = round(max(0.0, time.monotonic() - t0), 3)
            page.evaluate(
                "() => { const v = document.getElementById('brollVideo'); if (v) { v.currentTime = 0; v.play().catch(()=>{}); } window.__START_ANIM(); }"
            )
            page.wait_for_timeout(int((total_sec + 0.8) * 1000))
            vid = page.video
            ctx.close()
            browser.close()
            raw_webm = Path(vid.path())

        subprocess.run(
            [
                "ffmpeg", "-y",
                "-ss", f"{load_offset:.3f}",
                "-i", str(raw_webm),
                "-i", str(master_mp3),
                "-vf", f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:flags=lanczos,fps={VIDEO_FPS}",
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

    # Local pre-upload verification gate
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
    }


def upload_to_drive_resumable_uri(session_uri: str, file_path: Path, mime_type: str) -> dict[str, Any]:
    """Upload raw binary bytes directly to a folder-scoped Google Drive resumable session URI."""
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
            "User-Agent": "MarketingOS-RenderOnly/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        raw = resp.read().decode("utf-8", errors="ignore").strip()
        return json.loads(raw) if raw else {}


def _github_api_json(url: str, token: str, *, method: str = "GET", body: bytes | None = None, content_type: str = "application/json") -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=body,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": content_type,
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "MarketingOS-RenderOnly/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw.strip() else {}


def stage_assets_on_private_release(repo: str, token: str, files: list[tuple[Path, str]]) -> list[dict[str, Any]]:
    """Attach rendered files temporarily to private release `mos-render-staging` for Make Drive handoff."""
    tag = "mos-render-staging"
    try:
        rel = _github_api_json(f"https://api.github.com/repos/{repo}/releases/tags/{tag}", token)
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        rel = _github_api_json(
            f"https://api.github.com/repos/{repo}/releases",
            token,
            method="POST",
            body=json.dumps(
                {
                    "tag_name": tag,
                    "name": "Marketing OS Ephemeral Render Staging",
                    "body": "Temporary private handoff assets deleted automatically after Google Drive upload.",
                    "draft": False,
                    "prerelease": True,
                }
            ).encode("utf-8"),
        )

    upload_base = str(rel["upload_url"]).split("{", 1)[0]
    existing = {a.get("name"): a.get("id") for a in (rel.get("assets") or [])}
    uploaded: list[dict[str, Any]] = []
    for path, mime in files:
        if path.name in existing and existing[path.name]:
            try:
                _github_api_json(f"https://api.github.com/repos/{repo}/releases/assets/{existing[path.name]}", token, method="DELETE")
            except Exception:
                pass
        asset = _github_api_json(
            f"{upload_base}?{urllib.parse.urlencode({'name': path.name})}",
            token,
            method="POST",
            body=path.read_bytes(),
            content_type=mime,
        )
        uploaded.append({"id": asset["id"], "name": asset["name"], "url": asset["url"], "size": asset["size"]})
    return uploaded


def notify_make_callback(callback_url: str, payload: dict[str, Any]) -> dict[str, Any]:
    u = urllib.parse.urlparse(callback_url)
    if u.scheme != "https" or u.hostname not in ALLOWED_CALLBACK_HOSTS:
        raise ValueError(f"Callback URL host {u.hostname!r} not in allowed Make webhook hosts")
    req = urllib.request.Request(
        callback_url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "MarketingOS-RenderOnly/1.0"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        txt = resp.read().decode("utf-8", errors="ignore").strip()
        return {"status": resp.status, "body": txt[:400]}


def main(argv: list[str] | None = None) -> int:
    purge_external_ai_env()
    ap = argparse.ArgumentParser(description="Render-only Marketing OS 9:16 video worker")
    ap.add_argument("--prepared-bundle", default="", help="Base64url-zlib or JSON prepared payload")
    ap.add_argument("--bundle-file", default="", help="Path to local JSON prepared payload")
    ap.add_argument("--out-dir", default=str(HERE / "output" / "marketing_os"))
    ap.add_argument("--dry-validate", action="store_true", help="Validate bundle and stage HTML without rendering video")
    args = ap.parse_args(argv)

    raw_input = args.prepared_bundle or os.environ.get("PREPARED_BUNDLE", "")
    if args.bundle_file:
        raw_input = Path(args.bundle_file).read_text(encoding="utf-8")
    envelope = decode_prepared_payload(raw_input)
    bundle = envelope.get("bundle") if isinstance(envelope.get("bundle"), dict) else envelope
    validate_prepared_bundle(bundle)

    if args.dry_validate:
        slug = str(bundle["product_slug"]).strip().lower()
        brand_name, visuals, _ = build_brand_visuals(slug, str(bundle.get("display_domain") or ""))
        html_doc = build_flat_stage_html(
            brand_name=brand_name,
            visuals=visuals,
            scenes=list(bundle["scenes"]),
            chunks=[],
            timings=[{"key": s["id"], "start": i * 24.0, "dur": 24.0} for i, s in enumerate(bundle["scenes"])],
            total_sec=96.0,
            cover_phrase=str((bundle.get("cover") or {}).get("phrase") or ""),
        )
        print(json.dumps({"ok": True, "product_slug": slug, "html_bytes": len(html_doc)}))
        return 0

    rendered = render_prepared_bundle(bundle, Path(args.out_dir))
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
    callback_url = str(envelope.get("callback_url") or os.environ.get("CALLBACK_URL") or "").strip()
    drive_uris = envelope.get("drive_upload_uris") if isinstance(envelope.get("drive_upload_uris"), dict) else {}

    drive_files: dict[str, Any] = {}
    staged: list[dict[str, Any]] = []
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
    elif repo and gh_token and callback_url:
        staged = stage_assets_on_private_release(
            repo,
            gh_token,
            [
                (Path(rendered["master_mp4"]), "video/mp4"),
                (Path(rendered["cover_png"]), "image/png"),
                (Path(rendered["captions_srt"]), "application/x-subrip"),
            ],
        )
        cb_payload = {
            "callback_token": str(envelope.get("callback_token") or ""),
            "content_id": str(envelope.get("content_id") or ""),
            "product_id": str(envelope.get("product_id") or ""),
            "week_start": str(envelope.get("week_start") or ""),
            "drive_folder_id": str(bundle.get("drive_folder_id") or ""),
            "generation_key": str(bundle.get("generation_key") or ""),
            "measured_seconds": rendered["measured_seconds"],
            "whisper_transcript": rendered["whisper_transcript"],
            "mp4_asset_id": staged[0]["id"],
            "mp4_name": staged[0]["name"],
            "png_asset_id": staged[1]["id"],
            "png_name": staged[1]["name"],
            "srt_asset_id": staged[2]["id"],
            "srt_name": staged[2]["name"],
        }
        cb_resp = notify_make_callback(callback_url, cb_payload)

    print(json.dumps({"ok": True, "rendered": rendered, "drive_files": drive_files, "staged": staged, "callback": cb_resp}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
