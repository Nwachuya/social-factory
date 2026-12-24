"""Shared 9:16 (1080x1920) Animated Editorial Stage Renderer over Continuous Pexels B-Roll.

Supports two high-retention editorial formats for any enrolled brand:
  1. `editorial_broll_4scene`: Single-item 4-scene deep-dive (Hook w/ optional hero photo ->
     01/02/03 Breakdown -> Signals/Checks -> Animated Cursor-Click CTA)
  2. `editorial_broll_roundup`: Top-3 / Top-5 countdown reel (Cover w/ teaser list ->
     01..0N item cards w/ metrics -> Animated Cursor-Click CTA)

Both formats include continuous portrait Pexels B-roll (or clean brand canvas fallback),
brand logo masthead, 4-word `dim -> spoken -> active` karaoke captions synced 1:1 to
`edge-tts` WordBoundary timestamps, `-14 LUFS` audio mastering, and +2.0s ending tail.
"""

from __future__ import annotations

import asyncio
import html
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from core.speech import DEFAULT_VOICE, DEFAULT_VOICE_PITCH, DEFAULT_VOICE_RATE, FALLBACK_VOICE, normalize_for_speech
from projects.base import BrandVisuals

VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920
ENDING_TAIL_SEC = 2.0


def fetch_pexels_portrait_video(
    queries: tuple[str, ...] | list[str],
    min_duration_sec: int,
    out_mp4: Path,
) -> Path | None:
    """Stitch multiple distinct Pexels portrait HD clips into one continuous >= min_duration_sec B-roll reel."""
    api_key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not api_key or not queries:
        return None

    seen_ids: set[int] = set()
    candidates: list[dict[str, Any]] = []
    for q in queries:
        qs = urllib.parse.urlencode(
            {
                "query": q,
                "orientation": "portrait",
                "per_page": 20,
                "min_duration": 10,
            }
        )
        req = urllib.request.Request(
            f"https://api.pexels.com/videos/search?{qs}",
            headers={"Authorization": api_key, "User-Agent": "SocialFactory-Broll/1.0"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            for vid in data.get("videos") or []:
                vid_id = int(vid.get("id") or 0)
                dur = int(vid.get("duration") or 0)
                if vid_id and vid_id not in seen_ids and dur >= 10:
                    seen_ids.add(vid_id)
                    candidates.append(vid)
        except Exception as exc:
            print(f"[broll] Pexels query {q!r} warning: {exc}", file=sys.stderr)

    if not candidates:
        return None

    random.shuffle(candidates)
    target_total = max(30, min_duration_sec + 8)
    picked_norm_clips: list[Path] = []
    accumulated_sec = 0

    for idx, vid in enumerate(candidates):
        if accumulated_sec >= target_total or len(picked_norm_clips) >= 7:
            break
        vfiles = [
            vf for vf in (vid.get("video_files") or [])
            if vf.get("file_type") == "video/mp4" and vf.get("link")
        ]
        if not vfiles:
            continue
        vfiles.sort(key=lambda vf: abs(int(vf.get("height") or 0) - 1280))
        raw_p = out_mp4.with_name(f"pexels_raw_{idx}.mp4")
        norm_p = out_mp4.with_name(f"pexels_norm_{idx}.mp4")
        clip_cap = min(int(vid.get("duration") or 22), 28)
        try:
            req = urllib.request.Request(vfiles[0]["link"], headers={"User-Agent": "SocialFactory-Broll/1.0"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw_p.write_bytes(resp.read())
            subprocess.run(
                [
                    "ffmpeg", "-y", "-i", str(raw_p),
                    "-t", str(clip_cap),
                    "-vf", "scale=450:800:force_original_aspect_ratio=increase,crop=450:800,fps=24",
                    "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "22",
                    "-pix_fmt", "yuv420p",
                    str(norm_p),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            raw_p.unlink(missing_ok=True)
            if norm_p.exists():
                picked_norm_clips.append(norm_p)
                accumulated_sec += clip_cap
        except Exception as exc:
            raw_p.unlink(missing_ok=True)
            print(f"[broll] Pexels clip {idx} transcode warning: {exc}", file=sys.stderr)

    if not picked_norm_clips:
        return None

    try:
        if len(picked_norm_clips) == 1:
            shutil.move(str(picked_norm_clips[0]), str(out_mp4))
        else:
            concat_list = out_mp4.with_name("pexels_concat.txt")
            concat_list.write_text("\n".join(f"file '{p}'" for p in picked_norm_clips), encoding="utf-8")
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list),
                    "-c", "copy", "-movflags", "+faststart", str(out_mp4),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            for p in picked_norm_clips:
                p.unlink(missing_ok=True)
            concat_list.unlink(missing_ok=True)
        return out_mp4 if out_mp4.exists() else None
    except Exception as exc:
        print(f"[broll] Pexels concat warning: {exc}", file=sys.stderr)
        return None


async def _synth_single_take_with_scene_timings(
    segments: list[tuple[str, str]],
    tmp_dir: Path,
    voice: str,
    domain_pronunciations: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], Path, float]:
    """Synthesize the ENTIRE script in ONE single continuous take (preserving natural human breath cadence)
    and derive exact scene transition start times from WordBoundary offsets."""
    import edge_tts

    spoken_segments: list[tuple[str, str, int]] = []
    for key, raw_text in segments:
        sp = normalize_for_speech(raw_text, domain_pronunciations=domain_pronunciations)
        word_cnt = len(re.findall(r"[A-Za-z0-9']+", sp))
        spoken_segments.append((key, sp, max(1, word_cnt)))

    # Join scenes with explicit paragraph breaks (`\n\n`) so neural TTS takes a natural human breath between scenes
    full_spoken = "\n\n".join(sp for _, sp, _ in spoken_segments)
    raw_mp3 = tmp_dir / "single_take_raw.mp3"
    all_words: list[dict[str, Any]] = []
    pre_roll = 0.06  # 60ms pre-roll prevents opening-syllable clipping

    last_tts_err: Exception | None = None
    for attempt in range(1, 4):
        use_voice = FALLBACK_VOICE if (attempt == 3 and voice == DEFAULT_VOICE) else voice
        all_words = []
        try:
            comm = edge_tts.Communicate(
                full_spoken,
                use_voice,
                rate=DEFAULT_VOICE_RATE,
                pitch=DEFAULT_VOICE_PITCH,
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
                last_tts_err = None
                break
            raise RuntimeError("edge-tts emitted empty MP3")
        except Exception as exc:
            last_tts_err = exc
            if attempt < 3:
                await asyncio.sleep(1.5 * attempt)
    if last_tts_err is not None:
        raise RuntimeError(f"edge-tts synthesis failed after 3 attempts: {last_tts_err}")

    probe = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(raw_mp3)],
        capture_output=True,
        text=True,
        check=True,
    )
    raw_dur = float(json.loads(probe.stdout)["format"]["duration"]) + pre_roll

    total_expected_words = sum(cnt for _, _, cnt in spoken_segments)
    total_actual_words = max(1, len(all_words))

    timings: list[dict[str, Any]] = []
    cum_expected = 0
    for idx, (key, _sp, cnt) in enumerate(spoken_segments):
        if idx == 0:
            start_sec = 0.0
        else:
            mapped_idx = min(total_actual_words - 1, int(round((cum_expected / total_expected_words) * total_actual_words)))
            start_sec = float(all_words[mapped_idx]["t"]) if all_words else round((cum_expected / total_expected_words) * raw_dur, 3)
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
        f"apad=pad_dur={ENDING_TAIL_SEC:.2f}"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(raw_mp3), "-af", af, "-c:a", "libmp3lame", "-b:a", "192k", str(master_mp3)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return timings, all_words, master_mp3, raw_dur


def _build_word_chunks(all_words: list[dict[str, Any]], chunk_size: int = 4) -> list[dict[str, Any]]:
    if not all_words:
        return []
    return [
        {
            "start": all_words[i]["t"],
            "end": round(
                all_words[min(i + chunk_size - 1, len(all_words) - 1)]["t"]
                + all_words[min(i + chunk_size - 1, len(all_words) - 1)]["d"]
                + 0.15,
                3,
            ),
            "words": all_words[i : i + chunk_size],
        }
        for i in range(0, len(all_words), chunk_size)
    ]


def _base_stage_css(visuals: BrandVisuals) -> str:
    return f"""
  [data-theme="dark"] {{
    --bg: {visuals.dark_bg}; --scrim: {visuals.dark_scrim}; --border: rgba(243, 244, 246, 0.20);
    --ink: #f9fafb; --ink-muted: #e5e7eb; --accent: {visuals.dark_accent}; --signal: {visuals.dark_signal};
    --kw-dim: #9ca3af; --kw-spoken: #ffffff; --kw-active: {visuals.dark_signal};
    --cap-shadow: 0 2px 12px rgba(0, 0, 0, 0.92);
  }}
  [data-theme="light"] {{
    --bg: {visuals.light_bg}; --scrim: {visuals.light_scrim}; --border: rgba(17, 24, 39, 0.18);
    --ink: #111827; --ink-muted: #1f2937; --accent: {visuals.light_accent}; --signal: {visuals.light_signal};
    --kw-dim: #6b7280; --kw-spoken: #111827; --kw-active: {visuals.light_accent};
    --cap-shadow: 0 1px 10px rgba(246, 245, 241, 0.95);
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{ width: 450px; height: 800px; overflow: hidden; background: var(--bg); color: var(--ink); font-family: {visuals.font_body}; -webkit-font-smoothing: antialiased; }}
  #brollVideo {{ position: fixed; inset: 0; width: 450px; height: 800px; object-fit: cover; z-index: 0; opacity: 1; }}
  .scrim {{ position: fixed; inset: 0; background: var(--scrim); z-index: 1; }}
  .stage {{ position: relative; z-index: 2; width: 450px; height: 800px; padding: 34px 30px 28px; display: flex; flex-direction: column; justify-content: space-between; }}
  .masthead {{ display: flex; align-items: center; justify-content: space-between; padding-bottom: 13px; border-bottom: 1px solid var(--border); }}
  .wordmark {{ display: inline-flex; align-items: center; gap: 9px; font-family: {visuals.font_display}; font-weight: 700; font-size: 16px; letter-spacing: 0.03em; color: var(--ink); white-space: nowrap; }}
  .wordmark img {{ width: 26px; height: 26px; border-radius: 6px; object-fit: cover; display: block; }}
  .wordmark svg {{ width: 22px; height: 16.5px; flex-shrink: 0; display: block; }}
  .tag {{ font-size: 11px; font-weight: 800; letter-spacing: 0.11em; text-transform: uppercase; color: var(--accent); }}
  .scene {{ position: absolute; left: 30px; right: 30px; top: 88px; bottom: 154px; display: flex; flex-direction: column; justify-content: center; opacity: 0; pointer-events: none; transition: opacity 0.34s ease; }}
  .scene.active {{ opacity: 1; }}
  h1, h2 {{ font-family: {visuals.font_display}; font-weight: 700; letter-spacing: -0.02em; color: var(--ink); }}
  .reveal {{ opacity: 0; transform: translateY(14px); transition: opacity 0.42s cubic-bezier(0.22,1,0.36,1), transform 0.42s cubic-bezier(0.22,1,0.36,1); }}
  .reveal.in {{ opacity: 1; transform: translateY(0); }}
  .rule {{ height: 1px; background: var(--border); width: 0%; transition: width 0.5s cubic-bezier(0.22,1,0.36,1); }}
  .rule.in {{ width: 100%; }}
  .hero-thumb {{ width: 100%; height: 158px; object-fit: cover; border-radius: 12px; border: 1px solid var(--border); margin-bottom: 14px; display: block; }}
  .pill-tag {{ font-size: 12px; font-weight: 700; padding: 5px 10px; border: 1px solid var(--border); border-radius: 6px; color: var(--ink); }}
  .teaser-row {{ display: flex; align-items: baseline; justify-content: space-between; gap: 12px; padding: 11px 0; border-top: 1px solid var(--border); }}
  .metrics {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; padding: 13px 0; }}
  .m-label {{ font-size: 11px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: var(--ink-muted); margin-bottom: 3px; }}
  .m-val {{ font-size: 19px; font-weight: 800; color: var(--ink); }}
  .m-val.accent {{ color: var(--signal); }}
  .btn-cta {{ display: inline-block; background: {visuals.cta_bg}; color: {visuals.cta_ink}; font-size: 17.5px; font-weight: 800; padding: 15px 24px; border-radius: 9px; }}
  .caption-zone {{ position: absolute; left: 24px; right: 24px; bottom: 64px; height: 74px; display: flex; align-items: center; justify-content: center; text-align: center; z-index: 10; }}
  .caption-pill {{ display: inline-flex; flex-wrap: wrap; justify-content: center; gap: 6px; padding: 4px 8px; font-size: 19px; font-weight: 800; line-height: 1.25; text-shadow: var(--cap-shadow); }}
  .kw {{ color: var(--kw-dim); transition: color 0.08s ease; }} .kw.spoken {{ color: var(--kw-spoken); }} .kw.active {{ color: var(--kw-active); }}
  .footer {{ display: flex; align-items: center; justify-content: space-between; padding-top: 12px; border-top: 1px solid var(--border); font-size: 12px; font-weight: 700; color: var(--ink-muted); }}
  .progress-track {{ width: 110px; height: 4px; background: var(--border); border-radius: 2px; overflow: hidden; }}
  .progress-fill {{ height: 100%; width: 0%; background: var(--accent); transition: width 0.25s linear; }}
  #cursor {{ position: fixed; left: 0; top: 0; width: 38px; height: 38px; z-index: 99; opacity: 0; transform: translate(330px, 700px); transition: transform 0.7s cubic-bezier(0.22,1,0.36,1), opacity 0.25s ease; filter: drop-shadow(0 3px 6px rgba(0,0,0,0.45)); }}
  #ripple {{ position: fixed; width: 22px; height: 22px; margin: -11px 0 0 -11px; border-radius: 999px; border: 3px solid {visuals.cta_bg}; z-index: 98; opacity: 0; }}
  @keyframes rip {{ 0% {{ opacity: 0.95; transform: scale(0.4); }} 100% {{ opacity: 0; transform: scale(2.8); }} }}
  .rip-go {{ animation: rip 0.8s ease-out forwards; }}
"""


def _record_html_stage_to_mp4(
    stage_html: str,
    master_mp3: Path,
    total_sec: float,
    output_mp4: Path,
    tmp: Path,
) -> tuple[Path, float]:
    from playwright.sync_api import sync_playwright

    html_path = tmp / "stage.html"
    html_path.write_text(stage_html, encoding="utf-8")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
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
        page.wait_for_timeout(int((total_sec + 0.6) * 1000))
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
            "-t", f"{total_sec:.2f}",
            "-vf", f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:flags=lanczos",
            "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest", "-movflags", "+faststart",
            str(output_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    shutil.copy2(master_mp3, output_mp4.with_name("voiceover.mp3"))
    return output_mp4, round(total_sec, 2)


def render_editorial_4scene(
    *,
    visuals: BrandVisuals,
    brand_name: str,
    stage_spec: dict[str, Any],
    output_mp4: Path,
    theme: str = "dark",
    voice: str = DEFAULT_VOICE,
    domain_pronunciations: dict[str, str] | None = None,
) -> tuple[Path, float, list[str]]:
    """Render Format 1 (`editorial_broll_4scene`): 4 animated scenes over continuous Pexels B-roll."""
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required for editorial_broll_4scene.")

    segments: list[tuple[str, str]] = list(stage_spec["segments"])
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    chosen_theme = "light" if theme == "light" else "dark"

    with tempfile.TemporaryDirectory(prefix="sf_4scene_") as td:
        tmp = Path(td)
        timings, all_words, master_mp3, total_audio = asyncio.run(
            _synth_single_take_with_scene_timings(segments, tmp, voice, domain_pronunciations)
        )
        total_sec = total_audio + ENDING_TAIL_SEC

        pexels_queries = stage_spec.get("pexels_queries") or ("modern architecture", "city skyline")
        broll_mp4 = fetch_pexels_portrait_video(pexels_queries, math.ceil(total_sec) + 2, tmp / "broll.mp4")
        broll_tag = f'<video id="brollVideo" src="{broll_mp4.as_uri()}" autoplay muted loop playsinline></video>' if broll_mp4 else ""
        chunks = _build_word_chunks(all_words, 4)

        hero_stat = str(stage_spec.get("hero_stat") or "").strip()
        hero_stat_label = str(stage_spec.get("hero_stat_label") or "").strip()
        hero_kicker = str(stage_spec.get("hero_kicker") or "").strip()
        hero_title = str(stage_spec.get("hero_title") or "").strip()
        hero_sub = str(stage_spec.get("hero_sub") or "").strip()
        hero_img = str(stage_spec.get("hero_image_url") or "").strip()
        t_font = 23 if len(hero_title) > 68 else (27 if len(hero_title) > 44 else 32)

        hero_img_html = (
            f'<img class="hero-thumb" src="{html.escape(hero_img)}" alt="" onerror="this.style.display=\'none\'">'
            if hero_img.startswith("http")
            else ""
        )
        stat_html = (
            f'<div style="font-size:11px;font-weight:800;letter-spacing:0.13em;color:var(--accent);text-transform:uppercase;margin-bottom:6px;">{html.escape(hero_stat_label)}</div>'
            f'<div style="font-family:{visuals.font_display};font-size:{46 if hero_img_html else 58}px;font-weight:700;line-height:0.98;letter-spacing:-0.03em;color:var(--signal);margin-bottom:12px;">{html.escape(hero_stat)}</div>'
            if hero_stat
            else ""
        )
        kicker_html = (
            f'<div style="font-size:11.5px;font-weight:800;letter-spacing:0.11em;color:var(--ink-muted);text-transform:uppercase;margin-bottom:12px;padding-bottom:11px;border-bottom:1px solid var(--border);">{html.escape(hero_kicker)}</div>'
            if hero_kicker
            else ""
        )

        b_rows = "".join(
            f'<li style="padding:10px 0;border-top:1px solid var(--border);font-size:14.5px;line-height:1.42;color:var(--ink);display:flex;gap:10px;"><span style="color:var(--signal);font-weight:800;">0{i}</span><span>{html.escape(line)}</span></li>'
            for i, line in enumerate((stage_spec.get("breakdown_items") or [])[:4], 1)
        )
        pills_html = "".join(
            f'<span class="pill-tag">{html.escape(tag)}</span>'
            for tag in (stage_spec.get("signal_tags") or [])[:6]
        )
        sig_highlight_label = str(stage_spec.get("signal_highlight_label") or "").strip()
        sig_highlight_val = str(stage_spec.get("signal_highlight_value") or "").strip()
        sig_highlight_html = (
            f'<div style="padding:12px 0;border-top:1px solid var(--border);border-bottom:1px solid var(--border);margin-bottom:14px;">'
            f'<div style="font-size:11px;font-weight:800;letter-spacing:0.1em;text-transform:uppercase;color:var(--ink-muted);margin-bottom:4px;">{html.escape(sig_highlight_label)}</div>'
            f'<div style="font-size:17px;font-weight:800;color:var(--signal);">{html.escape(sig_highlight_val)}</div></div>'
            if sig_highlight_val
            else ""
        )
        sig_notes_html = "".join(
            f'<li style="padding:8px 0;border-top:1px solid var(--border);font-size:14px;line-height:1.42;color:var(--ink-muted);">{html.escape(n)}</li>'
            for n in (stage_spec.get("signal_notes") or [])[:3]
        )

        stage_html = f"""<!doctype html><html lang="en" data-theme="{chosen_theme}"><head><meta charset="utf-8">
{visuals.font_head_links}
<style>{_base_stage_css(visuals)}</style></head><body>
{broll_tag}
<div class="scrim"></div>
<div class="stage">
  <div class="masthead"><div class="wordmark">{visuals.logo_html}<span>{html.escape(brand_name)}</span></div><div class="tag" id="topTag">{html.escape(str(stage_spec.get('top_tag') or 'LIVE BRIEF'))}</div></div>

  <div class="scene active" id="scene_hook">
    {hero_img_html}
    {stat_html}
    {kicker_html}
    <h1 style="font-size:{t_font}px;line-height:1.1;margin-bottom:11px;">{html.escape(hero_title)}</h1>
    <p style="font-size:14.5px;font-weight:700;color:var(--accent);">{html.escape(hero_sub)}</p>
  </div>

  <div class="scene" id="scene_breakdown">
    <div class="reveal" data-step="b_kicker" style="font-size:11.5px;font-weight:800;letter-spacing:0.12em;color:var(--signal);text-transform:uppercase;margin-bottom:8px;">{html.escape(str(stage_spec.get('breakdown_kicker') or 'KEY BREAKDOWN'))}</div>
    <h2 class="reveal" data-step="b_head" style="font-size:27px;line-height:1.12;margin-bottom:12px;">{html.escape(str(stage_spec.get('breakdown_heading') or 'Full Details'))}</h2>
    <p class="reveal" data-step="b_sum" style="font-size:14.5px;line-height:1.46;color:var(--ink-muted);margin-bottom:14px;">{html.escape(str(stage_spec.get('breakdown_summary') or ''))}</p>
    <ul class="reveal" data-step="b_list" style="list-style:none;">{b_rows}</ul>
  </div>

  <div class="scene" id="scene_signals">
    <div class="reveal" data-step="s_kicker" style="font-size:11.5px;font-weight:800;letter-spacing:0.12em;color:var(--signal);text-transform:uppercase;margin-bottom:8px;">{html.escape(str(stage_spec.get('signals_kicker') or 'VERIFIED FACTS'))}</div>
    <h2 class="reveal" data-step="s_head" style="font-size:27px;line-height:1.12;margin-bottom:14px;">{html.escape(str(stage_spec.get('signals_heading') or 'What To Check'))}</h2>
    <div class="reveal" data-step="s_tags" style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:16px;">{pills_html}</div>
    <div class="reveal" data-step="s_hi">{sig_highlight_html}</div>
    <ul class="reveal" data-step="s_notes" style="list-style:none;">{sig_notes_html}</ul>
  </div>

  <div class="scene" id="scene_cta">
    <div class="reveal" data-step="c_kicker" style="font-size:12px;font-weight:700;letter-spacing:0.14em;text-transform:uppercase;color:var(--accent);margin-bottom:12px;">{html.escape(str(stage_spec.get('cta_kicker') or 'GET INSTANT ACCESS'))}</div>
    <h1 class="reveal" data-step="c_head" style="font-size:35px;line-height:1.08;margin-bottom:15px;">{html.escape(str(stage_spec.get('cta_heading') or f'Open on {visuals.domain_label}'))}</h1>
    <p class="reveal" data-step="c_sub" style="font-size:15px;line-height:1.48;color:var(--ink-muted);margin-bottom:22px;">{html.escape(str(stage_spec.get('cta_sub') or ''))}</p>
    <div class="reveal" data-step="c_btn">
      <span class="btn-cta" id="ctaBtn">{html.escape(str(stage_spec.get('cta_button') or f'Visit {visuals.domain_label}'))}</span>
      <div style="margin-top:15px;font-size:16px;font-weight:800;color:var(--ink);">{html.escape(visuals.domain_label)}</div>
      <div style="margin-top:6px;font-size:13px;font-weight:600;color:var(--ink-muted);">{html.escape(str(stage_spec.get('cta_foot') or 'Check the link in bio and share with a friend'))}</div>
    </div>
  </div>

  <div class="caption-zone"><div class="caption-pill" id="captionPill" style="opacity:0;"></div></div>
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
  const pill = document.getElementById('captionPill');
  const prog = document.getElementById('prog');
  const fired = new Set();
  function tick() {{
    const sec = (performance.now() - t0) / 1000.0;
    prog.style.width = Math.min(100, (sec / window.__TOTAL) * 100).toFixed(1) + '%';
    let activeChunk = null;
    for (const ch of window.__CHUNKS) {{ if (sec >= ch.start && sec <= ch.end) {{ activeChunk = ch; break; }} }}
    if (activeChunk) {{
      pill.style.opacity = '1';
      pill.innerHTML = activeChunk.words.map(w => {{
        let cls = 'kw';
        if (sec >= w.t && sec <= w.t + Math.max(w.d, 0.16)) cls = 'kw active';
        else if (sec > w.t) cls = 'kw spoken';
        return `<span class="${{cls}}">${{w.w}}</span>`;
      }}).join(' ');
    }} else {{ pill.style.opacity = '0'; }}
    for (const seg of window.__TIMINGS) {{
      if (seg.key === 'breakdown' && sec >= seg.start && !fired.has('b0')) {{
        fired.add('b0');
        document.querySelectorAll('.scene').forEach(e => e.classList.remove('active'));
        const sc = document.getElementById('scene_breakdown');
        sc.classList.add('active');
        sc.querySelector('[data-step="b_kicker"]')?.classList.add('in');
        sc.querySelector('[data-step="b_head"]')?.classList.add('in');
        sc.querySelector('[data-step="b_sum"]')?.classList.add('in');
      }}
      if (seg.key === 'breakdown' && sec >= seg.start + 1.8 && !fired.has('b1')) {{
        fired.add('b1');
        document.getElementById('scene_breakdown')?.querySelector('[data-step="b_list"]')?.classList.add('in');
      }}
      if (seg.key === 'signals' && sec >= seg.start && !fired.has('s0')) {{
        fired.add('s0');
        document.querySelectorAll('.scene').forEach(e => e.classList.remove('active'));
        const sc = document.getElementById('scene_signals');
        sc.classList.add('active');
        sc.querySelector('[data-step="s_kicker"]')?.classList.add('in');
        sc.querySelector('[data-step="s_head"]')?.classList.add('in');
        sc.querySelector('[data-step="s_tags"]')?.classList.add('in');
      }}
      if (seg.key === 'signals' && sec >= seg.start + 1.6 && !fired.has('s1')) {{
        fired.add('s1');
        const sc = document.getElementById('scene_signals');
        sc.querySelector('[data-step="s_hi"]')?.classList.add('in');
        sc.querySelector('[data-step="s_notes"]')?.classList.add('in');
      }}
      if (seg.key === 'cta' && sec >= seg.start && !fired.has('c0')) {{
        fired.add('c0');
        document.querySelectorAll('.scene').forEach(e => e.classList.remove('active'));
        const sc = document.getElementById('scene_cta');
        sc.classList.add('active');
        sc.querySelector('[data-step="c_kicker"]')?.classList.add('in');
        sc.querySelector('[data-step="c_head"]')?.classList.add('in');
        sc.querySelector('[data-step="c_sub"]')?.classList.add('in');
        sc.querySelector('[data-step="c_btn"]')?.classList.add('in');
      }}
      if (seg.key === 'cta' && sec >= seg.start + 1.8 && !fired.has('c_cur')) {{
        fired.add('c_cur');
        const btn = document.getElementById('ctaBtn');
        const cur = document.getElementById('cursor');
        const r = btn.getBoundingClientRect();
        cur.style.opacity = '1';
        requestAnimationFrame(() => {{ cur.style.transform = `translate(${{Math.round(r.left + r.width*0.55)}}px, ${{Math.round(r.top + r.height*0.55)}}px)`; }});
      }}
      if (seg.key === 'cta' && sec >= seg.start + 2.5 && !fired.has('c_rip')) {{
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

        out_p, dur_s = _record_html_stage_to_mp4(stage_html, master_mp3, total_sec, output_mp4, tmp)
        return out_p, dur_s, [str(w["w"]) for w in all_words]


def render_editorial_roundup(
    *,
    visuals: BrandVisuals,
    brand_name: str,
    stage_spec: dict[str, Any],
    output_mp4: Path,
    theme: str = "dark",
    voice: str = DEFAULT_VOICE,
    domain_pronunciations: dict[str, str] | None = None,
) -> tuple[Path, float, list[str]]:
    """Render Format 2 (`editorial_broll_roundup`): Cover + 01..0N countdown cards + CTA over Pexels B-roll."""
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required for editorial_broll_roundup.")

    segments: list[tuple[str, str]] = list(stage_spec["segments"])
    cards: list[dict[str, Any]] = list(stage_spec["cards"])
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    chosen_theme = "light" if theme == "light" else "dark"

    with tempfile.TemporaryDirectory(prefix="sf_roundup_") as td:
        tmp = Path(td)
        timings, all_words, master_mp3, total_audio = asyncio.run(
            _synth_single_take_with_scene_timings(segments, tmp, voice, domain_pronunciations)
        )
        total_sec = total_audio + ENDING_TAIL_SEC

        pexels_queries = stage_spec.get("pexels_queries") or ("city architecture", "modern office")
        broll_mp4 = fetch_pexels_portrait_video(pexels_queries, math.ceil(total_sec) + 2, tmp / "broll.mp4")
        broll_tag = f'<video id="brollVideo" src="{broll_mp4.as_uri()}" autoplay muted loop playsinline></video>' if broll_mp4 else ""
        chunks = _build_word_chunks(all_words, 4)

        teaser_rows_html = "".join(
            f"""
            <div class="teaser-row">
              <div style="display:flex;gap:11px;align-items:baseline;min-width:0;">
                <span style="color:var(--accent);font-weight:800;font-size:14px;">{html.escape(c['rank'])}</span>
                <span style="font-size:14px;font-weight:600;color:var(--ink);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{html.escape(c['teaser_left'])}</span>
              </div>
              <span style="font-size:13.5px;font-weight:800;color:var(--signal);flex-shrink:0;">{html.escape(c['teaser_right'])}</span>
            </div>"""
            for c in cards
        )

        item_scenes_html = []
        for idx, c in enumerate(cards, 1):
            t_title = str(c.get("title") or "")
            t_font = 23 if len(t_title) > 74 else (25 if len(t_title) > 50 else 28)
            m_cells = "".join(
                f'<div><div class="m-label">{html.escape(lbl)}</div><div class="m-val {"accent" if i == 0 else ""}">{html.escape(val)}</div></div>'
                for i, (lbl, val) in enumerate((c.get("metrics") or [])[:2])
                if val
            )
            metrics_html = (
                f'<div class="rule" data-step="rule1"></div><div class="metrics reveal" data-step="metrics">{m_cells}</div><div class="rule" data-step="rule2" style="margin-bottom:14px;"></div>'
                if m_cells
                else '<div class="rule" data-step="rule1" style="margin-bottom:14px;"></div>'
            )
            item_scenes_html.append(
                f"""
                <div class="scene" id="scene_item_{idx}">
                  <div class="reveal" data-step="rank" style="display:flex;align-items:baseline;justify-content:space-between;margin-bottom:10px;">
                    <span style="font-family:{visuals.font_display};font-size:54px;font-weight:700;line-height:1;color:var(--accent);">{html.escape(c['rank'])}</span>
                    <span style="font-size:12px;font-weight:800;letter-spacing:0.08em;text-transform:uppercase;color:var(--signal);">{html.escape(str(c.get('badge') or ''))}</span>
                  </div>
                  <div class="reveal" data-step="meta" style="font-size:13px;font-weight:700;letter-spacing:0.06em;text-transform:uppercase;color:var(--ink-muted);margin-bottom:8px;">
                    {html.escape(str(c.get('eyebrow') or ''))}
                  </div>
                  <h2 class="reveal" data-step="title" style="font-size:{t_font}px;line-height:1.15;margin-bottom:16px;">
                    {html.escape(t_title)}
                  </h2>
                  {metrics_html}
                  <p class="reveal" data-step="scope" style="font-size:14.5px;line-height:1.48;color:var(--ink-muted);">
                    {html.escape(str(c.get('summary') or ''))}
                  </p>
                </div>"""
            )

        cover_stat = str(stage_spec.get("cover_stat") or "").strip()
        cover_stat_label = str(stage_spec.get("cover_stat_label") or "").strip()
        cover_top = (
            f'<div style="font-size:11px;font-weight:800;letter-spacing:0.14em;text-transform:uppercase;color:var(--accent);margin-bottom:6px;">{html.escape(cover_stat_label)}</div>'
            f'<div style="font-family:{visuals.font_display};font-size:50px;font-weight:700;line-height:0.98;letter-spacing:-0.03em;color:var(--signal);margin-bottom:12px;">{html.escape(cover_stat)}</div>'
            if cover_stat
            else f'<div style="font-size:12px;font-weight:800;letter-spacing:0.14em;text-transform:uppercase;color:var(--accent);margin-bottom:11px;">{html.escape(str(stage_spec.get("cover_kicker") or "CURATED ROUNDUP"))}</div>'
        )

        stage_html = f"""<!doctype html><html lang="en" data-theme="{chosen_theme}"><head><meta charset="utf-8">
{visuals.font_head_links}
<style>{_base_stage_css(visuals)}</style></head><body>
{broll_tag}
<div class="scrim"></div>
<div class="stage">
  <div class="masthead">
    <div class="wordmark">{visuals.logo_html}<span>{html.escape(brand_name)}</span></div>
    <div class="tag" id="topTag">{html.escape(str(stage_spec.get('top_tag') or 'ROUNDUP'))}</div>
  </div>
  <div class="scene active" id="scene_cover">
    {cover_top}
    <h1 style="font-size:{33 if cover_stat else 37}px;line-height:1.08;margin-bottom:12px;">{html.escape(str(stage_spec.get('headline') or ''))}</h1>
    <p style="font-size:14.5px;line-height:1.45;color:var(--ink-muted);margin-bottom:16px;">{html.escape(str(stage_spec.get('cover_sub') or ''))}</p>
    <div>{teaser_rows_html}</div>
  </div>
  {"".join(item_scenes_html)}
  <div class="scene" id="scene_cta">
    <div class="reveal" data-step="kicker" style="font-size:12px;font-weight:700;letter-spacing:0.14em;text-transform:uppercase;color:var(--accent);margin-bottom:12px;">{html.escape(str(stage_spec.get('cta_kicker') or 'SEE ALL LIVE'))}</div>
    <h1 class="reveal" data-step="headline" style="font-size:35px;line-height:1.08;margin-bottom:15px;">{html.escape(str(stage_spec.get('cta_heading') or f'Open on {visuals.domain_label}'))}</h1>
    <p class="reveal" data-step="sub" style="font-size:15px;line-height:1.48;color:var(--ink-muted);margin-bottom:22px;">{html.escape(str(stage_spec.get('cta_sub') or ''))}</p>
    <div class="reveal" data-step="btn">
      <span class="btn-cta" id="ctaBtn">{html.escape(str(stage_spec.get('cta_button') or f'Visit {visuals.domain_label}'))}</span>
      <div style="margin-top:15px;font-size:16px;font-weight:800;color:var(--ink);">{html.escape(visuals.domain_label)}</div>
      <div style="margin-top:6px;font-size:13px;font-weight:600;color:var(--ink-muted);">{html.escape(str(stage_spec.get('cta_foot') or 'Check the link in bio and share with a friend'))}</div>
    </div>
  </div>
  <div class="caption-zone"><div class="caption-pill" id="captionPill" style="opacity:0;"></div></div>
  <div class="footer"><span>{html.escape(visuals.domain_label)}</span><div class="progress-track"><div class="progress-fill" id="prog"></div></div></div>
</div>
<div id="ripple"></div>
<div id="cursor"><svg viewBox="0 0 28 28" width="38" height="38" xmlns="http://www.w3.org/2000/svg"><path d="M4 2 L4 23 L9.8 17.8 L13.8 26 L17.1 24.4 L13.1 16.2 L21 16.2 Z" fill="#ffffff" stroke="#111111" stroke-width="2" stroke-linejoin="round"/></svg></div>
<script>
window.__CHUNKS = {json.dumps(chunks)};
window.__TIMINGS = {json.dumps(timings)};
window.__TOTAL = {round(total_sec, 3)};
window.__COUNT = {len(cards)};
window.__START_ANIM = () => {{
  const t0 = performance.now();
  const pill = document.getElementById('captionPill');
  const prog = document.getElementById('prog');
  const fired = new Set();
  function tick() {{
    const sec = (performance.now() - t0) / 1000.0;
    prog.style.width = Math.min(100, (sec / window.__TOTAL) * 100).toFixed(1) + '%';
    let activeChunk = null;
    for (const ch of window.__CHUNKS) {{ if (sec >= ch.start && sec <= ch.end) {{ activeChunk = ch; break; }} }}
    if (activeChunk) {{
      pill.style.opacity = '1';
      pill.innerHTML = activeChunk.words.map(w => {{
        let cls = 'kw';
        if (sec >= w.t && sec <= w.t + Math.max(w.d, 0.16)) cls = 'kw active';
        else if (sec > w.t) cls = 'kw spoken';
        return `<span class="${{cls}}">${{w.w}}</span>`;
      }}).join(' ');
    }} else {{ pill.style.opacity = '0'; }}
    for (const seg of window.__TIMINGS) {{
      const k = seg.key;
      if (k.startsWith('item_') && sec >= seg.start && !fired.has(k + '_0')) {{
        fired.add(k + '_0');
        const idx = k.split('_')[1];
        document.querySelectorAll('.scene').forEach(el => el.classList.remove('active'));
        const sc = document.getElementById('scene_item_' + idx);
        sc.classList.add('active');
        document.getElementById('topTag').textContent = '0' + idx + ' OF 0' + window.__COUNT;
        sc.querySelector('[data-step="rank"]')?.classList.add('in');
        sc.querySelector('[data-step="meta"]')?.classList.add('in');
      }}
      if (k.startsWith('item_') && sec >= seg.start + 0.55 && !fired.has(k + '_1')) {{
        fired.add(k + '_1');
        document.getElementById('scene_item_' + k.split('_')[1])?.querySelector('[data-step="title"]')?.classList.add('in');
      }}
      if (k.startsWith('item_') && sec >= seg.start + 1.2 && !fired.has(k + '_2')) {{
        fired.add(k + '_2');
        const sc = document.getElementById('scene_item_' + k.split('_')[1]);
        sc?.querySelector('[data-step="rule1"]')?.classList.add('in');
        sc?.querySelector('[data-step="metrics"]')?.classList.add('in');
        sc?.querySelector('[data-step="rule2"]')?.classList.add('in');
      }}
      if (k.startsWith('item_') && sec >= seg.start + 1.9 && !fired.has(k + '_3')) {{
        fired.add(k + '_3');
        document.getElementById('scene_item_' + k.split('_')[1])?.querySelector('[data-step="scope"]')?.classList.add('in');
      }}
      if (k === 'cta' && sec >= seg.start && !fired.has('cta_0')) {{
        fired.add('cta_0');
        document.querySelectorAll('.scene').forEach(el => el.classList.remove('active'));
        const sc = document.getElementById('scene_cta');
        sc.classList.add('active');
        sc.querySelector('[data-step="kicker"]')?.classList.add('in');
        sc.querySelector('[data-step="headline"]')?.classList.add('in');
        sc.querySelector('[data-step="sub"]')?.classList.add('in');
        sc.querySelector('[data-step="btn"]')?.classList.add('in');
      }}
      if (k === 'cta' && sec >= seg.start + 1.8 && !fired.has('cta_cur')) {{
        fired.add('cta_cur');
        const btn = document.getElementById('ctaBtn');
        const cur = document.getElementById('cursor');
        const r = btn.getBoundingClientRect();
        cur.style.opacity = '1';
        requestAnimationFrame(() => {{ cur.style.transform = `translate(${{Math.round(r.left + r.width*0.55)}}px, ${{Math.round(r.top + r.height*0.55)}}px)`; }});
      }}
      if (k === 'cta' && sec >= seg.start + 2.5 && !fired.has('cta_rip')) {{
        fired.add('cta_rip');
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

        out_p, dur_s = _record_html_stage_to_mp4(stage_html, master_mp3, total_sec, output_mp4, tmp)
        return out_p, dur_s, [str(w["w"]) for w in all_words]
