# 車載系統可編輯流程圖

目前提供單張整合版：`vehicle_hmi_wtl_flowchart_editable.pptx` 已將原三頁內容合成一張可編輯流程圖；相同內容另存於 `vehicle_hmi_wtl_flowchart_merged.pptx`。原三頁 PowerPoint 已備份為 `vehicle_hmi_wtl_flowchart_editable_before_merge.pptx`。

`vehicle_hmi_wtl_flowchart_merged.pdf` 與 `vehicle_hmi_wtl_flowchart_merged_preview.png` 為整合版的實際匯出預覽。可執行 `python3 merge_flowcharts.py` 重建整合版。下面的 Visio／draw.io 檔仍保留原三頁配置。

- `vehicle_hmi_wtl_flowchart.vsdx`：Microsoft Visio 可編輯原始檔，共三頁。方框含可編輯文字，連接線兩端黏附於對應節點。
- `vehicle_hmi_wtl_flowchart.pdf`：從 Visio 檔實際開啟匯出的三頁 PDF 預覽。
- `preview_and_edit.html`：預覽三頁流程圖，下載 Visio 原始檔。
- `vehicle_hmi_wtl_flowchart.drawio`：三頁可編輯原始檔，使用 draw.io「檔案 → 從裝置開啟」。
- `edit_link.txt`：已嵌入完整圖表資料的線上編輯連結；不依賴本機伺服器。
- `01_voice_wtl.drawio.svg` / `.png`：目前語音流程預覽，內含三頁原始圖表資料。
- `02_can_alerts.drawio.svg` / `.png`：CAN 告警流程預覽，內含三頁原始圖表資料。
- `03_whisper_wtl_comparison.drawio.svg` / `.png`：完整 Whisper 與 WTL 兩路對照。
- `build_diagram.py`：從同一組節點、連線座標重新產生圖表。
- `export_visio.py`：從相同節點與連線資料產生原生 .vsdx 檔。

線上編輯連結開啟目前版本。修改後請在 draw.io 另存，或重新匯出分享連結。

圖表依目前程式碼繪製，並非執行結果。語音主流程為 Whisper Encoder → WTL Projector → Qwen 文字解碼 → 意圖分類。E5 僅用於維修文件檢索；命中故障名稱可直接回覆手冊原文。CAN 自動告警獨立並行，車控成功回覆可由固定模板／回覆規則產生，因此未將所有回覆畫成必經回答 LLM。

完整 Whisper 路徑確實存在：`both_whisper_LLM.py:193` 的 `original_whisper_asr()` 呼叫 `whisper.transcribe()` 完成 Encoder＋Decoder，`run_original_pipeline()` 接著以 Qwen 文字模型回答。`tools/benchmark_production_speech_frontend.py:42` 的 `full_whisper_asr()` 亦保留完整 Whisper 對照。舊版 HMI（例如 `demov4.2_orin.py.bak_20260924_speech_qwen_e5:1941`）以 `transcribe_fast()` 辨識指令。目前 HMI 主迴圈固定呼叫 `SpeechQwenDecoder`，並未自動切換至完整 Whisper。`transcribe_confirmation()` 雖然仍保留 Whisper 呼叫，但主流程的二次確認已停用。

來源：`start_vehicle_hmi_can.sh`、`demov4.2_orin.py`、`speech_qwen_decoder.py`、`both_whisper_LLM.py`、`tools/benchmark_production_speech_frontend.py`、`llm_intent_classifier.py`、`skill_router.py`、`vehicle_fault_rag_api.py`；E5／FAISS／重排序實作見 `/home/nvidia/Unlimited-OCR/rag_chat_engine.py`。
