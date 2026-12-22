import json
from pathlib import Path
import statistics

root=Path(__file__).resolve().parent
summary=json.loads((root/'summary.json').read_text())
records=json.loads((root/'results.json').read_text())
paired=[]
for repeat in [1,2,3]:
    a=next(r for r in records if r['repeat']==repeat and r['method']=='two_stage')
    b=next(r for r in records if r['repeat']==repeat and r['method']=='direct')
    if a['answer_tokens']==b['answer_tokens']==64:
        paired.append((a,b))
a=statistics.mean(a['warm_ms'] for a,b in paired)
b=statistics.mean(b['warm_ms'] for a,b in paired)
summary['matched_64_token_pairs']={'repeats':[x[0]['repeat'] for x in paired], 'two_stage_mean_ms':a,'direct_mean_ms':b,'reduction_percent':100*(1-b/a),'speedup':a/b,'note':'Post-hoc descriptive subset of equal output length; not an unbiased estimate of overall speed or reliability. All three trials must be reported.'}
summary['quality_observation']='Two-stage transcripts: all three 溫度過高怎麼辦？. Direct runs 1–2 quote the request; run 3 emits a generic greeting and ends after 15 tokens. Do not interpret the all-run 22.5% latency reduction as an equal-quality speedup.'
(root/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
print(json.dumps(summary['matched_64_token_pairs'],ensure_ascii=False,indent=2))
lines=['# 同音檔兩階段／直接回答比較', '', '同一個 3.584 秒音檔，標註「溫度過高怎麼辦」。同模型、system prompt、greedy 與 64-token 回答上限，各測三次，順序 AB / BA / AB。保留原腳本的 chat template 行為；每次重新載入模型。Warm 為各階段計時加總，不是常駐暖機後的端到端延遲。', '', '|次數|兩階段耗時|回答 tokens|直接回答耗時|回答 tokens|', '|---|---:|---:|---:|---:|']
for repeat in [1,2,3]:
    pair={r['method']:r for r in records if r['repeat']==repeat}
    x,y=pair['two_stage'],pair['direct']
    lines.append(f"|{repeat}|{x['warm_ms']/1000:.4f} 秒|{x['answer_tokens']}|{y['warm_ms']/1000:.4f} 秒|{y['answer_tokens']}|")
lines += ['',f'前兩組皆生成 64 tokens：兩階段平均 {a/1000:.4f} 秒，直接回答 {b/1000:.4f} 秒，減少 {(1-b/a)*100:.2f}%，約 {a/b:.3f} 倍速度。這是事後按輸出長度列出的描述性子集，不可取代全部結果。', '', '第三次直接回答：「您好！請問您想詢問什麼呢？我隨時為您提供協助。」只有 15 tokens，未回應溫度問題。三次直接回答平均 3.8082 秒與兩階段平均 4.9161 秒的差異，混入了短輸出，不能當作同等回答品質的加速倍率。', '', '兩階段三次 transcript 均為「溫度過高怎麼辦？」；直接回答前兩次能引用問題並追問情境。64-token 輸出均達到上限，不能据此評估完整回答品質。', '', '每次完整指令、輸出及各階段耗時見 results.json；原始 stdout/stderr 見各次 log。沒有修改兩支推論腳本，也沒有重新訓練模型。']
(root/'比較說明.md').write_text('\n'.join(lines))
