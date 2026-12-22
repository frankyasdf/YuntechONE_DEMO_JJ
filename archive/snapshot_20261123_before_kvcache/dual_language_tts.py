#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
dual_language_tts.py

中文：PrimeTTS v2 Xinran（台灣華語）
英文：Piper en_US Lessac

中文 PrimeTTS：
- ONNX Runtime CPU
- g2pw 台灣注音前端
- 直接接受繁體中文
- 支援中英混合文字

英文 Piper：
- sherpa-onnx CPU

兩個模型啟動時各載入一次。
"""

from __future__ import annotations

import importlib
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import onnxruntime as ort
import sherpa_onnx
import soundfile as sf


@dataclass(frozen=True)
class TTSResult:
    language: str
    output_path: str
    generation_seconds: float
    audio_duration_seconds: float
    real_time_factor: float
    gain_db: float


class DualLanguageTTS:
    def __init__(
        self,
        *,
        zh_model_dir: str | Path = (
            "TTS_Models/PrimeTTS"
        ),
        en_model_dir: str | Path = (
            "TTS_Models/"
            "vits-piper-en_US-lessac-medium"
        ),
        output_path: str | Path = (
            "audio/temp_llm_reply.wav"
        ),
        zh_gain_db: float = 3.0,
        en_gain_db: float = 0.0,
        peak_limit: float = 0.98,
        speed: float = 1.0,
        num_threads: int = 4,
        debug: bool = False,
    ) -> None:
        self.zh_model_dir = Path(
            zh_model_dir
        ).expanduser().resolve()
        self.en_model_dir = Path(
            en_model_dir
        ).expanduser().resolve()
        self.output_path = Path(
            output_path
        ).expanduser().resolve()

        self.zh_gain_db = float(zh_gain_db)
        self.en_gain_db = float(en_gain_db)
        self.peak_limit = min(
            1.0,
            max(0.1, float(peak_limit)),
        )
        self.speed = max(
            0.5,
            min(2.0, float(speed)),
        )
        self.num_threads = max(
            1,
            int(num_threads),
        )
        self.debug = bool(debug)

        self._validate_zh_model()
        self._validate_en_model()

        if self.debug:
            print(
                "[TTS] 載入 PrimeTTS v2 中文模型...",
                flush=True,
            )

        self.zh_frontend = self._load_zh_frontend()
        self.zh_session = self._build_zh_session()

        # 啟動時先載入 g2pw，避免第一句中文才初始化。
        warmup_started = time.perf_counter()
        self.zh_frontend.text_to_ids("您好。")
        if self.debug:
            print(
                "[TTS] PrimeTTS 中文前端暖機完成："
                f"{time.perf_counter() - warmup_started:.3f} 秒",
                flush=True,
            )

        if self.debug:
            print(
                "[TTS] 載入 Piper 英文模型...",
                flush=True,
            )

        self.en_tts = self._build_en_tts()

        if self.debug:
            print(
                "[TTS] PrimeTTS＋Piper 已就緒。",
                flush=True,
            )

    @property
    def zh_model_path(self) -> Path:
        return (
            self.zh_model_dir
            / "v2_mbistft_16k"
            / "primetts_v2_xinran.onnx"
        )

    @property
    def zh_scripts_dir(self) -> Path:
        return self.zh_model_dir / "scripts"

    def _validate_zh_model(self) -> None:
        required = (
            self.zh_model_path,
            self.zh_scripts_dir
            / "frontend_bopomofo.py",
            self.zh_scripts_dir
            / "text_norm.py",
        )
        missing = [
            str(path)
            for path in required
            if not path.is_file()
        ]
        if missing:
            raise FileNotFoundError(
                "PrimeTTS 中文模型不完整：\n"
                + "\n".join(missing)
                + "\n請執行 install_primetts_v2.sh"
            )

    def _validate_en_model(self) -> None:
        required = (
            self.en_model_dir
            / "en_US-lessac-medium.onnx",
            self.en_model_dir
            / "tokens.txt",
            self.en_model_dir
            / "espeak-ng-data",
        )
        missing = [
            str(path)
            for path in required
            if not path.exists()
        ]
        if missing:
            raise FileNotFoundError(
                "Piper 英文模型不完整：\n"
                + "\n".join(missing)
            )

    def _load_zh_frontend(self) -> ModuleType:
        scripts = str(self.zh_scripts_dir)
        if scripts not in sys.path:
            sys.path.insert(0, scripts)

        # 清除可能從其他路徑載入的同名模組。
        existing = sys.modules.get(
            "frontend_bopomofo"
        )
        if existing is not None:
            existing_file = Path(
                getattr(existing, "__file__", "")
            ).resolve()
            if (
                self.zh_scripts_dir
                not in existing_file.parents
            ):
                sys.modules.pop(
                    "frontend_bopomofo",
                    None,
                )
                sys.modules.pop("text_norm", None)

        frontend = importlib.import_module(
            "frontend_bopomofo"
        )
        return frontend

    def _build_zh_session(
        self,
    ) -> ort.InferenceSession:
        options = ort.SessionOptions()
        options.intra_op_num_threads = (
            self.num_threads
        )
        options.inter_op_num_threads = 1
        options.execution_mode = (
            ort.ExecutionMode.ORT_SEQUENTIAL
        )
        options.graph_optimization_level = (
            ort.GraphOptimizationLevel
            .ORT_ENABLE_ALL
        )

        return ort.InferenceSession(
            str(self.zh_model_path),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )

    def _build_en_tts(
        self,
    ) -> sherpa_onnx.OfflineTts:
        config = sherpa_onnx.OfflineTtsConfig(
            model=sherpa_onnx.OfflineTtsModelConfig(
                vits=(
                    sherpa_onnx
                    .OfflineTtsVitsModelConfig(
                        model=str(
                            self.en_model_dir
                            / "en_US-lessac-medium.onnx"
                        ),
                        tokens=str(
                            self.en_model_dir
                            / "tokens.txt"
                        ),
                        data_dir=str(
                            self.en_model_dir
                            / "espeak-ng-data"
                        ),
                    )
                ),
                provider="cpu",
                debug=self.debug,
                num_threads=self.num_threads,
            ),
            max_num_sentences=1,
        )

        if not config.validate():
            raise RuntimeError(
                "Piper 英文 TTS 設定驗證失敗"
            )

        return sherpa_onnx.OfflineTts(config)

    def _apply_gain(
        self,
        samples: np.ndarray,
        gain_db: float,
    ) -> np.ndarray:
        value = np.asarray(
            samples,
            dtype=np.float32,
        ).reshape(-1)

        gain = 10.0 ** (
            float(gain_db) / 20.0
        )
        value = value * gain

        if value.size == 0:
            return value

        peak = float(
            np.max(np.abs(value))
        )
        if peak > self.peak_limit:
            value = value * (
                self.peak_limit / peak
            )
            if self.debug:
                print(
                    "[TTS 音量限制] "
                    f"峰值 {peak:.3f} "
                    f"→ {self.peak_limit:.3f}",
                    flush=True,
                )

        return value

    @staticmethod
    def _add_blanks(
        values: list[int],
    ) -> np.ndarray:
        sequence = [0]
        for value in values:
            sequence.extend(
                (int(value), 0)
            )
        return np.asarray(
            [sequence],
            dtype=np.int64,
        )

    def _synthesize_zh(
        self,
        text: str,
    ) -> tuple[np.ndarray, int]:
        converted = self.zh_frontend.text_to_ids(
            text
        )

        phone_ids = [
            int(value)
            for value in converted["phone_ids"]
        ]
        tone_ids = [
            int(value)
            for value in converted["tone_ids"]
        ]
        lang_ids = [
            int(value)
            for value in converted["lang_ids"]
        ]

        if not phone_ids:
            raise RuntimeError(
                "PrimeTTS 前端沒有產生音素"
            )

        x = self._add_blanks(phone_ids)
        tone = self._add_blanks(tone_ids)
        lang = self._add_blanks(lang_ids)
        x_lengths = np.asarray(
            [x.shape[1]],
            dtype=np.int64,
        )

        # 使用者的 speed 越大代表越快；
        # PrimeTTS length_scale 越小代表越快。
        length_scale = np.asarray(
            [1.0 / self.speed],
            dtype=np.float32,
        )

        candidates: dict[str, np.ndarray] = {
            "x": x,
            "phone": x,
            "tone": tone,
            "lang": lang,
            "x_lengths": x_lengths,
            "lengths": x_lengths,
            "sid": np.asarray(
                [0],
                dtype=np.int64,
            ),
            "speaker": np.asarray(
                [0],
                dtype=np.int64,
            ),
            "noise_scale": np.asarray(
                [0.667],
                dtype=np.float32,
            ),
            "noise_scale_w": np.asarray(
                [0.8],
                dtype=np.float32,
            ),
            "length_scale": length_scale,
        }

        feed: dict[str, np.ndarray] = {}
        unknown: list[str] = []

        for model_input in self.zh_session.get_inputs():
            name = model_input.name
            value = candidates.get(name)
            if value is None:
                unknown.append(name)
                continue
            feed[name] = value

        if unknown:
            raise RuntimeError(
                "PrimeTTS 出現未知 ONNX 輸入："
                + ", ".join(unknown)
            )

        outputs = self.zh_session.run(
            None,
            feed,
        )
        if not outputs:
            raise RuntimeError(
                "PrimeTTS 沒有輸出音訊"
            )

        samples = np.asarray(
            outputs[0],
            dtype=np.float32,
        ).reshape(-1)

        return samples, 16000

    def _synthesize_en(
        self,
        text: str,
    ) -> tuple[np.ndarray, int]:
        generation = (
            sherpa_onnx.GenerationConfig()
        )
        generation.sid = 0
        generation.speed = self.speed
        generation.silence_scale = 0.2

        audio = self.en_tts.generate(
            text,
            generation,
        )

        if len(audio.samples) == 0:
            raise RuntimeError(
                "Piper 沒有產生音訊"
            )

        return (
            np.asarray(
                audio.samples,
                dtype=np.float32,
            ),
            int(audio.sample_rate),
        )

    def synthesize(
        self,
        text: str,
        *,
        language: str,
    ) -> TTSResult:
        value = str(text or "").strip()
        if not value:
            raise ValueError(
                "TTS 文字不可為空"
            )

        language = str(
            language or "zh"
        ).strip().lower()
        if language not in {"zh", "en"}:
            language = "zh"

        started = time.perf_counter()

        if language == "zh":
            samples, sample_rate = (
                self._synthesize_zh(value)
            )
            gain_db = self.zh_gain_db
        else:
            samples, sample_rate = (
                self._synthesize_en(value)
            )
            gain_db = self.en_gain_db

        elapsed = (
            time.perf_counter() - started
        )

        samples = self._apply_gain(
            samples,
            gain_db,
        )

        if samples.size == 0:
            raise RuntimeError(
                "TTS 沒有產生有效音訊"
            )

        self.output_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        sf.write(
            str(self.output_path),
            samples,
            samplerate=sample_rate,
            subtype="PCM_16",
        )

        duration = (
            len(samples)
            / float(sample_rate)
        )
        rtf = (
            elapsed / duration
            if duration > 0
            else 0.0
        )

        return TTSResult(
            language=language,
            output_path=str(
                self.output_path
            ),
            generation_seconds=elapsed,
            audio_duration_seconds=duration,
            real_time_factor=rtf,
            gain_db=gain_db,
        )

    @staticmethod
    def play(
        audio_path: str | Path,
    ) -> None:
        player = shutil.which("aplay")
        if player is None:
            raise RuntimeError(
                "找不到 aplay，請安裝 alsa-utils"
            )

        completed = subprocess.run(
            [
                player,
                "-q",
                str(
                    Path(audio_path)
                    .expanduser()
                    .resolve()
                ),
            ],
            check=False,
        )
        if completed.returncode != 0:
            raise RuntimeError(
                "aplay 播放失敗："
                f"{completed.returncode}"
            )

    def speak(
        self,
        text: str,
        *,
        language: str,
    ) -> TTSResult:
        result = self.synthesize(
            text,
            language=language,
        )
        self.play(result.output_path)
        return result
