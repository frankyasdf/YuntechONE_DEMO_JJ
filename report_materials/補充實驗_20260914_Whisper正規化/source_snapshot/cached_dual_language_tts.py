#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
DualLanguageTTS 的固定回覆 WAV 快取版。

固定車控句：
- 已預生成時直接播放，generation_seconds=0
- 缺少時只生成一次並存入快取

一般聊天句：
- 使用 PrimeTTS / Piper 即時生成
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import soundfile as sf

from dual_language_tts import (
    DualLanguageTTS as _BaseDualLanguageTTS,
    TTSResult,
)
from fixed_skill_reply import all_fixed_texts


class CachedDualLanguageTTS(_BaseDualLanguageTTS):
    def __init__(
        self,
        *args,
        cache_dir: str | Path = "audio/fixed_tts_cache_primetts",
        **kwargs,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.cache_dir = Path(
            cache_dir
        ).expanduser().resolve()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._fixed = {
            "zh": set(all_fixed_texts("zh")),
            "en": set(all_fixed_texts("en")),
        }
        self.last_cache_hit = False

    def _cache_path(self, text: str, language: str) -> Path:
        gain_db = (
            self.en_gain_db
            if language == "en"
            else self.zh_gain_db
        )
        model_dir = (
            self.en_model_dir
            if language == "en"
            else self.zh_model_dir
        )
        payload = {
            "text": text,
            "language": language,
            "speed": self.speed,
            "gain_db": gain_db,
            "peak_limit": self.peak_limit,
            "model_dir": str(model_dir),
        }
        digest = hashlib.sha1(
            json.dumps(
                payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        return self.cache_dir / f"{language}_{digest}.wav"

    def cache_fixed(
        self,
        text: str,
        *,
        language: str,
    ) -> tuple[Path, bool, float]:
        language = "en" if language == "en" else "zh"
        path = self._cache_path(text, language)

        if path.is_file() and path.stat().st_size > 1000:
            return path, True, 0.0

        result = super().synthesize(
            text,
            language=language,
        )
        source = Path(result.output_path).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, path)
        return path, False, result.generation_seconds

    def speak_cached(
        self,
        text: str,
        *,
        language: str,
    ) -> TTSResult:
        """
        對完整固定回覆做快取。

        適用於：
        - 單一車控固定句
        - 多 Skill 合併後的完整句

        第一次生成整句 WAV，之後相同文字、語速、
        音量與模型設定會直接命中快取。
        """
        language = "en" if language == "en" else "zh"
        value = str(text or "").strip()
        if not value:
            raise ValueError("TTS 文字不可為空")

        path, hit, generated = self.cache_fixed(
            value,
            language=language,
        )
        self.last_cache_hit = hit

        info = sf.info(str(path))
        duration = (
            info.frames / float(info.samplerate)
            if info.samplerate
            else 0.0
        )

        self.play(path)

        gain_db = (
            self.en_gain_db
            if language == "en"
            else self.zh_gain_db
        )

        return TTSResult(
            language=language,
            output_path=str(path),
            generation_seconds=generated,
            audio_duration_seconds=duration,
            real_time_factor=(
                generated / duration
                if duration > 0
                else 0.0
            ),
            gain_db=gain_db,
        )


    def speak(
        self,
        text: str,
        *,
        language: str,
    ) -> TTSResult:
        language = "en" if language == "en" else "zh"
        value = str(text or "").strip()

        if value in self._fixed[language]:
            path, hit, generated = self.cache_fixed(
                value,
                language=language,
            )
            self.last_cache_hit = hit
            info = sf.info(str(path))
            duration = (
                info.frames / float(info.samplerate)
                if info.samplerate
                else 0.0
            )
            self.play(path)
            gain_db = (
                self.en_gain_db
                if language == "en"
                else self.zh_gain_db
            )
            return TTSResult(
                language=language,
                output_path=str(path),
                generation_seconds=generated,
                audio_duration_seconds=duration,
                real_time_factor=(
                    generated / duration
                    if duration > 0
                    else 0.0
                ),
                gain_db=gain_db,
            )

        self.last_cache_hit = False
        return super().speak(
            value,
            language=language,
        )


DualLanguageTTS = CachedDualLanguageTTS
