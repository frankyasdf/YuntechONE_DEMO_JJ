# 意圖分類器基準量測（微調前，2026-12-01）

模型：Qwen3.5-2B-Q5_K_M.gguf，使用正式 `LLMIntentClassifier`（n_ctx 4096，正式環境為 8192，temp 0 時輸出相同）。
只輸入文字：沿用 2026-09-12 已存的 Whisper 辨識結果，沒有重新做 TTS/ASR；Router 只跑 dry-run，沒有送出任何 CAN 訊號。
量測時同一台機器還在跑 OCR pipeline 和 train_step_classifier.py，因此延遲偏高，各組延遲數字之間的相對比較仍然有效。

## 準確率

| 組別 | n | LLM 原始類別正確 | 最終結果正確 | 說明 |
|---|---:|---:|---:|---|
| 車控 clean | 100 | 100 | 99 | |
| 車控 near_sound | 100 | 100 | 82 | 類別都對，錯在選工具：原燈／圓燈→應為遠燈卻選近燈（9）、分量→應為風量卻選音量（5）、警燈→選成方向燈（2）、天創／填窗（2） |
| 維修 repair | 36 | 36 | 32 | LLM 原始 fault_id 對 33；程式端 `_fault_matches_text` 把 4 筆正確答案否決（英文和口語說法），1 筆改錯 |
| 其他 other | 24 | 18 | 18 | 6 筆否定句、過去式、轉述被當成車控並執行，例如「不要打開車窗」變成關窗 |

repair／other 共 60 題是 Claude 手寫的（`extra_cases.json`），數量少，只能看趨勢。
車控 200 題是過去調 prompt 時用過的開發集，不是未見過的資料。

## 延遲（同一組 20 題）

| 模式 | prompt tokens | 平均秒 |
|---|---:|---:|
| A 正式：長 prompt 加 prefix KV cache | 3290 | 2.11 |
| B 長 prompt，不用快取 | 3290 | 4.98 |
| C 短 prompt（微調後可達到的下限估計） | 62 | 1.18 |

全部 260 題在 A 模式下：平均 1.89 秒，p95 為 2.19 秒。

## 檔案
- `run.py`：量測腳本
- `results_A.json`：逐題結果，含 LLM 原始輸出
- `latency_B_C.json`：B、C 兩組延遲
- `summary.json`：彙總
- `run.log`：執行紀錄
