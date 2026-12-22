# 專案目錄導覽（2026-11-09 整理）

## 日常操作

啟動入口維持不變：

```bash
cd /home/nvidia/YuntechONE_DEMO_JJ
./start_vehicle_hmi_can.sh --asr wtl
# 或完整 Whisper
./start_vehicle_hmi_can.sh --asr whisper
```

## 目錄用途

| 位置 | 用途 |
|---|---|
| 根目錄 Python／sh | 正式 HMI、辨識、分類、Router、CAN、RAG、TTS 與既有工具；保留 import 與資源路徑 |
| tests/ | 13 支回歸測試，與載入模型的實驗分開 |
| experiments/ | 9 支 WTL／Qwen 語音與 embedding 實驗 |
| tools/ | 打包、評測、資料處理工具與新的執行入口 |
| archive/backups/ | 原 backup_* 目錄與 *.bak_* 原始碼備份 |
| archive/packages/ | 根目錄原有 deliverables.zip、歌單.zip |
| archive/organization_20261109/ | 搬移清單、原始內容雜湊、修改前的測試原檔、驗證日誌 |
| evaluation_results/ | 實驗數據、逐次紀錄、CSV／JSON 與報告 |
| deliverables/ | 可交付的簡報、流程圖與測試成果包 |
| reports/、report_materials/ | 既有報告與報告素材，保留原有結構 |
| Whisper_Models/、WTL_model/、WTL_embedding_model/、TTS_Models/、Wake_Models/ | 模型與權重，沒有搬動 |
| RAG/、data/、configs/ | 檢索資料、應用資料與設定 |
| audio/、audio_db/、歌單/ | 執行及測試音訊、音樂資源 |
| vehicle_hmi_ui/、UI2/、opVideo/ | HMI 與影音素材 |
| IMS_YOLOV5AGX/、mvector/ 等 | 既有子系統，保留原路徑 |

## 執行測試

```bash
/home/nvidia/miniconda3/envs/LLM/bin/python tools/run_tests.py
# 指定測試模組
/home/nvidia/miniconda3/envs/LLM/bin/python tools/run_tests.py test_speech_frontend test_conversation_normalization
```

新的入口會設定專案根目錄及 tests 的 import 路徑。舊的 `python -m unittest test_...` 根目錄用法請改用以上入口。整理後共 126 項測試通過；不會啟動 HMI 或送出 CAN。

## 執行 WTL／Qwen 實驗

```bash
/home/nvidia/miniconda3/envs/LLM/bin/python tools/run_experiment.py test_WTL.py --help
```

檔名從 experiments/ 選擇；後續參數原樣傳給實驗程式。入口固定工作目錄為專案根目錄，保留既有相對模型／音訊路徑，並支援實驗間 import。

## 搬移與還原

本次沒有刪除檔案，也沒有搬動正式模型、執行資料、主程式或既有成果目錄。未確認用途的 tmp_file、bin.py、分類器變體等保留原位，不以名稱判定可刪除。

完整對照見 `archive/organization_20261109/moves.json`，每筆提供 old、new 及搬移前 SHA-256。還原時先確認 old 不存在，將 new 搬回 old；對曾修正相對路徑的測試，使用同目錄 originals/ 中對應的原檔。不要覆蓋整理後自行新增的修改。

已搬移之備份內文件／舊報告可能仍提到歷史路徑，保留原文不重寫。正式程式與打包工具有引用的根目錄文件（如 PROJECT_ARCHITECTURE_REPORT.md）留在原位。
