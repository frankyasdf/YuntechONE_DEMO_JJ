import os,sys,time,json,statistics,hashlib
from pathlib import Path
ROOT=Path.cwd();sys.path.insert(0,str(ROOT))
os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
from faster_whisper import WhisperModel
from llm_intent_classifier import LLMIntentClassifier
out=ROOT/'evaluation_results/wtl_stages_20261105'
source=(ROOT/'speech_qwen_decoder.py').read_text()
code=source.replace('import os\n','import os\nimport time\n')
code=code.replace('        audio = decode_audio', '        self.last_timing = {}\n        started = time.perf_counter()\n        audio = decode_audio')
code=code.replace('        encoded = np.asarray', '        preprocessed = time.perf_counter()\n        encoded = np.asarray')
code=code.replace('        valid_frames =', '        encoded_at = time.perf_counter()\n        valid_frames =')
code=code.replace('        return np.ascontiguousarray(\n            projected', '        result = np.ascontiguousarray(\n            projected')
code=code.replace('    def transcribe(', '        finished = time.perf_counter()\n        self.last_timing.update(preprocess_s=preprocessed-started, encoder_s=encoded_at-preprocessed, projector_s=finished-encoded_at)\n        return result\n\n    def transcribe(')
code=code.replace('        n_speech = len(projected)', '        qwen_started = time.perf_counter()\n        n_speech = len(projected)')
code=code.replace('                sampler = llama_cpp.llama_sampler_chain_init(', '                prefilled = time.perf_counter()\n                sampler = llama_cpp.llama_sampler_chain_init(')
code=code.replace('                return model.detokenize', '                self.last_timing.update(qwen_prefill_s=prefilled-qwen_started, qwen_generate_s=time.perf_counter()-prefilled, output_tokens=len(generated))\n                return model.detokenize')
code=code.replace('                model.reset()\n','                model.reset()\n                self.last_timing["qwen_s"] = time.perf_counter()-qwen_started\n')
(out/'instrumented_decoder.py').write_text(code)
ns={};exec(compile(code,str(out/'instrumented_decoder.py'),'exec'),ns)
model=WhisperModel('Whisper_Models/faster-whisper-medium',device='cuda',compute_type='float16',num_workers=1,local_files_only=True)
llm=LLMIntentClassifier(model_path='/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf',n_ctx=8192,n_batch=512,n_ubatch=512,flash_attn=False)
decoder=ns['SpeechQwenDecoder']()
cases={'control':ROOT/'evaluation_results/three_branch_20261105/control.wav','repair':ROOT/'evaluation_results/three_branch_20261105/repair_retry/repair.wav','conversation':ROOT/'evaluation_results/three_branch_20261105/conversation.wav'}
rows=[]
for run in range(4):
 for branch,path in cases.items():
  started=time.perf_counter();text=decoder.transcribe(model,llm.llm,path,max_new_tokens=64);elapsed=time.perf_counter()-started
  row=dict(run=run,branch=branch,transcript=text,total_s=elapsed,**decoder.last_timing)
  rows.append(row);(out/'runs.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2));print(json.dumps(row,ensure_ascii=False),flush=True)
summary=[]
for branch in cases:
 r=[v for v in rows if v['run']>0 and v['branch']==branch]
 summary.append(dict(branch=branch,**{k:statistics.mean(v[k] for v in r) for k in r[0] if k not in ['run','branch','transcript']}))
(out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
(out/'metadata.json').write_text(json.dumps(dict(source_sha256=hashlib.sha256(source.encode()).hexdigest(),projector_device=str(decoder.device),note='One warmup and three measured runs per audio. Encoder includes to_cpu transfer; projector includes feature slicing and numpy conversion. Qwen includes prefill, generation and cleanup. No classification or answer generation.'),indent=2))
