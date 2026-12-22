import os

# Jetson 桌面與 Conda ALSA 預設。使用 setdefault，不覆蓋外部明確設定。
os.environ.setdefault("DISPLAY", ":1")
os.environ.setdefault("ALSA_CONFIG_PATH", "/usr/share/alsa/alsa.conf")
os.environ.setdefault("ALSA_PLUGIN_DIR", "/usr/lib/aarch64-linux-gnu/alsa-lib")
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "True")

import time
import json
import pyaudio
import numpy as np
import threading
import platform
import wave
import re
import select
import socket
import struct
import queue
import requests
from contextlib import contextmanager
from typing import Union, Callable, Any
from Recording import Auto_Recorder
from faster_whisper import WhisperModel
from openwakeword.model import Model
from Dashboard_GUI_v2 import Dashboard
from Volume_control import VolumeControl
from llm_intent_classifier import LLMIntentClassifier
from skill_router import SkillRouter, RouteResult
from fixed_skill_reply import apply_reply_policy
from cached_dual_language_tts import DualLanguageTTS
from unified_skill_executor_headless_v3 import UnifiedSkillExecutor
from repair_grounding import select_grounded_repair_answer
from repair_answer import generate_section_answers, spoken_repair_reply, manual_source_reply, general_knowledge_answer
from repair_speech import RepairSpeech
from repair_generation import generate_structured_repair
from speech_frontend import SpeechFrontend, resolve_asr_backend

# 本版不載入 Sound_Play / MVector。所有提示都由 PrimeTTS / Piper 產生 WAV。


# SocketCAN 的 classic CAN frame 格式。此接收器只讀取，不會送出封包。
CAN_FRAME = struct.Struct("=IB3x8s")
CAN_EFF_FLAG = 0x80000000
CAN_SFF_MASK = 0x000007FF
CAN_EFF_MASK = 0x1FFFFFFF
TTS_LOCK = threading.Lock()
REPAIR_SPEECH = RepairSpeech()


class PriorityLLMLock:
    """Non-preemptive LLM lock where waiting CAN faults run before voice work."""

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._active = False
        self._high_waiters = 0

    @contextmanager
    def acquire(self, *, high_priority: bool):
        with self._condition:
            if high_priority:
                self._high_waiters += 1
            try:
                while self._active or (not high_priority and self._high_waiters > 0):
                    self._condition.wait()
                self._active = True
            finally:
                if high_priority:
                    self._high_waiters -= 1
        try:
            yield
        finally:
            with self._condition:
                self._active = False
                self._condition.notify_all()

    def voice(self):
        return self.acquire(high_priority=False)

    def can_fault(self):
        return self.acquire(high_priority=True)


LLM_LOCK = PriorityLLMLock()


def retrieve_vehicle_fault_messages(
    question: str,
    *,
    original_question: str | None = None,
    grouped_sections: bool = False,
    e5_only: bool = False,
    prefer_indexed_section: bool = False,
) -> tuple[list[dict[str, str]], list[dict[str, Any]], dict[str, Any]]:
    """Retrieve repair-manual context without loading another Qwen instance."""
    api_url = os.getenv(
        "YUNTECH_FAULT_RAG_URL",
        "http://127.0.0.1:8010/api/retrieve",
    )
    response = requests.post(
        api_url,
        json={
            "question": question,
            "original_question": original_question,
            "grouped_sections": grouped_sections,
            "e5_only": e5_only,
            "prefer_indexed_section": prefer_indexed_section,
        },
        timeout=float(os.getenv("YUNTECH_FAULT_RAG_TIMEOUT", "60")),
    )
    response.raise_for_status()
    payload = response.json()
    if not payload.get("found"):
        raise LookupError(f"repair manual context not found: {payload.get('reason')}")
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ValueError("repair manual API returned no messages")
    grounding = {
        "mode": payload.get("mode"),
        "section_title": payload.get("section_title"),
        "normalized_fault": payload.get("normalized_fault"),
        "context_lines": list(payload.get("context_lines") or []),
        "required_citations": list(payload.get("required_citations") or []),
        "fallback_answer": payload.get("fallback_answer"),
        "direct_answer": payload.get("direct_answer"),
        "sections": list(payload.get("sections") or []),
        "content_status": payload.get("content_status") or "ok",
    }
    return messages, list(payload.get("sources") or []), grounding


def warmup_repair_retrieval() -> None:
    """Prepare document lookup; full mode also preloads semantic models."""
    mode = os.getenv("YUNTECH_RAG_PREWARM", "1").strip().lower()
    if mode in {"0", "false", "no"}:
        return
    api_url = os.getenv("YUNTECH_FAULT_RAG_URL", "http://127.0.0.1:8010/api/retrieve")
    started = time.perf_counter()
    try:
        response = requests.post(
            api_url.rsplit("/", 1)[0] + "/warmup", json={},
            params={"semantic": "true" if mode == "full" else "false"},
            timeout=float(os.getenv("YUNTECH_FAULT_RAG_TIMEOUT", "90")),
        )
        response.raise_for_status()
        if not response.json().get("ok"):
            raise RuntimeError("檢索模型預熱未完成")
        print(f"[MAIN] 維修檢索預熱完成，耗時 {time.perf_counter() - started:.3f} 秒", flush=True)
    except Exception as exc:
        print(f"[MAIN] 維修檢索預熱失敗，查詢時會再載入：{type(exc).__name__}: {exc}", flush=True)


class VehicleFaultMonitor:
    """CAN 異常去抖及遲滯控制；恢復正常後才允許再次觸發。"""

    def __init__(self, on_fault: Callable[[dict[str, Any]], None]) -> None:
        self.on_fault = on_fault
        self.duration = float(os.getenv("YUNTECH_FAULT_DURATION", "3.0"))
        self.latest: dict[str, Any] = {}
        self.door_speed_trip = float(os.getenv("YUNTECH_DOOR_OPEN_SPEED", "10"))
        self.door_speed_clear = float(os.getenv("YUNTECH_DOOR_OPEN_CLEAR_SPEED", "1"))
        self.door_duration = float(os.getenv("YUNTECH_DOOR_OPEN_DURATION", "1.0"))
        self.rules = {
            "battery_temp_high": {"field": "battery_temp", "trip": float(os.getenv("YUNTECH_BATTERY_TEMP_HIGH", "60")), "clear": float(os.getenv("YUNTECH_BATTERY_TEMP_CLEAR", "55")), "op": "high", "title": "電池溫度過高", "unit": "°C", "use_rag": True},
            "battery_power_low": {"field": "battery_power", "trip": float(os.getenv("YUNTECH_BATTERY_POWER_LOW", "20")), "clear": float(os.getenv("YUNTECH_BATTERY_POWER_CLEAR", "25")), "op": "low", "title": "電池電量過低", "unit": "%", "use_rag": True},
            # 展示車暫定安全速度；取得正式車輛規格後以環境變數覆寫。
            "vehicle_speed_high": {"field": "current_speed", "trip": float(os.getenv("YUNTECH_VEHICLE_SPEED_HIGH", "40")), "clear": float(os.getenv("YUNTECH_VEHICLE_SPEED_CLEAR", "35")), "op": "high", "title": "車速超過暫定安全值", "unit": "km/h", "use_rag": False},
        }
        self.states = {name: {"since": None, "active": False} for name in self.rules}
        self.states["door_open_while_moving"] = {"since": None, "active": False}

    def update(self, decoded: dict[str, Any]) -> None:
        now = time.monotonic()
        self.latest.update(decoded)
        for name, rule in self.rules.items():
            if rule["field"] not in decoded:
                continue
            value = float(decoded[rule["field"]])
            state = self.states[name]
            abnormal = value >= rule["trip"] if rule["op"] == "high" else value <= rule["trip"]
            cleared = value <= rule["clear"] if rule["op"] == "high" else value >= rule["clear"]
            if state["active"]:
                if cleared:
                    state.update(since=None, active=False)
                    print(f"[CAN/FAULT] {rule['title']} 已恢復：{value:.1f}{rule['unit']}", flush=True)
                continue
            if not abnormal:
                state["since"] = None
            elif state["since"] is None:
                state["since"] = now
            elif now - state["since"] >= self.duration:
                state["active"] = True
                self.on_fault({
                    "code": name,
                    "title": rule["title"],
                    "value": value,
                    "unit": rule["unit"],
                    "use_rag": bool(rule.get("use_rag", True)),
                })

        door_labels = {
            "front_left": "左前車門", "front_right": "右前車門",
            "rear_left": "左後車門", "rear_right": "右後車門",
        }
        open_doors = [label for field, label in door_labels.items() if bool(self.latest.get(field, False))]
        speed = float(self.latest.get("current_speed", self.latest.get("display_speed", 0.0)) or 0.0)
        state = self.states["door_open_while_moving"]
        # 車速必須「大於」門檻；等於 10 km/h 時不觸發。
        abnormal = speed > self.door_speed_trip and bool(open_doors)
        cleared = speed <= self.door_speed_clear or not open_doors
        if state["active"]:
            if cleared:
                state.update(since=None, active=False)
                print("[CAN/FAULT] 行駛中車門開啟警告已解除", flush=True)
        elif not abnormal:
            state["since"] = None
        elif state["since"] is None:
            state["since"] = now
        elif now - state["since"] >= self.door_duration:
            state["active"] = True
            self.on_fault({
                "code": "door_open_while_moving",
                "title": "行駛中車門開啟",
                "value": speed,
                "unit": "km/h",
                "details": "、".join(open_doors),
                "use_rag": False,
            })


def decode_vehicle_can_frame(can_id: int, data: bytes) -> dict[str, Any]:
    """解碼儀表板需要的電量、車速及四門狀態。"""
    if can_id == 0x329 and len(data) >= 8:
        return {
            "battery_temp": data[1] / 12.0 * 5.019675,
            "battery_power": data[7] / 12.0 * 5.0235,
        }
    if can_id == 0x360 and len(data) >= 2:
        return {"current_speed": ((data[0] << 4) + (data[1] >> 4)) * 0.125}
    if can_id == 0x51A and len(data) >= 2:
        return {"display_speed": ((data[0] << 4) + (data[1] >> 4)) * 0.125}
    if can_id == 0x420 and len(data) >= 3:
        return {
            "door_open": bool((data[1] & 0x0F) >> 3),
            "front_right": bool(data[1] & 0x10),
            "front_left": bool(data[1] & 0x20),
            "rear_right": bool(data[2] & 0x08),
            "rear_left": bool(data[2] & 0x04),
        }
    return {}


def monitor_vehicle_can(interface: str, dashboard: Dashboard,
                        stop_event: threading.Event,
                        fault_monitor: VehicleFaultMonitor | None = None) -> None:
    """背景監聽 SocketCAN；介面尚未就緒時每兩秒自動重連。"""
    while not stop_event.is_set():
        can_socket = None
        try:
            can_socket = socket.socket(socket.PF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
            can_socket.bind((interface,))
            dashboard.set_can_connected(True)
            print(f"[CAN/RX] 已開始唯讀監聽 {interface}", flush=True)

            while not stop_event.is_set():
                readable, _, _ = select.select([can_socket], [], [], 0.1)
                if not readable:
                    # 即使 CAN 訊號只送一次，也要讓持續時間型異常完成判定。
                    if fault_monitor is not None:
                        fault_monitor.update({})
                    continue
                packet = can_socket.recv(CAN_FRAME.size)
                if len(packet) != CAN_FRAME.size:
                    continue
                raw_can_id, dlc, raw_data = CAN_FRAME.unpack(packet)
                is_extended = bool(raw_can_id & CAN_EFF_FLAG)
                can_id = raw_can_id & (CAN_EFF_MASK if is_extended else CAN_SFF_MASK)
                decoded = decode_vehicle_can_frame(can_id, raw_data[:min(dlc, 8)])
                if decoded:
                    dashboard.update_vehicle_data(decoded)
                    if fault_monitor is not None:
                        fault_monitor.update(decoded)
        except OSError as exc:
            dashboard.set_can_connected(False)
            if not stop_event.is_set():
                print(f"[CAN/RX] 無法監聽 {interface}：{exc}；2 秒後重試", flush=True)
                stop_event.wait(2.0)
        finally:
            if can_socket is not None:
                can_socket.close()

    dashboard.set_can_connected(False)


# ==============================================================================
def is_valid_recording(file_path: str, min_size: int = 1000) -> bool:
    """檢查錄音是否成功產生，避免空檔或壞檔繼續丟給 Whisper。"""
    return os.path.exists(file_path) and os.path.getsize(file_path) >= min_size
# ==============================================================================

# ==============================================================================
def is_first_char_english(text: str) -> bool:
    """
    判斷 Whisper 辨識文字的第一個「非空白字元」是不是英文字母。
    例如："Open the window" -> True，"打開車窗" -> False。
    """
    text = (text or "").strip()
    return bool(text) and text[0].isalpha() and text[0].isascii()
# ==============================================================================

# ==============================================================================
def get_sound_language_by_first_char(text: str, recognized_language: str | None = None) -> str:
    """
    完整 Whisper 優先使用採用結果的語言；其他路徑沿用文字判斷。
    文字含中文時視為中文，避免 DC、OBC、MCU 等縮寫造成誤判。
    """
    if recognized_language in {"zh", "en"}:
        return recognized_language
    value = str(text or "").strip()
    if re.search(r"[\u3400-\u4dbf\u4e00-\u9fff]", value):
        return "zh"
    return "en" if is_first_char_english(value) else "zh"
# ==============================================================================

# ==============================================================================
def clean_transcribed_text(text: str) -> str:
    """
    清理 Whisper 常見幻覺輸出：
    1. 一長串標點：。。。。。
    2. 一長串同字：好好好好好、啊啊啊啊啊
    3. 一長串重複詞：天窗。天窗。天窗...
    4. 限制過長文字，避免 Qwen 被幻覺尾巴干擾

    Qwen 分類與音效語言判斷都用清理後文字。
    """
    text = (text or "").strip()

    # 先處理「詞」重複，例如：打開車窗。天窗。天窗。天窗...
    # 找到 1~6 字的片段連續重複 3 次以上，就把重複尾巴切掉。
    phrase_repeat = re.search(r"(.{1,6}?)(?:[。．.、,，\s]*\1){3,}", text)
    if phrase_repeat:
        text = text[:phrase_repeat.start()].strip()

    # 把連續標點壓成一個，並移除尾端標點
    text = re.sub(r"[。．.]{2,}", "。", text)
    text = re.sub(r"[。．.]+$", "", text)

    # 如果出現同一個字連續 4 次以上，通常是 Whisper 幻覺尾巴。
    char_repeat = re.search(r"([^\s])\1{3,}", text)
    if char_repeat:
        text = text[:char_repeat.start()].strip()

    # 分類時不需要句點
    text = text.replace("。", "").replace("．", "").replace(".", "").strip()

    # 再處理一次無標點的重複詞，例如：打開車窗天窗天窗天窗...
    phrase_repeat_no_punc = re.search(r"(.{2,6}?)\1{3,}", text)
    if phrase_repeat_no_punc:
        text = text[:phrase_repeat_no_punc.start()].strip()

    # 清尾端常見語助幻覺字
    text = re.sub(r"[好啊呀欸嗯恩喔哦]+$", "", text).strip()

    # 車用指令通常很短，過長大多是 Whisper 幻覺。
    if len(text) > 30:
        text = text[:30].strip()

    return text
# ==============================================================================

# ==============================================================================
def short_log_text(text: str, max_len: int = 80) -> str:
    """避免 log 被 Whisper 重複標點塞爆。"""
    text = text or ""
    return text if len(text) <= max_len else text[:max_len] + "..."
# ==============================================================================

# ==============================================================================
def transcribe_fast(model: WhisperModel,
                    audio_path: str,
                    beam_size: int = 1,
                    language=None,
                    task: str = "transcribe",
                    vad_filter: bool = True,
                    condition_on_previous_text: bool = False):
    """
    faster-whisper 的安全辨識包裝。

    修正重點：
    1. language=None 時，Whisper 會自動判斷語言；HMI 的 SpeechFrontend
       會將完整 Whisper 的解碼結果限制為中文或英文。
    2. 某些很短音訊 / VAD 過濾後太短時，可能出現：
       ValueError: max() arg is an empty sequence
    3. 發生時不要讓主程式崩潰，改用 zh / en fallback 再試一次。
    """
    common_kwargs = dict(
        beam_size=1,
        best_of=1,
        temperature=0.0,
        task=task,
        vad_filter=vad_filter,
        condition_on_previous_text=condition_on_previous_text,
        compression_ratio_threshold=2.0,
        no_speech_threshold=0.65,
        log_prob_threshold=-1.0,
    )

    try:
        return model.transcribe(
            audio_path,
            language=language,
            **common_kwargs
        )

    except ValueError as e:
        msg = str(e)
        print(f"[Whisper] transcribe ValueError: {msg}")

        # language=None 自動語言偵測失敗時，改用固定語言再試。
        if "max() arg is an empty sequence" in msg:
            for fallback_lang in ["zh", "en"]:
                try:
                    print(f"[Whisper] 語言偵測失敗，改用 language='{fallback_lang}' 重試")
                    return model.transcribe(
                        audio_path,
                        language=fallback_lang,
                        **common_kwargs
                    )
                except Exception as retry_e:
                    print(f"[Whisper] language='{fallback_lang}' 重試失敗: {retry_e}")

        # 最後保底：關掉 vad_filter 再試一次中文
        try:
            print("[Whisper] 最後保底：language='zh', vad_filter=False")
            common_kwargs["vad_filter"] = False
            return model.transcribe(
                audio_path,
                language="zh",
                **common_kwargs
            )
        except Exception as final_e:
            print(f"[Whisper] 最後保底仍失敗: {final_e}")
            return iter([]), None

    except Exception as e:
        print(f"[Whisper] transcribe 發生未知錯誤: {e}")
        return iter([]), None


# ==============================================================================
def get_wav_duration(file_path: str) -> float:
    """取得 wav 實際秒數"""
    try:
        with wave.open(file_path, "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            return frames / float(rate)
    except Exception as e:
        print(f"讀取音檔長度失敗: {e}")
        return 0.0

# ==============================================================================
def get_usable_noise_chunks(chunks, discard_last_chunks: int = 0):
    """
    回傳實際用來估底噪的 chunks。
    注意：如果 discard_last_chunks 太大導致沒有可用資料，直接回傳空 list，
    不要退回使用完整 chunks，避免把喚醒詞重新算進底噪。
    """
    if not chunks:
        return []

    usable_chunks = list(chunks)
    if discard_last_chunks > 0:
        if len(usable_chunks) <= discard_last_chunks:
            return []
        usable_chunks = usable_chunks[:-discard_last_chunks]

    return usable_chunks
# ==============================================================================

# ==============================================================================
def estimate_noise_level_from_chunks(chunks, discard_last_chunks: int = 0) -> Union[float, None]:
    """
    用喚醒詞觸發前已經讀到的麥克風資料估計底噪 RMS。

    chunks: list[np.ndarray]，每個 chunk 是 int16 PCM。
    discard_last_chunks: 排除最後幾個 chunk，避免把喚醒詞尾巴算進底噪。
    """
    usable_chunks = get_usable_noise_chunks(chunks, discard_last_chunks)

    if not usable_chunks:
        print(
            f"[MAIN] 喚醒前底噪可用 chunks 不足，"
            f"buffer_chunks={len(chunks) if chunks else 0}, "
            f"discard_last_chunks={discard_last_chunks}"
        )
        return None

    try:
        samples = np.concatenate(usable_chunks).astype(np.float32)
        if samples.size == 0:
            return None
        return float(np.sqrt(np.mean(samples * samples)))
    except Exception as e:
        print(f"[MAIN] 喚醒前底噪估計失敗: {e}")
        return None
# ==============================================================================

# ==============================================================================
def apply_noise_level_to_recorder(recorder: Auto_Recorder, noise_level: float) -> bool:
    """
    把喚醒前估計到的底噪寫回 Auto_Recorder。
    這裡同時寫入幾個常見欄位名稱，避免 Recording.py 裡變數名稱不同。
    如果你的 Recording.py 有 set_noise_level()，會優先呼叫它。
    """
    applied = False

    if hasattr(recorder, "set_noise_level"):
        try:
            recorder.set_noise_level(noise_level)
            applied = True
            print("[MAIN] 已透過 Recorder.set_noise_level() 設定底噪")
        except Exception as e:
            print(f"[MAIN] Recorder.set_noise_level() 失敗: {e}")

    # 保險：常見名稱都寫一次。若 Recording.py 使用 self.noise_level，這行會生效。
    for attr_name in [
        "noise_level",
        "adaptive_noise_level",
        "calibrated_noise_level",
        "last_noise_level",
        "ambient_noise_level",
    ]:
        try:
            setattr(recorder, attr_name, noise_level)
            applied = True
        except Exception:
            pass

    return applied
# ==============================================================================

# ==============================================================================
def save_noise_chunks_to_wav(chunks, file_path: str, samplerate: int = 16000, channels: int = 1, discard_last_chunks: int = 0):
    """
    除錯用：把「實際用來估底噪」的 chunks 存成 wav。
    這裡會套用 discard_last_chunks，所以存出來的音檔不應該包含喚醒詞尾巴。
    """
    usable_chunks = get_usable_noise_chunks(chunks, discard_last_chunks)

    if not usable_chunks:
        print(
            f"[MAIN] 沒有可儲存的喚醒前底噪音檔，"
            f"buffer_chunks={len(chunks) if chunks else 0}, "
            f"discard_last_chunks={discard_last_chunks}"
        )
        return

    try:
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        samples = np.concatenate(usable_chunks).astype(np.int16)
        with wave.open(file_path, "wb") as wf:
            wf.setnchannels(channels)
            wf.setsampwidth(2)  # int16 = 2 bytes
            wf.setframerate(samplerate)
            wf.writeframes(samples.tobytes())
        print(
            f"[MAIN] 已儲存實際用來估底噪的音檔: {file_path}, "
            f"used_chunks={len(usable_chunks)}, "
            f"discard_last_chunks={discard_last_chunks}"
        )
    except Exception as e:
        print(f"[MAIN] 儲存喚醒前底噪音檔失敗: {e}")
# ==============================================================================


# ==============================================================================
def convert_chinese_to_digit(text):
    """
    將語音辨識到的中文/英文/阿拉伯數字轉成 int。

    支援範例：
    '一' -> 1
    '兩' -> 2
    '十' -> 10
    '十一' -> 11
    '二十' -> 20
    '二十三' -> 23
    '第一個使用者' -> 1
    '使用者10' -> 10
    'driver five' -> 5
    """
    if text is None:
        return None

    text = str(text).strip()
    if not text:
        return None

    # 先處理阿拉伯數字，例如："10"、"使用者 10"
    match = re.search(r"\d+", text)
    if match:
        return int(match.group())

    lower_text = text.lower().replace(" ", "")

    # 簡單支援英文數字，避免 Whisper 把「five」辨成英文
    english_numbers = {
        "zero": 0,
        "one": 1,
        "two": 2,
        "three": 3,
        "four": 4,
        "five": 5,
        "six": 6,
        "seven": 7,
        "eight": 8,
        "nine": 9,
        "ten": 10,
        "eleven": 11,
        "twelve": 12,
        "thirteen": 13,
        "fourteen": 14,
        "fifteen": 15,
        "sixteen": 16,
        "seventeen": 17,
        "eighteen": 18,
        "nineteen": 19,
        "twenty": 20,
    }
    for word, value in english_numbers.items():
        if word in lower_text:
            return value

    chinese_digits = {
        "零": 0,
        "〇": 0,
        "洞": 0,
        "一": 1,
        "壹": 1,
        "么": 1,
        "二": 2,
        "貳": 2,
        "兩": 2,
        "俩": 2,
        "三": 3,
        "參": 3,
        "四": 4,
        "肆": 4,
        "五": 5,
        "伍": 5,
        "六": 6,
        "陸": 6,
        "七": 7,
        "柒": 7,
        "八": 8,
        "捌": 8,
        "九": 9,
        "玖": 9,
    }
    chinese_units = {
        "十": 10,
        "拾": 10,
        "百": 100,
        "佰": 100,
        "千": 1000,
        "仟": 1000,
        "萬": 10000,
        "万": 10000,
    }

    # 只保留中文數字與單位，排除「第、個、號、使用者」等雜字
    valid_chars = set(chinese_digits.keys()) | set(chinese_units.keys())
    number_text = "".join(ch for ch in text if ch in valid_chars)
    if not number_text:
        return None

    # 中文數字通用轉換，可處理 十、十一、二十、二十三、一百零二 等
    total = 0
    section = 0
    number = 0

    for ch in number_text:
        if ch in chinese_digits:
            number = chinese_digits[ch]
        elif ch in chinese_units:
            unit = chinese_units[ch]
            if unit == 10000:
                section = (section + number) * unit
                total += section
                section = 0
                number = 0
            else:
                # 「十」前面省略「一」時，要當作 10
                if number == 0:
                    number = 1
                section += number * unit
                number = 0

    result = total + section + number
    return result if result > 0 else None
# ============================================================================== 


# ============================================================================== 
def _route_statuses(route_result: RouteResult | None) -> set[str]:
    if route_result is None:
        return set()
    statuses = {str(route_result.status or "")}
    for item in route_result.item_results:
        if isinstance(item, dict):
            statuses.add(str(item.get("status") or ""))
    return statuses
# ============================================================================== 

# ============================================================================== 
def clean_llm_reply_text(text: Any) -> str:
    """將模型偶爾輸出的 Markdown 清成適合 HMI 顯示與 TTS 的純文字。"""
    reply = str(text or "").strip()
    reply = re.sub(r"```(?:[^`]|`(?!``))*```", "", reply, flags=re.DOTALL)
    reply = re.sub(r"^\s{0,3}#{1,6}\s*", "", reply, flags=re.MULTILINE)
    reply = re.sub(r"\*\*(.*?)\*\*", r"\1", reply, flags=re.DOTALL)
    reply = re.sub(r"__(.*?)__", r"\1", reply, flags=re.DOTALL)
    reply = re.sub(r"`([^`]*)`", r"\1", reply)
    reply = re.sub(r"^\s*[*+-]\s+", "", reply, flags=re.MULTILINE)
    reply = re.sub(r"\n{3,}", "\n\n", reply)
    return reply.strip()
# ============================================================================== 


def deduplicate_repair_reply(text: Any) -> str:
    """移除 RAG 表格 OCR 造成的重複編號步驟，並重新連續編號。"""
    lines = str(text or "").splitlines()
    seen_steps: set[str] = set()
    result: list[str] = []
    step_number = 0
    numbered = re.compile(r"^\s*\d+\s*[.、．)]\s*(.+?)\s*$")
    for line in lines:
        match = numbered.match(line)
        if not match:
            result.append(line.rstrip())
            continue
        body = match.group(1).strip()
        key = re.sub(r"[\s，。；：、,.!?！？]", "", body).lower()
        if not key or key in seen_steps:
            continue
        seen_steps.add(key)
        step_number += 1
        result.append(f"{step_number}. {body}")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(result)).strip()
# ============================================================================== 

# ============================================================================== 
def speak_qwen_reply(
    tts: DualLanguageTTS | None,
    decision: dict[str, Any] | None,
    language: str,
) -> None:
    """朗讀 Qwen/Router 最終回覆。固定車控句使用完整句 WAV 快取。"""
    if tts is None or not isinstance(decision, dict):
        return

    reply = str(decision.get("assistant_response") or "").strip()
    if not reply:
        return

    language = "en" if language == "en" else "zh"

    try:
        if decision.get("reply_mode") == "fixed_skill":
            with TTS_LOCK:
                result = tts.speak_cached(reply, language=language)
            print(
                "[TTS] 固定完整句快取 "
                f"hit={int(bool(tts.last_cache_hit))}, "
                f"生成={result.generation_seconds:.3f} 秒",
                flush=True,
            )
        else:
            with TTS_LOCK:
                result = tts.speak(reply, language=language)
            print(
                "[TTS] 一般聊天即時生成 "
                f"{result.generation_seconds:.3f} 秒",
                flush=True,
            )
    except Exception as exc:
        print(
            f"[TTS] 播放失敗：{type(exc).__name__}: {exc}",
            flush=True,
        )
# ============================================================================== 

PROCESSING_ACK_TEXT_ZH = "收到，正在處理。"


def start_processing_ack(
    tts: DualLanguageTTS | None,
    language: str,
) -> threading.Thread | None:
    """背景播放預先快取的處理提示，主執行緒可同時進入 Qwen。"""
    if tts is None or language == "en":
        return None

    # 先在主執行緒以 non-blocking 方式保留播放權，再啟動 worker。
    # 如此最終結果語音不會搶先播放；若故障警告正在播，則略過這句提示。
    if not TTS_LOCK.acquire(blocking=False):
        print("[TTS] 播放裝置忙碌，略過背景處理提示", flush=True)
        return None

    def worker() -> None:
        try:
            result = tts.speak_cached(
                PROCESSING_ACK_TEXT_ZH,
                language="zh",
            )
            cache_hit = bool(tts.last_cache_hit)
            print(
                "[TTS] 背景處理提示播放完成 "
                f"hit={int(cache_hit)}, "
                f"生成={result.generation_seconds:.3f} 秒",
                flush=True,
            )
        except Exception as exc:
            print(
                "[TTS] 背景處理提示播放失敗："
                f"{type(exc).__name__}: {exc}",
                flush=True,
            )
        finally:
            TTS_LOCK.release()

    thread = threading.Thread(
        target=worker,
        name="processing-ack-tts",
        daemon=True,
    )
    try:
        thread.start()
    except Exception:
        TTS_LOCK.release()
        raise
    return thread
# ============================================================================== 

SYSTEM_TTS_TEXTS: dict[str, dict[str, str]] = {
    "wake_ready": {
        "zh": "請說出指令。",
        "en": "Please say a command.",
    },
    "say_again": {
        "zh": "請再說一次。",
        "en": "Please say that again.",
    },
    "recognize_fail": {
        "zh": "抱歉，我沒有聽清楚。",
        "en": "Sorry, I could not hear you clearly.",
    },
    "qwen_fail": {
        "zh": "抱歉，語意模型處理失敗。",
        "en": "Sorry, the language model could not process that.",
    },
    "voiceprint_disabled": {
        "zh": "目前未載入聲紋模型，因此這項受保護功能不會執行。",
        "en": "The voiceprint model is not loaded, so this protected action will not run.",
    },
}


def speak_system_message(
    tts: DualLanguageTTS | None,
    dashboard: Dashboard | None,
    key: str,
    *,
    language: str = "zh",
    heading: str | None = None,
    tip: str = "",
) -> None:
    """用 PrimeTTS/Piper 播放系統提示，並將完整句 WAV 寫入固定快取。"""
    language = "en" if language == "en" else "zh"
    table = SYSTEM_TTS_TEXTS.get(key, SYSTEM_TTS_TEXTS["recognize_fail"])
    text = str(table.get(language) or table["zh"])

    if dashboard is not None:
        dashboard.set_voice_text(
            heading or ("System message" if language == "en" else "系統提示"),
            text,
            tip,
        )

    if tts is None:
        print(f"[TTS] 尚未就緒，略過提示：{text}", flush=True)
        return

    try:
        with TTS_LOCK:
            result = tts.speak_cached(text, language=language)
        print(
            "[TTS] 系統提示完整句快取 "
            f"hit={int(bool(tts.last_cache_hit))}, "
            f"生成={result.generation_seconds:.3f} 秒, "
            f"檔案={result.output_path}",
            flush=True,
        )
    except Exception as exc:
        print(
            f"[TTS] 系統提示播放失敗：{type(exc).__name__}: {exc}",
            flush=True,
        )


# ============================================================================== 

# ============================================================================== 
def transcribe_confirmation(
    recorder: Auto_Recorder,
    model: WhisperModel,
    dashboard: Dashboard,
    tts: DualLanguageTTS | None,
    *,
    language: str,
    beam_size: int,
    task: str,
    condition_on_previous_text: bool,
) -> bool | None:
    """錄製 yes/no 確認。True=確認、False=取消、None=兩次都無法判斷。"""
    confirm_path = "audio/confirm_qwen_action.wav"
    yes_words = {
        "是", "是的", "好", "好的", "可以", "確認", "沒錯", "對",
        "yes", "ok", "okay", "yeah", "yep", "sure", "confirm",
    }
    no_words = {
        "不要", "不是", "不對", "取消", "不用", "否",
        "no", "nope", "cancel", "wrong",
    }

    for attempt in range(2):
        if attempt > 0:
            speak_system_message(
                tts, dashboard, "say_again", language=language,
                heading="再次確認" if language != "en" else "Confirm again",
            )
        dashboard.set_status("record1")
        dashboard.recording = True
        ok = recorder.record_v1(filename=confirm_path)
        dashboard.recording = False

        if not ok or not is_valid_recording(confirm_path):
            print("[確認] 錄音失敗或音檔太小", flush=True)
            continue

        dashboard.set_status("recognition")
        confirm_text = ""
        for try_language, try_vad in ((language, False), ("zh", False), ("en", False)):
            segments, _ = transcribe_fast(
                model,
                confirm_path,
                beam_size=beam_size,
                language=try_language,
                task=task,
                vad_filter=try_vad,
                condition_on_previous_text=condition_on_previous_text,
            )
            candidate = clean_transcribed_text(
                "".join(segment.text or "" for segment in list(segments))
            )
            if candidate:
                confirm_text = candidate
                break

        normalized = re.sub(r"[\s,，。.!！?？]", "", confirm_text.lower())
        print(f"[確認] 辨識結果：{confirm_text!r}", flush=True)

        if any(word in normalized for word in no_words):
            return False
        if any(word in normalized for word in yes_words):
            return True

    try:
        if os.path.exists(confirm_path):
            os.remove(confirm_path)
    except OSError:
        pass
    return None
# ============================================================================== 

# ============================================================================== 
def reject_voiceprint_feature(
    tts: DualLanguageTTS | None,
    dashboard: Dashboard,
    *,
    language: str,
) -> bool:
    """聲紋模型未納入目前 Whisper + Qwen + TTS 主流程時安全拒絕。"""
    dashboard.set_status("register_fail")
    speak_system_message(
        tts,
        dashboard,
        "voiceprint_disabled",
        language=language,
        heading="聲紋功能未啟用" if language != "en" else "Voiceprint unavailable",
        tip="受保護功能未執行" if language != "en" else "Protected action was not executed",
    )
    dashboard.set_status("wait")
    return False
# ============================================================================== 

# ============================================================================== 
def execute_validated_route(
    route: dict[str, Any],
    *,
    dashboard: Dashboard,
    canbus: Any,
    navigation_commands: dict[int, tuple[Any, ...]],
    real_execution: bool,
) -> bool:
    """只執行 Router 已驗證的 route。Qwen 永遠看不到 CAN ID/data。"""
    label = int(route.get("label", -1))
    code = str(route.get("command_code") or "")
    kind = str(route.get("execution_kind") or "")

    print(
        "[Router Route] "
        f"label={label}, code={code}, kind={kind}, "
        f"real_execution={real_execution}",
        flush=True,
    )

    if not real_execution:
        # DRY RUN 不送 CAN，但仍要更新 HMI，讓畫面可展示辨識結果。
        if kind in {"dashboard", "can"}:
            preview = getattr(dashboard, "preview_control", None)
            if callable(preview):
                preview(code)
            else:
                print(
                    "[DRY RUN] Dashboard 沒有 preview_control()，"
                    "只略過實際控制",
                    flush=True,
                )
        elif kind == "special":
            preview = getattr(dashboard, "preview_control", None)
            if callable(preview):
                preview("0301")

        print(
            "[DRY RUN] 已更新 HMI，但未送出實際控制",
            flush=True,
        )
        return True

    if kind in {"dashboard", "can"}:
        dashboard.control(code)
        return True

    if kind == "navigation":
        nav = navigation_commands.get(label)
        if nav is None:
            print(f"[導航] 找不到 label={label} 的執行函式", flush=True)
            return False
        nav[3](0)
        return True

    if kind == "special":
        canbus.canbus_flash_light(True)
        return True

    if kind in {"none", "query"}:
        print(f"[執行] {kind} 路徑沒有可用執行器", flush=True)
        return False

    return False
# ============================================================================== 

# ============================================================================== 
def process_qwen_command(
    text: str,
    *,
    source_language: str,
    classifier: LLMIntentClassifier,
    router: SkillRouter,
    tts: DualLanguageTTS | None,
    dashboard: Dashboard,
    recorder: Auto_Recorder,
    model: WhisperModel,
    beam_size: int,
    task: str,
    vad_filter: bool,
    condition_on_previous_text: bool,
    canbus: Any,
    navigation_commands: dict[int, tuple[Any, ...]],
    real_execution: bool,
    skill_executor: UnifiedSkillExecutor | None,
) -> bool:
    """Qwen Tool Calling → Router → Python executor。支援 0～8 個有序 Skill。"""
    # 這段 WAV 在背景播放；不可 join，否則會延後 Qwen 與 CAN。
    # 最終回覆使用同一把 TTS_LOCK，因此兩段語音不會互相重疊。
    start_processing_ack(tts, source_language)
    started = time.time()
    try:
        with LLM_LOCK.voice():
            decision = classifier.classify(
                text,
                source_language=source_language,
            )
    except Exception as exc:
        print(f"[Qwen] 分類失敗：{type(exc).__name__}: {exc}", flush=True)
        dashboard.set_status("wait")
        speak_system_message(
            tts, dashboard, "qwen_fail", language=source_language,
            heading="模型處理失敗" if source_language != "en" else "Model error",
        )
        return False

    initial_route = None
    if decision.get("skills"):
        initial_route = router.route(
            decision,
            confirmed=True,
            voiceprint_verified=True,
            dry_run=True,
        )

    print(
        f"[Qwen + Router 耗時] {time.time() - started:.3f} 秒",
        flush=True,
    )
    print(
        "[Qwen Decision] "
        + json.dumps(decision, ensure_ascii=False),
        flush=True,
    )
    normalized_text = str(decision.get("normalized_text") or text).strip()
    repair_request = bool(
        not decision.get("skills") and decision.get("intent") == "repair"
    )
    repair_user_message_added = False
    if not repair_request:
        dashboard.add_chat_message("user", normalized_text)
    if normalized_text != text:
        print(f"[Qwen 正規化] {normalized_text}", flush=True)

    if not decision.get("skills"):
        if decision.get("intent") == "repair":
            grounding = {}
            repair_language = "en" if source_language == "en" else "zh"

            # 逐字輸出：LLM 生成中把目前內容推到 HMI 聊天泡泡（最多每 0.08 秒一次），
            # 生成結束後 add_chat_message 會把同一個泡泡定稿。
            stream_state = {"last": 0.0}

            def stream_to_chat(partial):
                now = time.perf_counter()
                if now - stream_state["last"] >= 0.08:
                    stream_state["last"] = now
                    dashboard.stream_chat_message(clean_llm_reply_text(partial))

            def generate_repair_text(messages_to_generate, on_text=None):
                # 一般文字生成：手冊只有標題或 RAG 沒找到時，用常識回答。
                with LLM_LOCK.voice():
                    if on_text is None:
                        return classifier.llm.generate_result(
                            messages_to_generate, mode="fast", max_tokens=200,
                        )
                    for partial in classifier.llm.stream_generate_result(
                        messages_to_generate, mode="fast", max_tokens=200,
                    ):
                        on_text(partial)
                    return classifier.llm.last_result
            try:
                print("[VOICE/RAG] 查詢維修手冊：優先讀取完整章節，未命中時使用 E5", flush=True)
                retrieval_started = time.perf_counter()
                messages, sources, grounding = retrieve_vehicle_fault_messages(
                    normalized_text,
                    original_question=text,
                    e5_only=True,
                    prefer_indexed_section=True,
                )
                print(
                    f"[VOICE/RAG/TIMING] retrieval={time.perf_counter() - retrieval_started:.3f}s, "
                    f"context_lines={len(grounding.get('context_lines') or [])}, "
                    f"sections={len(grounding.get('sections') or [])}",
                    flush=True,
                )
                pdf_normalized_fault = str(
                    grounding.get("normalized_fault") or normalized_text
                ).strip()
                dashboard.add_chat_message("user", pdf_normalized_fault)
                repair_user_message_added = True
                if pdf_normalized_fault != normalized_text:
                    print(
                        "[VOICE/RAG] PDF 章節正規化："
                        f"{normalized_text} -> {pdf_normalized_fault}",
                        flush=True,
                    )
                dashboard.set_voice_text(
                    "已找到維修手冊", pdf_normalized_fault,
                    "正在整理檢查項目，請稍候",
                )
                def generate_repair(messages_to_generate, on_text=None):
                    with LLM_LOCK.voice():
                        return generate_structured_repair(
                            classifier.llm,
                            messages_to_generate,
                            max_tokens=1800 if re.search(r"完整|全部|所有步驟", text) else 320,
                            on_text=on_text,
                        )
                direct_answer = str(grounding.get("direct_answer") or "").strip()
                answer_started = time.perf_counter()
                if direct_answer:
                    print("[VOICE/RAG] 命中故障名稱，使用手冊原文，不呼叫回答 LLM："
                          + str(grounding.get("section_title")), flush=True)
                    reply = clean_llm_reply_text(direct_answer)
                else:
                    print("[VOICE/RAG] 症狀問題，LLM 依章節回答："
                          + str(grounding.get("section_title")), flush=True)
                    reply = clean_llm_reply_text(generate_section_answers(
                        generate_repair, grounding, text, generate_text=generate_repair_text,
                        language=repair_language, on_text=stream_to_chat,
                    ))
                print(f"[VOICE/RAG/TIMING] answer={time.perf_counter() - answer_started:.3f}s", flush=True)
                if not reply:
                    raise ValueError("RAG LLM 回傳空白答案")
                pages = sorted({str(item.get("page") or item.get("page_start")) for item in sources})
                print(f"[VOICE/RAG] 維修手冊檢索頁碼：{', '.join(pages)}", flush=True)
            except Exception as exc:
                if not repair_user_message_added:
                    dashboard.add_chat_message("user", normalized_text)
                    repair_user_message_added = True
                print(f"[VOICE/RAG] 問答失敗：{type(exc).__name__}: {exc}", flush=True)
                if grounding.get("context_lines"):
                    reply = manual_source_reply(grounding, full=bool(re.search(r"完整|全部|所有步驟", text)))
                else:
                    # RAG 沒找到（或手冊 API 無法使用）時，仍由 LLM 依一般常識回答。
                    print("[VOICE/RAG] 手冊無可用內容，LLM 依一般常識回答", flush=True)
                    reply = clean_llm_reply_text(general_knowledge_answer(
                        generate_repair_text, text, language=repair_language, on_text=stream_to_chat,
                    ))
                if not reply:
                    if isinstance(exc, LookupError):
                        reply = (
                            "目前在故障查修手冊中找不到足夠相關的內容，"
                            "請補充故障現象、元件或量測位置。"
                            if source_language != "en" else
                            "No sufficiently relevant repair-manual context was found. Please add the symptom or component."
                        )
                    else:
                        reply = ("目前無法讀取維修手冊，請稍後重試。" if source_language != "en" else
                                 "The repair manual is temporarily unavailable. Please try again later.")
        else:
            try:
                chat_started = time.time()
                with LLM_LOCK.voice():
                    chat_result = classifier.generate_conversation_reply(
                        text,
                        source_language=source_language,
                    )
                reply = clean_llm_reply_text(chat_result.get("answer"))
                if not reply:
                    raise ValueError("一般對話模型回傳空白答案")
                print(
                    "[Qwen 一般對話耗時] "
                    f"{time.time() - chat_started:.3f} 秒, "
                    f"tokens={chat_result.get('usage', {}).get('completion_tokens', '--')}",
                    flush=True,
                )
            except Exception as exc:
                print(
                    f"[Qwen 一般對話失敗] {type(exc).__name__}: {exc}",
                    flush=True,
                )
                reply = clean_llm_reply_text(decision.get("assistant_response"))
        dashboard.set_status("wait")
        dashboard.set_voice_text(
            "AI 回覆",
            reply,
            "維修手冊 RAG" if decision.get("intent") == "repair" else "一般對話",
        )
        dashboard.add_chat_message("assistant", reply)
        if decision.get("intent") == "repair":
            if tts is not None:
                REPAIR_SPEECH.speak(tts, spoken_repair_reply(reply), source_language, TTS_LOCK)
            return True
        speak_qwen_reply(
            tts,
            {
                "assistant_response": reply,
                "reply_mode": (
                    "dynamic_conversation"
                    if decision.get("intent") == "repair"
                    else decision.get("reply_mode", "dynamic_conversation")
                ),
            },
            source_language,
        )
        return True

    if initial_route is None:
        return False

    routes = list(initial_route.routes)
    statuses = _route_statuses(initial_route)
    print(
        "[Router] "
        f"status={initial_route.status}, statuses={sorted(statuses)}, "
        f"routes={len(routes)}",
        flush=True,
    )

    validated = router.route(
        decision,
        confirmed=True,
        voiceprint_verified=True,
        dry_run=True,
    )
    final_decision = apply_reply_policy(
        decision,
        validated,
        source_language,
    )

    if not validated.approved:
        rejected_reply = str(final_decision.get("assistant_response") or "")
        dashboard.set_status("wait")
        dashboard.set_voice_text(
            "指令未通過",
            rejected_reply,
            validated.message,
        )
        dashboard.add_chat_message("assistant", rejected_reply)
        speak_qwen_reply(tts, final_decision, source_language)
        return False

    # 聲紋與二次確認皆已停用。實際模式統一交給與車載測試程式
    # 相同的 UnifiedSkillExecutor；DRY RUN 仍只預覽 HMI。
    if real_execution:
        if skill_executor is None:
            print("[CAN] 統一執行器尚未就緒，取消執行。", flush=True)
            all_ok = False
        else:
            execution_result = type(
                "JJExecutionResult",
                (),
                {"error": None, "route_result": validated},
            )()
            preflight_ok = skill_executor.prepare_result(execution_result)
            all_ok = bool(
                preflight_ok is True
                and skill_executor.execute_result(execution_result) is not False
            )
            if all_ok:
                for route in validated.routes:
                    preview = getattr(dashboard, "preview_control", None)
                    if callable(preview):
                        preview(str(route.get("command_code") or ""))
    else:
        all_ok = True
        for route in validated.routes:
            ok = execute_validated_route(
                route,
                dashboard=dashboard,
                canbus=canbus,
                navigation_commands=navigation_commands,
                real_execution=False,
            )
            all_ok = all_ok and ok

    # 導航的固定模板是「請確認...」。確認完成後改成完成/模擬訊息，
    # 避免再次重複詢問。
    if (
        len(validated.routes) == 1
        and str(validated.routes[0].get("execution_kind") or "") == "navigation"
    ):
        destination = str(
            validated.routes[0].get("arguments", {}).get("destination") or ""
        )
        zh_names = {
            "gate": "校門",
            "engineering_hall": "工程學院",
            "gym": "體育館",
            "activity_center": "活動中心",
            "design": "設計學院",
            "humanities": "人文學院",
            "management": "管理學院",
            "yuntai_hall": "雲泰廳",
            "parking": "停車場",
        }
        en_names = {
            "gate": "the main gate",
            "engineering_hall": "the Engineering Hall",
            "gym": "the gym",
            "activity_center": "the Activity Center",
            "design": "the College of Design",
            "humanities": "the College of Humanities",
            "management": "the College of Management",
            "yuntai_hall": "Yuntai Hall",
            "parking": "the parking lot",
        }
        if source_language == "en":
            target = en_names.get(destination, "the destination")
            reply = (
                f"Navigation to {target} has started."
                if real_execution
                else f"Navigation to {target} was confirmed; dry-run mode is active."
            )
        else:
            target = zh_names.get(destination, "目的地")
            reply = (
                f"已開始導航至{target}。"
                if real_execution
                else f"已確認導航至{target}；目前為模擬模式。"
            )
        final_decision = dict(final_decision)
        final_decision["assistant_response"] = reply
        final_decision["reply_mode"] = "dynamic_conversation"
    else:
        reply = str(final_decision.get("assistant_response") or "")

    # 先切回非聆聽狀態，再寫入結果文字，避免 wait 把結果蓋掉。
    dashboard.set_status("wait")
    dashboard.set_voice_text(
        "指令已接收" if all_ok else "部分執行失敗",
        reply,
        "實際控制已開啟" if real_execution else "目前為 DRY RUN",
    )
    dashboard.add_chat_message("assistant", reply)
    speak_qwen_reply(tts, final_decision, source_language)
    return all_ok
# ============================================================================== 

# ==============================================================================
def main():
    asr_backend = resolve_asr_backend(os.getenv("YUNTECH_ASR_BACKEND", "wtl"))
    print(f"[MAIN] 語音辨識模式：{asr_backend}", flush=True)
    model_path = os.getenv(
        "YUNTECH_WHISPER_MODEL",
        "./Whisper_Models/faster-whisper-medium",
    )
    if platform.system() == 'Linux':
        use_gpu = True
    else:
        use_gpu = False
    use_int8 = False  # Match test_WTL.py's float16 Whisper encoder.
    num_workers = 1
    local_files_only = True

    FORMAT = pyaudio.paInt16
    SAMPLERATE = 16000
    # openWakeWord 建議使用 80ms 的音訊 frame。
    # 16kHz * 0.08s = 1280 samples，比 1024 更不容易錯過喚醒詞高分。
    CHUNK = 1280
    CHANNELS = 1
    SLICE_DURATION = 0.01
    Recorder = Auto_Recorder(
        format=FORMAT,
        channels=CHANNELS,
        samplerate=SAMPLERATE,
        slice_duration=SLICE_DURATION,
        chunk=CHUNK,
        min_record_duration=0.8,
        max_record_duration=5.0
    )

    beam_size = 1
    language = None
    task = "transcribe"
    vad_filter = True
    condition_on_previous_text = False
    filename = "audio/temp.wav"
    raw_filename = os.path.splitext(filename)[0] + "_raw.wav"

    qwen_model_path = os.getenv(
        "YUNTECH_QWEN_MODEL",
        "/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf",
    )
    real_execution = os.getenv(
        "YUNTECH_REAL_EXECUTION",
        "0",
    ).strip() == "1"
    can_channel = os.getenv("YUNTECH_CAN_CHANNEL", "can0")
    can_interface = os.getenv("YUNTECH_CAN_INTERFACE", "socketcan")
    # openwakeword 模型路徑設定
    wake_model_path = "./Wake_Models/"
    wake_model = ["hey_yuntek_one_tcn_self_0820"]  # 可依需要加入其他模型
    wake_inference_framework = 'onnx'
    wake_model_paths = [f"{wake_model_path}{m}.{wake_inference_framework}" for m in wake_model]

    # --- 喚醒詞靈敏度設定 ---
    # high threshold：單次高分直接喚醒。
    # low threshold：最近幾筆分數連續命中也喚醒，避免只看最後一筆而錯過最高分。
    wake_threshold = 0.4
    wake_threshold_high = 0.55
    wake_score_window = 6
    wake_low_hit_required = 2
    last_wake_debug_print = 0


    assert os.path.exists(model_path), f"模型文件 {model_path} 不存在"

    if use_gpu:
        if not use_int8:
            model = WhisperModel(model_path, device="cuda", compute_type="float16",
                                  num_workers=num_workers, local_files_only=local_files_only)
        else:
            model = WhisperModel(model_path, device="cuda", compute_type="int8_float16",
                                  num_workers=num_workers, local_files_only=local_files_only)
    else:
        model = WhisperModel(model_path, device="cpu", compute_type="int8",
                              num_workers=num_workers, local_files_only=local_files_only)

    if 'large-v3' in model_path:
        # 新版 NumPy 的手動 mel filter 可能是 float64；矩陣相乘後會讓
        # CTranslate2 收到 <f8 並拋出「Unsupported type」。Whisper 特徵
        # 必須維持 float32。
        model.feature_extractor.mel_filters = np.asarray(
            model.feature_extractor.get_mel_filters(
                model.feature_extractor.sampling_rate,
                model.feature_extractor.n_fft,
                n_mels=128,
            ),
            dtype=np.float32,
        )

    print("[MAIN] 載入 Qwen Compact Tool Calling...")
    # prompt：原本的長規則 prompt + KV cache（預設）。
    # lora：短 prompt + 微調 LoRA，只在分類時掛上；WTL 解碼、維修回答仍用原始 Qwen。
    intent_mode = os.getenv("YUNTECH_INTENT_MODE", "prompt").strip().lower()
    classifier_kwargs = dict(
        model_path=qwen_model_path,
        n_ctx=int(os.getenv("YUNTECH_QWEN_N_CTX", "8192")),
        n_batch=512,
        n_ubatch=512,
        flash_attn=False,
    )
    if intent_mode == "lora":
        from lora_classifier import LoraIntentClassifier

        lora_path = os.path.abspath(os.getenv(
            "YUNTECH_INTENT_LORA",
            "finetune/adapters/qwen35_2b_intent_lora_v2_f16.gguf",
        ))
        # 找不到就直接停止，不要默默退回原本版本。
        if not os.path.isfile(lora_path):
            raise FileNotFoundError(f"找不到意圖分類 LoRA：{lora_path}")
        intent_classifier = LoraIntentClassifier(**classifier_kwargs, lora_path=lora_path)
        print(f"[MAIN] 意圖分類：LoRA 微調版（{lora_path}）", flush=True)
    elif intent_mode == "prompt":
        intent_classifier = LLMIntentClassifier(**classifier_kwargs)
        print("[MAIN] 意圖分類：原本長 prompt", flush=True)
    else:
        raise ValueError(f"YUNTECH_INTENT_MODE 只能是 prompt 或 lora，收到：{intent_mode}")
    speech_frontend = SpeechFrontend(asr_backend)
    skill_router = SkillRouter(min_confidence=0.65)
    if asr_backend == "wtl":
        print("[MAIN] Qwen、語音 Projector 與 Skill Router 已就緒")
    else:
        print("[MAIN] Qwen、完整 Whisper 與 Skill Router 已就緒")

    tts = None
    try:
        print("[MAIN] 載入 PrimeTTS / Piper...")
        tts = DualLanguageTTS(
            zh_model_dir="TTS_Models/PrimeTTS",
            en_model_dir="TTS_Models/vits-piper-en_US-lessac-medium",
            cache_dir="audio/fixed_tts_cache_primetts",
            zh_gain_db=3.0,
            en_gain_db=0.0,
            speed=1.0,
            num_threads=4,
            debug=False,
        )
        ack_path, ack_hit, ack_seconds = tts.cache_fixed(
            PROCESSING_ACK_TEXT_ZH,
            language="zh",
        )
        print(
            "[MAIN] 處理提示 WAV 已就緒："
            f"hit={int(bool(ack_hit))}, "
            f"生成={ack_seconds:.3f} 秒, "
            f"檔案={ack_path}",
            flush=True,
        )
        print("[MAIN] 中英文 TTS 已就緒")
    except Exception as exc:
        print(
            f"[MAIN] TTS 載入失敗，主流程仍會繼續：{type(exc).__name__}: {exc}",
            flush=True,
        )

    print(
        "[MAIN] 實際控制："
        + ("已開啟" if real_execution else "DRY RUN（預設）"),
        flush=True,
    )

    skill_executor = None
    if real_execution:
        print(
            f"[MAIN] 載入統一 CAN 執行器：{can_interface}/{can_channel}",
            flush=True,
        )
        skill_executor = UnifiedSkillExecutor(
            channel=can_channel,
            interface=can_interface,
            route_delay_seconds=0.10,
            debug=False,
        )


    # 僅預熱本次選用的辨識路徑；WTL 保留既有 Encoder / Projector 預熱。
    warmup_label = "Whisper Encoder / Projector" if asr_backend == "wtl" else "完整 Whisper Encoder / Decoder"
    print(f"[MAIN] {warmup_label} 預熱中...")
    speech_frontend.warmup(
        model, "audio/test.wav",
        transcribe_whisper=transcribe_fast,
        beam_size=beam_size,
        language=language,
        task=task,
        vad_filter=vad_filter,
        condition_on_previous_text=condition_on_previous_text,
    )
    print(f"[MAIN] {warmup_label} 預熱完成")
    warmup_repair_retrieval()

    print("開始")

    # 設定冷卻截止時間與命令處理旗標
    cooldown_end_time = 0
    command_processing = False
    last_volume_enforce_time = 0
    hmi_voice_trigger_event = threading.Event()
    hmi_voice_trigger_lock = threading.Lock()

    # 初始化 VolumeControl，並且在開啟喚醒詞麥克風 stream 之前就強制設定收音音量
    # 這樣不會發生先用 120% 開始聽、再慢慢降到 90% 才能喚醒的情況
    capture_volume = 90
    volume_control = VolumeControl(linux_mode=True)
    volume_control.set_capture_volume(capture_volume)
    print(f"[MAIN] 喚醒詞監聽前，已強制設定收音音量: {capture_volume}%")

    wake_audio = pyaudio.PyAudio()
    mic_stream = wake_audio.open(format=FORMAT, channels=CHANNELS, rate=SAMPLERATE,
                                 input=True, frames_per_buffer=CHUNK)

    # 載入 openwakeword 模型
    owwModel = Model(wakeword_models=wake_model_paths, inference_framework=wake_inference_framework)
    print("模型加載完成，開始聆聽喚醒詞...")
    print("正在聆聽喚醒詞...")

    recording_done = False
    previous_wake_word_detected = False


    # --- 喚醒前底噪緩衝設定 ---
    # 目標：用喚醒詞觸發前的約 1 秒音訊估計底噪，不再喚醒後另外錄 0.3 秒。
    # 注意：openwakeword 偵測成功前的最後幾個 chunk 可能已經包含喚醒詞，
    # 所以保留 1.25 秒，估計時排除最後 0.25 秒。
    PRE_WAKE_NOISE_SECONDS = 1.0
    PRE_WAKE_NOISE_DISCARD_SECONDS = 0.25
    DEBUG_SAVE_PRE_WAKE_NOISE = False  # 要確認抓到什麼音，可改 True
    pre_wake_noise_max_chunks = max(1, int(np.ceil((PRE_WAKE_NOISE_SECONDS + PRE_WAKE_NOISE_DISCARD_SECONDS) * SAMPLERATE / CHUNK)))
    pre_wake_noise_discard_chunks = max(0, int(np.ceil(PRE_WAKE_NOISE_DISCARD_SECONDS * SAMPLERATE / CHUNK)))
    pre_wake_audio_buffer = []


    WAKE_REARM_DELAY_SECONDS = 0.1  # 流程結束後，丟掉舊麥克風緩衝，延遲重新開放喚醒

    def reset_wake_listener_after_command(reason=""):
        """
        指令流程結束後重置喚醒監聽。
        目的：
        1. 清掉 openwakeword 內部 prediction_buffer，避免舊分數殘留。
        2. 關閉再重開 mic_stream，丟掉流程期間累積在 PyAudio 的舊音訊。
        3. 清空喚醒前底噪緩衝，避免下一輪拿到上一輪聲音。
        4. 強制進入短暫 re-arm 冷卻，避免連續喚醒。
        """
        nonlocal mic_stream, previous_wake_word_detected, recording_done, cooldown_end_time

        if reason:
            print(f"[MAIN] 重置喚醒監聽：{reason}")
        else:
            print("[MAIN] 重置喚醒監聽")

        try:
            owwModel.reset()
        except Exception as e:
            print(f"[MAIN] owwModel.reset 失敗: {e}")

        try:
            if mic_stream is not None:
                if mic_stream.is_active():
                    mic_stream.stop_stream()
                mic_stream.close()
        except Exception as e:
            print(f"[MAIN] 關閉喚醒監聽 stream 失敗: {e}")

        # 給音訊裝置一點時間丟掉舊 buffer
        time.sleep(0.05)

        mic_stream = wake_audio.open(
            format=FORMAT,
            channels=CHANNELS,
            rate=SAMPLERATE,
            input=True,
            frames_per_buffer=CHUNK
        )

        try:
            volume_control.set_capture_volume(capture_volume)
        except Exception as e:
            print(f"[MAIN] 重新設定收音音量失敗: {e}")

        pre_wake_audio_buffer.clear()
        previous_wake_word_detected = False
        recording_done = False
        cooldown_end_time = time.time() + WAKE_REARM_DELAY_SECONDS
        print(f"[MAIN] 喚醒監聽已重置，{WAKE_REARM_DELAY_SECONDS:.1f} 秒後重新開放喚醒")



    # 啟動儀表板（Dashboard）
    def send_hmi_can_command(
        command_code: str,
        *,
        source: str = "HMI_TOUCH",
    ) -> bool:
        if skill_executor is None:
            print(
                f"[CAN/{source}] command_code={command_code} 發送失敗："
                "YUNTECH_REAL_EXECUTION 尚未開啟",
                flush=True,
            )
            return False
        return skill_executor.send_can_command_code(
            command_code,
            source=source,
        )

    def request_hmi_voice_trigger() -> bool:
        """由 HMI 按鍵要求主迴圈跳過喚醒詞，直接進入指令收音。"""
        with hmi_voice_trigger_lock:
            if command_processing and not hmi_voice_trigger_event.is_set() and REPAIR_SPEECH.cancel():
                hmi_voice_trigger_event.set()
                print("[HMI/VOICE] 已中止維修朗讀，排入下一次收音", flush=True)
                return True
            if command_processing or hmi_voice_trigger_event.is_set():
                print(
                    "[HMI/VOICE] 拒絕重複喚醒：目前語音流程忙碌",
                    flush=True,
                )
                return False
            hmi_voice_trigger_event.set()
        print(
            "[HMI/VOICE] 已排入人工喚醒，等待主迴圈開始收音",
            flush=True,
        )
        return True

    dashboard = Dashboard(
        wide_screen_mode=False,
        black_screen_mode=False,
        linux_mode=use_gpu,
        shared_can_sender=send_hmi_can_command,
        voice_trigger_callback=request_hmi_voice_trigger,
    )
    dashboard.recording = False # 此旗標仍用於控制小麥克風圖示的顯示

    dashboard_thread = threading.Thread(target=dashboard.run_dashboard)
    dashboard_thread.daemon = True
    dashboard_thread.start()

    fault_queue: queue.Queue[dict[str, Any] | None] = queue.Queue()
    fault_monitor = VehicleFaultMonitor(fault_queue.put)
    dashboard.fault_test_callback = fault_queue.put
    # HMI 車門測試按鈕也必須同步給異常監控，而不只是更新畫面。
    dashboard.vehicle_data_callback = fault_monitor.update

    def vehicle_fault_worker() -> None:
        fallback = {
            "battery_temp_high": "請立即降低車速，在安全地點停車並關閉高耗電設備。若溫度持續升高，請停止行駛並聯絡維修人員。",
            "battery_power_low": "請儘快前往最近的充電站，降低車速並關閉非必要用電設備，避免車輛失去動力。",
            "vehicle_speed_high": "請平穩放開加速踏板並安全減速，將車速降至暫定安全值以下。",
            "door_open_while_moving": "請立即安全減速並靠邊停車，確認所有乘員安全後將車門完全關妥，再繼續行駛。",
        }
        while True:
            fault = fault_queue.get()
            if fault is None:
                return
            title = str(fault["title"])
            value_text = f"{float(fault['value']):.1f}{fault['unit']}"
            solution = fallback.get(str(fault["code"]), "請在安全地點停車並聯絡維修人員檢查。")
            details = str(fault.get("details") or "").strip()
            prompt = (
                f"車輛偵測到「{title}」，目前數值 {value_text}。"
                "請只根據故障查修手冊說明安全注意事項與建議查修方向，"
                "用繁體中文簡短回答；不得宣稱已完成檢修。"
            )
            try:
                if not fault.get("use_rag", True):
                    raise LookupError("此即時安全警告不需要查詢維修手冊")
                messages, sources, grounding = retrieve_vehicle_fault_messages(prompt)
                direct_answer = str(grounding.get("direct_answer") or "").strip()
                answer_from_ocr = bool(direct_answer)
                if direct_answer:
                    candidate = direct_answer
                else:
                    with LLM_LOCK.can_fault():
                        result = intent_classifier.llm.generate_result(
                            messages,
                            mode="fast",
                            max_tokens=240,
                        )
                    candidate, used_fallback, validation_reason = select_grounded_repair_answer(
                        clean_llm_reply_text(result.get("answer")).strip('"'),
                        grounding,
                    )
                    if used_fallback:
                        answer_from_ocr = True
                        print(
                            "[CAN/FAULT] Qwen 建議未通過來源驗證，"
                            f"已退回 OCR 原文流程：{validation_reason}",
                            flush=True,
                        )
                candidate = clean_llm_reply_text(candidate)
                if not answer_from_ocr:
                    candidate = deduplicate_repair_reply(candidate)
                if candidate:
                    solution = candidate
                if sources:
                    pages = sorted({str(item.get("page") or item.get("page_start")) for item in sources})
                    print(f"[CAN/FAULT] 維修手冊檢索頁碼：{', '.join(pages)}", flush=True)
            except Exception as exc:
                if fault.get("use_rag", True):
                    print(f"[CAN/FAULT] RAG/LLM 建議產生失敗，使用安全預設值：{exc}", flush=True)
            detail_text = f"，開啟位置為{details}" if details else ""
            warning = f"警告，{title}，目前為{value_text}{detail_text}。{solution}"
            print(f"[CAN/FAULT] {warning}", flush=True)
            dashboard.set_vehicle_alert(title, warning)
            if tts is not None:
                try:
                    with TTS_LOCK:
                        tts.speak(warning, language="zh")
                except Exception as exc:
                    print(f"[CAN/FAULT] 語音警告播放失敗：{exc}", flush=True)

    fault_thread = threading.Thread(target=vehicle_fault_worker, name="vehicle-fault-worker", daemon=True)
    fault_thread.start()
    can_rx_stop = threading.Event()
    can_rx_thread = threading.Thread(
        target=monitor_vehicle_can,
        args=(can_channel, dashboard, can_rx_stop, fault_monitor),
        name="vehicle-can-monitor",
        daemon=True,
    )
    can_rx_thread.start()

    canbus = dashboard.canbus


    #螢幕切換

    no_mode={12,13,16,17,20,21,37,38,47}
    navigation_commands = {
        39: ("雲科大門口", "4000", "4001", canbus.canbus_Gate),
        40: ("工程學院", "4010", "4011", canbus.canbus_Engineering_Hall),
        41: ("體育館", "4020", "4021", canbus.canbus_gym),
        42: ("活動中心", "4030", "4031", canbus.canbus_Activity_Center),
        43: ("設計學院", "4040", "4041", canbus.canbus_Design),
        44: ("人文學院", "4050", "4051", canbus.canbus_Humanities),
        45: ("管理學院", "4060", "4061", canbus.canbus_Management),
        46: ("雲泰廳", "4070", "4071", canbus.canbus_Yuntai_Hall)
    }
    try:
        while True:
            current_time = time.time()

            # 喚醒詞監聽期間，定期強制收音音量維持指定值
            # 防止系統音量或其他流程把輸入音量拉回過高造成爆音/喚醒變慢
            if current_time - last_volume_enforce_time >= 1.0:
                volume_control.set_capture_volume(capture_volume)
                last_volume_enforce_time = current_time
            if current_time < cooldown_end_time or command_processing:
                time.sleep(0.1)
                continue

            dashboard.set_status('wait')  # 預設顯示等待狀態

            # --- 喚醒詞偵測 ---
            if previous_wake_word_detected:
                wake_audio_data = np.zeros(CHUNK, dtype=np.int16)
                owwModel.reset()
            else:
                # exception_on_overflow=False 可避免 PyAudio 偶發 overflow 讓監聽流程中斷或漏掉音訊。
                wake_audio_data = np.frombuffer(
                    mic_stream.read(CHUNK, exception_on_overflow=False),
                    dtype=np.int16
                )

            _ = owwModel.predict(wake_audio_data)

            wake_word_detected = False
            wake_trigger_source = "wake_word"
            best_wake_model = None
            best_wake_score = 0.0

            for mdl in owwModel.prediction_buffer.keys():
                scores = list(owwModel.prediction_buffer[mdl])
                if not scores:
                    continue

                recent_scores = scores[-wake_score_window:]
                recent_max = max(recent_scores)
                low_hits = sum(score >= wake_threshold for score in recent_scores)

                if recent_max > best_wake_score:
                    best_wake_score = recent_max
                    best_wake_model = mdl

                # 高分直接喚醒，或最近幾筆有多次低門檻命中也喚醒。
                # 這比只看 scores[-1] 更容易抓到喚醒詞最高分那一瞬間。
                if recent_max >= wake_threshold_high or low_hits >= wake_low_hit_required:
                    wake_word_detected = True
                    print(
                        f"[WAKE] 喚醒成功 model={mdl}, "
                        f"recent_max={recent_max:.3f}, "
                        f"low_hits={low_hits}/{wake_score_window}"
                    )
                    break

            # HMI 麥克風按鍵與實體喚醒詞共用後續完整流程，但按鍵不需要
            # 再說一次喚醒詞。Event 只消耗一次，避免快速連按重複錄音。
            if hmi_voice_trigger_event.is_set():
                with hmi_voice_trigger_lock:
                    manual_wake_detected = hmi_voice_trigger_event.is_set()
                    if manual_wake_detected:
                        hmi_voice_trigger_event.clear()
                if manual_wake_detected:
                    wake_word_detected = True
                    wake_trigger_source = "hmi_button"
                    best_wake_model = "HMI voice assistant button"
                    best_wake_score = 1.0
                    print(
                        "[WAKE] HMI 語音助理按鍵喚醒成功，"
                        "直接進入指令收音",
                        flush=True,
                    )

            # 除錯用：每 0.5 秒印一次目前最高喚醒分數，方便調整門檻。
            if current_time - last_wake_debug_print >= 0.5:
                print(
                    f"[WAKE] best_model={best_wake_model}, "
                    f"best_score={best_wake_score:.3f}, "
                    f"low_threshold={wake_threshold}, "
                    f"high_threshold={wake_threshold_high}"
                )
                last_wake_debug_print = current_time

            # 只有在「還沒喚醒」時才把麥克風資料放進底噪緩衝。
            # 偵測到喚醒詞的當下 chunk 不加入，避免把喚醒詞本身算進底噪。
            if not wake_word_detected and not previous_wake_word_detected:
                pre_wake_audio_buffer.append(wake_audio_data.copy())
                if len(pre_wake_audio_buffer) > pre_wake_noise_max_chunks:
                    pre_wake_audio_buffer.pop(0)

            if wake_word_detected and not recording_done:
                try:
                    mic_stream.stop_stream()
                    mic_stream.close()
                    print(
                        f"偵測到喚醒來源 {wake_trigger_source}，"
                        "重新初始化麥克風以清除緩衝區..."
                    )
                except Exception as e:
                    print("重新初始化麥克風時出錯:", e)
                mic_stream = wake_audio.open(format=FORMAT, channels=CHANNELS, rate=SAMPLERATE,
                                             input=True, frames_per_buffer=CHUNK)

                volume_control.set_capture_volume(capture_volume)
                print(f"[MAIN] 重新初始化麥克風後，強制收音音量: {capture_volume}%")

                command_processing = True
                cooldown_end_time = time.time() + 3

                print(f"語音助理已喚醒！source={wake_trigger_source}")
                dashboard.set_status('record') # 使用 record 圖片代表"Listening"

                # 使用喚醒詞觸發前的音訊當底噪，不再喚醒後額外錄 0.3 秒。
                print(f"[MAIN] 準備使用喚醒前約 {PRE_WAKE_NOISE_SECONDS:.2f} 秒音訊估計底噪，排除最後 {PRE_WAKE_NOISE_DISCARD_SECONDS:.2f} 秒")
                noise_calib_start = time.time()
                if hasattr(Recorder, "set_noise_level_from_chunks"):
                    calibrated_noise = Recorder.set_noise_level_from_chunks(
                        pre_wake_audio_buffer,
                        discard_last_chunks=pre_wake_noise_discard_chunks
                    )
                else:
                    calibrated_noise = estimate_noise_level_from_chunks(
                        pre_wake_audio_buffer,
                        discard_last_chunks=pre_wake_noise_discard_chunks
                    )

                    if calibrated_noise is None:
                        print("[MAIN] 喚醒前底噪緩衝不足，改用原本 Recorder.calibrate_noise_level(duration=0.3)")
                        calibrated_noise = Recorder.calibrate_noise_level(duration=0.3)
                    else:
                        apply_noise_level_to_recorder(Recorder, calibrated_noise)

                if DEBUG_SAVE_PRE_WAKE_NOISE:
                    save_noise_chunks_to_wav(
                        pre_wake_audio_buffer,
                        "audio/prewake_noise_used.wav",
                        SAMPLERATE,
                        CHANNELS,
                        discard_last_chunks=pre_wake_noise_discard_chunks
                    )

                noise_calib_end = time.time()
                print(f"[MAIN] 底噪校正完成，noise_level={calibrated_noise:.2f}，耗時 {noise_calib_end - noise_calib_start:.3f} 秒")

                speak_system_message(
                    tts, dashboard, "wake_ready", language="zh",
                    heading="正在聆聽", tip="請直接說出車輛指令",
                )
                print("TTS 提示完成，現在開始等待指令...")

                dashboard.recording = True
                print("[MAIN] 準備開始 Recorder.record_v1")
                record_call_start = time.time()
                ok = Recorder.record_v1(filename=filename, denoise=False, save_compare_audio=True)
                record_call_end = time.time()
                print(f"[MAIN] Recorder.record_v1 結束，ok={ok}，耗時 {record_call_end - record_call_start:.3f} 秒")
                dashboard.recording = False

                print("[MAIN] 準備 owwModel.reset")
                reset_start = time.time()
                owwModel.reset()
                reset_end = time.time()
                print(f"[MAIN] owwModel.reset 完成，耗時 {reset_end - reset_start:.3f} 秒")

                if not ok or not is_valid_recording(raw_filename):
                    print("錄音失敗或音檔太小，跳過辨識。")
                    dashboard.set_status('wait')
                    reset_wake_listener_after_command("錄音失敗或音檔太小")
                    command_processing = False
                    continue

                dashboard.set_status('recognition')

                max_retries = 2
                retry_count = 0
                valid_segments_found = False

                while not valid_segments_found and retry_count < max_retries:
                    start_time = time.time()
                    print(f"[MAIN] 準備進入 {speech_frontend.description}；使用未降噪音檔 {raw_filename}")
                    transcribe_call_start = time.time()
                    try:
                        segments_list = speech_frontend.transcribe(
                            model,
                            intent_classifier.llm,
                            raw_filename,
                            llm_lock=LLM_LOCK,
                            transcribe_whisper=transcribe_fast,
                            beam_size=beam_size,
                            language=language,
                            task=task,
                            vad_filter=vad_filter,
                            condition_on_previous_text=condition_on_previous_text,
                        )
                        transcribe_call_end = time.time()
                        print(f"[MAIN] {speech_frontend.text_label}完成，耗時 {transcribe_call_end - transcribe_call_start:.3f} 秒")
                    except Exception as e:
                        print(f"[MAIN] 語音解碼失敗: {type(e).__name__}: {e}")
                        segments_list = []

                    if segments_list:
                        valid_segments_found = True
                        segments = segments_list
                    else:
                        retry_count += 1
                        print(f"未辨識到有效語音，重新錄音...（嘗試 {retry_count}/{max_retries}）")
                        speak_system_message(
                            tts, dashboard,
                            "say_again" if retry_count == 1 else "recognize_fail",
                            language="zh",
                            heading="請再說一次" if retry_count == 1 else "辨識失敗",
                        )
                        dashboard.set_status('record')
                        dashboard.recording = True
                        print("[MAIN] 重新錄音：準備開始 Recorder.record_v1")
                        retry_record_start = time.time()
                        ok = Recorder.record_v1(filename=filename, denoise=False, save_compare_audio=True)
                        retry_record_end = time.time()
                        print(f"[MAIN] 重新錄音：Recorder.record_v1 結束，ok={ok}，耗時 {retry_record_end - retry_record_start:.3f} 秒")
                        dashboard.recording = False

                        if not ok or not is_valid_recording(raw_filename):
                            print("重新錄音失敗或音檔太小。")
                            dashboard.set_status('recognition')
                            time.sleep(0.5)
                            continue

                        dashboard.set_status('recognition')
                        time.sleep(0.5)

                if not valid_segments_found:
                    print("連續嘗試多次未偵測到有效語音，退出錄音流程。")
                    dashboard.set_status('wait')
                    dashboard.recording = False
                    reset_wake_listener_after_command("連續嘗試未辨識到有效語音")
                    command_processing = False
                    continue

                dashboard.recording = False

                # 兩種辨識方式皆沿用既有文字清理、分類和車控流程。
                raw_text = "".join(
                    segment.text or ""
                    for segment in segments
                ).strip()
                text_1 = clean_transcribed_text(raw_text)

                print(
                    f"[MAIN] {speech_frontend.text_label}文字: "
                    f"'{short_log_text(raw_text, 160)}'"
                )
                if raw_text != text_1:
                    print(
                        f"[MAIN] 清理後完整文字: "
                        f"'{short_log_text(text_1, 160)}'"
                    )

                current_sound_language = (
                    get_sound_language_by_first_char(text_1, speech_frontend.last_language)
                )
                print(
                    f"TTS 語言: {current_sound_language}，"
                    f"辨識模式: {speech_frontend.backend}"
                )

                if not text_1:
                    print(
                        "辨識結果為空字串，跳過本次 Qwen 處理"
                    )
                    dashboard.set_status("wait")
                    speak_system_message(
                        tts,
                        dashboard,
                        "recognize_fail",
                        language=current_sound_language,
                        heading=(
                            "Recognition failed"
                            if current_sound_language == "en"
                            else "辨識失敗"
                        ),
                    )
                else:
                    process_qwen_command(
                        text_1,
                        source_language=current_sound_language,
                        classifier=intent_classifier,
                        router=skill_router,
                        tts=tts,
                        dashboard=dashboard,
                        recorder=Recorder,
                        model=model,
                        beam_size=beam_size,
                        task=task,
                        vad_filter=vad_filter,
                        condition_on_previous_text=(
                            condition_on_previous_text
                        ),
                        canbus=canbus,
                        navigation_commands=navigation_commands,
                        real_execution=real_execution,
                        skill_executor=skill_executor,
                    )


                end_time = time.time()
                recognition_time = end_time - start_time
                print("本輪指令處理時間（辨識開始至播報結束）：", recognition_time, "秒\n")

                recording_done = True

                volume_control.set_capture_volume(capture_volume)

                # 保留最後的 Qwen 回覆與控制結果，避免立刻被待命文字蓋掉。
                time.sleep(1.5)
                dashboard.set_status('wait')
                reset_wake_listener_after_command("指令流程完成")
                command_processing = False

            if not wake_word_detected and previous_wake_word_detected:
                recording_done = False

            previous_wake_word_detected = wake_word_detected

    except KeyboardInterrupt:
        print("程序終止")
    finally:
        can_rx_stop.set()
        can_rx_thread.join(timeout=1.0)
        fault_queue.put(None)
        fault_thread.join(timeout=1.0)
        if skill_executor is not None:
            try:
                skill_executor.close()
            except Exception:
                pass
        try:
            dashboard.close()
        except Exception:
            pass
        mic_stream.stop_stream()
        mic_stream.close()
        wake_audio.terminate()


if __name__ == "__main__":
    main()
