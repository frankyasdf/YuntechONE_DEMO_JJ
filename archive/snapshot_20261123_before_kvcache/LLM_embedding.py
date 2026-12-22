#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import json
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from tqdm import tqdm
from llama_cpp import Llama


# ============================================================
# 自訂路徑
# ============================================================

MODEL_PATH = "/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf"

CHUNKS_PATH = "/home/nvidia/Unlimited-OCR/flash/rag/all_chunks.jsonl"

OUTPUT_PATH = "./RAG/all_embeddings.pt"


# ============================================================
# Qwen GGUF 設定
# ============================================================

N_CTX = 2048
N_BATCH = 512
N_GPU_LAYERS = -1


# ============================================================
# 讀取 chunk
# ============================================================

def load_chunks(path):

    path = Path(path)

    if not path.exists():
        raise FileNotFoundError(
            f"Chunk file not found:\n{path}"
        )

    chunks = []

    with open(
        path,
        "r",
        encoding="utf-8"
    ) as f:

        for line_no, line in enumerate(f, 1):

            line = line.strip()

            if not line:
                continue

            try:
                obj = json.loads(line)

            except json.JSONDecodeError as e:

                raise RuntimeError(
                    f"JSON error at line {line_no}: {e}"
                )

            # 支援 text
            if "text" in obj:

                text = obj["text"]

            # 支援 content
            elif "content" in obj:

                text = obj["content"]

                obj["text"] = text

            else:

                raise RuntimeError(
                    f"Line {line_no} 沒有 text/content"
                )

            text = str(text).strip()

            if not text:
                raise RuntimeError(
                    f"Line {line_no} 是空文字"
                )

            obj["text"] = text

            chunks.append(obj)

    return chunks


# ============================================================
# Token embedding → 固定 2048 維
# ============================================================

def pool_embedding(raw_embedding):

    x = np.asarray(
        raw_embedding,
        dtype=np.float32
    )

    # 已經是 [2048]
    if x.ndim == 1:

        x = torch.from_numpy(x)

    # [tokens, 2048]
    elif x.ndim == 2:

        x = torch.from_numpy(x)

        # 不同 chunk token 數不同
        # 所以取 token mean
        x = x.mean(
            dim=0
        )

    else:

        raise RuntimeError(
            f"Unexpected embedding shape: {x.shape}"
        )

    x = x.float()

    # L2 normalize
    x = F.normalize(
        x.unsqueeze(0),
        p=2,
        dim=-1
    ).squeeze(0)

    return x


# ============================================================
# Main
# ============================================================

def main():

    print("=" * 78)
    print("Build Qwen GGUF Document Embedding")
    print("=" * 78)

    print(
        "Model :",
        MODEL_PATH
    )

    print(
        "Chunks:",
        CHUNKS_PATH
    )

    print(
        "Output:",
        OUTPUT_PATH
    )

    # --------------------------------------------------------
    # 檢查檔案
    # --------------------------------------------------------

    if not Path(MODEL_PATH).is_file():

        raise FileNotFoundError(
            f"\nGGUF model 不存在:\n{MODEL_PATH}"
        )

    if not Path(CHUNKS_PATH).is_file():

        raise FileNotFoundError(
            f"\nChunk file 不存在:\n{CHUNKS_PATH}"
        )

    # --------------------------------------------------------
    # Load chunks
    # --------------------------------------------------------

    chunks = load_chunks(
        CHUNKS_PATH
    )

    print()
    print(
        "Chunks:",
        len(chunks)
    )

    # --------------------------------------------------------
    # Load Qwen GGUF
    # --------------------------------------------------------

    print()
    print("Loading Qwen GGUF...")

    t0 = time.perf_counter()

    llm = Llama(

        model_path=MODEL_PATH,

        n_ctx=N_CTX,

        n_batch=N_BATCH,

        n_gpu_layers=N_GPU_LAYERS,

        embedding=True,

        verbose=False,
    )

    load_time = (
        time.perf_counter()
        - t0
    )

    print(
        f"Qwen GGUF loaded in "
        f"{load_time:.2f}s"
    )

    # --------------------------------------------------------
    # Generate embeddings
    # --------------------------------------------------------

    embeddings = []

    print()
    print("Generating embeddings...")

    start = time.perf_counter()

    for item in tqdm(chunks):

        text = item["text"]

        result = llm.create_embedding(
            text
        )

        if (
            "data" not in result
            or len(result["data"]) == 0
        ):

            raise RuntimeError(
                "Qwen embedding 回傳格式錯誤"
            )

        raw_embedding = (
            result["data"][0]["embedding"]
        )

        embedding = pool_embedding(
            raw_embedding
        )

        embeddings.append(
            embedding
        )

    # --------------------------------------------------------
    # Stack
    # --------------------------------------------------------

    embeddings = torch.stack(
        embeddings,
        dim=0
    )

    print()
    print("=" * 78)
    print("Finished")
    print("=" * 78)

    print(
        "Embedding shape:",
        embeddings.shape
    )

    print(
        "Embedding dtype:",
        embeddings.dtype
    )

    # --------------------------------------------------------
    # Dimension check
    # --------------------------------------------------------

    if embeddings.ndim != 2:

        raise RuntimeError(
            f"Embedding shape 錯誤: "
            f"{embeddings.shape}"
        )

    print(
        "Embedding dimension:",
        embeddings.shape[1]
    )

    # --------------------------------------------------------
    # Normalize check
    # --------------------------------------------------------

    norms = embeddings.norm(
        dim=1
    )

    print(
        "Norm min:",
        norms.min().item()
    )

    print(
        "Norm max:",
        norms.max().item()
    )

    # --------------------------------------------------------
    # Save
    # --------------------------------------------------------

    output_path = Path(
        OUTPUT_PATH
    )

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    database = {

        "embeddings":
            embeddings,

        "documents":
            chunks,

        "model":
            MODEL_PATH,

        "embedding_dimension":
            int(embeddings.shape[1]),

        "num_documents":
            len(chunks),

        "normalized":
            True,

        "method":
            "Qwen GGUF llama_cpp.create_embedding + "
            "token_mean_pooling + L2_normalization",
    }

    torch.save(
        database,
        output_path
    )

    print()
    print(
        "Saved:",
        output_path
    )

    # --------------------------------------------------------
    # Reload verification
    # --------------------------------------------------------

    print()
    print("=" * 78)
    print("Verification")
    print("=" * 78)

    check = torch.load(
        output_path,
        map_location="cpu"
    )

    print(
        "Documents:",
        len(check["documents"])
    )

    print(
        "Embedding:",
        check["embeddings"].shape
    )

    # 自己跟自己 cosine
    v = check["embeddings"][0]

    self_cosine = torch.dot(
        v,
        v
    ).item()

    print(
        "Self cosine:",
        self_cosine
    )

    if abs(self_cosine - 1.0) > 1e-4:

        raise RuntimeError(
            "Self cosine verification failed"
        )

    total_time = (
        time.perf_counter()
        - start
    )

    print(
        f"Embedding time: "
        f"{total_time:.2f}s"
    )

    print()
    print("Database OK")
    print("=" * 78)


if __name__ == "__main__":
    main()
