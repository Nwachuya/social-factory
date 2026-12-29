"""Unit tests for bespoke per-business Marketing OS render engines."""

from __future__ import annotations

import inspect
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import render_marketing_os as rmo


def _sample_bundle(slug: str, engine: str = "") -> dict:
    nar = (
        "You qualify public software tenders faster by checking mandatory participation thresholds before allocating proposal writing hours to an open competition with strict submission rules."
    )
    bcfg = rmo.BRAND_CONFIGS[slug]
    return {
        "schema_version": 2,
        "render_only": True,
        "accept_prepared_script_only": True,
        "renderer_ai_calls_allowed": False,
        "generation_key": f"{slug}_2027-01-04_video_educational_video_1",
        "product_slug": slug,
        "engine": engine or bcfg["default_engine"],
        "live_url": bcfg["default_url"],
        "display_domain": bcfg["domain_label"],
        "approved_voice": "Cada",
        "voice_speed": 0.88,
        "end_hold_seconds": 2.25,
        "drive_folder_id": "1EWQ16Am0fZF0hY1vNB-7cuRvqvb-kBPc",
        "cover": {"phrase": "Check Rules First"},
        "domain_visual": {
            "ledger_headers": list(bcfg["headers"]),
            "ledger_rows": [
                {"primary": "Primary item one", "secondary": "Supporting verified detail", "right_primary": "$120.00", "right_secondary": "Verified"},
                {"primary": "Primary item two", "secondary": "Second verified scope line", "right_primary": "25 days", "right_secondary": "Statutory"},
            ],
        },
        "scenes": [
            {"id": "hook", "narration": nar, "on_screen_headline": "Verify Fit Early", "on_screen_points": ["Published notice period", "Authority deadline"], "visible_controls": "Live UI"},
            {"id": "breakdown", "narration": nar, "on_screen_headline": "Check Mandatory Thresholds", "on_screen_points": ["Minimum notice days", "Document availability"], "visible_controls": "Live UI"},
            {"id": "signals", "narration": nar, "on_screen_headline": "Account For Exceptions", "on_screen_points": ["Urgency conditions", "Electronic submission"], "visible_controls": "Live UI"},
            {"id": "cta", "narration": nar, "on_screen_headline": "Open Live Tool", "on_screen_points": [bcfg["domain_label"], "Link in bio"], "visible_controls": "CTA click"},
        ],
    }


class TestBespokeMarketingOSRenderers(unittest.TestCase):
    def test_all_14_brands_render_distinct_bespoke_engines_without_banned_fonts(self) -> None:
        self.assertEqual(len(rmo.BRAND_CONFIGS), 14)
        for slug, cfg in rmo.BRAND_CONFIGS.items():
            bundle = _sample_bundle(slug)
            rmo.validate_prepared_bundle(bundle)
            html_doc = rmo.build_domain_instrument_html(
                bundle=bundle,
                chunks=[{"start": 0.0, "end": 1.2, "words": [{"t": 0.0, "d": 0.3, "w": "Verify"}]}],
                duration_sec=46.0,
            )
            self.assertNotIn("Inter", html_doc)
            self.assertNotIn("Geist", html_doc)
            self.assertNotIn("Switzer", html_doc)
            self.assertIn("Schibsted Grotesk", html_doc)
            self.assertIn(cfg["domain_label"], html_doc)

        dili_html = rmo.build_domain_instrument_html(bundle=_sample_bundle("diliguard", "diliguard_checkout_sim"), chunks=[], duration_sec=45.0)
        self.assertIn("Shopify Checkout", dili_html)
        self.assertIn("Soft Mode", dili_html)

        ife_html = rmo.build_domain_instrument_html(bundle=_sample_bundle("ife", "ife_code_inspector"), chunks=[], duration_sec=45.0)
        self.assertIn("POST /v1/extract", ife_html)
        self.assertIn("Red Hat Mono", ife_html)

        slx_html = rmo.build_domain_instrument_html(bundle=_sample_bundle("sluxia-automations", "sluxia_workflow_canvas"), chunks=[], duration_sec=45.0)
        self.assertIn("NODE 01", slx_html)

    def test_rejects_ai_enabled_or_stuttered_bundles_and_purges_ai_keys(self) -> None:
        os.environ["GEMINI_API_KEY"] = "dummy"
        os.environ["GROQ_API_KEY"] = "dummy"
        rmo.purge_external_ai_env()
        self.assertNotIn("GEMINI_API_KEY", os.environ)
        self.assertNotIn("GROQ_API_KEY", os.environ)

        bad = _sample_bundle("agentmink")
        bad["renderer_ai_calls_allowed"] = True
        with self.assertRaises(ValueError):
            rmo.validate_prepared_bundle(bad)

    def test_fullbleed_gate_and_viewport_screencast_parity(self) -> None:
        # Ensure Playwright screencast contexts never mix 450x800 viewport with 1080x1920 record_video_size
        src_live = inspect.getsource(rmo._record_live_browser_segment)
        src_html = inspect.getsource(rmo._record_html_segment)
        self.assertIn('record_video_size={"width": 450, "height": 800}', src_live)
        self.assertIn("device_scale_factor=1", src_live)
        self.assertIn('viewport={"width": 1080, "height": 1920}', src_html)
        self.assertIn('record_video_size={"width": 1080, "height": 1920}', src_html)

        if shutil.which("ffmpeg"):
            with tempfile.TemporaryDirectory() as td:
                padded = Path(td) / "padded.mp4"
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=#F2F2F2:s=1080x1920:d=2",
                        "-vf", "drawbox=x=0:y=0:w=450:h=800:color=#111827@1:t=fill",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(padded),
                    ],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                with self.assertRaises(RuntimeError):
                    rmo.assert_fullbleed_mp4(padded, 2.0)


if __name__ == "__main__":
    unittest.main()
