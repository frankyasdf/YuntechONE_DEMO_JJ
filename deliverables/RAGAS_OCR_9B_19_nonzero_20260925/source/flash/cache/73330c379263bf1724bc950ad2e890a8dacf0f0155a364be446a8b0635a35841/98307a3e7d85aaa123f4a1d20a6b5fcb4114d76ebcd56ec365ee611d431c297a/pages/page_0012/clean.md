Unlimited-OCR RAG 系統操作與交接手冊
Restart=on-failure
RestartSec=5
Environment=HF_HUB_OFFLINE=1
Environment=TRANSFORMERS_OFFLINE=1
Environment=HF_DATASETS_OFFLINE=1
Environment=PYTHONUNBUFFERED=1
Conda：systemd 不會執行 conda activate，因此 ExecStart 必須直接指向
/home/nvidia/miniconda3/envs/LLM/bin/python。
9. 測試、驗收與故障排除
9.1 交接驗收測試
測試 操作 預期結果
開機常駐 重新開機後查 is-enabled／is-active。 enabled、active。
離線啟動 拔網路後執行 python app.py。 不連 huggingface.co，GUI 可載入。
文件相關題 SOP：設備啟動前需要檢查什麼？ RAG 回答，附 PDF 與頁碼。
無關題 詢問天氣或文件無關問題。 一般回答有警告，或關閉開關後直接拒
答。
表格題 模擬數據：5A 保險絲庫存有多少？ 文件回答 340，不走一般回答。
自動上傳 GUI 上傳一份新 PDF。 OCR／文字抽取、索引、重載後文件出現
在選單。
串流輸出 送出問題。 回答在 GUI 逐步出現，不是等待整段完
成。
9.2 常見問題與處理
症狀 處理方式
Unit unlimited-ocr.service not found service 檔只放在專案內，尚未複製到 /etc/systemd/system。依
8.1 安裝並 daemon-reload。
啟動時一直連 huggingface.co 仍使用舊版程式，或離線環境變數在 transformers 匯入後才設定。
確認最新 app.py、rag_search_reranker.py、ocr_pipeline.py、
build_rag_index.py。
LocalEntryNotFoundError／找不到模型 離線模式已生效，但模型沒有完整快取。恢復網路下載一次，或從
另一台設備複製 Hugging Face cache。
RuntimeError: Numpy is not available Jetson PyTorch 與 NumPy ABI 不相容。確認 NumPy 1.26.1，並測
試 torch.tensor([1.0]).numpy()。
CUDA out of memory 降低 --n-ctx 6144、--n-batch 128、--rag-context-chars 5000、--
index-batch-size 2；必要時 --reranker-device cpu。
表格文字全部黏在一起 檢查是否為最新 ocr_pipeline.py；重新跑 pipeline 與
build_rag_index.py，確認 all_chunks.jsonl 每列保留空格／換
第 12 頁
