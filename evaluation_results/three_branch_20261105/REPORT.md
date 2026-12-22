# 三分支實測（2026-11-05）
正式模型與 SpeechFrontend；合成中文音檔，每組暖機 1 次、正式 3 次取平均。計時由現成音檔至文字回覆／Router dry-run 完成，不含模型載入、錄音、TTS、CAN 執行、HMI 更新。RAG 直接呼叫正式 API 的 retrieve 函式，因此不含 HTTP 傳輸開銷。

|分支|WTL 辨識秒|Whisper 辨識秒|WTL 總秒|Whisper 總秒|
|---|---:|---:|---:|---:|
|control|1.384|2.356|5.559|6.631|
|repair|1.516|2.485|5.779|6.759|
|conversation|1.511|2.361|7.738|7.928|

測試句：請開啟天窗；電動車無法充電，要怎麼檢查；你好，請介紹一下你自己。維修命中 named_fault_original，直接回覆手冊，未執行回答 LLM。原始 OBC 測試 WTL 誤辨為「奧克股章」，進入 other，該維修資料排除；原始紀錄保留在 runs.json，補測在 repair_retry/runs.json。Whisper 車控辨識為「请开启填窗」，Router 結果保留於 runs.json。正式程式未修改。
