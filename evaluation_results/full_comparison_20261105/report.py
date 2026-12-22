import json,csv
from pathlib import Path
p=Path(__file__).parent;s=json.loads((p/'summary.json').read_text());a=json.loads((p/'audio.json').read_text());runs=json.loads((p/'runs.json').read_text())
names={'control':'車控','repair':'維修 RAG','conversation':'一般對話'}
lines=['# 兩套系統完整重測（2026-11-05）','', '同一輪測試：每組暖機 1 次，正式測試 3 次；WTL/Whisper 交替先後順序，共 24 次。時間為正式 3 次算術平均。所有音檔為先前產生的 PrimeTTS 中文合成語音，16 kHz。','', '|分支|音檔文字|音檔長度（秒）|','|---|---|---:|']
for v in a:lines.append(f"|{names[v['branch']]}|{v['prompt']}|{v['audio_s']:.3f}|")
lines+=['','|分支|系統|辨識秒|分類秒|Router 秒|RAG 檢索秒|回答處理秒|總秒|','|---|---|---:|---:|---:|---:|---:|---:|']
for r in s:lines.append('|'+ '|'.join([names[r['branch']],r['backend']]+[f"{r[k]:.3f}" for k in ['asr_s','classify_s','router_s','retrieval_s','answer_s','total_s']])+'|')
lines+=['','|WTL 分支|前處理秒|Encoder 秒|Projector 秒|Qwen prefill 秒|Qwen 生成秒|Qwen 整體秒|','|---|---:|---:|---:|---:|---:|---:|']
for r in s:
 if r['backend']=='wtl':lines.append('|'+ '|'.join([names[r['branch']]]+[f"{r['wtl_stages'][k]:.3f}" for k in ['preprocess_s','encoder_s','projector_s','qwen_prefill_s','qwen_generate_s','qwen_s']])+'|')
lines+=['','|分支|系統|分類輸出 tokens|分類 tokens/s|回答輸出 tokens|回答 tokens/s|','|---|---|---:|---:|---:|---:|']
for r in s:lines.append('|'+ '|'.join([names[r['branch']],r['backend']]+[f"{r[k]:.2f}" if r[k] is not None else '不適用' for k in ['classify_mean_output_tokens','classify_tokens_per_second','answer_mean_output_tokens','answer_tokens_per_second']])+'|')
lines+=['','Token 速度 = 三次輸出 token 總數 / 三次 LLM 呼叫時間總和，包含 prompt 處理，並非純 decode 速度。車控沒有額外回答 LLM；本次維修命中 named_fault_original，直接回覆手冊，沒有回答生成。','', '|分支|系統|實際辨識結果|','|---|---|---|']
for r in s:lines.append(f"|{names[r['branch']]}|{r['backend']}|{'；'.join(r['transcripts'])}|")
lines+=['','車控實際路由（正式三次）：']
for b in ['wtl','whisper']:
 results=[[(v.get('skill'),v.get('arguments')) for v in r['routes']] for r in runs if r['run']>0 and r['branch']=='control' and r['backend']==b]
 lines.append(f'- {b}: {results}');print(b,results)
lines+=['','計時範圍與限制：','- 使用正式模型 Qwen3.5-2B-Q5_K_M.gguf、faster-whisper-medium CUDA float16 與既有 WTL projector；Projector 在 CPU。','- WTL 前處理包含 WAV 讀取及 mel；Encoder 包含編碼結果傳回 CPU；Projector 包含特徵裁切及輸出轉換。Qwen 整體包含 prefill、生成和資源清理；均在同步結果取得後結束計時。','- 完整 Whisper 辨識時間包含 Encoder、Decoder、語言偵測及前處理，未另拆分。','- RAG 透過本機 HTTP API，含傳輸時間。Router 使用 dry-run；不會送出 CAN。','- 總時間由現成 WAV 至文字回答或 Router 驗證完成，不含模型載入、錄音、TTS、HMI 更新或 CAN 執行。','- 本輪全部數據一起重測，未混用前輪數值；分類後的程式記帳、四捨五入會造成微小差異。','- 原始逐次記錄包含暖機、token usage、完整回答及實際命令，見 runs.json。正式 HMI 與解碼器檔案未修改。']
(p/'REPORT.md').write_text('\n'.join(lines)+'\n')
flat=[]
for r in s:
 f={k:v for k,v in r.items() if k not in ['wtl_stages','transcripts','modes']};f.update({'wtl_'+k:v for k,v in r['wtl_stages'].items()});f['transcript']='；'.join(r['transcripts']);flat.append(f)
keys=list(dict.fromkeys(k for f in flat for k in f))
with (p/'summary.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows(flat)
assert len(runs)==24 and len([r for r in runs if not r['warmup']])==18
for r in runs:
 assert abs(r['total_s']-r['asr_s']-r['classify_s']-r['branch_s'])<1e-6
print('24 runs validated; report and CSV saved')
