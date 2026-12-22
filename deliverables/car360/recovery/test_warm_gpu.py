"""Offline semantic warmup and real GPU smoke test. No CAN, microphone or HTTP server."""
import os
import subprocess
import sys
from pathlib import Path
import time
root = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(root))
os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_PROGRESS_BARS="1")
import vehicle_fault_rag_api as rag
import psutil

def memory_mib():
    return psutil.virtual_memory().available//2**20, psutil.swap_memory().free//2**20

def stats(label):
    import torch
    print(label, 'available,swap_free MiB', memory_mib(),
          'torch allocated/reserved MiB', torch.cuda.memory_allocated()//2**20,
          torch.cuda.memory_reserved()//2**20, flush=True)

def run():
    trim = rag._trim_warmup_heap
    def measure_trim():
        stats('before trim')
        trim()
        stats('after trim')
    rag._trim_warmup_heap = measure_trim
    t = time.monotonic()
    assert rag.warmup(semantic=True)['semantic']
    print('Full warmup seconds:', round(time.monotonic()-t,2),flush=True)
    searcher = rag.get_engine()._searcher
    models = searcher.model, searcher.reranker
    assert all(m is not None for m in models)
    print('Loaded E5 and Reranker',searcher.device,searcher.reranker_device,flush=True)
    assert searcher.device == searcher.reranker_device == 'cuda'
    assert memory_mib()[0] > 1024, 'Insufficient memory for isolated Qt test'
    subprocess.run([sys.executable, str(Path(__file__).with_name('test_display.py')), '--gpu','--smoke'],check=True, timeout=45)
    t = time.monotonic()
    rag.get_engine().retrieve("電池組溫度過高", mode="detail")
    print('First detail query after warmup:',round(time.monotonic()-t,2),'s',flush=True)
    assert searcher.model is models[0] and searcher.reranker is models[1]
    stats('query')
    print('PASS: Both retrieval models stayed resident through GPU display test',flush=True)

if __name__ == '__main__':
    run()
