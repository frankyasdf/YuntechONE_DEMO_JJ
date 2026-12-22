#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""無 GUI 的視訊會議執行後端。

舊主程式行為：
- 4000：切換到 Jitsi 視窗，meeting.bin 寫入 0x01
- 4001：切回主視窗，meeting.bin 寫入 0x00

本模組不匯入舊 Dashboard GUI。
視窗標題可用環境變數調整：
- YUNTECH_MEETING_WINDOW
- YUNTECH_MAIN_WINDOW
- YUNTECH_MEETING_BIN
- YUNTECH_MEETING_SWITCH_WINDOWS=0 可暫停視窗切換，只更新狀態檔
"""

from __future__ import annotations

import os
import platform
from pathlib import Path
from typing import Any


class MeetingBackend:
    SUPPORTED_COMMANDS = {
        "4000",
        "4001",
    }

    def __init__(
        self,
        *,
        linux_mode: bool | None = None,
        meeting_bin_path: str | Path | None = None,
        meeting_window_title: str | None = None,
        main_window_title: str | None = None,
        switch_windows: bool | None = None,
        debug: bool = False,
    ) -> None:
        self.linux_mode = (
            platform.system() == "Linux"
            if linux_mode is None
            else bool(linux_mode)
        )
        self.debug = debug

        self.meeting_bin_path = Path(
            meeting_bin_path
            or os.environ.get(
                "YUNTECH_MEETING_BIN",
                "./IMS_YOLOV5AGX/build/output/meeting.bin",
            )
        )
        self.meeting_window_title = (
            meeting_window_title
            or os.environ.get(
                "YUNTECH_MEETING_WINDOW",
                "Yuntechtest 912 | Jitsi Meet - Chromium",
            )
        )
        self.main_window_title = (
            main_window_title
            or os.environ.get(
                "YUNTECH_MAIN_WINDOW",
                "FullScreenWindow",
            )
        )

        if switch_windows is None:
            raw_switch = os.environ.get(
                "YUNTECH_MEETING_SWITCH_WINDOWS",
                "1",
            ).strip().lower()
            self.switch_windows = raw_switch not in {
                "0",
                "false",
                "no",
                "off",
            }
        else:
            self.switch_windows = bool(switch_windows)

        self._screen_controller: Any | None = None

        print(
            "[MeetingBackend] 視訊會議後端已就緒。",
            flush=True,
        )
        print(
            f"[MeetingBackend] 狀態檔："
            f"{self.meeting_bin_path.resolve()}",
            flush=True,
        )
        print(
            f"[MeetingBackend] 視窗切換："
            f"{'開啟' if self.switch_windows else '停用'}",
            flush=True,
        )

    @staticmethod
    def normalize_code(
        command_code: str | int,
    ) -> str:
        if isinstance(command_code, int):
            label_to_code = {
                50: "4000",
                51: "4001",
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

    def _get_screen_controller(self) -> Any:
        if self._screen_controller is not None:
            return self._screen_controller

        try:
            from Screen_control import screencontrol
        except Exception as exc:
            raise RuntimeError(
                "無法載入 Screen_control.py。"
                "若目前只想測試 meeting.bin，"
                "可先設定環境變數 "
                "YUNTECH_MEETING_SWITCH_WINDOWS=0。"
            ) from exc

        self._screen_controller = screencontrol(
            linux_mode=self.linux_mode
        )
        return self._screen_controller

    def _switch_to_window(
        self,
        title: str,
    ) -> None:
        if not self.switch_windows:
            print(
                "[MeetingBackend] 已停用視窗切換，"
                f"略過：{title}",
                flush=True,
            )
            return

        controller = self._get_screen_controller()
        controller.switch_to_window(title)
        print(
            f"[MeetingBackend] 已要求切換視窗：{title}",
            flush=True,
        )

    def _write_state(
        self,
        value: bool,
    ) -> None:
        self.meeting_bin_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        with self.meeting_bin_path.open("wb") as file:
            file.write(
                b"\x01"
                if value
                else b"\x00"
            )
            file.flush()
            os.fsync(file.fileno())

        print(
            "[MeetingBackend] meeting.bin="
            f"{1 if value else 0}",
            flush=True,
        )

    def execute(
        self,
        command_code: str | int,
    ) -> bool:
        code = self.normalize_code(command_code)
        if code not in self.SUPPORTED_COMMANDS:
            print(
                f"[MeetingBackend] 不支援 command_code={code}",
                flush=True,
            )
            return False

        try:
            if code == "4000":
                self._switch_to_window(
                    self.meeting_window_title
                )
                self._write_state(True)
                print(
                    "[MeetingBackend] 視訊會議已開啟。",
                    flush=True,
                )
            else:
                self._switch_to_window(
                    self.main_window_title
                )
                self._write_state(False)
                print(
                    "[MeetingBackend] 視訊會議已關閉。",
                    flush=True,
                )

            return True

        except Exception as exc:
            print(
                f"[MeetingBackend] {code} 執行失敗："
                f"{type(exc).__name__}: {exc}",
                flush=True,
            )
            return False
