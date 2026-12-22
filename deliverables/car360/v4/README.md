# YunTech ONE 智慧座艙預覽

從專案根目錄執行下列指令。

```bash
./deliverables/car360/open.sh
./deliverables/car360/open.sh --voice
./deliverables/car360/open.sh --model
```

使用 ./open.sh --voice 開啟本機語音預覽。按下說話後錄音三秒，瀏覽器需允許麥克風。音訊在本機傳給 Whisper Base，無 CAN、無喚醒詞。首次辨識需載入模型。可說「開啟車窗」「關閉車窗」「右後車窗降一半」。天窗使用面板開關模擬，在俯視下最明顯。語音版只辨識四扇側窗。

./open.sh 開啟文字指令與按鈕版本。./open.sh --model 可看大圖。四窗順序為左前、右前、左後、右後。各值為 0 至 100 的開度。輸入 window.previewState({windows:[100,0,50,0]}) 可模擬狀態事件。

車身參考 [雲科大發表照](https://www.yuntech.edu.tw/images/post_content/campus/2023/11/1121125-12.jpg) 和專案側視圖。車尾與座艙為推估。motor.js 以 120 Hz 計算玻璃沿導軌的速度、阻尼和行程限制，參數為視覺模擬。未串接實車回授。窗戶模型獨立於原版左前窗固定關閉的顯示設定。

original.tar 是正式介面備份。v1 保存上一版模型與畫面。model.py 是 Blender 建模原始碼，bridge.py 使用暫存目錄中的 Blender。執行預覽不需要 Blender。

第三版保留 v2/ 供比對。光照來自 [Poly Haven Studio Small 09](https://polyhaven.com/a/studio_small_09)（CC0），以 studio.hdr 存於本機。RGBELoader.js 和 BufferGeometryUtils.js 取自 Three.js r146，授權見 LICENSE。重建 GLB 後執行 python3 pack.py 重新封裝網頁資源。


## 第四版操作

- 左側拖曳可旋轉車輛，視角列提供自動旋轉、側視、車尾、俯視和復位。右下角的放大鍵會收合控制區。再按一下可展開。
- 右側車窗分頁可分別設定關閉、半開、全開。燈光分頁能模擬車頭燈、方向燈與尾燈。再按一次可關閉。天窗與光效只存在於儀表板的嵌入視圖。
- 下方點按麥克風可輸入指令，語音版會在按下後要求麥克風權限。歷史鍵可查看本次指令。點選歌曲可從本機選一或多個音訊檔。
- 車速、檔位、車門和電池使用停車示例值。時間讀取本機時鐘。預覽與正式的 Qt、LoRA、CAN、維修問答服務分開執行，不會發車控命令。
- v3/ 保存改版前的 HTML、CSS、JavaScript、啟動工具與截圖。共用模型和 HDR 素材仍在上層目錄。
- node motor.test.cjs 測試車窗馬達。node verify.mjs 以本機 Chromium 檢查按鈕、畫面和視角，更新 dashboard.png、lights.png、top.png。
