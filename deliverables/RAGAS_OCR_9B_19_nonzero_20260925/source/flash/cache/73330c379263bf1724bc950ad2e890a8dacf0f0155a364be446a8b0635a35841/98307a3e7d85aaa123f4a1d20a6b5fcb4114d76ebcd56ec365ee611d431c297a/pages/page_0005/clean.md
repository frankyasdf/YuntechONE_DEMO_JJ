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
