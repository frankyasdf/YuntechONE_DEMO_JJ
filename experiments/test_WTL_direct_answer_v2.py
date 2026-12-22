#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v2 of the direct-answer experiment: keep the speech embeddings at the exact
position/context they were trained in (position 0, nothing before them,
no system/user wrapper) and only add an instruction AFTER the speech, right
before generation starts. Tests whether preserving the trained "nothing
precedes the speech" structure helps, compared to v1's full chat-template
wrap (system+user before, assistant after) which failed.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from llama_cpp import Llama, llama_cpp

import test_WTL as wtl


def generate_answer_v2(
    embeddings,
    gguf_path: Path,
    *,
    instruction: str,
    max_new_tokens: int,
    n_ctx: int,
    n_gpu_layers: int,
    verbose: bool,
) -> dict:
    wtl.check_llama_low_level_api()
    n_speech = int(embeddings.shape[0])
    n_batch = 512

    print("\n[3/4] Loading GGUF:", gguf_path, flush=True)
    t_load0 = time.perf_counter()
    llm = Llama(
        model_path=str(gguf_path), n_ctx=n_ctx, n_batch=n_batch,
        n_gpu_layers=n_gpu_layers, logits_all=False, verbose=verbose,
    )
    load_elapsed = time.perf_counter() - t_load0
    print(f"[3/4] GGUF loaded in {load_elapsed:.2f}s", flush=True)

    model_n_embd = int(llama_cpp.llama_model_n_embd(llm.model))
    vocab = llama_cpp.llama_model_get_vocab(llm.model)

    # No BOS, nothing before the speech: identical framing to test_WTL.py's
    # Stage 1, which is the one context we know the Projector was trained for.
    instruction_ids = llm.tokenize(instruction.encode("utf-8"), add_bos=False, special=True)

    if n_speech + len(instruction_ids) + max_new_tokens + 8 > n_ctx:
        raise ValueError("n_ctx too small")

    sampler_params = llama_cpp.llama_sampler_chain_default_params()
    sampler = llama_cpp.llama_sampler_chain_init(sampler_params)
    llama_cpp.llama_sampler_chain_add(sampler, llama_cpp.llama_sampler_init_greedy())

    speech_batch = None
    text_batch = None
    token_batch = None
    generated_ids: list[int] = []

    try:
        t0 = time.perf_counter()
        speech_batch = llama_cpp.llama_batch_init(n_speech, model_n_embd, 1)
        wtl.fill_embedding_batch(speech_batch, embeddings)
        rc = llama_cpp.llama_decode(llm.ctx, speech_batch)
        if rc != 0:
            raise RuntimeError(f"llama_decode(speech) failed: rc={rc}")
        speech_elapsed = time.perf_counter() - t0

        t0 = time.perf_counter()
        text_batch = llama_cpp.llama_batch_init(len(instruction_ids), 0, 1)
        text_batch.n_tokens = len(instruction_ids)
        for i, tid in enumerate(instruction_ids):
            text_batch.token[i] = int(tid)
            text_batch.pos[i] = n_speech + i
            text_batch.n_seq_id[i] = 1
            text_batch.seq_id[i][0] = 0
            text_batch.logits[i] = 1 if i == len(instruction_ids) - 1 else 0
        rc = llama_cpp.llama_decode(llm.ctx, text_batch)
        if rc != 0:
            raise RuntimeError(f"llama_decode(instruction) failed: rc={rc}")
        instruction_elapsed = time.perf_counter() - t0

        next_pos = n_speech + len(instruction_ids)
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
        for b in (speech_batch, text_batch, token_batch):
            if b is not None:
                llama_cpp.llama_batch_free(b)
        if sampler:
            llama_cpp.llama_sampler_free(sampler)

    return {
        "answer": answer_text,
        "generated_ids": generated_ids,
        "gguf_load_sec": load_elapsed,
        "speech_prefill_sec": speech_elapsed,
        "instruction_sec": instruction_elapsed,
        "answer_decode_sec": answer_elapsed,
    }


def parse_args():
    p = argparse.ArgumentParser()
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
        "--instruction",
        default="\nAnswer the request above directly and briefly.\n",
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
        audio_path=audio_path, model_name_or_path=args.whisper_model,
        device=args.whisper_device, compute_type=args.whisper_compute_type,
    )
    projected, projector_sec = wtl.run_projector(
        feature=feature, projector_path=projector_path, device=args.projector_device
    )
    result = generate_answer_v2(
        projected, gguf_path, instruction=args.instruction,
        max_new_tokens=args.max_new_tokens, n_ctx=args.n_ctx,
        n_gpu_layers=args.n_gpu_layers, verbose=args.verbose,
    )
    total_sec = time.perf_counter() - total_t0

    print("\n[4/4] RESULT")
    print("=" * 76)
    print("DIRECT-ANSWER v2 (speech at position 0, instruction only AFTER speech)")
    print("=" * 76)
    print("Audio:", audio_path)
    print("Audio duration:", f"{duration_sec:.3f} sec")
    print("\nAnswer:")
    print(result["answer"])
    print("\nGenerated tokens:", len(result["generated_ids"]))

    warm_total = (
        whisper_sec + projector_sec + result["speech_prefill_sec"]
        + result["instruction_sec"] + result["answer_decode_sec"]
    )
    print("\nTiming:")
    print(f"Whisper Encoder + feature : {whisper_sec*1000:.1f} ms")
    print(f"Projector                 : {projector_sec*1000:.1f} ms")
    print(f"GGUF model load           : {result['gguf_load_sec']:.3f} sec")
    print(f"GGUF speech prefill       : {result['speech_prefill_sec']*1000:.1f} ms")
    print(f"Instruction decode        : {result['instruction_sec']*1000:.1f} ms")
    print(f"Answer generation         : {result['answer_decode_sec']*1000:.1f} ms")
    print(f"Warm single-pass total    : {warm_total*1000:.1f} ms")
    print(f"One-shot total            : {total_sec:.3f} sec")
    print("=" * 76)


if __name__ == "__main__":
    main()
