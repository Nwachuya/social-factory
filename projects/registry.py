"""Central registry of all project profiles connected to Social Factory.

Enforces strictly 1 dedicated, unique Slack channel per enrolled project.
"""

from __future__ import annotations

from typing import Iterable

from projects.base import ProjectProfile
from projects.openittenders.profile import PROFILE as OPENITTENDERS_PROFILE


def validate_profiles(profiles: Iterable[ProjectProfile]) -> dict[str, ProjectProfile]:
    """Ensure every enrolled project has a non-empty, unique Slack channel."""
    registry: dict[str, ProjectProfile] = {}
    seen_channels: dict[str, str] = {}
    seen_envs: dict[str, str] = {}

    for prof in profiles:
        pid = (prof.project_id or "").strip().lower()
        if not pid:
            raise ValueError("ProjectProfile missing project_id.")
        if pid in registry:
            raise ValueError(f"Duplicate project_id '{pid}' in registry.")

        raw_ch = (prof.slack_channel or "").strip().lstrip("#").lower()
        if prof.enabled and not raw_ch:
            raise ValueError(f"Enrolled project '{pid}' must declare a dedicated slack_channel.")
        if raw_ch:
            if raw_ch in seen_channels:
                other = seen_channels[raw_ch]
                raise ValueError(
                    f"Projects '{other}' and '{pid}' cannot share Slack channel '{prof.slack_channel}'. "
                    "Each enrolled project must have its own dedicated Slack channel."
                )
            seen_channels[raw_ch] = pid

        raw_env = (prof.slack_channel_env or "").strip()
        if raw_env:
            if raw_env in seen_envs:
                other = seen_envs[raw_env]
                raise ValueError(f"Projects '{other}' and '{pid}' cannot share slack_channel_env '{raw_env}'.")
            seen_envs[raw_env] = pid

        registry[pid] = prof

    return registry


ALL_PROFILES: dict[str, ProjectProfile] = validate_profiles(
    [
        OPENITTENDERS_PROFILE,
    ]
)


def get_profile(project_id: str) -> ProjectProfile:
    key = (project_id or "").strip().lower()
    if key not in ALL_PROFILES:
        known = ", ".join(sorted(ALL_PROFILES.keys()))
        raise KeyError(f"Unknown project '{project_id}'. Registered projects: {known}")
    return ALL_PROFILES[key]


def list_enabled_profiles() -> list[ProjectProfile]:
    return [p for p in ALL_PROFILES.values() if p.enabled]
