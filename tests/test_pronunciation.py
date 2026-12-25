import unittest

from core.speech import normalize_for_speech
from projects.praguekey.profile import PROFILE


class PragueKeyPronunciation(unittest.TestCase):
    def test_one_spoken_word_in_all_domain_forms(self):
        for text in ("Prague Key dot com", "PragueKey dot com", "praguekey.com"):
            with self.subTest(text=text):
                actual = normalize_for_speech(f"Visit {text}.", PROFILE.domain_pronunciations)
                self.assertEqual(actual, "Visit PragueKey dot com.")
                self.assertTrue(any(token in actual.lower() for token in PROFILE.cta_hint_tokens))
