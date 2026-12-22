# 0200_remain_battery 全資料夾語音配對測速

測試日期：2026-10-01（Asia/Taipei）。使用既有 `tools/benchmark_production_speech_frontend.py`，比較完整 Whisper Medium ASR 與正式 `SpeechQwenDecoder.transcribe()`（Whisper Encoder → WTL Projector → Qwen3.5-2B Q5_K_M）。

共 19 個 WAV，各 6 組交替順序配對，排除每個音檔的第 1 組暖機，共 95 組有效配對。模型載入不計時。計時範圍為既有 WAV 開始處理到完整轉錄文字產生，不包含錄音、意圖分類、Router、CAN、HMI 或 TTS。

完整 Whisper 平均 **2161.8 ms**；Projector＋Qwen 平均 **1269.2 ms**；平均節省 **892.6 ms（41.3%）**，速度 **1.70×**。合併降低率以兩路總平均計算。

## 各音檔延遲

| 音檔 | 音長（秒） | Whisper（ms） | Projector＋Qwen（ms） | 降低率 |
|---|---:|---:|---:|---:|
| 0000_other13_record.wav | 2.560 | 2197.2 | 1252.4 | 43.0% |
| 0200_remain_battery10_record.wav | 2.560 | 2119.8 | 1188.7 | 43.9% |
| 0200_remain_battery11_record.wav | 5.504 | 2241.8 | 1384.3 | 38.3% |
| 0200_remain_battery12_record.wav | 3.584 | 2159.8 | 1276.0 | 40.9% |
| 0200_remain_battery13_record.wav | 3.136 | 2163.2 | 1304.0 | 39.7% |
| 0200_remain_battery14_record.wav | 3.072 | 2113.7 | 1220.4 | 42.3% |
| 0200_remain_battery15_record.wav | 3.008 | 2210.5 | 1410.1 | 36.2% |
| 0200_remain_battery16_record.wav | 3.840 | 2160.0 | 1294.9 | 40.1% |
| 0200_remain_battery17_record.wav | 3.520 | 2107.0 | 1225.6 | 41.8% |
| 0200_remain_battery18_record.wav | 2.304 | 2092.4 | 1205.2 | 42.4% |
| 0200_remain_battery1_record.wav | 2.752 | 2111.5 | 1193.4 | 43.5% |
| 0200_remain_battery2_record.wav | 2.944 | 2114.1 | 1197.2 | 43.4% |
| 0200_remain_battery3_record.wav | 1.920 | 2164.0 | 1178.3 | 45.5% |
| 0200_remain_battery4_record.wav | 2.752 | 2132.4 | 1268.5 | 40.5% |
| 0200_remain_battery5_record.wav | 2.240 | 2113.7 | 1192.9 | 43.6% |
| 0200_remain_battery6_record.wav | 2.496 | 2219.9 | 1402.8 | 36.8% |
| 0200_remain_battery7_record.wav | 3.456 | 2170.2 | 1291.3 | 40.5% |
| 0200_remain_battery8_record.wav | 3.136 | 2315.0 | 1388.1 | 40.0% |
| 0200_remain_battery9_record.wav | 2.112 | 2168.0 | 1240.4 | 42.8% |

## 轉錄結果（排除暖機）

各欄列出所有不同輸出及出現次數；文字不同不代表任一路徑必然錯誤。本輪未建立人工聽打標註，不計算 CER、WER 或車控成功率。資料夾名稱不作為語音標籤，且尚未確認與訓練資料是否重疊。

| 音檔 | Whisper 輸出（次數） | Projector＋Qwen 輸出（次數） |
|---|---|---|
| 0000_other13_record.wav | Apa yang telah berlaku?（5/5） | 花太貴了（5/5） |
| 0200_remain_battery10_record.wav | 看一下屁眼（5/5） | 看一下屁眼（5/5） |
| 0200_remain_battery11_record.wav | 電動水泵沒有作用,怎麼辦（5/5） | 電流水脈沒有作用怎麼辦？（1/5）<br>電筒水暴沒有作用怎麼辦？（2/5）<br>電動水炮沒有作用怎麼辦？（2/5） |
| 0200_remain_battery12_record.wav | 溫度過高怎麼辦（5/5） | 溫度過高怎麼辦？（5/5） |
| 0200_remain_battery13_record.wav | 剎車失靈怎麼辦（5/5） | 沙車斯林怎麼辦？（1/5）<br>沙車失靈怎麼辦？（3/5）<br>沙車絲靈怎麼辦？（1/5） |
| 0200_remain_battery14_record.wav | Who is Obama?（5/5） | Who is Obama?（5/5） |
| 0200_remain_battery15_record.wav | 踩煞車沒有反應啦（5/5） | 踩煞車沒有反應啦！幹！（2/5）<br>踩煞車沒有反應啦，幹！（3/5） |
| 0200_remain_battery16_record.wav | Can you open the window?（5/5） | Can you open a window?（5/5） |
| 0200_remain_battery17_record.wav | Open Windows.（5/5） | Open the windows.（3/5）<br>Open a windows（2/5） |
| 0200_remain_battery18_record.wav | Close the windows（5/5） | close the windows.（1/5）<br>跨了Windows（3/5）<br>靠著Windows（1/5） |
| 0200_remain_battery1_record.wav | 今天天氣如何（5/5） | 晴天天氣如何（2/5）<br>晴天天氣如何？（3/5） |
| 0200_remain_battery2_record.wav | 你好嗎?（5/5） | 你好嗎？（5/5） |
| 0200_remain_battery3_record.wav | 打開車窗（5/5） | 打開車窗（5/5） |
| 0200_remain_battery4_record.wav | 今天的天氣好嗎（5/5） | 今天的天氣好嗎？（5/5） |
| 0200_remain_battery5_record.wav | 今天天氣如何（5/5） | 今天天氣如何（5/5） |
| 0200_remain_battery6_record.wav | I am fine, thank you.（5/5） | I ain't fine, say you.（2/5）<br>I am fine, say you.（1/5）<br>I am fine, thank you.（1/5）<br>I ain't fine, I ain't fine.（1/5） |
| 0200_remain_battery7_record.wav | What do you favorite class?（5/5） | What to do?（1/5）<br>What two you prefer?（1/5）<br>What two favorite classes?（1/5）<br>What do you prefer?（2/5） |
| 0200_remain_battery8_record.wav | Can you give me a box?（5/5） | Can you give me a box?（5/5） |
| 0200_remain_battery9_record.wav | Could you open the door?（5/5） | 可以從門洞進出（1/5）<br>Could you open the door?（2/5）<br>可你打開門？（1/5）<br>可去開個門？（1/5） |

## 重現與原始資料

- [逐次延遲及轉錄](paired_runs.csv)
- [統計摘要及模型路徑](summary.json)
- [音檔清單、時長及 SHA-256](audio_manifest.json)
- [本次執行紀錄](run.log)

沿用 2026-09-25 報告設定：Whisper beam_size=1、best_of=1、language=None、自動語言偵測、VAD 開啟；Projector 路徑最多生成 64 個 token。不同輸出長度、語言偵測與辨識差異均可能影響耗時。這是兩條完整轉錄路徑的比較，不能將差值單獨歸因於 Projector 計算本身。

專案根目錄重現命令（輸出資料夾必須尚無結果）：

```bash
/home/nvidia/miniconda3/envs/LLM/bin/python tools/benchmark_production_speech_frontend.py \
  --audio /home/nvidia/Downloads/Dataset_Maker_0702/Dataset_Maker/dataset/audio/record_wake_EN/0200_remain_battery/*.wav \
  --runs 6 --warmup-runs 1 \
  --out evaluation_results/speech_projector_latency_YYYYMMDD_battery_folder
```
