# OCR 文件問答的 Ragas 評測

此工具使用真正的 `ragas==0.4.3` collections metrics，測量現有 OCR 索引進入
Unlimited-OCR 問答流程後的品質。不重新執行 OCR，不更動索引，不操作 CAN。
`--vector-dir` 預設為車載啟動命令使用的
`/home/nvidia/YuntechONE_DEMO_JJ/RAG/vector_toc_step`；蒐集時會把這個路徑傳給
`app.py`，並將該索引檔案的 SHA-256 寫進 manifest。

## 評測範圍

- 資料：目前 `故障查修.pdf` 的 OCR／PDF 文字向量索引，以 `--vector-dir` 指定。
- 問答：直接呼叫外部專案 `app.chat_submit()`，快速回答、無歷史、關閉一般知識備援。
- 題目：既有一般與症狀題組各等距取 15 題，保留題目原始 ID。
- 生成：現行 Qwen3.5-2B、原 app 取樣與引用重試策略；每題 seed=42。
- 檢索：原 E5 + FAISS + BGE reranker，門檻固定為 0.25，未根據這次結果調參。
- 評審：另一份 Qwen3.5-4B Q4 GGUF，temperature=0；同家族模型仍可能有共同偏誤。
- 評審適配器只負責本機推論及 JSON 輸出驗證；指標 prompt 和分數公式使用 Ragas 套件。
- 評審可用 `--judge-json-mode schema_grammar` 逐 token 約束，或用
  `--judge-json-mode prompt_json` 依 Ragas 提示輸出 JSON，再用 Ragas 的 Pydantic
  schema 驗證。後者適合 Jetson 上的較大評審模型，原始輸出仍逐次保存。
- 評分使用完整回答與完整檢索 contexts，不截成 300 字或 2000 字。
- Faithfulness 與 Context Precision Without Reference 對拒答不計分；本輪
  Answer Relevancy 亦只衡量非流程拒答的輸出；其中可能含有「無法直接回答」的措辭，
  Ragas 會以未明確回答判定並可能給 0 分。評審依輸出結構限制 token 上限，
  Faithfulness 陳述拆解最多 768 tokens、來源判斷最多 2048 tokens。所有排除數量都保留，不將失敗補零。
- 退回原文的回答與模型正常回答分開統計，避免原文高忠實度掩蓋生成問題。
- 每個評審呼叫保存 prompt、原始 JSON、token 數與完成原因。

## 指標

| 指標 | 意義 |
|---|---|
| Faithfulness | 回答拆成陳述後，有多少可被檢索內容支持 |
| Context Precision Without Reference | 依問題與實際回答判斷各 context 的用途，計算排名敏感的 average precision |
| Answer Relevancy | 從回答反向產生 3 個問題，以 E5 比較與原問題的相似度，並考慮未承諾回答判定 |

Context Precision Without Reference 以系統回答作為依據，無法單獨证明檢索到所有
正確資訊。Answer Relevancy 的絕對值也受 embedding 模型影響，不宜跨不同評審或
embedding 設定直接比較。

原題組 `target` 只是章節名，不是完整 reference answer。因此本輪不計算 Ragas
Context Recall 或 Factual Correctness。`section_name_hit` 僅為自訂診斷欄位。

這些分數不是 OCR 字元辨識準確度。OCR 的 CER/WER 需原始頁面及經人工核對的逐字
標準答案；用 OCR 自己的內容當標準答案不能證明它辨識正確。

## 環境與執行

蒐集使用原 Conda 環境；Ragas 位於專案的 `.venv-ragas`，避免更動部署依賴。
該 venv 使用 `--system-site-packages` 共用原本 Jetson Torch、llama.cpp 等套件。
Ragas 0.4.3 與新版 langchain-community 有 VertexAI 匯入相容問題，已將評測環境
固定於 LangChain 0.3 系列；詳見 `ragas-requirements.lock.txt`。

```bash
/home/nvidia/miniconda3/envs/LLM/bin/python tools/ragas_ocr_eval.py collect \
  --output evaluation_results/ragas_ocr_20260924 --vector-dir /home/nvidia/YuntechONE_DEMO_JJ/RAG/vector_toc_step \
  --easy 15 --hard 15

.venv-ragas/bin/python tools/ragas_ocr_eval.py score \
  --output evaluation_results/ragas_ocr_20260924 --judge-json-mode prompt_json
```

蒐集會檢查既有 dataset 是否為題單前綴，並從下一題續跑；設定或題目改變則需新目錄。
評分可從已完成的逐題結果續跑。評分前會確認 30 題完整、各 ID 恰好出現一次，
並重新核對拒答分類；如有修正，另存修正清單與原始檔。
須能存取 Jetson GPU，且需要本機已快取的模型。全程無遠端模型呼叫。

## 輸出

- `manifest.json`：資料範圍、設定與原始程式／索引 SHA-256。
- `questions.json`：固定題單。
- `dataset.jsonl`：完整問題、回答、contexts、原始檢索結果與生成提示。
- `collection_summary.json`：正常回答、拒答、原文備援與錯誤數。
- `scoring_manifest.json`：Ragas、評審、embedding 設定及資料 SHA-256。
- `calibration.json`：兩題合成的明確正確／錯誤答案 sanity check，非正式題組。
- `judge_calls.jsonl`：評審原始輸出及 prompt。
- `scores.jsonl`：逐題各指標及錯誤原因。
- `summary.json`：分組平均、有效分母與缺失數。

既有題組為 AI 設計及歷次回歸使用，非獨立人工標註測試；單次執行不代表多次取樣穩定性。

## 9B、30 題批次（2026-09-24／25）

```bash
/home/nvidia/miniconda3/envs/LLM/bin/python -u tools/ragas_ocr_eval.py collect \
  --output evaluation_results/ragas_ocr_9b_vector_toc_step_30_20260924 \
  --vector-dir /home/nvidia/YuntechONE_DEMO_JJ/RAG/vector_toc_step \
  --generator /home/nvidia/Unlimited-OCR/models/Qwen3.5-9B.Q4_K_M.gguf \
  --easy 15 --hard 15

.venv-ragas/bin/python -u tools/ragas_ocr_eval.py score \
  --output evaluation_results/ragas_ocr_9b_vector_toc_step_30_20260924 \
  --judge /home/nvidia/Unlimited-OCR/models/Qwen_Qwen3.5-4B-Q4_K_M.gguf \
  --judge-json-mode prompt_json
```

生成模型為 9B，評審模型為獨立的本機 4B；Ragas 仍執行
Faithfulness、Context Precision Without Reference 和 Answer Relevancy。
本批使用的 `prompt_json` 適配器保留 Ragas 原提示與公式，並以對應 Pydantic
schema 驗證每次評審輸出；截斷或無效 JSON 記為缺失。NLI 來源判斷上限為
4096 tokens，其他 schema 上限記於 `scoring_manifest.json`。
此批測的是 `Unlimited-OCR/app.chat_submit()` 使用目前車載索引的文件問答品質，
不是車載 API 端到端，也不是 OCR 逐字 CER／WER。
唯一一筆評審 JSON 語法錯誤（`hard-15`）的原始輸出保留在 `judge_calls.jsonl`；
`tools/ragas_repair_quoted_reason.py` 只跳脫理由文字中兩組引號，保留陳述與 verdict，
再用 Ragas 結構及公式補出 Faithfulness。修補雜湊與計數見
`faithfulness_json_repair.json`。

官方定義：
- https://docs.ragas.io/en/v0.4.3/concepts/metrics/available_metrics/faithfulness/
- https://docs.ragas.io/en/v0.4.3/concepts/metrics/available_metrics/context_precision/
- https://docs.ragas.io/en/v0.4.3/concepts/metrics/available_metrics/answer_relevance/
