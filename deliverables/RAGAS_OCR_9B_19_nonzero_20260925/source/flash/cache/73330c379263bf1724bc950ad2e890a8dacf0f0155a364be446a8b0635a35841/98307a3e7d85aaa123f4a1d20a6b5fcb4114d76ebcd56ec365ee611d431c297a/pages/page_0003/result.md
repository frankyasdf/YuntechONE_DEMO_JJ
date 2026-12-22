Unlimited-OCR RAG 系統操作與交接手冊
1. 系統架構與資料流
1.1 主要元件
檔案／服務 角色 主要輸入與輸出
unlimited-ocr.service 開機常駐監控 input 資料夾。 執行 ocr_pipeline.py --watch。
ocr_pipeline.py PDF 文字抽取、掃描 OCR、快取與 RAG input/*.pdf → flash/rag/*.jsonl 與 OCR
chunks 產生。 cache。
build_rag_index.py 將 chunks 轉為 E5 向量並建立 FAISS 索引。 flash/rag → flash/vector。
rag_search_reranker.py E5 召回、BGE 重排、閾值判斷與表格精確字 問題＋索引 → 相關段落與分數。
詞後援。
rag_chat_engine.py 組合檢索內容、來源、歷史訊息與 LLM 檢索結果 → Qwen messages。
prompt。
local_llm.py 載入 Qwen3.5 GGUF，支援快速／深度與串 messages → 回答、效能與隱藏
流輸出。 reasoning。
app.py Gradio GUI 與流程協調。 上傳、等待 OCR、建索引、問答與狀態顯
示。
1.2 正常問答流程
使用者選擇 PDF 並輸入問題
↓
E5 / FAISS 先召回候選 chunks
↓
BGE Reranker 判斷相關度
↓
分數 >= 閾值：將文件段落交給 Qwen，回答附 PDF 與頁碼
分數 < 閾值：依 GUI 開關，改用 Qwen 一般知識或直接拒答
↓
local_llm.py 以 stream=True 逐字更新 GUI
1.3 新 PDF 自動流程
GUI「上傳並自動建立索引」
↓
以暫存檔原子方式放入 input/
↓
OCR service active：等待 service 完成
OCR service inactive：app.py 單次執行 ocr_pipeline.py
↓
有可靠文字層：直接按座標抽取，不載入 OCR 模型
掃描 PDF：使用 baidu/Unlimited-OCR 逐頁辨識
↓
暫時釋放 Qwen / E5 / Reranker，降低 Jetson 記憶體壓力
↓
執行 build_rag_index.py 更新 FAISS
↓
重新載入 RAG 與 Qwen，新 PDF 自動出現在選單
第 3 頁
