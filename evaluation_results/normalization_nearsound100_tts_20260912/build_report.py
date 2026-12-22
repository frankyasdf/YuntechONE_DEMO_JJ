"""Report near-sound recovery separately from Whisper's own restoration."""
import html
import json
from pathlib import Path

OUT=Path(__file__).resolve().parent
rows=json.loads((OUT/'scored.json').read_text())
s=json.loads((OUT/'summary.json').read_text())
g=s['groups'];near=g['near_sound'];clean=g['clean']
def ratio(count,total):return f'{count}/{total}（{100*count/total:.1f}%）' if total else '不適用（分母為 0）'
def outcome(r):
    if r['before_correct'] and r['after_correct']:return 'Whisper 已符合；Qwen 保持'
    if r['before_correct'] and not r['after_correct']:return 'Qwen 改錯'
    if not r['before_correct'] and r['after_correct']:return 'Qwen 救回'
    return '正規化後仍未匹配'
lines=['# 唸錯／近音詞 → 正確指令：實測結果','',
       f'已用專案 PrimeTTS 產生 100 組正確／近音說法，共 200 段音檔（{s["audio_seconds"]:.2f} 秒），逐段經 Whisper medium 與 Qwen3.5-2B。TTS 確實使用近音文字合成；未人工修改 Whisper 結果。','',
       '本輪為 20 種意圖各 5 種句型，共 100 組配對；不是 100 種獨立意圖。含前次已觀察的 20 組句型，全部重新合成與推論，屬擴充開發期測試，並非未知保留測試集。','', '## 主要結果','',
       '|指標|正確說法（100 句）|故意近音說法（100 句）|','|---|---:|---:|',
       f'|Whisper 輸出已匹配預期指令|{ratio(clean["before_command_correct"],100)}|{ratio(near["before_command_correct"],100)}|',
       f'|Qwen 正規化後匹配預期指令|{ratio(clean["after_command_correct"],100)}|{ratio(near["after_command_correct"],100)}|',
       f'|匹配率變化|{clean["command_accuracy_percentage_point_change"]:+.1f} 個百分點|{near["command_accuracy_percentage_point_change"]:+.1f} 個百分點|',
       f'|Qwen 新救回|{len(clean["corrected_ids"])} 筆|{len(near["corrected_ids"])} 筆|',
       f'|Qwen 改錯|{len(clean["regressed_ids"])} 筆|{len(near["regressed_ids"])} 筆|',
       f'|回傳技能及參數完全正確|{ratio(clean["skill_correct"],100)}|{ratio(near["skill_correct"],100)}|','',
       f'**近音組的條件式救回率：{ratio(len(near["corrected_ids"]),near["asr_not_intended_n"])}。** 分母只計 Whisper 尚未匹配預期指令的 {near["asr_not_intended_n"]} 筆；Whisper 已自行還原的 {near["before_command_correct"]} 筆不歸功於 Qwen。','',
       '「匹配」使用預先固定的目標、動作與左右側別規則，並非獨立人工語意評分。技能結果另計，因文字修正正確仍可能沒有回傳正確工具。','',
       '## 全部近音案例','',
       '|ID|原本要表達|TTS 故意唸出|Whisper 實際輸出|Qwen 正規化|還原歸因|技能正確|',
       '|---|---|---|---|---|---|---|']
for r in rows:
    if r['group']!='near_sound':continue
    values=[r['pair_id'],r['intended_reference'],r['reference'],r['whisper_text'],r['normalized_text'],outcome(r),'是' if r['skill_correct'] else '否']
    lines.append('|'+'|'.join(str(v).replace('|','／').replace('\n',' ') for v in values)+'|')
lines+=['','## 分段推論時間（秒）','','|階段|平均|中位數|p95|','|---|---:|---:|---:|']
for key,label in [('whisper_seconds','Whisper'),('qwen_seconds','Qwen')]:
    t=s[key];lines.append(f'|{label}|{t["mean"]:.3f}|{t["median"]:.3f}|{t["p95_nearest_rank"]:.3f}|')
lines+=['','模型分開載入，載入時間另保存在 metadata；不是端到端反應時間。p95 採 nearest-rank；背景負載未隔離。','',
        '## 可補入報告的段落','',
        f'為評估近音語句的意圖還原能力，本研究建立 100 組配對句子，分別以正確說法及人工設計的近音錯誤說法輸入 PrimeTTS v2 Xinran，產生共 200 段語音。例如將「幫我打開車窗」改為「幫我打開車匡」後實際合成語音，再由 Whisper 辨識並交給 Qwen 正規化。在 100 句近音輸入中，Whisper 輸出已有 {near["before_command_correct"]} 句符合預期指令，Qwen 正規化後為 {near["after_command_correct"]} 句，固定規則匹配率由 {100*near["before_command_correct"]/100:.1f}% 變為 {100*near["after_command_correct"]/100:.1f}%。其中 Qwen 新救回 {len(near["corrected_ids"])} 句、改錯 {len(near["regressed_ids"])} 句；以 Whisper 尚未還原的 {near["asr_not_intended_n"]} 句為分母，條件式救回率為 {ratio(len(near["corrected_ids"]),near["asr_not_intended_n"])}。近音組的最終技能及參數完全正確者另為 {near["skill_correct"]}/100。','',
        '本實驗採單一合成聲音與人工近音擾動，測試句子為已知車載功能，尚未經独立人工聽打與語意評分；結果代表這批受控案例的表現，不能外推成真人唸錯、自然 ASR 錯誤或車內噪音環境的普遍準確率。也不能據此主張遇到任何近似名詞都應啟動工具。','',
        '## CER 與資料說明','',
        f'Whisper 相對「實際交給 TTS 的文字」之字面 CER：正確說法 {100*clean["asr_cer_to_spoken_prompt"]:.2f}%，近音說法 {100*near["asr_cer_to_spoken_prompt"]:.2f}%。近音組若被 Whisper 自動修正成原本指令，也會產生字面差異，因此不以此 CER 單獨判斷還原效果。','',
        '- [逐筆結果.csv](逐筆結果.csv)：全部 200 筆，可用試算表開啟。',
        '- [音檔與結果.html](音檔與結果.html)：每句可播放、搜尋及篩選 Qwen 救回案例。',
        '- [實驗方法.md](實驗方法.md)：配對設計、評分與重現方式。',
        '- `manifest.json`：真正唸的文字、原意與預期技能，均在推論前固定。',
        '- `audio/`：200 段 WAV；`tts.json` 保存音訊雜湊。',
        '- `paired.json`：分類器完整回傳決策；`scored.json`、`summary.json`：評分。',
        '- 一般合成語音基線另存於 `../normalization_tts_20260912/`，不與近音組合併計算正確率。','']
(OUT/'結果說明.md').write_text('\n'.join(lines),encoding='utf-8')
page=['<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>近音指令還原測試</title>',
      '<style>body{font-family:system-ui,sans-serif;margin:24px;background:#f5f7fa;color:#172e43}h1{font-size:26px}p{max-width:1100px;line-height:1.65}table{border-collapse:collapse;background:white;width:100%}th,td{padding:12px;border-bottom:1px solid #dae1e8;text-align:left;vertical-align:top}th{background:#e2ebf3;position:sticky;top:0}audio{width:190px}input,select{padding:10px;margin:12px 10px 20px 0}.saved{background:#ebf8ed}.failed{background:#fff0ec}small{color:#5d7081}details{max-width:260px}pre{white-space:pre-wrap}</style>',
      '<h1>100 句近音詞 → 正確指令</h1><p>20 種意圖 × 5 種句型，另有 100 句正確對照。包含先前 20 組句型，全部重新執行。</p>',
      f'<p>100 組配對、200 段合成音檔。近音組：Whisper 已還原 <b>{near["before_command_correct"]}/100</b>；Qwen 正規化後 <b>{near["after_command_correct"]}/100</b>。Qwen 新救回 <b>{len(near["corrected_ids"])} 筆</b>，改錯 <b>{len(near["regressed_ids"])} 筆</b>。工具與參數正確 <b>{near["skill_correct"]}/100</b>。</p>',
      '<p>這是單一 PrimeTTS 聲音的人工近音測試。Whisper 輸出直接交給 Qwen；字形一致化僅用於計分。音檔未經獨立人工聽打驗證，數據不代表真人車內表現。</p>',
      '<input id="q" placeholder="搜尋車匡、車窗或 ID"><select id="kind"><option value="all">全部 200 筆</option value="near_sound" selected>近音 100 筆</option value="clean">正確說法 100 筆</option value="saved">只看 Qwen 救回</option></select>',
      '<p><a href="逐筆結果.csv">下載 CSV</a> · <a href="結果說明.md">結果說明</a> · <a href="實驗方法.md">實驗方法</a></p>',
      '<table><thead><tr><th>ID／音檔</th><th>預期原意</th><th>TTS 真正唸出</th><th>Whisper</th><th>Qwen</th><th>結果</th></tr></thead><tbody>']
for r in sorted(rows,key=lambda r:(int(r['pair_id'][1:]),r['group'])):
    esc=lambda value:html.escape(str(value))
    saved=not r['before_correct'] and r['after_correct']
    cls='saved' if saved else 'failed' if not r['after_correct'] else ''
    decision=esc(json.dumps({'expected':r['expected_skill'],'actual':r['predicted_skills'],'evidence_rejected':r['decision'].get('_evidence_rejected',[])},ensure_ascii=False,indent=2))
    page.append(f'<tr data-group="{r["group"]}" data-saved="{int(saved)}" class="{cls}"><td>{esc(r["pair_id"])} · {"近音" if r["group"]=="near_sound" else "正確說法"}<br><audio controls preload="none" src="{esc(r["audio_file"])}"></audio></td><td>{esc(r["intended_reference"])}</td><td>{esc(r["reference"])}</td><td>{esc(r["whisper_text"])}<br><small>{r["whisper_seconds"]:.3f} 秒</small></td><td>{esc(r["normalized_text"])}<br><small>{r["qwen_seconds"]:.3f} 秒</small></td><td>{esc(outcome(r))}<br>技能：{"正確" if r["skill_correct"] else "不符"}<details><summary>工具與證據</summary><pre>{decision}</pre></details></td></tr>')
page+=['</tbody></table><script>function filter(){let q=document.querySelector("#q").value.toLowerCase(),k=document.querySelector("#kind").value;document.querySelectorAll("tbody tr").forEach(r=>r.hidden=!r.textContent.toLowerCase().includes(q)||(k!=="all"&&(k==="saved"?r.dataset.saved!=="1":r.dataset.group!==k)))}document.querySelector("#q").addEventListener("input",filter);document.querySelector("#kind").addEventListener("change",filter);document.querySelectorAll("audio").forEach(a=>a.addEventListener("play",()=>document.querySelectorAll("audio").forEach(b=>{if(a!==b)b.pause()})));filter()</script></html>']
(OUT/'音檔與結果.html').write_text('\n'.join(page),encoding='utf-8')
print('Report and audio browser written.')
