"""Central deduplication & round-robin project rotation ledger.

Stores posted items centrally in `state/posted_ledger.json` so individual
project repositories never need a `social_status` database column or secret.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_LEDGER_PATH = Path(__file__).resolve().parent.parent / "state" / "posted_ledger.json"


def load_ledger(path: Path = DEFAULT_LEDGER_PATH) -> dict[str, Any]:
    if not path.exists():
        return {"version": 1, "last_project": "", "posted": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("version", 1)
            data.setdefault("last_project", "")
            data.setdefault("posted", {})
            return data
    except Exception:
        pass
    return {"version": 1, "last_project": "", "posted": {}}


def save_ledger(data: dict[str, Any], path: Path = DEFAULT_LEDGER_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def is_item_posted(project_id: str, item_key: str, *, path: Path = DEFAULT_LEDGER_PATH) -> bool:
    ledger = load_ledger(path)
    proj_map = (ledger.get("posted") or {}).get(project_id) or {}
    return str(item_key).strip() in proj_map


def get_posted_keys(project_id: str, *, path: Path = DEFAULT_LEDGER_PATH) -> set[str]:
    ledger = load_ledger(path)
    proj_map = (ledger.get("posted") or {}).get(project_id) or {}
    return set(proj_map.keys())


def record_posted_item(
    *,
    project_id: str,
    item_key: str,
    url: str,
    kind: str = "single",
    max_history_per_project: int = 1500,
    path: Path = DEFAULT_LEDGER_PATH,
) -> None:
    ledger = load_ledger(path)
    posted = ledger.setdefault("posted", {})
    proj_map: dict[str, Any] = posted.setdefault(project_id, {})
    now_iso = datetime.now(timezone.utc).isoformat()
    proj_map[str(item_key).strip()] = {
        "url": url,
        "kind": kind,
        "posted_at": now_iso,
    }
    if len(proj_map) > max_history_per_project:
        sorted_items = sorted(
            proj_map.items(),
            key=lambda kv: str((kv[1] or {}).get("posted_at") or ""),
        )
        for old_key, _ in sorted_items[: len(proj_map) - max_history_per_project]:
            proj_map.pop(old_key, None)
    ledger["last_project"] = project_id
    save_ledger(ledger, path)


def advance_last_project(project_id: str, *, path: Path = DEFAULT_LEDGER_PATH) -> None:
    """Advance `last_project` even on skipped/QA-blocked ticks so round-robin never gets stuck on one project."""
    ledger = load_ledger(path)
    ledger["last_project"] = project_id
    save_ledger(ledger, path)


def merge_ledger_data(remote_data: dict[str, Any], local_data: dict[str, Any]) -> dict[str, Any]:
    """Deterministically union-merge two posted_ledger.json dicts so concurrent CI runs never conflict."""
    merged_posted: dict[str, dict[str, Any]] = {}
    for src in (remote_data, local_data):
        for proj_id, items in ((src or {}).get("posted") or {}).items():
            if not isinstance(items, dict):
                continue
            dest = merged_posted.setdefault(proj_id, {})
            for item_k, meta in items.items():
                dest[item_k] = meta
    last_proj = str((local_data or {}).get("last_project") or (remote_data or {}).get("last_project") or "")
    return {**remote_data, **local_data, "version": 1, "last_project": last_proj, "posted": merged_posted}


def pick_next_project_id(enabled_project_ids: list[str], *, path: Path = DEFAULT_LEDGER_PATH) -> str:
    """Round-robin pick the next enabled project after `last_project`."""
    if not enabled_project_ids:
        raise ValueError("No enabled projects registered in Social Factory.")
    ledger = load_ledger(path)
    last = str(ledger.get("last_project") or "").strip()
    if last in enabled_project_ids:
        idx = (enabled_project_ids.index(last) + 1) % len(enabled_project_ids)
        return enabled_project_ids[idx]
    return enabled_project_ids[0]
