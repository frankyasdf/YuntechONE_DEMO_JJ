#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Direct-answer variant of test_WTL.py.

Standard test_WTL.py does two SEPARATE calls:
    Stage 1: speech embeddings -> Qwen -> transcript text (greedy)
    Stage 2: transcript text  -> create_chat_completion() -> answer text

Stage 2 re-tokenizes the transcript and rebuilds the KV cache from scratch,
throwing away all the compute already spent on Stage 1's prefill. This script
tests whether skipping the intermediate transcript and generating the answer
directly, in ONE continuous sequence, is faster:

    [system+user text tokens] -> [projected speech embeddings] ->
        [assistant text tokens] -> Qwen keeps generating -> answer (greedy)

No transcript is produced or scored here; this only measures whether the
single continuous-sequence approach is faster than the two-call baseline in
test_WTL.py. Reuses test_WTL.py's feature extraction, projector, and batch
helpers instead of reimplementing the low-level llama.cpp plumbing twice.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from llama_cpp import Llama, llama_cpp

import test_WTL as wtl


def build_prompt_halves(system_prompt: str) -> tuple[str, str]:
    """ChatML halves that sandwich the speech embeddings, matching the
    template local_llm.py uses for this same Qwen3.5 GGUF (empty <think>
    block = fast/non-reasoning mode)."""
    prefix = (
        f"<|im_start|>system\n{system_prompt}<|im_end|>\n"
        f"<|im_start|>user\n"
        f"請回答下列問題：\n"
    )
    suffix = (
        f"<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
    )
    return prefix, suffix


def generate_answer_direct(
    embeddings,
    gguf_path: Path,
    *,
    system_prompt: str,
    max_new_tokens: int,
    n_ctx: int,
    n_gpu_layers: int,
    verbose: bool,
) -> dict:
    wtl.check_llama_low_level_api()

    n_speech = int(embeddings.shape[0])
    prefix_text, suffix_text = build_prompt_halves(system_prompt)
    n_batch = 512

    print("\n[3/4] Loading GGUF:", gguf_path, flush=True)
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
    print(f"[3/4] GGUF loaded in {load_elapsed:.2f}s", flush=True)

    model_n_embd = int(llama_cpp.llama_model_n_embd(llm.model))
    if model_n_embd != wtl.QWEN_DIM:
        raise RuntimeError(
            f"GGUF embedding dimension is {model_n_embd}, expected {wtl.QWEN_DIM}"
        )
    vocab = llama_cpp.llama_model_get_vocab(llm.model)

    prefix_ids = llm.tokenize(prefix_text.encode("utf-8"), add_bos=True, special=True)
    suffix_ids = llm.tokenize(suffix_text.encode("utf-8"), add_bos=False, special=True)

    if len(prefix_ids) + n_speech + len(suffix_ids) + max_new_tokens + 8 > n_ctx:
        raise ValueError("n_ctx too small for prefix + speech + suffix + generation")

    sampler_params = llama_cpp.llama_sampler_chain_default_params()
    sampler = llama_cpp.llama_sampler_chain_init(sampler_params)
    llama_cpp.llama_sampler_chain_add(sampler, llama_cpp.llama_sampler_init_greedy())

    text_batch = None
    speech_batch = None
    token_batch = None
    generated_ids: list[int] = []

    def decode_text_tokens(ids: list[int], start_pos: int, want_logits_on_last: bool):
        nonlocal text_batch
        text_batch = llama_cpp.llama_batch_init(len(ids), 0, 1)
        text_batch.n_tokens = len(ids)
        for i, tid in enumerate(ids):
            text_batch.token[i] = int(tid)
            text_batch.pos[i] = start_pos + i
            text_batch.n_seq_id[i] = 1
            text_batch.seq_id[i][0] = 0
            text_batch.logits[i] = 1 if (want_logits_on_last and i == len(ids) - 1) else 0
        rc = llama_cpp.llama_decode(llm.ctx, text_batch)
        llama_cpp.llama_batch_free(text_batch)
        text_batch = None
        if rc != 0:
            raise RuntimeError(f"llama_decode(text) failed: rc={rc}")

    try:
        t0 = time.perf_counter()
        decode_text_tokens(prefix_ids, 0, want_logits_on_last=False)
        prefix_elapsed = time.perf_counter() - t0

        t0 = time.perf_counter()
        speech_batch = llama_cpp.llama_batch_init(n_speech, model_n_embd, 1)
        wtl.fill_embedding_batch(speech_batch, embeddings)
        for i in range(n_speech):
            speech_batch.pos[i] = len(prefix_ids) + i
        rc = llama_cpp.llama_decode(llm.ctx, speech_batch)
        if rc != 0:
            raise RuntimeError(f"llama_decode(speech) failed: rc={rc}")
        speech_elapsed = time.perf_counter() - t0

        t0 = time.perf_counter()
        decode_text_tokens(
            suffix_ids, len(prefix_ids) + n_speech, want_logits_on_last=True
        )
        suffix_elapsed = time.perf_counter() - t0

        next_pos = len(prefix_ids) + n_speech + len(suffix_ids)

        token_id = int(llama_cpp.llama_sampler_sample(sampler, llm.ctx, -1))
        token_batch = llama_cpp.llama_batch_init(1, 0, 1)

        t0 = time.perf_counter()
        for step in range(max_new_tokens):
            if llama_cpp.llama_vocab_is_eog(vocab, token_id):
                break
            generated_ids.append(token_id)
            wtl.fill_single_token_batch(token_batch, token_id, next_pos + len(generated_ids) - 1)
            rc = llama_cpp.llama_decode(llm.ctx, token_batch)
            if rc != 0:
                raise RuntimeError(f"llama_decode(token) failed at step={step}: rc={rc}")
            token_id = int(llama_cpp.llama_sampler_sample(sampler, llm.ctx, -1))
        answer_elapsed = time.perf_counter() - t0

        answer_text = llm.detokenize(generated_ids, special=False).decode(
            "utf-8", errors="replace"
        ).strip()
    finally:
        if speech_batch is not None:
            llama_cpp.llama_batch_free(speech_batch)
        if token_batch is not None:
            llama_cpp.llama_batch_free(token_batch)
        if sampler:
            llama_cpp.llama_sampler_free(sampler)

    return {
        "answer": answer_text,
        "generated_ids": generated_ids,
        "gguf_load_sec": load_elapsed,
        "prefix_sec": prefix_elapsed,
        "speech_prefill_sec": speech_elapsed,
        "suffix_sec": suffix_elapsed,
        "answer_decode_sec": answer_elapsed,
        "prompt_tokens": len(prefix_ids) + n_speech + len(suffix_ids),
    }


def parse_args():
    p = argparse.ArgumentParser(
        description="Single continuous-sequence speech->answer test (no intermediate transcript)"
    )
    p.add_argument("--audio", required=True)
    p.add_argument("--projector", default=wtl.DEFAULT_PROJECTOR_PATH)
    p.add_argument("--gguf", default=wtl.DEFAULT_GGUF_PATH)
    p.add_argument("--whisper-model", default=wtl.DEFAULT_WHISPER_MODEL)
    p.add_argument("--whisper-device", default="cuda", choices=["cuda", "cpu", "auto"])
    p.add_argument("--whisper-compute-type", default="float16")
    p.add_argument("--projector-device", default="cpu", choices=["cpu", "cuda"])
    p.add_argument("--max-new-tokens", type=int, default=64)
    p.add_argument("--n-ctx", type=int, default=2048)
    p.add_argument("--n-gpu-layers", type=int, default=-1)
    p.add_argument(
        "--system-prompt",
        default="You are a helpful in-car voice assistant. The user's spoken request follows. Answer it directly.",
    )
    p.add_argument("--verbose", action="store_true")
    return p.parse_args()


def main():
    args = parse_args()
    audio_path = Path(args.audio).expanduser().resolve()
    projector_path = Path(args.projector).expanduser().resolve()
    gguf_path = Path(args.gguf).expanduser().resolve()

    total_t0 = time.perf_counter()

    feature, duration_sec, whisper_sec = wtl.extract_whisper_feature(
        audio_path=audio_path,
        model_name_or_path=args.whisper_model,
        device=args.whisper_device,
        compute_type=args.whisper_compute_type,
    )
    projected, projector_sec = wtl.run_projector(
        feature=feature, projector_path=projector_path, device=args.projector_device
    )
    result = generate_answer_direct(
        projected,
        gguf_path,
        system_prompt=args.system_prompt,
        max_new_tokens=args.max_new_tokens,
        n_ctx=args.n_ctx,
        n_gpu_layers=args.n_gpu_layers,
        verbose=args.verbose,
    )

    total_sec = time.perf_counter() - total_t0

    print("\n[4/4] RESULT")
    print("=" * 76)
    print("DIRECT-ANSWER (single continuous sequence, no intermediate transcript)")
    print("=" * 76)
    print("Audio:", audio_path)
    print("Audio duration:", f"{duration_sec:.3f} sec")
    print("\nAnswer:")
    print(result["answer"])
    print("\nGenerated tokens:", len(result["generated_ids"]))
    print("Prompt tokens (prefix+speech+suffix):", result["prompt_tokens"])

    warm_total = (
        whisper_sec
        + projector_sec
        + result["prefix_sec"]
        + result["speech_prefill_sec"]
        + result["suffix_sec"]
        + result["answer_decode_sec"]
    )

    print("\nTiming:")
    print(f"Whisper Encoder + feature : {whisper_sec*1000:.1f} ms")
    print(f"Projector                 : {projector_sec*1000:.1f} ms")
    print(f"GGUF model load           : {result['gguf_load_sec']:.3f} sec")
    print(f"Text prefix decode        : {result['prefix_sec']*1000:.1f} ms")
    print(f"GGUF speech prefill       : {result['speech_prefill_sec']*1000:.1f} ms")
    print(f"Text suffix decode        : {result['suffix_sec']*1000:.1f} ms")
    print(f"Answer generation         : {result['answer_decode_sec']*1000:.1f} ms")
    print(f"Warm single-pass total    : {warm_total*1000:.1f} ms")
    print(f"One-shot total            : {total_sec:.3f} sec")
    print("=" * 76)
    print(
        "\nNOTE: compare 'Warm single-pass total' against test_WTL.py's "
        "'Warm full pipeline total' (Stage1 transcript + Stage2 answer) for "
        "the same audio file."
    )


if __name__ == "__main__":
    main()

