"""Write a browsable comparison and keep the previous subset definition separate."""
import hashlib
import html
import json
from pathlib import Path
OUT=Path(__file__).resolve().parent
OLD=OUT.parent/'normalization_nearsound100_tts_20260912'
rows=json.loads((OUT/'scored.json').read_text())
original=json.loads((OLD/'scored.json').read_text())
original_by_id={r['id']:r for r in original}
assert len(rows)==200 and len({r['id'] for r in rows})==200
for r in rows:
    prior=original_by_id[r['id']]
    assert r['whisper_text']==prior['whisper_text']
    assert r['expected_skill']==prior['expected_skill']
    assert r['previous_normalized_text']==prior['normalized_text']
meta=json.loads((OUT/'metadata.json').read_text())
assert hashlib.sha256((OUT.parent.parent/'llm_intent_classifier.py').read_bytes()).hexdigest()==meta['classifier_after_sha256']
assert hashlib.sha256((OLD/'scored.json').read_bytes()).hexdigest()==meta['original_scored_sha256']

# Apply the already recorded 78-case selection and acceptance rule unchanged.
subset=json.loads((OLD/'reanalysis_20260914_ambiguity/scored.json').read_text())
selected={r['id']:r for r in subset if r['group']=='near_sound'}
import importlib.util
spec=importlib.util.spec_from_file_location('archived_evaluation',OLD/'evaluate.py')
evaluation=importlib.util.module_from_spec(spec);spec.loader.exec_module(evaluation)
m=evaluation.m
review=[]
for r in rows:
    if r['id'] not in selected:continue
    expected=r['expected_skill'];pred=m.command(r['normalized_text'])
    accepted=r['after_correct'] or (expected==m.skill('audio.volume.set','mute') and pred==m.skill('audio.volume.set','decrease'))
    review.append({'id':r['id'],'previous_accepted':selected[r['id']]['user_accepted_approximation_after'],
                   'accepted':accepted,'skill_correct':r['skill_correct'],'normalized_text':r['normalized_text']})
assert len(review)==78
subset_summary={'n':78,'previous_accepted':sum(r['previous_accepted'] for r in review),
                'accepted':sum(r['accepted'] for r in review),'skill_correct':sum(r['skill_correct'] for r in review),
                'failure_ids':[r['id'] for r in review if not r['accepted']],
                'note':'Same earlier post-hoc exclusions and mute/decrease acceptance; not the full 100-case rate.'}
(OUT/'previous_78_case_subset.json').write_text(json.dumps(subset_summary,ensure_ascii=False,indent=2),encoding='utf-8')
esc=lambda x:html.escape(str(x))
page=['<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>修正前後比較</title>',
      '<style>body{font-family:system-ui,sans-serif;margin:24px;background:#f6f8fa;color:#183047}table{border-collapse:collapse;background:white;width:100%}td,th{padding:10px;border-bottom:1px solid #ddd;text-align:left;vertical-align:top}th{background:#e8eff5;position:sticky;top:0}audio{width:180px}input,select{padding:10px;margin:12px}.bad{background:#fff0eb}pre{white-space:pre-wrap}details{max-width:250px}</style>',
      '<h1>命令校正：修正前後比較</h1><p>100 句近音＋100 句對照，沿用相同 Whisper 原文重跑 Qwen 與程式後處理。沒有重新錄音或執行車控。以下為完整樣本的嚴格評分，沒有排除歧義句或放寬答案。</p>',
      '<input id="q" placeholder="搜尋 ID 或文字"><select id="group"><option value="all">全部 200 筆</option value="near_sound" selected>近音 100 筆</option value="clean">對照 100 筆</option></select><label><input type="checkbox" id="bad">只顯示修正後文字或技能不符</label>',
      '<p><a href="修正與重測結果.md">完整結果</a> · <a href="修正前後逐筆比較.csv">CSV</a></p>',
      '<table><thead><tr><th>樣本／原音檔</th><th>預期原意</th><th>Whisper 原文</th><th>修正前文字</th><th>修正後文字</th><th>技能（前→後）</th></tr></thead><tbody>']
for r in rows:
    bad=not r['after_correct'] or not r['skill_correct']
    audio='../normalization_nearsound100_tts_20260912/'+r['audio_file']
    assert (OUT/audio).is_file()
    detail=esc(json.dumps({'expected':r['expected_skill'],'actual':r['predicted_skills'],'source_override':r['decision'].get('_intent_override'),'evidence_rejected':r['decision'].get('_evidence_rejected',[])},ensure_ascii=False,indent=2))
    page.append(f'<tr data-group="{r["group"]}" data-bad="{int(bad)}" class="{"bad" if bad else ""}"><td>{esc(r["id"])}<br><audio controls preload="none" src="{esc(audio)}"></audio></td><td>{esc(r["intended_reference"])}</td><td>{esc(r["whisper_text"])}</td><td>{esc(r["previous_normalized_text"])}<br>{"符合" if r["previous_after_correct"] else "不符"}</td><td>{esc(r["normalized_text"])}<br>{"符合" if r["after_correct"] else "不符"}</td><td>{"✓" if r["previous_skill_correct"] else "✗"} → {"✓" if r["skill_correct"] else "✗"}<details><summary>工具與原文校正</summary><pre>{detail}</pre></details></td></tr>')
page+=['</tbody></table><script>function filter(){let q=document.querySelector("#q").value.toLowerCase(),g=document.querySelector("#group").value,b=document.querySelector("#bad").checked;document.querySelectorAll("tbody tr").forEach(r=>r.hidden=!r.textContent.toLowerCase().includes(q)||(g!=="all"&&r.dataset.group!==g)||(b&&r.dataset.bad!=="1"))}document.querySelector("#q").addEventListener("input",filter);document.querySelector("#group").addEventListener("change",filter);document.querySelector("#bad").addEventListener("change",filter);document.querySelectorAll("audio").forEach(a=>a.addEventListener("play",()=>document.querySelectorAll("audio").forEach(b=>{if(a!==b)b.pause()})));filter()</script></html>']
(OUT/'修正前後音檔比較.html').write_text('\n'.join(page),encoding='utf-8')
print('Verified 200 identical inputs and preserved baseline. Previous subset:',json.dumps(subset_summary,ensure_ascii=False))
