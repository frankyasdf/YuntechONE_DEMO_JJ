#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test Qwen-aligned RAG projector for text/speech retrieval."""
import argparse, gc, time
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

WHISPER_MODEL = "./Whisper_Models/faster-whisper-medium"
PROJECTOR_PATH = "./WTL_embedding_model/projector_rag_best.safetensors"
GGUF_MODEL = "/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf"
CHUNK_DB = "./RAG/qwen_chunk_embeddings.pt"
WHISPER_DIM, QWEN_DIM, POOL_STRIDE = 1024, 2048, 4

class SpeechProjector(nn.Module):
    def __init__(self):
        super().__init__()
        self.norm = nn.LayerNorm(WHISPER_DIM)
        self.projector = nn.Sequential(
            nn.Linear(WHISPER_DIM, QWEN_DIM), nn.GELU(),
            nn.Linear(QWEN_DIM, QWEN_DIM))
    def forward(self, x):
        return self.projector(self.norm(x))

def load_projector():
    p = Path(PROJECTOR_PATH)
    if not p.exists(): raise FileNotFoundError(f"Projector not found: {p}")
    m = SpeechProjector()
    m.load_state_dict(load_file(str(p), device="cpu"), strict=True)
    m.cuda().eval()
    print("RAG projector loaded:", p)
    return m

def whisper_feature(audio):
    print("\nLoading Whisper...", WHISPER_MODEL)
    w = WhisperModel(WHISPER_MODEL, device="cuda", compute_type="float16")
    wav = decode_audio(str(audio), sampling_rate=16000)
    t0 = time.perf_counter()
    mel = w.feature_extractor(wav)
    if torch.is_tensor(mel): mel = mel.detach().cpu().numpy()
    mel = np.asarray(mel, dtype=np.float32)
    if mel.ndim == 2: mel = mel[None]
    enc = np.asarray(w.model.encode(StorageView.from_array(np.ascontiguousarray(mel)), to_cpu=True))
    feat = torch.tensor(enc[0], dtype=torch.float32)
    if feat.shape[-1] != WHISPER_DIM: raise RuntimeError(f"Whisper dim {feat.shape[-1]} != {WHISPER_DIM}")
    sec = time.perf_counter()-t0
    print("Whisper feature:", tuple(feat.shape), f"{sec*1000:.1f} ms")
    del w; gc.collect(); torch.cuda.empty_cache()
    return feat, sec

def speech_embedding(audio):
    feat, whisper_sec = whisper_feature(audio)
    proj = load_projector()
    with torch.no_grad():
        x = feat.cuda()
        # Must exactly match RAG training: AvgPool stride 4 BEFORE projector.
        x = x.transpose(0,1).unsqueeze(0)       # [1,1024,T]
        x = F.avg_pool1d(x, kernel_size=POOL_STRIDE, stride=POOL_STRIDE)
        x = x.transpose(1,2)                    # [1,T2,1024]
        x = proj(x)                             # [1,T2,2048]
        x = x.mean(dim=1)                       # [1,2048]
        x = F.normalize(x, p=2, dim=-1)[0].float().cpu()
    print("Speech vector:", tuple(x.shape))
    del proj; torch.cuda.empty_cache()
    return x, whisper_sec

def text_embedding(llm, text):
    t0=time.perf_counter()
    r=llm.create_embedding(text)
    v=torch.tensor(r["data"][0]["embedding"], dtype=torch.float32)
    if v.ndim==2: v=v.mean(0)
    if v.ndim!=1 or v.shape[0]!=QWEN_DIM: raise RuntimeError(f"Text embedding shape: {tuple(v.shape)}")
    v=F.normalize(v,p=2,dim=0)
    print("Text vector:", tuple(v.shape), f"{(time.perf_counter()-t0)*1000:.1f} ms")
    return v

def load_db():
    db=torch.load(CHUNK_DB,map_location="cpu",weights_only=False)
    emb=db["embeddings"].float(); docs=db["documents"]
    if emb.ndim!=2 or emb.shape[1]!=QWEN_DIM: raise RuntimeError(f"DB shape {tuple(emb.shape)}; expected [N,{QWEN_DIM}]")
    if len(docs)!=emb.shape[0]: raise RuntimeError("DB documents/embeddings count mismatch")
    emb=F.normalize(emb,p=2,dim=1)
    print("RAG database:", tuple(emb.shape))
    return emb,docs

def doc_text(d): return d.get("text",d.get("content","")) if isinstance(d,dict) else str(d)

def retrieve(q, emb, docs, topk=5, show_all=False):
    q=F.normalize(q.float(),p=2,dim=0)
    t0=time.perf_counter(); scores=emb@q; sec=time.perf_counter()-t0
    vals,idx=torch.sort(scores,descending=True)
    n=len(idx) if show_all else min(topk,len(idx))
    print("\n"+"="*78+"\nTOP RETRIEVAL RESULTS\n"+"="*78)
    for rank in range(n):
        i=idx[rank].item(); d=docs[i]
        print(f"\n[{rank+1}] cosine={vals[rank].item():.6f} index={i}")
        print(doc_text(d)[:2000])
    print(f"\nRetrieval time: {sec*1000:.3f} ms")
    return sec

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--audio"); ap.add_argument("--text")
    ap.add_argument("--topk",type=int,default=5); ap.add_argument("--show_all",action="store_true")
    a=ap.parse_args()
    if bool(a.audio)==bool(a.text): raise RuntimeError("請擇一輸入 --audio 或 --text")
    print("="*78+"\nQWEN RAG PROJECTOR TEST\n"+"="*78)
    emb,docs=load_db()
    if a.text:
        print("\nMODE: TEXT\nLoading Qwen GGUF...")
        llm=Llama(model_path=GGUF_MODEL,embedding=True,n_ctx=2048,n_gpu_layers=-1,verbose=False)
        retrieve(text_embedding(llm,a.text),emb,docs,a.topk,a.show_all)
    else:
        print("\nMODE: SPEECH")
        p=Path(a.audio)
        if not p.exists(): raise FileNotFoundError(p)
        q,ws=speech_embedding(str(p)); rs=retrieve(q,emb,docs,a.topk,a.show_all)
        print("\n"+"="*78+f"\nWhisper Encoder : {ws*1000:.1f} ms\nRAG retrieval   : {rs*1000:.3f} ms\nQwen Transformer: NOT USED\n"+"="*78)
if __name__=="__main__": main()
