import ast
import json
from pathlib import Path
OUT=Path(__file__).resolve().parent
BASE=OUT.parent.parent
rows=json.loads((OUT/'scored.json').read_text())
s=json.loads((OUT/'summary.json').read_text())
smoke=json.loads((OUT/'reported_cases.json').read_text())
def prompt(path):
    tree=ast.parse(path.read_text())
    return next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='SYSTEM_PROMPT' for t in n.targets))
assert prompt(OUT/'llm_intent_classifier.before.py')==prompt(BASE/'llm_intent_classifier.py')
assert len(rows)==200 and len(smoke)==8 and all(r['passed'] for r in smoke)
lines=['# 靜音與近燈命令修正：實際模型重測','','## 修正內容','',
       '- 在分類器後處理加入完整單句原文解析，校正明確的靜音與近燈命令。使用詞序可為「開啟靜音」或「把靜音開啟」，支援既有測試的繁簡與禮貌語。',
       '- 開啟靜音固定對應 mute，取消／關閉／解除靜音對應 unmute；正規化文字與工具参数一起校正。',
       '- 近燈及限定近音詞（靜燈、鏡燈、緊燈、景燈）在明確單句開關命令下對應近燈。警燈不在這條規則內。',
       '- 此校正以原始輸入判斷，保留完整原文作 evidence，不使用模型編造的引用。其他命令仍通過原有逐字引用檢查。',
       '- 規則不處理否定、引述、問題、故障或複合句，這些仍走原有流程；不能把此局部修正當作已解決全系統否定或歧義辨識問題。',
       '- 最終 SYSTEM_PROMPT、模型檔、工具白名單與聲紋要求未改。初次冒煙測試曾試加提示文字並缺少聲紋測試前提，保存在 initial_smoke；最終已撤回提示改動並修正測試前提。','',
       '## 使用者案例與變體：真實 Qwen＋Router dry-run','','|輸入|正規化|工具／參數|結果|','|---|---|---|---|']
for r in smoke:
    d=r['decision'];tools=[{'skill':v['skill'],'arguments':v['arguments']} for v in d['skills']]
    lines.append('|'+ '|'.join([r['text'],d['normalized_text'],json.dumps(tools,ensure_ascii=False),r['route']['status']])+'|')
lines+=['','近燈 dry-run 以模擬已通過聲紋驗證的狀態檢查路由。未驗證時仍回傳 voiceprint_required，兩種路由決策都保存在 reported_cases.json。沒有發送 CAN、播放 TTS 或執行音量變更。','',
        '## 原有 200 筆資料重測','','同一份封存 Whisper 原文重新執行修正後 Qwen classifier，不重新生成 TTS 或執行 Whisper，確保輸入相同。原始 100 句近音與 100 句對照全部納入；沒有沿用事後排除警燈、遠燈／風量歧義或放寬靜音答案的分數。','',
        '|組別|正規化正確：修正前→後|技能與參數完全正確：前→後|','|---|---:|---:|']
for key,label in [('clean','正確說法 100 句'),('near_sound','近音說法 100 句')]:
    g=s['groups'][key]
    lines.append(f'|{label}|{g["previous_normalized_correct"]}→{g["normalized_correct"]}|{g["previous_skill_correct"]}→{g["skill_correct"]}|')
lines += ['',f'本輪 {s["explicit_source_corrections"]} 筆使用新增的原文校正規則。這是「Qwen＋程式後處理」的結果，不是純 Qwen 模型自行改善的證據。測試資料已被用於開發／除錯，不是獨立保留測試。',
          '',f'執行例外：{len(s["errors"])} 筆。Qwen classify 平均 {s["qwen_seconds"]["mean"]:.3f} 秒，p95 {s["qwen_seconds"]["p95_nearest_rank"]:.3f} 秒；不含錄音、ASR、TTS 或實體動作。','',
          '## 修正前已正確、這次變錯的案例','','|組別|文字變錯 ID|技能變錯 ID|','|---|---|---|']
for key in ['clean','near_sound']:
    g=s['groups'][key]
    lines.append(f'|{key}|{", ".join(g["newly_broken_text_ids"]) or "無"}|{", ".join(g["newly_broken_skill_ids"]) or "無"}|')
lines+=['','## 原先剩餘 9 句逐筆核對','','|ID|Whisper|修正前文字|修正後文字|文字符合|技能符合|','|---|---|---|---|---|---|']
old_failures={'P01_near_sound','P42_near_sound','P43_near_sound','P44_near_sound','P64_near_sound','P72_near_sound','P73_near_sound','P75_near_sound','P87_near_sound'}
for r in rows:
    if r['id'] in old_failures:
        values=[r['id'],r['whisper_text'],r['previous_normalized_text'],r['normalized_text'],r['after_correct'],r['skill_correct']]
        lines.append('|'+'|'.join(str(x).replace('|','／').replace('\n',' ') for x in values)+'|')
subset_path=OUT/'previous_78_case_subset.json'
if subset_path.exists():
    subset=json.loads(subset_path.read_text())
    lines+=['','## 先前 78 句子集：同一套排除與接受規則','',
            f'沿用事前已記錄的排除名單及「靜音→降低音量」近似答案規則，文字符合由 {subset["previous_accepted"]}/78 變為 {subset["accepted"]}/78（{100*subset["accepted"]/78:.2f}%）；仍不符合：{", ".join(subset["failure_ids"])}。技能與參數完全正確另為 {subset["skill_correct"]}/78。',
            '', '此處 78 句子集不可與完整 100 句近音組混用。此輪沒有新增排除或改動接受規則。','']
lines+=['','## 使用方式與檔案','','修改已寫入專案 llm_intent_classifier.py。已經運行中的語音程式不會自動重新載入 Python 模組，需重新啟動該程式後再實機測試。未自動停止使用者運行中的程式。','',
        '- 修正前分類器：llm_intent_classifier.before.py。',
        '- 真實模型直接重測：reported_cases.json。',
        '- 200 筆比較：修正前後逐筆比較.csv、scored.json、summary.json。',
        '- 原文校正與引用保護回歸測試：專案 test_classifier_command_consistency.py。',
        '- 此次未將數據改寫進原專題 PDF；保留為獨立可追溯的修正版測試。','']
(OUT/'修正與重測結果.md').write_text('\n'.join(lines),encoding='utf-8')
print('Report written; final prompt matches original.')
