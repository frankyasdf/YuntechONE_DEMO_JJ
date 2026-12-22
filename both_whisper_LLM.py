#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Fair benchmark: ORIGINAL vs NEW speech pipeline in ONE process.

ORIGINAL
    audio
      -> faster-whisper Medium FULL ASR (Encoder + Decoder)
      -> transcript
      -> Qwen3.5 GGUF text LLM
      -> answer

NEW
    audio
      -> faster-whisper Medium Encoder
      -> trained SpeechProjector
      -> Qwen3.5 GGUF external embeddings
      -> transcript
      -> SAME Qwen3.5 GGUF text LLM
      -> answer

Fairness rules:
- Whisper model is loaded once and shared.
- Qwen GGUF is loaded once and shared.
- Projector is loaded once.
- Model loading is excluded from benchmark totals.
- Both pipelines use the same downstream Qwen model, system prompt,
  temperature, and max answer tokens.
- Runs are interleaved to reduce thermal / system-load bias.
- Run 1 is warm-up by default and excluded from summary.
- NEW frontend timing includes audio decoding.
- ORIGINAL ASR timing consumes the faster-whisper segment generator fully.

Requirements:
    numpy
    torch
    safetensors
    faster-whisper
    ctranslate2
    llama-cpp-python
"""

import argparse
import csv
import ctypes
import gc
import math
import statistics
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from safetensors.torch import load_file
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio
from ctranslate2 import StorageView
from llama_cpp import Llama, llama_cpp

try:
    from llama_cpp import __version__ as LLAMA_CPP_PY_VERSION
except Exception:
    LLAMA_CPP_PY_VERSION = "unknown"


# ============================================================================
# Defaults - edit these for your deployment machine
# ============================================================================

DEFAULT_WHISPER_MODEL = "./Whisper_Models/faster-whisper-medium"
DEFAULT_PROJECTOR_PATH = "./WTL_model/projector_best.safetensors"
DEFAULT_GGUF_PATH = "/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf"

WHISPER_DIM = 1024
QWEN_DIM = 2048
POOL_STRIDE = 4
MAX_MEL_FRAMES = 3000
MAX_ENCODER_FRAMES = 1500


# ============================================================================
# Projector - MUST match training exactly
# ============================================================================

class SpeechProjector(nn.Module):
    def __init__(
        self,
        whisper_dim=WHISPER_DIM,
        qwen_dim=QWEN_DIM,
        pool_stride=POOL_STRIDE,
    ):
        super().__init__()
        self.pool_stride = pool_stride
        self.norm = nn.LayerNorm(whisper_dim)
        self.projector = nn.Sequential(
            nn.Linear(whisper_dim, qwen_dim),
            nn.GELU(),
            nn.Linear(qwen_dim, qwen_dim),
        )

    def forward(self, x):
        # [B,T,1024] -> [B,1024,T]
        x = x.transpose(1, 2)

        x = F.avg_pool1d(
            x,
            kernel_size=self.pool_stride,
            stride=self.pool_stride,
        )

        # [B,1024,T2] -> [B,T2,1024]
        x = x.transpose(1, 2)

        x = self.norm(x)
        return self.projector(x)


# ============================================================================
# llama.cpp helpers
# ============================================================================

def check_llama_low_level_api():
    required = [
        "llama_model_n_embd",
        "llama_model_get_vocab",
        "llama_batch_init",
        "llama_batch_free",
        "llama_decode",
        "llama_sampler_chain_default_params",
        "llama_sampler_chain_init",
        "llama_sampler_chain_add",
        "llama_sampler_init_greedy",
        "llama_sampler_sample",
        "llama_sampler_free",
        "llama_vocab_is_eog",
    ]

    missing = [x for x in required if not hasattr(llama_cpp, x)]

    if missing:
        raise RuntimeError(
            "llama-cpp-python missing required low-level APIs:\n  "
            + "\n  ".join(missing)
        )


def reset_llama(llm):
    try:
        llm.reset()
    except Exception:
        pass


def fill_embedding_batch(batch, embeddings: np.ndarray):
    embeddings = np.ascontiguousarray(
        embeddings,
        dtype=np.float32,
    )

    n_tokens, _ = embeddings.shape
    batch.n_tokens = n_tokens

    ctypes.memmove(
        batch.embd,
        embeddings.ctypes.data,
        embeddings.nbytes,
    )

    for i in range(n_tokens):
        batch.pos[i] = i
        batch.n_seq_id[i] = 1
        batch.seq_id[i][0] = 0
        batch.logits[i] = 1 if i == n_tokens - 1 else 0


def fill_single_token_batch(batch, token_id: int, pos: int):
    batch.n_tokens = 1
    batch.token[0] = int(token_id)
    batch.pos[0] = int(pos)
    batch.n_seq_id[0] = 1
    batch.seq_id[0][0] = 0
    batch.logits[0] = 1


# ============================================================================
# ORIGINAL frontend: Whisper full ASR
# ============================================================================

def original_whisper_asr(
    whisper,
    audio_path: Path,
    beam_size: int,
    language,
):
    t0 = time.perf_counter()

    segments, info = whisper.transcribe(
        str(audio_path),
        beam_size=beam_size,
        language=language,
        vad_filter=False,
    )

    # faster-whisper is lazy: consume the generator before stopping timer.
    segments = list(segments)

    transcript = "".join(
        seg.text for seg in segments
    ).strip()

    elapsed = time.perf_counter() - t0

    return transcript, elapsed, info


# ============================================================================
# NEW frontend stage 1: audio -> Whisper encoder feature
# ============================================================================

def new_whisper_encoder_feature(
    whisper,
    audio_path: Path,
):
    # IMPORTANT:
    # Start timer BEFORE decode_audio so the NEW frontend includes decoding,
    # just like Whisper.transcribe() does in the ORIGINAL frontend.
    t_total0 = time.perf_counter()

    t_decode0 = time.perf_counter()
    audio = decode_audio(
        str(audio_path),
        sampling_rate=16000,
    )
    audio_decode_sec = time.perf_counter() - t_decode0

    duration_sec = len(audio) / 16000.0

    t_encoder0 = time.perf_counter()

    mel = whisper.feature_extractor(audio)

    if torch.is_tensor(mel):
        mel = mel.detach().cpu().numpy()
    else:
        mel = np.asarray(mel)

    mel = mel.astype(np.float32, copy=False)

    if mel.ndim != 2 or mel.shape[0] != 80:
        raise RuntimeError(
            f"Unexpected mel shape: {mel.shape}; expected [80,T]"
        )

    original_frames = int(mel.shape[-1])
    used_mel_frames = min(original_frames, MAX_MEL_FRAMES)

    if mel.shape[-1] < MAX_MEL_FRAMES:
        pad = np.zeros(
            (80, MAX_MEL_FRAMES - mel.shape[-1]),
            dtype=np.float32,
        )
        mel = np.concatenate([mel, pad], axis=1)
    else:
        mel = mel[:, :MAX_MEL_FRAMES]

    mel = np.ascontiguousarray(
        mel[None, :, :],
        dtype=np.float32,
    )

    mel_ct2 = StorageView.from_array(mel)

    encoder_output = whisper.model.encode(
        mel_ct2,
        to_cpu=True,
    )

    encoder_output = np.asarray(encoder_output)

    valid_frames = min(
        (used_mel_frames + 1) // 2,
        int(encoder_output.shape[1]),
        MAX_ENCODER_FRAMES,
    )

    feature_np = np.ascontiguousarray(
        encoder_output[0, :valid_frames, :],
        dtype=np.float32,
    )

    if feature_np.shape[1] != WHISPER_DIM:
        raise RuntimeError(
            f"Expected Whisper hidden={WHISPER_DIM}, got {feature_np.shape}"
        )

    encoder_sec = time.perf_counter() - t_encoder0
    total_sec = time.perf_counter() - t_total0

    return (
        torch.from_numpy(feature_np),
        duration_sec,
        audio_decode_sec,
        encoder_sec,
        total_sec,
    )


# ============================================================================
# NEW frontend stage 2: feature -> projector
# ============================================================================

@torch.inference_mode()
def run_projector(
    projector,
    feature: torch.Tensor,
    device: torch.device,
):
    x = feature.unsqueeze(0).to(
        device=device,
        dtype=torch.float32,
    )

    if device.type == "cuda":
        torch.cuda.synchronize()

    t0 = time.perf_counter()

    projected = projector(x)

    if device.type == "cuda":
        torch.cuda.synchronize()

    elapsed = time.perf_counter() - t0

    projected_np = (
        projected[0]
        .float()
        .cpu()
        .contiguous()
        .numpy()
    )

    return projected_np, elapsed


# ============================================================================
# NEW frontend stage 3: projected embeddings -> Qwen transcript
# ============================================================================

def qwen_transcript_from_embeddings(
    llm,
    embeddings: np.ndarray,
    max_new_tokens: int,
):
    check_llama_low_level_api()

    reset_llama(llm)

    embeddings = np.ascontiguousarray(
        embeddings,
        dtype=np.float32,
    )

    n_speech, n_embd = embeddings.shape

    model_n_embd = int(
        llama_cpp.llama_model_n_embd(llm.model)
    )

    if model_n_embd != n_embd:
        raise RuntimeError(
            f"Projector output dim={n_embd}, GGUF n_embd={model_n_embd}"
        )

    vocab = llama_cpp.llama_model_get_vocab(llm.model)

    sampler_params = llama_cpp.llama_sampler_chain_default_params()
    sampler = llama_cpp.llama_sampler_chain_init(sampler_params)

    llama_cpp.llama_sampler_chain_add(
        sampler,
        llama_cpp.llama_sampler_init_greedy(),
    )

    speech_batch = None
    token_batch = None
    generated_ids = []

    t_total0 = time.perf_counter()

    try:
        speech_batch = llama_cpp.llama_batch_init(
            n_speech,
            model_n_embd,
            1,
        )

        fill_embedding_batch(
            speech_batch,
            embeddings,
        )

        t_prefill0 = time.perf_counter()

        rc = llama_cpp.llama_decode(
            llm.ctx,
            speech_batch,
        )

        prefill_sec = time.perf_counter() - t_prefill0

        if rc != 0:
            raise RuntimeError(
                f"llama_decode(speech embeddings) failed: rc={rc}"
            )

        token_id = int(
            llama_cpp.llama_sampler_sample(
                sampler,
                llm.ctx,
                -1,
            )
        )

        token_batch = llama_cpp.llama_batch_init(
            1,
            0,
            1,
        )

        t_decode0 = time.perf_counter()

        for _ in range(max_new_tokens):
            if llama_cpp.llama_vocab_is_eog(
                vocab,
                token_id,
            ):
                break

            generated_ids.append(token_id)

            pos = n_speech + len(generated_ids) - 1

            fill_single_token_batch(
                token_batch,
                token_id,
                pos,
            )

            rc = llama_cpp.llama_decode(
                llm.ctx,
                token_batch,
            )

            if rc != 0:
                raise RuntimeError(
                    f"llama_decode(text token) failed: rc={rc}"
                )

            token_id = int(
                llama_cpp.llama_sampler_sample(
                    sampler,
                    llm.ctx,
                    -1,
                )
            )

        decode_sec = time.perf_counter() - t_decode0

        text_bytes = llm.detokenize(
            generated_ids,
            special=False,
        )

        transcript = text_bytes.decode(
            "utf-8",
            errors="replace",
        ).strip()

    finally:
        if speech_batch is not None:
            llama_cpp.llama_batch_free(speech_batch)

        if token_batch is not None:
            llama_cpp.llama_batch_free(token_batch)

        if sampler:
            llama_cpp.llama_sampler_free(sampler)

    total_sec = time.perf_counter() - t_total0

    return {
        "transcript": transcript,
        "generated_tokens": len(generated_ids),
        "prefill_sec": prefill_sec,
        "decode_sec": decode_sec,
        "total_sec": total_sec,
    }


# ============================================================================
# Shared downstream Qwen text LLM - SAME for both pipelines
# ============================================================================

def qwen_text_answer(
    llm,
    transcript: str,
    system_prompt: str,
    max_tokens: int,
):
    reset_llama(llm)

    messages = []

    if system_prompt.strip():
        messages.append({
            "role": "system",
            "content": system_prompt.strip(),
        })

    messages.append({
        "role": "user",
        "content": transcript,
    })

    t0 = time.perf_counter()

    result = llm.create_chat_completion(
        messages=messages,
        max_tokens=max_tokens,
        temperature=0.0,
    )

    elapsed = time.perf_counter() - t0

    answer = (
        result["choices"][0]["message"]["content"]
        or ""
    ).strip()

    usage = result.get("usage", {})

    return answer, elapsed, usage


# ============================================================================
# One run of each pipeline
# ============================================================================

def run_original_pipeline(args, whisper, llm, audio_path):
    transcript, asr_sec, info = original_whisper_asr(
        whisper=whisper,
        audio_path=audio_path,
        beam_size=args.beam_size,
        language=args.language,
    )

    answer, llm_sec, usage = qwen_text_answer(
        llm=llm,
        transcript=transcript,
        system_prompt=args.system_prompt,
        max_tokens=args.answer_max_tokens,
    )

    return {
        "transcript": transcript,
        "answer": answer,
        "frontend_sec": asr_sec,
        "answer_sec": llm_sec,
        "full_sec": asr_sec + llm_sec,
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
    }


def run_new_pipeline(
    args,
    whisper,
    projector,
    projector_device,
    llm,
    audio_path,
):
    (
        feature,
        duration_sec,
        decode_sec,
        encoder_sec,
        encoder_total_sec,
    ) = new_whisper_encoder_feature(
        whisper=whisper,
        audio_path=audio_path,
    )

    projected, projector_sec = run_projector(
        projector=projector,
        feature=feature,
        device=projector_device,
    )

    transcript_result = qwen_transcript_from_embeddings(
        llm=llm,
        embeddings=projected,
        max_new_tokens=args.transcript_max_tokens,
    )

    transcript = transcript_result["transcript"]

    answer, llm_sec, usage = qwen_text_answer(
        llm=llm,
        transcript=transcript,
        system_prompt=args.system_prompt,
        max_tokens=args.answer_max_tokens,
    )

    frontend_sec = (
        encoder_total_sec
        + projector_sec
        + transcript_result["total_sec"]
    )

    return {
        "transcript": transcript,
        "answer": answer,
        "audio_duration_sec": duration_sec,
        "audio_decode_sec": decode_sec,
        "whisper_encoder_sec": encoder_sec,
        "whisper_encoder_total_sec": encoder_total_sec,
        "projector_sec": projector_sec,
        "speech_prefill_sec": transcript_result["prefill_sec"],
        "transcript_decode_sec": transcript_result["decode_sec"],
        "transcript_generated_tokens": transcript_result["generated_tokens"],
        "frontend_sec": frontend_sec,
        "answer_sec": llm_sec,
        "full_sec": frontend_sec + llm_sec,
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
    }


# ============================================================================
# Stats
# ============================================================================

def calc_stats(values):
    values = list(values)

    if not values:
        return {
            "mean": float("nan"),
            "stdev": float("nan"),
            "min": float("nan"),
            "max": float("nan"),
        }

    return {
        "mean": statistics.mean(values),
        "stdev": statistics.stdev(values) if len(values) >= 2 else 0.0,
        "min": min(values),
        "max": max(values),
    }


def fmt_ms(sec):
    return f"{sec * 1000:.1f} ms"


def print_stats_row(name, values):
    s = calc_stats(values)

    print(
        f"{name:<32}"
        f"{s['mean']*1000:>10.1f} ms   "
        f"± {s['stdev']*1000:>8.1f}   "
        f"min {s['min']*1000:>8.1f}   "
        f"max {s['max']*1000:>8.1f}"
    )

    return s


# ============================================================================
# CLI
# ============================================================================

def parse_args():
    p = argparse.ArgumentParser(
        description="Fair benchmark: Whisper full ASR vs Encoder+Projector+Qwen"
    )

    p.add_argument(
        "--audio",
        required=True,
    )

    p.add_argument(
        "--whisper-model",
        default=DEFAULT_WHISPER_MODEL,
    )

    p.add_argument(
        "--projector",
        default=DEFAULT_PROJECTOR_PATH,
    )

    p.add_argument(
        "--gguf",
        default=DEFAULT_GGUF_PATH,
    )

    p.add_argument(
        "--runs",
        type=int,
        default=10,
        help="Total runs. Run 1 is warm-up by default.",
    )

    p.add_argument(
        "--warmup-runs",
        type=int,
        default=1,
        help="Number of initial runs excluded from summary.",
    )

    p.add_argument(
        "--beam-size",
        type=int,
        default=1,
    )

    p.add_argument(
        "--language",
        default=None,
        help="e.g. zh, en; omit for auto detect",
    )

    p.add_argument(
        "--whisper-device",
        default="cuda",
        choices=["cuda", "cpu", "auto"],
    )

    p.add_argument(
        "--whisper-compute-type",
        default="float16",
    )

    p.add_argument(
        "--projector-device",
        default="cpu",
        choices=["cpu", "cuda"],
    )

    p.add_argument(
        "--transcript-max-tokens",
        type=int,
        default=64,
    )

    p.add_argument(
        "--answer-max-tokens",
        type=int,
        default=64,
    )

    p.add_argument(
        "--system-prompt",
        default="",
        help=(
            "Shared system prompt used by BOTH downstream LLM calls. "
            "Default is empty for a neutral comparison."
        ),
    )

    p.add_argument(
        "--n-ctx",
        type=int,
        default=2048,
    )

    p.add_argument(
        "--n-gpu-layers",
        type=int,
        default=-1,
    )

    p.add_argument(
        "--csv",
        default="benchmark_both_pipelines.csv",
    )

    p.add_argument(
        "--llama-verbose",
        action="store_true",
    )

    return p.parse_args()


# ============================================================================
# Main
# ============================================================================

def main():
    args = parse_args()

    if args.runs <= args.warmup_runs:
        raise ValueError(
            "--runs must be greater than --warmup-runs"
        )

    audio_path = Path(args.audio).expanduser().resolve()
    projector_path = Path(args.projector).expanduser().resolve()
    gguf_path = Path(args.gguf).expanduser().resolve()
    csv_path = Path(args.csv).expanduser().resolve()

    if not audio_path.exists():
        raise FileNotFoundError(audio_path)

    if args.whisper_model.startswith("/") and not Path(args.whisper_model).exists():
        raise FileNotFoundError(
            f"Whisper model not found: {args.whisper_model}"
        )

    if not projector_path.exists():
        raise FileNotFoundError(projector_path)

    if not gguf_path.exists():
        raise FileNotFoundError(gguf_path)

    print("=" * 88)
    print("FAIR BENCHMARK: ORIGINAL vs ENCODER+PROJECTOR+QWEN")
    print("=" * 88)
    print("Audio:", audio_path)
    print("Whisper:", args.whisper_model)
    print("Projector:", projector_path)
    print("GGUF:", gguf_path)
    print("Runs:", args.runs)
    print("Warm-up runs excluded:", args.warmup_runs)
    print("Beam size:", args.beam_size)
    print("Shared system prompt:", repr(args.system_prompt))
    print("Shared answer max tokens:", args.answer_max_tokens)
    print("llama-cpp-python:", LLAMA_CPP_PY_VERSION)

    # ------------------------------------------------------------------
    # Load shared Whisper once
    # ------------------------------------------------------------------
    print("\nLoading Whisper once...", flush=True)

    t0 = time.perf_counter()

    whisper = WhisperModel(
        args.whisper_model,
        device=args.whisper_device,
        compute_type=args.whisper_compute_type,
    )

    whisper_load_sec = time.perf_counter() - t0

    print(
        f"Whisper loaded in {whisper_load_sec:.3f} sec",
        flush=True,
    )

    # ------------------------------------------------------------------
    # Load Projector once
    # ------------------------------------------------------------------
    print("Loading Projector once...", flush=True)

    projector = SpeechProjector()

    state = load_file(
        str(projector_path),
        device="cpu",
    )

    projector.load_state_dict(
        state,
        strict=True,
    )

    projector_device = torch.device(
        args.projector_device
    )

    projector.to(projector_device)
    projector.eval()

    # ------------------------------------------------------------------
    # Load Qwen GGUF once
    # ------------------------------------------------------------------
    print("Loading Qwen GGUF once...", flush=True)

    t0 = time.perf_counter()

    llm = Llama(
        model_path=str(gguf_path),
        n_ctx=args.n_ctx,
        n_batch=512,
        n_gpu_layers=args.n_gpu_layers,
        logits_all=False,
        verbose=args.llama_verbose,
    )

    qwen_load_sec = time.perf_counter() - t0

    qwen_embd = int(
        llama_cpp.llama_model_n_embd(llm.model)
    )

    if qwen_embd != QWEN_DIM:
        raise RuntimeError(
            f"GGUF n_embd={qwen_embd}, expected {QWEN_DIM}"
        )

    print(
        f"Qwen loaded in {qwen_load_sec:.3f} sec; n_embd={qwen_embd}",
        flush=True,
    )

    print("\nModel loading is EXCLUDED from benchmark totals.")

    rows = []
    original_results = []
    new_results = []

    # ------------------------------------------------------------------
    # Interleaved benchmark
    # ------------------------------------------------------------------
    for run_idx in range(args.runs):
        run_no = run_idx + 1
        is_warmup = run_idx < args.warmup_runs

        print("\n" + "-" * 88)
        print(
            f"RUN {run_no}/{args.runs}"
            + ("  [WARM-UP, excluded]" if is_warmup else "")
        )

        # Alternate order to reduce systematic bias.
        if run_idx % 2 == 0:
            order = ["original", "new"]
        else:
            order = ["new", "original"]

        current = {}

        for pipeline in order:
            if pipeline == "original":
                print("\n[ORIGINAL] Whisper FULL ASR -> Qwen answer")

                r = run_original_pipeline(
                    args=args,
                    whisper=whisper,
                    llm=llm,
                    audio_path=audio_path,
                )

                current["original"] = r

                print("Transcript:", r["transcript"])
                print("Answer:", r["answer"])
                print(
                    f"ASR={fmt_ms(r['frontend_sec'])}, "
                    f"LLM={fmt_ms(r['answer_sec'])}, "
                    f"FULL={fmt_ms(r['full_sec'])}"
                )

            else:
                print("\n[NEW] Encoder -> Projector -> Qwen transcript -> Qwen answer")

                r = run_new_pipeline(
                    args=args,
                    whisper=whisper,
                    projector=projector,
                    projector_device=projector_device,
                    llm=llm,
                    audio_path=audio_path,
                )

                current["new"] = r

                print("Transcript:", r["transcript"])
                print("Answer:", r["answer"])
                print(
                    f"Frontend={fmt_ms(r['frontend_sec'])}, "
                    f"LLM={fmt_ms(r['answer_sec'])}, "
                    f"FULL={fmt_ms(r['full_sec'])}"
                )

        o = current["original"]
        n = current["new"]

        speedup_frontend = (
            o["frontend_sec"] / n["frontend_sec"]
            if n["frontend_sec"] > 0
            else float("nan")
        )

        reduction_frontend = (
            (o["frontend_sec"] - n["frontend_sec"])
            / o["frontend_sec"]
            * 100.0
            if o["frontend_sec"] > 0
            else float("nan")
        )

        speedup_full = (
            o["full_sec"] / n["full_sec"]
            if n["full_sec"] > 0
            else float("nan")
        )

        reduction_full = (
            (o["full_sec"] - n["full_sec"])
            / o["full_sec"]
            * 100.0
            if o["full_sec"] > 0
            else float("nan")
        )

        print("\nRUN comparison:")
        print(
            f"Frontend speedup: {speedup_frontend:.3f}x, "
            f"latency reduction: {reduction_frontend:.2f}%"
        )
        print(
            f"Full speedup    : {speedup_full:.3f}x, "
            f"latency reduction: {reduction_full:.2f}%"
        )

        row = {
            "run": run_no,
            "warmup": int(is_warmup),

            "original_transcript": o["transcript"],
            "original_frontend_ms": o["frontend_sec"] * 1000,
            "original_llm_ms": o["answer_sec"] * 1000,
            "original_full_ms": o["full_sec"] * 1000,
            "original_prompt_tokens": o["prompt_tokens"],
            "original_completion_tokens": o["completion_tokens"],

            "new_transcript": n["transcript"],
            "new_audio_decode_ms": n["audio_decode_sec"] * 1000,
            "new_whisper_encoder_ms": n["whisper_encoder_sec"] * 1000,
            "new_projector_ms": n["projector_sec"] * 1000,
            "new_speech_prefill_ms": n["speech_prefill_sec"] * 1000,
            "new_transcript_decode_ms": n["transcript_decode_sec"] * 1000,
            "new_frontend_ms": n["frontend_sec"] * 1000,
            "new_llm_ms": n["answer_sec"] * 1000,
            "new_full_ms": n["full_sec"] * 1000,
            "new_prompt_tokens": n["prompt_tokens"],
            "new_completion_tokens": n["completion_tokens"],

            "frontend_speedup_x": speedup_frontend,
            "frontend_latency_reduction_pct": reduction_frontend,
            "full_speedup_x": speedup_full,
            "full_latency_reduction_pct": reduction_full,
        }

        rows.append(row)

        if not is_warmup:
            original_results.append(o)
            new_results.append(n)

    # ------------------------------------------------------------------
    # Save CSV
    # ------------------------------------------------------------------
    with csv_path.open(
        "w",
        newline="",
        encoding="utf-8-sig",
    ) as f:
        writer = csv.DictWriter(
            f,
            fieldnames=list(rows[0].keys()),
        )
        writer.writeheader()
        writer.writerows(rows)

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------
    print("\n" + "=" * 88)
    print("SUMMARY - WARM-UP EXCLUDED")
    print("=" * 88)
    print(
        f"Measured runs: {len(original_results)} "
        f"(total={args.runs}, warmup excluded={args.warmup_runs})"
    )

    original_frontend = [
        r["frontend_sec"]
        for r in original_results
    ]

    new_frontend = [
        r["frontend_sec"]
        for r in new_results
    ]

    original_llm = [
        r["answer_sec"]
        for r in original_results
    ]

    new_llm = [
        r["answer_sec"]
        for r in new_results
    ]

    original_full = [
        r["full_sec"]
        for r in original_results
    ]

    new_full = [
        r["full_sec"]
        for r in new_results
    ]

    print("\nLatency statistics:")
    print(
        f"{'Metric':<32}"
        f"{'Mean':>13}   "
        f"{'StdDev':>10}   "
        f"{'Min':>12}   "
        f"{'Max':>12}"
    )

    o_front_stats = print_stats_row(
        "ORIGINAL frontend",
        original_frontend,
    )

    n_front_stats = print_stats_row(
        "NEW frontend",
        new_frontend,
    )

    print_stats_row(
        "ORIGINAL downstream Qwen",
        original_llm,
    )

    print_stats_row(
        "NEW downstream Qwen",
        new_llm,
    )

    o_full_stats = print_stats_row(
        "ORIGINAL full pipeline",
        original_full,
    )

    n_full_stats = print_stats_row(
        "NEW full pipeline",
        new_full,
    )

    frontend_speedup = (
        o_front_stats["mean"] / n_front_stats["mean"]
    )

    frontend_reduction = (
        (o_front_stats["mean"] - n_front_stats["mean"])
        / o_front_stats["mean"]
        * 100.0
    )

    full_speedup = (
        o_full_stats["mean"] / n_full_stats["mean"]
    )

    full_reduction = (
        (o_full_stats["mean"] - n_full_stats["mean"])
        / o_full_stats["mean"]
        * 100.0
    )

    print("\nFINAL COMPARISON")
    print("-" * 88)

    print(
        f"Speech frontend:\n"
        f"  ORIGINAL mean : {o_front_stats['mean']*1000:.1f} ms\n"
        f"  NEW mean      : {n_front_stats['mean']*1000:.1f} ms\n"
        f"  Saved         : {(o_front_stats['mean']-n_front_stats['mean'])*1000:.1f} ms\n"
        f"  Reduction     : {frontend_reduction:.2f}%\n"
        f"  Speedup       : {frontend_speedup:.3f}x"
    )

    print()

    print(
        f"Full speech -> LLM answer pipeline:\n"
        f"  ORIGINAL mean : {o_full_stats['mean']*1000:.1f} ms\n"
        f"  NEW mean      : {n_full_stats['mean']*1000:.1f} ms\n"
        f"  Saved         : {(o_full_stats['mean']-n_full_stats['mean'])*1000:.1f} ms\n"
        f"  Reduction     : {full_reduction:.2f}%\n"
        f"  Speedup       : {full_speedup:.3f}x"
    )

    print("\nTranscript check:")
    print("ORIGINAL:", original_results[-1]["transcript"])
    print("NEW     :", new_results[-1]["transcript"])

    print("\nCSV:")
    print(csv_path)

    print("\nIMPORTANT:")
    print(
        "- Model load times are excluded.\n"
        "- NEW frontend includes decode_audio time.\n"
        "- Run 1 is excluded by default as warm-up.\n"
        "- Both downstream LLM stages use identical settings.\n"
        "- If transcript contents differ, full-pipeline LLM token counts may also differ; "
        "use the frontend comparison as the cleanest architectural latency metric."
    )


if __name__ == "__main__":
    main()

