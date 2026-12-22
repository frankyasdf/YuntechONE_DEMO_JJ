#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Deployment-side end-to-end test

NEW WAV/MP3
    -> faster-whisper Medium Encoder
    -> trained SpeechProjector
    -> Qwen3.5-2B GGUF via llama.cpp external input embeddings
    -> autoregressive transcript

This script DOES NOT use the Whisper decoder and DOES NOT feed ground-truth text.

Expected training architecture:
    Whisper Medium feature [T,1024]
      -> avg_pool1d(kernel=4, stride=4)
      -> LayerNorm(1024)
      -> Linear(1024,2048)
      -> GELU
      -> Linear(2048,2048)
      -> Qwen3.5-2B

Requirements:
    numpy
    torch
    safetensors
    faster-whisper
    ctranslate2
    llama-cpp-python

The llama-cpp-python build must expose the recent low-level llama.cpp API:
    llama_batch_init(..., embd=...)
    llama_decode(...)
    llama_sampler_*
"""

import argparse
import ctypes
import gc
import sys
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


# ============================================================
# 自訂模型位置
# ============================================================
# 這三個位置都可以直接改。
# 執行時若另外傳 --whisper-model / --projector / --gguf，
# 命令列參數會覆蓋這裡的預設值。

DEFAULT_WHISPER_MODEL = "medium"
# 也可以改成本地 faster-whisper CT2 模型，例如：
DEFAULT_WHISPER_MODEL = "./Whisper_Models/faster-whisper-medium"

DEFAULT_PROJECTOR_PATH = "./WTL_model/projector_best.safetensors"

DEFAULT_GGUF_PATH = "/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf"


WHISPER_DIM = 1024
QWEN_DIM = 2048
POOL_STRIDE = 4
MAX_MEL_FRAMES = 3000
MAX_ENCODER_FRAMES = 1500


class SpeechProjector(nn.Module):
    """MUST be identical to the projector used during training."""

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

        # Same pooling as training.
        x = F.avg_pool1d(
            x,
            kernel_size=self.pool_stride,
            stride=self.pool_stride,
        )

        # [B,1024,T2] -> [B,T2,1024]
        x = x.transpose(1, 2)

        x = self.norm(x)
        x = self.projector(x)
        return x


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

    missing = [name for name in required if not hasattr(llama_cpp, name)]

    if missing:
        raise RuntimeError(
            "llama-cpp-python 版本太舊，缺少底層 API:\n  "
            + "\n  ".join(missing)
            + "\n請更新成支援目前 llama.cpp batch embedding API 的版本。"
        )


def extract_whisper_feature(
    audio_path: Path,
    model_name_or_path: str,
    device: str,
    compute_type: str,
):
    """
    Reproduce the feature extraction used for projector training.

    Returns:
        torch.FloatTensor [T,1024] on CPU
        duration_sec
    """

    print("\n[1/4] Loading faster-whisper:", model_name_or_path, flush=True)

    model = WhisperModel(
        model_name_or_path,
        device=device,
        compute_type=compute_type,
    )

    print("[1/4] Decoding audio:", audio_path, flush=True)

    audio = decode_audio(
        str(audio_path),
        sampling_rate=16000,
    )

    duration_sec = len(audio) / 16000.0

    if duration_sec > 30.0:
        print(
            f"[WARN] Audio is {duration_sec:.2f}s. "
            "Only the first ~30s are used, matching Whisper's window.",
            flush=True,
        )

    t0 = time.perf_counter()

    # faster-whisper FeatureExtractor.
    mel = model.feature_extractor(audio)

    if torch.is_tensor(mel):
        mel = mel.detach().cpu().numpy()
    else:
        mel = np.asarray(mel)

    mel = mel.astype(np.float32, copy=False)

    if mel.ndim != 2:
        raise RuntimeError(
            f"Unexpected mel shape: {mel.shape}; expected [80,T]"
        )

    if mel.shape[0] != 80:
        raise RuntimeError(
            f"Expected 80 mel bins for Whisper Medium, got {mel.shape[0]}"
        )

    original_frames = int(mel.shape[-1])
    used_mel_frames = min(original_frames, MAX_MEL_FRAMES)

    # Same 30s pad/crop used when the training feature cache was created.
    if mel.shape[-1] < MAX_MEL_FRAMES:
        pad = np.zeros(
            (80, MAX_MEL_FRAMES - mel.shape[-1]),
            dtype=np.float32,
        )
        mel = np.concatenate([mel, pad], axis=1)
    else:
        mel = mel[:, :MAX_MEL_FRAMES]

    mel = mel[None, :, :]  # [1,80,3000]
    mel = np.ascontiguousarray(mel, dtype=np.float32)

    mel_ct2 = StorageView.from_array(mel)

    encoder_output = model.model.encode(
        mel_ct2,
        to_cpu=True,
    )

    encoder_output = np.asarray(encoder_output)

    if encoder_output.ndim != 3:
        raise RuntimeError(
            f"Unexpected encoder shape: {encoder_output.shape}"
        )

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

    elapsed = time.perf_counter() - t0

    print(
        f"[1/4] Whisper feature: {feature_np.shape}, "
        f"{elapsed*1000:.1f} ms",
        flush=True,
    )

    # Release the CT2 Whisper model before GGUF load for a one-shot test.
    del model
    gc.collect()

    return torch.from_numpy(feature_np), duration_sec, elapsed


@torch.inference_mode()
def run_projector(
    feature: torch.Tensor,
    projector_path: Path,
    device: str,
):
    print("\n[2/4] Loading projector:", projector_path, flush=True)

    if not projector_path.exists():
        raise FileNotFoundError(projector_path)

    projector = SpeechProjector()

    state = load_file(
        str(projector_path),
        device="cpu",
    )

    projector.load_state_dict(
        state,
        strict=True,
    )

    projector.eval()

    # CPU is the safest default on deployment because Whisper and llama.cpp
    # may already use CUDA. Use --projector-device cuda if desired.
    pdev = torch.device(device)
    projector.to(pdev)

    x = feature.unsqueeze(0).to(
        pdev,
        dtype=torch.float32,
    )

    if pdev.type == "cuda":
        torch.cuda.synchronize()

    t0 = time.perf_counter()

    projected = projector(x)

    if pdev.type == "cuda":
        torch.cuda.synchronize()

    elapsed = time.perf_counter() - t0

    # llama.cpp llama_batch.embd requires float32 input.
    projected_np = (
        projected[0]
        .float()
        .cpu()
        .contiguous()
        .numpy()
    )

    if projected_np.ndim != 2 or projected_np.shape[1] != QWEN_DIM:
        raise RuntimeError(
            f"Unexpected projected shape: {projected_np.shape}"
        )

    print(
        f"[2/4] Projected speech: {projected_np.shape}, "
        f"{elapsed*1000:.1f} ms",
        flush=True,
    )

    del projector, x, projected
    if pdev.type == "cuda":
        torch.cuda.empty_cache()

    return projected_np, elapsed


def fill_embedding_batch(batch, embeddings: np.ndarray):
    """
    Fill a llama_batch in external-embedding mode.

    embeddings:
        [N, n_embd], float32 contiguous
    """

    embeddings = np.ascontiguousarray(
        embeddings,
        dtype=np.float32,
    )

    n_tokens, n_embd = embeddings.shape

    batch.n_tokens = n_tokens

    # llama_batch_init(..., embd=n_embd, ...) allocates n_tokens*n_embd floats.
    ctypes.memmove(
        batch.embd,
        embeddings.ctypes.data,
        embeddings.nbytes,
    )

    for i in range(n_tokens):
        batch.pos[i] = i
        batch.n_seq_id[i] = 1
        batch.seq_id[i][0] = 0

        # We only need logits for the last speech embedding;
        # those logits predict the first transcript token.
        batch.logits[i] = 1 if i == n_tokens - 1 else 0


def fill_single_token_batch(batch, token_id: int, pos: int):
    batch.n_tokens = 1
    batch.token[0] = int(token_id)
    batch.pos[0] = int(pos)
    batch.n_seq_id[0] = 1
    batch.seq_id[0][0] = 0
    batch.logits[0] = 1


def gguf_generate_from_embeddings(
    embeddings: np.ndarray,
    gguf_path: Path,
    max_new_tokens: int,
    n_ctx: int,
    n_gpu_layers: int,
    verbose: bool,
    llm_answer: bool,
    system_prompt: str,
    answer_max_tokens: int,
):
    """
    Feed projected speech embeddings directly into llama.cpp, then
    autoregressively generate transcript tokens.

    No text prompt and no ground truth are supplied.
    """

    check_llama_low_level_api()

    if not gguf_path.exists():
        raise FileNotFoundError(gguf_path)

    n_speech = int(embeddings.shape[0])

    if n_speech + max_new_tokens + 8 > n_ctx:
        raise ValueError(
            f"n_ctx={n_ctx} is too small for "
            f"{n_speech} speech tokens + {max_new_tokens} generated tokens"
        )

    # Initial speech batch must fit n_batch.
    n_batch = max(512, n_speech)

    print("\n[3/4] Loading GGUF:", gguf_path, flush=True)
    print(
        f"[3/4] llama-cpp-python={LLAMA_CPP_PY_VERSION}, "
        f"n_ctx={n_ctx}, n_batch={n_batch}, n_gpu_layers={n_gpu_layers}",
        flush=True,
    )

    t_load0 = time.perf_counter()

    llm = Llama(
        model_path=str(gguf_path),
        n_ctx=n_ctx,
        n_batch=n_batch,
        n_gpu_layers=n_gpu_layers,
        logits_all=False,
        verbose=verbose,
    )

    load_elapsed = time.perf_counter() - t_load0

    model_n_embd = int(
        llama_cpp.llama_model_n_embd(llm.model)
    )

    if model_n_embd != QWEN_DIM:
        raise RuntimeError(
            f"GGUF embedding dimension is {model_n_embd}, "
            f"but projector outputs {QWEN_DIM}. "
            "Make sure this is the same Qwen3.5-2B base model."
        )

    vocab = llama_cpp.llama_model_get_vocab(llm.model)

    if not vocab:
        raise RuntimeError("Failed to get GGUF vocabulary")

    print(
        f"[3/4] GGUF loaded in {load_elapsed:.2f}s, "
        f"n_embd={model_n_embd}",
        flush=True,
    )

    # Greedy decoding matches the first functional test we want.
    sampler_params = llama_cpp.llama_sampler_chain_default_params()
    sampler = llama_cpp.llama_sampler_chain_init(sampler_params)

    if not sampler:
        raise RuntimeError("Failed to create llama sampler")

    llama_cpp.llama_sampler_chain_add(
        sampler,
        llama_cpp.llama_sampler_init_greedy(),
    )

    speech_batch = None
    token_batch = None

    generated_ids = []

    try:
        # ------------------------------------------------------------
        # 1) External speech embeddings -> first transcript token logits
        # ------------------------------------------------------------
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

        prefill_elapsed = time.perf_counter() - t_prefill0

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

        # Reusable 1-token batch for autoregressive text generation.
        token_batch = llama_cpp.llama_batch_init(
            1,
            0,
            1,
        )

        # ------------------------------------------------------------
        # 2) Generated token -> next token -> ...
        # ------------------------------------------------------------
        t_decode0 = time.perf_counter()

        for step in range(max_new_tokens):
            if llama_cpp.llama_vocab_is_eog(
                vocab,
                token_id,
            ):
                break

            generated_ids.append(token_id)

            # After speech positions 0..n_speech-1,
            # the first generated token is inserted at position n_speech.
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
                    f"llama_decode(text token) failed at step={step}: rc={rc}"
                )

            token_id = int(
                llama_cpp.llama_sampler_sample(
                    sampler,
                    llm.ctx,
                    -1,
                )
            )

        decode_elapsed = time.perf_counter() - t_decode0

        # High-level detokenizer is convenient and uses the same GGUF vocab.
        text_bytes = llm.detokenize(
            generated_ids,
            special=False,
        )

        text = text_bytes.decode(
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

    # ------------------------------------------------------------
    # Optional second stage: use the SAME GGUF as a normal text LLM.
    # This is intentionally kept neutral so it can match a plain
    # Whisper -> text -> LLM baseline.
    # ------------------------------------------------------------
    llm_answer_text = ""
    llm_answer_sec = 0.0
    llm_usage = {}

    if llm_answer:
        try:
            llm.reset()
        except Exception:
            pass

        messages = []

        if system_prompt.strip():
            messages.append({
                "role": "system",
                "content": system_prompt.strip(),
            })

        messages.append({
            "role": "user",
            "content": text,
        })

        t_answer0 = time.perf_counter()

        answer_result = llm.create_chat_completion(
            messages=messages,
            max_tokens=answer_max_tokens,
            temperature=0.0,
        )

        llm_answer_sec = time.perf_counter() - t_answer0

        llm_answer_text = (
            answer_result["choices"][0]["message"]["content"] or ""
        ).strip()

        llm_usage = answer_result.get("usage", {})

    return {
        "text": text,
        "generated_ids": generated_ids,
        "gguf_load_sec": load_elapsed,
        "speech_prefill_sec": prefill_elapsed,
        "text_decode_sec": decode_elapsed,
        "llm_answer": llm_answer_text,
        "llm_answer_sec": llm_answer_sec,
        "llm_usage": llm_usage,
    }


def parse_args():
    p = argparse.ArgumentParser(
        description=(
            "End-to-end unseen speech test: "
            "audio -> Whisper Encoder -> Projector -> Qwen3.5 GGUF"
        )
    )

    p.add_argument(
        "--audio",
        required=True,
        help="New/unseen WAV, MP3, FLAC, ...",
    )

    p.add_argument(
        "--projector",
        default=DEFAULT_PROJECTOR_PATH,
        help=(
            "projector_best.safetensors 路徑；"
            "未指定時使用程式上方 DEFAULT_PROJECTOR_PATH"
        ),
    )

    p.add_argument(
        "--gguf",
        default=DEFAULT_GGUF_PATH,
        help=(
            "Qwen3.5 GGUF 模型路徑；"
            "未指定時使用程式上方 DEFAULT_GGUF_PATH"
        ),
    )

    p.add_argument(
        "--whisper-model",
        default=DEFAULT_WHISPER_MODEL,
        help=(
            "faster-whisper 模型名稱或本地 CT2 模型路徑；"
            "未指定時使用程式上方 DEFAULT_WHISPER_MODEL"
        ),
    )

    p.add_argument(
        "--whisper-device",
        default="cuda",
        choices=["cuda", "cpu", "auto"],
    )

    p.add_argument(
        "--whisper-compute-type",
        default="float16",
        help="e.g. float16, int8_float16, int8",
    )

    p.add_argument(
        "--projector-device",
        default="cpu",
        choices=["cpu", "cuda"],
        help="CPU is safest for first deployment test",
    )

    p.add_argument(
        "--max-new-tokens",
        type=int,
        default=64,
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
        help="-1 = offload as much GGUF as possible to GPU",
    )

    p.add_argument(
        "--llm-answer",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "Transcript 產生後，再用同一個 Qwen GGUF 做一般文字 LLM 回答。"
            "預設開啟；可用 --no-llm-answer 關閉。"
        ),
    )

    p.add_argument(
        "--answer-max-tokens",
        type=int,
        default=64,
        help="LLM 回答最多生成 token 數",
    )

    p.add_argument(
        "--system-prompt",
        default="",
        help=(
            "第二階段文字 LLM 的 system prompt。"
            "預設為空，也就是只把 transcript 當 user 訊息，"
            "避免額外指定『車載助理』等角色。"
        ),
    )

    p.add_argument(
        "--llama-verbose",
        action="store_true",
    )

    return p.parse_args()


def main():
    args = parse_args()

    audio_path = Path(args.audio).expanduser().resolve()
    projector_path = Path(args.projector).expanduser().resolve()
    gguf_path = Path(args.gguf).expanduser().resolve()

    if not audio_path.exists():
        raise FileNotFoundError(audio_path)

    print("=" * 76)
    print("UNSEEN SPEECH -> WHISPER ENCODER -> PROJECTOR -> QWEN3.5 GGUF")
    print("=" * 76)
    print("Audio:", audio_path)
    print("Projector:", projector_path)
    print("GGUF:", gguf_path)
    print("Torch:", torch.__version__)
    print("CUDA available to Torch:", torch.cuda.is_available())
    print("llama-cpp-python:", LLAMA_CPP_PY_VERSION)

    total_t0 = time.perf_counter()

    # 1) New audio -> Whisper Encoder feature.
    feature, duration_sec, whisper_sec = extract_whisper_feature(
        audio_path=audio_path,
        model_name_or_path=args.whisper_model,
        device=args.whisper_device,
        compute_type=args.whisper_compute_type,
    )

    # 2) Whisper feature -> trained projector.
    projected, projector_sec = run_projector(
        feature=feature,
        projector_path=projector_path,
        device=args.projector_device,
    )

    # 3) Projected speech embeddings -> Qwen GGUF -> transcript.
    result = gguf_generate_from_embeddings(
        embeddings=projected,
        gguf_path=gguf_path,
        max_new_tokens=args.max_new_tokens,
        n_ctx=args.n_ctx,
        n_gpu_layers=args.n_gpu_layers,
        verbose=args.llama_verbose,
        llm_answer=args.llm_answer,
        system_prompt=args.system_prompt,
        answer_max_tokens=args.answer_max_tokens,
    )

    total_sec = time.perf_counter() - total_t0

    print("\n[4/4] RESULT")
    print("=" * 76)
    print("Audio duration:")
    print(f"{duration_sec:.3f} sec")

    print("\nWhisper feature:")
    print(tuple(feature.shape))

    print("\nProjected speech embeddings:")
    print(tuple(projected.shape))

    print("\nTranscript:")
    print(result["text"])

    print("\nTranscript generated tokens:")
    print(len(result["generated_ids"]))

    if args.llm_answer:
        print("\nLLM answer:")
        print(result["llm_answer"])

        if result["llm_usage"]:
            print("\nLLM tokens:")
            print(
                "prompt_tokens     :",
                result["llm_usage"].get("prompt_tokens"),
            )
            print(
                "completion_tokens :",
                result["llm_usage"].get("completion_tokens"),
            )
            print(
                "total_tokens      :",
                result["llm_usage"].get("total_tokens"),
            )

    warm_transcript_sec = (
        whisper_sec
        + projector_sec
        + result["speech_prefill_sec"]
        + result["text_decode_sec"]
    )

    warm_full_sec = (
        warm_transcript_sec
        + result["llm_answer_sec"]
    )

    print("\nTiming:")
    print(f"Whisper Encoder + feature : {whisper_sec*1000:.1f} ms")
    print(f"Projector                 : {projector_sec*1000:.1f} ms")
    print(f"GGUF model load           : {result['gguf_load_sec']:.3f} sec")
    print(f"GGUF speech prefill       : {result['speech_prefill_sec']*1000:.1f} ms")
    print(f"GGUF transcript decode    : {result['text_decode_sec']*1000:.1f} ms")

    if args.llm_answer:
        print(
            f"Qwen text LLM             : "
            f"{result['llm_answer_sec']*1000:.1f} ms"
        )

    print(
        f"Warm transcript total     : "
        f"{warm_transcript_sec*1000:.1f} ms"
    )

    if args.llm_answer:
        print(
            f"Warm full pipeline total  : "
            f"{warm_full_sec*1000:.1f} ms"
        )

    print(f"One-shot total            : {total_sec:.3f} sec")
    print("=" * 76)

    print(
        "\nNOTE: For a fair comparison with Whisper FULL ASR -> Text -> Qwen, "
        "compare 'Warm full pipeline total'. Model loading is excluded."
    )


if __name__ == "__main__":
    main()


