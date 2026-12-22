"""Exercise ASR selection without loading models, starting HMI or sending CAN."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from speech_frontend import SpeechFrontend, resolve_asr_backend


ROOT = Path(__file__).resolve().parents[1]


class PriorityLockProbe:
    def __init__(self):
        self.active = False
        self.entries = 0

    @contextmanager
    def voice(self):
        self.entries += 1
        self.active = True
        try:
            yield
        finally:
            self.active = False


class SpeechFrontendTests(unittest.TestCase):
    def setUp(self):
        self.decoder = Mock()
        self.wtl_module = ModuleType("speech_qwen_decoder")
        self.wtl_module.SpeechQwenDecoder = Mock(return_value=self.decoder)
        self.module_patch = patch.dict(sys.modules, {"speech_qwen_decoder": self.wtl_module})
        self.module_patch.start()
        self.addCleanup(self.module_patch.stop)
        self.model = object()
        self.llm = object()
        self.lock = PriorityLockProbe()
        self.options = dict(beam_size=1, language=None, task="transcribe",
                            vad_filter=True, condition_on_previous_text=False)

    def test_default_wtl_keeps_resident_qwen_lock_audio_and_token_limit(self):
        frontend = SpeechFrontend()
        callback = Mock(side_effect=AssertionError("WTL must not run full Whisper"))

        def decode(*args, **kwargs):
            self.assertTrue(self.lock.active)
            self.assertEqual(args, (self.model, self.llm, "audio/temp_raw.wav"))
            self.assertEqual(kwargs, {"max_new_tokens": 64})
            return "打開車窗"

        self.decoder.transcribe.side_effect = decode
        with patch.dict(os.environ, {"YUNTECH_SPEECH_QWEN_MAX_TOKENS": "64"}):
            segments = frontend.transcribe(
                self.model, self.llm, "audio/temp_raw.wav", llm_lock=self.lock,
                transcribe_whisper=callback, **self.options,
            )
        self.assertEqual([s.text for s in segments], ["打開車窗"])
        self.assertEqual(self.lock.entries, 1)
        self.assertFalse(self.lock.active)
        callback.assert_not_called()

    def test_wtl_honors_existing_token_limit_override(self):
        frontend = SpeechFrontend("wtl")
        self.decoder.transcribe.return_value = "開啟冷氣"
        with patch.dict(os.environ, {"YUNTECH_SPEECH_QWEN_MAX_TOKENS": "128"}):
            frontend.transcribe(self.model, self.llm, "clip.wav", llm_lock=self.lock,
                                transcribe_whisper=Mock())
        self.assertEqual(self.decoder.transcribe.call_args.kwargs, {"max_new_tokens": 128})

    def test_full_whisper_does_not_load_projector_or_use_qwen_and_consumes_generator(self):
        frontend = SpeechFrontend("whisper")
        consumed = []

        def generate():
            consumed.append("encoder_decoder_started")
            yield SimpleNamespace(text="打開")
            yield SimpleNamespace(text="車窗")
            consumed.append("decoder_finished")

        callback = Mock(return_value=(generate(), None))
        # A WTL-only setting must not affect the full Whisper route.
        with patch.dict(os.environ, {"YUNTECH_SPEECH_QWEN_MAX_TOKENS": "unused"}):
            segments = frontend.transcribe(
                self.model, self.llm, "audio/temp_raw.wav", llm_lock=self.lock,
                transcribe_whisper=callback, **self.options,
            )
        callback.assert_called_once_with(self.model, "audio/temp_raw.wav", **self.options)
        self.assertEqual("".join(s.text for s in segments), "打開車窗")
        self.assertEqual(consumed, ["encoder_decoder_started", "decoder_finished"])
        self.assertEqual(self.lock.entries, 0)
        self.wtl_module.SpeechQwenDecoder.assert_not_called()
        self.assertIsNone(frontend.decoder)

    def test_lazy_whisper_failure_reaches_existing_retry_handler(self):
        def failing_decoder():
            yield SimpleNamespace(text="partial")
            raise RuntimeError("decoder failed")

        frontend = SpeechFrontend("whisper")
        with self.assertRaisesRegex(RuntimeError, "decoder failed"):
            frontend.transcribe(
                self.model, self.llm, "clip.wav", llm_lock=self.lock,
                transcribe_whisper=Mock(return_value=(failing_decoder(), None)),
            )

    def test_empty_audio_results_are_preserved_for_both_routes(self):
        self.decoder.transcribe.return_value = ""
        for backend in ("wtl", "whisper"):
            with self.subTest(backend=backend):
                result = SpeechFrontend(backend).transcribe(
                    self.model, self.llm, "empty.wav", llm_lock=self.lock,
                    transcribe_whisper=Mock(return_value=(iter(()), None)),
                )
                self.assertEqual(result, [])

    def test_wtl_warmup_still_only_projects_audio(self):
        callback = Mock(side_effect=AssertionError("not a full Whisper warmup"))
        SpeechFrontend().warmup(self.model, "audio/test.wav", transcribe_whisper=callback)
        self.decoder._project_audio.assert_called_once_with(self.model, "audio/test.wav")
        self.decoder.transcribe.assert_not_called()
        callback.assert_not_called()

    def test_full_whisper_warmup_completes_decoder_without_projector(self):
        consumed = []

        def generate():
            yield SimpleNamespace(text="預熱")
            consumed.append(True)

        callback = Mock(return_value=(generate(), None))
        SpeechFrontend("whisper").warmup(
            self.model, "audio/test.wav", transcribe_whisper=callback, **self.options,
        )
        self.assertEqual(consumed, [True])
        self.wtl_module.SpeechQwenDecoder.assert_not_called()
        callback.assert_called_once_with(self.model, "audio/test.wav", **self.options)

    def test_backend_validation_defaults_to_wtl_and_rejects_unknown(self):
        self.assertEqual(resolve_asr_backend(), "wtl")
        self.assertEqual(resolve_asr_backend(" WHISPER "), "whisper")
        with self.assertRaises(ValueError):
            SpeechFrontend("unknown")
        self.wtl_module.SpeechQwenDecoder.assert_not_called()


class LauncherModeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="yuntech-asr-launcher-")
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.capture = root / "capture.json"
        fake_python = root / "fake_python"
        fake_python.write_text(
            f"#!{sys.executable}\n"
            "import json, os, pathlib, sys\n"
            "if sys.argv[1:] == ['demov4.2_orin.py']:\n"
            "    pathlib.Path(os.environ['ASR_TEST_CAPTURE']).write_text(json.dumps({\n"
            "        'backend': os.environ['YUNTECH_ASR_BACKEND'],\n"
            "        'real_execution': os.environ['YUNTECH_REAL_EXECUTION'],\n"
            "        'hmi_can': os.environ['VEHICLE_HMI_ENABLE_CAN'],\n"
            "        'offline': os.environ['HF_HUB_OFFLINE'],\n"
            "    }))\n",
            encoding="utf-8",
        )
        fake_python.chmod(0o755)
        source = (ROOT / "start_vehicle_hmi_can.sh").read_text(encoding="utf-8")
        original = 'LLM_PYTHON="/home/nvidia/miniconda3/envs/LLM/bin/python"'
        self.assertIn(original, source)
        self.launcher = root / "start_vehicle_hmi_can.sh"
        self.launcher.write_text(source.replace(original, f'LLM_PYTHON="{fake_python}"'), encoding="utf-8")

    def launch(self, *args, backend=None):
        env = dict(os.environ, ASR_TEST_CAPTURE=str(self.capture))
        env.pop("YUNTECH_ASR_BACKEND", None)
        if backend is not None:
            env["YUNTECH_ASR_BACKEND"] = backend
        return subprocess.run(["bash", str(self.launcher), *args], env=env,
                              capture_output=True, text=True, timeout=5)

    def test_no_argument_still_launches_wtl_and_preserves_existing_flags(self):
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.capture.read_text()), {
            "backend": "wtl", "real_execution": "1", "hmi_can": "1", "offline": "1",
        })

    def test_whisper_flag_is_passed_to_hmi(self):
        result = self.launch("--asr", "whisper")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.capture.read_text())["backend"], "whisper")

    def test_explicit_wtl_overrides_whisper_environment(self):
        result = self.launch("--asr=wtl", backend="whisper")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.capture.read_text())["backend"], "wtl")

    def test_environment_can_select_whisper_for_one_launch(self):
        result = self.launch(backend="whisper")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.capture.read_text())["backend"], "whisper")

    def test_help_and_invalid_options_do_not_start_hmi(self):
        for args, status in [(("--help",), 0), (("--asr",), 2),
                             (("--asr", "unknown"), 2), (("--unknown",), 2)]:
            with self.subTest(args=args):
                result = self.launch(*args)
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertFalse(self.capture.exists())

    def test_invalid_environment_is_rejected_before_startup(self):
        result = self.launch(backend="unknown")
        self.assertEqual(result.returncode, 2)
        self.assertFalse(self.capture.exists())


if __name__ == "__main__":
    unittest.main()
