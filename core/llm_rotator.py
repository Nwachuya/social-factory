"""Env-driven multi-key / multi-model LLM rotator (Gemini -> Groq).

Zero hardcoded model names: reads comma-separated slots strictly from
GEMINI_API_KEY / GEMINI_MODEL and GROQ_API_KEY / GROQ_MODEL, iterating the
full (model x key) matrix while skipping downed models (503/404/timeout) and
revoked keys (401/403) immediately, and rotating keys on per-key 429s.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Mapping


def build_provider_slots(environ: Mapping[str, str] | None = None) -> list[tuple[str, str, str]]:
    """Build ordered `(provider, api_key, model_id)` slots across the full `models x keys` matrix."""
    env = environ if environ is not None else os.environ
    slots: list[tuple[str, str, str]] = []

    for provider, key_vars, model_vars in (
        ("gemini", ("GEMINI_API_KEY", "GEMINI_API_KEYS"), ("GEMINI_MODEL", "GEMINI_MODELS")),
        ("groq", ("GROQ_API_KEY", "GROQ_API_KEYS"), ("GROQ_MODEL", "GROQ_MODELS")),
    ):
        raw_keys = ",".join(str(env.get(kv) or "") for kv in key_vars)
        raw_models = ",".join(str(env.get(mv) or "") for mv in model_vars)
        keys = list(dict.fromkeys(k.strip() for k in raw_keys.split(",") if k.strip()))
        models = list(dict.fromkeys(m.strip() for m in raw_models.split(",") if m.strip()))
        if not keys or not models:
            continue
        for m_idx, m in enumerate(models):
            for k_offset in range(len(keys)):
                k = keys[(m_idx + k_offset) % len(keys)]
                pair = (provider, k, m)
                if pair not in slots:
                    slots.append(pair)
    return slots


def extract_json_object(raw_text: str) -> dict[str, Any] | None:
    """Extract the first valid JSON object from an LLM text response."""
    cleaned = str(raw_text or "").strip()
    if not cleaned:
        return None
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(cleaned[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            return None
    return None


def call_llm_json(
    prompt: str,
    *,
    temperature: float = 0.25,
    timeout_sec: int = 15,
    environ: Mapping[str, str] | None = None,
    exclude_model: str = "",
    used_models: list[str] | None = None,
    schema: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Call configured LLM slots in order and return a parsed JSON dict (or None)."""
    slots = build_provider_slots(environ)
    dead_models: set[tuple[str, str]] = set()
    dead_keys: set[tuple[str, str]] = set()

    for provider, api_key, model in slots:
        if model == exclude_model:
            continue
        if (provider, model) in dead_models or (provider, api_key) in dead_keys:
            continue
        try:
            if provider == "gemini":
                url = (
                    "https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{urllib.parse.quote(model, safe='')}:generateContent"
                    f"?key={urllib.parse.quote(api_key, safe='')}"
                )
                payload: dict[str, Any] = {
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {
                        "responseMimeType": "application/json",
                        "temperature": temperature,
                    },
                }
                if schema:
                    payload["generationConfig"]["responseJsonSchema"] = schema
                headers = {"Content-Type": "application/json"}
            else:
                url = "https://api.groq.com/openai/v1/chat/completions"
                payload = {
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": temperature,
                    "response_format": {"type": "json_object"},
                }
                headers = {
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                    "User-Agent": "SocialFactory-Core/1.0",
                }
                if schema:
                    payload["response_format"] = {
                        "type": "json_schema",
                        "json_schema": {"name": "social_factory_copy", "strict": True, "schema": schema},
                    }

            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            if provider == "gemini":
                parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
                text = "".join(str(p.get("text") or "") for p in parts if isinstance(p, dict))
            else:
                text = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "")

            parsed = extract_json_object(text)
            if parsed is not None:
                if used_models is not None:
                    used_models.append(model)
                return parsed
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                dead_keys.add((provider, api_key))
            elif exc.code in (400, 404, 500, 502, 503, 504):
                dead_models.add((provider, model))
            print(f"[llm-rotator] {provider}({model}) HTTP {exc.code}", file=sys.stderr)
        except Exception as exc:
            # Socket timeout / connection reset on an overloaded model -> skip remaining keys for this model
            dead_models.add((provider, model))
            print(f"[llm-rotator] {provider}({model}) error: {exc}", file=sys.stderr)

    return None
