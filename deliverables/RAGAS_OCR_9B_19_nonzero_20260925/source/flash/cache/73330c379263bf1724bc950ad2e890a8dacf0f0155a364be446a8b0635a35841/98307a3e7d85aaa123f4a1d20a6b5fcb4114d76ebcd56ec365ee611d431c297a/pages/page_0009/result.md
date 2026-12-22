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
