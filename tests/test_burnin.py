from datetime import datetime, timezone
import unittest
from unittest.mock import patch

import burnin
from projects.praguekey.profile import PROFILE


class BurnInTests(unittest.TestCase):
    def test_two_rounds_with_lunch_delayed(self):
        night = datetime(2026, 12, 25, 1, tzinfo=timezone.utc)
        morning = night.replace(hour=8)
        streak = []
        for _ in range(12):
            kind = next(k for k in burnin.pending(streak, night) if k != "lunch")
            streak.append({"type": kind})
        self.assertEqual(burnin.pending(streak, night), ["lunch"])
        self.assertFalse(burnin.lunch_window(night))
        self.assertTrue(burnin.lunch_window(morning))
        streak.append({"type": "lunch"})
        self.assertEqual(burnin.pending(streak, morning), ["lunch"])
        streak.append({"type": "lunch"})
        self.assertFalse(burnin.pending(streak, morning))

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
            self.assertEqual(burnin.board_candidates("lunch", [], "1"), [])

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
