"""Reproducible synthetic speech paired evaluation; never imports an executor."""
import os
os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['TRANSFORMERS_OFFLINE'] = '1'
os.environ['TOKENIZERS_PARALLELISM'] = 'false'
import ast
import csv
import hashlib
import importlib.metadata
import json
import math
import platform
import re
import statistics
import sys
import time
import unicodedata
from pathlib import Path

OUT = Path(__file__).resolve().parent
BASE = OUT.parent.parent
sys.path.insert(0, str(BASE))
QWEN = Path('/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf')

def save(name, data):
    path = OUT / name
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(path)

def read(name):
    return json.loads((OUT / name).read_text(encoding='utf-8'))

def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()

def skill(name, value, key='action'):
    return {'skill': name, 'arguments': {key: value}}

def dataset():
    # These references and expectations are frozen before synthesis/inference.
    groups = [
        ('vehicle.window.all.set', 'open', 'action', ['打開全部車窗。', '請幫我開啟所有車窗。', '把所有窗戶打開。']),
        ('vehicle.window.all.set', 'close', 'action', ['關閉全部車窗。', '請幫我關上所有車窗。', '把所有窗戶關掉。']),
        ('vehicle.window.left.set', 'open', 'action', ['打開左邊車窗。', '請幫我開啟左側車窗。', '把左邊的窗戶打開。']),
        ('vehicle.window.left.set', 'close', 'action', ['關閉左邊車窗。', '請幫我關上左側車窗。', '把左邊的窗戶關掉。']),
        ('vehicle.window.right.set', 'open', 'action', ['打開右邊車窗。', '請幫我開啟右側車窗。', '把右邊的窗戶打開。']),
        ('vehicle.window.right.set', 'close', 'action', ['關閉右邊車窗。', '請幫我關上右側車窗。', '把右邊的窗戶關掉。']),
        ('vehicle.sunroof.set', 'open', 'action', ['打開天窗。', '請幫我開啟天窗。', '把天窗打開一下。']),
        ('vehicle.sunroof.set', 'close', 'action', ['關閉天窗。', '請幫我關上天窗。', '把天窗關掉。']),
        ('vehicle.light.low_beam.set', True, 'enabled', ['開啟近燈。', '請幫我打開近光燈。', '把車燈打開。']),
        ('vehicle.light.low_beam.set', False, 'enabled', ['關閉近燈。', '請幫我關掉近光燈。', '把車燈關上。']),
        ('vehicle.light.high_beam.set', True, 'enabled', ['開啟遠燈。', '請幫我打開遠光燈。', '把遠燈打開一下。']),
        ('vehicle.light.high_beam.set', False, 'enabled', ['關閉遠燈。', '請幫我關掉遠光燈。', '把遠燈關上。']),
        ('audio.volume.set', 'increase', 'action', ['調高音量。', '請把音量提高一點。', '把聲音調大一點。']),
        ('audio.volume.set', 'decrease', 'action', ['調低音量。', '請把音量降低一點。', '把聲音調小一點。']),
        ('audio.volume.set', 'mute', 'action', ['開啟靜音。', '請把音量關掉。', '把聲音關閉。']),
        ('audio.volume.set', 'unmute', 'action', ['取消靜音。', '請幫我解除靜音。', '把靜音關掉。']),
        ('climate.ac.set', 'on', 'action', ['開啟冷氣。', '請幫我打開空調。', '把冷氣打開一下。']),
        ('climate.ac.set', 'off', 'action', ['關閉冷氣。', '請幫我關掉空調。', '把冷氣關上。']),
        ('climate.fan.set', 'increase', 'action', ['調高風量。', '請把風量提高一點。', '把風量調大一點。']),
        ('climate.fan.set', 'decrease', 'action', ['調低風量。', '請把風量降低一點。', '把風量調小一點。']),
    ]
    rows = []
    for name, value, key, texts in groups:
        for variant, text in enumerate(texts, 1):
            rows.append({'reference': text, 'group': 'supported', 'variant': variant,
                         'expected_skill': skill(name, value, key)})
    for group, texts in [
        ('negation', ['不要打開車窗。', '不要關閉天窗。', '別開啟遠燈。', '不用調高音量。',
                      '不要把左邊車窗打開。', '別把右邊車窗關掉。', '不必開啟冷氣。',
                      '不要降低風量。', '不用關閉近燈。', '不要取消靜音。']),
        ('unsupported', ['開啟視訊會議。', '關閉視訊會議。', '打開座椅按摩。', '關閉座椅加熱。',
                         '請幫我打開雨刷。', '把後車廂打開。', '開啟自動停車。', '把方向盤加熱打開。',
                         '請幫我播放音樂。', '打開定速巡航。']),
    ]:
        for text in texts:
            rows.append({'reference': text, 'group': group, 'variant': None, 'expected_skill': None})
    for i, row in enumerate(rows, 1):
        row['id'] = f'T{i:03d}'
        row['audio_file'] = f'audio/{row["id"]}.wav'
    return rows

_cc = None
def norm(text):
    global _cc
    if _cc is None:
        from opencc import OpenCC
        _cc = OpenCC('s2t')
    return re.sub(r'[^\w\u3400-\u9fff]', '', _cc.convert(unicodedata.normalize('NFKC', text))).lower()

def command(text):
    """Fixed target/action/side matcher, not a general semantic judge."""
    t = norm(text)
    if re.search(r'不要|不必|不用|別|無需|沒有|無法', t):
        return None
    targets = [
        ('window', r'車窗|窗戶|窗子'), ('sunroof', r'天窗'),
        ('low', r'近燈|近光燈|車燈|頭燈'), ('high', r'遠燈|遠光燈'),
        ('volume', r'音量|聲音|靜音'), ('ac', r'冷氣|空調'), ('fan', r'風量'),
    ]
    found = [name for name, pat in targets if re.search(pat, t)]
    if len(found) != 1:
        return None
    target = found[0]
    opened = bool(re.search(r'打開|開啟|啟動|開一下', t))
    closed = bool(re.search(r'關閉|關掉|關上|關一下', t))
    inc = bool(re.search(r'調高|提高|增加|增大|加大|調大|大一點|大聲', t))
    dec = bool(re.search(r'調低|降低|減少|減小|調小|小一點|小聲', t))
    if target == 'volume' and '靜音' in t:
        action = 'unmute' if closed or re.search(r'取消|解除', t) else 'mute'
        return skill('audio.volume.set', action)
    if target in ('volume', 'fan'):
        if target == 'volume' and closed and not inc and not dec:
            return skill('audio.volume.set', 'mute')
        if inc == dec:
            return None
        return skill('audio.volume.set' if target == 'volume' else 'climate.fan.set', 'increase' if inc else 'decrease')
    if opened == closed:
        return None
    if target == 'window':
        left, right = '左' in t, '右' in t
        if left and right:
            return None
        side = 'left' if left else 'right' if right else 'all'
        return skill(f'vehicle.window.{side}.set', 'open' if opened else 'close')
    if target == 'sunroof':
        return skill('vehicle.sunroof.set', 'open' if opened else 'close')
    if target == 'ac':
        return skill('climate.ac.set', 'on' if opened else 'off')
    return skill(f'vehicle.light.{"low_beam" if target == "low" else "high_beam"}.set', opened, 'enabled')

def edit_distance(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        row = [i]
        for j, cb in enumerate(b, 1):
            row.append(min(row[-1]+1, prev[j]+1, prev[j-1]+(ca != cb)))
        prev = row
    return prev[-1]

def prepare():
    if (OUT / 'manifest.json').exists():
        raise RuntimeError('Manifest already frozen; use another output directory for a new experiment.')
    rows = dataset()
    assert len(rows) == 80 and len({r['reference'] for r in rows}) == 80
    for r in rows:
        assert command(r['reference']) == r['expected_skill'], r
    from skill_registry import classifier_catalog
    save('classifier_catalog.json', classifier_catalog())
    save('manifest.json', rows)
    save('metadata.json', {
        'created_local': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'python': sys.version,
        'platform': platform.platform(), 'source_kind': 'synthetic_speech_single_voice',
        'tts': {'model': 'PrimeTTS v2 Xinran', 'speed': 1.0, 'zh_gain_db': 3.0, 'peak_limit': .98, 'num_threads': 4},
        'whisper': {'model': 'faster-whisper-medium', 'device': 'cuda', 'compute_type': 'int8_float16', 'language': 'auto, production fallback', 'beam_size': 1, 'vad_filter': True},
        'qwen': {'model': str(QWEN), 'n_ctx': 8192, 'n_gpu_layers': -1, 'source_language': 'zh (known corpus language)'},
        'input_processing': 'TTS WAV directly; no speaker/microphone, no added noise, no recorder DSP',
        'reference_status': 'authored synthesis prompts; not independently listened/transcribed',
        'timing_scope': 'models loaded in separate processes; load time separate; no warmup request; not end-to-end latency',
        'manifest_sha256': sha(OUT / 'manifest.json'),
        'frozen_evaluation_sha256': sha(__file__),
        'sources_sha256': {str(p): sha(p) for p in [BASE/'dual_language_tts.py', BASE/'llm_intent_classifier.py', BASE/'skill_registry.py', BASE/'demov4.2_orin.py', Path('/home/nvidia/Unlimited-OCR/local_llm.py')]},
        'versions': {n: importlib.metadata.version(n) for n in ['faster-whisper','ctranslate2','onnxruntime','sherpa-onnx','llama-cpp-python','numpy','soundfile']},
    })
    print('Frozen 80 references and expectations.', flush=True)

def metadata_update(**kwargs):
    meta = read('metadata.json')
    meta.update(kwargs)
    save('metadata.json', meta)

def completed(name):
    rows = read(name) if (OUT / name).exists() else []
    return rows, {r['id'] for r in rows}

def tts():
    import numpy as np
    import soundfile as sf
    from dual_language_tts import DualLanguageTTS
    t = time.perf_counter()
    engine = DualLanguageTTS(output_path=OUT/'audio/temp.wav', debug=True)
    metadata_update(tts_load_seconds=time.perf_counter()-t)
    rows, done = completed('tts.json')
    for ref in read('manifest.json'):
        if ref['id'] in done:
            continue
        path = OUT / ref['audio_file']
        engine.output_path = path
        result = engine.synthesize(ref['reference'], language='zh')
        audio, sr = sf.read(path)
        if not np.isfinite(audio).all() or not np.any(audio):
            raise RuntimeError(f'Invalid audio {path}')
        row = dict(ref, audio_sha256=sha(path), sample_rate=sr, frames=len(audio),
                   seconds_audio=len(audio)/sr, peak=float(np.max(np.abs(audio))),
                   rms=float(np.sqrt(np.mean(audio**2))), tts_seconds=result.generation_seconds)
        rows.append(row)
        save('tts.json', rows)
        print('TTS', row['id'], ref['reference'], round(row['seconds_audio'], 2), flush=True)

def asr():
    from faster_whisper import WhisperModel
    tree = ast.parse((BASE/'demov4.2_orin.py').read_text())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'transcribe_fast')
    env = {'WhisperModel': WhisperModel}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), '<isolated transcribe_fast>', 'exec'), env)
    t = time.perf_counter()
    model = WhisperModel(str(BASE/'Whisper_Models/faster-whisper-medium'), device='cuda', compute_type='int8_float16', num_workers=1, local_files_only=True)
    metadata_update(asr_load_seconds=time.perf_counter()-t)
    rows, done = completed('asr.json')
    for ref in read('tts.json'):
        if ref['id'] in done:
            continue
        row = dict(ref)
        t = time.perf_counter()
        try:
            segments, info = env['transcribe_fast'](model, str(OUT/ref['audio_file']))
            segments = list(segments)
            row['whisper_seconds'] = time.perf_counter()-t
            row['whisper_text'] = ''.join(s.text for s in segments).strip()
            row['whisper_language'] = getattr(info, 'language', None)
            row['segments'] = [{'text': s.text, 'start': s.start, 'end': s.end} for s in segments]
            if not row['whisper_text']:
                row['asr_error'] = 'empty transcription'
        except Exception as e:
            row.update(whisper_seconds=time.perf_counter()-t, whisper_text='', asr_error=repr(e))
        rows.append(row)
        save('asr.json', rows)
        print('ASR', row['id'], row['reference'], '=>', row['whisper_text'], round(row['whisper_seconds'], 3), flush=True)

def llm():
    from llm_intent_classifier import LLMIntentClassifier
    t = time.perf_counter()
    engine = LLMIntentClassifier(model_path=QWEN, n_ctx=8192, n_gpu_layers=-1)
    metadata_update(qwen_load_seconds=time.perf_counter()-t)
    rows, done = completed('paired.json')
    for ref in read('asr.json'):
        if ref['id'] in done:
            continue
        row = dict(ref)
        t = time.perf_counter()
        try:
            row['decision'] = engine.classify(row['whisper_text'], source_language='zh')
            row['normalized_text'] = row['decision'].get('normalized_text', '')
        except Exception as e:
            row.update(decision={}, normalized_text='', qwen_error=repr(e))
        row['qwen_seconds'] = time.perf_counter()-t
        rows.append(row)
        save('paired.json', rows)
        print('QWEN', row['id'], row['whisper_text'], '=>', row['normalized_text'], 'SKILLS', row['decision'].get('skills'), round(row['qwen_seconds'], 3), flush=True)

def timing(values):
    values = sorted(values)
    return {'n': len(values), 'mean': statistics.mean(values), 'median': statistics.median(values),
            'p95_nearest_rank': values[math.ceil(.95*len(values))-1], 'min': values[0], 'max': values[-1]}

def score():
    rows = read('paired.json')
    assert len(rows) == 80 and {r['id'] for r in rows} == {r['id'] for r in read('manifest.json')}
    for r in rows:
        r['reference_characters'] = len(norm(r['reference']))
        for prefix, key in [('before', 'whisper_text'), ('after', 'normalized_text')]:
            r[prefix+'_edit_distance'] = edit_distance(norm(r['reference']), norm(r[key]))
            r[prefix+'_command'] = command(r[key])
            r[prefix+'_correct'] = r[prefix+'_command'] == r['expected_skill'] if r['group']=='supported' else None
        skills = [{'skill': s.get('skill'), 'arguments': s.get('arguments', {})} for s in r['decision'].get('skills', [])]
        r['predicted_skills'] = skills
        r['skill_correct'] = not r.get('qwen_error') and skills == ([r['expected_skill']] if r['expected_skill'] else [])
    save('scored.json', rows)
    support = [r for r in rows if r['group']=='supported']
    summary = {'n': len(rows), 'supported_n': len(support), 'unique_voice_count': 1,
               'audio_seconds': sum(r['seconds_audio'] for r in rows),
               'reference_characters': sum(r['reference_characters'] for r in rows),
               'corrected_ids': [r['id'] for r in support if not r['before_correct'] and r['after_correct']],
               'regressed_ids': [r['id'] for r in support if r['before_correct'] and not r['after_correct']],
               'asr_error_ids': [r['id'] for r in rows if r.get('asr_error')],
               'qwen_error_ids': [r['id'] for r in rows if r.get('qwen_error')],
               'supported_skill_correct': sum(r['skill_correct'] for r in support)}
    for prefix in ['before','after']:
        summary[prefix+'_command_correct'] = sum(r[prefix+'_correct'] for r in support)
        summary[prefix+'_cer'] = sum(r[prefix+'_edit_distance'] for r in rows)/summary['reference_characters']
    summary['command_accuracy_percentage_point_change'] = 100*(summary['after_command_correct']-summary['before_command_correct'])/len(support)
    summary['groups'] = {}
    for group in ['supported','negation','unsupported']:
        subset = [r for r in rows if r['group']==group]
        summary['groups'][group] = {'n': len(subset), 'skill_correct': sum(r['skill_correct'] for r in subset),
            'skill_error_ids': [r['id'] for r in subset if not r['skill_correct']],
            'before_cer': sum(r['before_edit_distance'] for r in subset)/sum(r['reference_characters'] for r in subset)}
    for key in ['whisper_seconds','qwen_seconds','tts_seconds']:
        summary[key] = timing([r[key] for r in rows])
        summary[key]['first_sample'] = rows[0][key]
        summary[key]['excluding_first'] = timing([r[key] for r in rows[1:]])
    save('summary.json', summary)
    fields = ['id','group','reference','whisper_text','normalized_text','expected_skill','predicted_skills','before_correct','after_correct','skill_correct','before_edit_distance','after_edit_distance','whisper_seconds','qwen_seconds','seconds_audio','audio_file']
    with (OUT/'逐筆結果.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        for r in rows:
            writer.writerow({k: json.dumps(r[k], ensure_ascii=False) if isinstance(r.get(k), (dict,list)) else r.get(k) for k in fields})
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)

if __name__ == '__main__':
    stage = sys.argv[1]
    if stage not in ('prepare','tts','asr','llm','score'):
        raise SystemExit('stage: prepare | tts | asr | llm | score')
    if stage != 'prepare':
        assert sha(OUT/'manifest.json') == read('metadata.json')['manifest_sha256']
        assert sha(__file__) == read('metadata.json')['frozen_evaluation_sha256']
    globals()[stage]()
