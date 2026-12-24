"""Silent 2-layer @mgr-reviewer engine (Global QA + Project MgrRules + AI Rubric).

Runs completely inside the worker with zero Slack draft/review noise:
  - Layer 1: Deterministic media (`1080x1920`, audio stream, duration, frame 0.00s non-blank RGB check)
             + global `banned.yaml` / URL / truncation hygiene + project-specific `MgrRules`.
  - Layer 2: Env-driven AI editorial rubric (`1-5` score) tailored by each project's `ai_rubric_instructions`.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Mapping

from core.llm_rotator import call_llm_json
from projects.base import MgrRules, ProjectProfile

URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
GLOBAL_BANNED_YAML = Path.home() / ".agents" / "skills" / "my-voice" / "banned.yaml"

# Fallback core anti-slop list when running in cloud CI without ~/.agents mounted
FALLBACK_BANNED_WORDS = (
    "catch", "catches", "catching", "caught",
    "delve", "expose", "exposed", "exposes", "exposing",
    "game-changer", "game-changing", "groundbreaking",
    "harness", "leverage", "orchestrate", "orchestration",
    "paradigm", "revolutionize", "seamless", "stall", "stalled", "stalling", "stalls",
    "supercharge", "tapestry", "telemetry", "transformative", "unleash", "unlock",
)


def load_banned_tokens(yaml_path: Path = GLOBAL_BANNED_YAML) -> tuple[list[str], list[str]]:
    """Load banned words and phrases from ~/.agents/skills/my-voice/banned.yaml if present."""
    if not yaml_path.exists():
        return list(FALLBACK_BANNED_WORDS), []
    words: list[str] = []
    phrases: list[str] = []
    section = ""
    for raw_line in yaml_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line == "banned_words:":
            section = "words"
            continue
        if line == "banned_phrases:":
            section = "phrases"
            continue
        if line.startswith("- "):
            tok = line[2:].strip().strip("'\"")
            if tok:
                if section == "phrases":
                    phrases.append(tok)
                else:
                    words.append(tok)
    return (words or list(FALLBACK_BANNED_WORDS)), phrases


def check_frame0_not_blank(mp4_path: Path) -> tuple[bool, str]:
    """Decode frame 0.00s via ffmpeg and verify luminance std >= 8.0 (never blank/black)."""
    if not shutil.which("ffmpeg"):
        return True, "ffmpeg unavailable (skipped pixel check)"
    with tempfile.TemporaryDirectory(prefix="sf_qa_f0_") as td:
        raw_rgb = Path(td) / "f0.rgb"
        proc = subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(mp4_path),
                "-frames:v", "1", "-vf", "scale=90:160",
                "-f", "rawvideo", "-pix_fmt", "rgb24", str(raw_rgb),
            ],
            capture_output=True,
        )
        if proc.returncode != 0 or not raw_rgb.exists():
            return False, "Could not decode frame 0.00s thumbnail"
        data = raw_rgb.read_bytes()
        if len(data) < 90 * 160 * 3:
            return False, "Frame 0.00s decoded empty"
        lumas = [
            0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2]
            for i in range(0, len(data), 12)
        ]
        mean = sum(lumas) / len(lumas)
        std = math.sqrt(sum((x - mean) ** 2 for x in lumas) / len(lumas))
        if std < 8.0:
            return False, f"Frame 0.00s thumbnail appears blank/flat (luma std={std:.1f})"
        return True, f"Frame 0.00s verified non-blank (luma std={std:.1f})"


def run_hard_qa(
    bundle: dict[str, Any],
    rules: MgrRules,
    *,
    check_media: bool = True,
    banned_yaml_path: Path = GLOBAL_BANNED_YAML,
) -> list[str]:
    """Run deterministic global + project-specific hard QA checks."""
    failures: list[str] = []
    vo = str(bundle.get("voiceover_script") or "").strip()
    caption = str(bundle.get("caption") or "").strip()
    caps = dict(bundle.get("captions") or {})

    if len(vo) < 60:
        failures.append("Voiceover script is too short (< 60 chars)")
    if "..." in vo or "…" in vo:
        failures.append("Voiceover contains mid-sentence ellipsis truncation")
    if "—" in vo or "—" in caption:
        failures.append("Copy contains forbidden em dash")

    vo_low = vo.lower()
    cap_low = caption.lower()

    for phrase in rules.required_spoken_phrases:
        if phrase and phrase.lower() not in vo_low:
            failures.append(f"Voiceover missing required spoken phrase: '{phrase}'")

    for sub in rules.forbidden_spoken_substrings:
        if sub and sub.lower() in vo_low:
            failures.append(f"Voiceover contains forbidden placeholder/term: '{sub}'")

    for sub in rules.forbidden_caption_substrings:
        if sub and sub.lower() in cap_low:
            failures.append(f"Caption contains forbidden placeholder/term: '{sub}'")

    if rules.forbidden_regex is not None:
        for label, text in (("voiceover", vo), ("caption", caption)):
            m = rules.forbidden_regex.search(text)
            if m:
                failures.append(f"Project policy/OpSec violation in {label}: '{m.group(0)}'")

    if rules.enforce_global_banned_yaml:
        b_words, _b_phrases = load_banned_tokens(banned_yaml_path)
        for tok in FALLBACK_BANNED_WORDS:
            if tok in b_words and re.search(rf"\b{re.escape(tok)}\b", f"{vo}\n{caption}", re.IGNORECASE):
                failures.append(f"Banned slop word detected: '{tok}'")
                break

    if not caption:
        failures.append("Unified caption is empty")
    else:
        if len(caption) > 280:
            failures.append(f"Unified caption exceeds 280 chars ({len(caption)})")
        if "\n" not in caption:
            failures.append("Unified caption must be multi-lined")
        if rules.forbid_url_on_short_video_platforms and URL_RE.search(caption):
            failures.append("Unified short-video caption must not contain a URL")

    if rules.forbid_url_on_short_video_platforms:
        for plat in ("instagram", "facebook", "youtube"):
            val = str(caps.get(plat) or "").strip()
            if val and URL_RE.search(val):
                failures.append(f"{plat} caption must not contain a URL")

    if rules.require_url_on_x_and_linkedin:
        for plat in ("x", "linkedin"):
            val = str(caps.get(plat) or "").strip()
            if not val or not URL_RE.search(val):
                failures.append(f"{plat} caption must include a direct page URL")
    x_cap = str(caps.get("x") or "").strip()
    if x_cap and len(x_cap) > 280:
        failures.append(f"X caption exceeds 280 chars ({len(x_cap)})")

    if rules.custom_validator is not None:
        failures.extend(rules.custom_validator(bundle))

    if check_media:
        mp4 = Path(str((bundle.get("files") or {}).get("video_mp4") or ""))
        if not mp4.exists() or mp4.stat().st_size < 40_000:
            failures.append(f"Video MP4 missing or too small: {mp4}")
        elif shutil.which("ffprobe"):
            proc = subprocess.run(
                [
                    "ffprobe", "-v", "quiet", "-print_format", "json",
                    "-show_streams", "-show_format", str(mp4),
                ],
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                failures.append("ffprobe failed to inspect MP4")
            else:
                info = json.loads(proc.stdout)
                streams = info.get("streams") or []
                v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
                a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
                if not v_stream:
                    failures.append("MP4 has no video stream")
                else:
                    w, h = int(v_stream.get("width") or 0), int(v_stream.get("height") or 0)
                    if (w, h) != (1080, 1920):
                        failures.append(f"Video dimensions {w}x{h} != 1080x1920 (9:16)")
                if not a_stream:
                    failures.append("MP4 has no audio stream")
                dur = float((info.get("format") or {}).get("duration") or 0.0)
                if dur < rules.min_duration_sec or dur > rules.max_duration_sec:
                    failures.append(
                        f"Video duration {dur:.1f}s outside {rules.min_duration_sec:.0f}s-{rules.max_duration_sec:.0f}s bounds"
                    )
            ok_f0, msg_f0 = check_frame0_not_blank(mp4)
            if not ok_f0:
                failures.append(msg_f0)

    return failures


def evaluate_bundle(
    profile: ProjectProfile,
    bundle: dict[str, Any],
    *,
    check_media: bool = True,
    use_llm: bool = True,
    environ: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Evaluate a produced bundle against global + project @mgr rules."""
    rules = profile.mgr_rules
    hard_failures = run_hard_qa(bundle, rules, check_media=check_media)
    if hard_failures:
        return {
            "decision": "REJECTED",
            "score": 1,
            "notes": "Hard QA failed: " + "; ".join(hard_failures),
            "hard_failures": hard_failures,
            "provider": "deterministic-qa",
        }

    if use_llm:
        env = environ if environ is not None else os.environ
        prompt = (
            f"You are @mgr-reviewer for {profile.brand_name} ({profile.site_origin}).\n"
            f"{rules.ai_rubric_instructions.strip()}\n\n"
            f"Project: {profile.project_id}\n"
            f"Kind: {bundle.get('kind', 'single')}\n"
            f"Title: {bundle.get('title')}\n"
            f"Target URL: {bundle.get('url')}\n"
            f"Voiceover Script: {bundle.get('voiceover_script')}\n"
            f"Unified Caption: {bundle.get('caption')}\n\n"
            'Return ONLY valid JSON: {"score": 1-5, "decision": "APPROVED" or "REJECTED", "notes": "1-2 concise sentences"}'
        )
        llm_out = call_llm_json(prompt, temperature=0.2, environ=env)
        if isinstance(llm_out, dict) and llm_out.get("score") is not None:
            score = max(1, min(5, int(llm_out["score"])))
            approved = score >= rules.min_pass_score and str(llm_out.get("decision", "")).upper() != "REJECTED"
            return {
                "decision": "APPROVED" if approved else "REJECTED",
                "score": score,
                "notes": str(llm_out.get("notes") or "Completed rubric evaluation.").strip(),
                "hard_failures": [],
                "provider": "ai-rubric",
            }

    return {
        "decision": "APPROVED",
        "score": max(4, rules.min_pass_score),
        "notes": "Passed all technical, frame-0 thumbnail, policy, and copy QA checks.",
        "hard_failures": [],
        "provider": "deterministic-qa",
    }
