"""Decode a Whisper encoder / projector speech sequence with the resident Qwen GGUF."""

from __future__ import annotations

import os
import time
from pathlib import Path

import llama_cpp.llama_cpp as llama_cpp
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from ctranslate2 import StorageView
from faster_whisper.audio import decode_audio
from safetensors.torch import load_file


WHISPER_DIM = 1024
QWEN_DIM = 2048
MAX_MEL_FRAMES = 3000
MAX_SPEECH_TOKENS = 512


class SpeechProjector(nn.Module):
    """Keep the architecture identical to the trained Rev2/Rev3 projector."""

    def __init__(self) -> None:
        super().__init__()
        self.pool_stride = 4
        self.norm = nn.LayerNorm(WHISPER_DIM)
        self.projector = nn.Sequential(
            nn.Linear(WHISPER_DIM, QWEN_DIM),
            nn.GELU(),
            nn.Linear(QWEN_DIM, QWEN_DIM),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = F.avg_pool1d(x.transpose(1, 2), self.pool_stride, self.pool_stride)
        return self.projector(self.norm(x.transpose(1, 2)))


class SpeechQwenDecoder:
    def __init__(self, projector_path: str | Path | None = None) -> None:
        path = Path(projector_path or os.getenv(
            "YUNTECH_SPEECH_PROJECTOR", "WTL_model/projector_best.safetensors"
        ))
        if not path.is_file():
            raise FileNotFoundError(f"找不到語音 Projector：{path}")
        self.device = torch.device(os.getenv("YUNTECH_SPEECH_PROJECTOR_DEVICE", "cpu"))
        self.projector = SpeechProjector()
        self.projector.load_state_dict(load_file(str(path), device="cpu"), strict=True)
        self.projector.eval().to(self.device)

    @torch.inference_mode()
    def _project_audio(self, whisper, audio_path: str | Path) -> np.ndarray:
        self.last_timing = {}
        started = time.perf_counter()
        audio = decode_audio(str(audio_path), sampling_rate=16000)
        mel = np.asarray(whisper.feature_extractor(audio), dtype=np.float32)
        if mel.ndim != 2 or mel.shape[0] != 80:
            raise RuntimeError(f"Whisper mel shape 錯誤：{mel.shape}")
        used_frames = min(mel.shape[1], MAX_MEL_FRAMES)
        mel = mel[:, :MAX_MEL_FRAMES]
        if mel.shape[1] < MAX_MEL_FRAMES:
            mel = np.pad(mel, ((0, 0), (0, MAX_MEL_FRAMES - mel.shape[1])))
        mel = np.ascontiguousarray(mel[None], dtype=np.float32)
        preprocessed = time.perf_counter()
        encoded = np.asarray(whisper.model.encode(StorageView.from_array(mel), to_cpu=True))
        encoded_at = time.perf_counter()
        valid_frames = min((used_frames + 1) // 2, encoded.shape[1], 1500)
        features = np.ascontiguousarray(encoded[0, :valid_frames], dtype=np.float32)
        if features.ndim != 2 or features.shape[1] != WHISPER_DIM:
            raise RuntimeError(f"Whisper encoder shape 錯誤：{features.shape}")
        projected = self.projector(torch.from_numpy(features)[None].to(self.device))[0]
        result = np.ascontiguousarray(
            projected[:MAX_SPEECH_TOKENS].float().cpu().numpy(), dtype=np.float32
        )

        finished = time.perf_counter()
        self.last_timing.update(preprocess_s=preprocessed-started, encoder_s=encoded_at-preprocessed, projector_s=finished-encoded_at)
        return result

    def transcribe(self, whisper, llm, audio_path: str | Path, *, max_new_tokens: int = 64) -> str:
        """Use Qwen to decode speech embeddings to text; never use Qwen as a RAG embedder."""
        projected = self._project_audio(whisper, audio_path)
        qwen_started = time.perf_counter()
        n_speech = len(projected)
        if not n_speech:
            return ""
        if n_speech + max_new_tokens + 8 > llm.n_ctx:
            raise RuntimeError("Qwen context 不足以解碼語音")

        model = llm.model
        ctx = model._ctx.ctx
        vocab = llama_cpp.llama_model_get_vocab(model.model)
        generated: list[int] = []
        sampler = None
        token_batch = None
        # This model also serves tool classification and fault answers. Serialize
        # low-level llama_decode with LocalQwenLLM's high-level calls.
        with llm._lock:
            model.reset()
            llama_cpp.llama_memory_clear(llama_cpp.llama_get_memory(ctx), True)
            try:
                batch_size = min(int(model.n_batch), n_speech)
                for start in range(0, n_speech, batch_size):
                    chunk = projected[start:start + batch_size]
                    batch = llama_cpp.llama_batch_init(len(chunk), QWEN_DIM, 1)
                    try:
                        if not batch.embd:
                            raise RuntimeError("llama_batch_init 無法配置語音 embedding")
                        array = np.ctypeslib.as_array(
                            batch.embd, shape=(len(chunk) * QWEN_DIM,)
                        )
                        array[:] = chunk.reshape(-1)
                        for i in range(len(chunk)):
                            batch.pos[i] = start + i
                            batch.n_seq_id[i] = 1
                            batch.seq_id[i][0] = 0
                            batch.logits[i] = int(start + i == n_speech - 1)
                        batch.n_tokens = len(chunk)
                        rc = llama_cpp.llama_decode(ctx, batch)
                        if rc != 0:
                            raise RuntimeError(f"Qwen 語音 prefill 失敗：{rc}")
                    finally:
                        llama_cpp.llama_batch_free(batch)
                llama_cpp.llama_synchronize(ctx)

                prefilled = time.perf_counter()
                sampler = llama_cpp.llama_sampler_chain_init(
                    llama_cpp.llama_sampler_chain_default_params()
                )
                llama_cpp.llama_sampler_chain_add(
                    sampler, llama_cpp.llama_sampler_init_greedy()
                )
                token_id = int(llama_cpp.llama_sampler_sample(sampler, ctx, -1))
                token_batch = llama_cpp.llama_batch_init(1, 0, 1)
                for _ in range(max_new_tokens):
                    if llama_cpp.llama_vocab_is_eog(vocab, token_id):
                        break
                    generated.append(token_id)
                    token_batch.n_tokens = 1
                    token_batch.token[0] = token_id
                    token_batch.pos[0] = n_speech + len(generated) - 1
                    token_batch.n_seq_id[0] = 1
                    token_batch.seq_id[0][0] = 0
                    token_batch.logits[0] = 1
                    rc = llama_cpp.llama_decode(ctx, token_batch)
                    if rc != 0:
                        raise RuntimeError(f"Qwen 語音解碼失敗：{rc}")
                    token_id = int(llama_cpp.llama_sampler_sample(sampler, ctx, -1))
                llama_cpp.llama_synchronize(ctx)
                self.last_timing.update(qwen_prefill_s=prefilled-qwen_started, qwen_generate_s=time.perf_counter()-prefilled, output_tokens=len(generated))
                return model.detokenize(generated, special=False).decode(
                    "utf-8", errors="replace"
                ).strip()
            finally:
                if token_batch is not None:
                    llama_cpp.llama_batch_free(token_batch)
                if sampler is not None:
                    llama_cpp.llama_sampler_free(sampler)
                llama_cpp.llama_memory_clear(llama_cpp.llama_get_memory(ctx), True)
                model.reset()
                self.last_timing["qwen_s"] = time.perf_counter()-qwen_started
