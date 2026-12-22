# YunTech ONE 車載語音 HMI

目錄已於 2026-11-09 分類整理；測試與實驗執行方式請見 [目錄導覽](DIRECTORY_GUIDE.md)。

整合語音辨識、Qwen 意圖分類、工具／CAN 車控、維修手冊 RAG、車況告警與 TTS 語音回覆。

目前預設使用 **WTL 路徑**，也可在啟動時指定使用完整 Whisper。兩種辨識方式產生的文字，皆交給既有的 Qwen 路由、車控及問答流程。

## 快速啟動

先進入專案目錄：

```bash
cd /home/nvidia/YuntechONE_DEMO_JJ
```

### 使用 WTL（預設）

```bash
./start_vehicle_hmi_can.sh
```

也可明確指定 WTL：

```bash
./start_vehicle_hmi_can.sh --asr wtl
```

### 使用完整 Whisper

```bash
./start_vehicle_hmi_can.sh --asr whisper
```

此模式由 Whisper Encoder＋Decoder 完成語音轉文字，不載入 WTL Projector；Qwen 繼續負責後續意圖分類及文字回答。

完整 Whisper 自動辨識限定中文／英文。正常偵測為中文或英文且結果無異常時，只解碼一次。偵測為 `ca`、韓文等其他語言時，即使首個中文或英文結果通順，也會完成中英兩種解碼，比較重複程度與解碼分數後擇優；避免英文指令被辨識成「開頭的文化」這類不重複的中文。正常中英偵測若出現重複尾句、空白或非中英文字，也會補辨識另一語言。沒有可用中英分數，或比較後仍只有非中英文字時，會要求重錄。Qwen 正規化與 TTS 使用最後採用結果的語言，中文的 OBC／DC／MCU 縮寫問題仍使用中文。WTL 路徑保持原設定。

### 查看說明與結束程式

```bash
./start_vehicle_hmi_can.sh --help
```

在啟動程式的終端機按 `Ctrl+C` 結束。辨識模式在啟動時決定；若要切換，先結束目前程式，再用指定模式重新啟動。

`--asr whisper` 只影響該次啟動，不會記住為新的預設。未設定 `YUNTECH_ASR_BACKEND` 時，下次不帶參數仍使用 WTL。

## 兩種語音辨識路徑

| 模式 | 語音轉文字流程 | 是否載入 WTL 權重 |
| --- | --- | --- |
| `wtl`（預設） | 音訊 → Whisper Encoder → WTL Projector → Qwen 解碼成文字 | 是 |
| `whisper` | 音訊 → Whisper Encoder → Whisper Decoder → 文字 | 否 |

WTL 將 Whisper 的 1024 維語音特徵轉接為 Qwen 使用的 2048 維向量。完整 Whisper 則使用既有的 `transcribe_fast()` 完成辨識。兩種模式均讀取同一段未降噪錄音，並只預熱本次選用的辨識路徑。

## 啟動後的系統流程

1. 啟動維修手冊 RAG API：`http://127.0.0.1:8010`。
2. 載入 Whisper、Qwen、所選語音辨識路徑、喚醒詞及 TTS。
3. 啟動 HMI，透過 OpenWakeWord 或 HMI 語音按鍵觸發指令錄音。
4. 將辨識文字交給 Qwen，進行工具呼叫、維修手冊查詢或一般對話，再顯示結果並播報。
5. 同時接收 CAN 車況，依異常規則產生 HMI 告警與語音提示。

維修問題先由 Qwen 判斷對應章節。若能在目前手冊的章節索引中找到完整章節，便直接取該章交給 Qwen 回答；沒有明確章節時，再使用 E5／Reranker 語意檢索。具體症狀問題仍會呼叫 Qwen 生成答案，單純故障名稱則保留直接顯示手冊原文的方式。檢索會排除目錄，並合併同一來源段落，避免把大量引用行號與無關元件送入模型。

一般維修回答依「問題＋實際手冊內容」整理適用的檢查方向，項目數不固定，每項須說明具體要查看的異常，避免只回覆標題或為湊數補項。例如電池章節有接頭端子與冷卻迴路兩個方向，其他章節依各自內容處理。明確要求「完整查修步驟」時保留完整回答模式。畫面保留全部回答及完整安全警告，語音讀出安全指示與各元件的一項檢查重點，其他內容請看畫面。空白、重複的「警告：」會被整理為完整的原文警告。

啟動時預先準備維修文件查詢。預設只準備文件與章節，不需為已確定章節的問題載入額外語意模型；若希望同時預載 E5／Reranker，可設定 `YUNTECH_RAG_PREWARM=full`，首次啟動會較久並使用更多記憶體。計時紀錄會分別列出檢索、Qwen 生成、來源檢查、TTS 合成與播放時間；「本輪指令處理時間」從辨識開始計算到播報結束。

車控要求會交給 Router 檢查工具名稱及合法參數。對於「把車窗跟車燈都關起來」這類明確共用開關動作的複合命令，程式會從原句依序建立「全部車窗關閉」（`1200`）與「近燈關閉」（`0500`），再交給 Router 處理。未指定燈種的「車燈」沿用工具目錄的近燈規則。此處支援車窗、天窗、近燈及遠燈的明確共用動作；其他語句繼續由 Qwen 分類。

車控的 `e`／`_evidence` 僅供紀錄，不檢查是否逐字出現在原句。改寫、翻譯或未提供證據文字，都不會因此擋住 Qwen 的車控要求；工具名稱或參數無效時仍由 Router 拒絕。

啟動腳本會設定 `VEHICLE_HMI_ENABLE_CAN=1` 與 `YUNTECH_REAL_EXECUTION=1`，開啟 CAN 車況接收與實際車控命令。腳本結束時會清理它啟動的 RAG API 子程序。

## 執行環境與模型

目前啟動腳本使用這台機器上的 LLM Conda 環境：

```text
/home/nvidia/miniconda3/envs/LLM/bin/python
```

腳本會自動使用上述 Python，不需要另外執行 `conda activate`。搬移至其他機器時，需確認腳本中的 `LLM_PYTHON` 路徑，以及模型、音訊、桌面與 CAN 環境。

| 項目 | 預設位置 |
| --- | --- |
| Whisper Medium | `Whisper_Models/faster-whisper-medium` |
| WTL Projector | `WTL_model/projector_best.safetensors` |
| Qwen GGUF | `/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf` |
| 喚醒詞 | `Wake_Models/hey_yuntek_one_tcn_self_0820.onnx` |
| 中文 TTS | `TTS_Models/PrimeTTS` |
| 英文 TTS | `TTS_Models/vits-piper-en_US-lessac-medium` |
| 預熱音檔 | `audio/test.wav` |
| OCR／RAG 專案 | `/home/nvidia/Unlimited-OCR` |

啟動腳本設定 `HF_HUB_OFFLINE=1` 與 `TRANSFORMERS_OFFLINE=1`，模型需事先備妥。維修手冊預設選擇 `故障查修.pdf`。當 PDF 指紋與專案的 `RAG/vector_toc_step` 章節索引一致時，會優先使用該索引及 PDF 原文；不一致時，改用 OCR 專案的 `flash/vector`。OCR 預處理文件仍從 `flash/rag/catalog.json` 尋找。明確設定 `YUNTECH_RAG_VECTOR_DIR` 可指定其他索引。

## 常用環境變數

| 變數 | 預設值／用途 |
| --- | --- |
| `YUNTECH_ASR_BACKEND` | `wtl`；也可設為 `whisper`，但 `--asr` 參數優先 |
| `YUNTECH_WHISPER_MODEL` | `./Whisper_Models/faster-whisper-medium` |
| `YUNTECH_QWEN_MODEL` | 上表的 Qwen GGUF 路徑 |
| `YUNTECH_SPEECH_PROJECTOR` | `WTL_model/projector_best.safetensors`，僅 WTL 使用 |
| `YUNTECH_SPEECH_PROJECTOR_DEVICE` | `cpu`，WTL Projector 的執行裝置 |
| `YUNTECH_SPEECH_QWEN_MAX_TOKENS` | `64`，WTL 路徑的語音解碼 token 上限 |
| `YUNTECH_CAN_CHANNEL` | `can0` |
| `YUNTECH_CAN_INTERFACE` | `socketcan` |
| `YUNTECH_REPAIR_MANUAL` | `故障查修.pdf`，OCR 文件目錄中的來源檔名 |
| `YUNTECH_RAG_VECTOR_DIR` | 指定維修索引；未設定時優先使用與 PDF 指紋一致的章節索引 |
| `YUNTECH_RAG_PREWARM` | `1`：準備文件查詢；`full`：同時預載語意模型；`0`：略過預熱 |
| `YUNTECH_MUSIC_DIR` | 專案內的 `歌單` 目錄 |

例如，只為這次啟動指定完整 Whisper：

```bash
YUNTECH_ASR_BACKEND=whisper ./start_vehicle_hmi_can.sh
```

若曾在終端機以 `export` 設定此變數，它會繼續影響該終端機之後的啟動。使用 `--asr wtl` 可明確選回 WTL。

## 主要程式

| 檔案 | 功能 |
| --- | --- |
| [start_vehicle_hmi_can.sh](start_vehicle_hmi_can.sh) | 啟動入口、ASR 模式參數與 RAG API 子程序管理 |
| [demov4.2_orin.py](demov4.2_orin.py) | HMI 主流程、錄音、Qwen 路由與 CAN 告警 |
| [speech_frontend.py](speech_frontend.py) | 選擇 WTL 或完整 Whisper，處理預熱及轉錄 |
| [speech_qwen_decoder.py](speech_qwen_decoder.py) | Whisper Encoder → WTL → Qwen 語音解碼 |
| [llm_intent_classifier.py](llm_intent_classifier.py) | Qwen 意圖分類與文字對話 |
| [command_source_rules.py](command_source_rules.py) | 明確控制語句的原文解析與開關方向校正 |
| [skill_router.py](skill_router.py) | 工具參數與規則驗證 |
| [vehicle_fault_rag_api.py](vehicle_fault_rag_api.py) | 維修手冊文件檢索 API |
| [repair_generation.py](repair_generation.py) | Qwen 維修答案生成，內部使用短引用編號並還原 PDF 來源 |
| [repair_text.py](repair_text.py) | 完整警告整理與精簡朗讀 |
| [both_whisper_LLM.py](both_whisper_LLM.py) | 完整 Whisper 與 WTL 的音檔對照測試，會依序執行兩條路徑 |
| [ASR_MODES.md](ASR_MODES.md) | ASR 模式切換的簡要說明 |

語音維修問答在命中手冊後，畫面會先顯示「已找到維修手冊」。每章只生成一次；一般短答最多 320 tokens，解碼時逐 token 檢查 12 秒時間上限，不再隨章節項目數放大額度。要求完整流程時最多 1800 tokens、45 秒。時間檢查需等待當前模型計算完成，不是整輪錄音、分類、排隊及 TTS 的總耗時保證。

若答案超時、截斷或未通過來源檢查，畫面改顯示該章所有檢查項目的原文摘錄及 PDF 頁碼，保留安全提醒；要求完整流程時顯示章節原文與判定分支。只有檢索確實未命中時才顯示「找不到足夠相關內容」；服務故障會提示「無法讀取維修手冊」。修改後需重新啟動 HMI 主程式才會載入。

## 不啟動硬體的驗證

```bash
/home/nvidia/miniconda3/envs/LLM/bin/python -m unittest test_speech_frontend test_whisper_bilingual -v
/home/nvidia/miniconda3/envs/LLM/bin/python -m unittest test_compound_control_requests test_polite_control_requests test_headlight_command_consistency test_classifier_command_consistency -v
/home/nvidia/miniconda3/envs/LLM/bin/python -m unittest test_repair_optimization test_vehicle_fault_indexed_pdf test_vehicle_fault_retrieval test_repair_generation test_repair_answer test_repair_speech -v
bash -n start_vehicle_hmi_can.sh
```

這些測試驗證預設 WTL、完整 Whisper、參數優先序、預熱、惰性轉錄結果，以及車控方向、複合命令、改寫證據的接受與 Router 參數檢查。測試使用模擬物件與模擬啟動程序，不載入模型，也不啟動麥克風、HMI 或 CAN。
