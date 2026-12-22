"""Real Qwen + dry-run Router regression; reuse identical archived ASR inputs."""
import csv
import hashlib
import importlib.util
import json
import sys
import time
from pathlib import Path

OUT=Path(__file__).resolve().parent
BASE=OUT.parent.parent
OLD=BASE/'evaluation_results/normalization_nearsound100_tts_20260912'
sys.path.insert(0,str(BASE))
from llm_intent_classifier import LLMIntentClassifier
from skill_router import SkillRouter
spec=importlib.util.spec_from_file_location('evaluation',OLD/'evaluate.py')
evaluation=importlib.util.module_from_spec(spec);spec.loader.exec_module(evaluation)
m=evaluation.m
def save(name,value):
    temp=OUT/(name+'.tmp');temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(OUT/name)
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def emitted(d):return [{'skill':x['skill'],'arguments':x.get('arguments',{})} for x in d.get('skills',[])]
def check(decision,expected):return emitted(decision)==[expected]

def main():
    old=json.loads((OLD/'scored.json').read_text())
    meta={'started':time.strftime('%Y-%m-%dT%H:%M:%S%z'),
          'input':'unchanged archived Whisper strings; no new TTS/ASR; no CAN execution; authorized voiceprint state simulated only for dry-run routing',
          'evaluation':'strict original expected skill and text matcher, no post-hoc acceptance relaxation',
          'classifier_before_sha256':sha(OUT/'llm_intent_classifier.before.py'),
          'classifier_after_sha256':sha(BASE/'llm_intent_classifier.py'),
          'original_scored_sha256':sha(OLD/'scored.json'),
          'model':'/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf','n_ctx':8192,
          'scope':'development regression set; previously observed samples, not held-out generalization'}
    save('metadata.json',meta)
    started=time.perf_counter()
    classifier=LLMIntentClassifier(model_path=meta['model'],n_ctx=8192,n_gpu_layers=-1)
    meta['load_seconds']=time.perf_counter()-started;save('metadata.json',meta)
    router=SkillRouter()
    cases=[('請把靜音開啟',m.skill('audio.volume.set','mute')),
           ('請幫我開啟靜燈',m.skill('vehicle.light.low_beam.set',True,'enabled')),
           ('麻煩你開啟靜音',m.skill('audio.volume.set','mute')),
           ('请把静音开启',m.skill('audio.volume.set','mute')),
           ('請把靜音關閉',m.skill('audio.volume.set','unmute')),
           ('請幫我取消靜音',m.skill('audio.volume.set','unmute')),
           ('请把镜灯关闭',m.skill('vehicle.light.low_beam.set',False,'enabled')),
           ('現在幫我開啟緊燈',m.skill('vehicle.light.low_beam.set',True,'enabled'))]
    smoke=[]
    for text,expected in cases:
        t=time.perf_counter();decision=classifier.classify(text,source_language='zh')
        unverified=router.route(decision,dry_run=True)
        route=router.route(decision,dry_run=True,voiceprint_verified=True)
        ok=check(decision,expected) and m.command(decision['normalized_text'])==expected and route.status=='dry_run_ready'
        smoke.append({'text':text,'expected':expected,'decision':decision,'route':route.to_dict(),'unverified_route':unverified.to_dict(),'seconds':time.perf_counter()-t,'passed':ok})
        save('reported_cases.json',smoke)
        print('SMOKE',text,decision['normalized_text'],emitted(decision),route.status,ok,flush=True)
    if not all(r['passed'] for r in smoke):raise RuntimeError('Reported-case regression failed; do not proceed to batch.')
    results=[]
    for row in old:
        t=time.perf_counter()
        try:decision=classifier.classify(row['whisper_text'],source_language='zh');error=None
        except Exception as e:decision={'skills':[],'normalized_text':''};error=repr(e)
        elapsed=time.perf_counter()-t
        route=router.route(decision,dry_run=True,voiceprint_verified=True)
        result=dict(row,previous_decision=row['decision'],previous_normalized_text=row['normalized_text'],
                    previous_after_correct=row['after_correct'],previous_skill_correct=row['skill_correct'],
                    decision=decision,normalized_text=decision['normalized_text'],qwen_seconds=elapsed,
                    after_correct=m.command(decision['normalized_text'])==row['expected_skill'],
                    skill_correct=not error and check(decision,row['expected_skill']),
                    predicted_skills=emitted(decision),route_status=route.status,route_approved=route.approved,
                    error=error)
        results.append(result);save('scored.json',results)
        print('RETEST',len(results),'/200',row['id'],result['normalized_text'],result['predicted_skills'],flush=True)
    summary={'n':len(results),'smoke_passed':sum(r['passed'] for r in smoke),'groups':{}}
    for group in ['clean','near_sound']:
        rr=[r for r in results if r['group']==group]
        summary['groups'][group]={'n':len(rr),'asr_correct':sum(r['before_correct'] for r in rr),
            'previous_normalized_correct':sum(r['previous_after_correct'] for r in rr),
            'normalized_correct':sum(r['after_correct'] for r in rr),
            'previous_skill_correct':sum(r['previous_skill_correct'] for r in rr),
            'skill_correct':sum(r['skill_correct'] for r in rr),
            'newly_fixed_text_ids':[r['id'] for r in rr if not r['previous_after_correct'] and r['after_correct']],
            'newly_broken_text_ids':[r['id'] for r in rr if r['previous_after_correct'] and not r['after_correct']],
            'newly_broken_skill_ids':[r['id'] for r in rr if r['previous_skill_correct'] and not r['skill_correct']]}
    summary['errors']=[r['id'] for r in results if r['error']]
    summary['qwen_seconds']=m.timing([r['qwen_seconds'] for r in results])
    summary['explicit_source_corrections']=sum(r['decision'].get('_intent_override')=='explicit_audio_or_low_beam_command' for r in results)
    save('summary.json',summary)
    fields=['id','group','whisper_text','previous_normalized_text','normalized_text','previous_after_correct','after_correct','previous_skill_correct','skill_correct','predicted_skills','route_status','qwen_seconds']
    with (OUT/'修正前後逐筆比較.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader()
        for row in results:w.writerow({k:json.dumps(row[k],ensure_ascii=False) if isinstance(row[k],(list,dict)) else row[k] for k in fields})
    assert sha(BASE/'llm_intent_classifier.py')==meta['classifier_after_sha256']
    print('DONE',json.dumps(summary,ensure_ascii=False),flush=True)

if __name__=='__main__':main()
