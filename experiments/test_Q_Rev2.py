#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
GGUF-only WTL + RAG test.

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

TOP_K = 5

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
# Optional: final GGUF answer
# ============================================================

def generate_answer(
    llm,
    question,
    results,
    max_tokens=256,
):

    context_parts = []

    for rank, (
        score,
        idx,
        doc,
    ) in enumerate(
        results,
        1,
    ):

        context_parts.append(
            f"[Document {rank} | "
            f"cosine={score:.4f}]\n"
            f"{get_doc_text(doc)}"
        )

    context = (
        "\n\n".join(
            context_parts
        )
    )

    prompt = (
        "請根據以下參考文件回答問題。"
        "如果文件沒有足夠資訊，請明確說明，"
        "不要捏造資訊。\n\n"
        "參考文件：\n"
        f"{context}\n\n"
        "使用者問題：\n"
        f"{question}\n\n"
        "請直接回答："
    )

    t0 = time.perf_counter()

    result = (
        llm.create_chat_completion(
            messages=[
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
            max_tokens=max_tokens,
            temperature=0.0,
        )
    )

    elapsed = (
        time.perf_counter()
        - t0
    )

    answer = (
        result["choices"][0]
        ["message"]
        ["content"]
    )

    print()
    print("=" * 78)
    print("QWEN RAG ANSWER")
    print("=" * 78)
    print(answer)
    print("=" * 78)
    print(
        f"Answer time: "
        f"{elapsed * 1000:.1f} ms"
    )

    return answer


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
        "--answer",
        action="store_true",
        help=(
            "Use the same GGUF to generate "
            "a final answer from retrieved docs."
        ),
    )

    parser.add_argument(
        "--question",
        default="",
        help=(
            "Optional question for final GGUF "
            "answer generation. This is NOT used "
            "for retrieval."
        ),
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
    # Qwen Transformer
    # --------------------------------------------------------

    print(
        "\n[4/4] Feeding Projector output "
        "directly into Qwen Transformer...",
        flush=True,
    )

    semantic_query, qwen_hidden, qwen_sec = (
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

    if args.answer:

        question = args.question.strip()

        if not question:

            raise RuntimeError(
                "--answer 需要 --question"
            )

        generate_answer(
            llm=llm,
            question=question,
            results=results,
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
