"""Stratified descriptive counts; preserve fixed primary scoring."""
import json
from pathlib import Path
OUT=Path(__file__).resolve().parent
rows=json.loads((OUT/'scored.json').read_text())
labels={1:'幫我…',2:'請幫我…',3:'麻煩你…',4:'現在幫我…',5:'請把目標＋動作'}
result={}
for field in ['intent_index','variant']:
    result[field]=[]
    for value in sorted({r[field] for r in rows}):
        groups={}
        for condition in ['clean','near_sound']:
            subset=[r for r in rows if r[field]==value and r['group']==condition]
            groups[condition]={'n':len(subset),'before':sum(r['before_correct'] for r in subset),
                              'after':sum(r['after_correct'] for r in subset),
                              'skills':sum(r['skill_correct'] for r in subset),
                              'rescued':sum(not r['before_correct'] and r['after_correct'] for r in subset),
                              'regressed':sum(r['before_correct'] and not r['after_correct'] for r in subset)}
        sample=next(r for r in rows if r[field]==value)
        label=sample['intended_reference'] if field=='intent_index' else labels[value]
        result[field].append({'value':value,'label':label,'groups':groups})
(OUT/'group_analysis.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
lines=['# 分意圖與句型結果','','100 句由 20 種意圖各 5 種說法組成，以下提供分組描述統計，不把句型變體視為 100 個獨立意圖。','']
for field,title in [('intent_index','依控制意圖'),('variant','依句型')]:
    lines += [f'## {title}','','|意圖／句型|每組句數|正確說法：前→後|近音：前→後|近音救回／改錯|近音技能正確|','|---|---:|---:|---:|---:|---:|']
    for item in result[field]:
        clean=item['groups']['clean'];near=item['groups']['near_sound']
        lines.append(f'|{item["label"]}|{near["n"]}|{clean["before"]}→{clean["after"]}|{near["before"]}→{near["after"]}|{near["rescued"]}／{near["regressed"]}|{near["skills"]}/{near["n"]}|')
    lines.append('')
lines+=['## 近音組改錯案例','','|ID|原意|Whisper|Qwen 正規化|技能|','|---|---|---|---|---|']
for r in rows:
    if r['group']=='near_sound' and r['before_correct'] and not r['after_correct']:
        values=[r['id'],r['intended_reference'],r['whisper_text'],r['normalized_text'],json.dumps(r['predicted_skills'],ensure_ascii=False)]
        lines.append('|'+'|'.join(str(x).replace('|','／').replace('\n',' ') for x in values)+'|')
lines+=['','固定規則未命中不一定代表所有人類讀者都會認為錯誤；完整輸出與音檔均保留供獨立核對。','']
(OUT/'分組與錯誤分析.md').write_text('\n'.join(lines),encoding='utf-8')
print('Stratified counts written.')
