import os
import time
import wave
from collections import deque

import numpy as np
import pyaudio


class SpeechEndDetector:
    def __init__(self,
                 window_size=8,
                 drop_ratio=0.6,
                 drop_count_threshold=3,
                 min_window_ready=5):
        """
        這個是「說話結束偵測」，不是去雜訊。
        當目前音量比最近平均音量低很多，且連續發生多次，就判斷說話可能結束。
        """
        self.window_size = window_size
        self.drop_ratio = drop_ratio
        self.drop_count_threshold = drop_count_threshold
        self.min_window_ready = min_window_ready

        self.amp_history = deque(maxlen=self.window_size)
        self.drop_counter = 0
        self.triggered = False

    def update(self, amp: float) -> bool:
        """傳入新的振幅資料，回傳是否偵測到說話結束。"""
        self.amp_history.append(amp)

        if len(self.amp_history) < self.min_window_ready:
            return False

        dynamic_avg = np.mean(self.amp_history)

        if amp < dynamic_avg * self.drop_ratio:
            self.drop_counter += 1
        else:
            self.drop_counter = 0

        if self.drop_counter >= self.drop_count_threshold and not self.triggered:
            self.triggered = True
            print(f"[SpeechEndDetector] triggered:{self.triggered}")
            return True

        return False

    def reset(self):
        """重置狀態，可開始下一段偵測。"""
        self.amp_history.clear()
        self.drop_counter = 0
        self.triggered = False


class Auto_Recorder:
    def __init__(self,
                 format=pyaudio.paInt16,
                 channels=1,
                 samplerate=16000,
                 slice_duration=0.01,
                 chunk=1024,
                 min_record_duration=1.0,
                 max_record_duration=5.0):
        self.format = format
        self.samplerate = samplerate
        self.channels = channels
        self.slice_duration = slice_duration
        self.chunk = chunk
        self.frames_per_buffer = chunk
        self.min_record_duration = min_record_duration
        self.max_record_duration = max_record_duration

        # 給簡易 high-pass filter 用，避免低頻電流聲/轟鳴聲太明顯
        self._hp_prev_x = 0.0
        self._hp_prev_y = 0.0

        # 記住上一輪等待時估到的環境底噪，下一次錄音可直接拿來當初始值
        self.last_noise_level = 0.0

        print("[Recorder] 初始化 PyAudio...")
        self.audio = pyaudio.PyAudio()

    @staticmethod
    def _to_int16_bytes(audio_float: np.ndarray) -> bytes:
        """float audio 轉回 int16 bytes。"""
        audio_float = np.clip(audio_float, -32768, 32767)
        return audio_float.astype(np.int16).tobytes()

    @staticmethod
    def calc_amplitude(data: bytes) -> float:
        """計算一個 chunk 的平均振幅。"""
        audio_data = np.frombuffer(data, dtype=np.int16)
        if len(audio_data) == 0:
            return 0.0
        return float(np.mean(np.abs(audio_data)))

    def estimate_noise_level(self, stream, duration=0.0):
        """
        錄音正式開始前，估算環境底噪。

        duration <= 0 時不會先讀取麥克風，
        這樣喊完喚醒詞後可以馬上接著說指令，不會被 0.3 秒底噪取樣吃掉開頭。
        """
        if duration <= 0:
            print("[Recorder] 不在 record_v1 內預先取樣，使用喚醒後校正值並等待時動態更新門檻")
            return 0.0, np.array([], dtype=np.int16)

        noise_frames = []
        amp_list = []
        read_count = max(1, int(duration * self.samplerate / self.chunk))

        print(f"[Recorder] 估算環境底噪 {duration:.2f} 秒...")

        for _ in range(read_count):
            data = stream.read(self.chunk, exception_on_overflow=False)
            noise_frames.append(data)
            amp_list.append(self.calc_amplitude(data))

        noise_audio = np.frombuffer(b"".join(noise_frames), dtype=np.int16)

        if len(noise_audio) == 0 or len(amp_list) == 0:
            return 0.0, np.array([], dtype=np.int16)

        # robust noise estimate：
        # 不用整段 mean，避免喚醒後瞬間突波或環境大聲把底噪拉太高。
        amps = np.array(amp_list, dtype=np.float32)
        median_amp = float(np.median(amps))
        p40_amp = float(np.percentile(amps, 40))
        noise_level = min(median_amp, p40_amp)

        print(f"[Recorder] noise_level={noise_level:.2f}, chunk_amps={[round(float(a), 2) for a in amp_list]}")

        return noise_level, noise_audio

    def calibrate_noise_level(self,
                              duration=0.3,
                              min_noise_level=30.0,
                              max_noise_level=800.0) -> float:
        """
        只做環境底噪校正，不錄音、不寫檔。

        使用時機：
            偵測到喚醒詞後，先校正 0.3 秒環境底噪，
            再播放成功喚醒提示音。
            等提示音播完後，record_v1() 會直接使用這個 last_noise_level。

        回傳：
            校正後的 noise_level。
        """
        stream = None

        try:
            stream = self.audio.open(
                format=self.format,
                channels=self.channels,
                rate=self.samplerate,
                input=True,
                frames_per_buffer=self.frames_per_buffer
            )

            # 極短緩衝，避免剛開 stream 時音訊系統不穩
            time.sleep(0.02)

            noise_level, _ = self.estimate_noise_level(stream, duration=duration)

            if noise_level > 0:
                self.last_noise_level = self._clip_value(
                    noise_level,
                    min_noise_level,
                    max_noise_level
                )
            else:
                self.last_noise_level = self._clip_value(
                    self.last_noise_level,
                    min_noise_level,
                    max_noise_level
                )

            print(f"[Recorder] 喚醒後底噪校正完成，last_noise_level={self.last_noise_level:.2f}")
            return self.last_noise_level

        except Exception as e:
            print(f"[Recorder] 底噪校正失敗，沿用 last_noise_level={self.last_noise_level:.2f}: {e}")
            return self.last_noise_level

        finally:
            if stream is not None:
                try:
                    if stream.is_active():
                        stream.stop_stream()
                    stream.close()
                except Exception as e:
                    print(f"[Recorder] 關閉底噪校正 stream 發生錯誤: {e}")


    def set_noise_level(self,
                        noise_level: float,
                        min_noise_level=30.0,
                        max_noise_level=800.0) -> float:
        """
        直接設定下一次 record_v1() 要使用的初始底噪。

        使用時機：
            主程式在喚醒詞觸發前，已經從喚醒詞監聽 stream
            收集到 1 秒環境音時，可以先算好底噪，再呼叫此方法。

        record_v1() 會優先使用 self.last_noise_level，
        所以這裡只需要更新 last_noise_level。
        """
        try:
            noise_level = float(noise_level)
        except Exception:
            noise_level = 0.0

        if noise_level <= 0:
            # 不接受無效值，避免把底噪洗成 0。
            self.last_noise_level = self._clip_value(
                self.last_noise_level,
                min_noise_level,
                max_noise_level
            )
        else:
            self.last_noise_level = self._clip_value(
                noise_level,
                min_noise_level,
                max_noise_level
            )

        print(f"[Recorder] 已設定喚醒前底噪 last_noise_level={self.last_noise_level:.2f}")
        return self.last_noise_level

    def set_noise_level_from_chunks(self,
                                    chunks,
                                    discard_last_chunks: int = 0,
                                    min_noise_level=30.0,
                                    max_noise_level=800.0) -> float:
        """
        用喚醒詞觸發前保留下來的 audio chunks 估算底噪，並寫入 last_noise_level。

        chunks:
            list[np.ndarray] 或 list[bytes]，每個 chunk 是 16-bit PCM。
        discard_last_chunks:
            排除最後幾個 chunk，避免 openwakeword 觸發前的喚醒詞尾巴被算進底噪。
        """
        if not chunks:
            print("[Recorder] 喚醒前底噪 chunks 為空，沿用原本 last_noise_level")
            return self.set_noise_level(
                self.last_noise_level,
                min_noise_level=min_noise_level,
                max_noise_level=max_noise_level
            )

        usable_chunks = list(chunks)
        if discard_last_chunks > 0 and len(usable_chunks) > discard_last_chunks:
            usable_chunks = usable_chunks[:-discard_last_chunks]

        if not usable_chunks:
            usable_chunks = list(chunks)

        amp_list = []
        for chunk_data in usable_chunks:
            try:
                if isinstance(chunk_data, np.ndarray):
                    data_bytes = chunk_data.astype(np.int16, copy=False).tobytes()
                else:
                    data_bytes = bytes(chunk_data)
                amp = self.calc_amplitude(data_bytes)
                if amp > 0:
                    amp_list.append(amp)
            except Exception as e:
                print(f"[Recorder] 喚醒前 chunk 底噪計算失敗，略過一段: {e}")

        if not amp_list:
            print("[Recorder] 喚醒前 chunks 沒有有效振幅，沿用原本 last_noise_level")
            return self.set_noise_level(
                self.last_noise_level,
                min_noise_level=min_noise_level,
                max_noise_level=max_noise_level
            )

        amps = np.array(amp_list, dtype=np.float32)

        # 跟 estimate_noise_level() 使用同樣邏輯：
        # 使用 median 與 p40 中較小者，避免突波或喚醒詞殘留把底噪拉太高。
        median_amp = float(np.median(amps))
        p40_amp = float(np.percentile(amps, 40))
        noise_level = min(median_amp, p40_amp)

        print(
            f"[Recorder] 喚醒前底噪估計 noise_level={noise_level:.2f}, "
            f"chunk_count={len(amp_list)}, "
            f"discard_last_chunks={discard_last_chunks}"
        )

        return self.set_noise_level(
            noise_level,
            min_noise_level=min_noise_level,
            max_noise_level=max_noise_level
        )


    def highpass_filter_chunk(self, data: bytes, coefficient=0.995) -> bytes:
        """
        簡易 high-pass filter。
        用途：降低低頻轟鳴聲、電流聲、麥克風 DC offset。
        """
        x = np.frombuffer(data, dtype=np.int16).astype(np.float32)
        if len(x) == 0:
            return data

        y = np.empty_like(x)

        prev_x = self._hp_prev_x
        prev_y = self._hp_prev_y

        for i in range(len(x)):
            y[i] = x[i] - prev_x + coefficient * prev_y
            prev_x = x[i]
            prev_y = y[i]

        self._hp_prev_x = float(prev_x)
        self._hp_prev_y = float(prev_y)

        return self._to_int16_bytes(y)

    def noise_gate_chunk(self,
                         data: bytes,
                         gate_threshold: float,
                         reduce_ratio=0.15) -> bytes:
        """
        簡易 noise gate。
        如果這個 chunk 的音量低於底噪門檻，就把它壓小。
        用途：讓「沒講話時」的沙沙聲變小。
        """
        audio_data = np.frombuffer(data, dtype=np.int16).astype(np.float32)
        if len(audio_data) == 0:
            return data

        amplitude = float(np.mean(np.abs(audio_data)))

        if amplitude < gate_threshold:
            audio_data *= reduce_ratio

        return self._to_int16_bytes(audio_data)

    def fallback_denoise(self,
                         audio_int16: np.ndarray,
                         gate_threshold: float,
                         reduce_ratio=0.12) -> np.ndarray:
        """
        不依賴額外套件的簡易後處理降噪。
        這不是 AI 降噪，但能降低段落中低音量底噪。
        """
        if len(audio_int16) == 0:
            return audio_int16

        audio = audio_int16.astype(np.float32)
        frame_size = self.chunk
        gate_threshold = max(30.0, float(gate_threshold))

        output = np.copy(audio)

        for start in range(0, len(audio), frame_size):
            end = start + frame_size
            frame = output[start:end]

            if len(frame) == 0:
                continue

            amp = float(np.mean(np.abs(frame)))

            # 低於門檻，代表比較像背景聲，把它壓小
            if amp < gate_threshold:
                output[start:end] = frame * reduce_ratio

        output = np.clip(output, -32768, 32767)
        return output.astype(np.int16)

    def post_denoise(self,
                     audio_int16: np.ndarray,
                     gate_threshold: float) -> np.ndarray:
        """
        錄完後做內建簡易後處理降噪。
        這版不使用 noisereduce。
        """
        if len(audio_int16) == 0:
            return audio_int16

        print("[Recorder] 使用內建簡易降噪...")
        return self.fallback_denoise(
            audio_int16,
            gate_threshold=gate_threshold
        )

    @staticmethod
    def _clip_value(value: float, min_value: float, max_value: float) -> float:
        return max(min_value, min(float(value), max_value))

    def record_v1(self,
                  filename="audio/temp.wav",
                  initial_threshold=100,
                  alpha=0.01,
                  min_mean_amp=30,
                  min_max_amp=200,
                  voice_threshold=80,
                  silence_timeout=0.55,
                  denoise=True,
                  use_noisereduce=False,
                  noise_sample_duration=0.0,
                  noise_threshold_multiplier=2.8,
                  noise_gate_reduce_ratio=0.15,
                  enable_highpass=True,
                  adaptive_noise=True,
                  noise_update_alpha=0.12,
                  min_noise_level=30.0,
                  max_noise_level=800.0,
                  start_voice_chunks=2,
                  threshold_log_interval=0.5,
                  min_dynamic_voice_threshold=600.0,
                  ignore_zero_amp_threshold=5.0,
                  end_relative_threshold=0.15,
                  end_peak_cap=8000.0,
                  save_compare_audio=True,
                  compare_audio_dir=None):
        """
        自動錄音，偵測語音結束後存成 wav。

        保留原本功能：
            1. 喚醒後還沒收到聲音時，一直等待
            2. 第一次收到聲音後才正式開始錄音與計時
            3. 說完後 silence_timeout 秒自動停止
            4. max_record_duration 從開始說話後才開始算
            5. 空音訊防呆

        新版降噪 / 動態門檻：
            1. 預設不先等待 0.3 秒取樣
            2. 在「等待使用者說話」期間，邊聽邊用 EMA 動態更新 noise_level
            3. dynamic_voice_threshold = max(voice_threshold, noise_level * noise_threshold_multiplier)
            4. 錄音中 noise gate 降低靜音段雜訊
            5. 錄完後再做內建簡易後處理降噪

        可調參數：
            voice_threshold              基本最低人聲門檻
            initial_threshold            沒有歷史底噪時的初始底噪估計
            noise_threshold_multiplier   底噪乘上幾倍才當成人聲
            noise_update_alpha           等待說話時，底噪更新速度
            noise_gate_reduce_ratio      低音量背景聲壓到原本的幾倍

        除錯輸出：
            save_compare_audio=True 時，會額外輸出兩個音檔：
            1. <原檔名>_raw.wav：完全未經 high-pass / noise gate / post_denoise 的原始錄音
            2. <原檔名>_denoised.wav：降噪後音檔，內容與 filename 相同
        """
        stream = None
        frames = []          # 給 Whisper 使用的音訊：可能已套用 high-pass / noise gate / post_denoise
        raw_frames = []      # 真正原始音訊：完全不做任何降噪，方便 A/B 比較
        _ = use_noisereduce  # 保留參數，避免舊程式呼叫時不相容
        _ = alpha            # 保留參數，避免舊程式呼叫時不相容

        try:
            folder = os.path.dirname(filename)
            if folder:
                os.makedirs(folder, exist_ok=True)

            # 比較用音檔路徑：例如 audio/temp.wav -> audio/temp_raw.wav、audio/temp_denoised.wav
            raw_debug_filename = None
            denoised_debug_filename = None
            if save_compare_audio:
                base_folder = folder if folder else "."
                output_folder = compare_audio_dir if compare_audio_dir else base_folder
                os.makedirs(output_folder, exist_ok=True)

                base_name = os.path.splitext(os.path.basename(filename))[0]
                raw_debug_filename = os.path.join(output_folder, f"{base_name}_raw.wav")
                denoised_debug_filename = os.path.join(output_folder, f"{base_name}_denoised.wav")

            stream = self.audio.open(
                format=self.format,
                channels=self.channels,
                rate=self.samplerate,
                input=True,
                frames_per_buffer=self.frames_per_buffer
            )

            # 不再 sleep 0.3 秒。只保留極短緩衝，避免剛開 stream 時音訊系統不穩。
            time.sleep(0.02)

            # 每次錄音前，重置 high-pass 狀態
            self._hp_prev_x = 0.0
            self._hp_prev_y = 0.0

            # 若使用者指定 noise_sample_duration > 0，仍可手動恢復舊版「先取樣」功能。
            sampled_noise_level, _ = self.estimate_noise_level(
                stream,
                duration=noise_sample_duration
            )

            # 初始底噪：
            # 1. 有預先取樣就用預先取樣
            # 2. 沒預先取樣就用上一輪記住的底噪
            # 3. 都沒有就用 initial_threshold
            if sampled_noise_level > 0:
                noise_level = sampled_noise_level
            elif self.last_noise_level > 0:
                noise_level = self.last_noise_level
            else:
                noise_level = float(initial_threshold)

            noise_level = self._clip_value(noise_level, min_noise_level, max_noise_level)

            dynamic_voice_threshold = max(
                float(voice_threshold),
                float(min_dynamic_voice_threshold),
                noise_level * float(noise_threshold_multiplier)
            )

            gate_threshold = max(
                30.0,
                float(voice_threshold) * 0.8,
                noise_level * 1.3
            )

            # 這輪錄音的底噪最低保護線。
            # 避免 PyAudio 回傳 0 音量時，把門檻一路拉到 84。
            session_noise_floor = max(min_noise_level, noise_level * 0.65)

            print(f"[Recorder] initial_noise_level={noise_level:.2f}")
            print(f"[Recorder] dynamic_voice_threshold={dynamic_voice_threshold:.2f}")
            print(f"[Recorder] gate_threshold={gate_threshold:.2f}")
            print("[Recorder] 等待有效聲音中，可直接說指令...")

            has_voice = False
            speech_start_time = None
            last_voice_time = None
            speech_peak_amp = 0.0
            voice_counter = 0
            last_threshold_log_time = time.time()

            # 保留一小段前導音，避免第一個字被切掉
            pre_voice_frames = deque(
                maxlen=max(1, int(0.3 * self.samplerate / self.chunk))
            )
            pre_voice_raw_frames = deque(
                maxlen=max(1, int(0.3 * self.samplerate / self.chunk))
            )

            while True:
                raw_data = stream.read(self.chunk, exception_on_overflow=False)

                # 先用 raw_data 判斷是否有人聲，避免降噪後影響偵測
                amplitude = self.calc_amplitude(raw_data)
                now = time.time()

                # 還沒開始說話前，持續動態更新底噪與門檻。
                # 只有當目前音量不像人聲時才更新，避免把真正人聲算進底噪。
                if adaptive_noise and not has_voice:
                    # 只在音量明顯接近背景時才更新底噪。
                    # 避免把提示音殘留、車內突波、使用者開頭音節誤算成背景噪音。
                    noise_update_limit = min(
                        dynamic_voice_threshold * 0.55,
                        noise_level * 1.3 + 80.0
                    )

                    if amplitude <= ignore_zero_amp_threshold:
                        # 剛重開麥克風時，PyAudio 有時會吐出連續 0。
                        # 這不是環境底噪，不能拿來更新門檻。
                        pass
                    elif amplitude < noise_update_limit:
                        noise_level = (
                            (1.0 - noise_update_alpha) * noise_level
                            + noise_update_alpha * amplitude
                        )

                        # 不讓等待期間的極低值把底噪拉垮
                        noise_level = max(session_noise_floor, noise_level)
                        noise_level = self._clip_value(noise_level, min_noise_level, max_noise_level)

                        dynamic_voice_threshold = max(
                            float(voice_threshold),
                            float(min_dynamic_voice_threshold),
                            noise_level * float(noise_threshold_multiplier)
                        )

                        gate_threshold = max(
                            30.0,
                            float(voice_threshold) * 0.8,
                            noise_level * 1.3
                        )

                    if now - last_threshold_log_time >= threshold_log_interval:
                        print(
                            f"[Recorder] adaptive noise_level={noise_level:.2f}, "
                            f"dynamic_voice_threshold={dynamic_voice_threshold:.2f}, "
                            f"amp={amplitude:.2f}"
                        )
                        last_threshold_log_time = now

                # 錄音內容才做簡易處理
                data = raw_data

                if denoise and enable_highpass:
                    data = self.highpass_filter_chunk(data)

                if denoise:
                    data = self.noise_gate_chunk(
                        data,
                        gate_threshold=gate_threshold,
                        reduce_ratio=noise_gate_reduce_ratio
                    )

                if not has_voice:
                    # 尚未開始說話前，只保留一小段前導音
                    pre_voice_frames.append(data)
                    pre_voice_raw_frames.append(raw_data)

                    if amplitude >= dynamic_voice_threshold:
                        voice_counter += 1
                    else:
                        voice_counter = 0

                    if voice_counter >= max(1, int(start_voice_chunks)):
                        has_voice = True
                        speech_start_time = now
                        last_voice_time = now
                        speech_peak_amp = amplitude
                        frames.extend(list(pre_voice_frames))
                        raw_frames.extend(list(pre_voice_raw_frames))
                        print(
                            f"[Recorder] 偵測到開始說話，"
                            f"amplitude={amplitude:.2f}, threshold={dynamic_voice_threshold:.2f}"
                        )

                    # 還沒收到聲音就繼續等，不套用 silence_timeout
                    continue

                # 已經開始說話後，才正式把音訊加入輸出 frames
                frames.append(data)
                raw_frames.append(raw_data)

                # 已開始說話後，改用「相對音量下降」判斷是否還在說話。
                # 原本只用 dynamic_voice_threshold，當背景/回音很大時會一直更新 last_voice_time，
                # 造成錄到 max_record_duration，Whisper 後面就會補出「車窗車窗...」。
                speech_peak_amp = max(speech_peak_amp, amplitude)
                peak_for_end = min(float(speech_peak_amp), float(end_peak_cap))
                continue_voice_threshold = max(
                    float(dynamic_voice_threshold),
                    float(min_dynamic_voice_threshold),
                    peak_for_end * float(end_relative_threshold)
                )

                if amplitude >= continue_voice_threshold:
                    last_voice_time = now

                speech_elapsed = now - speech_start_time if speech_start_time is not None else 0
                silence_duration = now - last_voice_time if last_voice_time is not None else 0

                # 已開始說話後，連續 silence_timeout 秒沒聲音就停止
                if speech_elapsed >= self.min_record_duration and silence_duration >= silence_timeout:
                    print(f"[Recorder] 已靜音 {silence_timeout} 秒，自動停止錄音，end_threshold={continue_voice_threshold:.2f}")
                    break

                # 最長錄音時間保護：從開始說話後才開始算
                if speech_elapsed >= self.max_record_duration:
                    print("[Recorder] 達到最長錄音時間，自動結束")
                    break

            # 記住這輪估到的底噪，下次喚醒後不用從 0 開始
            self.last_noise_level = noise_level

            if not frames:
                print("[Recorder] 沒有錄到任何音訊")
                return False

            audio_all = np.frombuffer(b"".join(frames), dtype=np.int16)
            audio_raw = np.frombuffer(b"".join(raw_frames), dtype=np.int16)

            if len(audio_all) == 0:
                print("[Recorder] 錄音資料為空")
                return False

            if len(audio_raw) == 0:
                print("[Recorder] 原始錄音資料為空")
                return False

            raw_mean_amp = float(np.mean(np.abs(audio_raw)))
            raw_max_amp = int(np.max(np.abs(audio_raw)))
            print(f"[Recorder] raw mean_amp={raw_mean_amp:.2f}, max_amp={raw_max_amp}")

            mean_amp = float(np.mean(np.abs(audio_all)))
            max_amp = int(np.max(np.abs(audio_all)))
            print(f"[Recorder] before denoise mean_amp={mean_amp:.2f}, max_amp={max_amp}")

            if mean_amp < min_mean_amp and max_amp < min_max_amp:
                print("[Recorder] 音量太小，判定為空音訊，不寫入檔案")
                return False

            # 錄完後再做一次後處理降噪
            if denoise:
                audio_all = self.post_denoise(
                    audio_all,
                    gate_threshold=gate_threshold
                )

                mean_amp_after = float(np.mean(np.abs(audio_all)))
                max_amp_after = int(np.max(np.abs(audio_all)))
                print(f"[Recorder] after denoise mean_amp={mean_amp_after:.2f}, max_amp={max_amp_after}")

            sample_width = self.audio.get_sample_size(self.format)

            # 先額外存比較用音檔：
            # raw = 完全沒有降噪；denoised = 降噪後，內容與 filename 相同。
            if save_compare_audio:
                with wave.open(raw_debug_filename, "wb") as wf_raw:
                    wf_raw.setnchannels(self.channels)
                    wf_raw.setsampwidth(sample_width)
                    wf_raw.setframerate(self.samplerate)
                    wf_raw.writeframes(audio_raw.tobytes())
                print(f"[Recorder] 已寫入未降噪音檔: {raw_debug_filename}")

                with wave.open(denoised_debug_filename, "wb") as wf_denoised:
                    wf_denoised.setnchannels(self.channels)
                    wf_denoised.setsampwidth(sample_width)
                    wf_denoised.setframerate(self.samplerate)
                    wf_denoised.writeframes(audio_all.tobytes())
                print(f"[Recorder] 已寫入降噪後音檔: {denoised_debug_filename}")

            with wave.open(filename, "wb") as wf:
                wf.setnchannels(self.channels)
                wf.setsampwidth(sample_width)
                wf.setframerate(self.samplerate)
                wf.writeframes(audio_all.tobytes())

            print(f"[Recorder] 已寫入檔案: {filename}")
            return True

        except Exception as e:
            print(f"[Recorder] 錄音發生錯誤: {e}")
            return False

        finally:
            if stream is not None:
                try:
                    if stream.is_active():
                        stream.stop_stream()
                    stream.close()
                except Exception as e:
                    print(f"[Recorder] 關閉 stream 發生錯誤: {e}")

    def close(self):
        """主程式結束前可手動呼叫，釋放 PyAudio。"""
        if hasattr(self, "audio") and self.audio is not None:
            try:
                self.audio.terminate()
            except Exception as e:
                print(f"[Recorder] 關閉 PyAudio 發生錯誤: {e}")
            finally:
                self.audio = None

    def __del__(self):
        self.close()


if __name__ == "__main__":
    recorder = Auto_Recorder()

    ok = recorder.record_v1(
        filename="audio/temp.wav",

        # 原本主要功能
        voice_threshold=80,
        silence_timeout=0.5,

        # 不等待 0.3 秒，改成等待時動態調整門檻
        denoise=True,
        noise_sample_duration=0.0,

        # 動態門檻調整
        initial_threshold=100,
        adaptive_noise=True,
        noise_threshold_multiplier=2.8,
        noise_update_alpha=0.12,
        min_dynamic_voice_threshold=600.0,
        end_relative_threshold=0.42,

        # 內建簡易降噪
        noise_gate_reduce_ratio=0.15,
        enable_highpass=True
    )

    print("錄音成功" if ok else "錄音失敗")
    recorder.close()
