"""Replay contradictory LLM output without loading models or sending CAN."""

import importlib
import json
from pathlib import Path
import unittest
from unittest.mock import Mock

from skill_router import SkillRouter


MODULES = tuple(importlib.import_module(name) for name in (
    "llm_intent_classifier", "llm_intent_classifieraaaa",
))


def classifier(module):
    instance = module.LLMIntentClassifier.__new__(module.LLMIntentClassifier)
    instance.tool_id_to_skill = {
        i: item["skill"] for i, item in enumerate(module._full_catalog())
    }
    instance.catalog = module._compact_catalog()
    instance.fault_catalog = module._fault_catalog_with_examples()
    instance.model_path = Path("/unused/model.gguf")
    return instance


class HeadlightConsistencyTests(unittest.TestCase):
    def test_reported_close_headlight_overrides_on_and_routes_to_0500(self):
        raw = {"k": "control", "n": "關閉近燈", "t": [
            {"i": 4, "a": {"enabled": True}, "e": "關閉近燈"},
        ]}
        for module in MODULES:
            with self.subTest(module=module.__name__):
                instance = classifier(module)
                result = instance._normalize(raw, language="en", user_text="Close the headlight")
                self.assertEqual(result["skills"][0]["arguments"], {"enabled": False})
                self.assertEqual(result["_evidence"], ["Close the headlight"])
                self.assertEqual(result["normalized_text"], "Turn off the low beams")
                route = SkillRouter().route(result, confirmed=True, voiceprint_verified=True)
                self.assertTrue(route.approved)
                self.assertEqual(route.routes[0]["command_code"], "0500")
                self.assertEqual(route.routes[0]["can_preview"]["data"][0], "0x00")
                self.assertEqual(raw["t"][0]["a"], {"enabled": True})

    def test_open_command_is_not_inverted_into_close(self):
        for module in MODULES:
            with self.subTest(module=module.__name__):
                instance = classifier(module)
                result = instance._normalize(
                    {"k": "control", "n": "關閉近燈", "t": [
                        {"i": 4, "a": {"enabled": False}, "e": "關閉近燈"},
                    ]}, language="en", user_text="Open the headlight.",
                )
                self.assertEqual(result["skills"][0]["arguments"], {"enabled": True})
                route = SkillRouter().route(result, confirmed=True, voiceprint_verified=True)
                self.assertEqual(route.routes[0]["command_code"], "0501")

    def test_explicit_english_light_variants_use_source_action(self):
        cases = [
            ("Close the headlight.", False),
            ("Please close the headlights!", False),
            ("Turn off the head lights", False),
            ("Switch off the low beams", False),
            ("Turn the headlights off", False),
            ("Switch the low-beam headlights off, please.", False),
            ("Disable the headlights", False),
            ("Open the headlight", True),
            ("Please, turn on the headlights.", True),
            ("Switch the low beams on", True),
            ("Enable the low-beam lights", True),
        ]
        for module in MODULES:
            for text, enabled in cases:
                with self.subTest(module=module.__name__, text=text):
                    result = classifier(module)._normalize(
                        {"k": "other", "n": "unknown", "t": []},
                        language="en", user_text=text,
                    )
                    self.assertEqual(result["intent"], "control")
                    self.assertEqual(result["skills"][0]["arguments"], {"enabled": enabled})
                    self.assertEqual(result["_evidence"], [text])

    def test_english_guard_does_not_substring_match_other_contexts(self):
        cases = [
            "Don't close the headlight", "Do not turn off the headlights",
            "I closed the headlights yesterday", "He said close the headlights",
            '"Close the headlight"', "If I close the headlights",
            "Close the headlight?", "Can you tell me how to close the headlights?",
            "Close the headlights and open the windows", "Close the left window",
            "Close the high beams", "The headlights will not turn off",
        ]
        for module in MODULES:
            for text in cases:
                with self.subTest(module=module.__name__, text=text):
                    self.assertIsNone(module._explicit_audio_or_low_beam_command(text))

    def test_translated_control_evidence_is_accepted_for_other_tools(self):
        for module in MODULES:
            with self.subTest(module=module.__name__):
                result = classifier(module)._normalize({
                    "k": "control", "n": "提高風量", "t": [{
                        "skill": "climate.fan.set", "a": {"action": "increase"},
                        "e": "提高風量",
                    }],
                }, language="en", user_text="Increase the fan speed")
                self.assertEqual(result["action"], "execute_skills")
                self.assertEqual(result["_evidence"], ["提高風量"])
                route = SkillRouter().route(result, confirmed=True, voiceprint_verified=True)
                self.assertTrue(route.approved)
                self.assertEqual(route.routes[0]["command_code"], "1103")

    def test_bare_chinese_mute_remains_supported_without_verbatim_validation(self):
        for module in MODULES:
            with self.subTest(module=module.__name__):
                result = classifier(module)._normalize(
                    {"k": "other", "t": []}, language="zh", user_text="靜音",
                )
                self.assertEqual(result["skills"][0]["arguments"], {"action": "mute"})
                self.assertEqual(result["_evidence"], ["靜音"])

    def test_classify_preserves_english_for_controls_with_chinese_rewrite(self):
        raw = {"k": "control", "n": "關閉左車窗", "t": [{
            "skill": "vehicle.window.left.set", "a": {"action": "close"},
            "e": "Close the left window",
        }]}
        for module in MODULES:
            with self.subTest(module=module.__name__):
                instance = classifier(module)
                instance.llm = Mock()
                instance.llm.generate_result.return_value = {"answer": json.dumps(raw)}
                result = instance.classify("Close the left window", source_language="en")
                self.assertEqual(result["normalized_text"], "Close the left window")
                self.assertEqual(result["skills"][0]["arguments"], {"action": "close"})

    def test_classify_replays_full_reported_llm_response(self):
        raw = {"k": "control", "n": "關閉近燈", "t": [
            {"i": 4, "a": {"enabled": True}, "e": "關閉近燈"},
        ]}
        for module in MODULES:
            with self.subTest(module=module.__name__):
                instance = classifier(module)
                instance.llm = Mock()
                instance.llm.generate_result.return_value = {"answer": json.dumps(raw)}
                result = instance.classify("Close the headlight", source_language="en")
                self.assertEqual(result["skills"][0]["arguments"], {"enabled": False})
                self.assertEqual(result["normalized_text"], "Turn off the low beams")
                self.assertEqual(result["source_language"], "en")
                self.assertEqual(result["_evidence"], ["Close the headlight"])


if __name__ == "__main__":
    unittest.main()
