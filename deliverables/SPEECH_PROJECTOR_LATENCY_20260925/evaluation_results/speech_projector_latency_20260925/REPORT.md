# Whisper Decoder 省略路徑：語音交給 LLM 前的延遲實測

測試日期：2026-09-25（Asia/Taipei）。本報告回答「訓練的 WTL Projector 讓語音從 Whisper 走到 LLM 快多少」。**主要數字以目前主程式實際使用的 `SpeechQwenDecoder.transcribe()` 為準**。

另已對使用者指定的 1.920 秒「打開車窗」錄音追加配對測試：兩條路徑皆 5/5 正確轉錄，正式 Projector 路徑平均節省 **974 ms（44.7%）**，分類器及 dry-run Router 判為全部車窗開啟。細節及逐次證據見 [指定錄音報告](user_window_recording/REPORT.md)。此結果是單一音檔重複測試，與下方三段音檔的平均值分開呈現。

## 被比較的兩條路徑

```mermaid
flowchart LR
    A[同一 WAV 音檔] --> B[Whisper Medium 特徵提取與 Encoder]
    B --> C[原路徑：Whisper Decoder 產生文字]
    B --> D[現行路徑：訓練的 WTL Projector]
    D --> E[Qwen3.5-2B 逐 token 產生文字]
    C --> F[文字可交給後續 LLM]
    E --> F
```

現行路徑確實**沒有呼叫 Whisper Decoder**，但仍由 Qwen 自回歸產生轉錄文字，不能描述成「完全不需要文字解碼」。車載啟動腳本 `start_vehicle_hmi_can.sh` 進入 `demov4.2_orin.py`，目前語音迴圈呼叫 `speech_qwen_decoder.py`。兩路都保留 Whisper Medium Encoder；訓練權重是 `WTL_model/projector_best.safetensors`，Qwen 為 `/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf`。這次語音測速使用的是 **2B**，先前 OCR／Ragas 問答的 **9B** 是另一個測試對象。

## 正式語音路徑配對測速：主要結果

量測範圍為「既有音檔開始處理 → 完整轉錄文字可交給 LLM」。同一台 Orin GPU、同一份 Whisper、同一份音檔；模型各載入一次，載入時間排除。每段交替順序跑 5 組配對，第 1 組暖機排除，合計 **3 段音檔 × 4 組有效配對 = 12 組**。Whisper 完整解碼基準使用 `demov4.2_orin.py` 保留的 `transcribe_fast` 設定（包括 beam 1、VAD 開啟）；現行路徑直接呼叫正式 `SpeechQwenDecoder.transcribe()`，Qwen 最多 64 個轉錄 token。逐次轉錄與延遲見 [paired_runs.csv](production_frontend/paired_runs.csv)，設定及摘要見 [summary.json](production_frontend/summary.json)。

| 音檔 | 音長 | 完整 Whisper 平均 | Projector＋Qwen 平均 | 平均節省 | 延遲降低 | 速度倍數 |
|---|---:|---:|---:|---:|---:|---:|
| 合成單指令「開啟天窗」 | 1.245 秒 | 2,128.5 ms | 1,110.6 ms | 1,017.9 ms | **47.8%** | 1.92× |
| 合成三指令 | 3.647 秒 | 2,311.0 ms | 1,676.8 ms | 634.2 ms | **27.4%** | 1.38× |
| 專案 `audio/test.wav` | 8.390 秒 | 3,149.1 ms | 2,415.4 ms | 733.7 ms | **23.3%** | 1.30× |
| **12 組等權合併** | — | **2,529.5 ms** | **1,734.3 ms** | **795.3 ms** | **31.4%** | **1.46×** |

公式：`延遲降低 = (完整 Whisper 時間 − 現行路徑時間) / 完整 Whisper 時間`；合併列是 12 次的各路平均比值，並非 12 個百分比的算術平均。這三種音長均有延遲收益，但只有 3 段不同音檔，**31.4% 是本批樣本的實測值，不是對所有語句的保證**。

## 轉錄品質觀察

速度不能與車控可用率畫等號。單指令音檔檔名標示「開啟天窗」，完整 Whisper 多次輸出「張開啟天堂」，Projector 路徑多次輸出「打開幾天堂／打開幾天前」，兩者都偏離指令。三指令音檔的兩路轉錄也均明顯失真，Projector 路徑有一次變成「搭騎機車、高爾夫球車……」。`audio/test.wav` 兩路的核心文字大致相同，但有一次 Projector 把尾段「壓歲書」變成「壓歲錢」。以上是逐次輸出的定性觀察；本輪沒有獨立人工聽打標註，**不計算 CER／WER 或車控指令成功率**。

## 補充：獨立 benchmark 的整段回答時間

專案原有 `both_whisper_LLM.py` 也用同三段音檔跑了配對測速。它重建相同 Encoder／Projector／Qwen 架構，再讓兩路轉錄各送入**同設定的中性 Qwen 文字回答**，不是實際車載意圖分類器。共 13 組有效配對：語音前段平均 2,573.3 → 1,670.1 ms，降低 35.1%；含中性 Qwen 回答為 5,020.6 → 4,014.8 ms，降低 20.0%。逐次資料：

- [單指令 CSV](chinese_single_command.csv)：5 組有效配對；語音前段降低 49.4%，含回答降低 29.5%。
- [三指令 CSV](chinese_triple_command.csv)：4 組有效配對；語音前段降低 34.6%，含回答降低 18.8%。
- [測試音檔 CSV](test_audio.csv)：4 組有效配對；語音前段降低 23.2%，含回答降低 12.3%。

補充實驗的 Qwen 回答內容、token 數隨轉錄不同而變，所以 **20.0% 不是正式 HMI／CAN 完整流程的加速率**。要回答目前專題「語音進入 LLM 前」的延遲，應引用上方直接呼叫正式 `SpeechQwenDecoder` 的 **31.4%**。

## 可主張與尚未驗證的範圍

可主張：在這 3 段音檔、12 組有效配對、同一台 Orin GPU 上，現行訓練 Projector 路徑讓**轉錄文字交給 LLM 前**的平均耗時減少 **795 ms（31.4%）**。

本輪從已存在的 WAV 開始計時，沒有包含喚醒、麥克風錄音、降噪、`LLMIntentClassifier` 正規化與路由、維修 RAG、CAN 送出、HMI、TTS、重試或模型啟動時間。它不是說完話到車輛動作完成的端到端加速率。原完整 Whisper 路徑是以主程式保留設定重建的比較基準；目前正式主迴圈使用 Projector 路徑。三段音檔中兩段是合成車控語音，一段是專案測試音檔，不能代表多說話者或車內噪音環境。

## 重現

主要程式：[benchmark_production_speech_frontend.py](../../tools/benchmark_production_speech_frontend.py)。在專案根目錄及 Jetson GPU 可用的環境執行：

```bash
/home/nvidia/miniconda3/envs/LLM/bin/python tools/benchmark_production_speech_frontend.py \
  --audio audio/tts_examples/01_單一指令_開啟天窗.wav \
          audio/tts_examples/03_三指令_開啟天窗_提高音量_降低溫度.wav \
          audio/test.wav \
  --out evaluation_results/speech_projector_latency_YYYYMMDD/production_frontend
```

重現程式不會覆蓋已存在的 `paired_runs.csv` 或 `summary.json`。模型檔仍位於原專案路徑，沒有複製進結果目錄。
