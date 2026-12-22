Unlimited-OCR RAG 系統操作與交接手冊
症狀 處理方式
行。
表格明明有資料卻走一般回答 先 grep all_chunks；再查看 Debug 的 best_rerank_score 與
best_lexical_score。用「品名＋規格」精確提問。
新 PDF 未出現在下拉選單 確認 OCR 完成、build_rag_index.py 成功、GUI 已重載索引；同內
容 PDF 可能依 document_id 去重。
GUI 沒有逐字輸出 app.py 與 local_llm.py 版本不配套。grep
stream_generate_fast、stream=True；重新啟動 app.py。
CUDA graph reused／llama_perf 很多訊息 啟動時加了 --verbose-llama。移除該參數；訊息本身不是錯誤。
7860 埠被占用 用 ss -ltnp | grep 7860 找程序，或啟動 app.py --port 7861。
service active 但不處理 PDF 看 journalctl；確認檔案為 .pdf、權限可讀、input 路徑正確，並等
待 scan-interval + stable-seconds。
9.3 快速診斷命令
# 服務
systemctl status unlimited-ocr.service --no-pager -l
journalctl -u unlimited-ocr.service -n 100 --no-pager
# 環境
conda activate LLM
python -m pip check
python - <<'PY'
import numpy, torch, gradio, transformers, sentence_transformers
print("NumPy", numpy.__version__)
print("PyTorch", torch.__version__)
print("Gradio", gradio.__version__)
print("Transformers", transformers.__version__)
print("SentenceTransformers", sentence_transformers.__version__)
print(torch.tensor([1.0]).numpy())
PY
10. 備份、還原與交接清單
10.1 建議備份範圍
類型 路徑／檔案 必要性
程式碼 app.py、local_llm.py、ocr_pipeline.py、 必要
build_rag_index.py、
rag_search_reranker.py、
rag_chat_engine.py、service 檔
原始 PDF /home/nvidia/Unlimited-OCR/input 必要
OCR 與 RAG 資料 /home/nvidia/Unlimited-OCR/flash/rag 建議
FAISS 與 embedding cache /home/nvidia/Unlimited-OCR/flash/ 建議，可重建但耗時
vector
Qwen GGUF /home/nvidia/Unlimited-OCR/models 必要，檔案大
第 13 頁
