#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""無 GUI 的本機命令後端。

只保留舊 control() 中的本機功能：
音量、冷氣、風量、黑畫面狀態。
CAN 類命令由 CANSkillExecutor 負責。
"""

from __future__ import annotations

import json
import os
import platform
import tempfile
from pathlib import Path
from typing import Any, Callable


StateCallback = Callable[[dict[str, Any]], None]


class CommandBackend:
    SUPPORTED_COMMANDS = {
        "0000", "0100", "0101", "0200",
        "0900", "0901", "0902", "0903",
        "1000", "1001", "1002", "1003",
        "1102", "1103", "1104", "1105",
    }

    def __init__(
        self,
        *,
        linux_mode: bool | None = None,
        config_file_path: str | Path = "./UI_config.txt",
        state_json_path: str | Path = "./runtime_command_state.json",
        state_callback: StateCallback | None = None,
        debug: bool = False,
    ) -> None:
        self.linux_mode = (
            platform.system() == "Linux"
            if linux_mode is None
            else bool(linux_mode)
        )
        self.config_file_path = Path(config_file_path)
        self.state_json_path = Path(state_json_path)
        self.state_callback = state_callback
        self.debug = debug

        self.minimum = 1
        self.maximum = 6

        self.volume = 1
        self.volume_temp = 0
        self.mute = False

        self.window_top = 1
        self.window_left = 1
        self.window_right = 1

        self.ac = 24
        self.ac_min = 15
        self.ac_max = 30
        self.ac_temp = 0
        self.ac_off = False

        self.fan = 3
        self.low_light = False
        self.far_light = False
        self.flash_light = False
        self.is_black_screen = False

        # 延後載入，模組匯入時不會碰舊 GUI 的相依套件。
        try:
            from Volume_control import VolumeControl
        except Exception as exc:
            raise RuntimeError(
                "無法載入 Volume_control.py。"
                "不需要安裝 soundcard，但必須保留原專案的 "
                "Volume_control.py。"
            ) from exc

        self.volume_control = VolumeControl(
            linux_mode=self.linux_mode
        )

        if self.config_file_path.is_file():
            self._load_parameters()
        else:
            self._save_state()

        print(
            "[CommandBackend] 無 GUI 本機控制後端已就緒。",
            flush=True,
        )

    @staticmethod
    def normalize_code(
        command_code: str | int,
    ) -> str:
        if isinstance(command_code, int):
            label_to_code = {
                0: "0000",
                1: "0100",
                2: "0101",
                3: "0200",
                22: "0900",
                23: "0901",
                24: "0902",
                25: "0903",
                26: "1000",
                27: "1001",
                28: "1002",
                29: "1003",
                31: "1102",
                32: "1103",
                33: "1104",
                34: "1105",
            }
            return label_to_code.get(
                command_code,
                str(command_code),
            )
        return str(command_code or "").strip()

    def supports(
        self,
        command_code: str | int,
    ) -> bool:
        return (
            self.normalize_code(command_code)
            in self.SUPPORTED_COMMANDS
        )

    def snapshot(self) -> dict[str, Any]:
        return {
            "volume": self.volume,
            "volume_percent": (
                0
                if self.mute
                else self.volume * 10 + 40
            ),
            "mute": self.mute,
            "window_top": self.window_top,
            "window_left": self.window_left,
            "window_right": self.window_right,
            "ac": self.ac,
            "ac_off": self.ac_off,
            "fan": self.fan,
            "low_light": self.low_light,
            "far_light": self.far_light,
            "warning_signal": self.flash_light,
            "is_black_screen": self.is_black_screen,
        }

    def _load_parameters(self) -> None:
        try:
            values: dict[str, int] = {}
            for raw_line in self.config_file_path.read_text(
                encoding="utf-8"
            ).splitlines():
                line = raw_line.strip()
                if not line or "=" not in line:
                    continue
                key, raw_value = line.split("=", 1)
                try:
                    values[key.strip()] = int(
                        raw_value.strip()
                    )
                except ValueError:
                    continue

            self.volume = max(
                0,
                min(
                    self.maximum,
                    values.get(
                        "volume",
                        self.volume,
                    ),
                ),
            )
            self.window_top = values.get(
                "window_top",
                self.window_top,
            )
            self.window_left = values.get(
                "window_left",
                self.window_left,
            )
            self.window_right = values.get(
                "window_right",
                self.window_right,
            )
            self.ac = values.get("ac", self.ac)
            self.fan = values.get("fan", self.fan)
            self.low_light = bool(
                values.get(
                    "low_light",
                    int(self.low_light),
                )
            )
            self.far_light = bool(
                values.get(
                    "far_light",
                    int(self.far_light),
                )
            )
            self.flash_light = bool(
                values.get(
                    "warning_signal",
                    int(self.flash_light),
                )
            )
            self.is_black_screen = bool(
                values.get(
                    "is_black_screen",
                    int(self.is_black_screen),
                )
            )
            self.mute = self.volume == 0
            self.ac_off = self.ac == 12
        except Exception as exc:
            print(
                "[CommandBackend] 讀取狀態失敗，"
                f"使用預設值：{exc}",
                flush=True,
            )

    @staticmethod
    def _atomic_write(
        path: Path,
        content: str,
    ) -> None:
        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{path.name}.",
            dir=str(path.parent),
            text=True,
        )
        try:
            with os.fdopen(
                fd,
                "w",
                encoding="utf-8",
            ) as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp_name, path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)

    def _save_state(self) -> None:
        config_text = "\n".join(
            (
                f"volume={self.volume}",
                f"window_top={self.window_top}",
                f"window_left={self.window_left}",
                f"window_right={self.window_right}",
                f"ac={self.ac}",
                f"fan={self.fan}",
                f"low_light={int(self.low_light)}",
                f"far_light={int(self.far_light)}",
                f"warning_signal={int(self.flash_light)}",
                f"is_black_screen={int(self.is_black_screen)}",
                "",
            )
        )
        self._atomic_write(
            self.config_file_path,
            config_text,
        )

        state = self.snapshot()
        self._atomic_write(
            self.state_json_path,
            json.dumps(
                state,
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
        )

        if self.state_callback is not None:
            try:
                self.state_callback(dict(state))
            except Exception as exc:
                print(
                    "[CommandBackend] 狀態回呼失敗："
                    f"{exc}",
                    flush=True,
                )

    def execute(
        self,
        command_code: str | int,
    ) -> bool:
        code = self.normalize_code(command_code)
        if code not in self.SUPPORTED_COMMANDS:
            print(
                f"[CommandBackend] 不支援 {code}",
                flush=True,
            )
            return False

        try:
            if code == "0000":
                pass

            elif code == "0100":
                self.is_black_screen = True

            elif code == "0101":
                self.is_black_screen = False

            elif code == "0200":
                pass

            elif code == "0900":
                if self.volume > 0:
                    self.volume_temp = self.volume
                self.mute = True
                self.volume = 0
                self.volume_control.mute()

            elif code == "0901":
                if self.mute:
                    self.mute = False
                    self.volume = max(
                        self.minimum,
                        self.volume_temp,
                    )
                self.volume_control.set_volume(
                    self.volume * 10 + 40
                )

            elif code == "0902":
                if self.mute:
                    self.mute = False
                    self.volume = max(
                        self.minimum,
                        self.volume_temp,
                    )
                if self.volume > self.minimum:
                    self.volume -= 1
                self.volume_control.set_volume(
                    self.volume * 10 + 40
                )

            elif code == "0903":
                if self.mute:
                    self.mute = False
                    self.volume = max(
                        self.minimum,
                        self.volume_temp,
                    )
                if self.volume < self.maximum:
                    self.volume += 1
                self.volume_control.set_volume(
                    self.volume * 10 + 40
                )

            elif code == "1000":
                self.ac_off = True
                self.ac_temp = self.ac
                self.ac = 12

            elif code == "1001":
                if self.ac_off:
                    self.ac_off = False
                    self.ac = (
                        self.ac_temp
                        if self.ac_temp > 0
                        else 24
                    )
                    self.ac_temp = 0

            elif code == "1002":
                if self.ac_off:
                    self.ac_off = False
                    self.ac = (
                        self.ac_temp
                        if self.ac_temp > 0
                        else 24
                    )
                if self.ac > self.ac_min:
                    self.ac = max(
                        self.ac_min,
                        self.ac - 3,
                    )

            elif code == "1003":
                if self.ac_off:
                    self.ac_off = False
                    self.ac = (
                        self.ac_temp
                        if self.ac_temp > 0
                        else 24
                    )
                if self.ac < self.ac_max:
                    self.ac = min(
                        self.ac_max,
                        self.ac + 3,
                    )

            elif code == "1102":
                if self.fan > self.minimum:
                    self.fan -= 1

            elif code == "1103":
                if self.fan < self.maximum:
                    self.fan += 1

            elif code == "1104":
                self.fan = self.minimum

            elif code == "1105":
                self.fan = self.maximum

            self._save_state()
            print(
                f"[CommandBackend] {code} 完成："
                f"{json.dumps(self.snapshot(), ensure_ascii=False)}",
                flush=True,
            )
            return True

        except Exception as exc:
            print(
                f"[CommandBackend] {code} 失敗："
                f"{type(exc).__name__}: {exc}",
                flush=True,
            )
            return False
