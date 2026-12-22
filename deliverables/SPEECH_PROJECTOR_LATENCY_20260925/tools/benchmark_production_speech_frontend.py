#!/usr/bin/env python3
"""Paired latency benchmark for the deployed speech frontend and full Whisper ASR.

This measures the time from an existing audio file to transcript text. It does
not start the microphone, CAN, HMI, intent classifier generation, or TTS.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from faster_whisper import WhisperModel

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from llm_intent_classifier import LLMIntentClassifier
from speech_qwen_decoder import SpeechQwenDecoder


def args_parse() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio", nargs="+", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--warmup-runs", type=int, default=1)
    parser.add_argument(
        "--whisper-model", default="Whisper_Models/faster-whisper-medium"
    )
    parser.add_argument(
        "--qwen-model", default="/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf"
    )
    parser.add_argument("--projector", default="WTL_model/projector_best.safetensors")
    return parser.parse_args()


def full_whisper_asr(model: WhisperModel, audio: Path) -> tuple[str, float]:
    start = time.perf_counter()
    segments, _ = model.transcribe(
        str(audio),
        beam_size=1,
        best_of=1,
        temperature=0.0,
        task="transcribe",
        language=None,
        vad_filter=True,
        condition_on_previous_text=False,
        compression_ratio_threshold=2.0,
        no_speech_threshold=0.65,
        log_prob_threshold=-1.0,
    )
    # faster-whisper returns a lazy generator, so materialize it inside timing.
    transcript = "".join(segment.text for segment in segments).strip()
    return transcript, time.perf_counter() - start


def main() -> None:
    args = args_parse()
    if args.runs <= args.warmup_runs or args.warmup_runs < 0:
        raise ValueError("runs must exceed warmup-runs >= 0")
    files = [path.resolve(strict=True) for path in args.audio]
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    csv_path = output / "paired_runs.csv"
    summary_path = output / "summary.json"
    if csv_path.exists() or summary_path.exists():
        raise FileExistsError(f"Benchmark output already exists: {output}")

    whisper = WhisperModel(
        args.whisper_model, device="cuda", compute_type="float16",
        num_workers=1, local_files_only=True,
    )
    llm = LLMIntentClassifier(
        model_path=args.qwen_model, n_ctx=8192, n_batch=512,
        n_ubatch=512, flash_attn=False,
    )
    speech = SpeechQwenDecoder(args.projector)
    rows: list[dict] = []
    for audio in files:
        for index in range(args.runs):
            order = ["whisper", "projector"] if index % 2 == 0 else ["projector", "whisper"]
            current: dict[str, tuple[str, float]] = {}
            for route in order:
                if route == "whisper":
                    current[route] = full_whisper_asr(whisper, audio)
                else:
                    start = time.perf_counter()
                    transcript = speech.transcribe(
                        whisper, llm.llm, audio, max_new_tokens=64
                    )
                    current[route] = (transcript, time.perf_counter() - start)
            original, original_sec = current["whisper"]
            trained, trained_sec = current["projector"]
            row = {
                "audio": str(audio),
                "run": index + 1,
                "warmup": int(index < args.warmup_runs),
                "original_transcript": original,
                "projector_transcript": trained,
                "original_ms": original_sec * 1000,
                "projector_ms": trained_sec * 1000,
                "saved_ms": (original_sec - trained_sec) * 1000,
                "reduction_pct": 100 * (original_sec - trained_sec) / original_sec,
            }
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
    with csv_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    measured = [row for row in rows if not row["warmup"]]
    groups = {}
    for audio in files:
        group = [row for row in measured if row["audio"] == str(audio)]
        original_ms = statistics.mean(row["original_ms"] for row in group)
        projector_ms = statistics.mean(row["projector_ms"] for row in group)
        groups[str(audio)] = {
            "n": len(group),
            "original_mean_ms": original_ms,
            "projector_mean_ms": projector_ms,
            "saved_mean_ms": original_ms - projector_ms,
            "reduction_pct": 100 * (original_ms - projector_ms) / original_ms,
            "speedup_x": original_ms / projector_ms,
        }
    original_mean = statistics.mean(row["original_ms"] for row in measured)
    projector_mean = statistics.mean(row["projector_ms"] for row in measured)
    summary = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "purpose": "audio file to transcript ready for LLM; production SpeechQwenDecoder versus full Whisper ASR",
        "comparison_note": "Whisper baseline uses the settings retained in demov4.2_orin.py transcribe_fast; current main loop uses SpeechQwenDecoder",
        "whisper_model": str(Path(args.whisper_model).resolve()),
        "qwen_model": str(Path(args.qwen_model).resolve()),
        "projector": str(Path(args.projector).resolve()),
        "runs_per_audio": args.runs,
        "warmup_runs_per_audio": args.warmup_runs,
        "measured_runs": len(measured),
        "by_audio": groups,
        "pooled": {
            "original_mean_ms": original_mean,
            "projector_mean_ms": projector_mean,
            "saved_mean_ms": original_mean - projector_mean,
            "reduction_pct": 100 * (original_mean - projector_mean) / original_mean,
            "speedup_x": original_mean / projector_mean,
        },
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(summary["pooled"], ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
