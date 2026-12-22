---
document_id: "73330c379263bf1724bc950ad2e890a8dacf0f0155a364be446a8b0635a35841"
source_file: "Unlimited-OCR_RAG_系統操作與交接手冊.pdf"
page_count: 15
ocr_model: "baidu/Unlimited-OCR"
ocr_config_hash: "98307a3e7d85aaa123f4a1d20a6b5fcb4114d76ebcd56ec365ee611d431c297a"
generated_at: "2026-08-24T05:51:21+00:00"
---

# Unlimited-OCR RAG 系統操作與交接手冊

## 第 1 頁

Unlimited-OCR RAG 系統操作與交接手冊
Unlimited-OCR RAG 系統
操作與交接手冊
Jetson EAC6k-Orin｜離線 OCR・FAISS RAG・BGE Reranker・Qwen3.5
版本：1.0
文件日期：2026-07-24
專案根目錄：/home/nvidia/Unlimited-OCR
Conda 環境：LLM
用途：系統啟動、文件匯入、參數調整、離線運作、故障排除與後續交接。
第 1 頁

## 第 2 頁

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

## 第 3 頁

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

## 第 4 頁

Unlimited-OCR RAG 系統操作與交接手冊
重要：app.py 啟動時不會載入 Unlimited-OCR 模型。只有匯入沒有可靠文字層的掃描 PDF 時，OCR service 或
app.py 的單次 OCR 程序才會載入該模型。
2. 每日啟動、關閉與重新啟動
2.1 開機後的正常狀態
OCR service 已經 enabled，因此 Jetson 開機後應自動常駐；GUI 不會自動啟動，仍需人工執行 app.py。
檢查 OCR service
systemctl is-enabled unlimited-ocr.service
systemctl is-active unlimited-ocr.service
正常結果應分別為 enabled 與 active。
2.2 啟動 GUI
1. 開啟終端機。
2. 進入 Conda 環境。
conda activate LLM
3. 進入專案目錄。
cd /home/nvidia/Unlimited-OCR
4. 啟動 GUI。
python app.py
5. 瀏覽器開啟下列網址。
http://127.0.0.1:7860
模型路徑：app.py 可使用 --model 指定 GGUF；也可透過 QWEN_GGUF_PATH，或讓程式在專案常見位置自動尋
找。交接時建議使用明確路徑或固定環境變數。
export QWEN_GGUF_PATH="/home/nvidia/Unlimited-OCR/models/Qwen3.5-9B.Q4_K_M.gguf"
python app.py --inbrowser
2.3 關閉 GUI
在執行 app.py 的終端機按 Ctrl+C。這只會停止 GUI、RAG 與 Qwen；OCR service 仍會繼續常駐。
Ctrl+C
第 4 頁

## 第 5 頁

Unlimited-OCR RAG 系統操作與交接手冊
2.4 停止或重新啟動 OCR service
sudo systemctl stop unlimited-ocr.service
sudo systemctl start unlimited-ocr.service
sudo systemctl restart unlimited-ocr.service
停掉 OCR service 後，app.py 不會把 systemd service 重新啟動成常駐；但 GUI 上傳新 PDF 時會單次執行
ocr_pipeline.py。
2.5 查看即時紀錄
journalctl -u unlimited-ocr.service -f
離開即時紀錄請按 Ctrl+C，不會停止 OCR service。
2.6 建議的每日啟動指令
systemctl is-active unlimited-ocr.service
conda activate LLM
cd /home/nvidia/Unlimited-OCR
python app.py --inbrowser
3. 新 PDF 匯入與索引更新
3.1 建議方式：從 GUI 上傳
6. 啟動 app.py，進入瀏覽器 GUI。
7. 展開「加入新 PDF」。
8. 選擇 PDF，按「上傳並自動建立索引」。
9. 等待畫面完成 OCR、索引與模型重載。處理期間不要重複按按鈕。
10. 新 PDF 出現在下拉選單後即可提問。
處理時間：數位 PDF 若有可靠文字層，通常不需要載入 OCR 模型；掃描 PDF 需逐頁生成文字，時間會明顯增加。
索引前後還會釋放與重新載入模型。
3.2 直接把 PDF 複製到 input
cp /來源路徑/新文件.pdf /home/nvidia/Unlimited-OCR/input/
這種方式只會讓 OCR service 更新 flash/rag；不會自動更新 GUI 使用的 FAISS 索引。OCR 完成後仍需手動建索
引。
conda activate LLM
cd /home/nvidia/Unlimited-OCR
python build_rag_index.py
若 GUI 已開啟，完成後按「重新載入索引」；若 GUI 未開啟，直接重新啟動 app.py。
第 5 頁

## 第 6 頁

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

## 第 7 頁

Unlimited-OCR RAG 系統操作與交接手冊
設定 影響 適用情況
0.50 目前建議平衡值。 一般 SOP 與表格問答。
0.60 - 0.70 更嚴格，錯誤引用較少；更多問題會改走 安全、品保或必須嚴格引用文件的場景。
一般回答或拒答。
調整原則：先收集實際相關問題與無關問題的分數，再調整；不要只看單一問題。閾值變高不代表答案一定更準，
只代表更保守。
4.3 Debug 判讀
 best_dense_score：E5 向量召回分數，只用來找候選，不應單獨當拒答依據。
 best_rerank_score：BGE 對問題與候選段落的相關度，為主要閾值依據。
 best_lexical_score：表格或料號的精確字詞匹配分數。
 llm_called：False 表示文件不足且一般回答關閉；True 表示已呼叫 Qwen。
 answer_source：rag 表示文件回答；general 表示模型一般知識。
5. app.py 參數調整
以下參數可直接在啟動 app.py 時指定。未指定時使用預設值。修改後需重新啟動 app.py 才會生效。
參數／預設 調高或改變的影響 建議
--model 明確指定 Qwen GGUF 路徑，避免自動搜尋 正式交接建議固定完整路徑或
自動尋找 到錯誤模型。 QWEN_GGUF_PATH。
--host 127.0.0.1 改成 0.0.0.0 可讓同網段其他設備連線；也會 單機維持 127.0.0.1；區網才用 0.0.0.0，並
增加暴露面。 限制防火牆。
--port 7860 改變 GUI 連接埠。 埠被占用時改 7861、7862。
--n-ctx 8192 越大可容納更多文件與歷史，但共用記憶體 OOM 可降 6144；出現 prompt 太長才考慮
增加，prompt 處理時間也可能增加。 提高。
--n-batch 256 越大 prompt eval 通常越快，但記憶體占用 OOM 或不穩定時降到 128。
提高。
--rag-context-chars 7000 越大帶入更多來源，但 token、延遲與雜訊 一般 5000-7000；多頁統整可提高。
增加。
--reranker-device auto cuda 較快但吃 GPU／共用記憶體；cpu 較 一般 auto；OOM 時可用 cpu。
慢但可省 GPU。
--min-rerank-score 0.50 越高越嚴格，更多問題改走一般回答；越低 先維持 0.50，再依測試集調整。
越容易採用文件。
--stream-char-delay 0.01 只影響 GUI 每字更新節奏，不會提升模型生 0 最快；0.01 自然；0.03 逐字效果更明顯但
成速度。 額外變慢。
--ocr-timeout 1800 每個 OCR／索引階段可等待的最長秒數。 長文件可提高；太低會在正常處理中逾時。
--index-batch-size 4 越大 embedding 建索引越快，但記憶體增 Jetson 建議 4；OOM 降 2；有餘裕才 8。
加。
--verbose-llama 顯示 CUDA graph 與 llama_perf 等底層紀 除錯才開；正式使用不加。
錄。
第 7 頁

## 第 8 頁

Unlimited-OCR RAG 系統操作與交接手冊
參數／預設 調高或改變的影響 建議
--inbrowser 啟動後嘗試自動開瀏覽器。 桌面環境可用；純 SSH 不必加。
5.1 推薦啟動組合
一般建議
python app.py --model "/home/nvidia/Unlimited-OCR/models/Qwen3.5-9B.Q4_K_M.gguf" --min-rerank-score 0.50 --n-ctx
8192 --n-batch 256 --rag-context-chars 7000 --index-batch-size 4 --stream-char-delay 0.01 --inbrowser
記憶體較吃緊時
python app.py --model "/home/nvidia/Unlimited-OCR/models/Qwen3.5-9B.Q4_K_M.gguf" --n-ctx 6144 --n-batch 128 --
rag-context-chars 5000 --reranker-device cpu --index-batch-size 2 --stream-char-delay 0
6. OCR、索引與 RAG 進階參數
6.1 ocr_pipeline.py
參數／預設 影響 調整建議
--dpi 200 PDF 轉圖片解析度。越高小字可能更清楚， 一般 180-200；極小字可 250-300；速度優
但轉圖、OCR 時間與記憶體增加。 先可 150-180。
--max-length 8192 每頁 OCR 模型最大序列長度。太低可能截斷 一般保持 8192；短頁可降低但需驗證。
長頁；太高可能增加時間。
--chunk-size 1200 RAG 每個大 chunk 的目標字元數。越大上下 一般文件維持；短表格可降低到 600-900。
文完整但定位較粗。
--chunk-overlap 180 相鄰 chunk 重疊。越高可避免跨邊界遺失， 約 chunk-size 的 10%-20%。
但索引增大且內容重複。
--watch 持續監控 input。 systemd service 必須使用。
--scan-interval 15 每幾秒掃描 input。越低反應越快，但輪詢 想快速偵測可改 2-5 秒。
更頻繁。
--stable-seconds 5 PDF 最後修改後等待多久才處理，避免讀到 不要設為 0；網路磁碟或大檔可提高。
尚未複製完成的檔案。
--force 忽略 OCR 快取，所有 PDF 全部重跑。 只在快取或設定真的需要全面刷新時使用。
6.2 build_rag_index.py
參數／預設 影響 建議
--device auto Embedding 使用 CUDA 或 CPU。 一般 auto；GPU 壓力大時用 cpu。
--dtype float16 CUDA 模型精度；float16 省記憶體且快， Jetson CUDA 維持 float16。
CPU 固定 float32。
--batch-size 8 腳本直接執行的預設 embedding batch； GUI 4；手動 OOM 降 2-4。
app.py 自動流程會用 --index-batch-size 4
第 8 頁

## 第 9 頁

Unlimited-OCR RAG 系統操作與交接手冊
參數／預設 影響 建議
覆蓋。
--max-content-tokens 400 索引子分塊最大 token。越大上下文完整但 一般維持；表格或短條目可降低。
精確度可能下降。
--token-overlap 60 索引子分塊重疊 token。 過高會增加索引與重複。
--force-reembed 忽略 SQLite embedding cache，全部重新 模型、分塊策略改變時才用。
計算。
6.3 rag_search_reranker.py
參數／預設 影響 建議
--top-k 6 最後保留給 LLM 的候選數。越多覆蓋高，但 一般 4-6。
prompt 更長。
--dense-candidates 20 E5 先召回給 reranker 的數量。越高召回率 一般 20；文件很大可 30-40。
較好，但 reranker 更慢。
--document-min-score 0.55 只用於跨文件選擇，不是細節拒答閾值。 不要和 min-rerank-score 混淆。
--min-rerank-score 0.50 細節題主要拒答／一般回答切換閾值。 與 app.py 參數一致。
--reranker-batch-size 2 BGE 一次處理候選數；越高較快但記憶體增 Jetson 維持 2。
加。
--reranker-max-length 1024 每組問題與段落最大 token。太低可能截斷 一般維持。
長段落。
--max-context-chars 9000 直接測試腳本的最大上下文；app.py 會以 依實際 prompt 與 n_ctx 調整。
7000 覆蓋。
6.4 local_llm.py 生成設定
以下不是 app.py 命令列參數，而是在 local_llm.py 的 GenerationSettings。修改後需重新啟動 app.py。
設定／目前值 影響 建議
fast_max_tokens = 768 快速模式最大輸出長度。越大可能回答更完 SOP 問答可降 384-512 以縮短等待。
整，但生成時間更長。
thinking_max_tokens = 2048 深度模式含隱藏 reasoning 的最大輸出。 太低可能思考完卻沒有正式答案；深度模式
本來就較慢。
fast_temperature = 0.7 越高變化較大，越低更穩定一致。 嚴格文件問答可測試 0.2-0.5。
fast_top_p = 0.8 限制候選 token 累積機率。越低越保守。 與 temperature 一次只調一項並做測試。
presence_penalty = 1.5 鼓勵使用不同內容，降低重複；過高可能略 未建立測試集前不建議更動。
過必要重複術語。
第 9 頁

## 第 10 頁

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

## 第 11 頁

Unlimited-OCR RAG 系統操作與交接手冊
8. OCR service 安裝與管理
8.1 首次安裝
cd /home/nvidia/Unlimited-OCR
sudo cp unlimited-ocr.service /etc/systemd/system/unlimited-ocr.service
sudo chmod 644 /etc/systemd/system/unlimited-ocr.service
sudo systemctl daemon-reload
sudo systemctl enable --now unlimited-ocr.service
8.2 常用管理指令
目的 指令
確認是否開機自動啟動 systemctl is-enabled unlimited-ocr.service
確認目前是否執行 systemctl is-active unlimited-ocr.service
查看完整狀態 systemctl status unlimited-ocr.service --no-pager -l
啟動 sudo systemctl start unlimited-ocr.service
停止 sudo systemctl stop unlimited-ocr.service
重新啟動 sudo systemctl restart unlimited-ocr.service
開機自動啟動 sudo systemctl enable unlimited-ocr.service
取消開機自動啟動 sudo systemctl disable unlimited-ocr.service
即時紀錄 journalctl -u unlimited-ocr.service -f
最近 100 行 journalctl -u unlimited-ocr.service -n 100 --no-pager
查看實際 service 內容 systemctl cat unlimited-ocr.service
8.3 修改 service 後套用
建議先修改專案中的 unlimited-ocr.service，再複製到 systemd，避免專案版本與實際執行版本不一致。
cd /home/nvidia/Unlimited-OCR
sudo cp unlimited-ocr.service /etc/systemd/system/unlimited-ocr.service
sudo systemctl daemon-reload
sudo systemctl restart unlimited-ocr.service
8.4 建議 service 核心內容
[Service]
Type=simple
User=nvidia
WorkingDirectory=/home/nvidia/Unlimited-OCR
ExecStart=/home/nvidia/miniconda3/envs/LLM/bin/python /home/nvidia/Unlimited-OCR/ocr_pipeline.py --watch --scan-
interval 15
第 11 頁

## 第 12 頁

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

## 第 13 頁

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

## 第 14 頁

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

## 第 15 頁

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
