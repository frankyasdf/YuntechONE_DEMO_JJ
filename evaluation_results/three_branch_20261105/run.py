import os,sys,time,json,shutil,importlib.util,statistics
from pathlib import Path
ROOT=Path.cwd();sys.path.insert(0,str(ROOT))
os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
out=ROOT/'evaluation_results/three_branch_20261105'
from dual_language_tts import DualLanguageTTS
cases={'control':'請開啟天窗','repair':'OBC故障要怎麼檢查','conversation':'你好，請介紹一下你自己'}
tts=DualLanguageTTS(output_path=out/'temp.wav')
for k,v in cases.items():
 p=out/(k+'.wav')
 if not p.exists():shutil.copyfile(tts.synthesize(v,language='zh').output_path,p)
del tts
spec=importlib.util.spec_from_file_location('demo',ROOT/'demov4.2_orin.py');demo=importlib.util.module_from_spec(spec);spec.loader.exec_module(demo)
from vehicle_fault_rag_api import retrieve,RetrieveRequest,warmup
from repair_answer import generate_section_answers
from repair_generation import generate_structured_repair
from speech_frontend import SpeechFrontend
from faster_whisper import WhisperModel
from llm_intent_classifier import LLMIntentClassifier
from skill_router import SkillRouter
model=WhisperModel('Whisper_Models/faster-whisper-medium',device='cuda',compute_type='float16',num_workers=1,local_files_only=True)
llm=LLMIntentClassifier(model_path='/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf',n_ctx=8192,n_batch=512,n_ubatch=512,flash_attn=False)
fronts={b:SpeechFrontend(b) for b in ['wtl','whisper']};router=SkillRouter(min_confidence=.65)
warmup(semantic=False)
rows=[]
for i in range(4):
 for branch,prompt in cases.items():
  for backend in (['wtl','whisper'] if i%2==0 else ['whisper','wtl']):
   start=time.perf_counter();segments=fronts[backend].transcribe(model,llm.llm,str(out/(branch+'.wav')),llm_lock=demo.LLM_LOCK,transcribe_whisper=demo.transcribe_fast)
   text=''.join(s.text for s in segments).strip();a=time.perf_counter()
   decision=llm.classify(text,source_language='zh');b=time.perf_counter();reply='';mode='';actual='control' if decision.get('skills') else decision.get('intent')
   if decision.get('skills'):
    result=router.route(decision,confirmed=True,voiceprint_verified=True,dry_run=True);reply=str(result)
   elif decision.get('intent')=='repair':
    payload=retrieve(RetrieveRequest(question=decision.get('normalized_text') or text,original_question=text,e5_only=True,prefer_indexed_section=True))
    data=payload.model_dump() if hasattr(payload,'model_dump') else payload.dict()
    if not data['found']:raise RuntimeError(data)
    mode=data.get('mode');reply=data.get('direct_answer') or generate_section_answers(lambda msgs:generate_structured_repair(llm.llm,msgs,max_tokens=320),data,text)
   else:reply=llm.generate_conversation_reply(text,source_language='zh').get('answer')
   end=time.perf_counter();row=dict(run=i,branch=branch,backend=backend,prompt=prompt,transcript=text,actual=actual,asr_s=a-start,classify_s=b-a,branch_s=end-b,total_s=end-start,reply=reply,mode=mode)
   rows.append(row);(out/'runs.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2));print('RESULT '+json.dumps({k:v for k,v in row.items() if k!='reply'},ensure_ascii=False),flush=True)
summary=[dict(branch=k,backend=b,**{metric:statistics.mean(r[metric] for r in rows if r['run']>0 and r['branch']==k and r['backend']==b) for metric in ['asr_s','classify_s','branch_s','total_s']}) for k in cases for b in fronts]
(out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2));print(summary)
