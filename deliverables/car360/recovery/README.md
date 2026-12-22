# Qt 顯示復原

正式入口仍是專案根目錄的 `./start_vehicle_hmi_can.sh --intent lora`，這個入口會接實車 CAN。顯示的復原由 `hmi_recovery.py` 負責，原始車控及語音程序不需要為了復原畫面而重啟。

- Qt 偵測到網頁渲染程序被終止、載入失敗，或網頁在 30 秒內未確認首次車況時，會重建本機頁面與 QWebChannel。重試間隔從 1 秒起逐次加倍，最長 60 秒；穩定運作 90 秒後重置。頁面重建時，音樂播放進度與手動旋轉角度不保留。
- Qt 程序保留原本的 VehicleBridge 和主程式連線，持續接收最新車況。新頁面讀取這份快照及手動車窗鎖定剩餘時間，不重新執行車控命令。
- 每 3 秒讀取 /proc/meminfo。可用記憶體低於 256 MiB，或低於 512 MiB 且可用交換空間低於 256 MiB 時，暫時釋放車模，使用原版狀態圖。一般復原需連續 6 秒至少 768 MiB。短時間連續兩次以上頁面故障時，改為連續 30 秒至少 1280 MiB。這些數值是程式的保護門檻。
- 車模載入時若可用記憶體低於 1280 MiB，會以相同的 GLB、貼圖及 GPU 車窗動畫運作，關閉多重取樣與 HDR 環境光，畫布長邊上限為 720 像素。WebGL 中斷後先等 5 秒再以此模式重試，若仍失敗，等待時間逐次加倍至 60 秒。記憶體保護期間暫停重試。
- 以日誌中的 `[ONE] GPU 3D renderer=NVIDIA` 確認已繪製車模。車燈、天窗和車窗動作時保持手動視角並可拖曳。車窗移動時顯示 `GPU window`。開門時暫用原車門狀態圖，日誌會顯示 `PNG door-open`。
- 啟動腳本維持 `YUNTECH_RAG_PREWARM=full` 預設值。E5 和 Reranker 預熱後，檢索服務透過 glibc 的 malloc_trim 釋放閒置的主機記憶體，保留常駐模型及 CUDA 快取。
- 日誌寫入 `~/.cache/Vehicle HMI/display.log`，每檔 256 KiB，保留兩份舊檔。若車機系統連同 Qt 主程序或語音程序都終止，網頁復原機制無法重建主程序。
- 備份在 `deliverables/car360/integration/before-recovery.tar`。新模組 `hmi_recovery.py` 需與 vehicle_hmi_app.py 一起部署。
- 這次調整前的顯示程式與啟動檔備份為本目錄的 `before-gpu-priority.tar`，檢索服務備份為 `before-warmup-trim.tar`。

## 隔離測試

從專案根目錄使用桌面環境執行以下指令。測試使用本機模擬車況及獨立的 Qt 視窗，會中止測試建立的 WebEngine 渲染子程序。測試記憶體不足時使用注入數值，不耗盡系統記憶體。重複測試的最後階段需要有足夠記憶體來啟用模型。

```bash
/home/nvidia/miniconda3/envs/LLM/bin/python deliverables/car360/recovery/test_display.py --repeat
/home/nvidia/miniconda3/envs/LLM/bin/python deliverables/car360/recovery/test_display.py --gpu
/home/nvidia/miniconda3/envs/LLM/bin/python deliverables/car360/recovery/test_warm_gpu.py
```

第二項驗證顯示角度、車門、車窗、WebGL 中斷和記憶體保護。第三項會載入本機兩個語意檢索模型並開啟 GPU 車模，確認預熱後再次檢索仍使用同一批模型。這些測試均使用模擬車況，沒有開啟實車 CAN 或語音主程式。
