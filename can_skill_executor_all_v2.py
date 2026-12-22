#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Qwen Skill Router → AGX-語音 CAN 實體執行器。

依據 YunTechOne_CANbus(2).xlsx 的「AGX-語音」工作表：
- 車頭燈 4 種
- 左右方向燈 3 種
- 天窗 00～05 六段
- 車窗 6 種
- 冷氣 1 種
- 導航 8 種

總計 28 種原始 CAN 訊號。

設計重點：
1. 全部使用 Standard CAN ID。
2. 未使用的 byte 填入 0x88。
3. 可解析舊 BERT 的 command_code、legacy_name 與 executor。
4. 對於舊系統停用、但已能對應 AGX-語音 CAN 表的 route，
   可由本相容層核准執行。
5. 0602_window_top_down 與 0603_window_top_up 採相對一階控制。
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from typing import Any

import can


FILL_BYTE = 0x88


@dataclass(frozen=True)
class CANFrameSpec:
    key: str
    name: str
    arbitration_id: int
    data: tuple[int, ...]
    reply_item: str
    is_extended_id: bool = False

    @property
    def cansend_text(self) -> str:
        payload = "".join(f"{value:02X}" for value in self.data)
        return f"{self.arbitration_id:X}#{payload}"


@dataclass(frozen=True)
class ResolvedCommand:
    route: dict[str, Any]
    spec: CANFrameSpec
    sunroof_level_after: int | None = None


def make_data(
    byte_index: int,
    value: int,
) -> tuple[int, ...]:
    data = [FILL_BYTE] * 8
    data[byte_index] = value
    return tuple(data)


def make_spec(
    key: str,
    name: str,
    can_id: int,
    byte_index: int,
    value: int,
    reply_item: str,
) -> CANFrameSpec:
    return CANFrameSpec(
        key=key,
        name=name,
        arbitration_id=can_id,
        data=make_data(byte_index, value),
        reply_item=reply_item,
        is_extended_id=False,
    )


STATIC_SIGNALS: dict[str, CANFrameSpec] = {
    # -------------------------------------------------------------------------
    # 車頭燈：0x302 / byte 0
    # -------------------------------------------------------------------------
    "headlight_off": make_spec(
        "headlight_off",
        "車頭燈－關閉",
        0x302,
        0,
        0x00,
        "將關閉車頭燈。",
    ),
    "headlight_full": make_spec(
        "headlight_full",
        "近燈－開啟",
        0x302,
        0,
        0x01,
        "將開啟近燈。",
    ),
    "headlight_flash": make_spec(
        "headlight_flash",
        "車頭燈－閃爍",
        0x302,
        0,
        0x02,
        "將車頭燈設為閃爍。",
    ),
    "headlight_ring": make_spec(
        "headlight_ring",
        "車頭燈－圓圈",
        0x302,
        0,
        0x03,
        "將車頭燈設為圓圈模式。",
    ),

    # -------------------------------------------------------------------------
    # 左右方向燈：0x303 / byte 0
    # -------------------------------------------------------------------------
    "turn_signal_left": make_spec(
        "turn_signal_left",
        "左方向燈－開啟",
        0x303,
        0,
        0x05,
        "將開啟左方向燈。",
    ),
    "turn_signal_right": make_spec(
        "turn_signal_right",
        "右方向燈－開啟",
        0x303,
        0,
        0x04,
        "將開啟右方向燈。",
    ),
    "turn_signal_off": make_spec(
        "turn_signal_off",
        "方向燈－關閉",
        0x303,
        0,
        0x01,
        "將關閉方向燈。",
    ),
    "driving_light_on": make_spec(
        "driving_light_on",
        "行車／直行燈－開啟",
        0x303,
        0,
        0x02,
        "將開啟行車燈。",
    ),
    "brake_light_on": make_spec(
        "brake_light_on",
        "煞車燈－開啟",
        0x303,
        0,
        0x06,
        "將開啟煞車燈。",
    ),

    # -------------------------------------------------------------------------
    # 全部／左右後車窗：0x342
    # -------------------------------------------------------------------------
    "window_all_open": make_spec(
        "window_all_open",
        "全部車窗開啟",
        0x342,
        0,
        0x00,
        "將開啟全部車窗。",
    ),
    "window_all_close": make_spec(
        "window_all_close",
        "全部車窗關閉",
        0x342,
        0,
        0x01,
        "將關閉全部車窗。",
    ),
    "window_left_up": make_spec(
        "window_left_up",
        "左後車窗調高",
        0x342,
        1,
        0x00,
        "將調高左後車窗。",
    ),
    "window_left_down": make_spec(
        "window_left_down",
        "左後車窗降低",
        0x342,
        1,
        0x01,
        "將降低左後車窗。",
    ),
    "window_right_up": make_spec(
        "window_right_up",
        "右後車窗調高",
        0x342,
        2,
        0x00,
        "將調高右後車窗。",
    ),
    "window_right_down": make_spec(
        "window_right_down",
        "右後車窗降低",
        0x342,
        2,
        0x01,
        "將降低右後車窗。",
    ),

    # -------------------------------------------------------------------------
    # 冷氣：0x449 / byte 0 = 00
    # Excel 只定義一種冷氣訊號，因此稱為「冷氣控制訊號」。
    # -------------------------------------------------------------------------
    "air_condition": make_spec(
        "air_condition",
        "冷氣控制",
        0x449,
        0,
        0x00,
        "將送出冷氣控制訊號。",
    ),

    # -------------------------------------------------------------------------
    # 導航：0x201 / byte 0
    # -------------------------------------------------------------------------
    "nav_gate": make_spec(
        "nav_gate",
        "導航－大門口",
        0x201,
        0,
        0x00,
        "將導航至大門口。",
    ),
    "nav_engineering": make_spec(
        "nav_engineering",
        "導航－工程學院",
        0x201,
        0,
        0x01,
        "將導航至工程學院。",
    ),
    "nav_management": make_spec(
        "nav_management",
        "導航－管理學院",
        0x201,
        0,
        0x02,
        "將導航至管理學院。",
    ),
    "nav_design": make_spec(
        "nav_design",
        "導航－設計學院",
        0x201,
        0,
        0x03,
        "將導航至設計學院。",
    ),
    "nav_humanities": make_spec(
        "nav_humanities",
        "導航－人文學院",
        0x201,
        0,
        0x04,
        "將導航至人文學院。",
    ),
    "nav_industry": make_spec(
        "nav_industry",
        "導航－產學大樓／雲泰廳",
        0x201,
        0,
        0x05,
        "將導航至產學大樓。",
    ),
    "nav_gym": make_spec(
        "nav_gym",
        "導航－體育館",
        0x201,
        0,
        0x06,
        "將導航至體育館。",
    ),
    "nav_activity": make_spec(
        "nav_activity",
        "導航－活動中心",
        0x201,
        0,
        0x07,
        "將導航至活動中心。",
    ),
}


def make_sunroof_spec(
    level: int,
    *,
    reply_item: str | None = None,
) -> CANFrameSpec:
    level = max(0, min(5, int(level)))
    return make_spec(
        key=f"sunroof_level_{level}",
        name=f"天窗第 {level} 段（00～05 亮到暗）",
        can_id=0x341,
        byte_index=0,
        value=level,
        reply_item=(
            reply_item
            or f"將天窗調整到第 {level} 段。"
        ),
    )


# 30 種原始訊號 = STATIC 24 種 + 天窗 6 種。
ALL_RAW_SIGNALS: dict[str, CANFrameSpec] = {
    **STATIC_SIGNALS,
    **{
        f"sunroof_level_{level}": make_sunroof_spec(level)
        for level in range(6)
    },
}


# HMI 使用與語音相同的 CANSkillExecutor 實例時，以既有 command code
# 直接選到完全相同的 frame spec。這裡不另開 SocketCAN bus。
DIRECT_COMMAND_SPECS: dict[str, CANFrameSpec] = {
    "0300": STATIC_SIGNALS["headlight_off"],
    "0301": STATIC_SIGNALS["headlight_flash"],
    "0400": STATIC_SIGNALS["headlight_off"],
    "0401": STATIC_SIGNALS["headlight_ring"],
    "0500": STATIC_SIGNALS["headlight_off"],
    "0501": STATIC_SIGNALS["headlight_full"],
    "0600": ALL_RAW_SIGNALS["sunroof_level_0"],
    "0601": ALL_RAW_SIGNALS["sunroof_level_5"],
    "0700": STATIC_SIGNALS["window_left_down"],
    "0701": STATIC_SIGNALS["window_left_up"],
    "0800": STATIC_SIGNALS["window_right_down"],
    "0801": STATIC_SIGNALS["window_right_up"],
    "1200": STATIC_SIGNALS["window_all_close"],
    "1201": STATIC_SIGNALS["window_all_open"],
    "1300": STATIC_SIGNALS["turn_signal_left"],
    "1301": STATIC_SIGNALS["turn_signal_right"],
    "1302": STATIC_SIGNALS["turn_signal_off"],
    "1400": STATIC_SIGNALS["turn_signal_off"],
    "1401": STATIC_SIGNALS["driving_light_on"],
    "1500": STATIC_SIGNALS["turn_signal_off"],
    "1501": STATIC_SIGNALS["brake_light_on"],
    "4000": STATIC_SIGNALS["nav_gate"],
    "4010": STATIC_SIGNALS["nav_engineering"],
    "4020": STATIC_SIGNALS["nav_gym"],
    "4030": STATIC_SIGNALS["nav_activity"],
    "4040": STATIC_SIGNALS["nav_design"],
    "4050": STATIC_SIGNALS["nav_humanities"],
    "4060": STATIC_SIGNALS["nav_management"],
    "4070": STATIC_SIGNALS["nav_industry"],
}


def route_text(route: dict[str, Any]) -> str:
    values = (
        route.get("command_code"),
        route.get("legacy_name"),
        route.get("executor"),
        route.get("skill"),
        route.get("intent"),
        route.get("name"),
        route.get("normalized_text"),
    )
    return " ".join(
        str(value)
        for value in values
        if value is not None
    ).lower()


def extract_call_argument(
    executor: str,
    method_name: str,
) -> str | None:
    match = re.search(
        rf"{re.escape(method_name)}\s*\(\s*([^)]+?)\s*\)",
        executor,
        flags=re.IGNORECASE,
    )
    return match.group(1).strip() if match else None


def parse_int(value: str | None) -> int | None:
    if value is None:
        return None
    match = re.search(r"-?\d+", value)
    return int(match.group()) if match else None


def parse_bool(value: str | None) -> bool | None:
    if value is None:
        return None
    normalized = value.strip().lower()
    if normalized in {"true", "1", "yes", "on"}:
        return True
    if normalized in {"false", "0", "no", "off"}:
        return False
    return None


class CANSkillExecutor:
    def __init__(
        self,
        *,
        channel: str = "can0",
        interface: str = "socketcan",
        route_delay_seconds: float = 0.10,
        debug: bool = False,
        allow_supported_router_override: bool = True,
        initial_sunroof_level: int = 0,
    ) -> None:
        self.channel = channel
        self.interface = interface
        self.route_delay_seconds = max(
            0.0,
            float(route_delay_seconds),
        )
        self.debug = debug
        self.allow_supported_router_override = bool(
            allow_supported_router_override
        )
        self.sunroof_level = max(
            0,
            min(5, int(initial_sunroof_level)),
        )
        self.bus: can.BusABC | None = None
        # 語音主流程與 HMI bridge 可能來自不同 thread。兩者共用同一個
        # SocketCAN sender 時必須序列化，避免相反命令同時寫入同一 socket。
        self._send_lock = threading.Lock()
        self._prepared: dict[
            int,
            list[ResolvedCommand],
        ] = {}

    @property
    def signal_count(self) -> int:
        return len(ALL_RAW_SIGNALS)

    def open(self) -> None:
        if self.bus is not None:
            return

        try:
            self.bus = can.interface.Bus(
                channel=self.channel,
                interface=self.interface,
            )
        except TypeError:
            self.bus = can.interface.Bus(
                channel=self.channel,
                bustype=self.interface,
            )

        print(
            f"[CAN] 已開啟 {self.interface}:{self.channel}",
            flush=True,
        )
        print(
            f"[CAN] AGX-語音原始 CAN 訊號共 "
            f"{self.signal_count} 種，填充值=0x{FILL_BYTE:02X}",
            flush=True,
        )

    def close(self) -> None:
        if self.bus is None:
            return
        try:
            self.bus.shutdown()
        finally:
            self.bus = None
            print("[CAN] 已關閉 CAN bus", flush=True)

    def _resolve_sunroof(
        self,
        route: dict[str, Any],
        current_level: int,
    ) -> tuple[CANFrameSpec | None, int]:
        text = route_text(route)
        command_code = str(
            route.get("command_code") or ""
        ).strip()

        # 實車確認開／關方向與原定義相反：開啟使用 05。
        if (
            command_code == "0601"
            or any(
                token in text
                for token in (
                    "window_top_on",
                    "sunroof_on",
                    "window_top_open",
                    "sunroof_open",
                )
            )
        ):
            level = 5
            return (
                make_sunroof_spec(
                    level,
                    reply_item="將開啟天窗。",
                ),
                level,
            )

        # 實車確認開／關方向與原定義相反：關閉使用 00。
        if (
            command_code == "0600"
            or any(
                token in text
                for token in (
                    "window_top_off",
                    "sunroof_off",
                    "window_top_close",
                    "sunroof_close",
                )
            )
        ):
            level = 0
            return (
                make_sunroof_spec(
                    level,
                    reply_item="將關閉天窗。",
                ),
                level,
            )

        # 舊 label 12：0602_window_top_down。
        # 採相對降低／變暗一階。
        if (
            command_code == "0602"
            or any(
                token in text
                for token in (
                    "window_top_down",
                    "sunroof_down",
                    "天窗降低",
                    "天窗調暗",
                )
            )
        ):
            level = min(5, current_level + 1)
            return (
                make_sunroof_spec(
                    level,
                    reply_item="將降低天窗一階。",
                ),
                level,
            )

        # 舊 label 13：0603_window_top_up。
        # 採相對升高／變亮一階。
        if (
            command_code == "0603"
            or any(
                token in text
                for token in (
                    "window_top_up",
                    "sunroof_up",
                    "天窗調高",
                    "天窗調亮",
                )
            )
        ):
            level = max(0, current_level - 1)
            return (
                make_sunroof_spec(
                    level,
                    reply_item="將調高天窗一階。",
                ),
                level,
            )

        # 明確指定 0～5 段。
        level_match = re.search(
            r"(?:sunroof_level_|window_top_level_|level|stage|第|段|值)"
            r"[_\s:-]*([0-5])",
            text,
        )
        if level_match:
            level = int(level_match.group(1))
            return make_sunroof_spec(level), level

        # 最後才相容舊 canbus_window_top(1～6)。
        executor = str(route.get("executor") or "")
        old_arg = parse_int(
            extract_call_argument(
                executor,
                "canbus_window_top",
            )
        )
        if old_arg is not None:
            if 1 <= old_arg <= 6:
                level = old_arg - 1
                return make_sunroof_spec(level), level
            if 0 <= old_arg <= 5:
                level = old_arg
                return make_sunroof_spec(level), level

        return None, current_level

    def _resolve_static_key(
        self,
        route: dict[str, Any],
    ) -> str | None:
        text = route_text(route)
        command_code = str(
            route.get("command_code") or ""
        ).strip()
        executor = str(route.get("executor") or "")

        # 已觀察到的舊 command code。
        if command_code == "1200":
            return "window_all_close"
        if command_code == "1201":
            return "window_all_open"
        if command_code == "1300":
            return "turn_signal_left"
        if command_code == "1301":
            return "turn_signal_right"
        if command_code == "1302":
            return "turn_signal_off"
        if command_code in {"1400", "1500"}:
            return "turn_signal_off"
        if command_code == "1401":
            return "driving_light_on"
        if command_code == "1501":
            return "brake_light_on"

        # 左右方向燈。
        if any(
            token in text
            for token in (
                "turn_signal_off",
                "indicator_off",
                "關閉方向燈",
                "關方向燈",
                "關閉轉向燈",
                "關閉轉燈",
            )
        ):
            return "turn_signal_off"
        if any(
            token in text
            for token in (
                "turn_signal_left",
                "left_turn_signal",
                "left_indicator",
                "左方向燈",
                "左轉燈",
                "左轉向燈",
            )
        ):
            return "turn_signal_left"
        if any(
            token in text
            for token in (
                "turn_signal_right",
                "right_turn_signal",
                "right_indicator",
                "右方向燈",
                "右轉燈",
                "右轉向燈",
            )
        ):
            return "turn_signal_right"

        # 導航。
        navigation_keywords = (
            (("大門口", "canbus_gate", "nav_gate"), "nav_gate"),
            (
                ("工程學院", "engineering_hall", "nav_engineering"),
                "nav_engineering",
            ),
            (
                ("管理學院", "canbus_management", "nav_management"),
                "nav_management",
            ),
            (
                ("設計學院", "canbus_design", "nav_design"),
                "nav_design",
            ),
            (
                ("人文學院", "canbus_humanities", "nav_humanities"),
                "nav_humanities",
            ),
            (
                (
                    "產學大樓",
                    "雲泰",
                    "yuntai_hall",
                    "nav_industry",
                ),
                "nav_industry",
            ),
            (("體育館", "canbus_gym", "nav_gym"), "nav_gym"),
            (
                (
                    "活動中心",
                    "activity_center",
                    "nav_activity",
                ),
                "nav_activity",
            ),
        )
        for keywords, key in navigation_keywords:
            if any(keyword in text for keyword in keywords):
                return key

        # 車頭燈。
        is_headlight = any(
            token in text
            for token in (
                "headlight",
                "head_light",
                "low_light",
                "far_light",
                "flash_light",
                "車頭燈",
                "頭燈",
                "車燈",
            )
        )
        if is_headlight:
            if any(
                token in text
                for token in ("flash", "閃爍", "閃燈")
            ):
                return "headlight_flash"
            if any(
                token in text
                for token in (
                    "far_light",
                    "ring",
                    "circle",
                    "圓圈",
                    "遠燈",
                )
            ):
                return "headlight_ring"
            if any(
                token in text
                for token in (
                    "_off",
                    "close",
                    "disable",
                    "關閉",
                    "關燈",
                )
            ):
                return "headlight_off"
            return "headlight_full"

        # 全部車窗。
        if (
            "window_all" in text
            or "all_window" in text
            or (
                "車窗" in text
                and any(
                    token in text
                    for token in ("全部", "全車")
                )
            )
        ):
            if any(
                token in text
                for token in (
                    "_on",
                    "open",
                    "開啟",
                    "打開",
                )
            ):
                return "window_all_open"
            if any(
                token in text
                for token in (
                    "_off",
                    "close",
                    "關閉",
                    "關上",
                )
            ):
                return "window_all_close"

        # 左後車窗。
        if any(
            token in text
            for token in (
                "window_left",
                "left_window",
                "左後車窗",
                "左車窗",
            )
        ):
            if any(
                token in text
                for token in (
                    "_down",
                    "lower",
                    "open",
                    "降低",
                    "下降",
                    "打開",
                )
            ):
                return "window_left_down"
            if any(
                token in text
                for token in (
                    "_up",
                    "raise",
                    "close",
                    "調高",
                    "升高",
                    "關閉",
                )
            ):
                return "window_left_up"

        # 右後車窗。
        if any(
            token in text
            for token in (
                "window_right",
                "right_window",
                "右後車窗",
                "右車窗",
            )
        ):
            if any(
                token in text
                for token in (
                    "_down",
                    "lower",
                    "open",
                    "降低",
                    "下降",
                    "打開",
                )
            ):
                return "window_right_down"
            if any(
                token in text
                for token in (
                    "_up",
                    "raise",
                    "close",
                    "調高",
                    "升高",
                    "關閉",
                )
            ):
                return "window_right_up"

        # 冷氣。
        if any(
            token in text
            for token in (
                "air_condition",
                "aircondition",
                "air_conditioner",
                "冷氣",
                "空調",
            )
        ):
            return "air_condition"

        # executor 保底。
        bool_value = parse_bool(
            extract_call_argument(
                executor,
                "canbus_low_light",
            )
        )
        if bool_value is not None:
            return (
                "headlight_full"
                if bool_value
                else "headlight_off"
            )

        bool_value = parse_bool(
            extract_call_argument(
                executor,
                "canbus_flash_light",
            )
        )
        if bool_value is not None:
            return (
                "headlight_flash"
                if bool_value
                else "headlight_off"
            )

        bool_value = parse_bool(
            extract_call_argument(
                executor,
                "canbus_far_light",
            )
        )
        if bool_value is not None:
            return (
                "headlight_ring"
                if bool_value
                else "headlight_off"
            )

        window_all = parse_int(
            extract_call_argument(
                executor,
                "canbus_window_all",
            )
        )
        if window_all is not None:
            return (
                "window_all_close"
                if window_all == 0
                else "window_all_open"
            )

        window_left = parse_int(
            extract_call_argument(
                executor,
                "canbus_window_left",
            )
        )
        if window_left is not None:
            return (
                "window_left_down"
                if window_left == 0
                else "window_left_up"
            )

        window_right = parse_int(
            extract_call_argument(
                executor,
                "canbus_window_right",
            )
        )
        if window_right is not None:
            return (
                "window_right_down"
                if window_right == 0
                else "window_right_up"
            )

        return None

    def resolve_routes(
        self,
        routes: list[dict[str, Any]],
    ) -> list[ResolvedCommand] | None:
        resolved: list[ResolvedCommand] = []
        simulated_sunroof_level = self.sunroof_level

        for route in routes:
            execution_kind = str(
                route.get("execution_kind") or ""
            ).strip().lower()

            if execution_kind not in {
                "can",
                "navigation",
                "vehicle",
                "vehicle_can",
            }:
                print(
                    "[CAN 預檢] 發現非 CAN route，"
                    f"execution_kind={execution_kind or '(空白)'}",
                    flush=True,
                )
                return None

            text = route_text(route)
            is_sunroof = any(
                token in text
                for token in (
                    "window_top",
                    "sunroof",
                    "天窗",
                )
            ) or str(
                route.get("command_code") or ""
            ).strip() in {
                "0600",
                "0601",
                "0602",
                "0603",
            }

            if is_sunroof:
                spec, simulated_sunroof_level = (
                    self._resolve_sunroof(
                        route,
                        simulated_sunroof_level,
                    )
                )
                if spec is None:
                    return None
                resolved.append(
                    ResolvedCommand(
                        route=route,
                        spec=spec,
                        sunroof_level_after=(
                            simulated_sunroof_level
                        ),
                    )
                )
                continue

            key = self._resolve_static_key(route)
            if key is None:
                return None

            spec = STATIC_SIGNALS.get(key)
            if spec is None:
                return None

            resolved.append(
                ResolvedCommand(
                    route=route,
                    spec=spec,
                )
            )

        return resolved

    def _apply_success_reply(
        self,
        result: Any,
        resolved: list[ResolvedCommand],
    ) -> None:
        decision = getattr(result, "decision", None)
        if not isinstance(decision, dict):
            return

        items = [
            item.spec.reply_item
            for item in resolved
        ]
        reply = "好的。" + "".join(items)

        decision["assistant_response"] = reply
        decision["fixed_reply_items"] = items
        decision["reply_mode"] = "fixed_skill"
        decision["can_override_approved"] = True

    def prepare_result(
        self,
        result: Any,
    ) -> bool | None:
        """在列印結果前進行 CAN 預檢並修正回覆。

        回傳：
        - None：沒有 route。
        - True：全部 route 都可對應 AGX-語音 CAN。
        - False：至少一條無法對應，或禁止覆蓋 Router。
        """
        if getattr(result, "error", None):
            return False

        route_result = getattr(
            result,
            "route_result",
            None,
        )
        if route_result is None:
            return None

        routes = list(
            getattr(route_result, "routes", None) or []
        )
        if not routes:
            return None

        resolved = self.resolve_routes(routes)
        if not resolved:
            print(
                "[CAN 預檢] 至少一條 route 無法對應 "
                "AGX-語音 CAN 訊號。",
                flush=True,
            )
            return False

        router_approved = bool(
            getattr(route_result, "approved", False)
        )
        if (
            not router_approved
            and not self.allow_supported_router_override
        ):
            print(
                "[CAN 預檢] Router 未核准，"
                "且未開啟相容層覆蓋。",
                flush=True,
            )
            return False

        if not router_approved:
            print(
                "[CAN 相容層] Router 原本未核准整批命令，"
                "但所有 route 均能對應 AGX-語音 CAN 表，"
                "因此允許本輪執行。",
                flush=True,
            )

        self._prepared[id(result)] = resolved
        self._apply_success_reply(result, resolved)
        return True

    def _send(
        self,
        resolved: ResolvedCommand,
        *,
        index: int,
        total: int,
    ) -> bool:
        spec = resolved.spec
        route = resolved.route

        print(f"\n[CAN 執行 {index}/{total}]", flush=True)
        print(
            f"command_code："
            f"{route.get('command_code') or '(空白)'}",
            flush=True,
        )
        print(
            f"舊類別："
            f"{route.get('legacy_name') or '(空白)'}",
            flush=True,
        )
        print(f"功能：{spec.name}", flush=True)
        print(f"CAN frame：{spec.cansend_text}", flush=True)
        print("frame 類型：standard", flush=True)

        try:
            with self._send_lock:
                self.open()
                assert self.bus is not None

                msg = can.Message(
                    arbitration_id=spec.arbitration_id,
                    data=list(spec.data),
                    is_extended_id=False,
                )
                # 等待短暫的 TX queue 壅塞，不再使用 python-can 預設的
                # timeout=0 而讓一次觸控命令立即掉包。
                self.bus.send(msg, timeout=0.5)

                if resolved.sunroof_level_after is not None:
                    self.sunroof_level = (
                        resolved.sunroof_level_after
                    )
                    print(
                        f"天窗軟體狀態：level="
                        f"{self.sunroof_level}",
                        flush=True,
                    )

            print(
                "執行結果：SocketCAN 已接受 frame（不代表 ECU 已執行）",
                flush=True,
            )
            return True
        except can.CanError as exc:
            print(
                f"執行結果：CAN 發送失敗：{exc}",
                flush=True,
            )
            return False
        except Exception as exc:
            print(
                f"執行結果：{type(exc).__name__}: {exc}",
                flush=True,
            )
            return False
        finally:
            if self.route_delay_seconds > 0:
                time.sleep(self.route_delay_seconds)

    def send_command_code(
        self,
        command_code: str,
        *,
        source: str = "direct",
    ) -> bool:
        """用此 executor 的共用 SocketCAN bus 發送已知 command code。"""
        code = str(command_code or "").strip()
        spec = DIRECT_COMMAND_SPECS.get(code)
        if spec is None:
            print(
                f"[CAN/{source}] 不支援 command_code={code or '(空白)'}",
                flush=True,
            )
            return False

        sunroof_level = None
        if code == "0600":
            sunroof_level = 0
        elif code == "0601":
            sunroof_level = 5

        resolved = ResolvedCommand(
            route={
                "command_code": code,
                "legacy_name": f"{source}_direct_command",
                "execution_kind": "can",
            },
            spec=spec,
            sunroof_level_after=sunroof_level,
        )
        ok = self._send(resolved, index=1, total=1)
        print(
            f"[CAN/{source}] command_code={code} "
            f"frame={spec.cansend_text} success={ok}",
            flush=True,
        )
        return ok

    def execute_result(
        self,
        result: Any,
    ) -> bool | None:
        prepared = self._prepared.pop(
            id(result),
            None,
        )

        if prepared is None:
            preflight = self.prepare_result(result)
            if preflight is None:
                return None
            if preflight is False:
                return False
            prepared = self._prepared.pop(
                id(result),
                None,
            )

        if not prepared:
            return False

        total = len(prepared)
        for index, resolved in enumerate(
            prepared,
            start=1,
        ):
            if not self._send(
                resolved,
                index=index,
                total=total,
            ):
                print(
                    "[CAN] 本條發送失敗，"
                    "停止後續 route。",
                    flush=True,
                )
                return False

        return True

    def print_supported_signals(self) -> None:
        print(
            f"[CAN] 共支援 {self.signal_count} 種原始訊號：",
            flush=True,
        )
        for spec in ALL_RAW_SIGNALS.values():
            print(
                f"  {spec.key:<24} "
                f"{spec.cansend_text:<21} "
                f"{spec.name}",
                flush=True,
            )
