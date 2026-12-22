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
