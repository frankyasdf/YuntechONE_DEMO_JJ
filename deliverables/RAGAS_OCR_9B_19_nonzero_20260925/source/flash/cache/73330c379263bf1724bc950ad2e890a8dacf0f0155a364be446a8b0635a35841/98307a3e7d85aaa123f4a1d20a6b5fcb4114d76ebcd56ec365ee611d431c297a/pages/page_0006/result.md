Unlimited-OCR RAG 系統操作與交接手冊
3.3 強制重新 OCR
只有 OCR 設定變更、快取損壞或辨識結果需全部重做時才使用 --force。正常新增文件不要使用。
sudo systemctl stop unlimited-ocr.service
conda activate LLM
cd /home/nvidia/Unlimited-OCR
python ocr_pipeline.py --force
python build_rag_index.py
sudo systemctl start unlimited-ocr.service
注意：--force 會忽略目前 OCR 快取並重跑所有 PDF，可能花很久，也會重新載入 OCR 模型。
3.4 表格 PDF 的處理方式
 有文字層：先按 PDF 文字座標重建每一視覺列，可保留「216 保險絲 5A 340」這類欄位關係。
 沒有文字層：使用 Unlimited-OCR；表格品質取決於掃描清晰度與模型輸出。
 RAG 搜尋另有精確字詞後援，料號、品名與規格都明確存在時，可避免短表格列被低 reranker 分數誤判。
檢查表格是否正確進入 chunks
grep -n "保險絲" /home/nvidia/Unlimited-OCR/flash/rag/all_chunks.jsonl
4. 問答路徑、閾值與表格後援
4.1 Reranker 閾值
GUI 目前預設 --min-rerank-score 0.50。真正比較分數的程式是 rag_search_reranker.py，但 app.py 啟動參數
會透過 rag_chat_engine.py 傳入並覆蓋底層預設。
分數情況 系統行為 畫面特徵
Reranker >= 0.50 使用 RAG 段落交給 Qwen。 回答附 PDF 名稱與頁碼。
Reranker < 0.50，允許一般回答 不使用低相關文件，改用 Qwen 一般知 顯示「並非來自目前 PDF」警告，不附文
識。 件來源。
Reranker < 0.50，關閉一般回答 不呼叫 Qwen。 直接顯示文件資訊不足。
精確表格字詞命中 即使語意分數偏低，也可讓明確的料號／ Debug 中可看到 lexical fallback。
品名／規格通過。
4.2 如何調整閾值
python app.py --min-rerank-score 0.50
設定 影響 適用情況
0.30 - 0.40 較容易使用 RAG，召回率高；較可能混入 文件用詞很多變、常被誤判資訊不足時。
不相關內容。
第 6 頁
