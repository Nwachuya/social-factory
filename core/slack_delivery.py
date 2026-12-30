"""Per-Project Dedicated Slack Channel Delivery (Powered by 1 Central `SLACK_BOT_TOKEN` + Shared Softr `projects` Table).

Architecture:
  - Only ONE `SLACK_BOT_TOKEN` is stored centrally in `social-factory`.
  - Every enrolled project resolves its dedicated Slack channel ID (`slack_channel_id` / `DrFLG`)
    live from the shared Softr `projects` table (`SOFTR_PROJECTS_DB_ID` / `SOFTR_PROJECTS_TABLE_ID`
    authenticated via `SOFTR_API_KEY`), falling back to `profile.slack_channel` (name lookup via
    `conversations.list` / `conversations.create`) when Softr has no channel ID set yet.
  - Zero internal `C0...` Slack channel IDs are hardcoded in repository files.
  - Every message posted into a project's channel is pure parseable JSON carrying
    `"status": "approved"` (with MP4 attached) or `"status": "failed_qa"` (on 2x QA failure)
    so Make.com / n8n publishing workflows never fail `JSON.parse()` or mix brands.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Mapping

from projects.base import ProjectProfile

CHANNEL_ID_RE = re.compile(r"^[CG][A-Z0-9]{8,}$")
SOFTR_API_BASE = "https://tables-api.softr.io/api/v1"
DEFAULT_SOFTR_PROJECTS_DB_ID = "eae1d514-354f-471f-ae32-819eb3fc9bb0"
DEFAULT_SOFTR_PROJECTS_TABLE_ID = "VSd4odRhaztmy1"
_SOFTR_CHANNEL_CACHE: dict[str, str] = {}


def _normalize_origin_host(url: str) -> str:
    raw = str(url or "").strip().lower()
    if not raw:
        return ""
    if "://" not in raw:
        raw = f"https://{raw}"
    parsed = urllib.parse.urlparse(raw)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path.rstrip("/")
    return f"{host}{path}" if path else host


def lookup_softr_project_channel_id(
    profile: ProjectProfile,
    *,
    environ: Mapping[str, str] | None = None,
) -> str:
    """Resolve `profile`'s `slack_channel_id` (`DrFLG`) live from the shared Softr `projects` table."""
    env = environ if environ is not None else os.environ
    api_key = str(env.get("SOFTR_API_KEY") or "").strip()
    if not api_key:
        return ""
    db_id = str(env.get("SOFTR_PROJECTS_DB_ID") or DEFAULT_SOFTR_PROJECTS_DB_ID).strip()
    tbl_id = str(env.get("SOFTR_PROJECTS_TABLE_ID") or DEFAULT_SOFTR_PROJECTS_TABLE_ID).strip()
    if not db_id or not tbl_id:
        return ""

    cache_key = f"{db_id}:{tbl_id}:{profile.project_id.lower()}"
    if cache_key in _SOFTR_CHANNEL_CACHE:
        return _SOFTR_CHANNEL_CACHE[cache_key]

    url = f"{SOFTR_API_BASE}/databases/{urllib.parse.quote(db_id)}/tables/{urllib.parse.quote(tbl_id)}/records?limit=100"
    headers = {
        "Softr-Api-Key": api_key,
        "Accept": "application/json",
        "User-Agent": "SocialFactory-SoftrSync/1.0",
    }
    body: dict[str, Any] | None = None
    try:
        req = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        if shutil.which("curl"):
            try:
                proc = subprocess.run(
                    [
                        "curl",
                        "-fsSL",
                        "--max-time",
                        "15",
                        "-H",
                        f"Softr-Api-Key: {api_key}",
                        "-H",
                        "Accept: application/json",
                        url,
                    ],
                    capture_output=True,
                    text=True,
                    check=True,
                )
                body = json.loads(proc.stdout)
            except Exception as curl_exc:
                print(f"[softr] lookup warning for {profile.project_id}: {exc} / curl: {curl_exc}", file=sys.stderr)
                return ""
        else:
            print(f"[softr] lookup warning for {profile.project_id}: {exc}", file=sys.stderr)
            return ""

    rows = body.get("data") or body.get("records") or []
    target_host = _normalize_origin_host(profile.site_origin)
    target_slug = re.sub(r"[^a-z0-9]", "", profile.project_id.lower())
    target_brand = re.sub(r"[^a-z0-9]", "", profile.brand_name.lower())

    for row in rows:
        fields = row.get("fields") or {}
        ch_val = str(fields.get("DrFLG") or fields.get("slack_channel_id") or "").strip()
        if not ch_val:
            continue
        row_site = _normalize_origin_host(str(fields.get("QrBNp") or fields.get("website") or ""))
        row_name = re.sub(r"[^a-z0-9]", "", str(fields.get("ZxvbK") or fields.get("name") or "").lower())
        if (target_host and row_site and row_site == target_host) or (
            row_name and row_name in {target_slug, target_brand}
        ):
            _SOFTR_CHANNEL_CACHE[cache_key] = ch_val
            return ch_val
    return ""


def _slack_api_call(
    method_name: str,
    token: str,
    *,
    http_method: str = "POST",
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    form_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    url = f"https://slack.com/api/{method_name}"
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    data: bytes | None = None
    headers = {"Authorization": f"Bearer {token}"}
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    elif form_body is not None:
        data = urllib.parse.urlencode(form_body).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=data, headers=headers, method=http_method)
    last_exc: Exception | None = None
    for attempt in range(1, 4):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            last_exc = exc
            if attempt < 3:
                time.sleep(1.5 * attempt)
    raise RuntimeError(f"Slack API {method_name} failed after 3 attempts: {last_exc}")


def normalize_channel_name(raw: str) -> str:
    clean = re.sub(r"[^a-z0-9_-]+", "-", (raw or "").strip().lstrip("#").lower()).strip("-")
    return clean[:80]


def _invite_workspace_admins(token: str, channel_id: str) -> None:
    """Auto-invite workspace owners/admins into a newly created project channel so it appears in their sidebar."""
    try:
        users_res = _slack_api_call("users.list", token, http_method="GET")
        if not users_res.get("ok"):
            return
        admin_ids = [
            str(u["id"])
            for u in (users_res.get("members") or [])
            if not u.get("is_bot")
            and not u.get("deleted")
            and u.get("id") != "USLACKBOT"
            and (u.get("is_owner") or u.get("is_admin"))
        ]
        if admin_ids:
            _slack_api_call(
                "conversations.invite",
                token,
                json_body={"channel": channel_id, "users": ",".join(admin_ids)},
            )
    except Exception:
        pass


def resolve_project_channel_id(
    profile: ProjectProfile,
    *,
    auto_create: bool = True,
    environ: Mapping[str, str] | None = None,
) -> tuple[str, str]:
    """Return `(bot_token, resolved_channel_id)` for `profile`'s dedicated Slack channel (Softr `projects` table first)."""
    env = environ if environ is not None else os.environ
    token = str(env.get("SLACK_BOT_TOKEN") or "").strip()

    softr_ch = lookup_softr_project_channel_id(profile, environ=env)
    configured = softr_ch or str(profile.slack_channel or "").strip()
    if not configured:
        raise ValueError(f"Project '{profile.project_id}' has no dedicated slack_channel configured.")

    if CHANNEL_ID_RE.match(configured):
        if token and configured.startswith("C"):
            try:
                _slack_api_call("conversations.join", token, json_body={"channel": configured})
            except Exception:
                pass
        return token, configured

    ch_name = normalize_channel_name(configured)
    if not token:
        return "", ch_name

    # 1. Search existing workspace channels by exact name via the single central bot token
    cursor = ""
    for _ in range(10):
        params: dict[str, Any] = {
            "types": "public_channel,private_channel",
            "exclude_archived": "true",
            "limit": 200,
        }
        if cursor:
            params["cursor"] = cursor
        res = _slack_api_call("conversations.list", token, http_method="GET", params=params)
        if not res.get("ok"):
            raise RuntimeError(f"Slack conversations.list failed: {res.get('error')}")
        for ch in res.get("channels") or []:
            if str(ch.get("name") or "").lower() == ch_name:
                ch_id = str(ch["id"])
                if not ch.get("is_member") and not ch.get("is_private"):
                    try:
                        _slack_api_call("conversations.join", token, json_body={"channel": ch_id})
                    except Exception:
                        pass
                return token, ch_id
        cursor = str(((res.get("response_metadata") or {}).get("next_cursor") or "")).strip()
        if not cursor:
            break

    if not auto_create:
        raise RuntimeError(
            f"Dedicated Slack channel '#{ch_name}' for project '{profile.project_id}' was not found."
        )

    # 2. Auto-create the project's dedicated channel and invite workspace owner/admins automatically
    created = _slack_api_call("conversations.create", token, json_body={"name": ch_name, "is_private": False})
    if not created.get("ok"):
        raise RuntimeError(f"Slack conversations.create('#{ch_name}') failed: {created.get('error')}")
    ch_id = str((created.get("channel") or {}).get("id") or "")
    if ch_id:
        _invite_workspace_admins(token, ch_id)
    return token, ch_id


def _slack_safe_json_dumps(payload: dict[str, Any]) -> str:
    """Serialize JSON with RFC-8259 `\\/` + `\\u002e` + `\\u0026` escaping so Slack never auto-links URLs/bare domains or turns `&` into `&amp;`."""
    raw = json.dumps(payload, ensure_ascii=False)
    raw = raw.replace("https://", "https:\\/\\/").replace("http://", "http:\\/\\/")
    raw = raw.replace("&", "\\u0026")
    raw = re.sub(r"\.(com|io|ai|cz|org|net|co|uk|dev|app)\b", r"\\u002e\1", raw, flags=re.IGNORECASE)
    return raw


def build_publish_json(
    profile: ProjectProfile,
    bundle: dict[str, Any],
    *,
    mgr_score: int = 5,
    resolved_channel: str = "",
) -> str:
    """Build pure parseable JSON (`status: "approved"`) with explicit content_type & delivery routing metadata."""
    caps = dict(bundle.get("captions") or {})
    unified = str(bundle.get("caption") or "").strip()
    payload: dict[str, Any] = {
        "status": "approved",
        "project": profile.project_id,
        "brand": profile.brand_name,
        "channel": resolved_channel or profile.slack_channel,
        "content_type": str(bundle.get("content_type") or "general"),
        "format": str(bundle.get("video_format") or "editorial_broll_4scene"),
        "kind": str(bundle.get("kind") or "single"),
        "delivery_urgency": str(bundle.get("delivery_urgency") or "scheduled_queue"),
        "valid_until": str(bundle.get("valid_until") or ""),
        "platforms": list(profile.active_platforms),
        "mgr_score": mgr_score,
        "slug": str(bundle.get("slug") or "reel"),
        "url": str(bundle.get("url") or ""),
        "caption": unified,
    }
    if "telegram" in profile.active_platforms or caps.get("telegram"):
        payload["telegram"] = str(caps.get("telegram") or unified).strip()
    if "youtube" in profile.active_platforms or caps.get("youtube_title"):
        payload["youtube_title"] = str(caps.get("youtube_title") or bundle.get("title") or "")[:100].strip()
        payload["youtube_caption"] = str(caps.get("youtube") or unified).strip()
    for plat in ("instagram", "facebook", "linkedin", "x"):
        if plat in profile.active_platforms or caps.get(plat):
            payload[plat] = str(caps.get(plat) or unified).strip()
    if payload["delivery_urgency"] == "review_only":
        payload.update(review_only=True, platforms=[])
    return _slack_safe_json_dumps(payload)


def build_failure_json(
    profile: ProjectProfile,
    *,
    reason: str,
    run_url: str = "",
    resolved_channel: str = "",
) -> str:
    """Build pure parseable JSON (`status: "failed_qa"`) so Make/n8n JSON parsers never crash."""
    payload = {
        "status": "failed_qa",
        "project": profile.project_id,
        "brand": profile.brand_name,
        "channel": resolved_channel or profile.slack_channel,
        "reason": reason,
        "run_url": run_url,
    }
    return _slack_safe_json_dumps(payload)


def upload_approved_reel(
    *,
    profile: ProjectProfile,
    bundle: dict[str, Any],
    mp4_path: Path,
    mgr_score: int = 5,
    environ: Mapping[str, str] | None = None,
) -> tuple[bool, str]:
    """Upload MP4 + raw parseable `status: approved` JSON to `profile`'s dedicated Slack channel."""
    token, channel_id = resolve_project_channel_id(profile, auto_create=True, environ=environ)
    publish_json = build_publish_json(profile, bundle, mgr_score=mgr_score, resolved_channel=channel_id)
    if not token or not channel_id or not mp4_path.exists():
        print(
            f"[slack] skipping upload for {profile.project_id} (token={bool(token)} channel={channel_id!r} mp4={mp4_path.exists()})",
            file=sys.stderr,
        )
        return False, channel_id

    raw_bytes = mp4_path.read_bytes()
    slug = str(bundle.get("slug") or "reel")
    filename = f"{profile.project_id}_{slug}.mp4"
    title = f"[{profile.brand_name}] {bundle.get('title') or slug}"[:140]
    if bundle.get("delivery_urgency") == "review_only":
        title = f"[TEST ONLY] {title}"

    for attempt in range(1, 4):
        try:
            info = _slack_api_call(
                "files.getUploadURLExternal",
                token,
                form_body={"filename": filename, "length": len(raw_bytes)},
            )
            if not info.get("ok"):
                print(f"[slack] getUploadURLExternal failed (attempt {attempt}): {info.get('error')}", file=sys.stderr)
                if attempt < 3:
                    time.sleep(2.0 * attempt)
                    continue
                return False, channel_id

            req2 = urllib.request.Request(
                info["upload_url"],
                data=raw_bytes,
                headers={"Content-Type": "application/octet-stream"},
                method="POST",
            )
            with urllib.request.urlopen(req2, timeout=180) as resp2:
                if resp2.status >= 400:
                    if attempt < 3:
                        time.sleep(2.0 * attempt)
                        continue
                    return False, channel_id

            res3 = _slack_api_call(
                "files.completeUploadExternal",
                token,
                json_body={
                    "files": [{"id": info["file_id"], "title": title}],
                    "channel_id": channel_id,
                    "initial_comment": publish_json,
                },
            )
            if res3.get("ok"):
                bundle["slack_file_id"] = info["file_id"]
                return True, channel_id
            print(f"[slack] completeUploadExternal not ok (attempt {attempt}): {res3.get('error')}", file=sys.stderr)
        except Exception as exc:
            print(f"[slack] upload error for {profile.project_id} (attempt {attempt}/3): {exc}", file=sys.stderr)
        if attempt < 3:
            time.sleep(2.5 * attempt)
    return False, channel_id


def post_double_failure_alert(
    *,
    profile: ProjectProfile,
    reason: str,
    run_url: str = "",
    environ: Mapping[str, str] | None = None,
) -> bool:
    """Post pure JSON `status: failed_qa` to `profile`'s dedicated Slack channel."""
    token, channel_id = resolve_project_channel_id(profile, auto_create=True, environ=environ)
    if not token or not channel_id:
        return False
    msg_json = build_failure_json(profile, reason=reason, run_url=run_url, resolved_channel=channel_id)
    try:
        res = _slack_api_call(
            "chat.postMessage",
            token,
            json_body={"channel": channel_id, "text": msg_json},
        )
        return bool(res.get("ok"))
    except Exception as exc:
        print(f"[slack] failure alert error for {profile.project_id}: {exc}", file=sys.stderr)
        return False
