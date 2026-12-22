#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Text / Speech Dual Mode RAG Test

Mode 1:
    text
      ->
    Qwen GGUF embedding
      ->
    cosine retrieval

Mode 2:
    audio
      ->
    Whisper Encoder
      ->
    Projector
      ->
    Qwen GGUF
      ->
    semantic vector
      ->
    cosine retrieval
"""

import argparse
import time
from pathlib import Path

import torch
import torch.nn as nn
import torch.nn.functional as F
from safetensors.torch import load_file
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio
from ctranslate2 import StorageView
from llama_cpp import Llama
import numpy as np


# ==================================================
# 路徑設定
# ==================================================

WHISPER_MODEL = "./Whisper_Models/faster-whisper-medium"

PROJECTOR_PATH = "./WTL_model/projector_best.safetensors"

GGUF_MODEL = (
    "/home/nvidia/Unlimited-OCR/models/"
    "Qwen3.5-2B-Q5_K_M.gguf"
)

CHUNK_DB = "./RAG/qwen_chunk_embeddings.pt"


WHISPER_DIM = 1024
QWEN_DIM = 2048


# ==================================================
# Projector
# ==================================================

class SpeechProjector(nn.Module):
    """
    Same architecture as projector_best.safetensors

    Weight keys:
        projector.0.weight
        projector.0.bias
        projector.2.weight
        projector.2.bias
    """

    def __init__(
        self,
        whisper_dim=1024,
        qwen_dim=2048,
    ):
        super().__init__()

        self.norm = nn.LayerNorm(
            whisper_dim
        )

        self.projector = nn.Sequential(

            nn.Linear(
                whisper_dim,
                qwen_dim
            ),

            nn.GELU(),

            nn.Linear(
                qwen_dim,
                qwen_dim
            )
        )


    def forward(self, x):

        x = self.norm(x)

        x = self.projector(x)

        return x



def load_projector():

    print("Loading projector...")

    model = SpeechProjector()

    state = load_file(
        PROJECTOR_PATH,
        device="cpu"
    )

    model.load_state_dict(
        state,
        strict=True
    )

    model.cuda()
    model.eval()

    print("Projector loaded")

    return model



# ==================================================
# Whisper Encoder
# ==================================================

def whisper_feature(audio):

    print(
        "\nLoading Whisper..."
    )

    whisper = WhisperModel(
        WHISPER_MODEL,
        device="cuda",
        compute_type="float16"
    )


    wav = decode_audio(
        audio,
        sampling_rate=16000
    )


    mel = whisper.feature_extractor(
        wav
    )


    if torch.is_tensor(mel):
        mel = mel.cpu().numpy()


    mel = np.asarray(
        mel,
        dtype=np.float32
    )


    if mel.ndim == 2:
        mel = mel[None]


    encoder = whisper.model.encode(
        StorageView.from_array(
            mel
        ),
        to_cpu=True
    )


    encoder = np.asarray(
        encoder
    )


    feature = torch.tensor(
        encoder[0],
        dtype=torch.float32
    )


    print(
        "Whisper feature:",
        feature.shape
    )


    return feature



# ==================================================
# Speech -> Qwen vector
# ==================================================

def speech_embedding(audio,llm):

    feature = whisper_feature(
        audio
    )


    projector = load_projector()


    with torch.no_grad():

        x = feature.cuda()

        x = projector(
            x
        )

        # [tokens,2048]
        x = x.mean(
            dim=0
        )

        x = F.normalize(
            x,
            dim=0
        )


    print(
        "Speech vector:",
        x.shape
    )


    return x.cpu()



# ==================================================
# Text -> Qwen embedding
# ==================================================

def text_embedding(llm,text):

    result = llm.create_embedding(
        text
    )

    vec = torch.tensor(
        result["data"][0]["embedding"],
        dtype=torch.float32
    )


    # Qwen 回傳:
    # [tokens, 2048]
    # 轉成:
    # [2048]

    if vec.ndim == 2:

        vec = vec.mean(
            dim=0
        )


    vec = F.normalize(
        vec,
        dim=0
    )


    print(
        "Text vector:",
        vec.shape
    )


    return vec



# ==================================================
# Load DB
# ==================================================

def load_db():

    db = torch.load(
        CHUNK_DB,
        map_location="cpu",
        weights_only=False
    )


    emb = db["embeddings"]

    docs = db["documents"]


    emb = F.normalize(
        emb.float(),
        dim=1
    )


    print(
        "DB:",
        emb.shape
    )


    return emb,docs



# ==================================================
# Retrieval
# ==================================================

def retrieve(query,emb,docs,topk=5,show_all=False):

    score = torch.matmul(
        emb,
        query
    )


    value,index = torch.sort(
        score,
        descending=True
    )


    print("\n==============================")
    print("RESULT")
    print("==============================")


    limit = len(index) if show_all else topk


    for i in range(limit):

        idx = index[i].item()

        print()

        print(
            f"{i+1}. cosine={value[i].item():.6f}"
        )

        print(
            docs[idx].get(
                "text",
                ""
            )
        )



# ==================================================
# Main
# ==================================================

def main():

    parser = argparse.ArgumentParser()


    parser.add_argument(
        "--text"
    )


    parser.add_argument(
        "--audio"
    )


    parser.add_argument(
        "--show_all",
        action="store_true"
    )


    args = parser.parse_args()



    print(
        "Loading Qwen GGUF..."
    )


    llm = Llama(
        model_path=GGUF_MODEL,
        embedding=True,
        n_ctx=2048,
        n_gpu_layers=-1,
        verbose=False
    )


    db_emb,docs = load_db()



    if args.text:

        print(
            "\nMODE: TEXT"
        )

        query = text_embedding(
            llm,
            args.text
        )



    elif args.audio:

        print(
            "\nMODE: SPEECH"
        )

        query = speech_embedding(
            args.audio,
            llm
        )


    else:

        raise RuntimeError(
            "請輸入 --text 或 --audio"
        )



    retrieve(
        query,
        db_emb,
        docs,
        show_all=args.show_all
    )



if __name__=="__main__":

    main()
