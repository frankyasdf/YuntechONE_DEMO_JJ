#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
skill_registry.py

YuntechONE 舊 BERT label → 新 Qwen Skill 的唯一白名單。

重要：
1. 此檔只描述「允許的 Skill 與舊系統對照」，不會送出 CAN。
2. Qwen 只能選擇這裡定義的 Skill 與參數。
3. legacy_enabled=False 代表舊 demov4.2.py 原本就停用或沒有實作，
   Skill Router 必須拒絕執行。
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any, Literal


ExecutionKind = Literal[
    "none",
    "dashboard",
    "can",
    "query",
    "navigation",
    "voiceprint",
    "special",
]


@dataclass(frozen=True)
class LegacyRoute:
    label: int
    command_code: str
    legacy_name: str
    skill: str
    arguments: dict[str, Any]
    execution_kind: ExecutionKind
    legacy_enabled: bool
    executor: str | None = None
    requires_voiceprint: bool = False
    requires_confirmation: bool = False
    notes: str = ""
    can_preview: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


SKILL_SCHEMAS: dict[str, dict[str, Any]] = {
    "conversation.no_skill": {
        "description": "不是車輛控制、導航或聲紋指令。",
        "arguments": {},
    },
    "vehicle.engine.set": {
        "description": "啟動或關閉舊系統的引擎／黑畫面狀態。",
        "arguments": {"enabled": [True, False]},
    },
    "vehicle.battery.read": {
        "description": "查詢剩餘電量。",
        "arguments": {},
    },
    "vehicle.light.flash.set": {
        "description": "讓遠燈快速閃爍五次；enabled=false 僅停止燈光。",
        "arguments": {"enabled": [True, False]},
    },
    "vehicle.light.high_beam.set": {
        "description": "開啟或關閉遠燈。",
        "arguments": {"enabled": [True, False]},
    },
    "vehicle.light.low_beam.set": {
        "description": "開啟或關閉近燈。",
        "arguments": {"enabled": [True, False]},
    },
    "vehicle.sunroof.set": {
        "description": "控制天窗。open/close 是舊版有效功能；up/down 舊版停用。",
        "arguments": {"action": ["open", "close", "up", "down"]},
    },
    "vehicle.window.left.set": {
        "description": "控制左側車窗。open/close 是舊版有效功能；up/down 舊版停用。",
        "arguments": {"action": ["open", "close", "up", "down"]},
    },
    "vehicle.window.right.set": {
        "description": "控制右側車窗。open/close 是舊版有效功能；up/down 舊版停用。",
        "arguments": {"action": ["open", "close", "up", "down"]},
    },
    "vehicle.window.all.set": {
        "description": "控制全部車窗。open/close 是舊版有效功能；up/down 舊版停用。",
        "arguments": {"action": ["open", "close", "up", "down"]},
    },
    "audio.volume.set": {
        "description": "靜音、取消靜音、降低或提高音量。",
        "arguments": {
            "action": ["mute", "unmute", "decrease", "increase"]
        },
    },
    "climate.ac.set": {
        "description": "關閉、開啟、降低、提高或設定空調溫度。",
        "arguments": {
            "action": ["off", "on", "decrease", "increase", "set"]
        },
    },
    "climate.fan.set": {
        "description": "降低、提高、最小或最大風量。",
        "arguments": {
            "action": ["decrease", "increase", "minimum", "maximum"]
        },
    },
    "navigation.start": {
        "description": "啟動校園導航；原流程會再詢問使用者確認。",
        "arguments": {
            "destination": [
                "gate",
                "engineering_hall",
                "gym",
                "activity_center",
                "design",
                "humanities",
                "management",
                "yuntai_hall",
                "parking",
            ]
        },
    },
    "voiceprint.register": {
        "description": "啟動聲紋註冊流程。",
        "arguments": {},
    },
    "voiceprint.delete": {
        "description": "啟動聲紋刪除流程。",
        "arguments": {},
    },
    "system.hidden_mode.activate": {
        "description": "啟動舊版隱藏模式／彩蛋。",
        "arguments": {},
    },
    "vehicle.turn_signal.set": {
        "description": "啟動左／右方向燈，或關閉方向燈。",
        "arguments": {"side": ["left", "right", "off"]},
    },
    "vehicle.light.driving.set": {
        "description": "開啟或關閉行車／直行燈。",
        "arguments": {"enabled": [True, False]},
    },
    "vehicle.light.brake.set": {
        "description": "開啟或關閉煞車燈。",
        "arguments": {"enabled": [True, False]},
    },
}


def _can(
    can_id: int,
    data: list[int],
    *,
    is_extended_id: bool,
) -> dict[str, Any]:
    return {
        "can_id": f"0x{can_id:X}",
        "data": [f"0x{value:02X}" for value in data],
        "is_extended_id": is_extended_id,
    }


PAD = [0x99] * 7


LEGACY_ROUTES: tuple[LegacyRoute, ...] = (
    LegacyRoute(
        0, "0000", "0000_other",
        "conversation.no_skill", {},
        "none", True,
        notes="不是可執行控制指令。",
    ),
    LegacyRoute(
        1, "0100", "0100_engine_off",
        "vehicle.engine.set", {"enabled": False},
        "dashboard", True,
        executor="Dashboard.control('0100')",
        notes="舊版只切換黑畫面狀態，沒有直接送 CAN。",
    ),
    LegacyRoute(
        2, "0101", "0101_engine_start",
        "vehicle.engine.set", {"enabled": True},
        "dashboard", True,
        executor="Dashboard.control('0101')",
        notes="舊版只切換黑畫面狀態，沒有直接送 CAN。",
    ),
    LegacyRoute(
        3, "0200", "0200_remain_battery",
        "vehicle.battery.read", {},
        "query", False,
        executor="Dashboard.control('0200')",
        notes="Dashboard 對 0200 只有 pass，尚未實作讀值。",
    ),
    LegacyRoute(
        4, "0300", "0300_light_flash_off",
        "vehicle.light.flash.set", {"enabled": False},
        "can", False,
        executor="CANbus_Control.canbus_flash_light(False)",
        notes="Canbus.py 有關閉能力，但 Dashboard.control 沒有 0300 分支。",
        can_preview=_can(0x302, [0x00] + PAD, is_extended_id=True),
    ),
    LegacyRoute(
        5, "0301", "0301_light_flash_on",
        "vehicle.light.flash.set", {"enabled": True},
        "can", True,
        executor="CANbus_Control.canbus_flash_light(True)",
        requires_voiceprint=True,
        can_preview=_can(0x302, [0x02] + PAD, is_extended_id=True),
    ),
    LegacyRoute(
        6, "0400", "0400_light_far_off",
        "vehicle.light.high_beam.set", {"enabled": False},
        "can", True,
        executor="CANbus_Control.canbus_far_light(False)",
        requires_voiceprint=True,
        can_preview=_can(0x302, [0x00] + PAD, is_extended_id=True),
    ),
    LegacyRoute(
        7, "0401", "0401_light_far_on",
        "vehicle.light.high_beam.set", {"enabled": True},
        "can", True,
        executor="CANbus_Control.canbus_far_light(True)",
        requires_voiceprint=True,
        can_preview=_can(0x302, [0x03] + PAD, is_extended_id=True),
    ),
    LegacyRoute(
        8, "0500", "0500_light_low_off",
        "vehicle.light.low_beam.set", {"enabled": False},
        "can", True,
        executor="CANbus_Control.canbus_low_light(False)",
        requires_voiceprint=True,
        can_preview=_can(0x302, [0x00] + PAD, is_extended_id=True),
    ),
    LegacyRoute(
        9, "0501", "0501_light_low_on",
        "vehicle.light.low_beam.set", {"enabled": True},
        "can", True,
        executor="CANbus_Control.canbus_low_light(True)",
        requires_voiceprint=True,
        can_preview=_can(0x302, [0x01] + PAD, is_extended_id=True),
    ),
    LegacyRoute(
        10, "0600", "0600_window_top_off",
        "vehicle.sunroof.set", {"action": "close"},
        "can", True,
        executor="Dashboard.control('0600') → canbus_window_top(1)",
        can_preview=_can(0x341, [0x00] + PAD, is_extended_id=True),
    ),
    LegacyRoute(
        11, "0601", "0601_window_top_on",
        "vehicle.sunroof.set", {"action": "open"},
        "can", True,
        executor="Dashboard.control('0601') → canbus_window_top(6)",
        can_preview=_can(0x341, [0x05] + PAD, is_extended_id=True),
    ),
    LegacyRoute(
        12, "0602", "0602_window_top_down",
        "vehicle.sunroof.set", {"action": "down"},
        "can", False,
        notes="demov4.2.py 的 no_mode 集合會把 label 12 改成 other。",
    ),
    LegacyRoute(
        13, "0603", "0603_window_top_up",
        "vehicle.sunroof.set", {"action": "up"},
        "can", False,
        notes="demov4.2.py 的 no_mode 集合會把 label 13 改成 other。",
    ),
    LegacyRoute(
        14, "0700", "0700_window_left_off",
        "vehicle.window.left.set", {"action": "close"},
        "can", True,
        executor="Dashboard.control('0700') → canbus_window_left(0)",
        can_preview=_can(
            0x342,
            [0x99, 0x00, 0x99, 0x99, 0x99, 0x99, 0x99, 0x99],
            is_extended_id=True,
        ),
    ),
    LegacyRoute(
        15, "0701", "0701_window_left_on",
        "vehicle.window.left.set", {"action": "open"},
        "can", True,
        executor="Dashboard.control('0701') → canbus_window_left(1)",
        can_preview=_can(
            0x342,
            [0x99, 0x01, 0x99, 0x99, 0x99, 0x99, 0x99, 0x99],
            is_extended_id=True,
        ),
    ),
    LegacyRoute(
        16, "0702", "0702_window_left_down",
        "vehicle.window.left.set", {"action": "down"},
        "can", False,
        notes="demov4.2.py 的 no_mode 集合會把 label 16 改成 other。",
    ),
    LegacyRoute(
        17, "0703", "0703_window_left_up",
        "vehicle.window.left.set", {"action": "up"},
        "can", False,
        notes="demov4.2.py 的 no_mode 集合會把 label 17 改成 other。",
    ),
    LegacyRoute(
        18, "0800", "0800_window_right_off",
        "vehicle.window.right.set", {"action": "close"},
        "can", True,
        executor="Dashboard.control('0800') → canbus_window_right(0)",
        can_preview=_can(
            0x342,
            [0x99, 0x99, 0x00, 0x99, 0x99, 0x99, 0x99, 0x99],
            is_extended_id=True,
        ),
    ),
    LegacyRoute(
        19, "0801", "0801_window_right_on",
        "vehicle.window.right.set", {"action": "open"},
        "can", True,
        executor="Dashboard.control('0801') → canbus_window_right(1)",
        can_preview=_can(
            0x342,
            [0x99, 0x99, 0x01, 0x99, 0x99, 0x99, 0x99, 0x99, 0x99],
            is_extended_id=True,
        ),
    ),
    LegacyRoute(
        20, "0802", "0802_window_right_down",
        "vehicle.window.right.set", {"action": "down"},
        "can", False,
        notes="demov4.2.py 的 no_mode 集合會把 label 20 改成 other。",
    ),
    LegacyRoute(
        21, "0803", "0803_window_right_up",
        "vehicle.window.right.set", {"action": "up"},
        "can", False,
        notes="demov4.2.py 的 no_mode 集合會把 label 21 改成 other。",
    ),
    LegacyRoute(
        22, "0900", "0900_volume_off",
        "audio.volume.set", {"action": "mute"},
        "dashboard", True,
        executor="Dashboard.control('0900') → VolumeControl.mute()",
    ),
    LegacyRoute(
        23, "0901", "0901_volume_on",
        "audio.volume.set", {"action": "unmute"},
        "dashboard", True,
        executor="Dashboard.control('0901') → VolumeControl.set_volume(...)",
    ),
    LegacyRoute(
        24, "0902", "0902_volume_down",
        "audio.volume.set", {"action": "decrease"},
        "dashboard", True,
        executor="Dashboard.control('0902')",
    ),
    LegacyRoute(
        25, "0903", "0903_volume_up",
        "audio.volume.set", {"action": "increase"},
        "dashboard", True,
        executor="Dashboard.control('0903')",
    ),
    LegacyRoute(
        26, "1000", "1000_ac_off",
        "climate.ac.set", {"action": "off"},
        "dashboard", True,
        executor="Dashboard.control('1000')",
    ),
    LegacyRoute(
        27, "1001", "1001_ac_on",
        "climate.ac.set", {"action": "on"},
        "dashboard", True,
        executor="Dashboard.control('1001')",
    ),
    LegacyRoute(
        28, "1002", "1002_ac_down",
        "climate.ac.set", {"action": "decrease"},
        "dashboard", True,
        executor="Dashboard.control('1002')",
    ),
    LegacyRoute(
        29, "1003", "1003_ac_up",
        "climate.ac.set", {"action": "increase"},
        "dashboard", True,
        executor="Dashboard.control('1003')",
    ),
    LegacyRoute(
        30, "1006", "1006_ac_set",
        "climate.ac.set", {"action": "set"},
        "dashboard", False,
        notes="label_map 有 1006，但 Dashboard.control 沒有此分支，也沒有溫度參數格式。",
    ),
    LegacyRoute(
        31, "1102", "1102_fan_down",
        "climate.fan.set", {"action": "decrease"},
        "dashboard", True,
        executor="Dashboard.control('1102')",
    ),
    LegacyRoute(
        32, "1103", "1103_fan_up",
        "climate.fan.set", {"action": "increase"},
        "dashboard", True,
        executor="Dashboard.control('1103')",
    ),
    LegacyRoute(
        33, "1104", "1104_fan_min",
        "climate.fan.set", {"action": "minimum"},
        "dashboard", True,
        executor="Dashboard.control('1104')",
    ),
    LegacyRoute(
        34, "1105", "1105_fan_max",
        "climate.fan.set", {"action": "maximum"},
        "dashboard", True,
        executor="Dashboard.control('1105')",
    ),
    LegacyRoute(
        35, "1200", "1200_window_all_off",
        "vehicle.window.all.set", {"action": "close"},
        "can", True,
        executor="Dashboard.control('1200') → canbus_window_all(0)",
        can_preview=_can(0x342, [0x01] + PAD, is_extended_id=True),
    ),
    LegacyRoute(
        36, "1201", "1201_window_all_on",
        "vehicle.window.all.set", {"action": "open"},
        "can", True,
        executor="Dashboard.control('1201') → canbus_window_all(1)",
        can_preview=_can(0x342, [0x00] + PAD, is_extended_id=True),
    ),
    LegacyRoute(
        37, "1202", "1202_window_all_up",
        "vehicle.window.all.set", {"action": "up"},
        "can", False,
        notes="demov4.2.py 的 no_mode 集合會把 label 37 改成 other。",
    ),
    LegacyRoute(
        38, "1203", "1203_window_all_down",
        "vehicle.window.all.set", {"action": "down"},
        "can", False,
        notes="demov4.2.py 的 no_mode 集合會把 label 38 改成 other。",
    ),
    LegacyRoute(
        39, "2000", "2000_Gate",
        "navigation.start", {"destination": "gate"},
        "navigation", True,
        executor="CANbus_Control.canbus_Gate(0)",
        requires_confirmation=True,
        can_preview=_can(0x201, [0x00] + PAD, is_extended_id=False),
    ),
    LegacyRoute(
        40, "2001", "2001_Engineering_Hall",
        "navigation.start", {"destination": "engineering_hall"},
        "navigation", True,
        executor="CANbus_Control.canbus_Engineering_Hall(0)",
        requires_confirmation=True,
        can_preview=_can(0x201, [0x01] + PAD, is_extended_id=False),
    ),
    LegacyRoute(
        41, "2002", "2002_gym",
        "navigation.start", {"destination": "gym"},
        "navigation", True,
        executor="CANbus_Control.canbus_gym(0)",
        requires_confirmation=True,
        can_preview=_can(0x201, [0x06] + PAD, is_extended_id=False),
    ),
    LegacyRoute(
        42, "2003", "2003_Activity_Center",
        "navigation.start", {"destination": "activity_center"},
        "navigation", True,
        executor="CANbus_Control.canbus_Activity_Center(0)",
        requires_confirmation=True,
        can_preview=_can(0x201, [0x07] + PAD, is_extended_id=False),
    ),
    LegacyRoute(
        43, "2004", "2004_Design",
        "navigation.start", {"destination": "design"},
        "navigation", True,
        executor="CANbus_Control.canbus_Design(0)",
        requires_confirmation=True,
        can_preview=_can(0x201, [0x03] + PAD, is_extended_id=False),
    ),
    LegacyRoute(
        44, "2005", "2005_Humanities",
        "navigation.start", {"destination": "humanities"},
        "navigation", True,
        executor="CANbus_Control.canbus_Humanities(0)",
        requires_confirmation=True,
        can_preview=_can(0x201, [0x04] + PAD, is_extended_id=False),
    ),
    LegacyRoute(
        45, "2006", "2006_Management",
        "navigation.start", {"destination": "management"},
        "navigation", True,
        executor="CANbus_Control.canbus_Management(0)",
        requires_confirmation=True,
        can_preview=_can(0x201, [0x02] + PAD, is_extended_id=False),
    ),
    LegacyRoute(
        46, "2007", "2007_Yuntai_Hall",
        "navigation.start", {"destination": "yuntai_hall"},
        "navigation", True,
        executor="CANbus_Control.canbus_Yuntai_Hall(0)",
        requires_confirmation=True,
        can_preview=_can(0x201, [0x05] + PAD, is_extended_id=False),
    ),
    LegacyRoute(
        47, "2008", "2008_parking",
        "navigation.start", {"destination": "parking"},
        "navigation", False,
        requires_confirmation=True,
        notes="demov4.2.py 把 label 47 放在 no_mode，Canbus.py 也沒有停車場函式。",
    ),
    LegacyRoute(
        48, "3001", "3001_register_start",
        "voiceprint.register", {},
        "voiceprint", True,
        executor="demov4.2.py 聲紋註冊流程",
        requires_confirmation=True,
    ),
    LegacyRoute(
        49, "3002", "3002_register_delet",
        "voiceprint.delete", {},
        "voiceprint", True,
        executor="demov4.2.py 聲紋刪除流程",
        requires_confirmation=True,
    ),
    LegacyRoute(
        52, "6666", "6666_eggs",
        "system.hidden_mode.activate", {},
        "special", True,
        executor="canbus_flash_light(True) + 播放 6666 音效",
        can_preview=_can(0x302, [0x02] + PAD, is_extended_id=True),
    ),
    LegacyRoute(
        53, "1300", "1300_turn_signal_left",
        "vehicle.turn_signal.set", {"side": "left"},
        "can", True,
        executor="CANbus_Control.canbus_turn_signal('left')",
        requires_voiceprint=True,
        can_preview=_can(
            0x303,
            [0x05] + [0x88] * 7,
            is_extended_id=False,
        ),
    ),
    LegacyRoute(
        54, "1301", "1301_turn_signal_right",
        "vehicle.turn_signal.set", {"side": "right"},
        "can", True,
        executor="CANbus_Control.canbus_turn_signal('right')",
        requires_voiceprint=True,
        can_preview=_can(
            0x303,
            [0x04] + [0x88] * 7,
            is_extended_id=False,
        ),
    ),
    LegacyRoute(
        55, "1302", "1302_turn_signal_off",
        "vehicle.turn_signal.set", {"side": "off"},
        "can", True,
        executor="CANbus_Control.canbus_turn_signal('off')",
        requires_voiceprint=True,
        can_preview=_can(
            0x303,
            [0x01] + [0x88] * 7,
            is_extended_id=False,
        ),
    ),
    LegacyRoute(
        56, "1400", "1400_driving_light_off",
        "vehicle.light.driving.set", {"enabled": False},
        "can", True,
        executor="CANbus_Control.canbus_driving_light(False)",
        requires_voiceprint=True,
        can_preview=_can(
            0x303,
            [0x01] + [0x88] * 7,
            is_extended_id=False,
        ),
    ),
    LegacyRoute(
        57, "1401", "1401_driving_light_on",
        "vehicle.light.driving.set", {"enabled": True},
        "can", True,
        executor="CANbus_Control.canbus_driving_light(True)",
        requires_voiceprint=True,
        can_preview=_can(
            0x303,
            [0x02] + [0x88] * 7,
            is_extended_id=False,
        ),
    ),
    LegacyRoute(
        58, "1500", "1500_brake_light_off",
        "vehicle.light.brake.set", {"enabled": False},
        "can", True,
        executor="CANbus_Control.canbus_brake_light(False)",
        requires_voiceprint=True,
        can_preview=_can(
            0x303,
            [0x01] + [0x88] * 7,
            is_extended_id=False,
        ),
    ),
    LegacyRoute(
        59, "1501", "1501_brake_light_on",
        "vehicle.light.brake.set", {"enabled": True},
        "can", True,
        executor="CANbus_Control.canbus_brake_light(True)",
        requires_voiceprint=True,
        can_preview=_can(
            0x303,
            [0x06] + [0x88] * 7,
            is_extended_id=False,
        ),
    ),
)


def _normalize_arguments(arguments: dict[str, Any]) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for key, value in arguments.items():
        key_text = str(key).strip()
        if isinstance(value, str):
            value = value.strip().lower()
        output[key_text] = value
    return output


def _route_key(skill: str, arguments: dict[str, Any]) -> str:
    payload = {
        "skill": skill.strip(),
        "arguments": _normalize_arguments(arguments),
    }
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


ROUTES_BY_LABEL = {route.label: route for route in LEGACY_ROUTES}
ROUTES_BY_CODE = {route.command_code: route for route in LEGACY_ROUTES}
ROUTES_BY_SKILL_ARGS = {
    _route_key(route.skill, route.arguments): route
    for route in LEGACY_ROUTES
}


def resolve_route(
    skill: str,
    arguments: dict[str, Any],
) -> LegacyRoute | None:
    if not isinstance(skill, str) or not isinstance(arguments, dict):
        return None
    return ROUTES_BY_SKILL_ARGS.get(
        _route_key(skill, arguments)
    )


def classifier_catalog() -> list[dict[str, Any]]:
    return [
        {
            "skill": name,
            "description": schema["description"],
            "arguments": schema["arguments"],
        }
        for name, schema in SKILL_SCHEMAS.items()
        if name != "conversation.no_skill"
    ]


def validate_registry() -> None:
    labels = [route.label for route in LEGACY_ROUTES]
    codes = [route.command_code for route in LEGACY_ROUTES]

    # label 50、51 原為視訊會議，功能已移除，不再暴露給分類器。
    expected_labels = [
        label for label in range(60)
        if label not in {50, 51}
    ]
    if labels != expected_labels:
        raise RuntimeError(
            "LEGACY_ROUTES 必須涵蓋視訊會議以外的既有 label，"
            f"目前為：{labels}"
        )

    if len(set(labels)) != len(labels):
        raise RuntimeError("Legacy label 重複")

    if len(set(codes)) != len(codes):
        raise RuntimeError("Legacy command code 重複")

    for route in LEGACY_ROUTES:
        if route.skill not in SKILL_SCHEMAS:
            raise RuntimeError(
                f"未定義 Skill schema：{route.skill}"
            )


validate_registry()
