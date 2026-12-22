import os,sys,time,json,statistics,importlib.util,subprocess,atexit,wave,hashlib
from pathlib import Path
ROOT=Path.cwd();sys.path.insert(0,str(ROOT));out=ROOT/'evaluation_results/full_comparison_20261105'
os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',YUNTECH_FAULT_RAG_URL='http://127.0.0.1:18019/api/retrieve',YUNTECH_REAL_EXECUTION='0')
server_log=open(out/'rag.log','w');server=subprocess.Popen([sys.executable,'-m','uvicorn','vehicle_fault_rag_api:app','--host','127.0.0.1','--port','18019','--log-level','warning'],stdout=server_log,stderr=subprocess.STDOUT)
def cleanup():
 server.terminate()
 try:server.wait(timeout=10)
 except subprocess.TimeoutExpired:server.kill();server.wait()
 server_log.close()
atexit.register(cleanup)
spec=importlib.util.spec_from_file_location('demo',ROOT/'demov4.2_orin.py');demo=importlib.util.module_from_spec(spec);spec.loader.exec_module(demo)
from speech_frontend import SpeechFrontend
from faster_whisper import WhisperModel
from llm_intent_classifier import LLMIntentClassifier
from skill_router import SkillRouter
from repair_answer import generate_section_answers
from repair_generation import generate_structured_repair
# Identical decoder with timestamps at preprocessing, synchronized encoder output,
# CPU projector output, synchronized Qwen prefill/generation and final cleanup.
ns={};code=(ROOT/'evaluation_results/wtl_stages_20261105/instrumented_decoder.py').read_text();exec(compile(code,'instrumented_decoder.py','exec'),ns)
model=WhisperModel('Whisper_Models/faster-whisper-medium',device='cuda',compute_type='float16',num_workers=1,local_files_only=True)
classifier=LLMIntentClassifier(model_path='/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf',n_ctx=8192,n_batch=512,n_ubatch=512,flash_attn=False)
fronts={b:SpeechFrontend(b) for b in ['wtl','whisper']};fronts['wtl'].decoder=ns['SpeechQwenDecoder']();router=SkillRouter(min_confidence=.65)
demo.warmup_repair_retrieval()
base=ROOT/'evaluation_results/three_branch_20261105'
cases={'control':('請開啟天窗',base/'control.wav'),'repair':('電動車無法充電，要怎麼檢查',base/'repair_retry/repair.wav'),'conversation':('你好，請介紹一下你自己',base/'conversation.wav')}
manifest=[]
for branch,(prompt,path) in cases.items():
 with wave.open(str(path)) as f:duration=f.getnframes()/f.getframerate()
 manifest.append(dict(branch=branch,prompt=prompt,path=str(path),audio_s=duration,sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
(out/'audio.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
rows=[]
for run in range(4):
 for branch,(prompt,path) in cases.items():
  for backend in (['wtl','whisper'] if run%2==0 else ['whisper','wtl']):
   start=time.perf_counter();front=fronts[backend]
   segments=front.transcribe(model,classifier.llm,str(path),llm_lock=demo.LLM_LOCK,transcribe_whisper=demo.transcribe_fast)
   text=''.join(s.text for s in segments).strip();asr_end=time.perf_counter()
   stages=dict(front.decoder.last_timing) if backend=='wtl' else {}
   decision=classifier.classify(text,source_language='zh');classify_end=time.perf_counter()
   actual='control' if decision.get('skills') else ('repair' if decision.get('intent')=='repair' else 'conversation')
   retrieval_s=0.;answer_s=0.;router_s=0.;answer_metrics=None;reply='';mode='';routes=[]
   if decision.get('skills'):
    t=time.perf_counter();result=router.route(decision,confirmed=True,voiceprint_verified=True,dry_run=True);router_s=time.perf_counter()-t
    routes=result.routes;reply=decision.get('assistant_response');mode=result.status
   elif decision.get('intent')=='repair':
    t=time.perf_counter();messages,sources,grounding=demo.retrieve_vehicle_fault_messages(decision.get('normalized_text') or text,original_question=text,e5_only=True,prefer_indexed_section=True);retrieval_s=time.perf_counter()-t
    mode=grounding.get('mode');t=time.perf_counter()
    if grounding.get('direct_answer'):reply=grounding['direct_answer']
    else:reply=generate_section_answers(lambda msgs:generate_structured_repair(classifier.llm,msgs,max_tokens=320),grounding,text)
    answer_s=time.perf_counter()-t
   else:
    t=time.perf_counter();result=classifier.generate_conversation_reply(text,source_language='zh');answer_s=time.perf_counter()-t
    reply=result.get('answer');answer_metrics={k:result.get(k) for k in ['usage','elapsed_seconds','tokens_per_second']}
   end=time.perf_counter()
   row=dict(run=run,warmup=run==0,branch=branch,backend=backend,prompt=prompt,transcript=text,actual_branch=actual,asr_s=asr_end-start,wtl_stages=stages,classify_s=classify_end-asr_end,classify_metrics=decision.get('_llm'),retrieval_s=retrieval_s,answer_s=answer_s,router_s=router_s,branch_s=end-classify_end,total_s=end-start,answer_metrics=answer_metrics,reply=reply,mode=mode,routes=routes,decision=decision)
   rows.append(row);(out/'runs.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in row.items() if k not in ['reply','decision','routes']},ensure_ascii=False),flush=True)
summary=[]
for branch in cases:
 for backend in fronts:
  rs=[r for r in rows if r['run']>0 and r['branch']==branch and r['backend']==backend]
  assert all(r['actual_branch']==branch for r in rs),(branch,backend,'wrong branch')
  result=dict(branch=branch,backend=backend,**{k:statistics.mean(r[k] for r in rs) for k in ['asr_s','classify_s','retrieval_s','answer_s','router_s','branch_s','total_s']})
  for stage in ['classify','answer']:
   ms=[r[stage+'_metrics'] for r in rs if r[stage+'_metrics']]
   result[stage+'_tokens_per_second']=sum(m['usage']['completion_tokens'] for m in ms)/sum(m['elapsed_seconds'] for m in ms) if ms else None
   result[stage+'_mean_output_tokens']=statistics.mean(m['usage']['completion_tokens'] for m in ms) if ms else None
  result['wtl_stages']={k:statistics.mean(r['wtl_stages'][k] for r in rs) for k in rs[0]['wtl_stages']}
  result['transcripts']=list(dict.fromkeys(r['transcript'] for r in rs));result['modes']=list(dict.fromkeys(r['mode'] for r in rs))
  summary.append(result)
(out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2));print('FINISHED',flush=True)
