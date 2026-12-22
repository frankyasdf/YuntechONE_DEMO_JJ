"""Select the HMI speech frontend without changing its default WTL pipeline."""

from __future__ import annotations

import os
import math
import re
from types import SimpleNamespace
import unicodedata


SUPPORTED_WHISPER_LANGUAGES = {"zh", "en"}


def _preferred_supported_language(probabilities) -> str | None:
    candidates = []
    for code, score in probabilities or ():
        if code not in SUPPORTED_WHISPER_LANGUAGES:
            continue
        try:
            probability = float(score)
        except (TypeError, ValueError):
            continue
        if math.isfinite(probability) and 0 < probability <= 1:
            candidates.append((probability, code))
    return max(candidates)[1] if candidates else None


def _contains_other_language_letters(text: str) -> bool:
    for char in text:
        if not char.isalpha():
            continue
        # These letters also appear as measurement units in repair questions.
        if char in "Ωµμ":
            continue
        name = unicodedata.name(char, "")
        if not name.startswith(("LATIN ", "CJK UNIFIED IDEOGRAPH-", "CJK COMPATIBILITY IDEOGRAPH-")):
            return True
    return False


def _candidate_quality(segments: list) -> tuple[bool, bool, float]:
    """Rank complete hypotheses by usable text, repetition and decoder score."""
    text = "".join(segment.text or "" for segment in segments).strip()
    usable = bool(text) and not _contains_other_language_letters(text)
    # Inspect the untrimmed output: the HMI's 30-character cleanup otherwise
    # hides a loop while leaving its first invented Chinese clauses intact.
    repetitive = bool(re.search(r"(.{2,24}?)(?:[。．.!?！？、,，\s]*\1){2,}", text))
    weighted_score = total_weight = 0.0
    for segment in segments:
        try:
            ratio = float(getattr(segment, "compression_ratio", None))
            repetitive |= math.isfinite(ratio) and ratio > 2.0
        except (TypeError, ValueError):
            pass
        try:
            score = float(getattr(segment, "avg_logprob", None))
        except (TypeError, ValueError):
            continue
        if math.isfinite(score) and score <= 0:
            tokens = getattr(segment, "tokens", None)
            weight = max(1, len(tokens) if tokens else len(segment.text or ""))
            weighted_score += score * weight
            total_weight += weight
    average = weighted_score / total_weight if total_weight else -math.inf
    return usable, not repetitive, average


def _response_language(text: str, decoded_language: str | None) -> str:
    """Preserve the selected language and recognize Chinese acronym questions."""
    has_chinese = bool(re.search(r"[\u3400-\u9fff]", text))
    words = re.findall(r"[A-Za-z]+", text)
    if not has_chinese:
        return "en" if words else (decoded_language or "zh")
    # OBC/DC/MCU at the beginning is common in Chinese repair questions.
    if not words or all(word.isupper() for word in words):
        return "zh"
    return decoded_language if decoded_language in SUPPORTED_WHISPER_LANGUAGES else "zh"


def resolve_asr_backend(value: str | None = None) -> str:
    backend = "wtl" if value is None else value.strip().lower()
    if backend not in {"wtl", "whisper"}:
        raise ValueError(f"不支援的語音辨識模式：{value!r}（請選 wtl 或 whisper）")
    return backend


class SpeechFrontend:
    def __init__(self, backend: str = "wtl") -> None:
        self.backend = resolve_asr_backend(backend)
        self.decoder = None
        self.last_language = None
        if self.backend == "wtl":
            # Full Whisper does not load or require the trained projector.
            from speech_qwen_decoder import SpeechQwenDecoder

            self.decoder = SpeechQwenDecoder()

    @property
    def description(self) -> str:
        if self.backend == "wtl":
            return "Whisper Encoder → Projector → Qwen 文字解碼"
        return "完整 Whisper（Encoder + Decoder，限定中英）→ 文字"

    @property
    def text_label(self) -> str:
        return "Qwen 語音解碼" if self.backend == "wtl" else "Whisper 完整辨識"

    def warmup(self, model, audio_path, *, transcribe_whisper, **whisper_options) -> None:
        if self.backend == "wtl":
            self.decoder._project_audio(model, audio_path)
        else:
            self.transcribe(
                model, None, audio_path,
                llm_lock=None, transcribe_whisper=transcribe_whisper,
                **whisper_options,
            )

    def transcribe(self, model, llm, audio_path, *, llm_lock, transcribe_whisper,
                   **whisper_options) -> list:
        self.last_language = None
        if self.backend == "wtl":
            # Preserve the resident Qwen, priority lock and token limit.
            with llm_lock.voice():
                text = self.decoder.transcribe(
                    model, llm, audio_path,
                    max_new_tokens=int(os.getenv("YUNTECH_SPEECH_QWEN_MAX_TOKENS", "64")),
                )
            return [SimpleNamespace(text=text)] if text else []

        language = whisper_options.get("language")
        if language is not None and language not in SUPPORTED_WHISPER_LANGUAGES:
            raise ValueError("完整 Whisper 僅支援 language=None、zh 或 en")

        segments, info = transcribe_whisper(model, audio_path, **whisper_options)
        detected = getattr(info, "language", None)
        decoded_language = language or detected
        unsupported_detection = (
            language is None and detected is not None
            and detected not in SUPPORTED_WHISPER_LANGUAGES
        )
        if unsupported_detection:
            # Detection metadata is available before the lazy decoder runs.
            # Discard its non-Chinese/English decoder and choose only zh/en
            # from the detector's complete probability list.
            selected = _preferred_supported_language(getattr(info, "all_language_probs", None))
            if hasattr(segments, "close"):
                segments.close()
            if selected is None:
                print(f"[Whisper] 偵測為 {detected}，沒有可用的中英語言分數，請重新錄音", flush=True)
                return []
            print(f"[Whisper] 偵測為 {detected}；中英皆解碼比較，先以 {selected} 辨識", flush=True)
            options = dict(whisper_options, language=selected)
            segments, info = transcribe_whisper(model, audio_path, **options)
            decoded_language = selected

        # faster-whisper is lazy: finish Encoder + Decoder before returning,
        # including during warmup and inside the caller's retry/timing block.
        result = list(segments) if segments is not None else []
        quality = _candidate_quality(result)
        # A foreign-language detection is unreliable even when the first zh/en
        # hypothesis is fluent ("open the window" -> "開頭的文化"). Compare both
        # languages in that case; healthy native zh/en detections decode once.
        if (
            language is None
            and decoded_language in SUPPORTED_WHISPER_LANGUAGES
            and (unsupported_detection or not all(quality[:2]))
        ):
            alternate = "en" if decoded_language == "zh" else "zh"
            reason = "語言偵測異常" if unsupported_detection else "結果疑似重複或無效"
            print(f"[Whisper] {reason}，補以 {alternate} 辨識並比較品質", flush=True)
            try:
                alternate_segments, _ = transcribe_whisper(
                    model, audio_path, **dict(whisper_options, language=alternate),
                )
                alternate_result = list(alternate_segments) if alternate_segments is not None else []
                alternate_quality = _candidate_quality(alternate_result)
                # A fluent-looking but very unlikely alternate must not replace
                # usable source text merely because it contains fewer repeats.
                alternate_score_ok = alternate_quality[2] >= -1.0 or alternate_quality[2] == -math.inf
                if alternate_quality > quality and (not quality[0] or alternate_score_ok):
                    result, quality = alternate_result, alternate_quality
                    decoded_language = alternate
                print(
                    f"[Whisper] 採用 {decoded_language}；無重複={quality[1]}，avg_logprob={quality[2]:.3f}",
                    flush=True,
                )
            except Exception as exc:
                print(f"[Whisper] 補辨識失敗，保留首個結果：{type(exc).__name__}: {exc}", flush=True)
        text = "".join(segment.text or "" for segment in result)
        if _contains_other_language_letters(text):
            print("[Whisper] 結果包含非中英語系文字，請重新錄音", flush=True)
            return []
        if text.strip():
            self.last_language = _response_language(text, decoded_language)
        return result
