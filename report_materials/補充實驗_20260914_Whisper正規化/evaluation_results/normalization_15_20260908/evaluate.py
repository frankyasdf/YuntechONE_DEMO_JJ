"""Offline paired evaluation. Does not import main, CAN, HMI or executors."""
import os
os.environ['HF_HUB_OFFLINE']='1'
os.environ['TRANSFORMERS_OFFLINE']='1'
os.environ['PYTHONDONTWRITEBYTECODE']='1'
import sys,json,time,ast,re,hashlib,wave,argparse,statistics,unicodedata,csv
from pathlib import Path
BASE=Path('/home/nvidia/YuntechONE_DEMO_JJ')
DATA=Path('/home/nvidia/Downloads/Dataset_Maker_0702/Dataset_Maker')
OUT=BASE/'evaluation_results'/'normalization_15_20260908'
OUT.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(BASE))
def save(name,value):
 (OUT/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
def read(name):return json.loads((OUT/name).read_text(encoding='utf-8'))
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
records=[json.loads(x) for x in (DATA/'new0710/1203_window_all_down.json').read_text().splitlines() if x.strip()]
# Ground truth and scoring rules declared before seeing model outputs.
expected=[('window','open'),('window','close'),('sunroof','open'),('sunroof','close'),('meeting','open'),('meeting','close'),('meeting','close'),('meeting','open'),('meeting','open'),('sunroof','close'),('light','open'),('volume','increase'),('volume','mute'),('volume','decrease'),('window','open')]
def norm(t):
 try:
  from opencc import OpenCC
  t=OpenCC('s2t').convert(t)
 except ImportError:
  t=t.translate(str.maketrans({'开':'開','关':'關','闭':'閉','车':'車','启':'啟','调':'調','视':'視','讯':'訊','会':'會','议':'議','户':'戶','灯':'燈','音':'音'}))
 return re.sub(r'[^\w\u3400-\u9fff]','',unicodedata.normalize('NFKC',t)).lower()
def command(t):
 t=norm(t)
 objects=[('meeting',r'視訊會議|視頻會議|視訊通話|視頻通話'),('sunroof',r'天窗'),('window',r'車窗|窗戶|窗子'),('light',r'車燈|近燈|近光燈|頭燈'),('volume',r'音量|聲音|靜音')]
 hits=[k for k,pat in objects if re.search(pat,t)]
 if len(hits)!=1:return None
 obj=hits[0]
 # Reject explicit negation rather than treating "不要開啟" as open.
 if re.search(r'不要|別|不用|不必|無需|沒有|未能|無法',t):return None
 if obj=='volume':
  acts=[('increase',r'調高|提高|增加|加大|大聲|大一點'),('decrease',r'調低|降低|減少|減小|小聲|小一點'),('mute',r'關閉|關掉|靜音')]
 else:acts=[('open',r'開啟|打開|開車窗|開天窗|開窗|開車燈|啟動|開一下'),('close',r'關閉|關掉|關上|關車窗|關天窗|關窗|關車燈|結束|停止')]
 a=[k for k,pat in acts if re.search(pat,t)]
 return [obj,a[0]] if len(a)==1 else None
def dist(a,b):
 row=list(range(len(b)+1))
 for i,ca in enumerate(a,1):
  nxt=[i]
  for j,cb in enumerate(b,1):nxt.append(min(nxt[-1]+1,row[j]+1,row[j-1]+(ca!=cb)))
  row=nxt
 return row[-1]
def expected_skill(pair):
 obj,action=pair
 if obj=='meeting':return None
 skill={'window':'vehicle.window.all.set','sunroof':'vehicle.sunroof.set','light':'vehicle.light.low_beam.set','volume':'audio.volume.set'}[obj]
 return {'skill':skill,'arguments':{'enabled':True} if obj=='light' else {'action':action}}
def asr():
 from faster_whisper import WhisperModel
 # Load only the actual transcribe wrapper AST, never execute main imports.
 source=(BASE/'demov4.2_orin.py').read_text();tree=ast.parse(source)
 fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='transcribe_fast')
 env={'WhisperModel':WhisperModel};exec(compile(ast.Module(body=[fn],type_ignores=[]),'<isolated transcribe_fast>','exec'),env)
 started=time.perf_counter()
 model=WhisperModel(str(BASE/'Whisper_Models/faster-whisper-medium'),device='cuda',compute_type='int8_float16',num_workers=1,local_files_only=True)
 meta={'asr_load_seconds':time.perf_counter()-started,'whisper_model':'faster-whisper-medium','device':'cuda','compute_type':'int8_float16','language':'auto with production fallback','input':'original WAV, no additional denoising','reference':'existing JSON, not independently audio-verified','source_sha256':{'main':sha(BASE/'demov4.2_orin.py'),'classifier':sha(BASE/'llm_intent_classifier.py'),'registry':sha(BASE/'skill_registry.py')},'evaluation_script_sha256':sha(__file__)}
 save('metadata.json',meta)
 rows=[]
 for i,(r,gold) in enumerate(zip(records,expected),1):
  path=DATA/r['audio']['path']
  with wave.open(str(path)) as w:duration=w.getnframes()/w.getframerate()
  t=time.perf_counter();segments,info=env['transcribe_fast'](model,str(path));segs=list(segments);elapsed=time.perf_counter()-t
  text=''.join(s.text for s in segs).strip()
  item={'id':i,'file':str(path),'audio_sha256':sha(path),'reference':r['sentence'],'expected_command':gold,'expected_skill':expected_skill(gold),'seconds_audio':duration,'whisper_text':text,'whisper_seconds':elapsed,'whisper_language':getattr(info,'language',None),'segments':[{'text':s.text,'start':s.start,'end':s.end,'avg_logprob':s.avg_logprob} for s in segs]}
  rows.append(item);save('asr.json',rows)
  print('ASR',i,'REF',r['sentence'],'RAW',text,'SEC',round(elapsed,3),flush=True)
 print('ASR_DONE',flush=True)
def llm():
 from llm_intent_classifier import LLMIntentClassifier
 meta=read('metadata.json');t=time.perf_counter()
 classifier=LLMIntentClassifier(model_path='/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf',n_ctx=8192,n_gpu_layers=-1)
 meta['qwen_load_seconds']=time.perf_counter()-t;meta['qwen_n_ctx']=8192;meta['qwen_model']='Qwen3.5-2B-Q5_K_M.gguf';save('metadata.json',meta)
 rows=[]
 for item in read('asr.json'):
  t=time.perf_counter()
  try:
   decision=classifier.classify(item['whisper_text'],source_language='zh')
   item['decision']=decision;item['normalized_text']=decision.get('normalized_text','')
  except Exception as e:item['error']=str(e);item['normalized_text']='';item['decision']={}
  item['qwen_seconds']=time.perf_counter()-t;rows.append(item);save('paired.json',rows)
  print('QWEN',item['id'],'RAW',item['whisper_text'],'NORM',item['normalized_text'],'SKILLS',item['decision'].get('skills'),'SEC',round(item['qwen_seconds'],3),flush=True)
 print('QWEN_DONE',flush=True)
def score():
 rows=read('paired.json')
 for r in rows:
  r['before_command']=command(r['whisper_text']);r['after_command']=command(r['normalized_text'])
  r['before_correct']=r['before_command']==r['expected_command'];r['after_correct']=r['after_command']==r['expected_command']
  for label,key in [('before','whisper_text'),('after','normalized_text')]:
   r[label+'_edit_distance']=dist(norm(r['reference']),norm(r[key]));r[label+'_exact']=norm(r['reference'])==norm(r[key])
  r['reference_characters']=len(norm(r['reference']))
  skills=r['decision'].get('skills',[])
  extracted=[{'skill':v.get('skill'),'arguments':v.get('arguments',{})} for v in skills]
  r['skill_correct']=extracted==[r['expected_skill']] if r['expected_skill'] else None
 save('scored.json',rows)
 summary={'n':len(rows),'before_command_correct':sum(r['before_correct'] for r in rows),'after_command_correct':sum(r['after_correct'] for r in rows),'corrected_ids':[r['id'] for r in rows if not r['before_correct'] and r['after_correct']],'regressed_ids':[r['id'] for r in rows if r['before_correct'] and not r['after_correct']],'supported_n':sum(r['expected_skill'] is not None for r in rows),'supported_skill_correct':sum(r['skill_correct'] is True for r in rows),'unsupported_skill_emission_ids':[r['id'] for r in rows if r['expected_skill'] is None and r['decision'].get('skills')],'reference_characters':sum(r['reference_characters'] for r in rows)}
 for label in ['before','after']:
  summary[label+'_exact_correct']=sum(r[label+'_exact'] for r in rows)
  summary[label+'_cer']=sum(r[label+'_edit_distance'] for r in rows)/summary['reference_characters']
 for key in ['whisper_seconds','qwen_seconds']:
  values=[r[key] for r in rows];summary[key]={'mean':statistics.mean(values),'median':statistics.median(values),'min':min(values),'max':max(values),'first':values[0]}
 summary['command_accuracy_percentage_point_change']=100*(summary['after_command_correct']-summary['before_command_correct'])/len(rows)
 save('summary.json',summary)
 with (OUT/'逐筆結果.csv').open('w',encoding='utf-8-sig',newline='') as f:
  writer=csv.writer(f);writer.writerow(['編號','原標註','Whisper原文','Qwen正規化','原文命中','正規化命中','Whisper秒','Qwen秒','技能正確_不支援留空'])
  for r in rows:writer.writerow([r['id'],r['reference'],r['whisper_text'],r['normalized_text'],r['before_correct'],r['after_correct'],round(r['whisper_seconds'],4),round(r['qwen_seconds'],4),r['skill_correct'] if r['skill_correct'] is not None else ''])
 lines=['# 15 段中文錄音：正規化前後配對測試','','## 方法與限制','','- 參考答案為原資料集 JSON；未經獨立人工聽打確認。','- 同一段音訊僅做一次 Whisper 轉錄，將同一份原文交給目前 Qwen classifier。','- 對原文及 normalized_text 使用同一個預先定義的元件／動作同義詞評分器；不是所有自然語意的通用準確率。','- CER／整句一致率另外呈現；Qwen 可能改寫同義句，因此不能單靠字面一致率評價指令理解。','- 5 段視訊會議不在目前工具目錄，技能正確率分母另列。','- 未呼叫 Router 執行或任何 CAN／HMI／TTS；沒有實車執行測試。','- 單一說話者15筆、單次推論；未測噪音泛化與測試集獨立性。','- ASR與LLM分開載入，速度不代表正式整合程序端到端延遲。','','## 統計','','```json',json.dumps(summary,ensure_ascii=False,indent=2),'```','','## 逐筆結果','','|編號|標註|Whisper|Qwen 正規化|原文命中|正規化命中|','|---|---|---|---|---|---|']
 for r in rows:lines.append('|'+ '|'.join(str(x).replace('|','／').replace('\n',' ') for x in [r['id'],r['reference'],r['whisper_text'],r['normalized_text'],r['before_correct'],r['after_correct']])+'|')
 (OUT/'結果說明.md').write_text('\n'.join(lines),encoding='utf-8')
 print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('stage',choices=['asr','llm','score']);args=parser.parse_args();globals()[args.stage]()
