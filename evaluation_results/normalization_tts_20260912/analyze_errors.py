"""Post-evaluation diagnostic analysis; does not alter outcome labels."""
import json
from pathlib import Path
from score_canonical import normalized

OUT = Path(__file__).resolve().parent
rows = json.loads((OUT/'scored.json').read_text())
groups = {'equivalent_script_evidence': [], 'rewritten_evidence': [], 'other_skill_failure': []}
details = []
for r in rows:
    if r['group'] != 'supported' or r['skill_correct']:
        continue
    rejected = r['decision'].get('_evidence_rejected', [])
    # Only call it a verbatim-evidence failure if the logged fragment demonstrably
    # fails the production substring requirement. Other causes stay unassigned.
    invalid = [e for e in rejected if e.strip().casefold() not in r['whisper_text'].strip().casefold()]
    if invalid:
        category = 'equivalent_script_evidence' if all(normalized(e) in normalized(r['whisper_text']) for e in invalid) else 'rewritten_evidence'
    else:
        category = 'other_skill_failure'
    groups[category].append(r['id'])
    details.append({'id': r['id'], 'category': category, 'reference': r['reference'],
                    'whisper': r['whisper_text'], 'normalized': r['normalized_text'],
                    'rejected_evidence': rejected, 'expected': r['expected_skill'],
                    'actual': r['predicted_skills']})
(OUT/'error_analysis.json').write_text(json.dumps({'categories':groups,'details':details},ensure_ascii=False,indent=2),encoding='utf-8')
labels = {'equivalent_script_evidence': '原文證據字形不同，經繁簡一致化後可對上原文',
          'rewritten_evidence': '原文證據內容被改寫，一致化後仍不是原文片段',
          'other_skill_failure': '其餘技能失敗（不從現有日誌推定單一原因）'}
lines = ['# 錯誤診斷補充', '',
         '本檔為測試後的程式與輸出核對，不更動任何評分，也未修改正式系統。', '',
         '`llm_intent_classifier.py` 的 `_evidence_is_verbatim` 要求 evidence 為原始輸入的逐字片段；只做 casefold，不做繁簡轉換。若 Qwen 將 evidence 改成繁體或改寫句子，即可能在 `_normalize` 遭拒。分類後回傳的 normalized_text 仍可能正確，所以文字匹配與技能回傳必須分開計分。', '',
         '|受支援指令的技能失敗類別|筆數|ID|', '|---|---:|---|']
for key, ids in groups.items():
    lines.append(f'|{labels[key]}|{len(ids)}|{", ".join(ids) or "無"}|')
lines += ['', '以上分類依回傳決策的 `_evidence_rejected` 與程式條件判讀，不代表已驗證修正方案。字形一致化只用於診斷與計分，未套用到被測系統。', '',
          '## 逐筆技能失敗', '', '|ID|Whisper 原文|正規化文字|被拒絕的 evidence|類別|', '|---|---|---|---|---|']
for r in details:
    values = [r['id'],r['whisper'],r['normalized'],'；'.join(r['rejected_evidence']),labels[r['category']]]
    lines.append('|'+'|'.join(str(v).replace('|','／').replace('\n',' ') for v in values)+'|')
lines += ['', '## 與正式文字清理流程的核對', '',
          '`production_cleanup_check.json` 比對全部 80 筆 Whisper 原文與正式 `clean_transcribed_text` 的輸出；這批資料沒有差異，因此直接將原文交給分類器並未跳過本批會生效的文字清理。', '',
          '合成語音中「近燈／鏡燈／靜燈」等差異仍應由人員播放 WAV 確認，因 CER 的參考是合成提示文字，並非獨立人工逐字稿。', '']
(OUT/'錯誤分析.md').write_text('\n'.join(lines),encoding='utf-8')
print(json.dumps(groups,ensure_ascii=False,indent=2))
