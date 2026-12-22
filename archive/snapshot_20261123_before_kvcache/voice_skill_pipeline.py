#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
voice_skill_pipeline.py

Whisper（僅允許中文／英文）
→ Qwen 對話型車載 Agent
→ 0～8 個 Skill
→ SkillRouter
→ DRY RUN

語言限制：
- Whisper 自動偵測 zh/en 時直接使用。
- Whisper 偵測成其他語言時，只比較 zh/en 的機率。
- 選擇較高者並強制重新轉錄一次。
- Qwen 永遠只收到 source_language=zh 或 en。

此階段不匯入 Canbus.py、不開 can0、不執行 Dashboard。
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from faster_whisper import WhisperModel

from llm_intent_classifier import LLMIntentClassifier
from fixed_skill_reply import apply_reply_policy
from skill_router import RouteResult, SkillRouter


DEFAULT_WHISPER_CANDIDATES = (
    Path("./Whisper_Models/faster-whisper-medium"),
    Path("./Whisper_Models/faster-whisper-small"),
)

ALLOWED_LANGUAGES = ("zh", "en")

LANGUAGE_PROMPTS = {
    "zh": "以下內容為繁體中文的車載語音指令或一般對話。",
    "en": (
        "The following speech is an English in-car command "
        "or general conversation."
    ),
}


@dataclass(frozen=True)
class WhisperTranscript:
    raw_text: str
    cleaned_text: str
    selected_language: str
    selected_language_probability: float
    original_language: str
    original_language_probability: float
    language_was_restricted: bool
    elapsed_seconds: float


@dataclass(frozen=True)
class VoiceSkillResult:
    audio_path: str
    raw_text: str
    cleaned_text: str
    detected_language: str
    language_probability: float
    original_detected_language: str
    original_language_probability: float
    language_was_restricted: bool
    whisper_seconds: float
    qwen_router_seconds: float
    total_seconds: float
    decision: dict[str, Any] | None
    route_result: RouteResult | None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "audio_path": self.audio_path,
            "raw_text": self.raw_text,
            "cleaned_text": self.cleaned_text,
            "detected_language": self.detected_language,
            "language_probability": self.language_probability,
            "original_detected_language": (
                self.original_detected_language
            ),
            "original_language_probability": (
                self.original_language_probability
            ),
            "language_was_restricted": (
                self.language_was_restricted
            ),
            "whisper_seconds": self.whisper_seconds,
            "qwen_router_seconds": self.qwen_router_seconds,
            "total_seconds": self.total_seconds,
            "decision": self.decision,
            "route_result": (
                self.route_result.to_dict()
                if self.route_result is not None
                else None
            ),
            "error": self.error,
        }


def resolve_whisper_model_path(
    model_path: str | Path | None,
) -> Path:
    if model_path is not None:
        resolved = Path(model_path).expanduser().resolve()
        if not resolved.is_dir():
            raise FileNotFoundError(
                f"Whisper 模型資料夾不存在：{resolved}"
            )
        if not (resolved / "model.bin").is_file():
            raise FileNotFoundError(
                f"Whisper 模型缺少 model.bin：{resolved}"
            )
        return resolved

    for candidate in DEFAULT_WHISPER_CANDIDATES:
        resolved = candidate.expanduser().resolve()
        if (
            resolved.is_dir()
            and (resolved / "model.bin").is_file()
        ):
            return resolved

    raise FileNotFoundError(
        "找不到 Faster-Whisper 模型，"
        "請使用 --whisper-model 指定。"
    )


def clean_transcribed_text(
    text: str,
    *,
    max_length: int = 240,
) -> str:
    value = str(text or "").strip()
    if not value:
        return ""

    value = re.sub(r"\s+", " ", value)

    repeated_phrase = re.search(
        r"(.{2,12}?)(?:[。．.、,，\s]*\1){3,}",
        value,
    )
    if repeated_phrase:
        value = value[: repeated_phrase.start()].strip()

    value = re.sub(
        r"([。．.、,，!?！？])\1{2,}",
        r"\1",
        value,
    )
    value = re.sub(
        r"[。．.、,，\s]+$",
        "",
        value,
    ).strip()

    return value[:max_length].strip()


def _safe_probability(value: Any) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, result))


def _language_probability_map(
    all_language_probs: Iterable[tuple[str, float]] | None,
) -> dict[str, float]:
    result: dict[str, float] = {}

    for item in all_language_probs or []:
        try:
            language, probability = item
        except (TypeError, ValueError):
            continue

        result[str(language).strip().lower()] = (
            _safe_probability(probability)
        )

    return result


class WhisperLLMSkillPipeline:
    def __init__(
        self,
        *,
        whisper_model_path: str | Path | None = None,
        qwen_model_path: str | Path | None = None,
        whisper_device: str = "cuda",
        whisper_compute_type: str = "int8_float16",
        whisper_workers: int = 1,
        min_confidence: float = 0.65,
        debug: bool = False,
    ) -> None:
        self.debug = bool(debug)
        self.whisper_model_path = resolve_whisper_model_path(
            whisper_model_path
        )

        if self.debug:
            print(
                "[Pipeline] 載入 Whisper："
                f"{self.whisper_model_path}",
                flush=True,
            )

        self.whisper = WhisperModel(
            str(self.whisper_model_path),
            device=whisper_device,
            compute_type=whisper_compute_type,
            num_workers=int(whisper_workers),
            local_files_only=True,
        )

        if self.debug:
            print("[Pipeline] 載入 Qwen...", flush=True)

        self.classifier = LLMIntentClassifier(
            model_path=qwen_model_path,
        )
        self.router = SkillRouter(
            min_confidence=min_confidence,
        )

    def warmup(
        self,
        audio_path: str | Path | None = None,
    ) -> None:
        candidate = Path(
            audio_path or "./audio/test.wav"
        ).expanduser().resolve()

        if not candidate.is_file():
            return

        segments, _ = self.whisper.transcribe(
            str(candidate),
            beam_size=1,
            language="zh",
            task="transcribe",
            vad_filter=False,
            condition_on_previous_text=False,
        )
        list(segments)

    def _transcribe_once(
        self,
        path: Path,
        *,
        vad_filter: bool,
    ) -> WhisperTranscript:
        # 第一次呼叫只做自動語言偵測。
        # segments 是 lazy generator；若語言不允許，
        # 不消耗這個 generator，直接用 zh/en 重新解碼。
        segments, info = self.whisper.transcribe(
            str(path),
            beam_size=1,
            language=None,
            task="transcribe",
            vad_filter=vad_filter,
            condition_on_previous_text=False,
            language_detection_segments=1,
        )

        original_language = str(
            getattr(info, "language", "") or "unknown"
        ).strip().lower()
        original_probability = _safe_probability(
            getattr(info, "language_probability", 0.0)
        )

        probability_map = _language_probability_map(
            getattr(info, "all_language_probs", None)
        )

        if original_language in ALLOWED_LANGUAGES:
            selected_language = original_language
            selected_probability = original_probability
            language_was_restricted = False
            segment_list = list(segments)
        else:
            selected_language = max(
                ALLOWED_LANGUAGES,
                key=lambda language: probability_map.get(
                    language,
                    0.0,
                ),
            )
            selected_probability = probability_map.get(
                selected_language,
                0.0,
            )
            language_was_restricted = True

            if self.debug:
                print(
                    "[Whisper 語言限制] "
                    f"原始={original_language} "
                    f"({original_probability:.3f})，"
                    f"zh={probability_map.get('zh', 0.0):.3f}，"
                    f"en={probability_map.get('en', 0.0):.3f}，"
                    f"改用={selected_language}",
                    flush=True,
                )

            forced_segments, _ = self.whisper.transcribe(
                str(path),
                beam_size=1,
                language=selected_language,
                task="transcribe",
                vad_filter=vad_filter,
                condition_on_previous_text=False,
                initial_prompt=LANGUAGE_PROMPTS[
                    selected_language
                ],
            )
            segment_list = list(forced_segments)

        raw_text = "".join(
            segment.text or ""
            for segment in segment_list
        ).strip()

        return WhisperTranscript(
            raw_text=raw_text,
            cleaned_text=clean_transcribed_text(raw_text),
            selected_language=selected_language,
            selected_language_probability=(
                selected_probability
            ),
            original_language=original_language,
            original_language_probability=(
                original_probability
            ),
            language_was_restricted=(
                language_was_restricted
            ),
            elapsed_seconds=0.0,
        )

    def transcribe_file(
        self,
        audio_path: str | Path,
    ) -> WhisperTranscript:
        path = Path(audio_path).expanduser().resolve()

        if not path.is_file():
            raise FileNotFoundError(
                f"音檔不存在：{path}"
            )
        if path.stat().st_size < 1000:
            raise ValueError(
                f"音檔太小或錄音失敗：{path}"
            )

        started = time.monotonic()

        try:
            result = self._transcribe_once(
                path,
                vad_filter=True,
            )
        except ValueError:
            result = self._transcribe_once(
                path,
                vad_filter=False,
            )

        elapsed = time.monotonic() - started

        return WhisperTranscript(
            raw_text=result.raw_text,
            cleaned_text=result.cleaned_text,
            selected_language=result.selected_language,
            selected_language_probability=(
                result.selected_language_probability
            ),
            original_language=result.original_language,
            original_language_probability=(
                result.original_language_probability
            ),
            language_was_restricted=(
                result.language_was_restricted
            ),
            elapsed_seconds=elapsed,
        )

    def process_text(
        self,
        text: str,
        *,
        source_language: str | None = None,
        confirmed: bool = False,
        voiceprint_verified: bool = False,
    ) -> tuple[
        dict[str, Any],
        RouteResult | None,
        float,
    ]:
        user_text = str(text).strip()
        if not user_text:
            raise ValueError("辨識文字是空字串")

        language = str(
            source_language or "zh"
        ).strip().lower()
        if language not in ALLOWED_LANGUAGES:
            language = "zh"

        started = time.monotonic()
        decision = self.classifier.classify(
            user_text,
            source_language=language,
        )

        if decision.get("skills"):
            route_result = self.router.route(
                decision,
                confirmed=confirmed,
                voiceprint_verified=(
                    voiceprint_verified
                ),
                dry_run=True,
            )
        else:
            route_result = None

        decision = apply_reply_policy(
            decision,
            route_result,
            language,
        )

        elapsed = time.monotonic() - started
        return decision, route_result, elapsed

    def process_audio(
        self,
        audio_path: str | Path,
        *,
        confirmed: bool = False,
        voiceprint_verified: bool = False,
    ) -> VoiceSkillResult:
        path = Path(audio_path).expanduser().resolve()
        total_started = time.monotonic()

        try:
            transcript = self.transcribe_file(path)

            if not transcript.cleaned_text:
                total_seconds = (
                    time.monotonic() - total_started
                )
                return VoiceSkillResult(
                    audio_path=str(path),
                    raw_text=transcript.raw_text,
                    cleaned_text="",
                    detected_language=(
                        transcript.selected_language
                    ),
                    language_probability=(
                        transcript.selected_language_probability
                    ),
                    original_detected_language=(
                        transcript.original_language
                    ),
                    original_language_probability=(
                        transcript.original_language_probability
                    ),
                    language_was_restricted=(
                        transcript.language_was_restricted
                    ),
                    whisper_seconds=(
                        transcript.elapsed_seconds
                    ),
                    qwen_router_seconds=0.0,
                    total_seconds=total_seconds,
                    decision=None,
                    route_result=None,
                    error="Whisper 沒有辨識到有效文字",
                )

            (
                decision,
                route_result,
                qwen_router_seconds,
            ) = self.process_text(
                transcript.cleaned_text,
                source_language=(
                    transcript.selected_language
                ),
                confirmed=confirmed,
                voiceprint_verified=(
                    voiceprint_verified
                ),
            )

            total_seconds = (
                time.monotonic() - total_started
            )

            return VoiceSkillResult(
                audio_path=str(path),
                raw_text=transcript.raw_text,
                cleaned_text=transcript.cleaned_text,
                detected_language=(
                    transcript.selected_language
                ),
                language_probability=(
                    transcript.selected_language_probability
                ),
                original_detected_language=(
                    transcript.original_language
                ),
                original_language_probability=(
                    transcript.original_language_probability
                ),
                language_was_restricted=(
                    transcript.language_was_restricted
                ),
                whisper_seconds=(
                    transcript.elapsed_seconds
                ),
                qwen_router_seconds=qwen_router_seconds,
                total_seconds=total_seconds,
                decision=decision,
                route_result=route_result,
            )

        except Exception as exc:
            total_seconds = (
                time.monotonic() - total_started
            )
            return VoiceSkillResult(
                audio_path=str(path),
                raw_text="",
                cleaned_text="",
                detected_language="unknown",
                language_probability=0.0,
                original_detected_language="unknown",
                original_language_probability=0.0,
                language_was_restricted=False,
                whisper_seconds=0.0,
                qwen_router_seconds=0.0,
                total_seconds=total_seconds,
                decision=None,
                route_result=None,
                error=f"{type(exc).__name__}: {exc}",
            )


def result_to_json(
    result: VoiceSkillResult,
) -> str:
    return json.dumps(
        result.to_dict(),
        ensure_ascii=False,
        indent=2,
    )
