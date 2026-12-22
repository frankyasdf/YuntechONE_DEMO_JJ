Unlimited-OCR RAG 系統操作與交接手冊
7. 完全離線操作
7.1 本機必備模型
模型 用途 離線要求
baidu/Unlimited-OCR 掃描型 PDF OCR。 Hugging Face cache 必須完整。
intfloat/multilingual-e5-base chunks 與查詢向量。 Hugging Face cache 必須完整。
BAAI/bge-reranker-v2-m3 問題與段落重排。 Hugging Face cache 必須完整。
Qwen3.5-9B.Q4_K_M.gguf 本機回答生成。 GGUF 必須存在 models 或指定路徑。
7.2 檢查 Hugging Face 模型是否可離線讀取
conda activate LLM
python - <<'PY'
from huggingface_hub import snapshot_download
for model in [
"intfloat/multilingual-e5-base",
"BAAI/bge-reranker-v2-m3",
"baidu/Unlimited-OCR",
]:
print(model, "->", snapshot_download(model, local_files_only=True))
print("全部本機模型可讀取")
PY
7.3 離線環境變數
HF_HUB_OFFLINE=1
TRANSFORMERS_OFFLINE=1
HF_DATASETS_OFFLINE=1
HF_HUB_DISABLE_TELEMETRY=1
GRADIO_ANALYTICS_ENABLED=False
最新版本的 app.py、ocr_pipeline.py、build_rag_index.py 與 rag_search_reranker.py 會在匯入相關套件前設
定這些變數，並使用 local_files_only=True。
離線錯誤判讀：若看到 huggingface.co 重試，代表仍在使用舊版程式或離線設定執行得太晚；若立即出現
LocalEntryNotFoundError，代表離線模式生效，但本機快取不完整。
7.4 不要任意升級套件
 Jetson 的 PyTorch wheel、NumPy、Transformers、Sentence Transformers 與 Gradio 有相依關係。
 不要直接執行 pip install -U 或一次升級整個環境。
 每次安裝後執行 python -m pip check，並保留可用環境快照。
conda activate LLM
python -m pip freeze > /home/nvidia/Unlimited-OCR/requirements-freeze.txt
conda env export > /home/nvidia/Unlimited-OCR/environment-full.yml
python -m pip check
第 10 頁
