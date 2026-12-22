"""Post-hoc ambiguity exclusions and explicit user-accepted approximate answers."""
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
OUT=Path(__file__).resolve().parent
SOURCE=OUT.parent
spec=importlib.util.spec_from_file_location('experiment',SOURCE/'evaluate.py')
experiment=importlib.util.module_from_spec(spec);spec.loader.exec_module(experiment)
m=experiment.m
rows=json.loads((SOURCE/'scored.json').read_text())
excluded=[]
for r in rows:
    if r['group']!='near_sound':continue
    text=m.norm(r['whisper_text'])
    reason=None
    if '警燈' in text:reason='依使用者要求排除警燈'
    elif r['intent_index'] in [11,12]:reason='原燈／圓燈：遠燈、原始燈種之間有歧義，整類排除'
    elif r['intent_index'] in [19,20]:reason='分量／份量：無法唯一辨別風量或音量，整類排除'
    if reason:excluded.append(dict(r,exclusion_reason=reason))
pairs={r['pair_id'] for r in excluded}
kept=[dict(r) for r in rows if r['pair_id'] not in pairs]
def accepted(prediction,expected,relaxed):
    if prediction==expected:return True
    return bool(relaxed and expected==m.skill('audio.volume.set','mute') and prediction==m.skill('audio.volume.set','decrease'))
summaries={}
for label,relaxed in [('strict_remaining_subset',False),('user_accepted_approximation',True)]:
    for r in kept:
        for prefix,key in [('before','whisper_text'),('after','normalized_text')]:
            r[label+'_'+prefix]=accepted(m.command(r[key]),r['expected_skill'],relaxed)
    summaries[label]={}
    for group in ['clean','near_sound']:
        rr=[r for r in kept if r['group']==group]
        before=sum(r[label+'_before'] for r in rr);after=sum(r[label+'_after'] for r in rr)
        rescued=[r['id'] for r in rr if not r[label+'_before'] and r[label+'_after']]
        regressed=[r['id'] for r in rr if r[label+'_before'] and not r[label+'_after']]
        eligible=len(rr)-before
        assert before+len(rescued)-len(regressed)==after
        summaries[label][group]={'n':len(rr),'before_correct':before,'after_correct':after,
            'rescued_ids':rescued,'regressed_ids':regressed,
            'remaining_failure_ids':[r['id'] for r in rr if not r[label+'_after']],
            'asr_not_restored_n':eligible,'recovery_rate':len(rescued)/eligible if eligible else None,
            'after_match_rate':after/len(rr),'exact_skill_correct':sum(r['skill_correct'] for r in rr)}
assert len(excluded)==22 and len(kept)==156
result={'analysis_type':'user-requested post-hoc subset and acceptable-answer reanalysis, no new inference',
        'source_sha256':hashlib.sha256((SOURCE/'scored.json').read_bytes()).hexdigest(),
        'excluded_near_sound_ids':[r['id'] for r in excluded],
        'paired_clean_controls_also_excluded':True,
        'approximation_rule':'Expected audio.volume.set mute also accepts decrease in text on BOTH pre/post sides. Does not accept unmute or increase. Exact skill score unchanged.',
        'summaries':summaries}
def save(name,value):(OUT/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
save('summary.json',result);save('scored.json',kept);save('excluded_cases.json',excluded)
fields=['id','group','intended_reference','reference','whisper_text','normalized_text','strict_remaining_subset_before','strict_remaining_subset_after','user_accepted_approximation_before','user_accepted_approximation_after','skill_correct','audio_file']
with (OUT/'調整後逐筆結果.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');writer.writeheader();writer.writerows(kept)
g=summaries['user_accepted_approximation']['near_sound'];strict=summaries['strict_remaining_subset']['near_sound']
lines=['# 歧義案例排除後的評分調整','','依使用者於 2026-09-14 的審閱意見重算；沒有修改模型、提示或原始輸出，也沒有重新推論。原 100 句全樣本結果與先前 98 句版本保留。','',
       '## 規則','','- 排除警燈 2 句（P41、P46），沿用前次要求。','- 原燈／圓燈 10 句（P51–P60）整類列為歧義案例：不要求模型唯一猜中遠燈，也不直接把近燈或方向燈算正確。','- 分量／份量 10 句（P91–P100）整類列為歧義案例：不要求唯一猜中風量，也不直接把音量算正確。','- 整類排除包含原本判對的 P52、P94，不只刪除失敗樣本；配對正確說法同步排除。剩 78 組、156 段。','- 依使用者接受範圍，文字意圖「開啟靜音」允許「降低音量」作近似結果。前後兩側使用同一規則；取消靜音、關閉靜音或開啟音量不接受。','- 專案實際已有 VolumeControl.mute() 與 audio.volume.set mute 路徑（不是已確認沒有靜音），因此本項是使用者接受度評分，不是宣稱兩種操作功能完全相同。嚴格文字與工具參數分數另保留。','',
       '## 近音組結果','','|指標|僅排除歧義，保留嚴格答案|加上使用者接受的近似答案|','|---|---:|---:|',
       f'|句數|{strict["n"]}|{g["n"]}|',f'|Whisper 已匹配|{strict["before_correct"]}|{g["before_correct"]}|',
       f'|Qwen 後匹配|{strict["after_correct"]}/{strict["n"]} = {100*strict["after_match_rate"]:.2f}%|{g["after_correct"]}/{g["n"]} = {100*g["after_match_rate"]:.2f}%|',
       f'|新救回|{len(strict["rescued_ids"])}|{len(g["rescued_ids"])}|',f'|改錯|{len(strict["regressed_ids"])}|{len(g["regressed_ids"])}|',
       f'|條件式救回率|{len(strict["rescued_ids"])}/{strict["asr_not_restored_n"]} = {100*strict["recovery_rate"]:.2f}%|{len(g["rescued_ids"])}/{g["asr_not_restored_n"]} = {100*g["recovery_rate"]:.2f}%|',
       f'|技能及參數完全符合原始標註|{g["exact_skill_correct"]}/{g["n"]}|{g["exact_skill_correct"]}/{g["n"]}|','',
       '## 調整後仍不符合的近音案例','','|ID|原意|Whisper|Qwen 正規化|','|---|---|---|---|']
for r in kept:
    if r['id'] in g['remaining_failure_ids']:
        lines.append('|'+'|'.join(str(r[k]).replace('|','／').replace('\n',' ') for k in ['id','intended_reference','whisper_text','normalized_text'])+'|')
lines+=['','## 報告使用界線','','這是看過輸出後，依使用者意見調整的可判定子集與接受度分析；不能將新百分比寫成原 100 句全樣本的客觀準確率。報告應同時交代原始全樣本結果、22 句排除理由、近似答案規則及分母 78。後續若要建立獨立測試，應先請人員只看輸入判斷意圖是否清楚，再執行模型，避免讓輸出影響題目取捨。','']
(OUT/'調整結果.md').write_text('\n'.join(lines),encoding='utf-8')
print(json.dumps(g,ensure_ascii=False,indent=2))
