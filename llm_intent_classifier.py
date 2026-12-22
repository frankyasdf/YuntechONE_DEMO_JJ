#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Compact Qwen 車載 Tool Calling。

車控時 Qwen 輸出工具與完整參數，e 僅供紀錄：
{"k":"control","t":[{"i":工具ID,"a":{參數},"e":"原文片段"}]}

一般聊天才輸出：
{"r":"簡短回覆","t":[]}

正式 Skill 名稱由 Python 依工具 ID 還原，再交給 SkillRouter
檢查工具與參數；車控不檢查 e 是否逐字出現在 Whisper 原文。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_DATASETS_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("DO_NOT_TRACK", "1")

from skill_registry import classifier_catalog
from command_source_rules import (
    explicit_chinese_compound_commands,
    explicit_english_low_beam_command,
    explicit_english_window_command,
)

DEFAULT_LLM_PROJECT = Path(
    os.getenv(
        "UNLIMITED_OCR_HOME",
        "/home/nvidia/Unlimited-OCR",
    )
).expanduser().resolve()

if str(DEFAULT_LLM_PROJECT) not in sys.path:
    sys.path.insert(0, str(DEFAULT_LLM_PROJECT))

try:
    from local_llm import (
        GenerationSettings,
        LocalQwenLLM,
        resolve_model_path,
    )
except ImportError as exc:
    raise ImportError(
        "無法匯入 /home/nvidia/Unlimited-OCR/local_llm.py"
    ) from exc


SYSTEM_PROMPT = """你是中英車載語音路由器。q 是 Whisper 原文，常有同音、近音、拼字及語言辨識錯誤。x 是完整車控工具集，每項格式為 [id,功能,允許參數,中英文例句,規則]。維修手冊內容不在這個 prompt，後續會從目前 PDF 動態檢索。比較 q 與全部車控功能後，只輸出一個短 JSON。

三種輸出：
車控：{"k":"control","n":"修正後完整句子","t":[{"i":工具id,"a":完整參數,"e":"參考文字"}]}
故障：{"k":"repair","f":"故障類別id","n":"故障標準名稱","e":"q中的故障原文片段","t":[]}
其他：{"k":"other","n":"逐字保留 q 原文","r":"","t":[]}

必須依此順序判定：
1. q 有命令動作或可逆舒適需求，而且目標的語意或發音最接近 x 某工具：選 control。即使目標被 Whisper 拼錯、例句沒有該錯字，也必須依最接近功能修正並執行；不得因拼字不標準改選 other。
   Can you/Could you/Would you/Will you＋具體控制動作與目標，以及「可以幫我…嗎」，都是禮貌請求，含問號仍選 control；只詢問系統是否支援某功能才選 other。
2. q 描述故障、異常、失效、過熱、量測或查修：選 repair。

repair 時：
- 必須參考提供的 fault examples 判斷最接近的故障類別。
- f 只能使用 fault examples 提供的 fault_id，不得自行建立新的 fault_id。
- 若沒有符合的 fault_id，f 必須留空。
- 若 q 與某個 fault examples 語意相近，必須選擇該 fault_id，不可輸出其他名稱。
- n 應使用該 fault_id 對應的標準故障名稱，方便後續 PDF 檢索。
- e 必須逐字取自 q 的故障描述片段。
- f 是故障分類 id，n 是對應維修手冊的標準故障名稱；不要只複製 q 的說法。
3. 以上皆無才選 other。other 用於一般聊天、談論、引用、過去式、假設、否定、只詢問是否支援某功能或不相干內容。

其他規則：
- control 必須從 x 選 id，依 q 語序最多 8 個；每個 a 必須包含該工具需要的完整合法參數，不得留空、複製 enum 或自創值。
- 車控 t 中的 e 僅供紀錄，可填原文片段或修正後文字；複合命令共用動詞時可填完整 q。
- 若 q 是祈使句，例如 open/close/turn on/打開/關閉/調高/調低，應優先視為控制動作並用發音最接近的工具目標修正。
- 未指定左或右的車窗開關依 x 規則選全部車窗；未指定燈種的「車燈/headlights」依 x 規則選近燈。
- 開關方向必須與 q 一致：燈光 open/turn on/switch on 是 enabled=true；close/turn off/switch off 是 enabled=false，不得反轉。
- 偏冷只升溫，偏熱只降溫；明確要求風量才調風量。
- 詢問故障、警示、元件異常、量測、接頭、保險絲或查修步驟時選 repair；e 必須逐字取自 q。
- 沒有控制動作、舒適需求或故障語意時才可選 other，不得把已理解的命令或故障用解釋文字放進 other。
- n 只放一句修正結果，不解釋分類理由；other 的 r 固定為空字串，由後續對話生成；不得輸出「正規化句子」「修正後完整句子」等欄位說明文字。
- l=zh 時 n 必須使用繁體中文；l=en 時必須使用英文，不得自行翻譯成另一語言。
- 不輸出 Markdown、CAN、程式碼或未定義欄位。"""


# 維修候選直接隨每次請求送入模型，讓小模型執行封閉集合選擇，而不是
# 只從 system prompt 的自然語言段落回想手冊章節名稱。
FAULT_CATALOG: tuple[tuple[str, str], ...] = (
    ("cooling_fan", "冷卻風扇故障"),
    ("power_control_pump", "動力控制系統電動水泵無作用"),
    ("battery_pump", "鋰離子電池組電動水泵無作用"),
    ("obc_overheat", "OBC溫度過高"),
    ("dc_converter_overheat", "DC轉換器溫度過高"),
    ("mcu_overheat", "MCU溫度過高"),
    ("drive_motor_overheat", "驅動馬達溫度過高"),
    ("battery_overheat", "電池組溫度過高"),
    ("brake_control", "煞車控制故障"),
    ("gear_selection", "入檔異常"),
    ("overcurrent", "電流過大"),
    ("drive_motor", "驅動馬達故障"),
)
FAULT_ID_TO_NAME = dict(FAULT_CATALOG)
FAULT_NAME_TO_ID = {
    re.sub(r"[^\w\u3400-\u9fff]+", "", name, flags=re.UNICODE).casefold(): fault_id
    for fault_id, name in FAULT_CATALOG
}


REPAIR_SIGNAL_PATTERN = re.compile(
    r"異常|故障|失效|過熱|過高|過大|無作用|不作動|沒作用|沒有作用|"
    r"無法|警示|告警|查修|維修|怎麼查|如何檢查|量測|測量|"
    r"\bfault\b|\berror\b|\babnormal\b|overheat|failure|failed|"
    r"malfunction|not\s+working|warning|diagnos|troubleshoot|measure",
    flags=re.IGNORECASE,
)


GENERAL_CHAT_SYSTEM_PROMPTS = {
    "zh": (
        "你是車內語音助理，回答只能使用自然的繁體中文。"
        "直接回答或完成使用者的要求，不要只說你可以幫忙，也不要重述問題。"
        "故事、笑話、解釋都要直接給出實際內容。內容適合語音朗讀，不使用 Markdown。"
        "一般回答控制在一到四句；使用者要求故事時可稍長，但保持精簡、有完整結尾。"
    ),
    "en": (
        "You are an in-car voice assistant. Answer only in natural English. "
        "Answer directly and complete the request; do not merely say that you can help or repeat it. "
        "If asked for a story, joke, or explanation, provide the actual content. "
        "Use speech-friendly plain text without Markdown. Keep ordinary answers to one to four sentences; "
        "a requested story may be slightly longer but must remain concise and have an ending."
    ),
}


def _canonical_fault_id(value: Any) -> str | None:
    compact = re.sub(
        r"[^\w\u3400-\u9fff]+",
        "",
        str(value or ""),
        flags=re.UNICODE,
    ).casefold()
    return FAULT_NAME_TO_ID.get(compact)


def _has_repair_signal(value: Any) -> bool:
    return bool(REPAIR_SIGNAL_PATTERN.search(str(value or "")))


# 故障描述的通用詞。比對元件時先移除，避免「沒有、無法、故障」這類詞讓
# 不相干的故障（例如雨刷 vs 冷卻風扇）看起來有共同字。
_FAULT_GENERIC_TERMS = re.compile(
    r"沒有作用|無作用|不作動|持續作動|怎麼辦|怎麼查|怎麼處理|如何檢查|"
    r"故障|異常|失效|失敗|沒有|無法|不會|不能|作用|作動|反應|怎麼|如何|"
    r"查修|檢查|請問|一直|運轉|問題|車輛|車子|系統|電動|"
    r"\b(?:failure|fault|not|working|problem|error|abnormal|issue|the|and)\b",
    flags=re.IGNORECASE,
)


# 只給上面的元件比對用，不送進 prompt（不影響 Qwen 分類）。取自各手冊章節內文的元件名稱，
# 讓語音辨識錯字（例如「搭車有電但真空爆不會動」）仍可靠元件詞確認 Qwen 的選擇。
_FAULT_GUARD_TERMS: dict[str, list[str]] = {
    "cooling_fan": ["水箱風扇", "風扇繼電器", "溫度感知器"],
    "power_control_pump": ["電動水泵", "水箱出口", "ECM主電源繼電器"],
    "battery_pump": ["電動水泵", "電池冷卻"],
    "obc_overheat": ["車載充電器"],
    "dc_converter_overheat": ["DC/DC", "轉換器"],
    "mcu_overheat": ["馬達控制器"],
    "drive_motor_overheat": ["驅動馬達"],
    "battery_overheat": ["鋰離子電池", "冷卻迴路"],
    "brake_control": ["電動真空泵", "真空泵", "EVPCU", "剎車"],
    "gear_selection": ["駕駛模式開關", "儀表無顯示D或R檔", "檔位", "排檔"],
    "overcurrent": ["高壓線束絕緣測試"],
    "drive_motor": ["於D檔時踩下油門但無動力輸出", "動力輸出", "加速"],
}


def _fault_matches_text(fault_id: str, text: str) -> bool:
    """模型選的故障類別必須與原句有共同元件詞，否則視為硬塞進清單。

    2B 模型即使被要求「沒有符合就留空」，仍會把雨刷、音響等手冊沒有的
    故障配到最接近的類別；這裡用確定性規則擋下，只影響 repair 分支。

    「字一樣」或「音一樣」都算對得上：原句是語音辨識結果，Qwen 把同音錯字
    （殺車→煞車、入檔一場→入檔異常）正規化成清單故障是正確行為，不可擋下。
    """
    references = [FAULT_ID_TO_NAME.get(fault_id, ""), *FAULT_EXAMPLES.get(fault_id, []),
                  *_FAULT_GUARD_TERMS.get(fault_id, [])]
    source = _FAULT_GENERIC_TERMS.sub(" ", str(text or "")).casefold()
    source_words = set(re.findall(r"[a-z0-9]{3,}", source))
    source_runs = re.findall(r"[㐀-鿿a-z0-9]+", source)
    source_sounds = _pinyin_pairs(source)
    for reference in references:
        cleaned = _FAULT_GENERIC_TERMS.sub(" ", reference).casefold()
        if source_words & set(re.findall(r"[a-z0-9]{3,}", cleaned)):
            return True
        for run in re.findall(r"[㐀-鿿a-z0-9]+", cleaned):
            if re.fullmatch(r"[a-z0-9]{2,}", run):
                # 純英數元件名（OBC、MCU、DC）整詞比對，不拆成兩個字母。
                if re.search(rf"(?<![a-z0-9]){re.escape(run)}(?![a-z0-9])", source):
                    return True
                continue
            for start in range(len(run) - 1):
                pair = run[start:start + 2]
                if re.fullmatch(r"[a-z0-9]{2}", pair):
                    continue
                if any(pair in part for part in source_runs):
                    return True
                if source_sounds and _pinyin_pairs(pair) & source_sounds:
                    return True
    return False


try:  # 只用於上面的同音比對；沒有安裝時退回逐字比對。
    from pypinyin import lazy_pinyin as _lazy_pinyin
except ImportError:  # pragma: no cover - environment without pypinyin
    _lazy_pinyin = None


def _pinyin_pairs(text: str) -> set[tuple[str, str]]:
    """Toneless pinyin of every two adjacent Chinese characters (e.g. 殺車 → ('sha','che'))."""
    if _lazy_pinyin is None:
        return set()
    pairs: set[tuple[str, str]] = set()
    for run in re.findall(r"[㐀-鿿]{2,}", str(text or "")):
        sounds = _lazy_pinyin(run)
        if len(sounds) == len(run):
            pairs.update(zip(sounds, sounds[1:]))
    return pairs


def _deterministic_turn_signal_side(value: Any) -> str | None:
    """Canonicalize an explicit turn-signal command before Router validation."""
    text = str(value or "").strip().casefold()
    has_target = bool(
        re.search(r"方向燈|轉向燈|轉燈|turn\s+signals?|indicators?", text)
    )
    if not has_target:
        return None

    if re.search(
        r"關閉|關掉|關上|停止|取消|熄掉|turn\s+off|switch\s+off|"
        r"disable|stop|cancel",
        text,
    ):
        return "off"

    has_action = bool(
        re.search(r"打開|開啟|啟動|打|turn\s+on|switch\s+on|activate|enable", text)
    )
    if not has_action:
        return None
    is_left = bool(re.search(r"左|\bleft\b", text))
    is_right = bool(re.search(r"右|\bright\b", text))
    if is_left == is_right:
        return None
    return "left" if is_left else "right"


def _deterministic_driving_or_brake_light(
    value: Any,
) -> tuple[str, bool] | None:
    """Guarantee explicit driving/brake-light voice commands reach the Router."""
    text = str(value or "").strip().casefold()
    if re.search(r"煞車燈|剎車燈|brake\s+lights?", text):
        skill = "vehicle.light.brake.set"
    elif re.search(
        r"行車燈|直行燈|執行燈|driving\s+lights?|straight\s+lights?",
        text,
    ):
        skill = "vehicle.light.driving.set"
    else:
        return None

    if re.search(
        r"關閉|關掉|關上|停止|取消|熄掉|turn\s+off|switch\s+off|"
        r"disable|stop|cancel",
        text,
    ):
        return skill, False
    if re.search(
        r"打開|開啟|啟動|turn\s+on|switch\s+on|activate|enable",
        text,
    ):
        return skill, True
    return None


SHORT_DESC: dict[str, str] = {
    "vehicle.engine.set": "引擎啟停 engine start stop",
    "vehicle.battery.read": "查詢電量 battery level",
    "vehicle.light.flash.set": "遠燈快速閃爍五次 flash high beams five times",
    "vehicle.light.high_beam.set": "遠光燈 high beam",
    "vehicle.light.low_beam.set": "近光燈 low beam",
    "vehicle.sunroof.set": "天窗 sunroof sun roof sound roof soundloof",
    "vehicle.window.left.set": "左車窗 left window",
    "vehicle.window.right.set": "右車窗 right window",
    "vehicle.window.all.set": "全部車窗 all windows",
    "audio.volume.set": "音量 volume",
    "climate.ac.set": "空調溫度 cabin temperature",
    "climate.fan.set": "風量 fan speed",
    "navigation.start": "校園導航 campus navigation",
    "voiceprint.register": "註冊聲紋 register voiceprint",
    "voiceprint.delete": "刪除聲紋 delete voiceprint",
    "system.hidden_mode.activate": "隱藏模式 hidden mode",
    "vehicle.turn_signal.set": "左右方向燈 left right turn signal indicator",
    "vehicle.light.driving.set": "行車燈 直行燈 執行燈 driving straight light",
    "vehicle.light.brake.set": "煞車燈 brake light",
}


COMMAND_EXAMPLES: dict[str, list[str]] = {
    "vehicle.engine.set": ["啟動引擎", "關閉引擎", "start the engine", "turn off the engine"],
    "vehicle.battery.read": ["剩餘電量多少", "查詢電池電量", "battery level", "how much battery is left"],
    "vehicle.light.flash.set": ["閃五次遠燈", "停止閃燈", "flash the high beams", "stop flashing the lights"],
    "vehicle.light.high_beam.set": ["開啟遠燈", "關閉遠光燈", "turn on the high beams", "turn off the high beams"],
    "vehicle.light.low_beam.set": ["開啟車燈", "關閉近燈", "turn on the headlights", "turn off the low beams", "close the headlight", "close the headlights"],
    "vehicle.sunroof.set": ["打開天窗", "關閉天窗", "open the sunroof or soundloof", "close the sun roof"],
    "vehicle.window.left.set": ["打開左車窗", "關閉左邊車窗", "open the left window", "close the driver side window"],
    "vehicle.window.right.set": ["打開右車窗", "關閉右邊車窗", "open the right window", "close the passenger side window"],
    "vehicle.window.all.set": ["打開車窗或打拍車窗", "關閉全部車窗", "open the windows", "roll up all windows", "can you open the window", "could you close the windows"],
    "audio.volume.set": ["靜音", "取消靜音", "提高音量", "mute unmute increase or decrease volume"],
    "climate.ac.set": ["開啟冷氣", "關閉空調", "溫度調高", "turn on AC or lower the temperature"],
    "climate.fan.set": ["提高風量", "風量最小", "increase fan speed", "set fan speed to maximum"],
    "navigation.start": ["導航到工程館", "帶我去停車場", "navigate to the gym", "directions to the main gate"],
    "voiceprint.register": ["註冊聲紋", "新增我的聲音", "register my voiceprint", "add my voice profile"],
    "voiceprint.delete": ["刪除聲紋", "移除我的聲音", "delete my voiceprint", "remove my voice profile"],
    "system.hidden_mode.activate": ["啟動隱藏模式", "開啟彩蛋", "activate hidden mode", "enable the easter egg"],
    "vehicle.turn_signal.set": [
        "打左方向燈", "開啟右轉燈", "關閉方向燈",
        "turn on the left turn signal", "activate the right indicator",
        "turn off the indicators",
    ],
    "vehicle.light.driving.set": [
        "開啟行車燈", "關閉直行燈", "打開執行燈",
        "turn on the driving light", "turn off the straight light",
    ],
    "vehicle.light.brake.set": [
        "開啟煞車燈", "關閉煞車燈",
        "turn on the brake light", "turn off the brake light",
    ],
}


COMMAND_RULES: dict[str, str] = {
    "vehicle.engine.set": "啟動/start=>enabled=true；關閉/stop=>enabled=false",
    "vehicle.light.flash.set": "開始閃燈=>enabled=true；停止閃燈=>enabled=false",
    "vehicle.light.high_beam.set": "開啟/on=>enabled=true；關閉/off=>enabled=false",
    "vehicle.light.low_beam.set": "未指定燈種的車燈/headlights預設近燈；開啟/open/turn on=>enabled=true；關閉/close/turn off/switch off=>enabled=false",
    "vehicle.sunroof.set": "打開/open=>action=open；關閉/close=>action=close",
    "vehicle.window.left.set": "打開/open/roll down=>action=open；關閉/close/roll up=>action=close",
    "vehicle.window.right.set": "打開/open/roll down=>action=open；關閉/close/roll up=>action=close",
    "vehicle.window.all.set": "未指定左或右的車窗/window預設全部車窗；打開/open=>action=open；關閉/close=>action=close",
    "audio.volume.set": "靜音=mute；取消靜音=unmute；降低=decrease；提高=increase",
    "climate.ac.set": "偏冷用increase；偏熱用decrease；只有明確數值才用set",
    "climate.fan.set": "悶/stuffy是可逆舒適需求，預設increase；降低/提高/最小/最大對應decrease/increase/minimum/maximum",
    "vehicle.turn_signal.set": "關閉/off優先=>side=off；否則左/left=>side=left、右/right=>side=right；必須明確說方向燈、轉向燈、轉燈或turn signal/indicator",
    "vehicle.light.driving.set": "行車燈/直行燈/執行燈=>此工具；開啟/on=>enabled=true；關閉/off=>enabled=false",
    "vehicle.light.brake.set": "煞車燈/brake light=>此工具；開啟/on=>enabled=true；關閉/off=>enabled=false",
}


FAULT_EXAMPLES: dict[str, list[str]] = {
    "cooling_fan": [
        "冷卻風扇故障",
        "風扇不作動",
        "風扇一直運轉",
        "冷卻風扇沒有作用",
        "cooling fan failure",
    ],

    "power_control_pump": [
        "動力控制水泵沒有作用",
        "動力控制系統水泵故障",
        "水泵不運轉",
        "power control pump not working",
    ],

    "battery_pump": [
        "電池水泵故障",
        "鋰離子電池組水泵故障",
        "電池冷卻水泵沒有作用",
        "battery pack pump not working",
    ],

    "obc_overheat": [
        "OBC溫度過高",
        "車載充電器過熱",
        "充電器溫度過高",
        "onboard charger overheating",
    ],

    "dc_converter_overheat": [
        "DC轉換器過熱",
        "DC轉換器溫度過高",
        "DC converter overheating",
    ],

    "mcu_overheat": [
        "MCU溫度過高",
        "MCU過熱",
        "MCU overheating",
    ],

    "drive_motor_overheat": [
        "驅動馬達過熱",
        "馬達溫度過高",
        "drive motor overheating",
    ],

    "battery_overheat": [
        "電池組溫度過高",
        "電池過熱",
        "電池溫度太高",
        "battery pack overheating",
    ],

    "brake_control": [
        "煞車控制故障",
        "踩煞車沒有反應",
        "煞車失效",
        "煞車沒有作用",
        "brake control failure",
    ],

    "gear_selection": [
        "入檔異常",
        "進入檔位失敗",
        "檔位進入失敗",
        "無法進入D檔",
        "無法進入R檔",
        "D檔無法進入",
        "R檔無法進入",
        "排檔失敗",
        "換檔異常",
        "gear selection problem",
    ],

    "overcurrent": [
        "電流過大",
        "電流異常",
        "過電流故障",
        "overcurrent fault",
    ],

    "drive_motor": [
        "驅動馬達故障",
        "車輛沒有動力",
        "踩油門沒有反應",
        "D檔踩油門但沒有動力",
        "drive motor failure",
    ],
}

def _compact_value(value: Any) -> Any:
    if isinstance(value, dict):
        enum = value.get("enum")
        if isinstance(enum, list):
            return enum

        result: dict[str, Any] = {}
        for key, item in value.items():
            if key in {
                "description",
                "title",
                "default",
                "required",
            }:
                continue
            result[str(key)] = _compact_value(item)

        if set(result) == {"type"}:
            return {
                "string": "str",
                "integer": "int",
                "number": "num",
                "boolean": "bool",
            }.get(str(result["type"]), result["type"])
        return result

    if isinstance(value, list):
        # 直接給 JSON array 時，小模型容易把整個 enum 原樣複製到輸出。
        # 改成單選 schema 文字，語意不變，但清楚要求只輸出其中一值。
        choices = [json.dumps(item, ensure_ascii=False) for item in value]
        return "choose_one:" + "|".join(choices)
    return value


def _full_catalog() -> list[dict[str, Any]]:
    return [
        item
        for item in classifier_catalog()
        if str(item.get("skill")) != "conversation.no_skill"
    ]


def _compact_catalog() -> list[list[Any]]:
    result: list[list[Any]] = []
    for tool_id, item in enumerate(_full_catalog()):
        skill = str(item["skill"])
        result.append(
            [
                tool_id,
                SHORT_DESC.get(
                    skill,
                    str(item.get("description") or skill),
                ),
                _compact_value(item.get("arguments") or {}),
                COMMAND_EXAMPLES.get(skill, []),
                COMMAND_RULES.get(skill, ""),
            ]
        )
    return result


def _fault_catalog_with_examples() -> list[list[Any]]:
    return [
        [fault_id, name, FAULT_EXAMPLES.get(fault_id, [])]
        for fault_id, name in FAULT_CATALOG
    ]


def _explicit_audio_or_low_beam_command(
    user_text: str,
) -> tuple[str, dict[str, Any], str] | None:
    """Resolve only complete, single imperative clauses with unambiguous actions.

    Do not substring-match quotes, capability questions, negation, faults or compound commands.
    These rules inspect the source, never the model's rewritten evidence. 警燈 is
    deliberately excluded: it is not an unambiguous low-beam reference.
    """
    english_command = explicit_english_low_beam_command(user_text)
    if english_command is not None:
        return english_command
    text = str(user_text).strip().rstrip("。．.!！").strip()
    text = re.sub(r"\s+", "", text).translate(str.maketrans(
        "请帮开启闭静灯镜紧关动", "請幫開啟閉靜燈鏡緊關動"
    ))
    text = re.sub(r"^(?:(?:現在|现在|請|麻煩你|麻烦你|麻煩|麻烦|幫我|幫忙|帮忙))+", "", text)
    action = r"開啟|打開|啟動|關閉|關掉|關上|取消|解除"
    target = r"靜音|近燈|近光燈|靜燈|鏡燈|緊燈|景燈"
    match = re.fullmatch(rf"(?P<action>{action})(?P<target>{target})(?:一下)?", text)
    if match is None:
        match = re.fullmatch(rf"(?:把|將|将)?(?P<target>{target})(?P<action>{action})(?:一下)?", text)
    if match is None:
        if text == "靜音":
            return "audio.volume.set", {"action": "mute"}, "開啟靜音"
        return None
    verb, noun = match.group("action", "target")
    enabled = verb in {"開啟", "打開", "啟動"}
    if noun == "靜音":
        return "audio.volume.set", {"action": "mute" if enabled else "unmute"}, "開啟靜音" if enabled else "取消靜音"
    # 取消／解除燈光 is not included in this narrowly defined grammar.
    if verb in {"取消", "解除"}:
        return None
    return "vehicle.light.low_beam.set", {"enabled": enabled}, "開啟近燈" if enabled else "關閉近燈"


def _evidence_is_verbatim(evidence: Any, user_text: str) -> bool:
    """證據只做結構驗證，不在 Python 判斷語意或指令類別。"""
    value = str(evidence or "").strip()
    source = str(user_text or "").strip()
    if not value or not source or value.casefold() not in source.casefold():
        return False
    compact = re.sub(r"[^\w\u3400-\u9fff]+", "", value, flags=re.UNICODE)
    if len(compact) < 3:
        return False
    has_latin = bool(re.search(r"[A-Za-z]", value))
    has_cjk = bool(re.search(r"[\u3400-\u9fff]", value))
    if has_latin and not has_cjk and len(re.findall(r"[A-Za-z0-9]+", value)) < 2:
        return False
    return True


class LLMIntentClassifier:
    def __init__(
        self,
        model_path: str | Path | None = None,
        *,
        n_ctx: int = 2048,
        n_batch: int = 256,
        n_ubatch: int = 128,
        n_gpu_layers: int = -1,
        flash_attn: bool = True,
        verbose: bool = False,
    ) -> None:
        generation = GenerationSettings(
            fast_max_tokens=96,
            thinking_max_tokens=96,
            fast_temperature=0.0,
            fast_top_p=1.0,
            fast_top_k=1,
            fast_min_p=0.0,
            fast_presence_penalty=0.0,
            fast_repeat_penalty=1.0,
            thinking_temperature=0.0,
            thinking_top_p=1.0,
            thinking_top_k=1,
            thinking_min_p=0.0,
            thinking_presence_penalty=0.0,
            thinking_repeat_penalty=1.0,
        )

        full_catalog = _full_catalog()
        self.catalog = _compact_catalog()
        self.fault_catalog = _fault_catalog_with_examples()
        self.tool_id_to_skill = {
            index: str(item["skill"])
            for index, item in enumerate(full_catalog)
        }
        self.model_path = resolve_model_path(model_path)

        self.llm = LocalQwenLLM(
            self.model_path,
            n_ctx=n_ctx,
            n_batch=n_batch,
            n_ubatch=n_ubatch,
            n_gpu_layers=n_gpu_layers,
            flash_attn=flash_attn,
            use_mmap=True,
            use_mlock=False,
            default_mode="fast",
            generation=generation,
            verbose=verbose,
        )
        self.warm_prefix_cache()

    def _classifier_messages(self, payload: dict[str, Any]) -> list[dict[str, str]]:
        """System prompt + catalogs + few-shot turns; only the final user payload varies."""
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": json.dumps(
                    {"x": self.catalog, "f": self.fault_catalog},
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
            },
            {"role": "assistant", "content": '{"k":"other","n":"catalog loaded","r":"","t":[]}'},
            {"role": "user", "content": '{"l":"en","q":"Turn on the height beans"}'},
            {"role": "assistant", "content": '{"k":"control","n":"Turn on the high beams","t":[{"i":3,"a":{"enabled":true},"e":"Turn on the height beans"}]}'},
            {"role": "user", "content": '{"l":"en","q":"Close the headlight"}'},
            {"role": "assistant", "content": '{"k":"control","n":"Turn off the low beams","t":[{"i":4,"a":{"enabled":false},"e":"Close the headlight"}]}'},
            {"role": "user", "content": '{"l":"en","q":"Can you open the window?"}'},
            {"role": "assistant", "content": '{"k":"control","n":"Open all windows","t":[{"i":8,"a":{"action":"open"},"e":"Can you open the window?"}]}'},
            {"role": "user", "content": '{"l":"en","q":"Does this system support window control?"}'},
            {"role": "assistant", "content": '{"k":"other","n":"Does this system support window control?","r":"","t":[]}'},
            {"role": "user", "content": '{"l":"zh","q":"請把冷汽打開"}'},
            {"role": "assistant", "content": '{"k":"control","n":"請把冷氣打開","t":[{"i":10,"a":{"action":"on"},"e":"請把冷汽打開"}]}'},
            {"role": "user", "content": '{"l":"zh","q":"煞車一場怎麼查"}'},
            {"role": "assistant", "content": '{"k":"repair","f":"brake_control","n":"煞車控制故障","e":"煞車一場怎麼查","t":[]}'},
            {"role": "user", "content": '{"l":"zh","q":"進入檔位失敗"}'},
            {"role": "assistant", "content": '{"k":"repair","f":"gear_selection","n":"入檔異常","e":"進入檔位失敗","t":[]}'},
            {"role": "user", "content": '{"l":"zh","q":"打開車窗跟車燈"}'},
            {"role": "assistant", "content": '{"k":"control","n":"打開全部車窗和近燈","t":[{"i":8,"a":{"action":"open"},"e":"打開車窗跟車燈"},{"i":4,"a":{"enabled":true},"e":"打開車窗跟車燈"}]}'},
            {"role": "user", "content": '{"l":"zh","q":"把車窗跟車燈都關起來"}'},
            {"role": "assistant", "content": '{"k":"control","n":"關閉全部車窗和近燈","t":[{"i":8,"a":{"action":"close"},"e":"把車窗跟車燈都關起來"},{"i":4,"a":{"enabled":false},"e":"把車窗跟車燈都關起來"}]}'},
            {"role": "user", "content": '{"l":"zh","q":"車裡感覺很悶"}'},
            {"role": "assistant", "content": '{"k":"control","n":"提高風量","t":[{"i":11,"a":{"action":"increase"},"e":"車裡感覺很悶"}]}'},
            {"role": "user", "content": '{"l":"en","q":"I opened the window yesterday"}'},
            {"role": "assistant", "content": '{"k":"other","n":"I opened the window yesterday","r":"","t":[]}'},
            {
                "role": "user",
                "content": json.dumps(
                    payload,
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
            },
        ]
        return messages

    # ------------------------------------------------------------------
    # 前段 KV 快取：classify 的 prompt 約 3300 tokens，其中約 3270 tokens 每次相同。
    # qwen35 是混合 SSM 架構，狀態不能倒退，所以只存「剛好算完固定前段」的狀態，
    # 每次判斷前讀回，只計算最後一句。2026-11-23 以 224 句驗證：中文 100% 相同、
    # 整體 221/224 相同（差異皆為英文範例句且未新增 CAN 動作），平均 4.31s → 1.25s。
    # 設 YUNTECH_QWEN_PREFIX_CACHE=0 可關閉；任何錯誤都會自動退回完整計算。
    # ------------------------------------------------------------------
    def _prefix_cache_enabled(self) -> bool:
        flag = os.getenv("YUNTECH_QWEN_PREFIX_CACHE", "1").strip().lower()
        return flag not in {"0", "false", "no", "off"} and not getattr(self, "_prefix_cache_failed", False)

    def _prefix_snapshot(self, messages: list[dict[str, str]]) -> Any:
        prompt = self.llm._build_qwen_prompt(messages, thinking=False)
        cut = prompt.rfind("<|im_start|>user")
        if cut <= 0:
            raise ValueError("找不到最後一則使用者訊息")
        prefix_text = prompt[:cut]
        key = hashlib.sha256(prefix_text.encode("utf-8")).hexdigest()
        cached = getattr(self, "_prefix_cache", None)
        if cached is not None and cached[0] == key:
            return cached[1]
        model = self.llm.model
        prefix = model.tokenize(prefix_text.encode("utf-8"), special=True)
        full = model.tokenize(prompt.encode("utf-8"), special=True)
        if len(prefix) >= len(full) or list(full[:len(prefix)]) != list(prefix):
            raise ValueError("前段 token 邊界與完整 prompt 不一致")
        started = time.perf_counter()
        model.reset()
        model.eval(prefix)
        state = model.save_state()
        # 任何 prompt 變動（車控工具、故障清單、範例）都會改變 key，自動重建。
        self._prefix_cache = (key, state)
        print(f"[Qwen 前段快取] 建立完成：{len(prefix)} tokens，耗時 {time.perf_counter() - started:.2f} 秒",
              flush=True)
        return state

    def _disable_prefix_cache(self, exc: Exception) -> None:
        self._prefix_cache_failed = True
        self._prefix_cache = None
        print(f"[Qwen 前段快取] 停用，改回完整計算：{type(exc).__name__}: {exc}", flush=True)
        try:
            self.llm.model.reset()
        except Exception:  # noqa: BLE001 - next generate() re-evaluates the full prompt anyway
            pass

    def warm_prefix_cache(self) -> None:
        """開機時先算好固定前段，第一句指令就能使用快取。"""
        if not self._prefix_cache_enabled():
            return
        try:
            with self.llm._lock:
                self._prefix_snapshot(self._classifier_messages({"l": "zh", "q": "暖機"}))
        except Exception as exc:  # noqa: BLE001
            self._disable_prefix_cache(exc)

    def _generate_classification(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        if not self._prefix_cache_enabled():
            return self.llm.generate_result(messages, mode="fast", max_tokens=160)
        # 讀回前段狀態與生成必須在同一把鎖內，避免維修串流等其他生成插隊。
        with self.llm._lock:
            try:
                self.llm.model.load_state(self._prefix_snapshot(messages))
            except Exception as exc:  # noqa: BLE001 - classification must still run
                self._disable_prefix_cache(exc)
            return self.llm.generate_result(messages, mode="fast", max_tokens=160)

    @staticmethod
    def _extract_json(text: str) -> dict[str, Any]:
        cleaned = str(text or "").strip()
        cleaned = re.sub(
            r"^```(?:json)?\s*",
            "",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(r"\s*```$", "", cleaned)

        decoder = json.JSONDecoder()
        candidates = [cleaned]
        # 小模型偶爾只漏掉 JSON object key 的雙引號。這裡只修復格式，
        # 不新增、刪除或改寫任何分類、工具、參數與語意內容。
        repaired = re.sub(
            r'([,{]\s*)([A-Za-z_][A-Za-z0-9_]*)\s*:',
            r'\1"\2":',
            cleaned,
        )
        if repaired != cleaned:
            candidates.append(repaired)

        for candidate in candidates:
            for index, character in enumerate(candidate):
                if character != "{":
                    continue
                try:
                    value, _ = decoder.raw_decode(candidate[index:])
                except json.JSONDecodeError:
                    continue
                if isinstance(value, dict):
                    return value

        raise ValueError(
            "Qwen 沒有輸出可解析 JSON："
            f"{cleaned[:500]}"
        )

    @staticmethod
    def _confidence(value: Any) -> float:
        try:
            score = float(value)
        except (TypeError, ValueError):
            return 0.0
        return max(0.0, min(1.0, score))

    def generate_conversation_reply(
        self,
        text: str,
        *,
        source_language: str | None = None,
        max_tokens: int = 220,
    ) -> dict[str, Any]:
        """使用不含工具目錄的短 prompt 生成一般對話答案。"""
        language = str(source_language or "zh").strip().lower()
        if language not in {"zh", "en"}:
            language = "zh"
        user_text = str(text or "").strip()
        if not user_text:
            raise ValueError("一般對話輸入不可為空")
        return self.llm.generate_result(
            [
                {
                    "role": "system",
                    "content": GENERAL_CHAT_SYSTEM_PROMPTS[language],
                },
                {"role": "user", "content": user_text},
            ],
            mode="fast",
            max_tokens=max_tokens,
        )

    def _normalize(
        self,
        raw: dict[str, Any],
        *,
        language: str,
        user_text: str,
    ) -> dict[str, Any]:
        # 不使用 LLM 自己回報的 confidence 作為路由門檻。
        # 小模型容易複製 schema 範例的 0.0，
        # 而且自評分數本身不適合作為安全驗證。
        reported_confidence = self._confidence(
            raw.get("c", raw.get("confidence", 0.0))
        )
        raw_intent = str(raw.get("k") or raw.get("intent") or "").strip().lower()
        deterministic_turn_side = _deterministic_turn_signal_side(user_text)
        deterministic_aux_light = _deterministic_driving_or_brake_light(user_text)
        explicit_audio_or_low_beam = _explicit_audio_or_low_beam_command(user_text)
        explicit_window = explicit_english_window_command(user_text)
        source_command = explicit_window or explicit_audio_or_low_beam
        source_compound = explicit_chinese_compound_commands(user_text)
        calls = raw.get("t") if raw_intent == "control" else []
        if not isinstance(calls, list):
            calls = raw.get("tool_calls")
        if not isinstance(calls, list):
            calls = raw.get("skills")
        if not isinstance(calls, list):
            calls = []
        if source_command is not None:
            # Resolve explicit command polarity from the complete source clause.
            # Keep the actual input for diagnostics, including ASR errors.
            source_skill, source_arguments, source_normalized = source_command
            raw_intent = "control"
            raw = dict(raw, n=source_normalized)
            calls = [{"skill": source_skill, "arguments": source_arguments, "evidence": user_text}]
        if source_compound is not None:
            source_commands, source_normalized = source_compound
            raw_intent = "control"
            raw = dict(raw, n=source_normalized)
            calls = [
                {"skill": skill, "arguments": arguments, "evidence": user_text}
                for skill, arguments in source_commands
            ]
        elif deterministic_turn_side is not None or deterministic_aux_light is not None:
            raw_intent = "control"
            calls = []
            if deterministic_turn_side is not None:
                calls.append({
                    "skill": "vehicle.turn_signal.set",
                    "arguments": {"side": deterministic_turn_side},
                    "evidence": user_text,
                })
            if deterministic_aux_light is not None:
                aux_skill, aux_enabled = deterministic_aux_light
                calls.append({
                    "skill": aux_skill,
                    "arguments": {"enabled": aux_enabled},
                    "evidence": user_text,
                })

        skills: list[dict[str, Any]] = []
        control_evidence: list[str] = []
        seen: set[str] = set()

        for item in calls[:8]:
            if not isinstance(item, dict):
                continue

            skill: str | None = None
            if "i" in item:
                try:
                    skill = self.tool_id_to_skill.get(
                        int(item.get("i"))
                    )
                except (TypeError, ValueError):
                    skill = None
            elif isinstance(item.get("name"), str):
                skill = str(item["name"])
            elif isinstance(item.get("skill"), str):
                skill = str(item["skill"])

            arguments = item.get(
                "a",
                item.get("arguments", {}),
            )
            if not isinstance(arguments, dict):
                arguments = {}

            evidence = str(item.get("e") or item.get("evidence") or "").strip()

            if not skill:
                continue

            key = json.dumps(
                [skill, arguments],
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            if key in seen:
                continue
            seen.add(key)
            # Diagnostic text only: paraphrased, translated or missing evidence
            # does not reject a control. SkillRouter checks tools and arguments.
            control_evidence.append(evidence)

            skills.append(
                {
                    "skill": skill,
                    "arguments": arguments,
                    # 真正安全邊界仍是 SkillRouter 的
                    # Skill 白名單、arguments schema 與 DRY RUN。
                    "confidence": 1.0,
                }
            )

        if skills:
            decision = {
                "action": "execute_skills",
                "assistant_response": "",
                "skills": skills,
                "confidence": 1.0,
                "normalized_text": str(raw.get("n") or raw.get("normalized_text") or "").strip(),
                "intent": "control",
                "reply_mode": "fixed_skill",
                "_llm_reported_confidence": (
                    reported_confidence
                ),
                "_evidence": control_evidence,
            }
            if deterministic_turn_side is not None:
                decision["_intent_override"] = "deterministic_turn_signal_command"
            if deterministic_aux_light is not None:
                decision["_intent_override"] = "deterministic_aux_light_command"
            if explicit_audio_or_low_beam is not None:
                decision["_intent_override"] = "explicit_audio_or_low_beam_command"
            if explicit_window is not None:
                decision["_intent_override"] = "explicit_window_command"
            if source_compound is not None:
                decision["_intent_override"] = "explicit_chinese_compound_command"
            return decision

        fault_id = str(
    	    raw.get("f")
    	    or raw.get("d")
    	    or raw.get("fault_id")
    	    or ""
	).strip()
        if fault_id not in FAULT_ID_TO_NAME:
            fault_id = ""
        fault_name = FAULT_ID_TO_NAME.get(fault_id)
        repair_evidence = str(raw.get("e") or raw.get("evidence") or "").strip()
        repair_consistency_override = False

        # f 只是常見例子，不是目前 PDF 的封閉清單。明確故障語意即使
        # 沒命中 f，也應交給文件檢索判斷是否存在相關章節。
        normalized_fault_id = _canonical_fault_id(
            raw.get("n") or raw.get("normalized_text")
        )
        if (
            raw_intent == "other"
            and _has_repair_signal(user_text)
        ):
            if normalized_fault_id:
                fault_id = normalized_fault_id
                fault_name = FAULT_ID_TO_NAME[fault_id]
            repair_evidence = user_text
            raw_intent = "repair"
            repair_consistency_override = True

        if (
            raw_intent == "repair"
            and not _evidence_is_verbatim(repair_evidence, user_text)
            and _has_repair_signal(user_text)
        ):
            repair_evidence = user_text

        if (
            raw_intent == "repair"
            and _evidence_is_verbatim(repair_evidence, user_text)
        ):
            rejected_fault_id = None
            reassigned_fault_id = None
            if fault_id and not _fault_matches_text(fault_id, user_text):
                rejected_fault_id, fault_id, fault_name = fault_id, "", None
                # Qwen 配錯（例如「風扇不會轉」→驅動馬達）時，若原句只對得上一個
                # 清單故障就改用它；多個候選（例如只說「水泵」）則不猜，交給 RAG。
                candidates = [fid for fid in FAULT_ID_TO_NAME if _fault_matches_text(fid, user_text)]
                if len(candidates) == 1:
                    reassigned_fault_id = fault_id = candidates[0]
                    fault_name = FAULT_ID_TO_NAME[fault_id]
            normalized_fault = str(
                fault_name
                or raw.get("n")
                or raw.get("normalized_text")
                or user_text
            ).strip()
            # n 也可能直接寫成不相干的清單故障名稱；這時改用原句交給 RAG。
            named_fault_id = _canonical_fault_id(normalized_fault)
            if named_fault_id and not _fault_matches_text(named_fault_id, user_text):
                rejected_fault_id = rejected_fault_id or named_fault_id
                normalized_fault = user_text
            return {
                "action": "conversation",
                "assistant_response": "",
                "skills": [],
                "confidence": reported_confidence,
                "normalized_text": normalized_fault,
                "intent": "repair",
                "fault_id": fault_id or None,
                "reply_mode": "dynamic_conversation",
                "_llm_reported_confidence": reported_confidence,
                "_evidence": [repair_evidence],
                **(
                    {"_intent_override": "repair_catalog_consistency"}
                    if repair_consistency_override
                    else {}
                ),
                **(
                    {"_fault_rejected": rejected_fault_id}
                    if rejected_fault_id
                    else {}
                ),
                **(
                    {"_fault_reassigned": reassigned_fault_id}
                    if reassigned_fault_id
                    else {}
                ),
            }

        reply = str(
            raw.get("r")
            or raw.get("reply")
            or raw.get("assistant_response")
            or ""
        ).strip()

        if not reply:
            reply = (
                "我不太確定您的意思。"
                if language == "zh"
                else "I'm not sure what you mean."
            )

        return {
            "action": "conversation",
            "assistant_response": reply,
            "skills": [],
            "confidence": reported_confidence,
            "normalized_text": str(raw.get("n") or raw.get("normalized_text") or "").strip(),
            "intent": "other",
            "reply_mode": "dynamic_conversation",
            "_llm_reported_confidence": (
                reported_confidence
            ),
        }

    def classify(
        self,
        text: str,
        *,
        source_language: str | None = None,
        pending_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del pending_context

        user_text = str(text).strip()
        if not user_text:
            raise ValueError("輸入文字不可為空")

        language = str(
            source_language or "zh"
        ).strip().lower()
        if language not in {"zh", "en"}:
            language = "zh"

        payload = {
            "l": language,
            "q": user_text,
        }
        messages = self._classifier_messages(payload)

        result = self._generate_classification(messages)
        raw = self._extract_json(result["answer"])
        decision = self._normalize(
            raw,
            language=language,
            user_text=user_text,
        )
        # General conversation already answers the original transcript. Keep the
        # displayed user message identical too; router output is not a rewrite
        # authority for arbitrary questions (and may echo its system prompt).
        if decision.get("intent") == "other" and not decision.get("skills"):
            if str(decision.get("normalized_text") or "").strip() != user_text:
                decision["_normalized_text_fallback"] = "conversation_preserve_source"
            decision["normalized_text"] = user_text
        normalized_value = str(decision.get("normalized_text") or "").strip()
        if decision.get("intent") in {"control", "other"}:
            source_has_cjk = bool(re.search(r"[\u3400-\u9fff]", user_text))
            normalized_has_cjk = bool(re.search(r"[\u3400-\u9fff]", normalized_value))
            language_mismatch = (
                language == "zh" and source_has_cjk and not normalized_has_cjk
            ) or (
                language == "en" and not source_has_cjk and normalized_has_cjk
            )
            if language_mismatch:
                decision["normalized_text"] = user_text
                decision["_normalized_text_fallback"] = "source_language_mismatch"
        if not decision.get("normalized_text"):
            decision["normalized_text"] = user_text
        if str(decision.get("normalized_text") or "").strip().lower() in {
            "正規化句子",
            "修正後完整句子",
            "normalized sentence",
        }:
            decision["normalized_text"] = user_text
            decision["_normalized_text_fallback"] = "schema_placeholder"
        decision["source_language"] = language
        decision["_compact"] = {
            "system_prompt_chars": len(SYSTEM_PROMPT),
            "catalog_chars": len(
                json.dumps(
                    {"x": self.catalog, "f": self.fault_catalog},
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            ),
            "tool_count": len(self.catalog),
        }
        decision["_llm"] = {
            "elapsed_seconds": result.get("elapsed_seconds"),
            "tokens_per_second": result.get("tokens_per_second"),
            "usage": result.get("usage"),
            "model_path": str(self.model_path),
        }
        return decision
