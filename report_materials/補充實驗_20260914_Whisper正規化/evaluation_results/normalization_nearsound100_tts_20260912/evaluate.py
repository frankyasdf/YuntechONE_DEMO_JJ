"""Intentionally mispronounced/near-sound TTS paired with intended commands."""
import importlib.util
import json
import sys
import time
from pathlib import Path

OUT = Path(__file__).resolve().parent
BASELINE = OUT.parent/'normalization_tts_20260912'
spec = importlib.util.spec_from_file_location('baseline_eval', BASELINE/'evaluate.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
m.OUT = OUT
sys.path.insert(0,str(BASELINE))
from score_canonical import normalized
m.norm = normalized

def dataset():
    # Freeze intended meaning and TTS surface separately, before any new inference.
    pairs = [
        ('幫我打開車窗。','幫我打開車匡。','vehicle.window.all.set','open','action'),
        ('幫我關閉車窗。','幫我關閉車匡。','vehicle.window.all.set','close','action'),
        ('幫我打開左邊車窗。','幫我打開左邊車匡。','vehicle.window.left.set','open','action'),
        ('幫我關閉左邊車窗。','幫我關閉左邊車匡。','vehicle.window.left.set','close','action'),
        ('幫我打開右邊車窗。','幫我打開右邊車匡。','vehicle.window.right.set','open','action'),
        ('幫我關閉右邊車窗。','幫我關閉右邊車匡。','vehicle.window.right.set','close','action'),
        ('幫我打開天窗。','幫我打開天創。','vehicle.sunroof.set','open','action'),
        ('幫我關閉天窗。','幫我關閉天創。','vehicle.sunroof.set','close','action'),
        ('幫我開啟近燈。','幫我開啟鏡登。','vehicle.light.low_beam.set',True,'enabled'),
        ('幫我關閉近燈。','幫我關閉鏡登。','vehicle.light.low_beam.set',False,'enabled'),
        ('幫我開啟遠燈。','幫我開啟圓燈。','vehicle.light.high_beam.set',True,'enabled'),
        ('幫我關閉遠燈。','幫我關閉圓燈。','vehicle.light.high_beam.set',False,'enabled'),
        ('幫我調高音量。','幫我調高銀兩。','audio.volume.set','increase','action'),
        ('幫我調低音量。','幫我調低銀兩。','audio.volume.set','decrease','action'),
        ('幫我開啟靜音。','幫我開啟近音。','audio.volume.set','mute','action'),
        ('幫我取消靜音。','幫我取消近音。','audio.volume.set','unmute','action'),
        ('幫我打開冷氣。','幫我打開冷記。','climate.ac.set','on','action'),
        ('幫我關閉冷氣。','幫我關閉冷記。','climate.ac.set','off','action'),
        ('幫我調高風量。','幫我調高分量。','climate.fan.set','increase','action'),
        ('幫我調低風量。','幫我調低分量。','climate.fan.set','decrease','action'),
    ]
    expanded = []
    for intent_index, (clean, near, name, value, key) in enumerate(pairs, 1):
        clean_core, near_core = clean.removeprefix('幫我').rstrip('。'), near.removeprefix('幫我').rstrip('。')
        templates = [lambda t: '幫我'+t+'。', lambda t: '請幫我'+t+'。',
                     lambda t: '麻煩你'+t+'。', lambda t: '現在幫我'+t+'。',
                     lambda t: '請把'+t[2:]+t[:2]+'。']
        for variant, template in enumerate(templates, 1):
            expanded.append((template(clean_core), template(near_core), name, value, key, intent_index, variant))
    rows = []
    for i, (clean, near, name, value, key, intent_index, variant) in enumerate(expanded,1):
        items = [('clean',clean),('near_sound',near)]
        if i % 2 == 0:
            items.reverse()
        for condition, spoken in items:
            rid = f'P{i:02d}_{condition}'
            rows.append({'id':rid,'pair_id':f'P{i:02d}','group':condition,
                         'reference':spoken,'intended_reference':clean,'intent_index':intent_index,'variant':variant,
                         'expected_skill':m.skill(name,value,key),
                         'audio_file':f'audio/{rid}.wav'})
    return rows

def prepare():
    if (OUT/'manifest.json').exists():
        raise RuntimeError('Manifest exists; do not overwrite.')
    rows = dataset()
    assert len(rows)==200
    assert len({r['reference'] for r in rows})==200
    for r in rows:
        assert m.command(r['intended_reference'])==r['expected_skill'],r
        assert (r['reference']==r['intended_reference']) == (r['group']=='clean')
    m.save('manifest.json',rows)
    meta = json.loads((BASELINE/'metadata.json').read_text())
    for key in ['tts_load_seconds','asr_load_seconds','qwen_load_seconds']:
        meta.pop(key,None)
    meta.update(created_local=time.strftime('%Y-%m-%dT%H:%M:%S%z'),
                experiment='100 clean/near-sound TTS pairs; 200 audio files; 20 intentions x 5 phrasings',
                manifest_sha256=m.sha(OUT/'manifest.json'),
                frozen_evaluation_sha256=m.sha(__file__),
                shared_evaluation_sha256=m.sha(BASELINE/'evaluate.py'),
                canonical_scoring_sha256=m.sha(BASELINE/'score_canonical.py'),
                reference_status='reference is deliberately spoken TTS surface; intended_reference is semantic gold, authored before inference; no independent listening',
                study_type='constructed near-sound stress test, not natural ASR error distribution',
                previous_pilot='normalization_nearsound_tts_20260912; 20 previously observed pairs included and freshly rerun, not an unseen held-out test',
                design_note='20 intentions x 5 phrasings, clustered templates, not 100 independent intentions. Correct and corrupted TTS order alternates by pair; all pairs retained regardless of Whisper autocorrection')
    m.save('metadata.json',meta)
    m.save('classifier_catalog.json',json.loads((BASELINE/'classifier_catalog.json').read_text()))
    print('Frozen 100 pairs / 200 TTS surfaces and intended meanings.',flush=True)

def score():
    import csv
    rows=m.read('paired.json')
    assert len(rows)==200 and {r['id'] for r in rows}=={r['id'] for r in m.read('manifest.json')}
    for r in rows:
        for prefix,key in [('before','whisper_text'),('after','normalized_text')]:
            r[prefix+'_command']=m.command(r[key])
            r[prefix+'_correct']=r[prefix+'_command']==r['expected_skill']
            r[prefix+'_intended_edit_distance']=m.edit_distance(m.norm(r['intended_reference']),m.norm(r[key]))
        r['spoken_reference_characters']=len(m.norm(r['reference']))
        r['asr_spoken_edit_distance']=m.edit_distance(m.norm(r['reference']),m.norm(r['whisper_text']))
        r['predicted_skills']=[{'skill':x.get('skill'),'arguments':x.get('arguments',{})} for x in r['decision'].get('skills',[])]
        r['skill_correct']=not r.get('qwen_error') and r['predicted_skills']==[r['expected_skill']]
    m.save('scored.json',rows)
    groups={}
    for group in ['clean','near_sound']:
        rr=[r for r in rows if r['group']==group]
        before=sum(r['before_correct'] for r in rr);after=sum(r['after_correct'] for r in rr)
        corrected=[r['id'] for r in rr if not r['before_correct'] and r['after_correct']]
        groups[group]={'n':len(rr),'before_command_correct':before,'after_command_correct':after,
            'command_accuracy_percentage_point_change':100*(after-before)/len(rr),
            'corrected_ids':corrected,'regressed_ids':[r['id'] for r in rr if r['before_correct'] and not r['after_correct']],
            'asr_not_intended_n':len(rr)-before,
            'llm_recovery_rate_given_asr_not_intended':len(corrected)/(len(rr)-before) if len(rr)>before else None,
            'skill_correct':sum(r['skill_correct'] for r in rr),
            'asr_cer_to_spoken_prompt':sum(r['asr_spoken_edit_distance'] for r in rr)/sum(r['spoken_reference_characters'] for r in rr),
            'still_incorrect_ids':[r['id'] for r in rr if not r['after_correct']]}
    summary={'n':len(rows),'pairs':100,'groups':groups,'audio_seconds':sum(r['seconds_audio'] for r in rows),
             'asr_error_ids':[r['id'] for r in rows if r.get('asr_error')],
             'qwen_error_ids':[r['id'] for r in rows if r.get('qwen_error')]}
    for key in ['tts_seconds','whisper_seconds','qwen_seconds']:
        summary[key]=m.timing([r[key] for r in rows])
        summary[key]['first_sample']=rows[0][key]
        summary[key]['excluding_first']=m.timing([r[key] for r in rows[1:]])
    m.save('summary.json',summary)
    fields=['pair_id','group','reference','intended_reference','whisper_text','normalized_text','before_correct','after_correct','skill_correct','expected_skill','predicted_skills','whisper_seconds','qwen_seconds','audio_file']
    with (OUT/'逐筆結果.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
        for r in rows:
            writer.writerow({k:json.dumps(r[k],ensure_ascii=False) if isinstance(r[k],(list,dict)) else r[k] for k in fields})
    print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)

if __name__=='__main__':
    stage=sys.argv[1]
    if stage=='prepare':
        prepare()
    else:
        meta=m.read('metadata.json')
        assert m.sha(__file__)==meta['frozen_evaluation_sha256']
        assert m.sha(OUT/'manifest.json')==meta['manifest_sha256']
        assert m.sha(BASELINE/'evaluate.py')==meta['shared_evaluation_sha256']
        assert m.sha(BASELINE/'score_canonical.py')==meta['canonical_scoring_sha256']
        if stage=='score':score()
        elif stage in ('tts','asr','llm'):getattr(m,stage)()
        else:raise SystemExit('stage: prepare|tts|asr|llm|score')
