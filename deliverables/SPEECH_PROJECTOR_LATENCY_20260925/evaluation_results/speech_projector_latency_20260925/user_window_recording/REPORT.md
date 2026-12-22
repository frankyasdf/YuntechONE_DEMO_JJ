# 指定錄音：「打開車窗」語音速度與車控路由檢查

測試日期：2026-09-25。音檔：[0200_remain_battery3_record.wav](/home/nvidia/Downloads/Dataset_Maker_0702/Dataset_Maker/dataset/audio/record_wake_EN/0200_remain_battery/0200_remain_battery3_record.wav)，PCM 16 kHz、單聲道、1.920 秒；SHA-256 `e4d886cf9a9843cc08454307b4b08fb3bf016979deb105c34e51d1404f3357f8`。資料夾名稱是 `0200_remain_battery`，但使用者指出音訊內容為「打開車窗」，本輪兩條辨識路徑也都輸出「打開車窗」。

## 語音到文字可交給 LLM 的延遲

在同一台 Orin GPU 上，同一音檔交替跑「Whisper Medium 完整 ASR」與目前正式使用的「Whisper Encoder → WTL Projector → Qwen3.5-2B 轉錄」。6 組配對中的第一組暖機排除，下表是其餘 5 組的平均；模型載入時間排除。

| 路徑 | 平均耗時 | 轉錄結果 |
|---|---:|---|
| 完整 Whisper 解碼 | 2,181.4 ms | 5/5 次「打開車窗」 |
| 正式 Projector＋Qwen 路徑 | 1,207.4 ms | 5/5 次「打開車窗」 |

**平均節省 974.1 ms；延遲降低 44.7%；速度為 1.81 倍。** 五組配對各自降低約 43.2%～45.4%。逐次結果與暖機轉錄見 [paired_runs.csv](paired_runs.csv)，精確平均與模型路徑見 [summary.json](summary.json)。

## 意圖分類與車控路由（dry run）

兩路轉錄完全相同，因此只將唯一文字「打開車窗」送入正式 `LLMIntentClassifier.classify(..., source_language="zh")` 一次，再呼叫 `SkillRouter.route(..., confirmed=True, voiceprint_verified=True, dry_run=True)`。沒有呼叫執行器、HMI 或 CAN。完整輸出見 [intent_dry_run.json](intent_dry_run.json)。

- 意圖：`control`；正規化文字：「打開全部車窗」。
- Skill：`vehicle.window.all.set`，參數 `{"action":"open"}`，信心值 1.0。
- Router：`dry_run_ready`，`approved=true`；預定舊命令碼 `1201_window_all_on`。靜態 CAN 預覽為擴展 ID `0x342`，資料 `00 99 99 99 99 99 99 99`。
- 分類器這次單次推論耗時約 4.705 秒。此時間**未計入上面的 44.7% 語音前段加速**；分類只做一次，不能據此計算完整流程的配對加速率。

因此，這段指定錄音在**語音辨識、意圖分類、dry-run 路由**三個階段均符合「打開車窗 → 全部車窗開啟」的預期。它不證明實車車窗動作、CAN 封包已送出或其他音檔的成功率。這是 Dataset_Maker 目錄中的單一音檔，尚未確認是否與 Projector 訓練資料重疊，不能當成獨立保留測試集。

測試程式：[語音配對測速](/home/nvidia/YuntechONE_DEMO_JJ/tools/benchmark_production_speech_frontend.py)、[分類與 dry-run 路由](/home/nvidia/YuntechONE_DEMO_JJ/tools/check_speech_intent_dry_run.py)。模型使用 Whisper Medium、`WTL_model/projector_best.safetensors`、Qwen3.5-2B Q5_K_M；模型權重沒有複製到結果目錄。
