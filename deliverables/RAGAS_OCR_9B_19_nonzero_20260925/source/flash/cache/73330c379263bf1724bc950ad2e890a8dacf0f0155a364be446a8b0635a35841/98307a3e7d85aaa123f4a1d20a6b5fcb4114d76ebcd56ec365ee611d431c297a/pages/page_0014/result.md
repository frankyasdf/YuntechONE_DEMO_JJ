Unlimited-OCR RAG 系統操作與交接手冊
類型 路徑／檔案 必要性
Hugging Face cache ~/.cache/huggingface/hub 離線必要，檔案大
Python 環境清單 requirements-freeze.txt、environment- 必要
full.yml
10.2 建立交接備份
cd /home/nvidia/Unlimited-OCR
mkdir -p handover_backup
cp app.py local_llm.py ocr_pipeline.py build_rag_index.py rag_search_reranker.py rag_chat_engine.py unlimited-
ocr.service handover_backup/
python -m pip freeze > handover_backup/requirements-freeze.txt
conda env export > handover_backup/environment-full.yml
systemctl cat unlimited-ocr.service > handover_backup/unlimited-ocr.service.installed.txt
10.3 還原順序
11. 還原專案程式與 models／Hugging Face cache。
12. 建立或還原 Conda 環境 LLM，確認 PyTorch、NumPy 與 CUDA。
13. 確認三個 Hugging Face 模型可 local_files_only 讀取。
14. 安裝 unlimited-ocr.service，daemon-reload，enable --now。
15. 執行 ocr_pipeline.py 與 build_rag_index.py，或還原 flash。
16. 啟動 app.py，依 9.1 完成驗收測試。
10.4 交接清單
 □ 確認接手者知道 OCR service 開機自動啟動，但 app.py 仍需人工啟動。
 □ 交付專案路徑、Conda 環境名稱與 Qwen GGUF 路徑。
 □ 交付 sudo／systemd 管理方式與紀錄查看方式。
 □ 確認模型與 Hugging Face cache 可離線使用。
 □ 確認 RAG 閾值、一般回答開關與表格精確匹配行為。
 □ 確認如何新增 PDF、如何手動重建索引、如何強制 OCR。
 □ 確認環境 freeze 與程式碼備份已保存。
 □ 完成 SOP、無關題、表格題、新 PDF、重開機五類測試。
10.5 未來 CAN 整合注意事項
安全原則：Qwen 或 RAG 只能負責解釋、建議與顯示。實際 CAN ID、payload 與控制動作必須由固定白名單、狀態
機與權限檢查執行；不得讓模型自由產生並直接送出任意 CAN 訊號。
附錄 A：一頁式快速指令
# 1. 檢查 OCR service
systemctl is-enabled unlimited-ocr.service
systemctl is-active unlimited-ocr.service
第 14 頁
