#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
GGUF-only WTL + RAG test + debug transcript view.

Pipeline:
    audio
      -> faster-whisper Encoder
      -> trained Projector
      -> custom embedding input [speech_tokens, 2048]
      -> Qwen GGUF Transformer via llama_decode()
      -> final hidden/embedding for every speech token
      -> mean pooling
      -> cosine similarity
      -> document DB

Document DB:
    chunk text
      -> Qwen GGUF create_embedding()
      -> token embeddings
      -> mean pooling
      -> L2 normalize
      -> qwen_chunk_embeddings.pt

This version does NOT use HuggingFace Qwen.
It uses the existing Qwen GGUF and llama-cpp-python low-level batch API
to feed the projector output directly as input embeddings.

Transcript view:
    Enabled by default.
    Runs one extra debug pass: projected speech -> Qwen -> greedy text,
    so you can SEE what Qwen understood from the Whisper/Projector path.
    After printing the text, the KV cache is cleared and the original
    RAG pipeline is run again unchanged.

    Use --no_transcript when you want pure retrieval latency benchmarking.
"""

import argparse
import gc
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

from llama_cpp import Llama
import llama_cpp.llama_cpp as llama_cpp


# ============================================================
# 自訂路徑：直接修改這裡
# ============================================================

DEFAULT_WHISPER = "./Whisper_Models/faster-whisper-medium"

DEFAULT_PROJECTOR = "./WTL_model/projector_best.safetensors"

DEFAULT_QWEN_GGUF = (
    "/home/nvidia/Unlimited-OCR/models/"
    "Qwen3.5-2B-Q5_K_M.gguf"
)

DEFAULT_CHUNK_DB = "./RAG/qwen_chunk_embeddings.pt"

DEFAULT_AUDIO = (
    "/home/nvidia/Downloads/Dataset_Maker_0702/"
    "Dataset_Maker/dataset/audio/record_wake_EN/"
    "0200_remain_battery/0200_remain_battery11_record.wav"
)


# ============================================================
# Model / benchmark settings
# ============================================================

WHISPER_DIM = 1024
QWEN_DIM = 2048

POOL_STRIDE = 4

MAX_MEL_FRAMES = 3000
MAX_ENCODER_FRAMES = 1500

QWEN_N_CTX = 2048
QWEN_N_BATCH = 512
QWEN_N_GPU_LAYERS = -1

TOP_K = 3

# Projected speech tokens can be fed directly to Qwen.
# Keep this <= QWEN_N_CTX.
MAX_SPEECH_TOKENS = 512


# ============================================================
# Projector
# ============================================================

class SpeechProjector(nn.Module):
    """
    Must be identical to the projector used during training.
    """

    def __init__(
        self,
        whisper_dim=WHISPER_DIM,
        qwen_dim=QWEN_DIM,
        pool_stride=POOL_STRIDE,
    ):
        super().__init__()

        self.pool_stride = pool_stride

        self.norm = nn.LayerNorm(
            whisper_dim
        )

        self.projector = nn.Sequential(
            nn.Linear(
                whisper_dim,
                qwen_dim,
            ),

            nn.GELU(),

            nn.Linear(
                qwen_dim,
                qwen_dim,
            ),
        )

    def forward(self, x):

        # [B,T,1024]
        # ->
        # [B,1024,T]
        x = x.transpose(
            1,
            2
        )

        x = F.avg_pool1d(
            x,
            kernel_size=self.pool_stride,
            stride=self.pool_stride,
        )

        # [B,1024,T2]
        # ->
        # [B,T2,1024]
        x = x.transpose(
            1,
            2
        )

        x = self.norm(x)

        return self.projector(x)


# ============================================================
# Whisper Encoder
# ============================================================

def extract_whisper_feature(
    audio_path,
    model_path,
    device="cuda",
    compute_type="float16",
):

    print(
        "\n[1/4] Loading faster-whisper:",
        model_path,
        flush=True,
    )

    model = WhisperModel(
        model_path,
        device=device,
        compute_type=compute_type,
    )

    print(
        "[1/4] Decoding audio:",
        audio_path,
        flush=True,
    )

    audio = decode_audio(
        str(audio_path),
        sampling_rate=16000,
    )

    duration_sec = (
        len(audio) / 16000.0
    )

    if duration_sec > 30.0:

        print(
            f"[WARN] Audio is {duration_sec:.2f}s; "
            "using first ~30s.",
            flush=True,
        )

    t0 = time.perf_counter()

    mel = model.feature_extractor(
        audio
    )

    if torch.is_tensor(mel):

        mel = (
            mel.detach()
            .cpu()
            .numpy()
        )

    else:

        mel = np.asarray(
            mel
        )

    mel = mel.astype(
        np.float32,
        copy=False,
    )

    if (
        mel.ndim != 2
        or mel.shape[0] != 80
    ):

        raise RuntimeError(
            f"Unexpected mel shape: "
            f"{mel.shape}"
        )

    original_frames = int(
        mel.shape[-1]
    )

    used_mel_frames = min(
        original_frames,
        MAX_MEL_FRAMES,
    )

    if (
        mel.shape[-1]
        < MAX_MEL_FRAMES
    ):

        pad = np.zeros(
            (
                80,
                MAX_MEL_FRAMES
                - mel.shape[-1],
            ),
            dtype=np.float32,
        )

        mel = np.concatenate(
            [
                mel,
                pad,
            ],
            axis=1,
        )

    else:

        mel = mel[
            :,
            :MAX_MEL_FRAMES
        ]

    mel = np.ascontiguousarray(
        mel[None, :, :],
        dtype=np.float32,
    )

    encoder_output = model.model.encode(
        StorageView.from_array(mel),
        to_cpu=True,
    )

    encoder_output = np.asarray(
        encoder_output
    )

    if encoder_output.ndim != 3:

        raise RuntimeError(
            "Unexpected encoder shape: "
            f"{encoder_output.shape}"
        )

    valid_frames = min(
        (used_mel_frames + 1) // 2,
        int(
            encoder_output.shape[1]
        ),
        MAX_ENCODER_FRAMES,
    )

    feature_np = np.ascontiguousarray(
        encoder_output[
            0,
            :valid_frames,
            :
        ],
        dtype=np.float32,
    )

    if (
        feature_np.shape[1]
        != WHISPER_DIM
    ):

        raise RuntimeError(
            f"Expected Whisper hidden="
            f"{WHISPER_DIM}, got "
            f"{feature_np.shape}"
        )

    elapsed = (
        time.perf_counter()
        - t0
    )

    print(
        f"[1/4] Whisper feature: "
        f"{feature_np.shape}, "
        f"{elapsed * 1000:.1f} ms",
        flush=True,
    )

    del model
    gc.collect()

    return (
        torch.from_numpy(
            feature_np
        ),
        duration_sec,
        elapsed,
    )


# ============================================================
# Projector
# ============================================================

@torch.inference_mode()
def run_projector(
    feature,
    projector_path,
    device="cuda",
):

    print(
        "\n[2/4] Loading projector:",
        projector_path,
        flush=True,
    )

    projector_path = Path(
        projector_path
    )

    if not projector_path.exists():

        raise FileNotFoundError(
            projector_path
        )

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

    dev = torch.device(
        device
    )

    projector.to(dev)

    x = feature.unsqueeze(
        0
    ).to(
        dev,
        dtype=torch.float32,
    )

    if dev.type == "cuda":
        torch.cuda.synchronize()

    t0 = time.perf_counter()

    projected = projector(
        x
    )

    if dev.type == "cuda":
        torch.cuda.synchronize()

    elapsed = (
        time.perf_counter()
        - t0
    )

    projected = (
        projected[0]
        .float()
        .cpu()
        .contiguous()
    )

    if (
        projected.ndim != 2
        or projected.shape[1]
        != QWEN_DIM
    ):

        raise RuntimeError(
            "Unexpected projected shape: "
            f"{tuple(projected.shape)}"
        )

    print(
        f"[2/4] Projected speech: "
        f"{tuple(projected.shape)}, "
        f"{elapsed * 1000:.1f} ms",
        flush=True,
    )

    return (
        projected,
        elapsed,
    )


# ============================================================
# GGUF Qwen
# ============================================================

def load_qwen_gguf(
    model_path
):

    print(
        "\n[3/4] Loading Qwen GGUF:",
        model_path,
        flush=True,
    )

    model_path = Path(
        model_path
    )

    if not model_path.exists():

        raise FileNotFoundError(
            model_path
        )

    t0 = time.perf_counter()

    llm = Llama(
        model_path=str(
            model_path
        ),

        n_ctx=QWEN_N_CTX,

        n_batch=QWEN_N_BATCH,

        n_gpu_layers=QWEN_N_GPU_LAYERS,

        embedding=True,

        verbose=False,
    )

    elapsed = (
        time.perf_counter()
        - t0
    )

    # llama-cpp-python high-level helper
    # returns the model embedding dimension.
    try:

        n_embd = int(
            llm.n_embd()
        )

    except Exception:

        n_embd = QWEN_DIM

    print(
        f"[3/4] GGUF loaded in "
        f"{elapsed:.2f}s",
        flush=True,
    )

    print(
        f"[3/4] GGUF n_embd={n_embd}",
        flush=True,
    )

    if n_embd != QWEN_DIM:

        raise RuntimeError(
            f"GGUF n_embd={n_embd}, "
            f"but projector outputs {QWEN_DIM}."
        )

    return (
        llm,
        elapsed,
    )


# ============================================================
# Core:
# Projector embeddings -> Qwen Transformer
# ============================================================

def qwen_forward_projected_embeddings(
    llm,
    projected,
):

    """
    Feed [S,2048] directly into the Qwen GGUF Transformer.

    This does NOT convert the speech to text.

    llama.cpp's low-level batch API supports input embeddings:
        batch.embd

    We mark every speech position as an output and retrieve the
    final Transformer output for every position with:
        llama_get_embeddings_ith()

    Then we mean-pool those contextualized outputs.
    """

    x = (
        projected
        .detach()
        .cpu()
        .float()
        .numpy()
    )

    if x.ndim != 2:

        raise RuntimeError(
            f"Expected [S,D], got {x.shape}"
        )

    if x.shape[1] != QWEN_DIM:

        raise RuntimeError(
            f"Expected embedding dim "
            f"{QWEN_DIM}, got "
            f"{x.shape[1]}"
        )

    # Limit sequence length.
    x = x[
        :MAX_SPEECH_TOKENS
    ]

    n_tokens = int(
        x.shape[0]
    )

    if n_tokens <= 0:

        raise RuntimeError(
            "No projected speech tokens."
        )

    if n_tokens > QWEN_N_CTX:

        raise RuntimeError(
            f"Speech tokens={n_tokens} "
            f"> Qwen context={QWEN_N_CTX}"
        )

    # IMPORTANT:
    # llm._ctx.ctx is the underlying llama_context pointer.
    ctx = llm._ctx.ctx

    # Clear previous KV/memory state.
    llama_cpp.llama_memory_clear(
        llama_cpp.llama_get_memory(ctx),
        True,
    )

    # Allocate a batch whose embd field stores:
    # [n_tokens, QWEN_DIM] float32.
    batch = llama_cpp.llama_batch_init(
        n_tokens,
        QWEN_DIM,
        1,
    )

    if not batch.embd:

        llama_cpp.llama_batch_free(
            batch
        )

        raise RuntimeError(
            "llama_batch_init did not allocate "
            "embedding input buffer."
        )

    # Convert ctypes pointer to writable numpy view.
    embd_array = np.ctypeslib.as_array(
        batch.embd,
        shape=(
            n_tokens * QWEN_DIM,
        ),
    )

    embd_array[:] = (
        x.reshape(-1)
    )

    # Fill batch metadata.
    #
    # For embedding input:
    # token pointer is unused.
    #
    # Every speech vector is position i
    # in sequence 0.
    for i in range(n_tokens):

        batch.pos[i] = i

        batch.n_seq_id[i] = 1

        batch.seq_id[i][0] = 0

        # Request an output embedding for every position.
        batch.logits[i] = 1

    batch.n_tokens = n_tokens

    if torch.cuda.is_available():

        torch.cuda.synchronize()

    t0 = time.perf_counter()

    ret = llama_cpp.llama_decode(
        ctx,
        batch,
    )

    if ret < 0:

        llama_cpp.llama_batch_free(
            batch
        )

        raise RuntimeError(
            f"llama_decode failed: {ret}"
        )

    # llama.cpp may use async backend work.
    llama_cpp.llama_synchronize(
        ctx
    )

    elapsed = (
        time.perf_counter()
        - t0
    )

    # pooling_type NONE is expected for a normal causal Qwen GGUF.
    #
    # Each output is the Transformer output at one speech position.
    hidden = np.empty(
        (
            n_tokens,
            QWEN_DIM,
        ),
        dtype=np.float32,
    )

    for i in range(n_tokens):

        ptr = (
            llama_cpp
            .llama_get_embeddings_ith(
                ctx,
                i,
            )
        )

        if not ptr:

            llama_cpp.llama_batch_free(
                batch
            )

            raise RuntimeError(
                f"Failed to get Qwen "
                f"embedding at token {i}."
            )

        arr = np.ctypeslib.as_array(
            ptr,
            shape=(
                QWEN_DIM,
            ),
        )

        hidden[i] = arr

    llama_cpp.llama_batch_free(
        batch
    )

    # [S,2048]
    hidden_t = torch.from_numpy(
        hidden
    )

    # Semantic pooling AFTER Qwen Transformer.
    semantic = hidden_t.mean(
        dim=0
    )

    semantic = F.normalize(
        semantic,
        p=2,
        dim=0,
    )

    return (
        semantic,
        hidden_t,
        elapsed,
        n_tokens,
    )


# ============================================================
# Load RAG DB
# ============================================================

def load_chunk_db(
    path
):

    path = Path(
        path
    )

    if not path.exists():

        raise FileNotFoundError(
            f"Chunk DB not found:\n{path}"
        )

    db = torch.load(
        str(path),
        map_location="cpu",
        weights_only=False,
    )

    if (
        "embeddings" not in db
        or "documents" not in db
    ):

        raise RuntimeError(
            "DB must contain "
            "'embeddings' and 'documents'."
        )

    embeddings = (
        db["embeddings"]
        .float()
        .cpu()
    )

    documents = db[
        "documents"
    ]

    if embeddings.ndim != 2:

        raise RuntimeError(
            f"DB embeddings should be "
            f"[N,D], got "
            f"{tuple(embeddings.shape)}"
        )

    if (
        embeddings.shape[0]
        != len(documents)
    ):

        raise RuntimeError(
            "Embedding/document count mismatch: "
            f"{embeddings.shape[0]} vs "
            f"{len(documents)}"
        )

    embeddings = F.normalize(
        embeddings,
        p=2,
        dim=-1,
    )

    return (
        embeddings,
        documents,
    )


# ============================================================
# Retrieval
# ============================================================

def get_doc_text(
    doc
):

    return doc.get(
        "text",
        doc.get(
            "content",
            "",
        ),
    )


def retrieve(
    query,
    doc_embeddings,
    documents,
    top_k,
):

    query = query.reshape(
        1,
        -1,
    )

    query = F.normalize(
        query,
        p=2,
        dim=-1,
    )[0]

    if (
        query.shape[0]
        != doc_embeddings.shape[1]
    ):

        raise RuntimeError(
            "Query/document dimension mismatch: "
            f"{query.shape[0]} vs "
            f"{doc_embeddings.shape[1]}"
        )

    scores = torch.matmul(
        doc_embeddings,
        query,
    )

    k = min(
        top_k,
        len(documents),
    )

    values, indices = torch.topk(
        scores,
        k=k,
    )

    results = []

    print()
    print("=" * 78)
    print(
        f"TOP-{k} RETRIEVAL RESULTS"
    )
    print("=" * 78)

    for rank, (
        score,
        idx,
    ) in enumerate(
        zip(
            values.tolist(),
            indices.tolist(),
        ),
        1,
    ):

        doc = documents[
            idx
        ]

        results.append(
            (
                float(score),
                idx,
                doc,
            )
        )

        print()
        print(
            f"[{rank}] "
            f"cosine={score:.6f} "
            f"index={idx}"
        )

        print(
            "text:"
        )

        print(
            get_doc_text(doc)[
                :1200
            ]
        )

    return results


# ============================================================
# DEBUG ONLY: Projected speech -> Qwen -> visible transcript
# ============================================================

def debug_decode_projected_speech_to_text(
    llm,
    projected,
    max_new_tokens=96,
):
    """
    Greedily decode what Qwen understands from the projected speech.

    IMPORTANT:
    - This is only a DEBUG / visualization pass.
    - No Whisper Decoder is used.
    - No text version of the question is supplied to Qwen.
    - The input is exactly the Projector output [speech_tokens, QWEN_DIM].
    - The function clears the KV cache before decoding.
    - The normal RAG path later calls qwen_forward_projected_embeddings(),
      which clears/rebuilds the speech KV again, so retrieval is unchanged.
    """

    x = (
        projected
        .detach()
        .cpu()
        .float()
        .numpy()
    )

    if x.ndim != 2:
        raise RuntimeError(
            f"Expected projected speech [S,D], got {x.shape}"
        )

    if x.shape[1] != QWEN_DIM:
        raise RuntimeError(
            f"Projected dim={x.shape[1]}, expected QWEN_DIM={QWEN_DIM}"
        )

    x = x[:MAX_SPEECH_TOKENS]
    n_speech = int(x.shape[0])

    if n_speech <= 0:
        raise RuntimeError("No projected speech tokens to decode")

    if n_speech + max_new_tokens + 8 > QWEN_N_CTX:
        raise RuntimeError(
            f"Context too small: speech={n_speech}, "
            f"max_new_tokens={max_new_tokens}, n_ctx={QWEN_N_CTX}"
        )

    ctx = llm._ctx.ctx

    # Start a clean debug sequence.
    llama_cpp.llama_memory_clear(
        llama_cpp.llama_get_memory(ctx),
        True,
    )

    # Feed Projector output directly as Qwen input embeddings.
    speech_batch = llama_cpp.llama_batch_init(
        n_speech,
        QWEN_DIM,
        1,
    )

    token_batch = None
    sampler = None
    generated = []

    try:
        if not speech_batch.embd:
            raise RuntimeError(
                "llama_batch_init did not allocate embedding input buffer"
            )

        embd_array = np.ctypeslib.as_array(
            speech_batch.embd,
            shape=(n_speech * QWEN_DIM,),
        )
        embd_array[:] = x.reshape(-1)

        for i in range(n_speech):
            speech_batch.pos[i] = i
            speech_batch.n_seq_id[i] = 1
            speech_batch.seq_id[i][0] = 0
            # Only the final speech position needs logits to start generation.
            speech_batch.logits[i] = 1 if i == n_speech - 1 else 0

        speech_batch.n_tokens = n_speech

        if torch.cuda.is_available():
            torch.cuda.synchronize()

        t0 = time.perf_counter()

        rc = llama_cpp.llama_decode(
            ctx,
            speech_batch,
        )

        if rc != 0:
            raise RuntimeError(
                f"llama_decode(debug speech) failed: rc={rc}"
            )

        llama_cpp.llama_synchronize(ctx)
        prefill_sec = time.perf_counter() - t0

        vocab = llama_cpp.llama_model_get_vocab(llm.model)
        params = llama_cpp.llama_sampler_chain_default_params()
        sampler = llama_cpp.llama_sampler_chain_init(params)
        llama_cpp.llama_sampler_chain_add(
            sampler,
            llama_cpp.llama_sampler_init_greedy(),
        )

        token_id = int(
            llama_cpp.llama_sampler_sample(
                sampler,
                ctx,
                -1,
            )
        )

        token_batch = llama_cpp.llama_batch_init(
            1,
            0,
            1,
        )

        t0 = time.perf_counter()

        for step in range(max_new_tokens):
            if llama_cpp.llama_vocab_is_eog(
                vocab,
                token_id,
            ):
                break

            generated.append(token_id)

            token_batch.n_tokens = 1
            token_batch.token[0] = int(token_id)
            token_batch.pos[0] = int(n_speech + len(generated) - 1)
            token_batch.n_seq_id[0] = 1
            token_batch.seq_id[0][0] = 0
            token_batch.logits[0] = 1

            rc = llama_cpp.llama_decode(
                ctx,
                token_batch,
            )

            if rc != 0:
                raise RuntimeError(
                    f"llama_decode(debug token) failed at step={step}: rc={rc}"
                )

            token_id = int(
                llama_cpp.llama_sampler_sample(
                    sampler,
                    ctx,
                    -1,
                )
            )

        llama_cpp.llama_synchronize(ctx)
        decode_sec = time.perf_counter() - t0

    finally:
        llama_cpp.llama_batch_free(speech_batch)
        if token_batch is not None:
            llama_cpp.llama_batch_free(token_batch)
        if sampler is not None:
            llama_cpp.llama_sampler_free(sampler)

    transcript = (
        llm.detokenize(
            generated,
            special=False,
        )
        .decode(
            "utf-8",
            errors="replace",
        )
        .strip()
    )

    print()
    print("=" * 78)
    print("DEBUG: QWEN UNDERSTOOD SPEECH AS TEXT")
    print("=" * 78)
    print(transcript if transcript else "[EMPTY OUTPUT]")
    print("=" * 78)
    print(
        f"Debug speech prefill : {prefill_sec * 1000:.1f} ms"
    )
    print(
        f"Debug text decode    : {decode_sec * 1000:.1f} ms"
    )
    print(
        f"Generated tokens     : {len(generated)}"
    )
    print(
        "NOTE: this debug transcript is NOT used by RAG. "
        "The normal no-transcript retrieval path is rebuilt afterwards."
    )

    return {
        "transcript": transcript,
        "prefill_sec": prefill_sec,
        "decode_sec": decode_sec,
        "generated_ids": generated,
    }


# ============================================================
# Final GGUF answer: reuse speech KV cache, no transcript
# ============================================================

def decode_text_tokens(llm, ids, start_pos, want_logits_on_last=False):
    """
    Append text tokens to the existing KV cache in chunks.

    llama.cpp requires every llama_decode() call to contain no more than
    n_batch tokens. This model is configured with QWEN_N_BATCH=512, while
    the retrieved RAG context can easily be > 512 tokens.
    """
    if not ids:
        return 0.0

    ctx = llm._ctx.ctx
    total = len(ids)
    offset = 0

    t0 = time.perf_counter()

    while offset < total:
        end = min(offset + QWEN_N_BATCH, total)
        chunk = ids[offset:end]

        batch = llama_cpp.llama_batch_init(
            len(chunk),
            0,
            1,
        )
        batch.n_tokens = len(chunk)

        is_last_chunk = (end == total)

        for i, tid in enumerate(chunk):
            global_i = offset + i

            batch.token[i] = int(tid)
            batch.pos[i] = int(start_pos + global_i)
            batch.n_seq_id[i] = 1
            batch.seq_id[i][0] = 0

            # We only need sampling logits at the very last prompt token.
            # embedding=True may make llama.cpp request additional outputs;
            # that warning is harmless for this experiment.
            batch.logits[i] = (
                1
                if (
                    want_logits_on_last
                    and is_last_chunk
                    and i == len(chunk) - 1
                )
                else 0
            )

        rc = llama_cpp.llama_decode(
            ctx,
            batch,
        )

        llama_cpp.llama_batch_free(
            batch
        )

        if rc != 0:
            raise RuntimeError(
                f"llama_decode(text) failed: "
                f"rc={rc}, chunk={offset}:{end}"
            )

        offset = end

    llama_cpp.llama_synchronize(ctx)

    return time.perf_counter() - t0


def build_rag_suffix(llm, results, start_pos, max_new_tokens):
    head = (
        "\n<|im_start|>user\n"
        "請根據以下參考文件回答前面的使用者語音問題。"
        "只能根據參考文件與前面的語音內容作答；"
        "若文件不足，請明確說明，不要捏造。\n\n參考文件：\n"
    )
    tail = "\n<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
    safety = 16
    budget = QWEN_N_CTX - start_pos - max_new_tokens - safety
    if budget <= 32:
        raise RuntimeError("Not enough context for RAG answer")
    head_ids = llm.tokenize(head.encode('utf-8'), add_bos=False, special=True)
    tail_ids = llm.tokenize(tail.encode('utf-8'), add_bos=False, special=True)
    remaining = budget - len(head_ids) - len(tail_ids)
    if remaining <= 0:
        raise RuntimeError("Instruction exceeds remaining context")
    parts=[]
    for rank,(score,idx,doc) in enumerate(results,1):
        block=f"\n[Document {rank} | cosine={score:.4f}]\n{get_doc_text(doc)}\n"
        ids=llm.tokenize(block.encode('utf-8'), add_bos=False, special=True)
        if len(ids) <= remaining:
            parts.append(block); remaining -= len(ids); continue
        if remaining > 24:
            clipped=ids[:remaining]
            parts.append(llm.detokenize(clipped, special=False).decode('utf-8', errors='ignore'))
        break
    suffix = head + ''.join(parts) + tail
    suffix_ids = llm.tokenize(suffix.encode('utf-8'), add_bos=False, special=True)
    return suffix, suffix_ids


def generate_answer_reuse_speech_kv(llm, results, speech_token_count, max_new_tokens=192):
    """Continue from speech already present in Qwen KV cache. No transcript."""
    ctx = llm._ctx.ctx
    suffix_text, suffix_ids = build_rag_suffix(llm, results, speech_token_count, max_new_tokens)
    print('\n' + '='*78)
    print('RAG ANSWER (REUSE SPEECH KV, NO TRANSCRIPT)')
    print('='*78)
    print('Speech tokens already in KV :', speech_token_count)
    print('Appended RAG text tokens    :', len(suffix_ids))
    print('RAG prefill batch size      :', QWEN_N_BATCH)
    print(
        'RAG prefill chunks          :',
        (len(suffix_ids) + QWEN_N_BATCH - 1) // QWEN_N_BATCH,
    )
    prefill_sec = decode_text_tokens(llm, suffix_ids, speech_token_count, True)

    vocab = llama_cpp.llama_model_get_vocab(llm.model)
    params = llama_cpp.llama_sampler_chain_default_params()
    sampler = llama_cpp.llama_sampler_chain_init(params)
    llama_cpp.llama_sampler_chain_add(sampler, llama_cpp.llama_sampler_init_greedy())
    generated=[]
    token_batch=None
    try:
        token_id = int(llama_cpp.llama_sampler_sample(sampler, ctx, -1))
        token_batch = llama_cpp.llama_batch_init(1, 0, 1)
        next_pos = speech_token_count + len(suffix_ids)
        t0=time.perf_counter()
        for step in range(max_new_tokens):
            if llama_cpp.llama_vocab_is_eog(vocab, token_id):
                break
            generated.append(token_id)
            token_batch.n_tokens=1
            token_batch.token[0]=int(token_id)
            token_batch.pos[0]=int(next_pos + len(generated)-1)
            token_batch.n_seq_id[0]=1
            token_batch.seq_id[0][0]=0
            token_batch.logits[0]=1
            rc=llama_cpp.llama_decode(ctx, token_batch)
            if rc != 0:
                raise RuntimeError(f"llama_decode(token) failed at step={step}: rc={rc}")
            token_id=int(llama_cpp.llama_sampler_sample(sampler, ctx, -1))
        llama_cpp.llama_synchronize(ctx)
        decode_sec=time.perf_counter()-t0
    finally:
        if token_batch is not None:
            llama_cpp.llama_batch_free(token_batch)
        llama_cpp.llama_sampler_free(sampler)

    answer=llm.detokenize(generated, special=False).decode('utf-8', errors='replace').strip()
    print('\n'+answer)
    print('='*78)
    print(f'RAG text prefill : {prefill_sec*1000:.1f} ms')
    print(f'Answer decode    : {decode_sec*1000:.1f} ms')
    print('Generated tokens :', len(generated))
    return {
        'answer': answer,
        'rag_prefill_sec': prefill_sec,
        'answer_decode_sec': decode_sec,
        'generated_ids': generated,
        'suffix_text': suffix_text,
    }


# ============================================================
# Main
# ============================================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--audio",
        default=DEFAULT_AUDIO,
    )

    parser.add_argument(
        "--whisper",
        default=DEFAULT_WHISPER,
    )

    parser.add_argument(
        "--projector",
        default=DEFAULT_PROJECTOR,
    )

    parser.add_argument(
        "--gguf",
        default=DEFAULT_QWEN_GGUF,
    )

    parser.add_argument(
        "--chunk_db",
        default=DEFAULT_CHUNK_DB,
    )

    parser.add_argument(
        "--top_k",
        type=int,
        default=TOP_K,
    )

    parser.add_argument(
        "--show_transcript",
        dest="show_transcript",
        action="store_true",
        default=True,
        help=(
            "Decode Projector speech embeddings with Qwen and print "
            "the text Qwen understood. Enabled by default. "
            "This extra pass is not used for RAG."
        ),
    )

    parser.add_argument(
        "--no_transcript",
        dest="show_transcript",
        action="store_false",
        help=(
            "Disable the debug text view to benchmark the normal "
            "no-transcript RAG path."
        ),
    )

    parser.add_argument(
        "--max_transcript_tokens",
        type=int,
        default=96,
        help="Maximum tokens for the debug transcript output.",
    )

    parser.add_argument(
        "--answer",
        action="store_true",
        help=(
            "Reuse the existing speech KV cache after retrieval and "
            "answer directly from speech + Top-K documents. No transcript."
        ),
    )

    parser.add_argument(
        "--max_answer_tokens",
        type=int,
        default=192,
        help="Maximum tokens for the final answer.",
    )

    args = parser.parse_args()

    audio_path = Path(
        args.audio
    )

    projector_path = Path(
        args.projector
    )

    if not audio_path.exists():

        raise FileNotFoundError(
            audio_path
        )

    if not projector_path.exists():

        raise FileNotFoundError(
            projector_path
        )

    print("=" * 78)
    print(
        "GGUF WTL: "
        "WHISPER -> PROJECTOR -> "
        "QWEN TRANSFORMER -> RAG"
    )
    print("=" * 78)

    print(
        "Audio    :",
        audio_path,
    )

    print(
        "Whisper  :",
        args.whisper,
    )

    print(
        "Projector:",
        projector_path,
    )

    print(
        "Qwen GGUF:",
        args.gguf,
    )

    print(
        "Chunk DB :",
        args.chunk_db,
    )

    print(
        "Top-K    :",
        args.top_k,
    )

    # --------------------------------------------------------
    # DB
    # --------------------------------------------------------

    print(
        "\n[0/4] Loading RAG database..."
    )

    doc_embeddings, documents = (
        load_chunk_db(
            args.chunk_db
        )
    )

    print(
        "Documents:",
        len(documents),
    )

    print(
        "DB shape :",
        tuple(
            doc_embeddings.shape
        ),
    )

    # --------------------------------------------------------
    # Whisper
    # --------------------------------------------------------

    feature, duration_sec, whisper_sec = (
        extract_whisper_feature(
            audio_path=audio_path,
            model_path=args.whisper,
        )
    )

    # --------------------------------------------------------
    # Projector
    # --------------------------------------------------------

    projected, projector_sec = (
        run_projector(
            feature=feature,
            projector_path=projector_path,
        )
    )

    # --------------------------------------------------------
    # GGUF
    # --------------------------------------------------------

    llm, qwen_load_sec = (
        load_qwen_gguf(
            args.gguf
        )
    )

    # --------------------------------------------------------
    # Optional DEBUG transcript view
    # --------------------------------------------------------

    transcript_debug = None

    if args.show_transcript:
        transcript_debug = debug_decode_projected_speech_to_text(
            llm=llm,
            projected=projected,
            max_new_tokens=args.max_transcript_tokens,
        )

    # --------------------------------------------------------
    # Qwen Transformer
    # --------------------------------------------------------

    print(
        "\n[4/4] Feeding Projector output "
        "directly into Qwen Transformer...",
        flush=True,
    )

    semantic_query, qwen_hidden, qwen_sec, speech_token_count = (
        qwen_forward_projected_embeddings(
            llm,
            projected,
        )
    )

    print(
        f"Qwen contextual hidden: "
        f"{tuple(qwen_hidden.shape)}",
        flush=True,
    )

    print(
        f"Semantic query: "
        f"{tuple(semantic_query.shape)}",
        flush=True,
    )

    # --------------------------------------------------------
    # Retrieval
    # --------------------------------------------------------

    results = retrieve(
        query=semantic_query,
        doc_embeddings=doc_embeddings,
        documents=documents,
        top_k=args.top_k,
    )

    # --------------------------------------------------------
    # Optional final answer
    # --------------------------------------------------------

    answer_result = None

    if args.answer:
        answer_result = generate_answer_reuse_speech_kv(
            llm=llm,
            results=results,
            speech_token_count=speech_token_count,
            max_new_tokens=args.max_answer_tokens,
        )

    # --------------------------------------------------------
    # Timing
    # --------------------------------------------------------

    print()
    print("=" * 78)
    print("RESULT")
    print("=" * 78)

    print(
        f"Audio duration              : "
        f"{duration_sec:.3f} sec"
    )

    print(
        f"Whisper feature             : "
        f"{tuple(feature.shape)}"
    )

    print(
        f"Projected speech            : "
        f"{tuple(projected.shape)}"
    )

    print(
        f"Qwen contextual hidden      : "
        f"{tuple(qwen_hidden.shape)}"
    )

    print(
        f"Semantic query              : "
        f"{tuple(semantic_query.shape)}"
    )

    print(
        f"Document DB                 : "
        f"{tuple(doc_embeddings.shape)}"
    )

    print()
    print(
        f"Whisper Encoder             : "
        f"{whisper_sec * 1000:.1f} ms"
    )

    print(
        f"Projector                   : "
        f"{projector_sec * 1000:.1f} ms"
    )

    print(
        f"Qwen Transformer            : "
        f"{qwen_sec * 1000:.1f} ms"
    )

    print(
        f"Qwen GGUF load              : "
        f"{qwen_load_sec:.3f} sec"
    )

    if transcript_debug is not None:
        print(
            f"Debug transcript prefill    : "
            f"{transcript_debug['prefill_sec'] * 1000:.1f} ms "
            "(debug only)"
        )
        print(
            f"Debug transcript decode     : "
            f"{transcript_debug['decode_sec'] * 1000:.1f} ms "
            "(debug only)"
        )

    if answer_result is not None:
        print(
            f"RAG document prefill        : "
            f"{answer_result['rag_prefill_sec'] * 1000:.1f} ms"
        )
        print(
            f"Final answer decode         : "
            f"{answer_result['answer_decode_sec'] * 1000:.1f} ms"
        )

    print()
    print(
        "IMPORTANT:"
    )

    print(
        "Retrieval query is produced "
        "after Qwen Transformer."
    )

    print(
        "No Whisper transcript is used "
        "for retrieval."
    )

    print(
        "The Projector output is fed "
        "directly as Qwen input embeddings."
    )

    print("=" * 78)


if __name__ == "__main__":
    main()
