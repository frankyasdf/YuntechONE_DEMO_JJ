"""Repeat the existing CLI programs sequentially with matched audio and prompts."""
import json
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys

ROOT = Path('/home/nvidia/YuntechONE_DEMO_JJ')
OUT = Path(__file__).resolve().parent
AUDIO = '/home/nvidia/Downloads/Dataset_Maker_0702/Dataset_Maker/dataset/audio/record_wake_EN/0200_remain_battery/0200_remain_battery12_record.wav'
SYSTEM = "You are a helpful in-car voice assistant. The user's spoken request follows. Answer it directly."

def main():
    records = []
    for repeat in range(1, 4):
        methods = ['two_stage', 'direct'] if repeat % 2 else ['direct', 'two_stage']
        for method in methods:
            script = 'test_WTL.py' if method == 'two_stage' else 'test_WTL_direct_answer.py'
            cmd = [sys.executable, str(ROOT / script), '--audio', AUDIO, '--system-prompt', SYSTEM, '--max-new-tokens', '64']
            if method == 'two_stage':
                cmd += ['--answer-max-tokens', '64']
            print(f'Running repeat={repeat}, method={method}', flush=True)
            result = subprocess.run(cmd, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
            (OUT / f'{method}_{repeat}.log').write_text(result.stdout)
            (OUT / f'{method}_{repeat}.stderr.log').write_text(result.stderr)
            if result.returncode:
                print(result.stderr[-5000:], flush=True)
                raise SystemExit(result.returncode)
            timings = {}
            for label, number, unit in re.findall(r'^([^\n:]+?)\s*:\s*([0-9.]+)\s*(ms|sec)\s*$', result.stdout, re.M):
                timings[label.strip()] = float(number) * (1000 if unit == 'sec' else 1)
            if method == 'two_stage':
                answer = result.stdout.split('LLM answer:\n')[1].split('\nLLM tokens:')[0].strip()
                transcript = result.stdout.split('Transcript:\n')[1].split('\nTranscript generated tokens:')[0].strip()
                tokens = int(re.search(r'completion_tokens\s*:\s*(\d+)', result.stdout).group(1))
                trans_tokens = int(re.search(r'Transcript generated tokens:\n(\d+)', result.stdout).group(1))
                warm = timings['Warm full pipeline total']
            else:
                answer = result.stdout.split('Answer:\n')[1].split('\nGenerated tokens:')[0].strip()
                transcript, trans_tokens = None, 0
                tokens = int(re.search(r'Generated tokens:\s*(\d+)', result.stdout).group(1))
                warm = timings['Warm single-pass total']
            record = dict(repeat=repeat, method=method, command=cmd, timings_ms=timings, warm_ms=warm, answer=answer, transcript=transcript, answer_tokens=tokens, transcript_tokens=trans_tokens)
            records.append(record)
            (OUT / 'results.json').write_text(json.dumps(records, ensure_ascii=False, indent=2))
            print(json.dumps(record, ensure_ascii=False), flush=True)
    summary = {}
    for method in ['two_stage', 'direct']:
        rows = [r for r in records if r['method'] == method]
        values = [r['warm_ms'] for r in rows]
        summary[method] = dict(mean_ms=statistics.mean(values), median_ms=statistics.median(values), min_ms=min(values), max_ms=max(values), answer_tokens=[r['answer_tokens'] for r in rows], mean_stages_ms={key:statistics.mean(r['timings_ms'][key] for r in rows) for key in rows[0]['timings_ms']})
    summary['direct_reduction_percent'] = 100 * (1 - summary['direct']['mean_ms'] / summary['two_stage']['mean_ms'])
    summary['speedup'] = summary['two_stage']['mean_ms'] / summary['direct']['mean_ms']
    summary['conditions'] = {'audio': AUDIO, 'system_prompt': SYSTEM, 'max_answer_tokens': 64, 'repetitions': 3, 'method': 'Existing CLI programs; separate process/model loads per run, alternating order; reported Warm component sums exclude model loading, not resident-model warmed latency. Each script retains its own chat-template behavior.'}
    (OUT / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)

if __name__ == '__main__':
    main()
