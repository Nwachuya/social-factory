from datetime import datetime, timezone
import unittest
from unittest.mock import patch

import burnin
from projects.praguekey.profile import PROFILE


class BurnInTests(unittest.TestCase):
    def test_two_full_rounds_without_time_restrictions(self):
        streak = []
        for index, expected in enumerate(burnin.TYPES * 2):
            kind = burnin.pending(streak, index % 7)[0]
            self.assertEqual(kind, expected)
            streak.append({"type": kind})
        self.assertFalse(burnin.pending(streak))

    def test_retry_missing_evidence_wrong_type_or_short_render_never_counts(self):
        now = datetime.now(timezone.utc)
        candidate = burnin.board_candidates("tools", [], "1")[0]
        result = dict(ok=True, project=PROFILE.project_id, attempt=1, slack_uploaded=True,
                      slack_channel=PROFILE.slack_channel, slack_file_id="test", measured_seconds=90,
                      video_format=candidate.video_format, content_type="tools",
                      verdict=dict(provider="ai-rubric", decision="APPROVED", score=5, whisper_transcript="test"))
        self.assertTrue(burnin.verified("tools", result, [], now))
        for override in [dict(attempt=2), dict(slack_uploaded=False), dict(measured_seconds=89.99),
                         dict(slack_channel="wrong"), dict(content_type="events"),
                         dict(verdict={**result["verdict"], "whisper_transcript": ""})]:
            self.assertFalse(burnin.verified("tools", {**result, **override}, [], now))
        self.assertFalse(burnin.verified("tools", result, [{"file":"test"}], now))

    def test_stale_board_even_on_explicit_dispatch(self):
        with patch("projects.praguekey.profile._http_json", return_value={"menu_date":"2026-12-23","is_today_board":False}):
            self.assertEqual(PROFILE.fetch_candidates(set(), "lunch"), [])

    def test_rejected_first_take_resets_progress_even_after_successful_retry(self):
        state = {"streak":[{"type":"jobs"}], "resets":0}
        ledger = {burnin.STATE: state}
        tools = burnin.board_candidates("tools", [], "2")
        with patch.dict("os.environ", GITHUB_RUN_ID="2", GITHUB_RUN_ATTEMPT="1",
                        GITHUB_OUTPUT="output", GITHUB_STEP_SUMMARY="summary"), \
             patch("burnin.load_ledger", return_value=ledger), patch("burnin.save_ledger") as save, \
             patch("burnin.board_candidates", return_value=tools), patch("pathlib.Path.open", unittest.mock.mock_open()), \
             patch("burnin.run_project_pipeline", return_value={"ok":True,"attempt":2,"verdict":{"notes":"retry"}}):
            burnin.main()
        save.assert_called_once_with(ledger)
        self.assertEqual(state["streak"], [])
        self.assertEqual(state["resets"], 1)
