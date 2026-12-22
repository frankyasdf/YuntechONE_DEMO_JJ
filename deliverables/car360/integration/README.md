# 正式 HMI 車體顯示

在專案目錄使用原有的 ./start_vehicle_hmi_can.sh --intent lora。這個正式入口會使用實車 CAN。獨立預覽的按鈕及語音服務未移植。

vehicle_hmi_ui/model/vehicle.js 從原版車圖讀取視角與狀態，沒有送出控制命令的介面。拖曳模型可旋轉。車窗開關時沿用原版的側視時間與左前窗固定關閉規則。燈號和天窗使用俯視，開門時使用原版對應車門組合圖。若無 NVIDIA WebGL 2，保留原車圖，不啟動軟體 3D。

check_qt.py 透過模擬 QWebChannel 測試車窗、車門、車燈、天窗、按鈕鎖定，並在同目錄產生截圖。此測試不載入 CAN、語音或 LLM。測試用的歌單是空的，車速及電量無資料。使用正式 LLM 環境的 Python 在桌面執行即可。

pre-install.tar 保存整合前的 vehicle_hmi_ui、Dashboard_GUI_v2.py、vehicle_hmi_app.py、start_vehicle_hmi_can.sh。若要還原，先比對後續修改。只需從備份取回 vehicle_hmi_ui/index.html、Dashboard_GUI_v2.py、vehicle_hmi_app.py 三個原檔，即可移除顯示套件的引用和 GLX 設定。
