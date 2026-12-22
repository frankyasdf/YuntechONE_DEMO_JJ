# YunTechONE 車載語音 HMI 與 Unlimited-OCR 架構報告

> 文件目的：提供其他 AI 或開發者足夠的專案脈絡，以便分析、修改及除錯。  
> 盤點日期：2026-09-24；9B／Ragas 補測完成於 2026-09-25（Asia/Taipei）。  
> 盤點方式：唯讀檢查兩個專案的原始碼、設定、索引 manifest 與文件目錄；另以 Unlimited-OCR 9B 對現成索引執行 30 題 Ragas 文件問答評測。**未執行車載啟動腳本、未連接實車 CAN、未重建 OCR／索引**。  
> 本報告以當前工作目錄的檔案為準；部分原始碼有備份版本，請以未帶 `.bak` 的現行檔為準。

## 1. 一頁摘要

這套系統由兩個相鄰的專案共同組成：

1. `/home/nvidia/YuntechONE_DEMO_JJ` 是**車載互動執行端**。它接收麥克風及 SocketCAN 訊號，顯示車況與對話，理解語音指令，執行車控，回答維修問題，並以 TTS 播報。
2. `/home/nvidia/Unlimited-OCR` 是**文件處理與檢索能力來源**。它把 PDF 轉成可查詢的文字與向量索引，提供 E5／FAISS／BGE 檢索模組、本機 Qwen GGUF 介面，以及獨立的 Gradio 和 SOP API。
3. 目前車載啟動命令是：

   ```bash
   cd /home/nvidia/YuntechONE_DEMO_JJ
   YUNTECH_RAG_VECTOR_DIR=/home/nvidia/YuntechONE_DEMO_JJ/RAG/vector_toc_step ./start_vehicle_hmi_can.sh
   ```

4. 這個命令啟動**車載維修檢索 API**與**車載主程式**；主程式另外啟動 HMI 子程序。它**不會自動執行 OCR、重建索引、啟動 Unlimited-OCR 的 Gradio `app.py` 或 PCB `sop_api.py`**。
5. `YUNTECH_RAG_VECTOR_DIR` 決定車載維修 API 讀取哪份 FAISS 索引。原始 PDF、OCR Markdown、文件 catalog 仍位於 Unlimited-OCR 專案。此索引不是 Qwen 語言模型，也不是語音 projector 的 embedding 檔。
6. **第 11 節整理既有實測數據與本次 9B／Ragas 補測的證據界線。** 目前可引用離線語音、分類、檢索及文件問答實驗；盤點範圍內沒有足以確認實車動作完成或計算實車成功率的成套紀錄。
7. 語音文字進入車控或維修分支前，`LLMIntentClassifier` 使用本機 Qwen **正規化誤聽文字並同時判斷意圖**；細節見第 4.2 節。此處的正規化是修正同音、近音或用詞，與 E5 向量的 L2 正規化是兩件不同的事。

## 2. 系統總覽圖

```mermaid
flowchart TB
    subgraph Sources[輸入來源]
        MIC[麥克風 16 kHz 音訊]
        BTN[HMI 語音與觸控按鈕]
        RX[SocketCAN can0 車況 frame]
        PDF[Unlimited-OCR/input/*.pdf]
    end

    subgraph Build[離線／獨立的文件建置流程]
        OCR[ocr_pipeline.py<br/>PDF 文字層或 Unlimited-OCR]
        CACHE[flash/cache/<br/>逐頁結果、document.md]
        CHUNK[toc_step_aware_chunker.py<br/>目錄階層＋查修步驟切塊]
        INDEX[build_rag_index.py<br/>E5 embedding＋FAISS]
    end

    subgraph Runtime[車載執行流程：start_vehicle_hmi_can.sh]
        WAKE[openWakeWord＋Recording]
        SPEECH[Whisper encoder＋WTL projector＋Qwen 解碼]
        INTENT[LLMIntentClassifier<br/>LLM 文字正規化＋意圖分類<br/>車控／維修／一般對話]
        ROUTER[SkillRouter＋Registry]
        EXEC[UnifiedSkillExecutor<br/>CANSkillExecutor／CommandBackend]
        API[vehicle_fault_rag_api.py<br/>127.0.0.1:8010]
        SEARCH[RAGChatEngine<br/>E5＋FAISS＋BGE reranker]
        ANSWER[手冊原文／Qwen 維修回答<br/>來源行號檢查]
        FAULT[CAN 異常監測＋警報佇列]
        HMI[Dashboard bridge＋PyQt WebEngine<br/>vehicle_hmi_ui]
        TTS[PrimeTTS 中文／Piper 英文]
    end

    PDF --> OCR --> CACHE --> CHUNK --> INDEX
    MIC --> WAKE --> SPEECH --> INTENT
    BTN --> WAKE
    BTN --> EXEC
    INTENT -->|車控| ROUTER --> EXEC
    INTENT -->|維修| API
    INTENT -->|一般對話| ANSWER
    INDEX --> SEARCH
    CACHE --> API
    SEARCH --> API --> ANSWER
    RX --> FAULT --> API
    RX --> HMI
    EXEC -->|送出 CAN frame／更新本機狀態| HMI
    ANSWER --> HMI
    ANSWER --> TTS
    FAULT --> HMI
    FAULT --> TTS
```

上圖中的「離線／獨立」表示文件建置不由上述車載啟動腳本觸發。Unlimited-OCR 的 Gradio 上傳流程可以自行執行這段建置，`unlimited-ocr.service` 也定義了監看 PDF 的 OCR 程序；是否已安裝或正在執行該 systemd 服務，這次未驗證。

## 3. 實際啟動與程序邊界

### 3.1 啟動腳本

入口為 `YuntechONE_DEMO_JJ/start_vehicle_hmi_can.sh`：

1. 使用 `/home/nvidia/miniconda3/envs/LLM/bin/python`；若該執行檔不存在則退出。
2. 切換工作目錄至腳本所在目錄。
3. 設 `HF_HUB_OFFLINE=1`、`TRANSFORMERS_OFFLINE=1`，使模型走本機快取。
4. 設 `VEHICLE_HMI_ENABLE_CAN=1`、`YUNTECH_REAL_EXECUTION=1`；**此腳本會開啟實際車控路徑**。
5. 指定歌單目錄、維修手冊預設檔名 `故障查修.pdf`，及 `YUNTECH_FAULT_RAG_URL=http://127.0.0.1:8010/api/retrieve`。
6. 以背景程序啟動 `uvicorn vehicle_fault_rag_api:app --host 127.0.0.1 --port 8010`。
7. 前景啟動 `demov4.2_orin.py`；腳本退出時以 trap 關閉自己啟動的 RAG API 子程序。

`YUNTECH_RAG_VECTOR_DIR` 由使用者在 shell 命令前綴提供，會被背景 API 繼承。腳本沒有重設它。若未提供，`vehicle_fault_rag_api.py` 的預設值是 `/home/nvidia/Unlimited-OCR/flash/vector`；目前命令明確改用車載專案的 `RAG/vector_toc_step`。Unlimited-OCR 的 Gradio `app.py` 則有自己的預設索引路徑，預設就是 `RAG/vector_toc_step`。兩者的**預設值不同**，目前由命令列環境變數明確對齊。

### 3.2 程序／執行緒拓樸

```mermaid
flowchart LR
    SH[start_vehicle_hmi_can.sh] -->|背景| U[uvicorn<br/>vehicle_fault_rag_api:app<br/>127.0.0.1:8010]
    SH -->|前景| MAIN[demov4.2_orin.py]
    MAIN -->|Dashboard 啟動子程序| QT[vehicle_hmi_app.py<br/>PyQt5 WebEngine]
    MAIN -->|本機 socket JSON| QT
    MAIN -->|HTTP POST /api/retrieve| U
    MAIN --> CANRX[CAN RX 背景執行緒]
    MAIN --> FW[故障處理背景執行緒]
    CANRX --> FW
    MAIN --> AUDIO[主執行緒：喚醒與語音處理]
```

- `Dashboard_GUI_v2.py` 充當主程式與 HMI 的 Python bridge；`vehicle_hmi_app.py` 只繪製本機 `vehicle_hmi_ui/index.html`，用 `QWebChannel` 把 JavaScript 命令傳回 Python，再經 localhost socket 與 Dashboard 交換 JSON 狀態。麥克風由主程式持有。
- 主程式內有 CAN 接收與故障工作執行緒。車載 RAG API 是**另一個程序**，只負責找維修依據並回傳資料，不持有主程式的 Qwen 實例。
- `PriorityLLMLock` 序列化主程式中的 Qwen 工作，等待中的 CAN 故障生成工作優先於新的語音工作；這是**非搶佔式**優先權。`TTS_LOCK` 防止不同來源的播報重疊。
- API 的 `RAGChatEngine` 延遲至第一次需要向量檢索時載入；`GET /health` 不代表模型已經載入。API 另外可能在章節規則比對失敗時延遲載入獨立的小型 Qwen 進行標題正規化，這與主程式的常駐 Qwen 是不同實例。

## 4. 車載專案的模組架構

| 檔案／目錄 | 職責 | 與其他模組的關係 |
|---|---|---|
| `start_vehicle_hmi_can.sh` | 正式車載入口，配置離線、CAN 與 RAG API | 啟動 uvicorn 及 `demov4.2_orin.py` |
| `demov4.2_orin.py` | 主協調器：喚醒、錄音、語音解碼、意圖、維修問答、CAN RX、TTS、HMI | 匯入下面多數車載模組 |
| `Recording.py` | 指令錄音、底噪估計與音檔處理 | 主程式用 `Auto_Recorder` 產生 `audio/temp.wav` 與原始音檔 |
| `Wake_Models/` | openWakeWord ONNX 模型 | 目前主程式使用 `hey_yuntek_one_tcn_self_0820.onnx` |
| `Whisper_Models/` | faster-whisper／CTranslate2 模型 | 預設載入 `faster-whisper-medium`，主路徑使用 encoder 特徵 |
| `WTL_model/projector_best.safetensors`、`speech_qwen_decoder.py` | 把 Whisper encoder 特徵投影到 Qwen 維度，交由 Qwen 解碼成文字 | 主程式的當前語音辨識路徑 |
| `llm_intent_classifier.py` | 用本機 Qwen 分類車控、維修、一般對話並產生正規化文字 | 從 Unlimited-OCR 匯入 `local_llm.py` |
| `skill_registry.py`、`skill_router.py` | 工具清單、參數／信心度及路由驗證 | 分類結果進入統一執行器前的關卡 |
| `unified_skill_executor_headless_v3.py` | 預檢與執行有序動作 | CAN 類交 `CANSkillExecutor`，本機 dashboard 類交 `CommandBackend` |
| `can_skill_executor_all_v2.py` | 把路由轉成具體 CAN frame 並透過 python-can／SocketCAN 發送 | 使用 `can0`、`socketcan` 預設值；共享 sender 有鎖 |
| `command_backend.py` | 音量、空調、風量等本機控制狀態 | 不負責 SocketCAN 車控 frame |
| `Dashboard_GUI_v2.py`、`vehicle_hmi_app.py`、`vehicle_hmi_ui/` | Dashboard 狀態、PyQt HMI 程序與 HTML/CSS/JS 畫面 | HMI 觸控與主程式雙向溝通 |
| `vehicle_fault_rag_api.py` | 維修手冊檢索 HTTP API；可回傳原文章節或檢索 chunk | 匯入 Unlimited-OCR 的 RAG 引擎；主程式 HTTP 呼叫 |
| `repair_answer.py`、`repair_grounding.py`、`repair_generation.py`、`repair_speech.py` | 維修答案生成、引用驗證、退回來源文字及播報文字 | 接在維修檢索 API 後 |
| `cached_dual_language_tts.py`、`TTS_Models/` | 中文 PrimeTTS、英文 Piper，以及固定語句快取 | HMI 回覆與警報播報 |
| `RAG/vector_toc_step/` | 本次命令指定的 E5／FAISS 索引 | API 依 `YUNTECH_RAG_VECTOR_DIR` 讀取 |
| `tools/`、`evaluation_results/`、`report_materials/` | 評測、實驗與報告素材 | 不屬於啟動時的主要控制流程 |

### 4.1 語音主路徑

```mermaid
sequenceDiagram
    participant User as 使用者
    participant Main as demov4.2_orin.py
    participant Wake as openWakeWord／Recording
    participant Speech as Whisper encoder＋Projector
    participant Qwen as 常駐 Qwen GGUF
    participant Router as SkillRouter
    participant HMI as HMI／TTS
    User->>Wake: 喚醒詞或按 HMI 語音鍵
    Wake->>Main: 已喚醒；錄音成 WAV
    Main->>Speech: 未降噪原始 WAV
    Speech->>Qwen: 投影後的語音 embedding
    Qwen-->>Main: 解碼文字
    Main->>Qwen: 意圖分類與文字正規化
    alt 車控命令
        Qwen-->>Router: skill／arguments／證據
        Router-->>Main: 已驗證路由
        Main->>HMI: 執行結果與播報
    else 維修問題
        Main->>Main: 呼叫本機 RAG API，產生或取回手冊答案
        Main->>HMI: 答案與播報
    else 一般對話
        Main->>Qwen: 一般對話生成
        Qwen-->>HMI: 回覆與播報
    end
```

關鍵細節：主程式確實載入 `faster_whisper.WhisperModel`，但目前呼叫 `SpeechQwenDecoder.transcribe()`，其 `_project_audio()` 使用 Whisper 的 encoder；文字 token 由同一個常駐 Qwen GGUF 解碼。不能把目前正式路徑簡寫為「Whisper 直接轉錄」。`demov4.2_orin.py` 中仍留有 `transcribe_fast()`，但當前語音迴圈使用的是 projector 路徑。預設語音模型是 `Whisper_Models/faster-whisper-medium`，projector 是 `WTL_model/projector_best.safetensors`，Qwen 是 Unlimited-OCR 目錄下的 `Qwen3.5-2B-Q5_K_M.gguf`。主程式還會以 `audio/test.wav` 預熱 encoder／projector。

### 4.2 利用 LLM 正規化語音辨識文字

這是**執行時的獨立語意處理步驟**：`SpeechQwenDecoder.transcribe()` 先把音訊解碼成文字；`process_qwen_command()` 再把這段文字交給 `llm_intent_classifier.py` 的 `LLMIntentClassifier.classify()`。分類器透過 Unlimited-OCR 的 `local_llm.py` 呼叫本機 Qwen，同一次推論產生修正後文字、意圖及必要的工具參數。它處理的是 ASR 文字，不是把音訊重新轉錄，也不是建立 RAG 向量索引。

```mermaid
flowchart LR
    A[音訊解碼原文 q<br/>可能有同音／近音／拼字錯誤] --> B[LLMIntentClassifier<br/>Qwen＋工具目錄＋故障候選]
    B --> C[結構化 JSON<br/>k 意圖／n 正規化文字／t 工具／e 原文證據]
    C --> D[程式後處理與退回原文]
    D -->|control| E[SkillRouter 驗證參數<br/>UnifiedSkillExecutor 執行]
    D -->|repair| F[維修 API<br/>以正規化問題＋原文查手冊]
    D -->|other| G[一般對話生成]
```

分類器的 prompt 明定 `q` 是可能誤聽的原文，並提供車控工具清單、合法參數與故障候選。輸出中的 `k` 分為 `control`、`repair`、`other`；`n` 是整理後的文字；車控 `t` 包含工具 ID 與參數，`e` 要保留輸入中的原文片段。程式把 JSON 解析成 `normalized_text`、`intent`、`skills` 等欄位，並有針對明確車控說法、維修語意、空白／佔位文字及部分語言不符輸出的後處理。因此正規化效果是 **Qwen 輸出加程式規則**，不能全部歸功於模型本身。

原始碼中的 few-shot 範例包括「請把冷汽打開」→「請把冷氣打開」、「煞車一場怎麼查」→「煞車控制故障」、`Turn on the height beans` → `Turn on the high beams`。這些是 prompt **設計範例，不是實測命中紀錄**。維修類別的 `fault_id` 來自分類器提供的候選，但候選不是整份 PDF 的封閉章節表；未命中候選的故障描述仍可送到後續手冊檢索。

主程式以 `decision.normalized_text` 顯示正規化結果。維修分支把正規化文字作為查詢，並透過 `original_question` 同時傳原文給 `vehicle_fault_rag_api.py`；API 可能再根據 PDF 章節做**第二次故障標題正規化**，這與語音後的分類器步驟不同。一般對話分支目前仍把**原文**傳給回覆生成器；車控分支則以結構化技能與參數路由，不能把畫面顯示的 `n` 誤當成唯一的執行依據。既有正規化測試及其版本限制見第 11.1 節；本次只盤點原始碼，沒有重測。

### 4.3 車控路徑

`LLMIntentClassifier` 先判斷意圖與工具參數；`SkillRouter` 根據 `skill_registry.py` 的清單驗證路由，主程式再把可執行項目交給 `UnifiedSkillExecutor` 預檢與執行。執行器按 `execution_kind` 分流：`can`／`navigation`／`vehicle`／`vehicle_can` 使用 `CANSkillExecutor`；`dashboard` 使用 `CommandBackend`。HMI 觸控命令可經 Dashboard 的共享 sender 進入相同 CAN 執行器。`YUNTECH_REAL_EXECUTION=1` 已由啟動腳本設定，因此正常路徑是**實際發送車控命令**，不是模擬模式。

主程式的 `monitor_vehicle_can()` 是接收端：開 raw SocketCAN socket、解析 classic CAN frame，再更新 HMI 與異常監測。此接收器本身不送出控制 frame。當前明確解碼的 ID 包括 `0x329`（電池溫度／電量）、`0x360`（車速）、`0x51A`（顯示車速）及 `0x420`（車門狀態）。送出端由執行器及相關 CAN 控制模組管理。

### 4.4 CAN 異常告警

`VehicleFaultMonitor` 對電池溫度高、電池電量低、車速過高、行駛中車門開啟做持續時間判定與解除遲滯。預設一般異常持續 `3.0` 秒；車門在移動中開啟的預設持續時間是 `1.0` 秒。告警放入佇列，由故障工作執行緒處理，更新 HMI 並播報。電池溫度與電量告警會嘗試查手冊；車速與車門告警用程式內固定安全文字。查手冊或生成失敗時也有固定安全文字退路。實際門檻可由 `YUNTECH_*` 環境變數覆寫，請以 `VehicleFaultMonitor.__init__` 為準。

## 5. Unlimited-OCR 的資料建置架構

### 5.1 從 PDF 到索引

```mermaid
flowchart LR
    A[input/*.pdf] --> B[ocr_pipeline.py]
    B -->|可用時優先| N[PyMuPDF PDF 原生文字層]
    B -->|文字層不可用時| O[baidu/Unlimited-OCR 逐頁辨識]
    N --> C[flash/cache/文件雜湊/設定雜湊/]
    O --> C
    C --> D[document.md／document.txt／chunks.jsonl]
    D --> E[flash/rag/catalog.json<br/>documents.jsonl／all_chunks.jsonl]
    E --> F[toc_step_aware_chunker.py<br/>--no-embed]
    F --> G[flash/rag/all_chunks_toc_step.jsonl]
    G --> H[build_rag_index.py<br/>intfloat/multilingual-e5-base]
    H --> I[RAG/vector_toc_step/<br/>chunk.index／document.index／metadata／manifest]
```

`ocr_pipeline.py` 先檢查 PDF 原生文字層是否足夠可用。可用時直接擷取，保留雙欄閱讀順序，無須載入 Unlimited-OCR 模型；不可用的頁面才渲染成影像、載入 `baidu/Unlimited-OCR` 辨識。因此檔名雖叫 OCR pipeline，**不代表每一頁都由視覺 OCR 模型辨識**。快取按 PDF SHA-256 與 OCR 設定識別；逐頁結果組裝成具有 `## 第 N 頁` 標記的 `document.md`、純文字 `document.txt`、chunk 資料及全域 catalog。

`toc_step_aware_chunker.py` 使用原 PDF 目錄結構及查修步驟切塊：保留章節階層、排除目錄頁、將程序主步驟當邊界，保留該步驟內的子步驟。現行 Gradio 上傳流程以 `--no-embed` 執行切塊；正式 E5 embedding 由下一步的 `build_rag_index.py` 產生。目錄下 `RAG/all_embeddings_toc_step.pt` 等 `.pt` 檔屬其他實驗／產物；**這次車載檢索 API 讀的是 `vector_toc_step` 的 FAISS 檔案**。

`build_rag_index.py` 讀 `all_chunks_toc_step.jsonl` 及 `documents.jsonl`，用 `intfloat/multilingual-e5-base` 建立 L2 正規化向量，寫出 chunk 與 document 兩層 `IndexFlatIP` 索引，並用 SQLite 保存 embedding 快取。查詢時 `rag_search_reranker.py` 依索引 manifest 載入相同 E5 模型，先做 dense recall，合併字詞候選，最後用 `BAAI/bge-reranker-v2-m3` 重新排序並判斷內容是否足夠。BGE reranker 按需載入。

### 5.2 文件建置的獨立入口

- `Unlimited-OCR/app.py` 是 Gradio 文件問答 GUI。上傳 PDF 時，它會複製至 `input/`，視情況等待 OCR systemd 服務或自行執行一次 `ocr_pipeline.py`，再執行 TOC／步驟切塊及 E5 索引建置，最後重載模型。它還提供既有 PDF 選擇、RAG 問答及串流回覆。**車載啟動腳本沒有啟動此 GUI**。
- `Unlimited-OCR/unlimited-ocr.service` 是 systemd unit 定義，命令為 `ocr_pipeline.py --watch --scan-interval 15`。這份檔案的存在不等於服務已啟用；本報告未查詢服務狀態。
- `Unlimited-OCR/sop_api.py` 是獨立的 PCB SOP FastAPI，含 `/api/knowledge`、`/api/knowledge/upload`、`/api/analyze`、`/api/chat`、`/api/chat/stream` 等接口。其上傳／索引實作與 Gradio `app.py` 不完全相同；**不要把它當作本次車載 `/api/retrieve` 的伺服器**。

## 6. 車載維修 RAG 的精確行為

### 6.1 API 契約

服務檔案：`YuntechONE_DEMO_JJ/vehicle_fault_rag_api.py`。本次啟動綁 `127.0.0.1:8010`。

| 方法及路徑 | 用途 | 重要欄位 |
|---|---|---|
| `GET /health` | 回傳 API 可用、檢索引擎是否已載入、手冊檔名及索引路徑 | `ok`, `loaded`, `source_file`, `vector_dir` |
| `POST /api/retrieve` | 取得維修手冊依據，不在此 API 生成最終自然語言答案 | 請求：`question`, `original_question?`, `grouped_sections`, `e5_only`；回應：`found`, `messages`, `sources`, `mode`, `context_lines`, `required_citations`, `fallback_answer`, `direct_answer`, `sections` 等 |

主程式的 `retrieve_vehicle_fault_messages()` 使用 `requests.post()` 呼叫這個 API，預設 timeout 60 秒。`found=false`、空 messages 或 HTTP 錯誤會回到主程式的錯誤處理。

### 6.2 三種主要查詢分支

1. **語音維修問題**：`process_qwen_command()` 傳 `e5_only=true`，同時送正規化問題與原始語音文字。API 先檢查已索引的 PDF 章節路徑與 OCR Markdown 章節。明確命名的故障如符合原文程序條件，可回 `direct_answer`，主程式直接使用而不再呼叫回答 Qwen。若為具體症狀或沒有直接答案，會使用 E5／FAISS 檢索與 reranker；對應章節成立時，主程式用 Qwen 生成限於來源內容的維修回答。`e5_only` 這個欄位名**不代表整條路徑只執行 E5**，因為命名故障仍可能走原文章節捷徑。
2. **自動 CAN 故障告警**：預設不設 `e5_only`、不設 `grouped_sections`。API 優先對 OCR Markdown 的章節標題做動態比對，找不到再嘗試向量 chunk。若有 `direct_answer` 則用原文；否則主程式 Qwen 根據 API 提供的材料產生簡短提醒，並用 `repair_grounding.py` 驗證；不通過可退回原文 fallback。
3. **`grouped_sections=true`**：API 會走多章節聚合流程，可對口語症狀做標題正規化，必要時將向量 chunk 當作章節定位線索，回傳完整章節而非只拼接零散 chunk。此模式存在於 API，但本次已檢查的兩個主要主程式呼叫點沒有設它。

`_indexed_pdf_section_context()` 會用索引 metadata 的 `section_path` 與頁碼範圍定位章節，再從 `Unlimited-OCR/input/故障查修.pdf` 的**原生 PDF 文字層**抽出完整內容；`_dynamic_section_context()` 則讀 catalog 指向的 `document.md`。因此答案來源可能是 PDF 原生文字層、OCR Markdown 或索引 chunk，不能一律稱為「OCR 模型直接生成的文字」。

### 6.3 回答與引用

API 組成帶來源行號的 `context_lines` 與 Qwen messages，標識如 `P0004-L0050`；chunk 路徑會用 `P0004-C01-L0001` 形式。回傳 `sources` 記錄 PDF 檔名與頁碼，`required_citations` 指示應引用的來源行。主程式在症狀題使用 `repair_answer.generate_section_answers()` 按章節生成，`repair_answer.validate_answer()` 檢查引用是否存在、是否跨章混用，以及長段落是否無引用。明確故障名稱可直接使用 `direct_answer`。如果檢索不足或失敗，語音路徑回覆「找不到足夠相關內容」；CAN 路徑使用固定安全提醒。

### 6.4 當前索引快照

以 `YuntechONE_DEMO_JJ/RAG/vector_toc_step/index_manifest.json` 與 metadata 的**盤點時內容**為準：

| 項目 | 目前值 |
|---|---|
| 索引建立時間 | `2026-09-24T14:24:24+00:00` |
| 原始 chunk 檔 | `/home/nvidia/Unlimited-OCR/flash/rag/all_chunks_toc_step.jsonl` |
| Embedding | `intfloat/multilingual-e5-base`，768 維，建立時使用 CUDA／float16 |
| FAISS | `IndexFlatIP`；對 L2 正規化向量做 inner product |
| 文件 | 2 份：`故障查修.pdf`、`PCB異常處理SOP_v1.pdf` |
| Chunk 向量 | 共 54；維修手冊 44，PCB SOP 10 |
| 其他檔案 | `chunk.index`、`document.index`、兩份 metadata JSONL、`embedding_cache.sqlite3`、`index_manifest.json` |

索引中包含兩份文件，但**本次車載 API 的 `source_file` 固定為 `故障查修.pdf`**；不能因索引含 PCB SOP 就推論車載問答會查 PCB SOP。`Unlimited-OCR/flash/vector` 也存在另一份較舊索引，manifest 顯示 33 個 chunk；這次命令不使用它。

### 6.5 API 請求與結果範例

以下是**欄位形狀示意**，不是本次實際執行取得的回答。直接呼叫此 HTTP API 不會發送車控 CAN frame，但第一次向量查詢可能載入 E5／FAISS／BGE 模型。

```json
{
  "question": "動力控制系統冷卻風扇不作動怎麼查？",
  "original_question": "冷卻風扇不會動，要怎麼檢查？",
  "grouped_sections": false,
  "e5_only": true
}
```

成功回應的關鍵欄位如下；實際文字、頁碼和 `mode` 取決於命中的分支：

```json
{
  "found": true,
  "mode": "dynamic_chunks",
  "section_title": "命中的手冊章節",
  "normalized_fault": null,
  "messages": [{"role": "system", "content": "..."}, {"role": "user", "content": "..."}],
  "sources": [{"source_file": "故障查修.pdf", "page": 2, "section_id": "..."}],
  "context_lines": [{"id": "P0002-C01-L0001", "page": 2, "line": 1, "text": "..."}],
  "required_citations": [],
  "fallback_answer": "手冊來源文字整理",
  "direct_answer": null,
  "sections": [{"title": "...", "pages": [2], "line_ids": ["P0002-C01-L0001"]}]
}
```

`found=false` 且 `reason=no_relevant_document_context` 表示 API 無足夠相關內容。`/health` 的 `loaded=false` 只說明向量引擎尚未建立；因為它是延遲載入，**不能單靠這個欄位判定檢索服務故障**。API 目前明確將 `FileNotFoundError`、`ValueError` 的文件問題轉為 HTTP 503；模型載入及其他非預期錯誤的行為須看實際服務日誌。

## 7. 設定與執行環境

下表列常用設定。值是程式內預設或啟動腳本覆寫；若使用者的 shell 額外設定環境變數，實際值可能不同。

| 變數 | 本次命令／預設 | 作用 |
|---|---|---|
| `YUNTECH_RAG_VECTOR_DIR` | 本次命令明設 `/home/nvidia/YuntechONE_DEMO_JJ/RAG/vector_toc_step` | 車載 API 使用的 FAISS 索引目錄 |
| `YUNTECH_OCR_ROOT` | `/home/nvidia/Unlimited-OCR` | API 匯入 RAG 模組與讀取 catalog／PDF 的根目錄 |
| `YUNTECH_REPAIR_MANUAL` | `故障查修.pdf` | 車載 API 鎖定的文件檔名 |
| `YUNTECH_FAULT_RAG_URL` | `http://127.0.0.1:8010/api/retrieve` | 主程式呼叫維修 API 的 URL |
| `YUNTECH_FAULT_RAG_TIMEOUT` | 60 秒 | 主程式 HTTP timeout |
| `VEHICLE_HMI_ENABLE_CAN` | 啟動腳本設 `1` | HMI 使用 CAN 能力 |
| `YUNTECH_REAL_EXECUTION` | 啟動腳本設 `1` | 啟用實際命令執行器 |
| `YUNTECH_CAN_CHANNEL` / `YUNTECH_CAN_INTERFACE` | `can0` / `socketcan` | CAN 收發介面 |
| `YUNTECH_WHISPER_MODEL` | `./Whisper_Models/faster-whisper-medium` | 語音 encoder 模型 |
| `YUNTECH_SPEECH_PROJECTOR` | `WTL_model/projector_best.safetensors` | Whisper → Qwen 語音投影模型 |
| `YUNTECH_QWEN_MODEL` | `/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf` | 主程式意圖、語音解碼及文字生成共用 Qwen |
| `YUNTECH_QWEN_N_CTX` | `8192` | 主程式 Qwen context |
| `YUNTECH_RAG_TOP_K` / `YUNTECH_RAG_DENSE_CANDIDATES` | `6` / `20` | API chunk 輸出數及向量候選數 |
| `YUNTECH_RAG_MIN_SCORE` | `0.15` | 車載 API reranker 最低分數 |
| `YUNTECH_RAG_CONTEXT_CHARS` | `7000` | 車載 API 檢索上下文上限 |
| `YUNTECH_RAG_EMBEDDING_DEVICE` / `YUNTECH_RAG_RERANKER_DEVICE` | `auto` / `auto` | E5／BGE 裝置選擇 |
| `YUNTECH_MUSIC_DIR` | 車載專案的 `歌單/` | HMI 音樂檔掃描目錄 |
| `HF_HUB_OFFLINE` / `TRANSFORMERS_OFFLINE` | 腳本設 `1` | 偏向本機模型與快取 |

這份專案以 Jetson Orin NX 環境及本機模型為設計目標。主程式在 Linux 上預設以 CUDA float16 載入 faster-whisper encoder；OCR 的視覺模型需要 CUDA；檢索 E5／BGE 的裝置設定為 `auto`。上述是程式配置，**非本次實測到的模型載入狀態**。

### 7.1 依賴與故障定位

| 現象 | 第一個應檢查的位置 | 原因／範圍 |
|---|---|---|
| 腳本立即退出 | `start_vehicle_hmi_can.sh` 與 `/home/nvidia/miniconda3/envs/LLM/bin/python` | 啟動腳本會先檢查 Python 路徑；主程式的例外也會讓前景程序結束 |
| HMI 沒出現，語音程序仍在 | `Dashboard_GUI_v2.py`、`vehicle_hmi_app.py`、圖形環境 `DISPLAY` | Qt WebEngine 位於獨立程序；HMI 啟動失敗不一定是 RAG 問題 |
| 喚醒後無法解碼語音 | `audio/test.wav`、Whisper 模型、`WTL_model/projector_best.safetensors`、`speech_qwen_decoder.py` | 主程式啟動會預熱 encoder／projector；正式路徑還依賴本機 Qwen GGUF |
| 維修 API `/health` 可回，但問答失敗 | `vehicle_fault_rag_api.py` 日誌、`VECTOR_DIR/index_manifest.json`、模型快取 | health 不會強制載入 E5／FAISS；第一次檢索才會載入 |
| 回答與手冊不一致 | API 回傳的 `mode`、`direct_answer`、`context_lines`、`sources` | 先確認該次是原文捷徑、PDF 文字層、OCR Markdown 或向量 chunk |
| 新 PDF 已放入 `input/`，車載問答仍舊 | OCR catalog、`all_chunks_toc_step.jsonl`、`vector_toc_step/index_manifest.json`、API 是否重載 | 放 PDF、OCR、切塊、建索引、長駐引擎重載是不同階段 |
| CAN 資料不更新 | `YUNTECH_CAN_CHANNEL`、SocketCAN `can0` 與 `monitor_vehicle_can()` 日誌 | 主程式接收執行緒在介面未就緒時會重試 |
| 語音車控有分類、無實際動作 | `SkillRouter` 路由、`UnifiedSkillExecutor` 預檢、SocketCAN 發送日誌 | 分類成功不等於路由已核准，也不等於 CAN frame 已送出 |

這個表是依原始碼建立的**排查地圖**，不是現場故障診斷結果。完整執行通常需要本機 GGUF、Hugging Face 模型快取、CUDA／CTranslate2、PyAudio 音訊設備、PyQt5 WebEngine、FAISS、SentenceTransformers、python-can 及已配置的 SocketCAN 介面；具體依賴版本應以實際 LLM Conda 環境為準。本次未安裝或更新套件。

## 8. 檔案與資料的位置

```text
/home/nvidia/
├── YuntechONE_DEMO_JJ/
│   ├── start_vehicle_hmi_can.sh       # 本次入口
│   ├── demov4.2_orin.py               # 車載主程式
│   ├── vehicle_fault_rag_api.py       # 8010 檢索 API
│   ├── Dashboard_GUI_v2.py            # 主程式側 HMI bridge
│   ├── vehicle_hmi_app.py             # PyQt HMI 子程序
│   ├── vehicle_hmi_ui/                # HTML、CSS、JS、圖檔
│   ├── speech_qwen_decoder.py         # Whisper encoder → projector → Qwen
│   ├── llm_intent_classifier.py       # 車控／維修／一般對話分類
│   ├── skill_router.py
│   ├── skill_registry.py
│   ├── unified_skill_executor_headless_v3.py
│   ├── can_skill_executor_all_v2.py
│   ├── command_backend.py
│   ├── repair_answer.py / repair_grounding.py / repair_generation.py
│   ├── Recording.py / cached_dual_language_tts.py
│   ├── Wake_Models/ Whisper_Models/ WTL_model/ TTS_Models/
│   └── RAG/vector_toc_step/           # 本次查詢的現成 FAISS 索引
└── Unlimited-OCR/
    ├── input/                         # 原始 PDF，含故障查修.pdf
    ├── flash/cache/                   # 逐頁文字與 document.md
    ├── flash/rag/                     # catalog、chunks、documents 清單
    ├── flash/vector/                  # 另一份索引，非本次命令所用
    ├── ocr_pipeline.py                # PDF 文字擷取／視覺 OCR
    ├── toc_step_aware_chunker.py      # 目錄與步驟切塊
    ├── build_rag_index.py             # E5／FAISS 索引建置
    ├── rag_search_reranker.py         # 查詢召回與重排
    ├── rag_chat_engine.py             # 檢索包裝器
    ├── local_llm.py                   # 本機 Qwen GGUF 介面
    ├── app.py                         # 獨立 Gradio 應用
    ├── sop_api.py                     # 獨立 PCB SOP API
    └── models/                        # Qwen GGUF 模型
```

## 9. 其他 AI 修改此專案時的注意點

1. **先分清即時流程與建置流程。** 修改車載回答時，優先看 `demov4.2_orin.py`、`vehicle_fault_rag_api.py`、`repair_*`；修改 PDF 解析／切塊／索引才看 Unlimited-OCR 的 `ocr_pipeline.py`、`toc_step_aware_chunker.py`、`build_rag_index.py`。
2. **資料來源有三層。** 原始 PDF 在 `Unlimited-OCR/input/`，OCR／文字擷取結果在 `flash/cache/`，向量索引在車載專案的 `RAG/vector_toc_step/`。只替換其中一層可能造成內容與索引不一致。
3. **`e5_only` 名稱容易誤導。** 語音維修請求雖傳 `e5_only=true`，命名故障仍有 PDF／OCR 原文捷徑。分析答案差異時應同時檢查 API 回傳 `mode` 與 `direct_answer`。
4. **原文回答與生成回答不同。** `direct_answer` 存在時主程式跳過回答生成；其他情況才用主程式的 Qwen 生成，並作來源驗證。API 的 `messages` 是提供給生成端的上下文，不是最終答案。
5. **索引只指定檢索路徑，不會自動刷新。** 新 PDF／新 chunk／新索引建置後，長駐 API 的 RAG engine 可能已持有舊 FAISS 物件；需要明確考慮服務重啟或重載。這是由初始化及持有方式推得的操作含意，並非本次做過的重載測試。
6. **本次腳本開啟實際 CAN 執行。** 測試車控修改前要先辨認 `YUNTECH_REAL_EXECUTION`、CAN channel 與發送路徑；只想測檢索或問答時，無須執行整個車載腳本。
7. **多個 Qwen 使用情境共存。** 主程式的常駐 2B Qwen 用於語音解碼、分類與回答；API 可按需載入獨立的章節正規化 Qwen；Unlimited-OCR Gradio／SOP API 也各自有模型 runtime。記憶體分析不能假設只有一個模型實例。
8. **不要把 `sop_api.py` 與 `vehicle_fault_rag_api.py` 混用。** 前者是 PCB 知識庫 API，後者才是本次車載維修 API。

## 10. 驗證範圍與證據索引

本報告已以原始碼確認啟動鏈、模組匯入、API 路由、語音分支、CAN 接收／控制分流、OCR 建置流程及 manifest 數值。第 11.1 節的新增測試確認 Unlimited-OCR 的本機 9B 回答與 4B Ragas 評審可在 Jetson CUDA 執行；**未進行車載端到端測試**，未確認目前 systemd 服務、8010 埠、音訊設備、CAN bus 或 HMI 畫面是否實際運作。索引統計是檔案快照，若重建索引會改變。

主要可追查位置：

| 主題 | 來源檔案／位置 |
|---|---|
| 啟動程序、環境變數 | `YuntechONE_DEMO_JJ/start_vehicle_hmi_can.sh` |
| 主程式語音／控制／CAN 告警 | `YuntechONE_DEMO_JJ/demov4.2_orin.py`：`main()`、`process_qwen_command()`、`VehicleFaultMonitor`、`vehicle_fault_worker()` |
| 語音投影與解碼 | `YuntechONE_DEMO_JJ/speech_qwen_decoder.py`：`SpeechQwenDecoder` |
| HMI 程序邊界 | `YuntechONE_DEMO_JJ/Dashboard_GUI_v2.py`：`run_dashboard()`；`vehicle_hmi_app.py`：`VehicleBridge` |
| 車控 | `YuntechONE_DEMO_JJ/skill_router.py`、`skill_registry.py`、`unified_skill_executor_headless_v3.py`、`can_skill_executor_all_v2.py` |
| 維修 API 與原文／檢索分支 | `YuntechONE_DEMO_JJ/vehicle_fault_rag_api.py`：`retrieve()`、`_dynamic_section_context()`、`_indexed_pdf_section_context()`、`_retrieved_chunks_context()` |
| 維修引用檢查 | `YuntechONE_DEMO_JJ/repair_answer.py`、`repair_grounding.py` |
| OCR／文字層／快取 | `Unlimited-OCR/ocr_pipeline.py`：`extract_native_page_text()`、`run_page_ocr()`、`assemble_rag_files()` |
| 切塊與建索引 | `Unlimited-OCR/toc_step_aware_chunker.py`、`build_rag_index.py` |
| 檢索模型及分數決策 | `Unlimited-OCR/rag_chat_engine.py`、`rag_search_reranker.py` |
| Gradio 上傳建置流程 | `Unlimited-OCR/app.py`：`upload_pdf_and_build_index()` |
| 現成索引統計 | `YuntechONE_DEMO_JJ/RAG/vector_toc_step/index_manifest.json`、`document_metadata.jsonl` |

### 給其他 AI 的最短上下文

> 我有兩個專案。`YuntechONE_DEMO_JJ` 是車載語音 HMI 主系統，透過 `start_vehicle_hmi_can.sh` 啟動 `vehicle_fault_rag_api.py`（localhost:8010）及 `demov4.2_orin.py`。啟動命令提供 `YUNTECH_RAG_VECTOR_DIR=/home/nvidia/YuntechONE_DEMO_JJ/RAG/vector_toc_step`，因此車載 API 查這份現成 E5／FAISS 索引；PDF、OCR Markdown 與 `rag_chat_engine.py`／`rag_search_reranker.py` 位於 `/home/nvidia/Unlimited-OCR`。主程式語音主路徑是 openWakeWord → 錄音 → Whisper encoder → WTL projector → 常駐 Qwen GGUF 解碼 → `LLMIntentClassifier` 用 Qwen 正規化誤聽文字並分類車控／維修／一般對話。車控經 SkillRouter 與 UnifiedSkillExecutor 送 SocketCAN／本機控制；維修問答把正規化文字和原文送到 8010 API，可能直接取手冊原文章節，也可能 E5／FAISS／BGE 檢索後用 Qwen 生成並驗證引用；CAN 異常則有獨立監控與播報。`Unlimited-OCR/app.py` 和 `sop_api.py` 是另外的應用，並未由該車載腳本啟動。請先讀本報告和對應現行原始碼，再根據實際 `mode`／`direct_answer` 分支分析問題。

## 11. 既有展示與測試數據：可以支持哪些「實作成果」

本節區分**程式功能**、**離線模型／檢索測試**、**現場互動紀錄**與**實車動作驗證**。舊數字來自封存檔案；另於 2026-09-24／25 對目前索引用 Unlimited-OCR 9B 問答及 Ragas 實測 30 題。沒有執行實車測試。過去實驗使用的程式／索引版本不一定等於第 3 節的當前啟動版本，跨版本不得直接合併成一個「系統成功率」。

### 11.1 可追溯的結果

| 證據 | 條件與結果 | 能支持的成果 | 不能據此宣稱 |
|---|---|---|---|
| [15 段既有錄音](evaluation_results/normalization_15_20260908/結果說明.md)；[原始統計](evaluation_results/normalization_15_20260908/summary.json) | 單一說話者、15 段中文短句共 33.28 秒；Whisper 轉錄後送 Qwen 分類。按既有 JSON 標註，正規化前後元件／動作匹配均 15/15；受支援指令技能與參數 10/10；5 筆未支援視訊會議未產生車輛技能。 | 在這 15 個已知短句上，轉錄與分類的離線配對結果。 | 正規化有提升（本組為 0 個百分點）、多人／噪音泛化、Router／CAN／實車動作成功率。標註未經獨立聽打。這批是較早的 Whisper decoder 路徑，不能直接當前版 projector 路徑分數。 |
| [80 句 PrimeTTS 合成音訊](evaluation_results/normalization_tts_20260912/結果說明.md)；[方法](evaluation_results/normalization_tts_20260912/實驗方法.md) | 60 句受支援指令、10 句否定、10 句未支援；單一合成聲音，無麥克風／噪音。Whisper CER 2.75%；指令規則匹配 52/60→56/60；Qwen 技能及參數完全正確 36/60；否定未產生工具 2/10，未支援未產生工具 7/10。Whisper／Qwen／TTS 分段平均 2.438／3.858／0.526 秒。 | 受控合成音訊下的 ASR、文字正規化及工具選擇基線，也明確揭露失敗案例。 | 真人車內準確率、完整語音到動作延遲，或車輛動作完成。這批使用當時的 Whisper `transcribe_fast` 路徑，而非目前的 projector 主路徑。 |
| [200 筆同批資料修正重測](evaluation_results/classifier_fix_20260914/修正與重測結果.md)；[summary](evaluation_results/classifier_fix_20260914/summary.json) | 固定另一批 100 句正確說法＋100 句近音說法的 Whisper 文字，只重跑 Qwen classifier／後處理。正確說法文字匹配 88→95/100、技能＋參數 60→69/100；近音說法文字匹配 69→76/100、技能＋參數 39→49/100。200 筆無執行例外；分類平均 3.260 秒、p95 3.946 秒。 | 特定靜音／近燈規則修正後，在**相同離線文字輸入**上的改善。 | 純 Qwen 模型改善、新的 ASR 成績、獨立保留集泛化或 CAN 實際動作；資料曾用於開發除錯。 |
| [406 筆中英文誤聽文字測試](report_materials/補充實驗_20260914_Whisper正規化/evaluation_results/asr_normalization_en150_20260918/擴充至150題結果.md)；[summary](report_materials/補充實驗_20260914_Whisper正規化/evaluation_results/asr_normalization_en150_20260918/summary.json) | 人工撰寫的誤聽風格文字直接送 Qwen classifier，不含音訊／Whisper；中文既有回歸 256/256，英文新設計 148/150，總計 404/406。兩筆英文錯誤在結果檔逐項列出。只檢查第一個 tool call 的 skill。 | 對這批中英文文字變體的工具類別容錯。 | ASR 正確率、參數完全正確率、現場控制成功率，或獨立第三方測試結果。 |
| [Whisper encoder＋projector＋Qwen 簡報](report_materials/Whisper_Qwen35_開發進度簡報_20260918_實測更新版.pdf) | 簡報記載 1 段中文真人錄音轉錄與其既有標註一致；另 1 段英文真人錄音 WER 40%；10 段自有 TTS 合成音訊為中文 5/5、英文 4/5。單一中文例的轉錄階段加總 1.843 秒、含文字回答加總 2.952 秒，均排除載入等開銷。 | Projector 語音特徵能進入 Qwen 並產生文字，以及少量單例推論計時。 | 大樣本 WER／CER、正式車載程序端到端延遲或實車控制效果；單例標註未經獨立聽打。 |
| [Reranker 49 題常駐測試](report_materials/補充實驗_20260918_Reranker與維修回答品質/資料說明.md)；[逐題 JSON](report_materials/補充實驗_20260918_Reranker與維修回答品質/evaluation_results/reranker_warm_benchmark/rag_reranker_result_warm.json) | 同一批 49 個既有問法：純 E5 與 E5＋BGE 的 Recall@1 為 36/49→38/49、Recall@3 為 46/49→49/49、Recall@6 同為 49/49；MRR 0.842→0.871；平均搜尋時間 0.038→0.734 秒。本次盤點依逐題 JSON 重算了命中數、MRR 與平均時間，與封存報告一致。 | 當時索引與題組上 reranker 的**排序品質／時間權衡**。 | 所有未知症狀皆可檢出，或目前 `vector_toc_step` 索引的同等成績；舊版使用 `Unlimited-OCR/flash/vector`，且 15 題 target 標籤曾依手冊目錄修正。 |
| [Ragas 15 題批次](evaluation_results/ragas_ocr_15_2b_20260924/結果說明.md)；[summary](evaluation_results/ragas_ocr_15_2b_20260924/summary.json)、[manifest](evaluation_results/ragas_ocr_15_2b_20260924/manifest.json) | 15 題一般問法中 12 題有已記錄評分；生成回答 10 題、原文備援 2 題。Ragas 0.4.3：Faithfulness 平均 0.6349（有效 6/12）、Context Precision Without Reference 0.6971（12/12）、Answer Relevancy 0.8152（12/12）。自訂章節名稱字串命中 15/15。 | 當時 Unlimited-OCR `app.chat_submit()` 問答路徑的**局部、帶分母**品質觀察。 | 15 題全部都得到有效 Faithfulness、OCR 字元辨識率、手冊答案正確率或目前車載 API 品質。此批使用舊 `flash/vector` 索引、AI 自建題目及同家族本機 Qwen 評審；不是本次 `vector_toc_step`＋`vehicle_fault_rag_api.py` 的端到端評測。 |
| [本次 9B／Ragas 30 題分析](evaluation_results/ragas_ocr_9b_vector_toc_step_30_20260924/分析補充.md)；[逐題分數](evaluation_results/ragas_ocr_9b_vector_toc_step_30_20260924/scores.csv)、[summary](evaluation_results/ragas_ocr_9b_vector_toc_step_30_20260924/summary.json)、[manifest](evaluation_results/ragas_ocr_9b_vector_toc_step_30_20260924/manifest.json) | 用目前 `RAG/vector_toc_step`，Unlimited-OCR `app.chat_submit()`＋9B 回答，15 題一般與 15 題症狀問法；23 題流程生成輸出、7 題拒答。Ragas 0.4.3 以本機 4B 評審：Faithfulness 0.8555、Context Precision Without Reference 0.8676、Answer Relevancy 0.6833，三項均為有效 23/30（平均只對 23 題計算）；章節名稱字串命中 24/30。唯一評審 JSON 語法錯誤已只修正理由欄位引號後，依原 verdict 和 Ragas 公式補計，原始輸出與修補雜湊均保留。 | 對**目前索引、9B 模型及這 30 題**的文件問答品質、拒答覆蓋率與可追查的低分案例。 | OCR 字元辨識率、車載 `vehicle_fault_rag_api.py` 品質、手冊答案事實正確率或實車表現；題組是既有 AI 自建，沒有人工 reference answer，生成與評審仍是同家族模型。不能把它與舊版 2B／15 題當成可比較的前後提升。 |
| [同音檔兩種推論方式](report_materials/direct_answer_comparison_20260918/比較說明.md)；[逐次統計](report_materials/direct_answer_comparison_20260918/summary.json) | 同一 3.584 秒音檔，每法 3 次。兩組都生成 64 tokens 的前兩次，兩階段平均 4.9604 秒、直接回答平均 4.4153 秒；但直接回答第 3 次只生成 15 tokens 且未回答問題。 | 對單一音檔、少量重複的速度與品質權衡觀察。 | 直接回答在同等品質下普遍快 22.5%；3 次完整平均受到第 3 次短輸出影響。亦非正式 HMI／CAN 端到端時間。 |

上表的 80、200、406、49、15 與 30 題分別測不同輸入、版本、指標與流程。**不能相加成一個總樣本數或一個整套系統準確率。** 2026-09-18 的 [補充實驗資料包](report_materials/補充實驗_20260918_Reranker與維修回答品質/資料說明.md) 另有 30 題「RAGAS 風格」自寫評分；它不是 `ragas` 套件結果，且由同一顆本機 2B Qwen 同時生成與評分，只適合作探索性設定比較，不與真正的 Ragas 分數混稱。

### 11.2 現場互動紀錄與實車證據缺口

- [`Start.txt`](Start.txt) 保存一段較早版本的主程式終端輸出：喚醒詞分數達標、完成錄音、Whisper 取得「關閉車窗」、Qwen 選出 `vehicle.window.all.set`，Router 回 `dry_run_ready`。同一段日誌明寫 `real_execution=False`、`[DRY RUN] ... 未送出實際控制`。這能證明當時至少有一次**軟體互動鏈紀錄**，不能證明 CAN frame 已發送或車窗已動作；後段還有另一次啟動紀錄，不是同一回合的成功閉環。
- `opVideo/A2.mp4`、`B2.mp4`、`C2.mp4` 經抽取影格檢查，內容是視覺動畫，未顯示車輛、ECU 回報或語音指令與實體動作的連續過程。不能把它們稱為實車展示影片。
- 既有專題 PDF `/home/nvidia/Documents/專題報告書_20260910/基於生成式模型的嵌入式車載多功能智慧助理_專題報告書_v2.pdf` 在第 5.2、7.1 節明示：15 筆測試未呼叫實際執行器、未送 CAN、未測實車動作；第 5.3 節也說 HMI 圖是離線呈現，擷取當下未連接即時後端與 CAN。這與原始測試結果一致。
- 在本次盤點的兩個專案及上述報告材料中，**沒有找到可把現行 `YUNTECH_REAL_EXECUTION=1` 路徑確認為實車動作完成的成套證據**：例如同一試次的語音／觸控輸入、決策、CAN TX 記錄、ECU RX 狀態或實體動作影片、時間戳與成功／失敗統計。這表示「本次可取得的檔案不足以證明」，不表示實車展示從未發生。

因此對外可直接採用的準確表述是：「已實作可連接 SocketCAN 的車載控制與維修問答流程；已保存離線語音、分類與檢索測試結果。」若要寫「已在實車完成某項動作」或給出「實車成功率」，仍需要可對應到具體測試回合的 ECU／實體狀態證據。若另有未放在這兩個專案的現場影片、CAN trace 或測試表，應連同日期、車輛／測試台條件、軟體版本及每次結果附入此節。
