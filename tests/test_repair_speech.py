import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from repair_speech import RepairSpeech


class RepairSpeechTests(unittest.TestCase):
    def test_cancel_terminates_playback_and_releases_lock(self):
        started = threading.Event()
        class Player:
            returncode = None
            def __init__(self, args):
                started.set()
            def poll(self):
                return self.returncode
            def terminate(self):
                self.returncode = -15
            def wait(self, timeout=None):
                return self.returncode
        tts = SimpleNamespace(synthesize=lambda *a, **k: SimpleNamespace(output_path="unused.wav"))
        speech = RepairSpeech()
        lock = threading.Lock()
        with patch("repair_speech.shutil.which", return_value="aplay"), patch("repair_speech.subprocess.Popen", Player):
            thread = threading.Thread(target=speech.speak, args=(tts, "測試", "zh", lock))
            thread.start()
            self.assertTrue(started.wait(2))
            self.assertTrue(speech.cancel())
            thread.join(2)
            self.assertFalse(thread.is_alive())
            self.assertFalse(lock.locked())
            self.assertFalse(speech.cancel())

    def test_generation_failure_clears_active_state(self):
        def fail(*a, **k):
            raise RuntimeError("test failure")
        speech = RepairSpeech()
        lock = threading.Lock()
        speech.speak(SimpleNamespace(synthesize=fail), "測試", "zh", lock)
        self.assertFalse(speech.cancel())
        self.assertFalse(lock.locked())

    def test_synthesis_timeout_returns_without_later_playback(self):
        release = threading.Event()
        finished = threading.Event()
        def synthesize(*a, **k):
            release.wait(3)
            finished.set()
            return SimpleNamespace(output_path="unused.wav")
        speech = RepairSpeech()
        lock = threading.Lock()
        with patch("repair_speech.subprocess.Popen") as player:
            try:
                speech.speak(SimpleNamespace(synthesize=synthesize), "測試", "zh", lock, timeout=0.01)
                self.assertFalse(speech.cancel())
            finally:
                release.set()
            self.assertTrue(finished.wait(2))
            self.assertTrue(lock.acquire(timeout=2))
            lock.release()
            player.assert_not_called()
