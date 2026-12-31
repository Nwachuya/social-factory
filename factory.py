#!/usr/bin/env python3
"""Central Social Factory CLI — Multi-Format 9:16 Video Studio (1 Dedicated Slack Channel Per Project).

Formats:
  - `editorial_broll_4scene`: 4-scene animated deep-dive over Pexels portrait B-roll
  - `editorial_broll_roundup`: Top-3 / Top-5 animated countdown over Pexels portrait B-roll
  - `interactive_tool_demo`: Live mobile cursor interaction on interactive calculators/tools

Commands:
  python3 factory.py list-projects
  python3 factory.py ensure-channel --project praguekey
  python3 factory.py run --project praguekey [--content-type auto|flats|jobs|lunch|events|tools] [--dry-run] [--skip-video]
  python3 factory.py run-next [--dry-run] [--skip-video]
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from core.editorial_stage import render_editorial_4scene, render_editorial_roundup  # noqa: E402
from core.ledger import (  # noqa: E402
    DEFAULT_LEDGER_PATH,
    advance_last_project,
    get_posted_keys,
    pick_next_project_id,
    record_posted_item,
)
from core.mgr_gate import evaluate_bundle, run_hard_qa  # noqa: E402
from core.recorder import record_live_page_walkthrough, verify_live_page_http  # noqa: E402
from core.slack_delivery import (  # noqa: E402
    build_publish_json,
    post_double_failure_alert,
    resolve_project_channel_id,
    upload_approved_reel,
)
from core.speech import synthesize_voiceover  # noqa: E402
from projects.base import CandidateItem, ProjectProfile  # noqa: E402
from projects.registry import ALL_PROFILES, get_profile, list_enabled_profiles  # noqa: E402


def produce_once_for_item(
    profile: ProjectProfile,
    item: CandidateItem,
    *,
    out_root: Path,
    theme: str = "auto",
    skip_video: bool = False,
    prepared: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Render the candidate's designated format (4-scene B-roll, Top-N B-roll roundup, or interactive tool demo)."""
    bundle = prepared if prepared is not None else profile.build_bundle(item)
    if profile.write_copy and not bundle.get("copy_review") and not skip_video:
        bundle = profile.write_copy(item, bundle)
    item_dir = out_root / profile.project_id / item.slug
    item_dir.mkdir(parents=True, exist_ok=True)

    mp3_path = item_dir / "voiceover.mp3"
    mp4_path = item_dir / f"{profile.project_id}_{item.slug}.mp4"
    bundle_path = item_dir / "bundle.json"

    chosen_theme = theme
    if chosen_theme == "auto":
        slot = datetime.now(timezone.utc).hour // 2
        chosen_theme = "dark" if (slot % 2 == 0) else "light"

    fmt = str(bundle.get("video_format") or item.video_format or "editorial_broll_4scene")

    if skip_video:
        bundle["theme"] = chosen_theme
        bundle["duration_sec"] = 44.0
        bundle["files"] = {"voiceover_mp3": "", "video_mp4": ""}
    elif fmt == "editorial_broll_4scene":
        _, total_sec, tts_words = render_editorial_4scene(
            visuals=profile.visuals,
            brand_name=profile.brand_name,
            stage_spec=bundle["stage_spec"],
            output_mp4=mp4_path,
            theme=chosen_theme,
            voice=profile.voice,
            domain_pronunciations=profile.domain_pronunciations,
        )
        bundle["theme"] = chosen_theme
        bundle["duration_sec"] = total_sec
        bundle["tts_words"] = tts_words
        bundle["files"] = {"voiceover_mp3": str(mp3_path), "video_mp4": str(mp4_path)}
    elif fmt == "editorial_broll_roundup":
        _, total_sec, tts_words = render_editorial_roundup(
            visuals=profile.visuals,
            brand_name=profile.brand_name,
            stage_spec=bundle["stage_spec"],
            output_mp4=mp4_path,
            theme=chosen_theme,
            voice=profile.voice,
            domain_pronunciations=profile.domain_pronunciations,
        )
        bundle["theme"] = chosen_theme
        bundle["duration_sec"] = total_sec
        bundle["tts_words"] = tts_words
        bundle["files"] = {"voiceover_mp3": str(mp3_path), "video_mp4": str(mp4_path)}
    elif fmt == "interactive_tool_demo":
        tts_meta = synthesize_voiceover(
            bundle["voiceover_script"],
            mp3_path,
            domain_pronunciations=profile.domain_pronunciations,
            cta_hint_tokens=profile.cta_hint_tokens,
            voice=profile.voice,
        )
        dur_sec = float(tts_meta["duration_sec"])
        cta_sec = float(tts_meta["cta_start_sec"])
        words = list(tts_meta.get("words") or [])  # type: ignore[arg-type]

        record_live_page_walkthrough(
            target_url=item.url,
            voiceover_mp3=mp3_path,
            output_mp4=mp4_path,
            duration_sec=dur_sec,
            cta_start_sec=cta_sec,
            flow=profile.web_flow,
            words=words,
            demo_actions=list(bundle.get("demo_actions") or []),
            theme=chosen_theme,
        )
        bundle["theme"] = chosen_theme
        bundle["duration_sec"] = round(dur_sec + profile.web_flow.trailing_tail_sec, 2)
        bundle["tts_words"] = [str(w.get("text") or "") for w in words if w.get("text")]
        bundle["files"] = {"voiceover_mp3": str(mp3_path), "video_mp4": str(mp4_path)}
    else:
        raise ValueError(f"Unsupported video_format '{fmt}' on item '{item.slug}'")

    bundle_path.write_text(json.dumps(bundle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    bundle["bundle_path"] = str(bundle_path)
    return bundle


def run_project_pipeline(
    profile: ProjectProfile,
    *,
    content_type: str = "auto",
    target_slug: str = "",
    out_root: Path = HERE / "output",
    ledger_path: Path = DEFAULT_LEDGER_PATH,
    theme: str = "auto",
    dry_run: bool = False,
    skip_video: bool = False,
    max_attempts: int = 2,
) -> dict[str, Any]:
    """Run silent production + @mgr QA (1 automatic retry) + project-dedicated Slack channel delivery."""
    posted_keys = get_posted_keys(profile.project_id, path=ledger_path)
    candidates = profile.fetch_candidates(posted_keys, content_type)

    if target_slug:
        candidates = [c for c in candidates if target_slug in (c.slug, c.item_key)]
    elif content_type == "auto" and candidates:
        # Keep the top-priority content_type group first, shuffling within that group for variety
        lead_type = candidates[0].content_type
        lead_group = [c for c in candidates if c.content_type == lead_type][:15]
        rest_group = [c for c in candidates if c.content_type != lead_type][:15]
        random.shuffle(lead_group)
        candidates = lead_group + rest_group

    if not candidates:
        raise RuntimeError(
            f"No unposted live candidates available for project '{profile.project_id}' (content_type={content_type!r})."
        )

    verified_pool: list[CandidateItem] = []
    fallback_pool: list[CandidateItem] = []
    for cand in candidates:
        needs_live_dom = cand.video_format == "interactive_tool_demo"
        if not (skip_video or not needs_live_dom or verify_live_page_http(cand.url, profile.web_flow.invalid_h1_substrings)):
            continue
        fallback_pool.append(cand)
        if profile.write_copy and not dry_run:
            verified_pool.append(cand)
            if len(verified_pool) >= max_attempts:
                break
            continue
        pre_errs, _ = run_hard_qa(
            profile.build_bundle(cand),
            profile.mgr_rules,
            domain_pronunciations=profile.domain_pronunciations,
            check_media=False,
        )
        if not pre_errs:
            verified_pool.append(cand)
            if len(verified_pool) >= max_attempts:
                break

    if not verified_pool:
        verified_pool = fallback_pool[:max_attempts]
    if not verified_pool:
        raise RuntimeError(f"No verified candidates available for '{profile.project_id}'.")

    last_verdict: dict[str, Any] = {}
    last_item = verified_pool[0]

    for attempt_idx, item in enumerate(verified_pool[:max_attempts], start=1):
        last_item = item
        prepared = None
        if profile.write_copy and not dry_run:
            try:
                prepared = profile.write_copy(item, profile.build_bundle(item))
            except ValueError as exc:
                last_verdict = {
                    "decision": "REJECTED",
                    "score": 1,
                    "provider": "copy-editor",
                    "notes": str(exc),
                    "hard_failures": [str(exc)],
                }
                print(f"[factory] {profile.project_id} copy blocked before rendering ({item.slug}): {exc}", file=sys.stderr)
                continue
        bundle = produce_once_for_item(
            profile,
            item,
            out_root=out_root,
            theme=theme,
            skip_video=skip_video,
            prepared=prepared,
        )
        verdict = evaluate_bundle(
            profile,
            bundle,
            check_media=not skip_video,
            use_llm=not dry_run,
        )
        last_verdict = verdict

        if verdict["decision"] == "APPROVED":
            uploaded = False
            resolved_ch = profile.slack_channel
            score_val = int(verdict.get("score") or 5)
            if not dry_run and not skip_video:
                mp4_path = Path(str((bundle.get("files") or {}).get("video_mp4") or ""))
                uploaded, resolved_ch = upload_approved_reel(
                    profile=profile,
                    bundle=bundle,
                    mp4_path=mp4_path,
                    mgr_score=score_val,
                )
                if not uploaded:
                    last_verdict = {
                        "decision": "REJECTED",
                        "score": score_val,
                        "notes": f"Slack upload failed after 3 attempts for {item.slug}",
                        "hard_failures": ["Slack upload failed after 3 attempts"],
                        "provider": "slack-delivery",
                    }
                    print(f"[factory] {profile.project_id} upload failed ({item.slug}), retrying if attempts remain", file=sys.stderr)
                    continue
            if not dry_run and uploaded:
                record_posted_item(
                    project_id=profile.project_id,
                    item_key=item.item_key,
                    url=item.url,
                    kind=f"{bundle.get('content_type')}:{bundle.get('video_format')}",
                    path=ledger_path,
                )
                if profile.on_approved_hook is not None:
                    profile.on_approved_hook(item, bundle)

            return {
                "ok": True,
                "project": profile.project_id,
                "brand": profile.brand_name,
                "slack_channel": resolved_ch,
                "content_type": bundle.get("content_type"),
                "video_format": bundle.get("video_format"),
                "delivery_urgency": bundle.get("delivery_urgency"),
                "valid_until": bundle.get("valid_until"),
                "slug": item.slug,
                "url": item.url,
                "attempt": attempt_idx,
                "verdict": verdict,
                "slack_uploaded": uploaded,
                "slack_file_id": bundle.get("slack_file_id"),
                "measured_seconds": bundle.get("measured_seconds"),
                "copy_review": bundle.get("copy_review"),
                "publish_json": json.loads(
                    build_publish_json(profile, bundle, mgr_score=score_val, resolved_channel=resolved_ch)
                ),
                "bundle_path": bundle.get("bundle_path"),
            }

        print(
            f"[factory] {profile.project_id} attempt {attempt_idx}/{max_attempts} rejected ({item.slug}): {verdict.get('notes')}",
            file=sys.stderr,
        )

    reason = str(last_verdict.get("notes") or "Failed QA checks")
    if not dry_run:
        advance_last_project(profile.project_id, path=ledger_path)
        post_double_failure_alert(
            profile=profile,
            reason=reason,
            run_url=os.environ.get("GITHUB_RUN_URL", ""),
        )
    return {
        "ok": False,
        "project": profile.project_id,
        "brand": profile.brand_name,
        "slack_channel": profile.slack_channel,
        "slug": last_item.slug,
        "verdict": last_verdict,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Central Social Factory — Multi-Format 9:16 Reel Studio (1 Dedicated Channel Per Project)"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list-projects", help="List enrolled project profiles, content types, channels, and @mgr rules")

    p_ch = sub.add_parser("ensure-channel", help="Resolve or auto-create a project's dedicated Slack channel")
    p_ch.add_argument("--project", required=True)

    p_run = sub.add_parser("run", help="Produce, QA, and deliver 1+ reels to a project's dedicated Slack channel")
    p_run.add_argument("--project", required=True, help="Registered project_id (e.g. openittenders, praguekey)")
    p_run.add_argument("--content-type", default="auto", help="auto, flats, jobs, lunch, events, tools, tenders, roundup (or comma-separated list)")
    p_run.add_argument("--slug", default="", help="Optional specific item slug")
    p_run.add_argument("--theme", default="auto", choices=("auto", "light", "dark"))
    p_run.add_argument("--dry-run", action="store_true")
    p_run.add_argument("--skip-video", action="store_true")
    p_run.add_argument("--strict-exit", action="store_true", help="Exit 1 on QA rejection (default 0 so handled QA alerts do not trigger CI crash emails)")

    p_next = sub.add_parser("run-next", help="Round-robin pick the next enabled project and run 1 reel")
    p_next.add_argument("--theme", default="auto", choices=("auto", "light", "dark"))
    p_next.add_argument("--dry-run", action="store_true")
    p_next.add_argument("--skip-video", action="store_true")
    p_next.add_argument("--strict-exit", action="store_true")

    args = parser.parse_args(argv)

    if args.cmd == "list-projects":
        rows = [
            {
                "project_id": p.project_id,
                "brand_name": p.brand_name,
                "enabled": p.enabled,
                "slack_channel": p.slack_channel,
                "site_origin": p.site_origin,
                "active_platforms": list(p.active_platforms),
                "supported_content_types": list(p.supported_content_types),
                "spoken_domain": p.spoken_domain,
            }
            for p in ALL_PROFILES.values()
        ]
        print(json.dumps(rows, indent=2))
        return 0

    if args.cmd == "ensure-channel":
        profile = get_profile(args.project)
        token, channel_id = resolve_project_channel_id(profile, auto_create=True)
        print(
            json.dumps(
                {
                    "ok": bool(token and channel_id),
                    "project": profile.project_id,
                    "configured_channel": profile.slack_channel,
                    "resolved_channel_id": channel_id,
                },
                indent=2,
            )
        )
        return 0 if (token and channel_id) else 1

    if args.cmd == "run":
        profile = get_profile(args.project)
        ctype = args.content_type
    else:
        enabled_ids = [p.project_id for p in list_enabled_profiles()]
        next_id = pick_next_project_id(enabled_ids)
        profile = get_profile(next_id)
        ctype = "auto"

    ctypes = [c.strip() for c in ctype.split(",") if c.strip()] or ["auto"]
    if len(ctypes) == 1:
        result = run_project_pipeline(
            profile,
            content_type=ctypes[0],
            target_slug=getattr(args, "slug", ""),
            theme=args.theme,
            dry_run=args.dry_run,
            skip_video=args.skip_video,
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
        if getattr(args, "strict_exit", False) and not result.get("ok"):
            return 1
        return 0

    batch_results = []
    for single_ct in ctypes:
        res = run_project_pipeline(
            profile,
            content_type=single_ct,
            target_slug=getattr(args, "slug", ""),
            theme=args.theme,
            dry_run=args.dry_run,
            skip_video=args.skip_video,
        )
        batch_results.append(res)
    summary_out = {
        "ok": all(r.get("ok") for r in batch_results),
        "approved_count": sum(1 for r in batch_results if r.get("ok")),
        "total_count": len(batch_results),
        "results": batch_results,
    }
    print(json.dumps(summary_out, indent=2, ensure_ascii=False))
    if getattr(args, "strict_exit", False) and not summary_out["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
