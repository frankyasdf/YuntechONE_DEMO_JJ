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
