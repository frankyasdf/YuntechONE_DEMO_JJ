# HMI 語音辨識模式

在專案目錄執行原本的指令，仍使用 WTL：

```bash
./start_vehicle_hmi_can.sh
```

僅這次啟動改用完整 Whisper：

```bash
./start_vehicle_hmi_can.sh --asr whisper
```

明確指定 WTL：

```bash
./start_vehicle_hmi_can.sh --asr wtl
```

完整 Whisper 使用既有 `transcribe_fast()`，經 Whisper Encoder＋Decoder 產生轉錄文字；不載入 WTL Projector，也不使用 Qwen 做語音解碼。轉錄結果繼續交給既有的文字清理、Qwen 意圖分類、工具／CAN 車控、RAG 與 TTS 流程。

完整 Whisper 的自動辨識限制為中文／英文。正常偵測為中文或英文且結果無異常時，只完成一次解碼。若原始偵測為 `ca`、韓文等其他語言，則中英都解碼，比較重複程度與解碼分數，即使第一個結果通順也會比較，避免漏掉「open the window」被辨識成「開頭的文化」這類錯誤。正常中英偵測若出現重複尾句、空白或非中英文字，也會補辨識另一語言。Qwen 與 TTS 使用採用結果的語言，中文的 OBC／DC／MCU 縮寫問題仍使用中文。若沒有可用中英分數，或比較後仍只有非中英文字，會要求重新錄音。此處理只套用於完整 Whisper，WTL 路徑保持原設定。

WTL 模式仍使用原本的 Whisper Encoder、Projector 權重、常駐 Qwen、語音鎖與 token 上限。兩種模式均讀取同一段未降噪錄音；模式只在啟動時選取，不會改變正在執行中的 HMI。

也可用 `YUNTECH_ASR_BACKEND=whisper ./start_vehicle_hmi_can.sh` 選擇單次啟動模式。`--asr` 優先於環境變數；未指定時預設 WTL。查看說明使用 `./start_vehicle_hmi_can.sh --help`。

不啟動模型、麥克風、HMI 或 CAN 的切換驗證：

```bash
/home/nvidia/miniconda3/envs/LLM/bin/python -m unittest test_speech_frontend test_whisper_bilingual -v
bash -n start_vehicle_hmi_can.sh
```
