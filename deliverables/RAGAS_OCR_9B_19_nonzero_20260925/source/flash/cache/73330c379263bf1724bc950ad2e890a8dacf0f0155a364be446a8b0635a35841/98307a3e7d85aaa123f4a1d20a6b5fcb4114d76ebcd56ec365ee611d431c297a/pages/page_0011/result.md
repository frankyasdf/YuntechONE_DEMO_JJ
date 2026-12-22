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
