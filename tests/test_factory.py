"""Unit tests for Central Social Factory (`core/` + `projects/openittenders` + `projects/praguekey`)."""

from __future__ import annotations

import json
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
from core.mgr_gate import _word_coverage_ratio, detect_stutter_or_repetition, evaluate_bundle, run_hard_qa  # noqa: E402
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
from projects.base import CandidateItem, ProjectProfile  # noqa: E402
from projects.openittenders.profile import (  # noqa: E402
    PROFILE as OIT_PROFILE,
    build_openittenders_bundle,
)
from projects.praguekey.profile import (  # noqa: E402
    INTERACTIVE_TOOLS,
    PROFILE as PK_PROFILE,
    build_praguekey_bundle,
)
from projects.registry import ALL_PROFILES, validate_profiles  # noqa: E402


class TestSocialFactoryCore(unittest.TestCase):
    def test_speech_word_expansion_and_domain_pronunciation(self) -> None:
        self.assertEqual(int_to_words(42), "forty-two")
        self.assertEqual(amount_currency_to_words(250_000, "GBP"), "two hundred and fifty thousand pounds")
        self.assertEqual(amount_currency_to_words(15_500, "CZK"), "fifteen thousand five hundred Czech crowns")
        self.assertEqual(amount_currency_to_words(29_000, "CZK"), "twenty-nine thousand Czech crowns")
        self.assertEqual(iso_date_to_words("2027-01-05"), "January fifth, twenty twenty-seven")
        spoken = normalize_for_speech(
            "Check openittenders.com & praguekey.com",
            {"openittenders.com": "Open I T Tenders dot com", "praguekey.com": "Prague Key dot com"},
        )
        self.assertIn("Open I T Tenders dot com", spoken)
        self.assertIn(" and ", spoken)
        self.assertIn("Prague Key dot com", spoken)

    def test_registry_has_openittenders_and_praguekey_on_distinct_channels(self) -> None:
        self.assertIn("openittenders", ALL_PROFILES)
        self.assertIn("praguekey", ALL_PROFILES)
        self.assertEqual(ALL_PROFILES["openittenders"].slack_channel, "openittenders")
        self.assertEqual(ALL_PROFILES["praguekey"].slack_channel, "praguekey")

    def test_central_ledger_deduplication_and_round_robin(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "posted_ledger.json"
            enabled = ["openittenders", "praguekey"]
            self.assertEqual(pick_next_project_id(enabled, path=lp), "openittenders")

            record_posted_item(
                project_id="openittenders",
                item_key="uk-fts-cloud-1",
                url="https://openittenders.com/tender/uk-fts-cloud-1/",
                path=lp,
            )
            self.assertTrue(is_item_posted("openittenders", "uk-fts-cloud-1", path=lp))
            self.assertFalse(is_item_posted("praguekey", "uk-fts-cloud-1", path=lp))
            self.assertEqual(get_posted_keys("openittenders", path=lp), {"uk-fts-cloud-1"})
            self.assertEqual(pick_next_project_id(enabled, path=lp), "praguekey")

    def test_unique_dedicated_channel_enforced_per_enrolled_project(self) -> None:
        p1 = ProjectProfile(
            project_id="openittenders",
            brand_name="Open IT Tenders",
            spoken_domain="Open I T Tenders dot com",
            site_origin="https://openittenders.com",
            slack_channel="openittenders",
        )
        p2_dup = ProjectProfile(
            project_id="praguekey",
            brand_name="PragueKey",
            spoken_domain="Prague Key dot com",
            site_origin="https://praguekey.com",
            slack_channel="openittenders",
        )
        with self.assertRaises(ValueError):
            validate_profiles([p1, p2_dup])

    def test_single_bot_resolves_softr_and_auto_creates_per_project_channels(self) -> None:
        fmat = ProjectProfile(
            project_id="findmeatool",
            brand_name="FindMeATool",
            spoken_domain="Find Me A Tool dot com",
            site_origin="https://findmeatool.com",
            slack_channel="findmeatool",
        )
        calls: list[tuple[str, dict | None]] = []

        def fake_slack_api(method_name, token, *, http_method="POST", params=None, json_body=None, form_body=None):
            calls.append((method_name, json_body or params))
            if method_name == "conversations.list":
                return {"ok": True, "channels": []}
            if method_name == "conversations.create":
                return {"ok": True, "channel": {"id": "C_TEST_FMAT", "name": "findmeatool"}}
            return {"ok": True}

        with (
            mock.patch("core.slack_delivery._slack_api_call", side_effect=fake_slack_api),
            mock.patch(
                "core.slack_delivery.lookup_softr_project_channel_id",
                side_effect=lambda prof, **_: "C9999999999" if prof.project_id == "openittenders" else "",
            ),
        ):
            tok1, ch1 = resolve_project_channel_id(OIT_PROFILE, environ={"SLACK_BOT_TOKEN": "mock-slack-token"})
            tok2, ch2 = resolve_project_channel_id(fmat, environ={"SLACK_BOT_TOKEN": "mock-slack-token"})

        self.assertEqual((tok1, ch1), ("mock-slack-token", "C9999999999"))
        self.assertEqual((tok2, ch2), ("mock-slack-token", "C_TEST_FMAT"))
        self.assertTrue(any(m == "conversations.join" for m, _ in calls))
        self.assertTrue(any(m == "conversations.create" for m, _ in calls))

    def test_openittenders_4scene_and_roundup_bundles_pass_qa(self) -> None:
        single_item = CandidateItem(
            item_key="us-austin-llm-1",
            slug="us-austin-llm-1",
            title="RFP 5300 - Enterprise Closed LLM Platform",
            url="https://openittenders.com/tender/us-austin-llm-1/",
            content_type="tenders",
            video_format="editorial_broll_4scene",
            kind="single",
            valid_until="2027-01-15T23:59:00Z",
            summary="Deploy an enterprise closed LLM platform for regulatory search.",
            meta={
                "region": "US",
                "buyer": {"name": "City of Austin"},
                "budget": {"amount": 450000, "currency": "USD"},
                "deadline_at": "2027-01-15",
                "days_remaining": 22,
                "brief_preview": {
                    "first_deliverable": "Deploy a closed large language model tailored for regulatory queries.",
                    "deliverables_count": 4,
                    "mandatory_gates_count": 5,
                },
            },
        )
        bundle = build_openittenders_bundle(single_item)
        self.assertEqual(bundle["video_format"], "editorial_broll_4scene")
        self.assertEqual(len(bundle["stage_spec"]["segments"]), 4)
        verdict = evaluate_bundle(OIT_PROFILE, bundle, check_media=False, use_llm=False)
        self.assertEqual(verdict["decision"], "APPROVED", verdict)

        pub = json.loads(build_publish_json(OIT_PROFILE, bundle, mgr_score=5))
        self.assertEqual(pub["status"], "approved")
        self.assertEqual(pub["format"], "editorial_broll_4scene")
        self.assertEqual(pub["content_type"], "tenders")
        self.assertIn("youtube", pub["platforms"])

        # Verify title cleaner fixes broken 'E-ffective' without destroying 'cloud-hosted'
        from projects.openittenders.writer import clean_procurement_title, write_openittenders_copy

        self.assertEqual(
            clean_procurement_title("E-ffective Governance Project - Cloud-Hosted BDRIS Citizen Portal"),
            "Effective Governance Project: Cloud-Hosted BDRIS Citizen Portal",
        )

        # Verify AI Writer + Independent Editor pipeline updates bundle & blocks mid-parenthesis chopping
        roundup_item = CandidateItem(
            item_key="roundup-uk-2026-12-31",
            slug="roundup-uk-2026-12-31",
            title="Open UK Public IT Contracts Accepting Proposals",
            url="https://openittenders.com/region/uk/",
            content_type="tenders_roundup",
            video_format="editorial_broll_roundup",
            kind="roundup",
            valid_until="2027-01-07T23:59:00Z",
            meta={
                "market": "UK",
                "tenders": [
                    {
                        "region": "UK",
                        "title": "E-ffective Governance Citizen Portal",
                        "buyer": {"name": "Cabinet Office"},
                        "budget": {"amount": 400000, "currency": "GBP"},
                        "deadline_at": "2027-01-18",
                        "days_remaining": 18,
                        "summary": "Cloud-hosted citizen governance portal replacement.",
                    },
                    {
                        "region": "UK",
                        "title": "Enterprise Cloud Data Platform",
                        "buyer": {"name": "NHS Central East"},
                        "budget": {"amount": 650000, "currency": "GBP"},
                        "deadline_at": "2027-01-22",
                        "days_remaining": 22,
                        "summary": "Managed data engineering and clinical analytics platform.",
                    },
                    {
                        "region": "UK",
                        "title": "Managed Cybersecurity SOC Monitoring",
                        "buyer": {"name": "Transport for Greater Manchester"},
                        "budget": {"amount": 320000, "currency": "GBP"},
                        "deadline_at": "2027-01-25",
                        "days_remaining": 25,
                        "summary": "Continuous security operations monitoring and incident response.",
                    },
                ],
            },
        )
        base_roundup = build_openittenders_bundle(roundup_item)
        self.assertEqual(base_roundup["caption"].count("("), base_roundup["caption"].count(")"))

        calls_seen: list[str] = []

        def fake_llm_client(prompt, *, exclude_model="", used_models=None, **kwargs):
            if exclude_model:
                calls_seen.append("editor")
                if used_models is not None:
                    used_models.append("model-editor")
                return {"decision": "APPROVED", "notes": "Clean factual match and balanced captions."}
            calls_seen.append("writer")
            if used_models is not None:
                used_models.append("model-writer")
            return {
                "clean_headline": "Three Open UK Public IT Contracts Accepting Proposals",
                "card_titles": [
                    "Effective Governance Citizen Portal",
                    "Enterprise Cloud Data Platform",
                    "Managed Cybersecurity Operations Monitoring",
                ],
                "card_summaries": [
                    "Cloud-hosted citizen governance web portal replacement and migration.",
                    "Managed clinical analytics and cloud data engineering services.",
                    "Continuous security operations monitoring and threat response.",
                ],
                "scenes": {
                    "cover": (
                        "Three funded public technology contracts are open in the United Kingdom for software, cloud, "
                        "cybersecurity, and data consultancies ready to submit proposals on official buyer portals. "
                        "Reviewing the extracted technical scope and eligibility rules upfront lets your commercial leads "
                        "focus bid hours on contracts that fit your delivery credentials."
                    ),
                    "item_1": (
                        "Number one, Cabinet Office has opened a contract for the Effective Governance Citizen Portal, "
                        "valued at four hundred thousand pounds, with formal submissions closing on January eighteenth, "
                        "twenty twenty-seven. The authority seeks a supplier to design, host, and support a modern citizen "
                        "governance web application with accessible public workflows."
                    ),
                    "item_2": (
                        "Number two, N H S Central East has published an Enterprise Cloud Data Platform tender valued at "
                        "six hundred and fifty thousand pounds, closing on January twenty-second, twenty twenty-seven. "
                        "The buyer requires cloud data engineering, reporting pipelines, and governance controls across "
                        "regional healthcare operations."
                    ),
                    "item_3": (
                        "Number three, Transport for Greater Manchester seeks Managed Cybersecurity Operations Monitoring "
                        "valued at three hundred and twenty thousand pounds, closing on January twenty-fifth, twenty "
                        "twenty-seven. The scope covers continuous threat detection, log analysis, and incident response "
                        "across regional transport networks."
                    ),
                    "cta": (
                        "On Open I T Tenders dot com, you can start your three-day free trial to inspect every extracted "
                        "deliverable, mandatory security certification, and direct buyer submission link across the United "
                        "Kingdom, United States, Ireland, Canada, Australia, and Europe."
                    ),
                },
                "caption_lines": [
                    "3 Open UK Public IT Contracts Accepting Proposals",
                    "Cabinet Office (GBP 400,000) · NHS Central East (GBP 650,000)",
                    "Full briefs at openittenders.com (link in bio)",
                ],
                "x_post": "3 Open UK Public IT Contracts:\nCabinet Office (GBP 400,000) · NHS Central East (GBP 650,000) · TfGM (GBP 320,000)",
                "linkedin_post": "Three UK public-sector IT tenders are open for software, data, and cybersecurity suppliers across Cabinet Office (GBP 400,000), NHS Central East (GBP 650,000), and Transport for Greater Manchester (GBP 320,000).",
                "youtube_title": "3 Open UK Public IT Contracts Accepting Bids (UK Public IT Tenders)",
            }

        ai_bundle = write_openittenders_copy(
            roundup_item,
            base_roundup,
            mgr_rules=OIT_PROFILE.mgr_rules,
            domain_pronunciations=OIT_PROFILE.domain_pronunciations,
            client=fake_llm_client,
        )
        self.assertEqual(calls_seen, ["writer", "editor"])
        self.assertEqual(ai_bundle["copy_review"]["writer"], "model-writer")
        self.assertEqual(ai_bundle["copy_review"]["editor"], "model-editor")
        self.assertEqual(ai_bundle["stage_spec"]["cards"][0]["title"], "Effective Governance Citizen Portal")
        self.assertEqual(ai_bundle["caption"].count("("), ai_bundle["caption"].count(")"))

    def test_praguekey_all_5_content_types_and_delivery_tags(self) -> None:
        # 1. Zero-fee Flat (4-scene B-roll + photo)
        flat_item = CandidateItem(
            item_key="flat:vinohrady-2kk",
            slug="flat-vinohrady-2kk",
            title="Bright 2+kk near Náměstí Míru",
            url="https://praguekey.com/flats/vinohrady-2kk/",
            content_type="flats",
            video_format="editorial_broll_4scene",
            kind="single",
            delivery_urgency="scheduled_queue",
            valid_until="2027-01-08T23:59:00Z",
            meta={
                "rent_czk": 25000,
                "utilities_czk": 3800,
                "deposit_czk": 28800,
                "commission_czk": 0,
                "prague_num": 2,
                "district_name": "Vinohrady",
                "layout": "2+kk",
                "sqm": 54,
                "lead_image_url": "https://praguekey.com/assets/mascot-keys.webp",
                "title_en": "Bright 2+kk near Náměstí Míru",
                "summary_en": "Renovated flat two minutes from the metro with wooden parquet floors.",
            },
        )
        flat_b = build_praguekey_bundle(flat_item)
        self.assertEqual(evaluate_bundle(PK_PROFILE, flat_b, check_media=False, use_llm=False)["decision"], "APPROVED")
        flat_pub = json.loads(build_publish_json(PK_PROFILE, flat_b, mgr_score=5))
        self.assertEqual(flat_pub["content_type"], "flats")
        self.assertEqual(flat_pub["format"], "editorial_broll_4scene")
        self.assertEqual(flat_pub["delivery_urgency"], "scheduled_queue")
        self.assertIn("telegram", flat_pub)
        self.assertNotIn("youtube_title", flat_pub)

        # 2. English Job (4-scene B-roll)
        job_item = CandidateItem(
            item_key="job:backend-eng",
            slug="job-backend-eng",
            title="Senior Backend Engineer",
            url="https://praguekey.com/jobs/backend-eng/",
            content_type="jobs",
            video_format="editorial_broll_4scene",
            kind="single",
            delivery_urgency="scheduled_queue",
            valid_until="2027-01-15T23:59:00Z",
            meta={
                "title": "Senior Backend Engineer",
                "company_name": "Prague Cloud Tech",
                "prague_num": 8,
                "salary_min_czk": 115000,
                "salary_max_czk": 145000,
                "work_mode": "Hybrid Karlín",
                "contract_type": "HPP Employee",
                "visa_sponsorship": "employee_or_blue_card",
                "summary_en": "Build core distributed services with an English-speaking engineering group.",
            },
        )
        job_b = build_praguekey_bundle(job_item)
        self.assertEqual(evaluate_bundle(PK_PROFILE, job_b, check_media=False, use_llm=False)["decision"], "APPROVED")

        # 3. Daily Lunch Roundup (immediate + valid_until required)
        lunch_item = CandidateItem(
            item_key="lunch-roundup-2026-12-24",
            slug="lunch-roundup-2026-12-24",
            title="Today's Top 3 English Lunch Specials in Prague",
            url="https://praguekey.com/lunch/",
            content_type="lunch",
            video_format="editorial_broll_roundup",
            kind="roundup",
            delivery_urgency="immediate",
            valid_until="2026-12-24T13:30:00Z",
            meta={
                "menu_date": "2026-12-24",
                "places": [
                    {"district_id": 1, "venue_name": "Lokál Dlouhááá", "soup_en": "Beef broth with noodles", "_parsed_mains": [{"name_en": " Fried Edam cheese with tartar sauce and boiled potatoes", "price_czk": 195}]},
                    {"district_id": 2, "venue_name": "Vinohradský Parlament", "soup_en": "Potato garlic soup", "_parsed_mains": [{"name_en": "Roast duck leg with red cabbage and dumplings", "price_czk": 219}]},
                    {"district_id": 8, "venue_name": "Eska Karlín", "soup_en": "Root vegetable soup", "_parsed_mains": [{"name_en": "Grilled chicken supreme with herbed potatoes", "price_czk": 225}]},
                ],
            },
        )
        lunch_b = build_praguekey_bundle(lunch_item)
        self.assertEqual(evaluate_bundle(PK_PROFILE, lunch_b, check_media=False, use_llm=False)["decision"], "APPROVED")
        lunch_pub = json.loads(build_publish_json(PK_PROFILE, lunch_b, mgr_score=5))
        self.assertEqual(lunch_pub["delivery_urgency"], "immediate")
        self.assertEqual(lunch_pub["valid_until"], "2026-12-24T13:30:00Z")

        # 4. Upcoming Events Roundup
        evt_item = CandidateItem(
            item_key="events-roundup-2026-12-24",
            slug="events-roundup-2026-12-24",
            title="3 English-Friendly Events Happening in Prague",
            url="https://praguekey.com/events/",
            content_type="events",
            video_format="editorial_broll_roundup",
            kind="roundup",
            delivery_urgency="immediate",
            valid_until="2026-12-28T22:00:00Z",
            meta={
                "events": [
                    {"title": "Náměstí Míru Market & Carols", "venue_name": "St. Ludmila Steps", "prague_num": 2, "price_czk": 0, "starts_at": "2026-12-25", "summary_en": "Mulled wine, Czech crafts, and evening carols."},
                    {"title": "English Stand-Up Comedy Night", "venue_name": "Metro Comedy Club", "prague_num": 1, "price_czk": 350, "starts_at": "2026-12-26", "summary_en": "Five international comedians performing in English."},
                    {"title": "Holešovice Winter Design Market", "venue_name": "Prague Market Hall 13", "prague_num": 7, "price_czk": 0, "starts_at": "2026-12-27", "summary_en": "Local makers, specialty coffee, and street food."},
                ]
            },
        )
        evt_b = build_praguekey_bundle(evt_item)
        self.assertEqual(evaluate_bundle(PK_PROFILE, evt_b, check_media=False, use_llm=False)["decision"], "APPROVED")

        # 5. Interactive Statutory Calculator Demo
        t_cfg = INTERACTIVE_TOOLS[0]
        tool_item = CandidateItem(
            item_key=f"tool:{t_cfg['slug']}",
            slug=t_cfg["slug"],
            title=t_cfg["title"],
            url=t_cfg["url"],
            content_type="tools",
            video_format="interactive_tool_demo",
            kind="tool_demo",
            delivery_urgency="evergreen",
            valid_until="",
            summary=t_cfg["summary"],
            meta=t_cfg,
        )
        tool_b = build_praguekey_bundle(tool_item)
        self.assertEqual(tool_b["video_format"], "interactive_tool_demo")
        self.assertEqual(tool_b["delivery_urgency"], "evergreen")
        self.assertEqual(evaluate_bundle(PK_PROFILE, tool_b, check_media=False, use_llm=False)["decision"], "APPROVED")

    def test_praguekey_mgr_blocks_stutters_scraped_portal_leak_and_raw_czk(self) -> None:
        self.assertTrue(detect_stutter_or_repetition("A zero-commission two-room flat flat opened in Prague"))
        self.assertTrue(detect_stutter_or_repetition("in Prague one in Prague one today"))
        cov = _word_coverage_ratio(
            "A zero-commission two-room flat opened in Prague one at fifteen thousand five hundred Czech crowns on Prague Key dot com",
            "A zero-commission 2-room flat opened in Prague 1 at 15,500 Czech crowns on PragueKey.com.",
        )
        self.assertGreater(cov, 0.90)

        leaked = {
            "content_type": "flats",
            "valid_until": "2027-01-10T00:00:00Z",
            "voiceover_script": "A two-room flat flat just scraped this 2+kk from Bezrealitky for 25000 CZK on Prague Key dot com.",
            "caption": "Direct Flat\nPrague 2\nDetails in bio",
            "captions": {
                "telegram": "Direct Flat https://praguekey.com/flats/x/",
                "x": "Direct Flat\nhttps://praguekey.com/flats/x/",
                "linkedin": "Direct Flat\nhttps://praguekey.com/flats/x/",
            },
        }
        failures, _ = run_hard_qa(leaked, PK_PROFILE.mgr_rules, check_media=False)
        self.assertTrue(any("flat flat" in f.lower() for f in failures), failures)
        self.assertTrue(any("bezrealitky" in f.lower() for f in failures), failures)
        self.assertTrue(any("CZK" in f for f in failures), failures)
        self.assertTrue(any("+kk" in f for f in failures), failures)

        # Verify Slack-safe JSON escaping prevents raw `https://` auto-linking while decoding back to `https://`
        raw_slack_json = build_publish_json(PK_PROFILE, leaked, mgr_score=4)
        self.assertNotIn("https://", raw_slack_json)
        self.assertIn("https:\\/\\/", raw_slack_json)
        decoded = json.loads(raw_slack_json)
        self.assertEqual(decoded["x"], "Direct Flat\nhttps://praguekey.com/flats/x/")

    def test_llm_rotator_has_zero_hardcoded_models_and_failure_json_is_parseable(self) -> None:
        self.assertEqual(build_provider_slots({}), [])
        self.assertEqual(extract_json_object('```json\n{"score": 5}\n```'), {"score": 5})
        failed = json.loads(build_failure_json(PK_PROFILE, reason="Blank frame", run_url="https://github.com/r/1"))
        self.assertEqual(failed["status"], "failed_qa")
        self.assertEqual(failed["project"], "praguekey")
        self.assertEqual(failed["channel"], "praguekey")

    def test_karaoke_chunk_grouping(self) -> None:
        words = [{"text": w, "offset_sec": i * 0.2, "duration_sec": 0.18} for i, w in enumerate(["Zero", "fee", "Prague", "flat", "open"])]
        chunks = build_karaoke_chunks(words, chunk_size=4)
        self.assertEqual(len(chunks), 2)

    def test_resilient_http_client_falls_back_on_cloudflare_403(self) -> None:
        import urllib.error
        from unittest.mock import MagicMock, patch
        from core.http_client import fetch_json_resilient

        err_403 = urllib.error.HTTPError("https://openittenders.com/api/public/active-snapshot", 403, "Forbidden", None, None)
        fake_proc = MagicMock(stdout='{"ok": true, "tenders": []}', returncode=0)
        with patch("urllib.request.urlopen", side_effect=err_403), patch("subprocess.run", return_value=fake_proc) as mock_curl:
            data = fetch_json_resilient("https://openittenders.com/api/public/active-snapshot")
            self.assertEqual(data, {"ok": True, "tenders": []})
            mock_curl.assert_called_once()

    def test_cartesian_llm_slots_and_conflict_free_ledger_merge(self) -> None:
        from core.ledger import merge_ledger_data

        slots = build_provider_slots(
            {
                "GEMINI_API_KEY": "k1,k2,k3,k4",
                "GEMINI_MODEL": "m1,m2,m3,m4,m5",
                "GROQ_API_KEY": "gk1",
                "GROQ_MODEL": "gm1,gm2",
            }
        )
        self.assertEqual(len(slots), 4 * 5 + 1 * 2)
        merged = merge_ledger_data(
            {"version": 1, "last_project": "openittenders", "posted": {"openittenders": {"a": {"url": "u1"}}}},
            {"version": 1, "last_project": "praguekey", "posted": {"praguekey": {"b": {"url": "u2"}}}},
        )
        self.assertEqual(merged["last_project"], "praguekey")
        self.assertIn("a", merged["posted"]["openittenders"])
        self.assertIn("b", merged["posted"]["praguekey"])

    def test_end_to_end_factory_pipeline_and_bytecode_compile_all_files(self) -> None:
        import ast
        import builtins
        import py_compile
        import tempfile
        from unittest.mock import patch
        import factory
        from projects.base import CandidateItem

        builtin_names = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__package__", "__annotations__"}
        for py_file in ROOT.rglob("*.py"):
            if ".venv" in py_file.parts:
                continue
            py_compile.compile(str(py_file), doraise=True)
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            defined: set[str] = set(builtin_names)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                    if not isinstance(node, ast.Lambda):
                        defined.add(node.name)
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                        for arg in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
                            defined.add(arg.arg)
                        if node.args.vararg:
                            defined.add(node.args.vararg.arg)
                        if node.args.kwarg:
                            defined.add(node.args.kwarg.arg)
                elif isinstance(node, (ast.Import, ast.ImportFrom)):
                    for alias in node.names:
                        defined.add((alias.asname or alias.name).split(".")[0])
                elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                    defined.add(node.id)
                elif isinstance(node, ast.ExceptHandler) and node.name:
                    defined.add(node.name)
                elif isinstance(node, ast.comprehension):
                    for t in ast.walk(node.target):
                        if isinstance(t, ast.Name):
                            defined.add(t.id)
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                    self.assertIn(node.id, defined, f"Undefined symbol '{node.id}' in {py_file}:{node.lineno}")

        sample_flat = CandidateItem(
            item_key="flat:test-flat-1",
            slug="flat-test-flat-1",
            title="Furnished 2+kk Flat in Prague 2",
            url="https://praguekey.com/flats/test-flat-1/",
            content_type="flats",
            video_format="editorial_broll_4scene",
            kind="single",
            delivery_urgency="scheduled_queue",
            valid_until="2027-01-10T23:59:00Z",
            meta={
                "slug": "test-flat-1",
                "rent_czk": 24000,
                "utilities_czk": 3500,
                "deposit_czk": 48000,
                "prague_num": 2,
                "district_name": "Vinohrady",
                "layout": "2+kk",
                "sqm": 52,
                "furnished": 1,
                "summary_en": "Bright renovated apartment near Náměstí Míru with hardwood floors and modern kitchen.",
            },
        )
        with tempfile.TemporaryDirectory() as td, patch.object(PK_PROFILE, "fetch_candidates", return_value=[sample_flat]):
            res = factory.run_project_pipeline(
                PK_PROFILE,
                content_type="flats",
                out_root=Path(td) / "out",
                ledger_path=Path(td) / "ledger.json",
                dry_run=True,
                skip_video=True,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["project"], "praguekey")


if __name__ == "__main__":
    unittest.main()
