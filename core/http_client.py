"""Resilient 3-tier JSON HTTP fetcher (`urllib` Chrome UA -> `curl` HTTP/2 -> Playwright Chromium).

Eliminates Cloudflare Bot-Fight / Browser-Integrity `HTTP 403` failures from GitHub Actions
Azure datacenter runner IPs across all Cloudflare-fronted HQ projects.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import urllib.request
from typing import Any

CHROME_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def fetch_json_resilient(url: str, *, timeout_sec: int = 25) -> Any:
    """Fetch and parse JSON using 3 tiers: urllib Chrome UA -> system curl -> Playwright Chromium."""
    headers = {
        "User-Agent": CHROME_UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
    }

    # Tier 1: Python urllib with full Chrome headers
    err1 = ""
    try:
        req = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        err1 = str(exc)

    # Tier 2: System curl (OpenSSL / HTTP2 TLS fingerprint)
    err2 = ""
    if shutil.which("curl"):
        try:
            proc = subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "--max-time",
                    str(timeout_sec),
                    "-H",
                    f"User-Agent: {CHROME_UA}",
                    "-H",
                    "Accept: application/json, text/plain, */*",
                    "-H",
                    "Accept-Language: en-US,en;q=0.9",
                    url,
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            return json.loads(proc.stdout)
        except Exception as exc:
            err2 = str(exc)

    # Tier 3: Headless Playwright Chromium (authentic Chromium TLS + JS stack)
    err3 = ""
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(user_agent=CHROME_UA, locale="en-US")
            try:
                api_resp = context.request.get(
                    url,
                    headers={"Accept": "application/json, text/plain, */*"},
                    timeout=timeout_sec * 1000,
                )
                if api_resp.ok:
                    data = api_resp.json()
                    context.close()
                    browser.close()
                    return data
                page = context.new_page()
                resp = page.goto(url, wait_until="domcontentloaded", timeout=timeout_sec * 1000)
                body_txt = page.evaluate("() => document.body ? document.body.innerText : ''")
                status = resp.status if resp else 0
                context.close()
                browser.close()
                if status == 200 and body_txt:
                    return json.loads(body_txt)
                err3 = f"Playwright HTTP {status}"
            except Exception as inner_exc:
                context.close()
                browser.close()
                err3 = str(inner_exc)
    except Exception as exc:
        err3 = str(exc)

    print(
        f"[http_client] All 3 fetch tiers failed for {url} | urllib={err1} | curl={err2} | playwright={err3}",
        file=sys.stderr,
    )
    raise RuntimeError(f"Failed to fetch JSON from {url} (urllib: {err1}; curl: {err2}; playwright: {err3})")
