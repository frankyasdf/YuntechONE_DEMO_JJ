"""Cancelable repair TTS, with bounded waits and serialized model/file access."""
import shutil
import subprocess
import threading
import time


class RepairSpeech:
    def __init__(self):
        self._guard = threading.Lock()
        self._cancel = None

    def cancel(self):
        with self._guard:
            if self._cancel is None:
                return False
            self._cancel.set()
            return True

    def speak(self, tts, text, language, tts_lock, timeout=60):
        started = time.perf_counter()
        cancel = threading.Event()
        done = threading.Event()
        with self._guard:
            self._cancel = cancel

        def worker():
            player = None
            try:
                # Timed acquisition allows an abandoned synthesis to finish
                # without accumulating waiting synthesis jobs.
                while not tts_lock.acquire(timeout=0.1):
                    if cancel.is_set():
                        return
                try:
                    if cancel.is_set():
                        return
                    synthesis_started = time.perf_counter()
                    result = tts.synthesize(text, language=language)
                    print(
                        f"[REPAIR/TTS/TIMING] lock_wait={synthesis_started - started:.3f}s, "
                        f"synthesis={time.perf_counter() - synthesis_started:.3f}s, "
                        f"audio_duration={getattr(result, 'audio_duration_seconds', None)}, text_chars={len(text)}",
                        flush=True,
                    )
                    if cancel.is_set():
                        return
                    executable = shutil.which("aplay")
                    if not executable:
                        raise RuntimeError("找不到 aplay")
                    playback_started = time.perf_counter()
                    player = subprocess.Popen([executable, "-q", result.output_path])
                    while player.poll() is None:
                        if cancel.wait(0.05):
                            player.terminate()
                            try:
                                player.wait(timeout=1)
                            except subprocess.TimeoutExpired:
                                player.kill()
                                player.wait()
                            break
                    print(f"[REPAIR/TTS/TIMING] playback={time.perf_counter() - playback_started:.3f}s", flush=True)
                    if not cancel.is_set() and player.returncode:
                        raise RuntimeError(f"aplay exit={player.returncode}")
                finally:
                    tts_lock.release()
            except Exception as exc:
                print(f"[REPAIR/TTS] failed: {exc}", flush=True)
            finally:
                done.set()

        print("[REPAIR/TTS] start", flush=True)
        threading.Thread(target=worker, daemon=True).start()
        deadline = time.monotonic() + timeout
        try:
            while not done.wait(0.05):
                if cancel.is_set() or time.monotonic() >= deadline:
                    cancel.set()
                    # Playback terminates promptly; native synthesis cannot
                    # be killed safely and finishes under the same TTS lock.
                    done.wait(1.2)
                    break
        finally:
            with self._guard:
                if self._cancel is cancel:
                    self._cancel = None
            print(
                f"[REPAIR/TTS] end interrupted={cancel.is_set()}, elapsed={time.perf_counter() - started:.3f}s",
                flush=True,
            )
