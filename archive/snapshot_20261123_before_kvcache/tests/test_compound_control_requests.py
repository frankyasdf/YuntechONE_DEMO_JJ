"""Replay compound controls through normalization, Router and the real handler.

No audio/model initialization or CAN transport is used in these tests.
"""

from __future__ import annotations

import ast
from contextlib import nullcontext, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from command_source_rules import explicit_chinese_compound_commands
from fixed_skill_reply import apply_reply_policy
from skill_router import SkillRouter
from test_headlight_command_consistency import MODULES, classifier


REPORTED_TEXT = "把車窗跟車燈都關起來"
REPORTED_RAW = {
    "k": "control", "n": "關閉全部車窗和近燈", "t": [
        {"i": 8, "a": {"action": "close"}, "e": "關閉全部車窗跟車燈"},
        {"i": 4, "a": {"enabled": False}, "e": "關閉全部車窗跟車燈"},
    ],
}


def replay_classifier(module, raw):
    instance = classifier(module)
    instance.llm = Mock()
    instance.llm.generate_result.return_value = {"answer": json.dumps(raw)}
    instance.generate_conversation_reply = Mock()
    return instance


class CompoundControlTests(unittest.TestCase):
    def test_reported_rewritten_evidence_uses_original_source_and_two_routes(self):
        raw_before = deepcopy(REPORTED_RAW)
        for module in MODULES:
            with self.subTest(module=module.__name__):
                result = replay_classifier(module, REPORTED_RAW).classify(
                    REPORTED_TEXT, source_language="zh",
                )
                self.assertEqual(result["action"], "execute_skills")
                self.assertEqual(result["normalized_text"], "關閉全部車窗和近燈")
                self.assertEqual(result["_evidence"], [REPORTED_TEXT, REPORTED_TEXT])
                route = SkillRouter().route(result, confirmed=True, voiceprint_verified=True)
                self.assertTrue(route.approved)
                self.assertEqual([r["command_code"] for r in route.routes], ["1200", "0500"])
                self.assertEqual([r["can_preview"]["data"][0] for r in route.routes], ["0x01", "0x00"])
        self.assertEqual(REPORTED_RAW, raw_before)

    def test_shared_verb_target_order_sides_and_open_close_polarity(self):
        cases = [
            ("把車窗跟車燈都關起來。", ["1200", "0500"]),
            ("把車燈和車窗都關起來", ["0500", "1200"]),
            ("打開車窗跟車燈", ["1201", "0501"]),
            ("請幫我把左側車窗與右邊車窗一起關閉一下", ["0700", "0800"]),
            ("麻煩你開啟遠光燈以及天窗", ["0401", "0601"]),
            ("將車窗、天窗、近光燈全部關掉吧", ["1200", "0600", "0500"]),
            ("请帮我把车窗跟车灯都关起来！", ["1200", "0500"]),
            ("開啟所有車窗和近燈", ["1201", "0501"]),
        ]
        for module in MODULES:
            for text, codes in cases:
                with self.subTest(module=module.__name__, text=text):
                    result = classifier(module)._normalize(
                        {"k": "other", "t": []}, language="zh", user_text=text,
                    )
                    route = SkillRouter().route(result, confirmed=True, voiceprint_verified=True)
                    self.assertTrue(route.approved)
                    self.assertEqual([r["command_code"] for r in route.routes], codes)
                    self.assertEqual(result["_evidence"], [text] * len(codes))

    def test_source_action_corrects_inverted_or_missing_llm_tools_without_mutation(self):
        raw = deepcopy(REPORTED_RAW)
        raw["t"] = [{"i": 4, "a": {"enabled": True}, "e": "打開近燈"}]
        before = deepcopy(raw)
        for module in MODULES:
            with self.subTest(module=module.__name__):
                result = classifier(module)._normalize(raw, language="zh", user_text=REPORTED_TEXT)
                self.assertEqual([s["arguments"] for s in result["skills"]], [
                    {"action": "close"}, {"enabled": False},
                ])
        self.assertEqual(raw, before)

    def test_duplicate_aliases_do_not_repeat_execution(self):
        for module in MODULES:
            with self.subTest(module=module.__name__):
                text = "把車窗跟全部車窗跟車燈跟近光燈都關閉"
                result = classifier(module)._normalize({"k": "other"}, language="zh", user_text=text)
                self.assertEqual(len(result["skills"]), 2)
                self.assertEqual(result["normalized_text"], "關閉全部車窗和近燈")

    def test_source_parser_requires_a_complete_unambiguous_shared_action_request(self):
        cases = [
            "不要把車窗跟車燈都關起來", "別關閉車窗跟車燈",
            "如果把車窗跟車燈都關起來", "他說把車窗跟車燈都關起來",
            "昨天把車窗跟車燈都關起來", "把車窗跟車燈都關起來了",
            "「把車窗跟車燈都關起來」", "把車窗跟車燈都關起來？",
            "把車窗跟車燈都關起來有什麼效果", "車窗跟車燈無法關閉",
            "關閉車窗跟打開車燈", "打開左車窗，關閉右車窗",
            "關閉車窗跟引擎", "關閉車窗", "Can you close the windows and headlights?",
        ]
        for text in cases:
            with self.subTest(text=text):
                self.assertIsNone(explicit_chinese_compound_commands(text))
                for module in MODULES:
                    result = classifier(module)._normalize({"k": "other"}, language="zh", user_text=text)
                    self.assertEqual(result["skills"], [])

    def test_valid_llm_evidence_still_supports_separate_actions(self):
        text = "打開左車窗，關閉右車窗"
        raw = {"k": "control", "t": [
            {"skill": "vehicle.window.left.set", "a": {"action": "open"}, "e": "打開左車窗"},
            {"skill": "vehicle.window.right.set", "a": {"action": "close"}, "e": "關閉右車窗"},
        ]}
        for module in MODULES:
            with self.subTest(module=module.__name__):
                result = classifier(module)._normalize(raw, language="zh", user_text=text)
                route = SkillRouter().route(result, confirmed=True, voiceprint_verified=True)
                self.assertTrue(route.approved)
                self.assertEqual([r["command_code"] for r in route.routes], ["0701", "0800"])

    def test_rewritten_or_missing_evidence_keeps_both_model_calls(self):
        text = "打開左車窗，關閉右車窗"
        for module in MODULES:
            for evidence in ("關閉右側車窗", "Close the right window", "", None):
                with self.subTest(module=module.__name__, evidence=evidence):
                    raw = {"k": "control", "n": "打開左車窗並關閉右車窗", "t": [
                        {"skill": "vehicle.window.left.set", "a": {"action": "open"}, "e": "打開左車窗"},
                        {"skill": "vehicle.window.right.set", "a": {"action": "close"}},
                    ]}
                    if evidence is not None:
                        raw["t"][1]["e"] = evidence
                    result = classifier(module)._normalize(raw, language="zh", user_text=text)
                    self.assertEqual(result["action"], "execute_skills")
                    self.assertEqual(result["_evidence"], ["打開左車窗", evidence or ""])
                    route = SkillRouter().route(result, confirmed=True, voiceprint_verified=True)
                    self.assertTrue(route.approved)
                    self.assertEqual([r["command_code"] for r in route.routes], ["0701", "0800"])

    def test_router_still_rejects_unknown_tools_or_invalid_parameters_for_entire_batch(self):
        invalid_calls = [
            {"skill": "vehicle.window.unknown.set", "a": {"action": "open"}},
            {"skill": "vehicle.window.right.set", "a": {"action": "unsupported"}},
            {"skill": "vehicle.window.right.set", "a": {}},
            {"skill": "vehicle.light.low_beam.set", "a": {"enabled": "false"}},
        ]
        for module in MODULES:
            for invalid in invalid_calls:
                with self.subTest(module=module.__name__, invalid=invalid):
                    raw = {"k": "control", "t": [
                        {"skill": "vehicle.window.left.set", "a": {"action": "open"}}, invalid,
                    ]}
                    result = classifier(module)._normalize(raw, language="zh", user_text="請處理車窗")
                    self.assertEqual(result["action"], "execute_skills")
                    self.assertEqual(len(result["skills"]), 2)
                    route = SkillRouter().route(result, confirmed=True, voiceprint_verified=True)
                    self.assertFalse(route.approved)


class CompoundHandlerTests(unittest.TestCase):
    def setUp(self):
        # Compile the actual handler without importing the microphone, dashboard,
        # Whisper, wake-word, or CAN initialization at module level.
        path = (Path(__file__).resolve().parents[1] / "demov4.2_orin.py")
        tree = ast.parse(path.read_text(encoding="utf-8"))
        handlers = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                    and node.name in {"process_qwen_command", "_route_statuses"}]
        self.namespace = {
            "time": time, "json": json, "LLM_LOCK": SimpleNamespace(voice=nullcontext),
            "start_processing_ack": Mock(), "speak_qwen_reply": Mock(),
            "execute_validated_route": Mock(return_value=True), "apply_reply_policy": apply_reply_policy,
        }
        exec(compile(ast.Module(body=handlers, type_ignores=[]), str(path), "exec"), self.namespace)

    def run_handler(self, instance, text, *, real_execution=False):
        self.router = Mock(wraps=SkillRouter())
        self.executor = Mock()
        self.dashboard = Mock()
        self.canbus = Mock()
        with redirect_stdout(StringIO()):
            return self.namespace["process_qwen_command"](
                text, source_language="zh", classifier=instance, router=self.router,
                tts=None, dashboard=self.dashboard, recorder=None, model=None,
                beam_size=1, task="transcribe", vad_filter=False,
                condition_on_previous_text=False, canbus=self.canbus,
                navigation_commands={}, real_execution=real_execution, skill_executor=self.executor,
            )

    def test_reported_command_reaches_two_executor_previews_without_chat(self):
        for module in MODULES:
            with self.subTest(module=module.__name__):
                execute = self.namespace["execute_validated_route"]
                execute.reset_mock()
                instance = replay_classifier(module, REPORTED_RAW)
                self.assertTrue(self.run_handler(instance, REPORTED_TEXT))
                instance.generate_conversation_reply.assert_not_called()
                self.assertEqual([c.args[0]["command_code"] for c in execute.call_args_list], ["1200", "0500"])
                self.assertTrue(all(c.kwargs["real_execution"] is False for c in execute.call_args_list))
                self.canbus.send.assert_not_called()

    def test_rewritten_evidence_reaches_router_and_executor_preview_without_chat(self):
        text = "請把右邊車窗打開"
        raw = {"k": "control", "n": "打開右車窗", "t": [
            {"skill": "vehicle.window.right.set", "a": {"action": "open"}, "e": "開啟右車窗"},
        ]}
        for module in MODULES:
            with self.subTest(module=module.__name__):
                execute = self.namespace["execute_validated_route"]
                execute.reset_mock()
                instance = replay_classifier(module, raw)
                self.assertTrue(self.run_handler(instance, text))
                instance.generate_conversation_reply.assert_not_called()
                self.assertEqual(self.router.route.call_count, 2)
                self.assertEqual(execute.call_args.args[0]["command_code"], "0801")
                self.assertFalse(execute.call_args.kwargs["real_execution"])
                self.canbus.send.assert_not_called()

    def test_invalid_arguments_never_reach_executor_in_real_mode(self):
        text = "請把右邊車窗打開"
        raw = {"k": "control", "n": "打開右車窗", "t": [
            {"skill": "vehicle.window.right.set", "a": {"action": "unsupported"}, "e": "開啟右車窗"},
        ]}
        for module in MODULES:
            with self.subTest(module=module.__name__):
                instance = replay_classifier(module, raw)
                self.assertFalse(self.run_handler(instance, text, real_execution=True))
                instance.generate_conversation_reply.assert_not_called()
                self.assertEqual(self.router.route.call_count, 2)
                self.executor.prepare_result.assert_not_called()
                self.executor.execute_result.assert_not_called()
                self.namespace["execute_validated_route"].assert_not_called()
                self.canbus.send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
