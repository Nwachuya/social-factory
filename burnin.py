"""One PragueKey trial per Cloudflare dispatch. Only confirmed first takes count."""
import json
import os
import time
from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from core.ledger import load_ledger, save_ledger
from core.slack_delivery import _slack_api_call
from factory import run_project_pipeline
from projects.praguekey.profile import PROFILE, PRAGUE

TYPES = ("flats", "jobs", "tools", "flats_roundup", "jobs_roundup", "events", "lunch")
STATE = "praguekey_burnin_v1"


def lunch_window(now):
    local = now.astimezone(PRAGUE)
    return local.weekday() < 5 and 8 <= local.hour < 13


def pending(streak, now):
    counts = Counter(entry["type"] for entry in streak)
    order = sorted((k for k in TYPES if counts[k] < 2), key=lambda k: counts[k])
    if "lunch" in order and lunch_window(now):
        order.remove("lunch")
        order.insert(0, "lunch")
    return order


def board_candidates(kind, streak, run):
    index = sum(row["type"] == kind for row in streak)
    source = PROFILE.fetch_candidates(set(), kind)
    expected = "tool_demo" if kind == "tools" else "single" if kind in ("jobs", "flats") else "roundup"
    pool = [c for c in source if c.kind == expected and c.content_type == kind.split("_")[0]]
    if not pool:
        return []
    # Test-only identities leave production deduplication intact.
    offset = index * 2 if expected == "single" else index
    pool = pool[offset:] + pool[:offset]
    seen = {row["source"] for row in streak if row["type"] == kind}
    return [replace(c, item_key=f"test:{run}:{c.item_key}", slug=f"{c.slug}-test-{run}")
            for c in pool if c.slug not in seen]


def verified(kind, result, streak, now):
    verdict = result.get("verdict", {})
    file_id = result.get("slack_file_id")
    expiry = result.get("valid_until")
    expected_format = ("interactive_tool_demo" if kind == "tools" else
                       "editorial_broll_4scene" if kind in ("flats", "jobs") else "editorial_broll_roundup")
    return bool(result.get("ok") and result.get("attempt") == 1 and result.get("slack_uploaded")
                and file_id and all(row["file"] != file_id for row in streak)
                and result.get("slack_channel") == PROFILE.slack_channel
                and result.get("project") == PROFILE.project_id
                and result.get("content_type") == kind.split("_")[0]
                and result.get("video_format") == expected_format
                and 90 <= (result.get("measured_seconds") or 0) <= PROFILE.mgr_rules.max_duration_sec
                and verdict.get("decision") == "APPROVED" and verdict.get("provider") == "ai-rubric"
                and verdict.get("score", 0) >= PROFILE.mgr_rules.min_pass_score
                and verdict.get("whisper_transcript", "").strip()
                and (kind == "tools" or (expiry and datetime.fromisoformat(expiry.replace("Z", "+00:00")) > now)))


def receipt(result):
    for delay in (0, 3, 8):
        if delay:
            time.sleep(delay)
        response = _slack_api_call("conversations.history", os.environ["SLACK_BOT_TOKEN"],
                                   http_method="GET", params={"channel": PROFILE.slack_channel, "limit": 10})
        for msg in response.get("messages", []):
            for f in msg.get("files", []):
                if f.get("id") != result["slack_file_id"] or f.get("mimetype") != "video/mp4":
                    continue
                if json.loads(msg["text"]) == result["publish_json"]:
                    return f.get("permalink")
    return None


def main():
    run = os.environ["GITHUB_RUN_ID"]
    ledger = load_ledger()
    state = ledger.get(STATE, {"streak": [], "resets": 0})
    streak = state["streak"]
    if state.get("last_run") == run:
        return
    if int(os.getenv("GITHUB_RUN_ATTEMPT", "1")) > 1:
        streak.clear()
        state["resets"] += 1
    now = datetime.now(timezone.utc)
    order = pending(streak, now)
    status = "complete" if not order else "waiting"
    for kind in order:
        if kind == "lunch" and not lunch_window(now):
            continue
        candidates = board_candidates(kind, streak, run)
        if not candidates:
            continue
        profile = replace(PROFILE, fetch_candidates=lambda *_: candidates)
        result = run_project_pipeline(profile, content_type=kind)
        link = receipt(result) if verified(kind, result, streak, datetime.now(timezone.utc)) else None
        if link:
            streak.append({"type": kind, "run": run, "file": result["slack_file_id"], "url": link,
                           "source": result["slug"].rsplit("-test-", 1)[0], "seconds": result["measured_seconds"]})
            remaining = pending(streak, now)
            status = "complete" if not remaining else "waiting_lunch" if remaining == ["lunch"] else "verified"
        else:
            streak.clear()
            state["resets"] += 1
            status = "reset"
        print(json.dumps({"type": kind, "status": status, "attempt": result.get("attempt"),
                          "notes": result["verdict"]["notes"], "delivery": link}))
        break
    if status == "waiting" and order == ["lunch"]:
        status = "waiting_lunch"
    state.update(last_run=run, status=status)
    ledger = load_ledger()
    ledger[STATE] = state
    save_ledger(ledger)
    print(json.dumps(state))
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as out:
        print(f"trial={status}", file=out)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as out:
        print(f"PragueKey: {len(streak)}/14 consecutive verified deliveries ({status})", file=out)
        for entry in streak:
            print(f"- [{entry['type']}]({entry['url']}) · {entry['seconds']:.1f}s", file=out)


if __name__ == "__main__":
    main()
