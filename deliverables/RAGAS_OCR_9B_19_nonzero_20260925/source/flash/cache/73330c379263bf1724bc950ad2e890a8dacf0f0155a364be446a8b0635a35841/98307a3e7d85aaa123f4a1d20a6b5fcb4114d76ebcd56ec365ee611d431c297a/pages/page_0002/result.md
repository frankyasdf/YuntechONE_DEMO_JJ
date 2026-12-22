Unlimited-OCR RAG 系統操作與交接手冊
文件使用說明
本手冊對應目前的單機離線版 RAG 系統。系統由 systemd 常駐 OCR 服務、Gradio GUI、FAISS 向量索引、E5
Embedding、BGE Reranker 與本機 Qwen3.5 GGUF 模型組成。
交接重點：OCR 服務已設為開機自動啟動；app.py 目前仍需人工啟動。app.py 不會主動啟動 systemd 服務，但服
務停止時，GUI 上傳流程會改為單次執行 ocr_pipeline.py。
目前系統狀態摘要
項目 目前設定／位置 說明
專案根目錄 /home/nvidia/Unlimited-OCR 所有程式、模型、輸入與快取的主要位
置。
Conda 環境 LLM 執行 OCR、RAG、Qwen 與 GUI 的
Python 環境。
OCR service unlimited-ocr.service 已安裝至 /etc/systemd/system，
enabled 且開機自動常駐。
OCR 掃描間隔 15 秒 service 目前以 --scan-interval 15 監看
input。
GUI app.py 人工啟動；預設網址
http://127.0.0.1:7860。
RAG 閾值 0.50 Reranker 分數達標才採用文件內容；未
達標可改用一般知識回答。
離線模式 HF_HUB_OFFLINE=1 OCR、Embedding 與 Reranker 只使用本
機快取。
表格處理 PDF 文字層優先 有可靠文字層時按座標重建每列；掃描檔
才使用 Unlimited-OCR。
章節導覽
 1. 系統架構與資料流
 2. 每日啟動、關閉與重新啟動
 3. 新 PDF 匯入與索引更新
 4. 問答路徑、閾值與表格後援
 5. app.py 參數調整
 6. OCR、索引與 RAG 進階參數
 7. 完全離線操作
 8. OCR service 安裝與管理
 9. 測試、驗收與故障排除
 10. 備份、還原與交接清單
第 2 頁
