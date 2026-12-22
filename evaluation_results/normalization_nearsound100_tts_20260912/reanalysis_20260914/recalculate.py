"""User-requested post-hoc exclusion and far-beam alias sensitivity analysis."""
import csv
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

OUT=Path(__file__).resolve().parent
SOURCE=OUT.parent
spec=importlib.util.spec_from_file_location('experiment',SOURCE/'evaluate.py')
experiment=importlib.util.module_from_spec(spec);spec.loader.exec_module(experiment)
m=experiment.m
rows=json.loads((SOURCE/'scored.json').read_text())
excluded=[r for r in rows if r['group']=='near_sound' and '警燈' in m.norm(r['whisper_text'])]
pairs={r['pair_id'] for r in excluded}
kept=[r for r in rows if r['pair_id'] not in pairs]
original_norm=m.norm
def alias_norm(text):
    return original_norm(text).replace('圓燈','遠燈').replace('原燈','遠燈')
def calculate(alias):
    m.norm=alias_norm if alias else original_norm
    evaluated=[]
    for r in kept:
        r=dict(r)
        r['revised_before_correct']=m.command(r['whisper_text'])==r['expected_skill']
        r['revised_after_correct']=m.command(r['normalized_text'])==r['expected_skill']
        evaluated.append(r)
    summary={}
    for group in ['clean','near_sound']:
        rr=[r for r in evaluated if r['group']==group]
        before=sum(r['revised_before_correct'] for r in rr)
        after=sum(r['revised_after_correct'] for r in rr)
        rescued=[r['id'] for r in rr if not r['revised_before_correct'] and r['revised_after_correct']]
        regressed=[r['id'] for r in rr if r['revised_before_correct'] and not r['revised_after_correct']]
        eligible=len(rr)-before
        assert before+len(rescued)-len(regressed)==after
        summary[group]={'n':len(rr),'before_correct':before,'after_correct':after,
            'rescued_ids':rescued,'regressed_ids':regressed,'asr_not_restored_n':eligible,
            'conditional_recovery_rate':len(rescued)/eligible if eligible else None,
            'skill_correct':sum(r['skill_correct'] for r in rr)}
    return summary,evaluated

exclusion_only,_=calculate(False)
with_alias,evaluated=calculate(True)
result={'analysis_type':'post-hoc reanalysis; no new inference',
        'exclusion_rule':'Exclude near-sound samples whose Whisper text contains 警燈 after script canonicalization; remove paired clean controls for matched comparisons.',
        'excluded_near_sound_ids':[r['id'] for r in excluded],
        'excluded_pair_ids':sorted(pairs),
        'alias_rule':'Treat 原燈 and 圓燈 as 遠燈 on both Whisper and normalized output, not only on the output.',
        'source_scored_sha256':hashlib.sha256((SOURCE/'scored.json').read_bytes()).hexdigest(),
        'exclusion_only':exclusion_only,'exclusion_and_user_far_beam_aliases':with_alias}
(OUT/'summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
(OUT/'scored.json').write_text(json.dumps(evaluated,ensure_ascii=False,indent=2),encoding='utf-8')
fields=['id','group','reference','intended_reference','whisper_text','normalized_text','before_correct','after_correct','revised_before_correct','revised_after_correct','skill_correct','audio_file']
with (OUT/'排除後逐筆結果.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(evaluated)
a=exclusion_only['near_sound'];b=with_alias['near_sound']
lines=['# 排除警燈與遠燈別名：重新計分','','本分析依使用者要求事後調整評分，不重新生成音檔或執行模型。原始 100 組測試與分數保留不變。',
       '',f'排除近音樣本：{", ".join(result["excluded_near_sound_ids"])}；配對的正確說法同步排除，因此保留 98 組、196 筆。其他靜燈／緊燈樣本仍保留。','',
       '遠燈別名依使用者定義，將原燈／圓燈視為遠燈。對 Whisper 與 Qwen 文字兩側都使用相同規則；改成近燈或方向燈仍屬不同功能。工具與參數的原始判定不變。','',
       '|近音組指標|只排除警燈|排除警燈＋遠燈別名|','|---|---:|---:|',
       f'|樣本数|{a["n"]}|{b["n"]}|',
       f'|Whisper 已符合|{a["before_correct"]}|{b["before_correct"]}|',
       f'|Qwen 後符合|{a["after_correct"]}|{b["after_correct"]}|',
       f'|Qwen 新救回|{len(a["rescued_ids"])}|{len(b["rescued_ids"])}|',
       f'|Qwen 改錯|{len(a["regressed_ids"])}|{len(b["regressed_ids"])}|',
       f'|條件式成功救回率|{len(a["rescued_ids"])}/{a["asr_not_restored_n"]} = {100*a["conditional_recovery_rate"]:.2f}%|{len(b["rescued_ids"])}/{b["asr_not_restored_n"]} = {100*b["conditional_recovery_rate"]:.2f}%|',
       f'|正規化後整體匹配率|{a["after_correct"]}/{a["n"]} = {100*a["after_correct"]/a["n"]:.2f}%|{b["after_correct"]}/{b["n"]} = {100*b["after_correct"]/b["n"]:.2f}%|',
       f'|最終技能與參數正確|{a["skill_correct"]}/{a["n"]}|{b["skill_correct"]}/{b["n"]}|','',
       '條件式成功救回率的分母只包含 Whisper 尚未符合原意的句子；整體匹配率分母為保留的 98 句，兩者不同。加入遠燈別名後，Whisper 原本輸出的原燈／圓燈已符合原意，因此不能再計為需要 Qwen 救回；若 Qwen 將其改成近燈或方向燈，反而計為改錯。','',
       '這是看過模型輸出後指定排除條件的子集分析，不能用來取代或冒稱原始完整 100 句實驗。單一合成聲音、20 種意圖的句型變體與固定規則評分限制仍適用。','']
(OUT/'重算結果.md').write_text('\n'.join(lines),encoding='utf-8')
print(json.dumps({'excluded':result['excluded_near_sound_ids'],'only_exclusion':a,'with_alias':b},ensure_ascii=False,indent=2))
