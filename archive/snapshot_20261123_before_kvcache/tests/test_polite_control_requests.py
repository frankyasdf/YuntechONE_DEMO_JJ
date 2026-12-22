"""Replay polite control requests without models, microphones or CAN writes."""

import json
import unittest
from unittest.mock import Mock

from command_source_rules import explicit_english_low_beam_command
from skill_router import SkillRouter
from test_headlight_command_consistency import MODULES, classifier


class PoliteControlRequestTests(unittest.TestCase):
    def test_reported_other_response_becomes_open_all_windows(self):
        text = "Can you open the window?"
        raw = {"k": "other", "n": text, "r": "", "t": []}
        for module in MODULES:
            with self.subTest(module=module.__name__):
                instance = classifier(module)
                instance.llm = Mock()
                instance.llm.generate_result.return_value = {"answer": json.dumps(raw)}
                result = instance.classify(text, source_language="en")
                self.assertEqual(result["intent"], "control")
                self.assertEqual(result["action"], "execute_skills")
                self.assertEqual(result["skills"][0]["skill"], "vehicle.window.all.set")
                self.assertEqual(result["skills"][0]["arguments"], {"action": "open"})
                self.assertEqual(result["normalized_text"], "Open all windows")
                self.assertEqual(result["_evidence"], [text])
                route = SkillRouter().route(result, confirmed=True, voiceprint_verified=True)
                self.assertTrue(route.approved)
                self.assertEqual(route.routes[0]["command_code"], "1201")
                self.assertTrue(route.dry_run)
                instance.llm.generate_result.assert_called_once()
                self.assertEqual(raw["k"], "other")

    def test_courtesy_and_direction_variants(self):
        cases = [
            ("Could you please open the windows?", "all", "open", "1201"),
            ("Would you close the window, please?", "all", "close", "1200"),
            ("Will you open the left window?", "left", "open", "0701"),
            ("Can you close the right window?", "right", "close", "0800"),
            ("Please open the driver side window.", "left", "open", "0701"),
            ("Could you close the passenger's window?", "right", "close", "0800"),
            ("Can you roll down all the windows?", "all", "open", "1201"),
            ("Could you roll the right window up?", "right", "close", "0800"),
            ("Open the window", "all", "open", "1201"),
            ("Can you lower the left window?", "left", "open", "0701"),
            ("Could you raise the right window?", "right", "close", "0800"),
        ]
        for module in MODULES:
            for text, side, action, code in cases:
                with self.subTest(module=module.__name__, text=text):
                    result = classifier(module)._normalize(
                        {"k": "other", "n": "unknown", "t": []},
                        language="en", user_text=text,
                    )
                    self.assertEqual(result["intent"], "control")
                    self.assertEqual(result["skills"][0]["skill"], f"vehicle.window.{side}.set")
                    self.assertEqual(result["skills"][0]["arguments"], {"action": action})
                    self.assertEqual(result["_evidence"], [text])
                    route = SkillRouter().route(result, confirmed=True, voiceprint_verified=True)
                    self.assertTrue(route.approved)
                    self.assertEqual(route.routes[0]["command_code"], code)

    def test_source_window_action_overrides_wrong_model_direction_and_side(self):
        raw = {"k": "control", "n": "打開右車窗", "t": [
            {"skill": "vehicle.window.right.set", "a": {"action": "open"}, "e": "打開右車窗"},
        ]}
        for module in MODULES:
            with self.subTest(module=module.__name__):
                result = classifier(module)._normalize(raw, language="en", user_text="Can you close the left window?")
                self.assertEqual(result["skills"][0]["skill"], "vehicle.window.left.set")
                self.assertEqual(result["skills"][0]["arguments"], {"action": "close"})
                self.assertEqual(result["normalized_text"], "Close the left window")
                self.assertEqual(raw["t"][0]["a"], {"action": "open"})

    def test_capability_questions_negations_quotes_and_compounds_are_not_overridden(self):
        cases = [
            "Can you tell me how to open the window?",
            "Do you support opening windows?",
            "Can you open the window automatically?",
            "Could you not open the window?",
            "Please don't open the window",
            "Can you keep the window closed?",
            "He asked: can you open the window?",
            '"Can you open the window?"',
            "If it rains, could you close the windows?",
            "Could you open the window if it gets hot?",
            "Can you open the window and turn on the headlights?",
            "Can you open the front left window?",
        ]
        for module in MODULES:
            for text in cases:
                with self.subTest(module=module.__name__, text=text):
                    result = classifier(module)._normalize(
                        {"k": "other", "n": text, "t": []}, language="en", user_text=text,
                    )
                    self.assertEqual(result["skills"], [])
                    self.assertNotEqual(result["intent"], "control")

    def test_polite_headlight_requests_keep_open_close_polarity(self):
        cases = [
            ("Can you close the headlights?", False),
            ("Could you please turn on the headlights?", True),
            ("Would you turn the low beams off, please?", False),
        ]
        for text, enabled in cases:
            with self.subTest(text=text):
                command = explicit_english_low_beam_command(text)
                self.assertIsNotNone(command)
                self.assertEqual(command[1], {"enabled": enabled})


if __name__ == "__main__":
    unittest.main()
