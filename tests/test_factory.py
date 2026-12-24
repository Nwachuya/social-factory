"""Unit tests for Central Social Factory (`core/` + `projects/`)."""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.ledger import (  # noqa: E402
    get_posted_keys,
    is_item_posted,
    pick_next_project_id,
    record_posted_item,
)
from core.llm_rotator import build_provider_slots, extract_json_object  # noqa: E402
from core.mgr_gate import evaluate_bundle, run_hard_qa  # noqa: E402
from core.recorder import build_karaoke_chunks  # noqa: E402
from core.slack_delivery import (  # noqa: E402
    build_failure_json,
    build_publish_json,
    resolve_project_channel_id,
)
from core.speech import (  # noqa: E402
    amount_currency_to_words,
    int_to_words,
    iso_date_to_words,
    normalize_for_speech,
)
from projects.base import CandidateItem, MgrRules, ProjectProfile  # noqa: E402
from projects.openittenders.profile import (  # noqa: E402
    PROFILE as OIT_PROFILE,
    build_openittenders_copy,
)
from projects.registry import validate_profiles  # noqa: E402


class TestSocialFactoryCore(unittest.TestCase):
    def test_speech_word_expansion_and_domain_pronunciation(self) -> None:
        self.assertEqual(int_to_words(42), "forty-two")
        self.assertEqual(amount_currency_to_words(250_000, "GBP"), "two hundred and fifty thousand pounds")
        self.assertEqual(amount_currency_to_words(1_400_000, "USD"), "one point four million U S dollars")
        self.assertEqual(iso_date_to_words("2027-01-05"), "January fifth, twenty twenty-seven")
        spoken = normalize_for_speech(
            "Check openittenders.com and findmeatool.com",
            {"openittenders.com": "Open I T Tenders dot com", "findmeatool.com": "Find Me A Tool dot com"},
        )
        self.assertIn("Open I T Tenders dot com", spoken)
        self.assertIn("Find Me A Tool dot com", spoken)

    def test_central_ledger_deduplication_and_round_robin(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "posted_ledger.json"
            enabled = ["openittenders", "findmeatool", "praguekey"]
            self.assertEqual(pick_next_project_id(enabled, path=lp), "openittenders")

            record_posted_item(
                project_id="openittenders",
                item_key="uk-fts-cloud-1",
                url="https://openittenders.com/tender/uk-fts-cloud-1/",
                path=lp,
            )
            self.assertTrue(is_item_posted("openittenders", "uk-fts-cloud-1", path=lp))
            self.assertFalse(is_item_posted("findmeatool", "uk-fts-cloud-1", path=lp))
            self.assertEqual(get_posted_keys("openittenders", path=lp), {"uk-fts-cloud-1"})
            self.assertEqual(pick_next_project_id(enabled, path=lp), "findmeatool")

            record_posted_item(
                project_id="findmeatool",
                item_key="cursor-tool",
                url="https://findmeatool.com/tool/cursor/",
                path=lp,
            )
            self.assertEqual(pick_next_project_id(enabled, path=lp), "praguekey")

    def test_unique_dedicated_channel_enforced_per_enrolled_project(self) -> None:
        p1 = ProjectProfile(
            project_id="openittenders",
            brand_name="Open IT Tenders",
            spoken_domain="Open I T Tenders dot com",
            site_origin="https://openittenders.com",
            slack_channel="social-openittenders",
        )
        p2_dup = ProjectProfile(
            project_id="findmeatool",
            brand_name="FindMeATool",
            spoken_domain="Find Me A Tool dot com",
            site_origin="https://findmeatool.com",
            slack_channel="#social-openittenders",
        )
        p3_missing = ProjectProfile(
            project_id="praguekey",
            brand_name="PragueKey",
            spoken_domain="Prague Key dot com",
            site_origin="https://praguekey.com",
            slack_channel="",
            enabled=True,
        )
        with self.assertRaises(ValueError):
            validate_profiles([p1, p2_dup])
        with self.assertRaises(ValueError):
            validate_profiles([p3_missing])

    def test_single_bot_resolves_and_auto_creates_per_project_channels(self) -> None:
        fmat = ProjectProfile(
            project_id="findmeatool",
            brand_name="FindMeATool",
            spoken_domain="Find Me A Tool dot com",
            site_origin="https://findmeatool.com",
            slack_channel="social-findmeatool",
        )
        calls: list[tuple[str, dict | None]] = []

        def fake_slack_api(method_name, token, *, http_method="POST", params=None, json_body=None, form_body=None):
            calls.append((method_name, json_body or params))
            if method_name == "conversations.list":
                return {"ok": True, "channels": [{"id": "C0111OIT99", "name": "social-openittenders", "is_member": True}]}
            if method_name == "conversations.create":
                return {"ok": True, "channel": {"id": "C0222FMAT88", "name": "social-findmeatool"}}
            return {"ok": True}

        with mock.patch("core.slack_delivery._slack_api_call", side_effect=fake_slack_api):
            tok1, ch1 = resolve_project_channel_id(OIT_PROFILE, environ={"SLACK_BOT_TOKEN": "xoxb-central"})
            tok2, ch2 = resolve_project_channel_id(fmat, environ={"SLACK_BOT_TOKEN": "xoxb-central"})

        self.assertEqual((tok1, ch1), ("xoxb-central", "C0D0UMGN1EC"))
        self.assertEqual((tok2, ch2), ("xoxb-central", "C0222FMAT88"))
        self.assertNotEqual(ch1, ch2)
        self.assertTrue(any(m == "conversations.join" for m, _ in calls))
        self.assertTrue(any(m == "conversations.create" for m, _ in calls))

    def test_llm_rotator_has_zero_hardcoded_models(self) -> None:
        self.assertEqual(build_provider_slots({}), [])
        slots = build_provider_slots(
            {
                "GEMINI_API_KEY": "gk1,gk2",
                "GEMINI_MODEL": "gem-a",
                "GROQ_API_KEY": "rq1",
                "GROQ_MODEL": "grq-a,grq-b",
            }
        )
        self.assertEqual(
            slots,
            [
                ("gemini", "gk1", "gem-a"),
                ("gemini", "gk2", "gem-a"),
                ("groq", "rq1", "grq-a"),
                ("groq", "rq1", "grq-b"),
            ],
        )
        self.assertEqual(extract_json_object('```json\n{"score": 5}\n```'), {"score": 5})

    def test_approved_and_failure_payloads_are_pure_parseable_json(self) -> None:
        item = CandidateItem(
            item_key="us-austin-llm-1",
            slug="us-austin-llm-1",
            title="RFP 5300 - Enterprise Closed LLM Platform",
            url="https://openittenders.com/tender/us-austin-llm-1/",
            summary="Deploy an enterprise closed LLM platform for regulatory search.",
            meta={
                "region": "US",
                "buyer": {"name": "City of Austin"},
                "budget": {"amount": 450000, "currency": "USD"},
                "deadline_at": "2027-01-15",
                "brief_preview": {
                    "first_deliverable": "Deploy a closed large language model tailored for regulatory queries.",
                    "deliverables_count": 4,
                    "mandatory_gates_count": 5,
                },
            },
        )
        bundle = build_openittenders_copy(item)
        verdict = evaluate_bundle(OIT_PROFILE, bundle, check_media=False, use_llm=False)
        self.assertEqual(verdict["decision"], "APPROVED", verdict)

        approved_parsed = json.loads(build_publish_json(OIT_PROFILE, bundle, mgr_score=5))
        self.assertEqual(approved_parsed["status"], "approved")
        self.assertEqual(approved_parsed["project"], "openittenders")
        self.assertEqual(approved_parsed["channel"], "C0D0UMGN1EC")
        self.assertEqual(approved_parsed["mgr_score"], 5)
        self.assertNotIn("http", approved_parsed["caption"])
        self.assertIn("https://openittenders.com/tender/us-austin-llm-1/", approved_parsed["x"])

        failed_parsed = json.loads(build_failure_json(OIT_PROFILE, reason="Blank frame 0", run_url="https://github.com/r/1"))
        self.assertEqual(failed_parsed["status"], "failed_qa")
        self.assertEqual(failed_parsed["project"], "openittenders")
        self.assertEqual(failed_parsed["channel"], "C0D0UMGN1EC")

    def test_per_project_mgr_rules_isolate_brand_constraints(self) -> None:
        bad_oit = {
            "voiceover_script": "This contract runs on Cloudflare Workers. Visit Open I T Tenders dot com and start your three-day free trial.",
            "caption": "Cloud Platform\nBuyer: NHS\nDetails in bio",
            "captions": {
                "x": "Cloud Platform\nhttps://openittenders.com/tender/a/",
                "linkedin": "Cloud Platform\nhttps://openittenders.com/tender/a/",
            },
        }
        oit_failures = run_hard_qa(bad_oit, OIT_PROFILE.mgr_rules, check_media=False)
        self.assertTrue(any("cloudflare" in f.lower() for f in oit_failures), oit_failures)

        fmat_profile = ProjectProfile(
            project_id="findmeatool",
            brand_name="FindMeATool",
            spoken_domain="Find Me A Tool dot com",
            site_origin="https://findmeatool.com",
            slack_channel="social-findmeatool",
            mgr_rules=MgrRules(
                required_spoken_phrases=("find me a tool dot com",),
                forbidden_regex=re.compile(r"\b\d[\d,]*\+?\s+(?:ai\s+)?tools\b", re.IGNORECASE),
            ),
        )
        bad_fmat = {
            "voiceover_script": "Compare this pricing across 1,000+ AI tools on Find Me A Tool dot com right from the directory.",
            "caption": "Verified Tool Pricing\nSee link in bio",
            "captions": {
                "x": "Verified Tool Pricing\nhttps://findmeatool.com/tool/x/",
                "linkedin": "Verified Tool Pricing\nhttps://findmeatool.com/tool/x/",
            },
        }
        fmat_failures = run_hard_qa(bad_fmat, fmat_profile.mgr_rules, check_media=False)
        self.assertTrue(any("1,000+ AI tools" in f for f in fmat_failures), fmat_failures)

    def test_karaoke_chunk_grouping(self) -> None:
        words = [
            {"text": "City", "offset_sec": 0.1, "duration_sec": 0.2},
            {"text": "of", "offset_sec": 0.3, "duration_sec": 0.1},
            {"text": "Austin", "offset_sec": 0.4, "duration_sec": 0.3},
            {"text": "opened", "offset_sec": 0.7, "duration_sec": 0.25},
            {"text": "bids.", "offset_sec": 1.0, "duration_sec": 0.3},
        ]
        chunks = build_karaoke_chunks(words, chunk_size=4)
        self.assertEqual(len(chunks), 2)
        self.assertEqual(len(chunks[0]["words"]), 4)
        self.assertEqual(chunks[1]["words"][0]["t"], "bids.")


if __name__ == "__main__":
    unittest.main()
