"""Regression tests for foreign-language detections without model/CAN I/O."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from speech_frontend import SpeechFrontend


def info(language, probabilities=None):
    return SimpleNamespace(language=language, all_language_probs=probabilities)


def segments(text, **quality):
    return iter([SimpleNamespace(text=text, **quality)])


class BilingualWhisperTests(unittest.TestCase):
    def setUp(self):
        self.frontend = SpeechFrontend("whisper")
        self.model = object()
        self.llm = Mock()
        self.lock = Mock()
        self.options = dict(language=None, beam_size=1, task="transcribe",
                            vad_filter=True, condition_on_previous_text=False)

    def transcribe(self, callback, **overrides):
        options = dict(self.options, **overrides)
        result = self.frontend.transcribe(
            self.model, self.llm, "audio/temp_raw.wav", llm_lock=self.lock,
            transcribe_whisper=callback, **options,
        )
        self.llm.assert_not_called()
        self.lock.voice.assert_not_called()
        return "".join(s.text for s in result)

    def test_detected_korean_uses_english_when_english_score_is_higher(self):
        consumed = []

        def korean_decoder():
            consumed.append(True)
            yield SimpleNamespace(text="그의 옷을 운모")

        callback = Mock(side_effect=[
            (korean_decoder(), info("ko", [("ko", .8), ("zh", .02), ("en", .17)])),
            (segments("Close the headlight"), info("en")),
            (segments("關閉近燈"), info("zh")),
        ])
        self.assertEqual(self.transcribe(callback), "Close the headlight")
        self.assertEqual(consumed, [])
        self.assertEqual(callback.call_count, 3)
        self.assertEqual(callback.call_args.args, (self.model, "audio/temp_raw.wav"))
        self.assertEqual(callback.call_args_list[1].kwargs, dict(self.options, language="en"))
        self.assertEqual(callback.call_args.kwargs, dict(self.options, language="zh"))

    def test_detected_korean_uses_chinese_when_chinese_score_is_higher(self):
        callback = Mock(side_effect=[
            (segments("그의 옷을 운모"), info("ko", [("ko", .7), ("en", .03), ("zh", .2)])),
            (segments("關閉近燈"), info("zh")),
            (segments("Close the headlight"), info("en")),
        ])
        self.assertEqual(self.transcribe(callback), "關閉近燈")
        self.assertEqual([c.kwargs["language"] for c in callback.call_args_list], [None, "zh", "en"])

    def test_chinese_and_english_auto_detections_do_not_repeat_asr(self):
        for language, text in (("zh", "打開車窗"), ("en", "Open the window")):
            with self.subTest(language=language):
                callback = Mock(return_value=(segments(text), info(language)))
                self.assertEqual(self.transcribe(callback), text)
                callback.assert_called_once_with(self.model, "audio/temp_raw.wav", **self.options)

    def test_missing_supported_language_scores_returns_empty_for_rerecording(self):
        callback = Mock(return_value=(segments("그의 옷을 운모"), info("ko", [("ko", .99)])))
        self.assertEqual(self.transcribe(callback), "")
        self.assertEqual(callback.call_count, 1)

    def test_missing_probability_list_does_not_guess_a_language(self):
        callback = Mock(return_value=(segments("그의 옷을 운모"), info("ko")))
        self.assertEqual(self.transcribe(callback), "")
        self.assertEqual(callback.call_count, 1)

    def test_invalid_supported_scores_are_not_selected(self):
        callback = Mock(return_value=(segments("그의 옷을 운모"), info("ko", [
            ("en", float("nan")), ("zh", float("inf")), ("en", "invalid"),
            ("zh", -1), ("en", 0), ("zh", 2),
        ])))
        self.assertEqual(self.transcribe(callback), "")

    def test_foreign_letters_after_forced_retry_are_not_forwarded(self):
        callback = Mock(side_effect=[
            (segments("그의 옷을 운모"), info("ko", [("en", .1), ("zh", .05)])),
            (segments("그의 옷을 운모"), info("en")),
            (segments("그의 옷을 운모"), info("zh")),
        ])
        self.assertEqual(self.transcribe(callback), "")
        self.assertEqual(callback.call_count, 3)

    def test_foreign_script_is_rejected_even_with_supported_metadata(self):
        for text in ("그의 옷을 운모", "こんにちは", "Привет", "Open the window 그의"):
            with self.subTest(text=text):
                callback = Mock(return_value=(segments(text), info("en")))
                self.assertEqual(self.transcribe(callback), "")

    def test_chinese_english_mixed_text_numbers_and_units_are_retained(self):
        for text in ("OBC 溫度過高", "電池電量 50%", "Temperature 30°C", "Turn off the headlights",
                     "電阻 10Ω，電流 50µA", "Current 5μA"):
            with self.subTest(text=text):
                callback = Mock(return_value=(segments(text), info("zh")))
                self.assertEqual(self.transcribe(callback), text)

    def test_explicit_chinese_or_english_is_not_changed(self):
        for language, text in (("zh", "關閉近燈"), ("en", "Close the headlight")):
            with self.subTest(language=language):
                callback = Mock(return_value=(segments(text), info(language)))
                self.assertEqual(self.transcribe(callback, language=language), text)
                callback.assert_called_once_with(
                    self.model, "audio/temp_raw.wav", **dict(self.options, language=language),
                )

    def test_explicit_foreign_language_is_rejected_before_asr(self):
        callback = Mock()
        with self.assertRaisesRegex(ValueError, "僅支援"):
            self.transcribe(callback, language="ko")
        callback.assert_not_called()

    def test_warmup_uses_same_bilingual_restriction(self):
        finished = []

        def english_decoder():
            yield SimpleNamespace(text="Open the window")
            finished.append(True)

        callback = Mock(side_effect=[
            (segments("그의 옷을 운모"), info("ko", [("en", .2), ("zh", .1)])),
            (english_decoder(), info("en")),
            (segments("打開車窗"), info("zh")),
        ])
        self.frontend.warmup(self.model, "audio/test.wav", transcribe_whisper=callback, **self.options)
        self.assertEqual(finished, [True])
        self.assertEqual([c.kwargs["language"] for c in callback.call_args_list], [None, "en", "zh"])

    def test_reported_sunroof_recording_prefers_clean_english_over_repetitive_chinese(self):
        repeated = (
            "Open the sunroof.開啟車內車的燈光。開啟車內燈的燈。"
            "開啟車燈的燈。開啟車燈的燈。開啟車燈的燈。開啟車燈的燈。"
        )
        callback = Mock(side_effect=[
            (segments("unused foreign decoder"), info("ca", [("ca", .599), ("zh", .095), ("en", .00068)])),
            (segments(repeated, avg_logprob=-.548, compression_ratio=2.452), info("zh")),
            (segments("Open the sunroof.", avg_logprob=-.471, compression_ratio=.68), info("en")),
        ])
        self.assertEqual(self.transcribe(callback), "Open the sunroof.")
        self.assertEqual([c.kwargs["language"] for c in callback.call_args_list], [None, "zh", "en"])
        self.assertEqual(self.frontend.last_language, "en")

    def test_foreign_detection_compares_both_and_retains_good_chinese(self):
        callback = Mock(side_effect=[
            (segments("unused"), info("ca", [("zh", .2), ("en", .1)])),
            (segments("把車窗跟車燈都關起來", avg_logprob=-.3, compression_ratio=1.1), info("zh")),
            (segments("Close the window", avg_logprob=-.8, compression_ratio=.7), info("en")),
        ])
        self.assertEqual(self.transcribe(callback), "把車窗跟車燈都關起來")
        self.assertEqual(callback.call_count, 3)  # Detection, then zh/en decoders.
        self.assertEqual(self.frontend.last_language, "zh")

    def test_reported_open_window_beats_fluent_wrong_chinese_despite_detector_scores(self):
        callback = Mock(side_effect=[
            (segments("unused"), info("ca", [("ca", .4305), ("zh", .244), ("en", .0002456)])),
            (segments("開頭的文化。", avg_logprob=-.7761, compression_ratio=.6667), info("zh")),
            (segments(" Open the window.", avg_logprob=-.4598, compression_ratio=.6667), info("en")),
        ])
        self.assertEqual(self.transcribe(callback).strip(), "Open the window.")
        self.assertEqual(self.frontend.last_language, "en")
        self.assertEqual([c.kwargs["language"] for c in callback.call_args_list], [None, "zh", "en"])

    def test_foreign_detection_can_choose_chinese_when_english_detector_score_is_higher(self):
        callback = Mock(side_effect=[
            (segments("unused"), info("ca", [("en", .2), ("zh", .01)])),
            (segments("Open the window", avg_logprob=-.9), info("en")),
            (segments("把車窗跟車燈都關起來", avg_logprob=-.3), info("zh")),
        ])
        self.assertEqual(self.transcribe(callback), "把車窗跟車燈都關起來")
        self.assertEqual(self.frontend.last_language, "zh")

    def test_repetition_is_detected_without_decoder_metrics(self):
        callback = Mock(side_effect=[
            (segments("Open the sunroof.開啟車燈。開啟車燈。開啟車燈。"), info("zh")),
            (segments("Open the sunroof."), info("en")),
        ])
        self.assertEqual(self.transcribe(callback), "Open the sunroof.")
        self.assertEqual(callback.call_count, 2)
        self.assertEqual(self.frontend.last_language, "en")

    def test_unlikely_alternate_does_not_win_just_by_avoiding_repetition(self):
        repeated = "打開車窗。車窗。車窗。車窗。"
        callback = Mock(side_effect=[
            (segments(repeated, avg_logprob=-.3), info("zh")),
            (segments("Open the sunroof.", avg_logprob=-3.0), info("en")),
        ])
        self.assertEqual(self.transcribe(callback), repeated)
        self.assertEqual(self.frontend.last_language, "zh")

    def test_alternate_decoder_failure_preserves_first_result(self):
        def failing_decoder():
            yield SimpleNamespace(text="partial")
            raise RuntimeError("alternate failed")

        repeated = "打開車窗。車窗。車窗。車窗。"
        callback = Mock(side_effect=[
            (segments(repeated), info("zh")),
            (failing_decoder(), info("en")),
        ])
        self.assertEqual(self.transcribe(callback), repeated)
        self.assertEqual(self.frontend.last_language, "zh")

    def test_acronyms_and_genuine_bilingual_commands_keep_content_without_retry(self):
        cases = [
            ("OBC溫度過高", "en", "zh"),
            ("DC轉換器過熱", "en", "zh"),
            ("Open the sunroof，然後關閉近燈", "en", "en"),
            ("請打開sunroof然後關閉近燈", "zh", "zh"),
            ("Open the sunroof.", "zh", "en"),
        ]
        for text, detected, reply_language in cases:
            with self.subTest(text=text):
                callback = Mock(return_value=(segments(text), info(detected)))
                self.assertEqual(self.transcribe(callback), text)
                self.assertEqual(callback.call_count, 1)
                self.assertEqual(self.frontend.last_language, reply_language)

    def test_empty_or_failed_next_recording_clears_previous_language(self):
        self.assertEqual(self.transcribe(Mock(return_value=(segments("Open the window"), info("en")))), "Open the window")
        self.assertEqual(self.frontend.last_language, "en")
        self.assertEqual(self.transcribe(Mock(return_value=(iter(()), None))), "")
        self.assertIsNone(self.frontend.last_language)
        with self.assertRaisesRegex(RuntimeError, "first decode failed"):
            self.transcribe(Mock(side_effect=RuntimeError("first decode failed")))
        self.assertIsNone(self.frontend.last_language)

    def test_selected_english_reaches_hmi_normalization_and_english_fixed_reply(self):
        import ast
        import json
        from pathlib import Path
        from fixed_skill_reply import apply_reply_policy
        from skill_router import SkillRouter
        from test_headlight_command_consistency import MODULES, classifier

        path = (Path(__file__).resolve().parents[1] / "demov4.2_orin.py")
        tree = ast.parse(path.read_text())
        functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                     and node.name in {"is_first_char_english", "get_sound_language_by_first_char"}]
        namespace = {"re": __import__("re")}
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(path), "exec"), namespace)
        language = namespace["get_sound_language_by_first_char"]("Open the sunroof", "en")
        self.assertEqual(language, "en")
        # The explicit selected-language hint wins over residual mixed text.
        self.assertEqual(namespace["get_sound_language_by_first_char"]("Open the sunroof開啟", "en"), "en")
        self.assertEqual(namespace["get_sound_language_by_first_char"]("OBC溫度過高"), "zh")
        raw = {"k": "control", "n": "打開天窗", "t": [
            {"skill": "vehicle.sunroof.set", "a": {"action": "open"}, "e": "Open the sunroof"},
        ]}
        for module in MODULES:
            with self.subTest(module=module.__name__):
                instance = classifier(module)
                instance.llm = Mock()
                instance.llm.generate_result.return_value = {"answer": json.dumps(raw)}
                decision = instance.classify("Open the sunroof", source_language=language)
                self.assertEqual(decision["normalized_text"], "Open the sunroof")
                route = SkillRouter().route(decision, confirmed=True, voiceprint_verified=True)
                self.assertTrue(route.approved)
                self.assertEqual(route.routes[0]["command_code"], "0601")
                reply = apply_reply_policy(decision, route, language)["assistant_response"]
                self.assertIn("sunroof", reply)
                self.assertNotRegex(reply, r"[\u3400-\u9fff]")


if __name__ == "__main__":
    unittest.main()
