"""Unit tests for the Marketing OS 14-brand render-only cloud adapter."""

from __future__ import annotations

import os
import unittest

import render_marketing_os as rmo


def _sample_bundle(slug: str = "openittenders") -> dict:
    nar = (
        "You qualify public software tenders faster by checking mandatory participation thresholds before allocating proposal writing hours to an open competition with strict submission rules."
    )
    return {
        "schema_version": 1,
        "render_only": True,
        "accept_prepared_script_only": True,
        "renderer_ai_calls_allowed": False,
        "generation_key": f"{slug}_2027-01-04_video_educational_video_1",
        "product_slug": slug,
        "display_domain": rmo.BRAND_CONFIGS[slug]["domain_label"],
        "approved_voice": "Cada",
        "voice_speed": 0.88,
        "end_hold_seconds": 2.25,
        "drive_folder_id": "1EWQ16Am0fZF0hY1vNB-7cuRvqvb-kBPc",
        "cover": {"phrase": "Check Tender Rules First"},
        "scenes": [
            {"id": "hook", "narration": nar, "on_screen_headline": "Verify Tender Fit Early", "on_screen_points": ["Published notice period", "Authority deadline"], "visible_controls": "Stage card 1"},
            {"id": "breakdown", "narration": nar, "on_screen_headline": "Check Mandatory Thresholds", "on_screen_points": ["Minimum notice days", "Document availability"], "visible_controls": "Stage card 2"},
            {"id": "signals", "narration": nar, "on_screen_headline": "Account For Exceptions", "on_screen_points": ["Urgency conditions", "Electronic submission"], "visible_controls": "Stage card 3"},
            {"id": "cta", "narration": nar, "on_screen_headline": "Review Live IT Tenders", "on_screen_points": [rmo.BRAND_CONFIGS[slug]["domain_label"], "Link in bio"], "visible_controls": "CTA click"},
        ],
    }


class TestMarketingOSRenderOnly(unittest.TestCase):
    def test_all_14_brands_configured_and_render_flat_stage_html(self) -> None:
        self.assertEqual(len(rmo.BRAND_CONFIGS), 14)
        for slug in rmo.BRAND_CONFIGS:
            bundle = _sample_bundle(slug)
            rmo.validate_prepared_bundle(bundle)
            encoded = rmo.encode_prepared_payload({"content_id": "rec12345678901", "bundle": bundle})
            self.assertLess(len(encoded), 4000)
            decoded = rmo.decode_prepared_payload(encoded)
            self.assertEqual(decoded["bundle"]["product_slug"], slug)
            brand_name, visuals, queries = rmo.build_brand_visuals(slug)
            self.assertTrue(brand_name)
            self.assertGreaterEqual(len(queries), 2)
            html_doc = rmo.build_flat_stage_html(
                brand_name=brand_name,
                visuals=visuals,
                scenes=bundle["scenes"],
                chunks=[{"start": 0.0, "end": 1.2, "words": [{"t": 0.0, "d": 0.3, "w": "Verify"}]}],
                timings=[{"key": s["id"], "start": i * 24.0, "dur": 24.0} for i, s in enumerate(bundle["scenes"])],
                total_sec=96.0,
                cover_phrase="Check Tender Rules First",
            )
            self.assertNotIn("Inter", html_doc)
            self.assertNotIn("Geist", html_doc)
            self.assertIn(visuals.domain_label, html_doc)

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

        stutter = _sample_bundle("praguekey")
        stutter["scenes"][0]["narration"] = "You check the the lease terms carefully before signing any rental contract in Prague districts with strict handover rules."
        with self.assertRaises(ValueError):
            rmo.validate_prepared_bundle(stutter)

        with self.assertRaises(ValueError):
            rmo.notify_make_callback("https://evil.example.com/hook", {})


if __name__ == "__main__":
    unittest.main()
