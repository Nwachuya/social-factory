"""Shared 9:16 (1080x1920) mobile web recorder & word-synced karaoke caption burner.

Driven declaratively by each project's `WebFlowConfig` so different websites
(tender pages, AI tool listings, district guides, interactive SaaS scanners)
use their own selectors, theme keys, holds, and CTA targets while sharing one
battle-tested Playwright + ffmpeg pipeline.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

from projects.base import WebFlowConfig

VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920


def verify_live_page_http(url: str, invalid_substrings: tuple[str, ...] = ()) -> bool:
    """Confirm the target URL returns HTTP 200 and renders an <h1> (not a 404/fallback)."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
            ),
            "Accept": "text/html,application/xhtml+xml",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status != 200:
                return False
            html_low = resp.read(40960).decode("utf-8", errors="ignore").lower()
            for bad in invalid_substrings:
                if bad and bad.lower() in html_low:
                    return False
            return "<h1" in html_low
    except Exception:
        return False


def build_karaoke_chunks(
    words: list[dict[str, Any]],
    chunk_size: int = 4,
) -> list[dict[str, Any]]:
    """Group WordBoundary events into 3-4 word karaoke chunks with per-word highlight windows."""
    clean = [w for w in (words or []) if str(w.get("text") or "").strip()]
    chunks: list[dict[str, Any]] = []
    for idx in range(0, len(clean), chunk_size):
        group = clean[idx : idx + chunk_size]
        start_s = float(group[0].get("offset_sec", 0.0))
        last_w = group[-1]
        end_s = float(last_w.get("offset_sec", 0.0)) + max(float(last_w.get("duration_sec", 0.25)), 0.22)
        chunks.append(
            {
                "start": round(start_s, 3),
                "end": round(end_s + 0.12, 3),
                "words": [
                    {
                        "t": str(w.get("text") or ""),
                        "s": round(float(w.get("offset_sec", 0.0)), 3),
                    }
                    for w in group
                ],
            }
        )
    return chunks


def record_live_page_walkthrough(
    *,
    target_url: str,
    voiceover_mp3: Path,
    output_mp4: Path,
    duration_sec: float,
    cta_start_sec: float,
    flow: WebFlowConfig,
    words: list[dict[str, Any]] | None = None,
    demo_actions: list[dict[str, Any]] | None = None,
    theme: str = "dark",
) -> Path:
    """Record Format 3 (`interactive_tool_demo`): live mobile calculator/tool interaction with visible cursor."""
    from playwright.sync_api import sync_playwright

    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required to mux video and voiceover audio.")

    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    vp_w, vp_h = 450, 800
    chosen_theme = "light" if theme == "light" else "dark"
    karaoke_chunks = build_karaoke_chunks(words or []) if flow.burn_karaoke_captions else []

    with tempfile.TemporaryDirectory(prefix="sf_vid_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": vp_w, "height": vp_h},
                device_scale_factor=1,
                color_scheme=chosen_theme,
                locale="en-US",
                user_agent=(
                    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
                    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
                ),
                record_video_dir=str(tmp_path),
                record_video_size={"width": vp_w, "height": vp_h},
            )
            if flow.theme_storage_key:
                context.add_init_script(
                    f"try {{ localStorage.setItem({json.dumps(flow.theme_storage_key)}, {json.dumps(chosen_theme)}); }} catch (e) {{}}"
                )

            rec_started_at = time.monotonic()
            page = context.new_page()
            page.goto(target_url, wait_until="domcontentloaded", timeout=45000)
            try:
                page.wait_for_selector(flow.hero_selector, timeout=15000)
            except Exception:
                pass

            if flow.theme_html_attr:
                page.evaluate(
                    f"document.documentElement.setAttribute({json.dumps(flow.theme_html_attr)}, {json.dumps(chosen_theme)})"
                )

            for sel in flow.dismiss_selectors:
                try:
                    el = page.query_selector(sel)
                    if el and el.is_visible():
                        el.click(timeout=1500)
                except Exception:
                    pass

            if flow.wait_until_h1_not_loading:
                for _ in range(18):
                    cur_h1 = str(
                        page.evaluate(
                            f"() => (document.querySelector({json.dumps(flow.hero_selector)})?.innerText || '').trim()"
                        )
                        or ""
                    )
                    if cur_h1 and not cur_h1.lower().startswith("loading"):
                        break
                    page.wait_for_timeout(300)

            page.wait_for_timeout(350)

            h1_text = str(
                page.evaluate(
                    f"() => (document.querySelector({json.dumps(flow.hero_selector)})?.innerText || '').trim()"
                )
                or ""
            )
            if not h1_text or any(b.lower() in h1_text.lower() for b in flow.invalid_h1_substrings if b):
                context.close()
                browser.close()
                raise RuntimeError(f"Page {target_url} failed hero verification (h1={h1_text!r})")

            # Inject cursor, click ripple, and optional 3-4 word karaoke caption overlay
            page.add_style_tag(
                content=f"""
                #sfCursor {{
                    position: fixed; left: 0; top: 0; width: 38px; height: 38px;
                    pointer-events: none; z-index: 99999; opacity: 0;
                    transform: translate(330px, 740px);
                    transition: transform 0.75s cubic-bezier(0.22, 1, 0.36, 1), opacity 0.25s ease;
                    filter: drop-shadow(0 3px 6px rgba(0, 0, 0, 0.45));
                }}
                #sfRipple {{
                    position: fixed; width: 24px; height: 24px; margin-left: -12px; margin-top: -12px;
                    border-radius: 9999px; border: 3px solid {flow.accent_hex};
                    pointer-events: none; z-index: 99998; opacity: 0; transform: scale(0.4);
                }}
                @keyframes sfRipplePulse {{
                    0% {{ opacity: 0.95; transform: scale(0.4); }}
                    100% {{ opacity: 0; transform: scale(2.8); }}
                }}
                .sf-ripple-go {{ animation: sfRipplePulse 0.85s ease-out forwards; }}
                #sfKaraoke {{
                    position: fixed; left: 18px; right: 18px; bottom: 56px;
                    z-index: 99997; pointer-events: none; text-align: center;
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                    font-size: 21px; font-weight: 800; line-height: 1.3;
                    letter-spacing: -0.01em; color: #FFFFFF;
                    text-shadow: 0 2px 10px rgba(0,0,0,0.88), 0 1px 3px rgba(0,0,0,0.95);
                }}
                #sfKaraoke .sf-kw-active {{ color: {flow.accent_hex}; }}
                #sfSelectMenu {{
                    position: fixed; z-index: 99996; background: #1c2230; color: #f6f7fb;
                    border: 2px solid {flow.accent_hex}; border-radius: 10px;
                    box-shadow: 0 14px 34px rgba(0,0,0,0.65); padding: 6px 0;
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                    font-size: 13px; line-height: 1.35; display: none; max-width: 390px;
                }}
                #sfSelectMenu .sf-opt {{ padding: 8px 12px; border-bottom: 1px solid rgba(255,255,255,0.08); }}
                #sfSelectMenu .sf-opt:last-child {{ border-bottom: none; }}
                #sfSelectMenu .sf-opt.sf-opt-sel {{ background: rgba(245, 209, 66, 0.22); font-weight: 700; }}
                """
            )
            page.evaluate(
                """(chunks) => {
                    const cur = document.createElement('div');
                    cur.id = 'sfCursor';
                    cur.innerHTML = `<svg viewBox="0 0 28 28" width="38" height="38" xmlns="http://www.w3.org/2000/svg">
                      <path d="M4 2 L4 23 L9.8 17.8 L13.8 26 L17.1 24.4 L13.1 16.2 L21 16.2 Z"
                            fill="#ffffff" stroke="#111111" stroke-width="2" stroke-linejoin="round"/>
                    </svg>`;
                    const rip = document.createElement('div');
                    rip.id = 'sfRipple';
                    const smenu = document.createElement('div');
                    smenu.id = 'sfSelectMenu';
                    document.body.appendChild(smenu);
                    document.body.appendChild(rip);
                    document.body.appendChild(cur);

                    if (Array.isArray(chunks) && chunks.length) {
                        const cap = document.createElement('div');
                        cap.id = 'sfKaraoke';
                        document.body.appendChild(cap);
                        const t0 = performance.now();
                        function tick() {
                            const sec = (performance.now() - t0) / 1000;
                            const active = chunks.find((c) => sec >= c.start && sec <= c.end);
                            if (!active) {
                                cap.innerHTML = '';
                            } else {
                                let activeIdx = 0;
                                for (let i = 0; i < active.words.length; i++) {
                                    if (sec >= active.words[i].s) activeIdx = i;
                                }
                                cap.innerHTML = active.words
                                    .map((w, idx) => {
                                        const safe = String(w.t).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
                                        return idx === activeIdx ? `<span class="sf-kw-active">${safe}</span>` : `<span>${safe}</span>`;
                                    })
                                    .join(' ');
                            }
                            requestAnimationFrame(tick);
                        }
                        requestAnimationFrame(tick);
                    }
                }""",
                karaoke_chunks,
            )

            # Trim pre-render navigation frames so frame 0.00s is always the live rendered hero
            load_offset_sec = round(max(0.0, time.monotonic() - rec_started_at), 3)

            def _smooth_scroll(start_y: int, end_y: int, seconds: float) -> None:
                if seconds <= 0.1 or start_y == end_y:
                    page.evaluate(f"window.scrollTo(0, {end_y})")
                    return
                fps = 24
                frames = max(int(seconds * fps), 24)
                frame_ms = int((seconds * 1000) / frames)
                for idx in range(1, frames + 1):
                    p = idx / frames
                    eased = p * p * (3.0 - 2.0 * p)
                    y = int(start_y + (end_y - start_y) * eased)
                    page.evaluate(f"window.scrollTo(0, {y})")
                    page.wait_for_timeout(frame_ms)

            # Beat 1: Static hold on primary hero / title
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(int(flow.hero_hold_sec * 1000))

            # Optional Interactive Tool Actions (cursor moves, fills real input values, triggers live recalculation)
            action_spent = 0.0
            for act in demo_actions or []:
                sel = str(act.get("selector") or "").strip()
                val = str(act.get("value") or "")
                hold_ms = int(float(act.get("pause_sec") or 1.4) * 1000)
                if not sel:
                    continue
                try:
                    page.evaluate(
                        """({sel, val}) => {
                            const el = document.querySelector(sel);
                            if (!el) return;
                            const absY = el.getBoundingClientRect().top + window.scrollY;
                            window.scrollTo({ top: Math.max(0, Math.round(absY - window.innerHeight * 0.38)), behavior: 'smooth' });
                        }""",
                        {"sel": sel, "val": val},
                    )
                    page.wait_for_timeout(650)
                    is_select = bool(
                        page.evaluate(
                            """({sel}) => {
                                const el = document.querySelector(sel);
                                return Boolean(el && el.tagName === 'SELECT');
                            }""",
                            {"sel": sel},
                        )
                    )
                    if is_select:
                        page.evaluate(
                            """({sel, val}) => {
                                const el = document.querySelector(sel);
                                const cur = document.getElementById('sfCursor');
                                const rip = document.getElementById('sfRipple');
                                const menu = document.getElementById('sfSelectMenu');
                                if (!el || !menu) return;
                                const r = el.getBoundingClientRect();
                                const cx = Math.round(r.left + Math.min(r.width * 0.52, 160));
                                const cy = Math.round(r.top + r.height * 0.52);
                                if (cur) { cur.style.opacity = '1'; cur.style.transform = `translate(${cx}px, ${cy}px)`; }
                                if (rip) { rip.classList.remove('sf-ripple-go'); rip.style.left = `${cx}px`; rip.style.top = `${cy}px`; void rip.offsetWidth; rip.classList.add('sf-ripple-go'); }
                                const opts = Array.from(el.options || []).slice(0, 6);
                                menu.innerHTML = opts.map(o => `<div class="sf-opt ${o.value === val ? 'sf-opt-sel' : ''}" data-v="${o.value}">${o.textContent}</div>`).join('');
                                menu.style.left = `${Math.max(16, Math.round(r.left))}px`;
                                menu.style.top = `${Math.min(600, Math.round(r.bottom + 4))}px`;
                                menu.style.width = `${Math.min(390, Math.round(r.width))}px`;
                                menu.style.display = 'block';
                            }""",
                            {"sel": sel, "val": val},
                        )
                        page.wait_for_timeout(950)
                        page.evaluate(
                            """({sel, val}) => {
                                const el = document.querySelector(sel);
                                const cur = document.getElementById('sfCursor');
                                const rip = document.getElementById('sfRipple');
                                const menu = document.getElementById('sfSelectMenu');
                                if (!el || !menu) return;
                                const target = menu.querySelector('.sf-opt-sel') || menu.querySelector('.sf-opt');
                                if (target) {
                                    const tr = target.getBoundingClientRect();
                                    const tx = Math.round(tr.left + Math.min(tr.width * 0.45, 140));
                                    const ty = Math.round(tr.top + tr.height * 0.52);
                                    if (cur) cur.style.transform = `translate(${tx}px, ${ty}px)`;
                                    if (rip) { rip.classList.remove('sf-ripple-go'); rip.style.left = `${tx}px`; rip.style.top = `${ty}px`; void rip.offsetWidth; rip.classList.add('sf-ripple-go'); }
                                }
                                if (val !== '') {
                                    el.value = val;
                                    el.dispatchEvent(new Event('input', { bubbles: true }));
                                    el.dispatchEvent(new Event('change', { bubbles: true }));
                                }
                            }""",
                            {"sel": sel, "val": val},
                        )
                        page.wait_for_timeout(700)
                        page.evaluate("() => { const m = document.getElementById('sfSelectMenu'); if (m) m.style.display = 'none'; }")
                        page.wait_for_timeout(hold_ms)
                        action_spent += 2.3 + (hold_ms / 1000.0)
                    else:
                        page.evaluate(
                            """({sel, val}) => {
                                const el = document.querySelector(sel);
                                const cur = document.getElementById('sfCursor');
                                const rip = document.getElementById('sfRipple');
                                if (!el) return;
                                const r = el.getBoundingClientRect();
                                const cx = Math.round(r.left + Math.min(r.width * 0.45, 130));
                                const cy = Math.round(r.top + r.height * 0.52);
                                if (cur) {
                                    cur.style.opacity = '1';
                                    cur.style.transform = `translate(${cx}px, ${cy}px)`;
                                }
                                if (rip) {
                                    rip.classList.remove('sf-ripple-go');
                                    rip.style.left = `${cx}px`;
                                    rip.style.top = `${cy}px`;
                                    void rip.offsetWidth;
                                    rip.classList.add('sf-ripple-go');
                                }
                                if (val !== '') {
                                    el.value = val;
                                    el.dispatchEvent(new Event('input', { bubbles: true }));
                                    el.dispatchEvent(new Event('change', { bubbles: true }));
                                }
                            }""",
                            {"sel": sel, "val": val},
                        )
                        page.wait_for_timeout(hold_ms)
                        action_spent += 0.65 + (hold_ms / 1000.0)
                except Exception:
                    pass

            # Locate target CTA / result scroll position
            cur_scroll_y = int(page.evaluate("() => Math.round(window.scrollY)") or 0)
            cta_y = int(
                page.evaluate(
                    """(ctaSel) => {
                        const maxScroll = Math.max(document.body.scrollHeight - window.innerHeight, 0);
                        const cta = document.querySelector(ctaSel);
                        if (!cta) return Math.min(520, maxScroll);
                        const absTop = cta.getBoundingClientRect().top + window.scrollY;
                        return Math.min(Math.max(0, Math.round(absTop - window.innerHeight * 0.55)), maxScroll);
                    }""",
                    flow.cta_selector,
                )
            )

            # Beat 2: Smooth continuous scroll arriving at CTA right when spoken CTA begins
            eff_cta_start = max(cta_start_sec, flow.hero_hold_sec + action_spent + 2.2)
            scroll_sec = max(eff_cta_start - (flow.hero_hold_sec + action_spent), 2.2)
            _smooth_scroll(cur_scroll_y, cta_y, scroll_sec)

            # Beat 3: Glide visible cursor onto CTA button + click ripple + trailing hold
            page.evaluate(
                """(ctaSel) => {
                    const cta = document.querySelector(ctaSel);
                    const cur = document.getElementById('sfCursor');
                    if (!cta || !cur) return;
                    const r = cta.getBoundingClientRect();
                    const cx = Math.round(r.left + r.width * 0.55);
                    const cy = Math.round(r.top + r.height * 0.55);
                    cur.style.opacity = '1';
                    requestAnimationFrame(() => { cur.style.transform = `translate(${cx}px, ${cy}px)`; });
                }""",
                flow.cta_selector,
            )
            page.wait_for_timeout(850)
            page.evaluate(
                """(ctaSel) => {
                    const cta = document.querySelector(ctaSel);
                    const rip = document.getElementById('sfRipple');
                    if (!cta || !rip) return;
                    const r = cta.getBoundingClientRect();
                    rip.style.left = `${Math.round(r.left + r.width * 0.55)}px`;
                    rip.style.top = `${Math.round(r.top + r.height * 0.55)}px`;
                    rip.classList.add('sf-ripple-go');
                }""",
                flow.cta_selector,
            )

            elapsed = flow.hero_hold_sec + action_spent + scroll_sec + 0.85
            remaining_hold = max((duration_sec - elapsed) + flow.trailing_tail_sec, 2.5)
            page.wait_for_timeout(int(remaining_hold * 1000))

            video = page.video
            context.close()
            browser.close()
            raw_webm = Path(video.path())

        audio_filter = (
            "highpass=f=80,lowpass=f=12500,"
            "acompressor=threshold=-18dB:ratio=2.4:attack=15:release=140,"
            "loudnorm=I=-14:TP=-1.5:LRA=9,"
            f"apad=pad_dur={flow.trailing_tail_sec:.2f}"
        )
        total_out_sec = duration_sec + flow.trailing_tail_sec
        cmd = [
            "ffmpeg", "-y",
            "-ss", f"{load_offset_sec:.3f}",
            "-i", str(raw_webm),
            "-i", str(voiceover_mp3),
            "-t", f"{total_out_sec:.2f}",
            "-vf", f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:flags=lanczos",
            "-af", audio_filter,
            "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest", "-movflags", "+faststart",
            str(output_mp4),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg mux failed: {proc.stderr.strip()}")

    return output_mp4
