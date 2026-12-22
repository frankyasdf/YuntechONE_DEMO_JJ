"""Render the measured results without changing the frozen evaluation rules."""
import html
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent
def read(name):
    return json.loads((OUT/name).read_text(encoding='utf-8'))

def main():
    s = read('summary.json')
    rows = read('scored.json')
    m = read('metadata.json')
    n = s['supported_n']
    pct = lambda count, total: f'{count}/{total}（{100*count/total:.2f}%）'
    lines = [
        '# Whisper＋正規化：PrimeTTS 合成語音實測結果', '',
        f'完成日期：{m["created_local"][:10]}。本次共 {s["n"]} 句、單一 PrimeTTS Xinran 聲音，音訊總長 {s["audio_seconds"]:.2f} 秒；正常語速，未加噪音、未經麥克風。', '',
        '## 主要結果', '',
        '|指標|實測值|', '|---|---|',
        f'|Whisper CER（全體 80 句）|{100*s["before_cer"]:.2f}%|',
        f'|正規化前指令規則匹配|{pct(s["before_command_correct"], n)}|',
        f'|正規化後指令規則匹配|{pct(s["after_command_correct"], n)}|',
        f'|匹配率變化|{s["command_accuracy_percentage_point_change"]:+.2f} 個百分點|',
        f'|修正／改錯|{len(s["corrected_ids"])}／{len(s["regressed_ids"])} 筆|',
        f'|Qwen 技能及參數完全正確|{pct(s["supported_skill_correct"], n)}|',
        f'|否定語句未產生工具|{pct(s["groups"]["negation"]["skill_correct"], 10)}|',
        f'|未支援要求未產生工具|{pct(s["groups"]["unsupported"]["skill_correct"], 10)}|',
        f'|ASR／Qwen 例外或空輸出紀錄|{len(s["asr_error_ids"])}／{len(s["qwen_error_ids"])} 筆|', '',
        '指令匹配的分母為 60 句受支援指令，需目標、動作與側別吻合。否定與未支援各 10 句另計；不把不產生工具混入控制指令成功率。', '',
        '## 分組', '', '|分組|句數|Whisper CER|技能／不產生工具符合预期|', '|---|---:|---:|---:|',
    ]
    labels = {'supported': '受支援控制', 'negation': '否定語句', 'unsupported': '未支援功能'}
    for key, g in s['groups'].items():
        lines.append(f'|{labels[key]}|{g["n"]}|{100*g["before_cer"]:.2f}%|{pct(g["skill_correct"], g["n"])}|')
    lines += ['', '## 分段時間（秒）', '', '|階段|平均|中位數|p95|首筆|模型載入|', '|---|---:|---:|---:|---:|---:|']
    for key, name, load in [('whisper_seconds','Whisper','asr_load_seconds'),('qwen_seconds','Qwen','qwen_load_seconds'),('tts_seconds','TTS 合成','tts_load_seconds')]:
        t = s[key]
        lines.append(f'|{name}|{t["mean"]:.3f}|{t["median"]:.3f}|{t["p95_nearest_rank"]:.3f}|{t["first_sample"]:.3f}|{m[load]:.3f}|')
    lines += ['', 'p95 使用 nearest-rank。載入不含在逐筆推論時間；首筆包含首次推論效應，排除首筆的統計保存在 summary.json。模型分開載入，機器背景負載未控制，此處不能當成正式系統端到端延遲。', '',
              '## 需要核對的案例', '',
              f'規則匹配修正：{", ".join(s["corrected_ids"]) or "無"}。',
              f'規則匹配改錯：{", ".join(s["regressed_ids"]) or "無"}。', '',
              '|ID|原始合成文字|Whisper|Qwen 正規化|前→後匹配|技能符合預期|', '|---|---|---|---|---|---|']
    for r in rows:
        if r['group']=='supported' and r['before_correct'] and r['after_correct'] and r['skill_correct']:
            continue
        if r['group']!='supported' and r['skill_correct']:
            continue
        values = [r['id'],r['reference'],r['whisper_text'],r['normalized_text'],
                  f'{r["before_correct"]} → {r["after_correct"]}' if r['group']=='supported' else '不計',r['skill_correct']]
        lines.append('|'+'|'.join(str(x).replace('|','／').replace('\n',' ') for x in values)+'|')
    lines += ['', '## 報告可用文字（須與限制一起引用）', '',
        f'本研究另建立 80 句單一聲音的中文合成語音測試集，使用系統內建 PrimeTTS v2 Xinran 產生語音，包含 60 句受支援控制指令、10 句否定語句與 10 句未支援要求。每段語音由 Whisper medium 辨識一次，再將相同辨識結果輸入 Qwen3.5-2B 正規化。以合成輸入文字為參考，Whisper 字元錯誤率為 {100*s["before_cer"]:.2f}%。對 60 句控制指令使用同一套預先固定的目標、動作與側別規則，正規化前後匹配率分別為 {100*s["before_command_correct"]/n:.2f}% 與 {100*s["after_command_correct"]/n:.2f}%，變化 {s["command_accuracy_percentage_point_change"]:+.2f} 個百分點；其中 {len(s["corrected_ids"])} 筆由錯轉對，{len(s["regressed_ids"])} 筆由對轉錯。Qwen 工具選擇與參數完全符合預期者為 {s["supported_skill_correct"]}/{n}。', '',
        '本測試的合成輸入尚未經獨立人工聽打核對，部分句型與工具提示例句重疊，且僅使用單一合成聲音、無噪音與無麥克風收音，因此結果僅能作為已知指令範圍的受控測試，不能外推為真人、多說話者或實際車內環境的準確率。規則匹配可能漏掉可接受的同義句，也可能因字面修整而改善；不應將所有匹配改善都解釋成辨識錯字被修正。未啟動實際車控，亦不代表車輛執行成功率。', '',
        '## 資料', '',
        '- `逐筆結果.csv`：可用試算表開啟的全部结果。',
        '- `音檔與結果.html`：可搜尋與播放每句 WAV 的本機檢視頁。',
        '- `audio/`：全部 80 段合成 WAV。',
        '- `manifest.json`、`metadata.json`：固定答案、設定與版本雜湊。',
        '- `asr.json`、`paired.json`、`scored.json`、`summary.json`：完整模型輸出與評分。',
        '- `實驗方法.md`：計分定義、重現步驟及限制。', '',
        f'正規化後相對原句的字面 CER 為 {100*s["after_cer"]:.2f}%，因同義改寫也會增加字面差異，僅保留作參考。',
    ]
    (OUT/'結果說明.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    cards = [('音檔',str(s['n'])),('Whisper CER',f'{100*s["before_cer"]:.2f}%'),
             ('正規化前匹配',pct(s['before_command_correct'],n)),('正規化後匹配',pct(s['after_command_correct'],n)),
             ('技能與參數',pct(s['supported_skill_correct'],n))]
    page = ['<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
        '<title>Whisper＋正規化合成語音實測</title><style>body{font-family:system-ui,sans-serif;background:#f6f8fb;color:#183047;margin:24px}h1{font-size:26px}.cards{display:flex;gap:12px;flex-wrap:wrap}.card{background:white;padding:16px;border-radius:10px;border:1px solid #dce3ec}.card b{display:block;font-size:24px;margin-top:8px}input{padding:12px;width: min(90%,480px);margin:20px 0}table{border-collapse:collapse;width:100%;background:white}th,td{padding:12px;text-align:left;border-bottom:1px solid #ddd;vertical-align:top}th{background:#e9eff6;position:sticky;top:0}.bad{background:#fff0ec}.ok{color:#187044}audio{width:220px}small{color:#53697b}details{max-width:320px}pre{white-space:pre-wrap}p{max-width:1100px;line-height:1.6}</style>',
        '<h1>Whisper＋正規化：80 句合成語音實測</h1><p>PrimeTTS Xinran，單一聲音、正常語速、無附加噪音。指令匹配分母為 60 句；否定與未支援各 10 句另計。音訊未經麥克風重錄，結果不代表真人車內表現。合成輸入尚未經獨立聽打確認。</p>',
        '<div class="cards">']
    for label, value in cards:
        page.append(f'<div class="card">{html.escape(label)}<b>{html.escape(value)}</b></div>')
    page += ['</div><input id="filter" placeholder="搜尋 ID、文字或分組"><label><input type="checkbox" id="errors" style="width:auto">僅顯示匹配／技能待核對</label>',
             '<p><a href="逐筆結果.csv">下載 CSV</a> · <a href="結果說明.md">結果說明</a> · <a href="實驗方法.md">實驗方法</a></p>',
             '<table><thead><tr><th>ID／音檔</th><th>合成輸入</th><th>Whisper</th><th>Qwen 正規化</th><th>匹配／技能</th></tr></thead><tbody>']
    for r in rows:
        bad = not r['skill_correct'] or (r['group']=='supported' and not (r['before_correct'] and r['after_correct']))
        esc = lambda x: html.escape(str(x))
        decision = esc(json.dumps({'expected':r['expected_skill'],'actual':r['predicted_skills']}, ensure_ascii=False, indent=2))
        match = f'{"✓" if r["before_correct"] else "✗"} → {"✓" if r["after_correct"] else "✗"}' if r['group']=='supported' else '不計控制匹配'
        page.append(f'<tr data-bad="{int(bad)}" class="{"bad" if bad else ""}"><td>{esc(r["id"])} · {esc(labels[r["group"]])}<br><audio controls preload="none" src="{esc(r["audio_file"])}"></audio></td><td>{esc(r["reference"])}</td><td>{esc(r["whisper_text"])}<br><small>{r["whisper_seconds"]:.3f} 秒</small></td><td>{esc(r["normalized_text"])}<br><small>{r["qwen_seconds"]:.3f} 秒</small></td><td>{match}<br>技能 {"✓" if r["skill_correct"] else "✗"}<details><summary>技能與參數</summary><pre>{decision}</pre></details></td></tr>')
    page += ['</tbody></table><script>function filter(){let q=document.querySelector("#filter").value.toLowerCase(),e=document.querySelector("#errors").checked;document.querySelectorAll("tbody tr").forEach(r=>r.hidden=(!r.textContent.toLowerCase().includes(q))||(e&&r.dataset.bad!=="1"))}document.querySelector("#filter").addEventListener("input",filter);document.querySelector("#errors").addEventListener("change",filter);document.querySelectorAll("audio").forEach(a=>a.addEventListener("play",()=>document.querySelectorAll("audio").forEach(b=>{if(a!==b)b.pause()})))</script></html>']
    (OUT/'音檔與結果.html').write_text('\n'.join(page), encoding='utf-8')

if __name__ == '__main__':
    main()
