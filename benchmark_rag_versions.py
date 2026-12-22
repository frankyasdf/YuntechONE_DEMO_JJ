#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
benchmark_4_methods_full_answer.py

四種方法完整比較：
===============================================================

1. 純文字
   Text
    -> Qwen GGUF
    -> Answer

2. 原本 Whisper + LLM
   Audio
    -> Whisper ASR
    -> Text
    -> Qwen GGUF
    -> Answer

3. 舊 Rev2
   Audio
    -> Whisper Encoder
    -> Old Projector
    -> Qwen Transformer
    -> semantic vector
    -> RAG retrieval
    -> Qwen GGUF
    -> Answer

4. 現在 RAG Projector
   Audio
    -> Whisper Encoder
    -> New RAG Projector
    -> semantic vector
    -> RAG retrieval
    -> Qwen GGUF
    -> Answer

   為了讓最後 Qwen 知道「使用者問題」，測試會另外跑一次
   Whisper ASR 取得 transcript；RAG query 本身仍然是語音向量。

注意：
---------------------------------------------------------------
- Qwen GGUF 的「回答」階段使用 embedding=False。
- 只有舊 Rev2 的「Qwen Transformer hidden state」階段使用
  embedding=True；兩者不能混用同一個 Llama instance。
- 若 llama.cpp 顯示「embeddings required...」警告，通常是
  llama.cpp 在建立輸出時自動調整輸出 token 標記；真正需要
  hidden state 的 Rev2 階段才依賴這些 embedding outputs。
- 四種方法都會印出「最後 Qwen Answer」。
- 舊 Rev2 / 新版的 RAG 都會使用 Whisper transcript 作為
  最後 Qwen 回答時的「使用者問題」。
- 因此會同時列出：
    A. Core pipeline：主要研究流程時間
    B. End-to-end：包含 Whisper ASR + 主要流程 + 最後 Qwen Answer
- 模型載入時間另外列出，不混進每次 warm inference。
- runs 預設 3 次；第一次 warmup 不計入平均。
- 這支程式的目的，是公平比較速度，不是重新訓練模型。
"""

import argparse
import gc
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio
from ctranslate2 import StorageView
from safetensors.torch import load_file

from llama_cpp import Llama
import llama_cpp.llama_cpp as llama_cpp


# ============================================================
# 路徑：直接修改這裡
# ============================================================

WHISPER_MODEL = "./Whisper_Models/faster-whisper-medium"

OLD_PROJECTOR = "./WTL_model/projector_best.safetensors"

NEW_PROJECTOR = (
    "./WTL_embedding_model/"
    "projector_rag_best.safetensors"
)

GGUF_MODEL = (
    "/home/nvidia/Unlimited-OCR/models/"
    "Qwen3.5-2B-Q5_K_M.gguf"
)

CHUNK_DB = "./RAG/qwen_chunk_embeddings.pt"

DEFAULT_AUDIO = (
    "/home/nvidia/Downloads/Dataset_Maker_0702/"
    "Dataset_Maker/dataset/audio/record_wake_EN/"
    "0200_remain_battery/"
    "0200_remain_battery13_record.wav"
)


# ============================================================
# 模型設定
# ============================================================

WHISPER_DIM = 1024
QWEN_DIM = 2048

POOL_STRIDE = 4

MAX_MEL_FRAMES = 3000
MAX_ENCODER_FRAMES = 1500

OLD_MAX_SPEECH_TOKENS = 512

QWEN_N_CTX = 4096
QWEN_N_BATCH = 512
QWEN_N_GPU_LAYERS = -1

ANSWER_MAX_TOKENS = 256

TOP_K = 5


# ============================================================
# 共用
# ============================================================

def cuda_sync():
    if torch.cuda.is_available():
        torch.cuda.synchronize()


def to_ms(sec):
    return sec * 1000.0


def avg(xs):
    return sum(xs) / len(xs)


def cleanup_cuda():
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def section(title):
    print("\n" + "=" * 78)
    print(title)
    print("=" * 78)


# ============================================================
# Projector：舊版
# ============================================================

class OldProjector(nn.Module):
    """
    舊 Rev2 projector。

    Whisper [T,1024]
      -> LayerNorm
      -> Linear/GELU/Linear
      -> [T,2048]
      -> Qwen Transformer
    """

    def __init__(self):
        super().__init__()

        self.norm = nn.LayerNorm(
            WHISPER_DIM
        )

        self.projector = nn.Sequential(
            nn.Linear(
                WHISPER_DIM,
                QWEN_DIM
            ),
            nn.GELU(),
            nn.Linear(
                QWEN_DIM,
                QWEN_DIM
            )
        )

    def forward(self, x):

        return self.projector(
            self.norm(x)
        )


# ============================================================
# Projector：新版 RAG
# ============================================================

class NewRAGProjector(nn.Module):
    """
    必須與 train_projector_rag_full.py 一致。

    [B,T,1024]
      -> AvgPool1d(kernel=4,stride=4)
      -> LayerNorm
      -> Linear/GELU/Linear
      -> mean
      -> normalize
    """

    def __init__(self):
        super().__init__()

        self.norm = nn.LayerNorm(
            WHISPER_DIM
        )

        self.projector = nn.Sequential(
            nn.Linear(
                WHISPER_DIM,
                QWEN_DIM
            ),
            nn.GELU(),
            nn.Linear(
                QWEN_DIM,
                QWEN_DIM
            )
        )

    def forward(self, x):

        x = x.transpose(
            1,
            2
        )

        x = F.avg_pool1d(
            x,
            kernel_size=POOL_STRIDE,
            stride=POOL_STRIDE
        )

        x = x.transpose(
            1,
            2
        )

        x = self.norm(x)

        x = self.projector(x)

        x = x.mean(
            dim=1
        )

        return F.normalize(
            x,
            p=2,
            dim=-1
        )


# ============================================================
# Audio
# ============================================================

def load_audio(audio_path):
    """
    Decode a WAV/audio file into the NumPy waveform expected by
    faster-whisper.feature_extractor().
    """
    audio_path = str(audio_path)

    if not Path(audio_path).exists():
        raise FileNotFoundError(
            f"Audio not found: {audio_path}"
        )

    waveform = decode_audio(
        audio_path,
        sampling_rate=16000
    )

    waveform = np.asarray(
        waveform,
        dtype=np.float32
    )

    if waveform.ndim != 1:
        raise RuntimeError(
            f"Expected mono waveform [T], got {waveform.shape}"
        )

    return waveform


# ============================================================
# Whisper
# ============================================================

def load_whisper():

    print("\nLoading Whisper...")
    print("Model:", WHISPER_MODEL)

    t0 = time.perf_counter()

    model = WhisperModel(
        WHISPER_MODEL,
        device="cuda",
        compute_type="float16"
    )

    load_sec = time.perf_counter() - t0

    print(
        f"Whisper load: {load_sec:.3f} sec"
    )

    return model, load_sec


def whisper_encoder(
    model,
    audio
):
    """
    Whisper Encoder only:
        audio -> [T,1024]
    """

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

    mel = np.asarray(
        mel,
        dtype=np.float32
    )

    if mel.ndim != 2:
        raise RuntimeError(
            f"Unexpected mel shape: {mel.shape}"
        )

    if mel.shape[0] != 80:
        raise RuntimeError(
            f"Expected 80 mel bins, got {mel.shape}"
        )

    original_frames = int(
        mel.shape[-1]
    )

    used_frames = min(
        original_frames,
        MAX_MEL_FRAMES
    )

    if mel.shape[-1] < MAX_MEL_FRAMES:

        pad = np.zeros(
            (
                80,
                MAX_MEL_FRAMES - mel.shape[-1]
            ),
            dtype=np.float32
        )

        mel = np.concatenate(
            [mel, pad],
            axis=1
        )

    else:

        mel = mel[
            :,
            :MAX_MEL_FRAMES
        ]

    mel = np.ascontiguousarray(
        mel[None, :, :],
        dtype=np.float32
    )

    enc = model.model.encode(
        StorageView.from_array(
            mel
        ),
        to_cpu=True
    )

    enc = np.asarray(
        enc
    )

    if enc.ndim != 3:
        raise RuntimeError(
            f"Unexpected encoder shape: {enc.shape}"
        )

    valid_frames = min(
        (used_frames + 1) // 2,
        int(enc.shape[1]),
        MAX_ENCODER_FRAMES
    )

    feature = np.ascontiguousarray(
        enc[
            0,
            :valid_frames,
            :
        ],
        dtype=np.float32
    )

    if feature.shape[1] != WHISPER_DIM:
        raise RuntimeError(
            f"Expected Whisper dim {WHISPER_DIM}, "
            f"got {feature.shape}"
        )

    sec = time.perf_counter() - t0

    return (
        torch.from_numpy(feature),
        sec
    )


def whisper_asr(
    model,
    audio
):
    """
    完整 Whisper ASR。
    Generator 會完整消耗，所以 timing 包含實際辨識。
    """

    t0 = time.perf_counter()

    segments, info = model.transcribe(
        audio,
        language="zh",
        beam_size=5,
        vad_filter=True
    )

    text = "".join(
        segment.text
        for segment in segments
    ).strip()

    sec = time.perf_counter() - t0

    return (
        text,
        sec
    )


# ============================================================
# Projector load
# ============================================================

def load_old_projector():

    path = Path(
        OLD_PROJECTOR
    )

    if not path.exists():
        raise FileNotFoundError(
            f"Old projector not found: {path}"
        )

    model = OldProjector()

    state = load_file(
        str(path),
        device="cpu"
    )

    model.load_state_dict(
        state,
        strict=True
    )

    model.cuda()
    model.eval()

    return model


def load_new_projector():

    path = Path(
        NEW_PROJECTOR
    )

    if not path.exists():
        raise FileNotFoundError(
            f"New projector not found: {path}"
        )

    model = NewRAGProjector()

    state = load_file(
        str(path),
        device="cpu"
    )

    model.load_state_dict(
        state,
        strict=True
    )

    model.cuda()
    model.eval()

    return model


# ============================================================
# Projector inference
# ============================================================

@torch.inference_mode()
def old_project(
    model,
    feature
):

    x = feature.cuda().unsqueeze(
        0
    )

    cuda_sync()

    t0 = time.perf_counter()

    out = model(
        x
    )

    cuda_sync()

    sec = time.perf_counter() - t0

    return (
        out[0].float().cpu().contiguous(),
        sec
    )


@torch.inference_mode()
def new_project(
    model,
    feature
):

    x = feature.cuda().unsqueeze(
        0
    )

    cuda_sync()

    t0 = time.perf_counter()

    out = model(
        x
    )

    cuda_sync()

    sec = time.perf_counter() - t0

    return (
        out[0].float().cpu().contiguous(),
        sec
    )


# ============================================================
# Qwen GGUF
# ============================================================

def load_qwen(embedding=False, label="Qwen GGUF"):

    print(f"\nLoading {label}...")
    print("Model:", GGUF_MODEL)
    print("Embedding mode:", embedding)

    t0 = time.perf_counter()

    llm = Llama(
        model_path=GGUF_MODEL,
        n_ctx=QWEN_N_CTX,
        n_batch=QWEN_N_BATCH,
        n_gpu_layers=QWEN_N_GPU_LAYERS,
        embedding=embedding,
        verbose=False
    )

    sec = time.perf_counter() - t0

    print(
        f"Qwen load: {sec:.3f} sec"
    )

    try:
        print(
            "Qwen n_embd:",
            llm.n_embd()
        )
    except Exception:
        pass

    return (
        llm,
        sec
    )


# ============================================================
# Rev2：Projector -> Qwen Transformer
# ============================================================

def rev2_transformer(
    llm,
    projected
):
    """
    舊 Rev2：
        [S,2048]
        -> llama.cpp input embeddings
        -> Qwen Transformer
        -> last hidden states
        -> mean
        -> normalize
    """

    x = projected[
        :OLD_MAX_SPEECH_TOKENS
    ].float().numpy()

    n_tokens = int(
        x.shape[0]
    )

    if n_tokens <= 0:
        raise RuntimeError(
            "No projected tokens."
        )

    if x.shape[1] != QWEN_DIM:
        raise RuntimeError(
            f"Expected {QWEN_DIM}, got {x.shape[1]}"
        )

    ctx = llm._ctx.ctx

    memory = llama_cpp.llama_get_memory(
        ctx
    )

    llama_cpp.llama_memory_clear(
        memory,
        True
    )

    batch = llama_cpp.llama_batch_init(
        n_tokens,
        QWEN_DIM,
        1
    )

    if not batch.embd:
        llama_cpp.llama_batch_free(
            batch
        )
        raise RuntimeError(
            "Failed to allocate llama batch."
        )

    embd = np.ctypeslib.as_array(
        batch.embd,
        shape=(
            n_tokens * QWEN_DIM,
        )
    )

    embd[:] = x.reshape(-1)

    for i in range(n_tokens):

        batch.pos[i] = i
        batch.n_seq_id[i] = 1
        batch.seq_id[i][0] = 0

        # 保留每個 token 的輸出 hidden。
        batch.logits[i] = 1

    batch.n_tokens = n_tokens

    cuda_sync()

    t0 = time.perf_counter()

    ret = llama_cpp.llama_decode(
        ctx,
        batch
    )

    if ret < 0:
        llama_cpp.llama_batch_free(
            batch
        )
        raise RuntimeError(
            f"llama_decode failed: {ret}"
        )

    llama_cpp.llama_synchronize(
        ctx
    )

    sec = time.perf_counter() - t0

    hidden = np.empty(
        (
            n_tokens,
            QWEN_DIM
        ),
        dtype=np.float32
    )

    for i in range(n_tokens):

        ptr = llama_cpp.llama_get_embeddings_ith(
            ctx,
            i
        )

        if not ptr:
            llama_cpp.llama_batch_free(
                batch
            )
            raise RuntimeError(
                f"Failed to get hidden state {i}"
            )

        arr = np.ctypeslib.as_array(
            ptr,
            shape=(QWEN_DIM,)
        )

        hidden[i] = arr

    llama_cpp.llama_batch_free(
        batch
    )

    semantic = torch.from_numpy(
        hidden
    ).mean(
        dim=0
    )

    semantic = F.normalize(
        semantic,
        p=2,
        dim=0
    )

    return (
        semantic,
        sec
    )


# ============================================================
# DB
# ============================================================

def load_db():

    path = Path(
        CHUNK_DB
    )

    if not path.exists():
        raise FileNotFoundError(
            f"DB not found: {path}"
        )

    db = torch.load(
        str(path),
        map_location="cpu",
        weights_only=False
    )

    emb = db["embeddings"].float()
    docs = db["documents"]

    if emb.ndim != 2:
        raise RuntimeError(
            f"DB embeddings shape invalid: {emb.shape}"
        )

    if emb.shape[1] != QWEN_DIM:
        raise RuntimeError(
            f"DB dim={emb.shape[1]}, "
            f"expected {QWEN_DIM}"
        )

    emb = F.normalize(
        emb,
        p=2,
        dim=1
    )

    print(
        "DB:",
        tuple(emb.shape)
    )

    return (
        emb,
        docs
    )


def doc_text(doc):

    if isinstance(doc, dict):

        return doc.get(
            "text",
            doc.get(
                "content",
                ""
            )
        )

    return str(doc)


def retrieve(
    query,
    db_emb,
    docs,
    topk=TOP_K
):

    query = F.normalize(
        query.float(),
        p=2,
        dim=0
    )

    t0 = time.perf_counter()

    scores = torch.matmul(
        db_emb,
        query
    )

    sec = time.perf_counter() - t0

    values, indices = torch.topk(
        scores,
        k=min(
            topk,
            len(scores)
        )
    )

    return (
        values,
        indices,
        sec
    )


def build_context(
    values,
    indices,
    docs
):

    parts = []

    for rank, (score, idx) in enumerate(
        zip(
            values.tolist(),
            indices.tolist()
        ),
        1
    ):

        parts.append(
            f"[Document {rank} | cosine={score:.4f}]\n"
            f"{doc_text(docs[idx])}"
        )

    return "\n\n".join(
        parts
    )


# ============================================================
# Qwen final answer
# ============================================================

def qwen_answer(
    llm,
    question,
    context=None
):

    if context:

        user_content = (
            "請根據以下參考文件回答使用者問題。"
            "如果文件沒有足夠資訊，請明確說明，"
            "不要捏造維修資訊。\n\n"
            f"參考文件：\n{context}\n\n"
            f"使用者問題：{question}\n\n"
            "請直接回答。"
        )

    else:

        user_content = question

    t0 = time.perf_counter()

    result = llm.create_chat_completion(
        messages=[
            {
                "role": "system",
                "content": (
                    "你是汽車故障查修助手。"
                    "請清楚、直接、簡潔回答。"
                    "不要捏造資訊。"
                )
            },
            {
                "role": "user",
                "content": user_content
            }
        ],
        temperature=0.0,
        max_tokens=ANSWER_MAX_TOKENS
    )

    sec = time.perf_counter() - t0

    answer = (
        result["choices"][0]
        ["message"]
        ["content"]
        .strip()
    )

    return (
        answer,
        sec
    )


# ============================================================
# Method 1：純文字
# ============================================================

def method_text(
    question,
    runs,
    warmup
):

    section(
        "METHOD 1 / PURE TEXT -> QWEN -> ANSWER"
    )

    llm, load_sec = load_qwen(
        embedding=False,
        label="Qwen GGUF / generation"
    )

    for _ in range(warmup):
        qwen_answer(
            llm,
            question
        )

    times = []
    answer = ""

    for _ in range(runs):

        answer, sec = qwen_answer(
            llm,
            question
        )

        times.append(sec)

    answer_avg = avg(times)

    print("\nQuestion:")
    print(question)

    print("\nQwen Answer:")
    print(answer)

    print(
        f"\nQwen answer avg: "
        f"{to_ms(answer_avg):.1f} ms"
    )

    print(
        f"Qwen load      : "
        f"{load_sec:.3f} sec"
    )

    return {
        "load": load_sec,
        "answer": answer_avg,
        "warm_total": answer_avg,
        "cold_total": load_sec + answer_avg
    }


# ============================================================
# Method 2：原本 Whisper + LLM
# ============================================================

def method_whisper_llm(
    audio,
    fallback_question,
    runs,
    warmup
):

    section(
        "METHOD 2 / ORIGINAL WHISPER + LLM"
    )

    whisper, whisper_load = load_whisper()

    transcript, _ = whisper_asr(
        whisper,
        audio
    )

    if not transcript:
        transcript = fallback_question

    print(
        "\nWhisper transcript:"
    )
    print(
        transcript
    )

    for _ in range(warmup):
        whisper_asr(
            whisper,
            audio
        )

    asr_times = []

    for _ in range(runs):

        text, sec = whisper_asr(
            whisper,
            audio
        )

        if text:
            transcript = text

        asr_times.append(sec)

    del whisper
    cleanup_cuda()

    llm, qwen_load = load_qwen(
        embedding=False,
        label="Qwen GGUF / generation"
    )

    for _ in range(warmup):
        qwen_answer(
            llm,
            transcript
        )

    answer_times = []
    answer = ""

    for _ in range(runs):

        answer, sec = qwen_answer(
            llm,
            transcript
        )

        answer_times.append(sec)

    asr_avg = avg(asr_times)
    answer_avg = avg(answer_times)

    warm_total = (
        asr_avg
        + answer_avg
    )

    cold_total = (
        whisper_load
        + asr_avg
        + qwen_load
        + answer_avg
    )

    print("\nQwen Answer:")
    print(answer)

    print(
        f"\nWhisper ASR avg: "
        f"{to_ms(asr_avg):.1f} ms"
    )

    print(
        f"Qwen answer avg: "
        f"{to_ms(answer_avg):.1f} ms"
    )

    print(
        f"Warm total     : "
        f"{to_ms(warm_total):.1f} ms"
    )

    print(
        f"Cold total*    : "
        f"{to_ms(cold_total):.1f} ms"
    )

    print(
        "* cold includes model loading"
    )

    return {
        "whisper_load": whisper_load,
        "whisper_asr": asr_avg,
        "qwen_load": qwen_load,
        "answer": answer_avg,
        "warm_total": warm_total,
        "cold_total": cold_total,
        "transcript": transcript
    }


# ============================================================
# Method 3：舊 Rev2
# ============================================================

def method_rev2(
    audio,
    question,
    runs,
    warmup
):

    section(
        "METHOD 3 / PREVIOUS REV2"
    )

    # whisper_encoder() needs the decoded waveform, not the file path.
    audio_waveform = load_audio(audio)

    # Whisper encoder.
    whisper, whisper_load = load_whisper()

    feature, _ = whisper_encoder(
        whisper,
        audio_waveform
    )

    for _ in range(warmup):
        whisper_encoder(
            whisper,
            audio_waveform
        )

    enc_times = []
    last_feature = feature

    for _ in range(runs):

        last_feature, sec = whisper_encoder(
            whisper,
            audio_waveform
        )

        enc_times.append(sec)

    # Old projector.
    projector = load_old_projector()

    for _ in range(warmup):
        old_project(
            projector,
            last_feature
        )

    proj_times = []
    projected = None

    for _ in range(runs):

        projected, sec = old_project(
            projector,
            last_feature
        )

        proj_times.append(sec)

    del projector
    cleanup_cuda()

    # Qwen Transformer for hidden states.
    # IMPORTANT: embedding=True is required only for this stage.
    transformer_qwen, transformer_load = load_qwen(
        embedding=True,
        label="Qwen GGUF / Transformer hidden"
    )

    for _ in range(warmup):
        rev2_transformer(
            transformer_qwen,
            projected
        )

    transformer_times = []
    semantic = None

    for _ in range(runs):

        semantic, sec = rev2_transformer(
            transformer_qwen,
            projected
        )

        transformer_times.append(sec)

    del transformer_qwen
    cleanup_cuda()

    # DB.
    db_emb, docs = load_db()

    for _ in range(warmup):
        retrieve(
            semantic,
            db_emb,
            docs
        )

    retrieval_times = []
    values = None
    indices = None

    for _ in range(runs):

        values, indices, sec = retrieve(
            semantic,
            db_emb,
            docs
        )

        retrieval_times.append(sec)

    context = build_context(
        values,
        indices,
        docs
    )

    # --------------------------------------------------------
    # Final answer:
    # 使用同一份 Qwen GGUF。
    # 問題使用 Whisper transcript。
    # --------------------------------------------------------

    # 這裡不重新跑 Whisper ASR。
    # question 由 Method 2 的 ASR transcript 提供，
    # 確保 Rev2 與 Current 使用同一個自然語言問題。
    transcript = question

    answer_qwen, answer_load = load_qwen(
        embedding=False,
        label="Qwen GGUF / generation"
    )

    for _ in range(warmup):
        qwen_answer(
            answer_qwen,
            transcript,
            context
        )

    answer_times = []
    answer = ""

    for _ in range(runs):

        answer, sec = qwen_answer(
            answer_qwen,
            transcript,
            context
        )

        answer_times.append(sec)

    enc_avg = avg(enc_times)
    proj_avg = avg(proj_times)
    transformer_avg = avg(transformer_times)
    retrieval_avg = avg(retrieval_times)
    answer_avg = avg(answer_times)

    core_total = (
        enc_avg
        + proj_avg
        + transformer_avg
        + retrieval_avg
    )

    full_warm_total = (
        core_total
        + answer_avg
    )

    cold_total = (
        whisper_load
        + core_total
        + transformer_load
        + answer_load
        + answer_avg
    )

    print("\nTop cosine:")
    print(
        f"{values[0].item():.6f}"
    )

    print("\nQwen Answer:")
    print(answer)

    print(
        f"\nWhisper Encoder avg: "
        f"{to_ms(enc_avg):.1f} ms"
    )

    print(
        f"Old Projector avg  : "
        f"{to_ms(proj_avg):.1f} ms"
    )

    print(
        f"Qwen Transformer avg: "
        f"{to_ms(transformer_avg):.1f} ms"
    )

    print(
        f"RAG retrieval avg  : "
        f"{to_ms(retrieval_avg):.3f} ms"
    )

    print(
        f"Qwen Answer avg    : "
        f"{to_ms(answer_avg):.1f} ms"
    )

    print(
        f"Core RAG total     : "
        f"{to_ms(core_total):.1f} ms"
    )

    print(
        f"Full warm total    : "
        f"{to_ms(full_warm_total):.1f} ms"
    )

    print(
        f"Cold total*        : "
        f"{to_ms(cold_total):.1f} ms"
    )

    print(
        "* cold includes model loading"
    )

    return {
        "whisper_load": whisper_load,
        "encoder": enc_avg,
        "projector": proj_avg,
        "transformer": transformer_avg,
        "retrieval": retrieval_avg,
        "qwen_load": transformer_load + answer_load,
        "answer": answer_avg,
        "core_total": core_total,
        "warm_total": full_warm_total,
        "cold_total": cold_total,
        "top_cosine": values[0].item()
    }


# ============================================================
# Method 4：目前 RAG Projector
# ============================================================

def method_current(
    audio,
    question,
    runs,
    warmup
):

    section(
        "METHOD 4 / CURRENT RAG PROJECTOR"
    )

    # whisper_encoder() needs the decoded waveform, not the file path.
    audio_waveform = load_audio(audio)

    whisper, whisper_load = load_whisper()

    feature, _ = whisper_encoder(
        whisper,
        audio_waveform
    )

    for _ in range(warmup):
        whisper_encoder(
            whisper,
            audio_waveform
        )

    enc_times = []
    last_feature = feature

    for _ in range(runs):

        last_feature, sec = whisper_encoder(
            whisper,
            audio_waveform
        )

        enc_times.append(sec)

    # New projector.
    projector = load_new_projector()

    for _ in range(warmup):
        new_project(
            projector,
            last_feature
        )

    proj_times = []
    vector = None

    for _ in range(runs):

        vector, sec = new_project(
            projector,
            last_feature
        )

        proj_times.append(sec)

    del projector
    cleanup_cuda()

    # DB.
    db_emb, docs = load_db()

    for _ in range(warmup):
        retrieve(
            vector,
            db_emb,
            docs
        )

    retrieval_times = []
    values = None
    indices = None

    for _ in range(runs):

        values, indices, sec = retrieve(
            vector,
            db_emb,
            docs
        )

        retrieval_times.append(sec)

    context = build_context(
        values,
        indices,
        docs
    )

    # Final answer.
    qwen, qwen_load = load_qwen(
        embedding=False,
        label="Qwen GGUF / generation"
    )

    for _ in range(warmup):
        qwen_answer(
            qwen,
            question,
            context
        )

    answer_times = []
    answer = ""

    for _ in range(runs):

        answer, sec = qwen_answer(
            qwen,
            question,
            context
        )

        answer_times.append(sec)

    enc_avg = avg(enc_times)
    proj_avg = avg(proj_times)
    retrieval_avg = avg(retrieval_times)
    answer_avg = avg(answer_times)

    core_total = (
        enc_avg
        + proj_avg
        + retrieval_avg
    )

    full_warm_total = (
        core_total
        + answer_avg
    )

    cold_total = (
        whisper_load
        + core_total
        + qwen_load
        + answer_avg
    )

    print("\nTop cosine:")
    print(
        f"{values[0].item():.6f}"
    )

    print("\nQwen Answer:")
    print(answer)

    print(
        f"\nWhisper Encoder avg: "
        f"{to_ms(enc_avg):.1f} ms"
    )

    print(
        f"New RAG Projector avg: "
        f"{to_ms(proj_avg):.1f} ms"
    )

    print(
        f"RAG retrieval avg  : "
        f"{to_ms(retrieval_avg):.3f} ms"
    )

    print(
        f"Qwen Answer avg    : "
        f"{to_ms(answer_avg):.1f} ms"
    )

    print(
        f"Core RAG total     : "
        f"{to_ms(core_total):.1f} ms"
    )

    print(
        f"Full warm total    : "
        f"{to_ms(full_warm_total):.1f} ms"
    )

    print(
        f"Cold total*        : "
        f"{to_ms(cold_total):.1f} ms"
    )

    print(
        "* cold includes model loading"
    )

    return {
        "whisper_load": whisper_load,
        "encoder": enc_avg,
        "projector": proj_avg,
        "retrieval": retrieval_avg,
        "qwen_load": qwen_load,
        "answer": answer_avg,
        "core_total": core_total,
        "warm_total": full_warm_total,
        "cold_total": cold_total,
        "top_cosine": values[0].item()
    }


# ============================================================
# Summary
# ============================================================

def summary(
    text_result,
    whisper_result,
    rev2_result,
    current_result
):

    section(
        "FINAL 4-METHOD SPEED COMPARISON"
    )

    print(
        f"{'Method':<32}"
        f"{'Warm/Core':>15}"
        f"{'Answer':>15}"
        f"{'Cold total':>16}"
    )

    print("-" * 80)

    print(
        f"{'1. Pure Text -> Qwen':<32}"
        f"{to_ms(text_result['warm_total']):>12.1f} ms"
        f"{to_ms(text_result['answer']):>12.1f} ms"
        f"{to_ms(text_result['cold_total']):>13.1f} ms"
    )

    print(
        f"{'2. Whisper ASR -> Qwen':<32}"
        f"{to_ms(whisper_result['warm_total']):>12.1f} ms"
        f"{to_ms(whisper_result['answer']):>12.1f} ms"
        f"{to_ms(whisper_result['cold_total']):>13.1f} ms"
    )

    print(
        f"{'3. Previous Rev2':<32}"
        f"{to_ms(rev2_result['warm_total']):>12.1f} ms"
        f"{to_ms(rev2_result['answer']):>12.1f} ms"
        f"{to_ms(rev2_result['cold_total']):>13.1f} ms"
    )

    print(
        f"{'4. Current RAG Projector':<32}"
        f"{to_ms(current_result['warm_total']):>12.1f} ms"
        f"{to_ms(current_result['answer']):>12.1f} ms"
        f"{to_ms(current_result['cold_total']):>13.1f} ms"
    )

    # Full end-to-end numbers when the final Qwen answer needs the
    # Whisper transcript as the natural-language question.
    rev2_e2e = (
        whisper_result["whisper_asr"]
        + rev2_result["warm_total"]
    )

    current_e2e = (
        whisper_result["whisper_asr"]
        + current_result["warm_total"]
    )

    print()
    print(
        "END-TO-END (including Whisper ASR for the final question)"
    )
    print(
        f"{'Method':<32}"
        f"{'Warm E2E':>15}"
    )
    print("-" * 50)

    print(
        f"{'1. Pure Text -> Qwen':<32}"
        f"{to_ms(text_result['warm_total']):>12.1f} ms"
    )

    print(
        f"{'2. Whisper ASR -> Qwen':<32}"
        f"{to_ms(whisper_result['warm_total']):>12.1f} ms"
    )

    print(
        f"{'3. Previous Rev2 + ASR':<32}"
        f"{to_ms(rev2_e2e):>12.1f} ms"
    )

    print(
        f"{'4. Current RAG + ASR':<32}"
        f"{to_ms(current_e2e):>12.1f} ms"
    )

    print()
    print("研究重點：")
    print(
        "Previous Rev2 Core = Whisper Encoder + Old Projector "
        "+ Qwen Transformer + RAG"
    )

    print(
        "Current Core = Whisper Encoder + New RAG Projector + RAG"
    )

    print(
        "因此 Rev2 與 Current 的核心速度差，主要來自是否還需要 "
        "Qwen Transformer。"
    )

    print()
    print(
        "注意：Current/Rev2 的最後回答會使用 Whisper transcript "
        "作為 Qwen 的使用者問題；這個 transcript 不代表 RAG query "
        "是由文字 embedding 產生。RAG query 仍然是語音路徑產生的 vector。"
    )


# ============================================================
# Main
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description=(
            "Benchmark four speech/text methods "
            "with final Qwen answers"
        )
    )

    parser.add_argument(
        "--audio",
        default=DEFAULT_AUDIO
    )

    parser.add_argument(
        "--text",
        default="煞車失靈怎麼辦"
    )

    parser.add_argument(
        "--runs",
        type=int,
        default=3
    )

    parser.add_argument(
        "--warmup",
        type=int,
        default=1
    )

    args = parser.parse_args()

    audio = Path(
        args.audio
    )

    if not audio.exists():
        raise FileNotFoundError(
            audio
        )

    print("=" * 78)
    print(
        "FOUR-METHOD SPEECH / RAG / LLM BENCHMARK"
    )
    print("=" * 78)

    print(
        "Audio:",
        audio
    )

    print(
        "Text:",
        args.text
    )

    print(
        "Runs:",
        args.runs
    )

    print(
        "Warmup:",
        args.warmup
    )

    print()
    print(
        "Old projector:",
        OLD_PROJECTOR
    )

    print(
        "New projector:",
        NEW_PROJECTOR
    )

    print(
        "Qwen:",
        GGUF_MODEL
    )

    print(
        "DB:",
        CHUNK_DB
    )

    text_result = method_text(
        args.text,
        args.runs,
        args.warmup
    )

    whisper_result = method_whisper_llm(
        str(audio),
        args.text,
        args.runs,
        args.warmup
    )

    # 使用 Method 2 實際 Whisper transcript，
    # 讓 Rev2 / Current 的最後回答使用同一個問題。
    question = whisper_result["transcript"]

    rev2_result = method_rev2(
        str(audio),
        question,
        args.runs,
        args.warmup
    )

    current_result = method_current(
        str(audio),
        question,
        args.runs,
        args.warmup
    )

    summary(
        text_result,
        whisper_result,
        rev2_result,
        current_result
    )


if __name__ == "__main__":
    main()
