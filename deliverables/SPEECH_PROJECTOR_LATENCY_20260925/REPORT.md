# Whisper → Projector → Qwen 延遲與車控路由實測封存包

## 指定錄音：打開車窗

指定的 1.920 秒真人錄音在完整 Whisper 與現行 Projector＋Qwen 路徑中，暖機後各 5/5 次輸出「打開車窗」。完整 Whisper 平均 2,181.4 ms，現行路徑平均 1,207.4 ms，節省 **974.1 ms（44.7%；1.81 倍速）**。車載 Qwen 意圖分類輸出「打開全部車窗」，dry-run Router 通過 `vehicle.window.all.set(action=open)`，命令碼 `1201`。沒有實際送出 CAN。

完整逐次數據、分類輸出及限制見 [指定錄音報告](evaluation_results/speech_projector_latency_20260925/user_window_recording/REPORT.md)。原音檔複本為 [user_window_recording.wav](audio/user_window_recording.wav)。

## 三段音檔比較

另三段不同長度音檔在正式 `SpeechQwenDecoder.transcribe()` 路徑上共 12 組有效配對，語音轉錄前段平均節省 795.3 ms（31.4%）。其中兩段合成車控音檔的轉錄明顯失真，不能用速度數字代表車控成功率。專案原有獨立 benchmark 的中性 Qwen 回答時間另有逐次 CSV；它不是正式 HMI／CAN 全流程。詳見 [三段比較報告與架構圖](evaluation_results/speech_projector_latency_20260925/REPORT.md)。

## 檔案內容

- `evaluation_results/speech_projector_latency_20260925/`：所有原始 CSV、JSON、兩份完整報告。
- `audio/`：指定真人錄音、專案測試 WAV 及兩段合成指令 WAV。
- `tools/`：正式語音測速、dry-run 意圖檢查及本封存腳本。
- 專案根目錄與 `external_code/`：測試相關的車載原始碼快照與 Unlimited-OCR 的本機 Qwen wrapper。
- `MODEL_INFO.md`：Whisper、WTL Projector、Qwen3.5-2B 模型名稱、原路徑、大小、SHA-256；**不含權重**。
- `provenance/`：來源對照表、模型清單與軟體版本。
- `SHA256SUMS.txt`：包內各檔雜湊。

測試只包含已存在 WAV 到文字及單次 dry-run 分類／路由；沒有麥克風、喚醒、CAN 傳送或實車動作。指定音檔在 Dataset_Maker 目錄，尚未確認是否與 Projector 訓練資料重疊。
