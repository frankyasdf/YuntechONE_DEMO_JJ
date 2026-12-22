Unlimited-OCR RAG 系統操作與交接手冊
# 2. 啟動 GUI
conda activate LLM
cd /home/nvidia/Unlimited-OCR
python app.py --inbrowser
# 3. 停止 GUI
Ctrl+C
# 4. OCR service 管理
sudo systemctl start unlimited-ocr.service
sudo systemctl stop unlimited-ocr.service
sudo systemctl restart unlimited-ocr.service
journalctl -u unlimited-ocr.service -f
# 5. 手動 OCR 與建索引
python ocr_pipeline.py
python build_rag_index.py
# 6. 強制全部 OCR / Embedding（慎用）
python ocr_pipeline.py --force
python build_rag_index.py --force-reembed
# 7. 低記憶體啟動
python app.py --n-ctx 6144 --n-batch 128 --rag-context-chars 5000 --index-batch-size 2 --reranker-device cpu --
stream-char-delay 0
# 8. 查看表格 chunks
grep -n "保險絲" flash/rag/all_chunks.jsonl
# 9. 套件與 Torch/NumPy 測試
python -m pip check
python -c "import torch; print(torch.tensor([1.0]).numpy())"
附錄 B：版本變更紀錄
版本 日期 內容
1.0 2026-07-24 建立完整操作、參數、離線、service、表
格 RAG、備份與故障排除交接手冊。
文件維護：程式參數、service ExecStart、模型路徑或環境版本變更後，請同步更新本手冊與
requirements/environment 快照，避免交接文件與實際系統不一致。
第 15 頁
