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
