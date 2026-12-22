#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
test_Q_answer_only.py

回答測試版，不做 RAG、不做 cosine、不載入 chunk DB、不載入 projector。

TEXT:
    --text
      -> Qwen GGUF
      -> Answer

SPEECH:
    --audio
      -> Whisper
      -> transcript
      -> Qwen GGUF
      -> Answer

用途：
    單純確認 Qwen 是否能正常回答問題。
"""

import argparse
from pathlib import Path

from llama_cpp import Llama
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio


# ============================================================
# 路徑設定：直接修改這裡
# ============================================================

WHISPER_MODEL = "./Whisper_Models/faster-whisper-medium"

GGUF_MODEL = (
    "/home/nvidia/Unlimited-OCR/models/"
    "Qwen3.5-2B-Q5_K_M.gguf"
)


# ============================================================
# Qwen
# ============================================================

def load_qwen():

    print("\nLoading Qwen GGUF...")
    print("Model:", GGUF_MODEL)

    llm = Llama(
        model_path=GGUF_MODEL,
        n_ctx=4096,
        n_batch=512,
        n_gpu_layers=-1,
        verbose=False,
    )

    print("Qwen loaded")

    return llm


# ============================================================
# Whisper
# ============================================================

def speech_to_text(audio_path):

    path = Path(audio_path)

    if not path.exists():
        raise FileNotFoundError(
            f"Audio not found: {path}"
        )

    print("\nLoading Whisper...")
    print("Model:", WHISPER_MODEL)

    whisper = WhisperModel(
        WHISPER_MODEL,
        device="cuda",
        compute_type="float16",
    )

    print("Decoding audio...")

    audio = decode_audio(
        str(path),
        sampling_rate=16000,
    )

    segments, info = whisper.transcribe(
        audio,
        beam_size=5,
        language="zh",
        vad_filter=True,
    )

    text = "".join(
        segment.text
        for segment in segments
    ).strip()

    print("\nWhisper transcript:")
    print(text)

    if not text:
        raise RuntimeError(
            "Whisper 沒有辨識到文字"
        )

    return text


# ============================================================
# Qwen Answer
# ============================================================

def answer_question(
    llm,
    question,
    max_tokens=256,
):

    print("\nSending question to Qwen...")

    system_prompt = (
        "你是一個汽車故障查修助手。"
        "請直接回答使用者的問題。"
        "回答要清楚、簡潔。"
        "如果你不知道答案，請明確說明不知道，"
        "不要捏造維修資訊。"
    )

    result = llm.create_chat_completion(
        messages=[
            {
                "role": "system",
                "content": system_prompt,
            },
            {
                "role": "user",
                "content": question,
            },
        ],
        temperature=0.0,
        max_tokens=max_tokens,
    )

    answer = (
        result["choices"][0]
        ["message"]
        ["content"]
        .strip()
    )

    return answer


# ============================================================
# Main
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description="Qwen answer-only test: no RAG"
    )

    parser.add_argument(
        "--text",
        default=None,
        help="直接輸入文字問題",
    )

    parser.add_argument(
        "--audio",
        default=None,
        help="輸入 WAV/音訊，先 Whisper 再讓 Qwen 回答",
    )

    parser.add_argument(
        "--max_tokens",
        type=int,
        default=256,
    )

    args = parser.parse_args()

    if bool(args.text) == bool(args.audio):
        raise RuntimeError(
            "請擇一使用 --text 或 --audio"
        )

    print("=" * 78)
    print("QWEN ANSWER ONLY TEST")
    print("=" * 78)

    print("RAG        : DISABLED")
    print("Cosine     : DISABLED")
    print("Projector  : DISABLED")
    print("Chunk DB   : DISABLED")

    # --------------------------------------------------------
    # Text
    # --------------------------------------------------------

    if args.text:

        mode = "TEXT"

        question = args.text

    # --------------------------------------------------------
    # Speech
    # --------------------------------------------------------

    else:

        mode = "SPEECH"

        question = speech_to_text(
            args.audio
        )

    # --------------------------------------------------------
    # Qwen
    # --------------------------------------------------------

    llm = load_qwen()

    print("\n" + "=" * 78)
    print("MODE:", mode)
    print("=" * 78)

    print("\nQuestion:")
    print(question)

    answer = answer_question(
        llm,
        question,
        max_tokens=args.max_tokens,
    )

    print("\n" + "=" * 78)
    print("QWEN ANSWER")
    print("=" * 78)
    print(answer)
    print("=" * 78)


if __name__ == "__main__":
    main()
