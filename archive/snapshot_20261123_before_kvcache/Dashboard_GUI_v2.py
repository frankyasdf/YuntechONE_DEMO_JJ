#!/usr/bin/env python3
"""Drop-in replacement for the original Tkinter Dashboard_GUI_v2.

The public API intentionally remains compatible with the original vehicle
program:

    dashboard = Dashboard(...)
    dashboard.run_dashboard()
    dashboard.set_status("record")
    dashboard.recording = True
    dashboard.control("0501")

The visual HMI runs in a separate system-Python process.  This avoids running
Qt WebEngine inside the audio/Whisper process and also avoids Qt's requirement
that its event loop live in a process main thread.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

if os.environ.get("VEHICLE_HMI_ENABLE_CAN", "0") == "1":
    try:
        from Canbus import CANbus_Control
    except Exception as exc:  # Keep the HMI available even while CAN is offline.
        CANbus_Control = None  # type: ignore[assignment]
        _CAN_IMPORT_ERROR: Exception | None = exc
    else:
        _CAN_IMPORT_ERROR = None
else:
    CANbus_Control = None  # type: ignore[assignment]
    _CAN_IMPORT_ERROR = None

try:
    from Volume_control import VolumeControl
except Exception as exc:
    VolumeControl = None  # type: ignore[assignment]
    _VOLUME_IMPORT_ERROR: Exception | None = exc
else:
    _VOLUME_IMPORT_ERROR = None


APP_DIR = Path(__file__).resolve().parent
HMI_APP = APP_DIR / "vehicle_hmi_app.py"
HMI_UI_DIR = APP_DIR / "vehicle_hmi_ui"


class _NoopCAN:
    """Fallback used only when the existing CAN class cannot be initialized."""

    def __getattr__(self, name: str):
        if name.startswith("canbus_"):
            def ignored(*args: Any, **_kwargs: Any) -> None:
                frame = self._preview_frame(name, args)
                if frame:
                    print(
                        f"[HMI/CAN TX] 預計 frame: {frame} "
                        "(CAN 未啟用，未實際送出)",
                        flush=True,
                    )
                else:
                    print(
                        f"[HMI/CAN] {name}{args} 已略過：CAN 尚未就緒",
                        flush=True,
                    )
            return ignored
        raise AttributeError(name)

    @staticmethod
    def _preview_frame(name: str, args: tuple[Any, ...]) -> str | None:
        """Return the same frame the real Canbus_Control would send."""
        fill = [0x88] * 8
        value = args[0] if args else None
        if name == "canbus_low_light":
            fill[0] = 0x01 if value else 0x00
            can_id = 0x302
        elif name == "canbus_flash_light":
            fill[0] = 0x02 if value else 0x00
            can_id = 0x302
        elif name == "canbus_far_light":
            fill[0] = 0x03 if value else 0x00
            can_id = 0x302
        elif name == "canbus_window_top":
            fill[0] = max(0, min(5, int(value) - 1))
            can_id = 0x341
        elif name == "canbus_window_all":
            fill[0] = 0x01 if int(value) == 0 else 0x00
            can_id = 0x342
        elif name == "canbus_window_left":
            fill[1] = 0x01 if int(value) == 0 else 0x00
            can_id = 0x342
        elif name == "canbus_window_right":
            fill[2] = 0x01 if int(value) == 0 else 0x00
            can_id = 0x342
        elif name == "canbus_turn_signal":
            values = {"left": 0x05, "right": 0x04, "off": 0x01}
            if str(value).lower() not in values:
                return None
            fill[0] = values[str(value).lower()]
            can_id = 0x303
        elif name == "canbus_driving_light":
            fill[0] = 0x02 if value else 0x01
            can_id = 0x303
        elif name == "canbus_brake_light":
            fill[0] = 0x06 if value else 0x01
            can_id = 0x303
        else:
            navigation = {
                "canbus_Gate": 0x00,
                "canbus_Engineering_Hall": 0x01,
                "canbus_Management": 0x02,
                "canbus_Design": 0x03,
                "canbus_Humanities": 0x04,
                "canbus_Yuntai_Hall": 0x05,
                "canbus_gym": 0x06,
                "canbus_Activity_Center": 0x07,
            }
            if name not in navigation:
                return None
            fill[0] = navigation[name]
            can_id = 0x201
        return f"{can_id:X}#{''.join(f'{item:02X}' for item in fill)} (standard)"


class _SharedCAN:
    """Legacy CAN API adapter backed by the voice executor's CAN sender."""

    def __init__(self, sender: Any) -> None:
        self._sender = sender

    def _send(self, command_code: str, label: str) -> bool:
        try:
            ok = bool(self._sender(command_code, source="HMI_TOUCH"))
        except TypeError:
            # 保留對只接受一個參數之測試 sender 的相容性。
            ok = bool(self._sender(command_code))
        except Exception as exc:
            print(
                f"[HMI/CAN RESULT] {label} 發送例外："
                f"{type(exc).__name__}: {exc}",
                file=sys.stderr,
                flush=True,
            )
            return False

        status = (
            "SocketCAN 已接受（不代表 ECU 已執行）"
            if ok else "發送失敗"
        )
        print(
            f"[HMI/CAN RESULT] {label} command_code={command_code}：{status}",
            flush=True,
        )
        return ok

    def canbus_window_top(self, value: Any) -> bool:
        return self._send("0600" if int(value) <= 1 else "0601", "天窗")

    def canbus_window_all(self, value: Any) -> bool:
        return self._send("1200" if int(value) == 0 else "1201", "全車窗")

    def canbus_window_left(self, value: Any) -> bool:
        return self._send("0700" if int(value) == 0 else "0701", "左後車窗")

    def canbus_window_right(self, value: Any) -> bool:
        return self._send("0800" if int(value) == 0 else "0801", "右後車窗")

    def canbus_low_light(self, value: Any) -> bool:
        return self._send("0501" if bool(value) else "0500", "近燈")

    def canbus_flash_light(self, value: Any) -> bool:
        return self._send("0301" if bool(value) else "0300", "閃燈")

    def canbus_far_light(self, value: Any) -> bool:
        return self._send("0401" if bool(value) else "0400", "遠燈")

    def canbus_driving_light(self, value: Any) -> bool:
        return self._send("1401" if bool(value) else "1400", "行車燈")

    def canbus_brake_light(self, value: Any) -> bool:
        return self._send("1501" if bool(value) else "1500", "煞車燈")

    def canbus_turn_signal(self, side: Any) -> bool:
        code = {"left": "1300", "right": "1301", "off": "1302"}.get(
            str(side or "").strip().lower()
        )
        if code is None:
            raise ValueError(f"不支援的方向燈側別：{side!r}")
        return self._send(code, "方向燈")

    def canbus_Gate(self, _value: Any) -> bool:
        return self._send("4000", "導航－校門")

    def canbus_Engineering_Hall(self, _value: Any) -> bool:
        return self._send("4010", "導航－工程學院")

    def canbus_gym(self, _value: Any) -> bool:
        return self._send("4020", "導航－體育館")

    def canbus_Activity_Center(self, _value: Any) -> bool:
        return self._send("4030", "導航－活動中心")

    def canbus_Design(self, _value: Any) -> bool:
        return self._send("4040", "導航－設計學院")

    def canbus_Humanities(self, _value: Any) -> bool:
        return self._send("4050", "導航－人文學院")

    def canbus_Management(self, _value: Any) -> bool:
        return self._send("4060", "導航－管理學院")

    def canbus_Yuntai_Hall(self, _value: Any) -> bool:
        return self._send("4070", "導航－雲泰廳")


class _NoopVolume:
    def set_volume(self, value: int) -> None:
        print(f"[HMI/Volume] 模擬設定音量：{value}%", flush=True)

    def mute(self) -> None:
        print("[HMI/Volume] 模擬靜音", flush=True)


class Dashboard:
    """Compatibility dashboard backed by the uploaded PyQt/Web HMI."""

    STATUS_PATCHES: dict[str, dict[str, Any]] = {
        "wait": {
            "listening": False,
            "processing": False,
            "voiceHeading": "語音助理待命",
            "voiceMessage": "等待喚醒詞",
            "voiceTip": "語音控制系統已連接",
        },
        "record": {
            "listening": True,
            "processing": False,
            "voiceHeading": "正在聆聽…",
            "voiceMessage": "請說出車輛指令",
            "voiceTip": "正在接收語音",
        },
        "record1": {
            "listening": True,
            "processing": False,
            "voiceHeading": "正在確認…",
            "voiceMessage": "請說出確認指令",
            "voiceTip": "確認完成後才會執行",
        },
        "recognition": {
            "listening": False,
            "processing": True,
            "voiceHeading": "正在辨識…",
            "voiceMessage": "Whisper 與語意模型正在處理",
            "voiceTip": "請稍候",
        },
        "register_start": {
            "listening": True,
            "processing": False,
            "voiceHeading": "聲紋註冊中…",
            "voiceMessage": "請依提示說出指定內容",
            "voiceTip": "正在建立駕駛者聲紋",
        },
        "register_over": {
            "listening": False,
            "processing": False,
            "voiceHeading": "聲紋註冊完成",
            "voiceMessage": "駕駛者資料已建立",
            "voiceTip": "系統即將返回待命",
        },
        "register_fail": {
            "listening": False,
            "processing": False,
            "voiceHeading": "聲紋驗證失敗",
            "voiceMessage": "請重新進行聲紋驗證",
            "voiceTip": "未執行受保護指令",
        },
        "register_delet": {
            "listening": True,
            "processing": False,
            "voiceHeading": "刪除聲紋",
            "voiceMessage": "請說出要刪除的駕駛者",
            "voiceTip": "等待確認",
        },
        "register_delet_success": {
            "listening": False,
            "processing": False,
            "voiceHeading": "聲紋已刪除",
            "voiceMessage": "指定駕駛者資料已移除",
            "voiceTip": "系統即將返回待命",
        },
        "register_user": {
            "listening": False,
            "processing": False,
            "voiceHeading": "需要駕駛者註冊",
            "voiceMessage": "請先完成聲紋註冊",
            "voiceTip": "受保護功能尚未執行",
        },
    }

    def __init__(
        self,
        wide_screen_mode: bool = True,
        black_screen_mode: bool = False,
        linux_mode: bool = False,
        config_file_path: str = "./UI_config.txt",
        shared_can_sender: Any = None,
        voice_trigger_callback: Any = None,
    ) -> None:
        self.linux_mode = bool(linux_mode)
        self.is_wide_screen = bool(wide_screen_mode)
        self.black_screen_mode = bool(black_screen_mode)
        self.is_black_screen = self.black_screen_mode
        self.config_file_path = config_file_path
        self._shared_can_sender = shared_can_sender
        self.voice_trigger_callback = voice_trigger_callback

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

        self._recording = False
        self._status = "wait"
        self._state: dict[str, Any] = {
            "connected": True,
            "volume": 50,
            "windows": [0, 0, 0, 0],
            "sunroof": False,
            "lights": "off",
            "headlights": "off",
            "rearLights": "off",
            "signals": "off",
            "canConnected": False,
            "batteryPower": None,
            "batteryTemp": None,
            "vehicleSpeed": None,
            "doors": {
                "frontLeft": False, "frontRight": False,
                "rearLeft": False, "rearRight": False,
            },
            "vehicleAlert": None,
            "chatMessages": [],
            **self.STATUS_PATCHES["wait"],
        }

        self._socket: socket.socket | None = None
        self._socket_lock = threading.Lock()
        self._chat_lock = threading.Lock()
        self._window_command_lock = threading.Lock()
        self._window_command_lock_until = 0.0
        # 由主程式注入；只供 HMI 測試按鈕驗證警告流程，不送控制 CAN。
        self.fault_test_callback: Any = None
        self.vehicle_data_callback: Any = None
        self._door_test_overrides: dict[str, bool] = {}
        self._server: socket.socket | None = None
        self._process: subprocess.Popen[Any] | None = None
        self._closed = threading.Event()

        self.volume_control = self._create_volume_control()
        self.canbus = self._create_canbus()
        self.load_parameters(self.config_file_path)
        self._sync_state_from_legacy_values()

    def _create_volume_control(self) -> Any:
        if VolumeControl is None:
            print(f"[HMI] VolumeControl 載入失敗：{_VOLUME_IMPORT_ERROR}", flush=True)
            return _NoopVolume()
        try:
            return VolumeControl(linux_mode=self.linux_mode)
        except Exception as exc:
            print(f"[HMI] VolumeControl 初始化失敗：{exc}", flush=True)
            return _NoopVolume()

    def _create_canbus(self) -> Any:
        if callable(self._shared_can_sender):
            print(
                "[HMI] 觸控改用語音的共用 CAN sender（不另開 CAN bus）",
                flush=True,
            )
            return _SharedCAN(self._shared_can_sender)
        if os.environ.get("VEHICLE_HMI_ENABLE_CAN", "0") != "1":
            print("[HMI] CAN 預設停用（只更新畫面）", flush=True)
            return _NoopCAN()
        if CANbus_Control is None:
            print(f"[HMI] CANbus_Control 載入失敗：{_CAN_IMPORT_ERROR}", flush=True)
            return _NoopCAN()
        try:
            return CANbus_Control(canbus_mode=self.linux_mode)
        except Exception as exc:
            print(f"[HMI] CAN 初始化失敗，介面仍會啟動：{exc}", flush=True)
            return _NoopCAN()

    @property
    def recording(self) -> bool:
        return self._recording

    @recording.setter
    def recording(self, value: Any) -> None:
        self._recording = bool(value)
        if self._recording:
            self._update_state({
                "listening": True,
                "processing": False,
                "voiceHeading": "正在聆聽…",
                "voiceMessage": "請說出車輛指令",
                "voiceTip": "正在接收語音",
            })
        elif self._status in {"record", "record1"}:
            self.set_status("wait")

    def set_status(self, status_name: str) -> None:
        status = (
            status_name
            if status_name in self.STATUS_PATCHES
            else "wait"
        )
        patch = self.STATUS_PATCHES[status]

        if status != status_name:
            print(
                f"[HMI] 未知狀態 {status_name!r}，改用 wait",
                flush=True,
            )

        # 狀態名稱與畫面內容都相同時，不重複送封包。
        # 若先前 set_voice_text() 改過文字，仍會正常重設為 wait。
        unchanged = (
            status == self._status
            and all(
                self._state.get(key) == value
                for key, value in patch.items()
            )
        )
        if unchanged:
            return

        if os.environ.get("VEHICLE_HMI_DEBUG", "0") == "1":
            print(
                f"[HMI] 狀態切換：{self._status} -> {status}",
                flush=True,
            )

        self._status = status
        self._recording = bool(
            patch.get("listening", False)
        )
        self._update_state(patch)

    def set_voice_text(self, heading: str, message: str, tip: str = "") -> None:
        """Optional helper for showing Whisper/LLM text in the new HMI."""
        self._update_state({
            "voiceHeading": str(heading),
            "voiceMessage": str(message),
            "voiceTip": str(tip),
        })

    def add_chat_message(self, role: str, content: str) -> None:
        """Append one user/assistant/CAN message to the visible LLM history."""
        safe_role = role if role in {"user", "assistant", "alert"} else "assistant"
        clean_content = str(content or "").strip()
        if not clean_content:
            return
        with self._chat_lock:
            messages = list(self._state.get("chatMessages") or [])
            if (safe_role == "assistant" and messages
                    and messages[-1].get("role") == "assistant" and messages[-1].get("streaming")):
                # 串流中的 LLM 泡泡直接定稿，不新增第二個泡泡；前端不重播打字動畫。
                messages[-1] = {"role": "assistant", "content": clean_content, "streamed": True}
            else:
                messages.append({"role": safe_role, "content": clean_content})
            self._update_state({"chatMessages": messages[-24:]})

    def stream_chat_message(self, content: str) -> None:
        """逐字輸出：更新（或建立）最後一個 LLM 泡泡的目前內容。

        生成結束後照常呼叫 add_chat_message("assistant", 最終答案) 定稿。
        """
        clean_content = str(content or "").strip()
        if not clean_content:
            return
        with self._chat_lock:
            messages = list(self._state.get("chatMessages") or [])
            bubble = {"role": "assistant", "content": clean_content, "streaming": True}
            if messages and messages[-1].get("role") == "assistant" and messages[-1].get("streaming"):
                messages[-1] = bubble
            else:
                messages.append(bubble)
            self._update_state({"chatMessages": messages[-24:]})

    def set_can_connected(self, connected: bool) -> None:
        self._update_state({"canConnected": bool(connected)})

    def update_vehicle_data(self, decoded: dict[str, Any]) -> None:
        """將 CAN decoder 欄位轉成 HMI 使用的穩定狀態格式。"""
        patch: dict[str, Any] = {"canConnected": True}
        if "battery_power" in decoded:
            patch["batteryPower"] = round(max(0.0, min(100.0, float(decoded["battery_power"]))), 1)
        if "battery_temp" in decoded:
            patch["batteryTemp"] = round(float(decoded["battery_temp"]), 1)
        speed = decoded.get("current_speed", decoded.get("display_speed"))
        if speed is not None:
            patch["vehicleSpeed"] = round(max(0.0, float(speed)), 1)

        door_names = {
            "front_left": "frontLeft", "front_right": "frontRight",
            "rear_left": "rearLeft", "rear_right": "rearRight",
        }
        if any(name in decoded for name in door_names):
            doors = dict(self._state.get("doors", {}))
            for source, target in door_names.items():
                if source in decoded:
                    doors[target] = bool(decoded[source])
            doors.update(self._door_test_overrides)
            patch["doors"] = doors
        self._update_state(patch)

    def set_vehicle_alert(self, title: str, message: str) -> None:
        self.add_chat_message("alert", str(message))
        self._update_state({
            "vehicleAlert": {"title": str(title), "message": str(message)},
            "voiceHeading": f"車輛警告：{title}",
            "voiceMessage": str(message),
            "voiceTip": "請優先確保行車安全",
        })

    def _sync_state_from_legacy_values(self) -> None:
        volume_percent = 0 if self.mute else max(0, min(100, self.volume * 10 + 40))
        left = 0 if self.window_left == self.minimum else 100
        right = 0 if self.window_right == self.minimum else 100
        lights = "high" if self.far_light else "low" if self.low_light else "off"
        # 遠燈快閃是一次性效果，不保存成持續亮燈狀態。
        signals = "off"
        self._state.update({
            "volume": volume_percent,
            "windows": [left, right, left, right],
            "sunroof": self.window_top != self.minimum,
            "lights": lights,
            "headlights": lights,
            "rearLights": "off",
            "signals": signals,
        })

    def _update_state(self, patch: dict[str, Any]) -> None:
        self._state.update(patch)
        self._send_packet({"kind": "state", "payload": patch})

    def _send_packet(self, packet: dict[str, Any]) -> bool:
        raw = (json.dumps(packet, ensure_ascii=False) + "\n").encode("utf-8")
        with self._socket_lock:
            if self._socket is None:
                return False
            try:
                self._socket.sendall(raw)
                return True
            except OSError:
                self._socket = None
                return False

    def run_dashboard(self) -> None:
        """Launch the browser-based HMI and keep its bridge alive."""
        if not HMI_APP.is_file() or not HMI_UI_DIR.is_dir():
            print(
                "[HMI] 缺少 vehicle_hmi_app.py 或 vehicle_hmi_ui/，無法啟動新介面",
                file=sys.stderr,
                flush=True,
            )
            return

        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        server.settimeout(20.0)
        self._server = server
        host, port = server.getsockname()

        # 預設沿用啟動主程式的 Python；在 Conda 的 LLM 環境執行時，
        # UI 子程序也會使用同一個 Conda Python。
        ui_python = os.environ.get("VEHICLE_HMI_PYTHON", sys.executable)
        if not Path(ui_python).exists():
            ui_python = sys.executable

        command = [
            ui_python,
            str(HMI_APP),
            "--bridge-host",
            str(host),
            "--bridge-port",
            str(port),
            "--ui-dir",
            str(HMI_UI_DIR),
        ]
        if os.environ.get("VEHICLE_HMI_WINDOWED", "0") == "1":
            command.append("--windowed")
        else:
            command.append("--fullscreen")

        child_env = os.environ.copy()

        child_env.setdefault("QT_QPA_PLATFORM", "xcb")
        child_env.setdefault("QT_OPENGL", "software")
        child_env.setdefault("QT_XCB_GL_INTEGRATION", "none")
        child_env.setdefault(
            "QTWEBENGINE_CHROMIUM_FLAGS",
            "--disable-gpu --disable-gpu-compositing",
        )

        print(f"[HMI] 啟動新介面：{' '.join(command)}", flush=True)
        print(
            "[HMI] 圖形環境："
            f"DISPLAY={child_env.get('DISPLAY', '')!r}, "
            f"QT_QPA_PLATFORM={child_env.get('QT_QPA_PLATFORM')!r}",
            flush=True,
        )

        try:
            self._process = subprocess.Popen(
                command,
                cwd=str(APP_DIR),
                env=child_env,
            )
        except OSError as exc:
            print(f"[HMI] 無法啟動新介面：{exc}", file=sys.stderr, flush=True)
            server.close()
            return

        # 以短 timeout 輪詢，若 Qt 子程序提早退出，立即顯示退出碼，
        # 不再只等待 20 秒後回報模糊的連線失敗。
        deadline = time.monotonic() + 20.0
        connection = None
        address = None
        server.settimeout(0.5)

        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                code = self._process.returncode
                print(
                    "[HMI] 介面程序在連線前已退出，"
                    f"returncode={code}",
                    file=sys.stderr,
                    flush=True,
                )
                self.close()
                return

            try:
                connection, address = server.accept()
                break
            except socket.timeout:
                continue
            except OSError as exc:
                print(
                    f"[HMI] Bridge 接收失敗：{exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self.close()
                return

        if connection is None or address is None:
            print(
                "[HMI] 介面程序沒有在 20 秒內連線；"
                "請查看上方瀏覽器啟動錯誤。",
                file=sys.stderr,
                flush=True,
            )
            self.close()
            return

        print(f"[HMI] 新介面已連線：{address}", flush=True)
        with self._socket_lock:
            self._socket = connection
        self._send_packet({"kind": "state", "payload": dict(self._state)})

        try:
            with connection.makefile("r", encoding="utf-8") as stream:
                for line in stream:
                    if self._closed.is_set():
                        break
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        packet = json.loads(line)
                    except json.JSONDecodeError as exc:
                        print(f"[HMI] 忽略無效 JSON：{exc}", flush=True)
                        continue
                    self._handle_bridge_packet(packet)
        except OSError as exc:
            if not self._closed.is_set():
                print(f"[HMI] Bridge 中斷：{exc}", flush=True)
        finally:
            with self._socket_lock:
                try:
                    connection.close()
                except OSError:
                    pass
                self._socket = None
            try:
                server.close()
            except OSError:
                pass
            self._server = None

    def _handle_bridge_packet(self, packet: Any) -> None:
        if not isinstance(packet, dict) or packet.get("kind") != "command":
            return
        command = packet.get("payload")
        if not isinstance(command, dict):
            return
        self._handle_ui_command(command)

    def _handle_ui_command(self, command: dict[str, Any]) -> None:
        command_type = str(command.get("type", ""))
        value = command.get("value")
        print(f"[HMI 按鍵] {json.dumps(command, ensure_ascii=False)}", flush=True)

        # UI 會先照常送出側窗指令、更新狀態及播放動畫，之後鎖住車輛指令十秒；
        # bridge 再檢查一次，避免重複封包繞過畫面端。天窗不包含在此機制內。
        vehicle_button_commands = {
            "lights.set",
            "signals.set",
            "voice.trigger",
        }
        is_side_window_command = (
            command_type.startswith("window.")
            or command_type.startswith("windows.")
        )
        is_vehicle_button_command = (
            is_side_window_command or command_type in vehicle_button_commands
        )
        if (
            command.get("source") == "vehicle-hmi"
            and is_vehicle_button_command
        ):
            now = time.time()
            with self._window_command_lock:
                if now < self._window_command_lock_until:
                    remaining = self._window_command_lock_until - now
                    print(
                        f"[HMI 按鍵] 車窗作動鎖定中，忽略 {command_type}；"
                        f"剩餘 {remaining:.1f} 秒",
                        flush=True,
                    )
                    return

                if is_side_window_command:
                    client_timestamp = command.get("timestamp")
                    try:
                        client_time = float(client_timestamp) / 1000.0
                    except (TypeError, ValueError):
                        client_time = now
                    if abs(client_time - now) > 5.0:
                        client_time = now
                    self._window_command_lock_until = client_time + 10.0

        try:
            if command_type == "volume.set":
                percent = max(0, min(100, int(round(float(value)))))
                if percent == 0:
                    self.mute = True
                    self.volume_control.mute()
                else:
                    self.mute = False
                    self.volume_control.set_volume(percent)
                self.volume = max(self.minimum, min(self.maximum, round((percent - 40) / 10)))
                self._update_state({"volume": percent})

            elif command_type == "door.test" and isinstance(value, dict):
                door_key = str(value.get("door") or "")
                allowed = {"frontLeft", "frontRight", "rearLeft", "rearRight"}
                if door_key not in allowed:
                    return
                opened = bool(value.get("open"))
                if opened:
                    self._door_test_overrides[door_key] = True
                else:
                    self._door_test_overrides.pop(door_key, None)
                doors = dict(self._state.get("doors") or {})
                doors[door_key] = opened
                self._update_state({"doors": doors})
                if callable(self.vehicle_data_callback):
                    source_key = {
                        "frontLeft": "front_left",
                        "frontRight": "front_right",
                        "rearLeft": "rear_left",
                        "rearRight": "rear_right",
                    }[door_key]
                    self.vehicle_data_callback({source_key: opened})

            elif command_type.startswith("window.") and command_type.endswith(".set"):
                index = int(command_type.split(".")[1])
                if isinstance(value, bool):
                    level = 100 if value else 0
                else:
                    level = max(0, min(100, int(round(float(value)))))
                opened = level > 0
                if index in (0, 2):
                    self.window_left = self.maximum if opened else self.minimum
                    self.canbus.canbus_window_left(1 if opened else 0)
                elif index in (1, 3):
                    self.window_right = self.maximum if opened else self.minimum
                    self.canbus.canbus_window_right(1 if opened else 0)
                windows = list(self._state.get("windows", [0, 0, 0, 0]))
                windows[index] = level
                self._update_state({"windows": windows})

            elif command_type == "sunroof.set":
                opened = bool(value)
                self.window_top = self.maximum if opened else self.minimum
                self.canbus.canbus_window_top(self.window_top)
                self._update_state({"sunroof": opened})

            elif command_type == "windows.all.set":
                opened = bool(value)
                self.window_left = self.maximum if opened else self.minimum
                self.window_right = self.maximum if opened else self.minimum
                self.canbus.canbus_window_all(1 if opened else 0)
                # 實車依然送出全車窗 CAN；HMI 車模的左前車窗永遠保持關閉。
                level = 100 if opened else 0
                self._update_state({"windows": [0, level, level, level]})

            elif command_type == "windows.set" and isinstance(value, list) and len(value) == 4:
                windows = [
                    100 if item is True
                    else 0 if item is False
                    else max(0, min(100, int(round(float(item)))))
                    for item in value
                ]
                if all(item == 0 for item in windows):
                    self.window_left = self.minimum
                    self.window_right = self.minimum
                    self.canbus.canbus_window_all(0)
                elif all(item > 0 for item in windows):
                    self.window_left = self.maximum
                    self.window_right = self.maximum
                    self.canbus.canbus_window_all(1)
                else:
                    left_open = windows[0] > 0 or windows[2] > 0
                    right_open = windows[1] > 0 or windows[3] > 0
                    self.canbus.canbus_window_left(1 if left_open else 0)
                    self.canbus.canbus_window_right(1 if right_open else 0)
                    self.window_left = self.maximum if left_open else self.minimum
                    self.window_right = self.maximum if right_open else self.minimum
                self._update_state({"windows": windows})

            elif command_type == "lights.set":
                group = ""
                if isinstance(value, dict):
                    group = str(value.get("group") or "")
                    mode = str(value.get("mode") or "")
                else:
                    mode = str(value)
                previous_mode = str(self._state.get("lights") or "off")
                if group == "head":
                    if mode == "off":
                        self.low_light = False
                        self.far_light = False
                        self.canbus.canbus_low_light(False)
                    elif mode == "low":
                        self.low_light = True
                        self.far_light = False
                        self.canbus.canbus_low_light(True)
                    elif mode == "high":
                        self.low_light = False
                        self.far_light = True
                        self.canbus.canbus_far_light(True)
                    else:
                        return
                    legacy_mode = mode if mode != "off" else str(
                        self._state.get("rearLights") or "off"
                    )
                    self._update_state({
                        "headlights": mode,
                        "lights": legacy_mode,
                    })
                    self.save_parameters(self.config_file_path)
                    return
                if group == "rear":
                    if mode == "off":
                        self.canbus.canbus_driving_light(False)
                    elif mode == "driving":
                        self.canbus.canbus_driving_light(True)
                    elif mode == "brake":
                        self.canbus.canbus_brake_light(True)
                    else:
                        return
                    patch = {
                        "rearLights": mode,
                        "lights": mode if mode != "off" else str(
                            self._state.get("headlights") or "off"
                        ),
                    }
                    if mode != "off":
                        patch["signals"] = "off"
                    self._update_state(patch)
                    self.save_parameters(self.config_file_path)
                    return
                if mode == "off":
                    self.low_light = False
                    self.far_light = False
                    if previous_mode == "driving":
                        self.canbus.canbus_driving_light(False)
                    elif previous_mode == "brake":
                        self.canbus.canbus_brake_light(False)
                    else:
                        self.canbus.canbus_low_light(False)
                elif mode == "low":
                    self.low_light = True
                    self.far_light = False
                    self.canbus.canbus_low_light(True)
                elif mode == "high":
                    self.low_light = False
                    self.far_light = True
                    self.canbus.canbus_far_light(True)
                elif mode == "driving":
                    self.low_light = False
                    self.far_light = False
                    self.canbus.canbus_driving_light(True)
                    self._update_state({"signals": "off"})
                elif mode == "brake":
                    self.low_light = False
                    self.far_light = False
                    self.canbus.canbus_brake_light(True)
                    self._update_state({"signals": "off"})
                else:
                    return
                self._update_state({"lights": mode})

            elif command_type == "signals.set":
                mode = str(value)
                if mode == "flash":
                    self.flash_light = False
                    self._update_state({"signals": "flash"})
                    threading.Thread(
                        target=self.canbus.canbus_flash_light,
                        args=(True,),
                        name="hmi-high-beam-flash",
                        daemon=True,
                    ).start()
                elif mode == "off":
                    self.flash_light = False
                    self._update_state({"signals": "off"})
                    self.canbus.canbus_turn_signal("off")
                elif mode in {"left", "right"}:
                    self.flash_light = False
                    patch = {"signals": mode, "rearLights": "off"}
                    if self._state.get("rearLights") in {"driving", "brake"}:
                        patch["lights"] = "off"
                    self._update_state(patch)
                    self.canbus.canbus_turn_signal(mode)
                    print(
                        f"[HMI] 已更新方向燈動畫並送出 {mode} CAN",
                        flush=True,
                    )

            elif command_type == "voice.trigger":
                accepted = False
                if callable(self.voice_trigger_callback):
                    accepted = bool(self.voice_trigger_callback())

                if accepted:
                    print(
                        "[HMI/VOICE] 語音助理按鍵已觸發人工喚醒",
                        flush=True,
                    )
                    self._update_state({
                        "voiceHeading": "正在啟動語音助理…",
                        "voiceMessage": "請在語音提示後直接說出指令",
                        "voiceTip": "已送出按鍵喚醒要求",
                    })
                else:
                    print(
                        "[HMI/VOICE] 按鍵喚醒未接受：語音流程忙碌或尚未就緒",
                        flush=True,
                    )
                    self._update_state({
                        "voiceHeading": "語音助理忙碌中",
                        "voiceMessage": "請稍候再按一次",
                        "voiceTip": "目前無法開始新的語音指令",
                    })

            self.save_parameters(self.config_file_path)
        except Exception as exc:
            print(f"[HMI] 按鍵命令處理失敗：{exc}", file=sys.stderr, flush=True)

    def load_parameters(self, file_path: str) -> None:
        path = Path(file_path)
        if not path.exists():
            self.save_parameters(file_path)
            return
        try:
            parameters: dict[str, int] = {}
            for line in path.read_text(encoding="utf-8").splitlines():
                if "=" not in line:
                    continue
                key, raw = line.split("=", 1)
                parameters[key.strip()] = int(raw.strip())
            self.volume = parameters.get("volume", self.volume)
            self.window_top = parameters.get("window_top", self.window_top)
            self.window_left = parameters.get("window_left", self.window_left)
            self.window_right = parameters.get("window_right", self.window_right)
            self.ac = parameters.get("ac", self.ac)
            self.fan = parameters.get("fan", self.fan)
            self.low_light = bool(parameters.get("low_light", int(self.low_light)))
            self.far_light = bool(parameters.get("far_light", int(self.far_light)))
            self.flash_light = bool(parameters.get("warning_signal", int(self.flash_light)))
            self.is_black_screen = bool(parameters.get("is_black_screen", int(self.is_black_screen)))
        except Exception as exc:
            print(f"[HMI] 讀取 {file_path} 失敗：{exc}", flush=True)

    def save_parameters(self, file_path: str) -> None:
        try:
            Path(file_path).write_text(
                "\n".join([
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
                ]),
                encoding="utf-8",
            )
        except Exception as exc:
            print(f"[HMI] 儲存 {file_path} 失敗：{exc}", flush=True)

    def preview_control(self, predict: Any) -> None:
        """只更新 HMI 狀態，不呼叫 CAN 或系統音量。

        DRY RUN 使用此方法，讓語音指令仍可在畫面上呈現，
        但不會送出任何實際車輛控制。
        """
        code = str(predict)
        print(f"[HMI] UI 控制狀態更新：code={code}", flush=True)

        if code in {"0300", "4"}:
            self.flash_light = False
            self._update_state({"signals": "off"})

        elif code in {"0301", "5"}:
            self.flash_light = False
            self._update_state({"signals": "flash"})

        elif code in {"1300", "53"}:
            self.flash_light = False
            self._update_state({"signals": "left", "rearLights": "off"})

        elif code in {"1301", "54"}:
            self.flash_light = False
            self._update_state({"signals": "right", "rearLights": "off"})

        elif code in {"1302", "55"}:
            self.flash_light = False
            self._update_state({"signals": "off"})

        elif code in {"0400", "6"}:
            self.far_light = False
            mode = "low" if self.low_light else "off"
            self._update_state({"lights": mode, "headlights": mode})

        elif code in {"0401", "7"}:
            self.far_light = True
            self.low_light = False
            self._update_state({"lights": "high", "headlights": "high"})

        elif code in {"0500", "8"}:
            self.low_light = False
            mode = "high" if self.far_light else "off"
            self._update_state({"lights": mode, "headlights": mode})

        elif code in {"0501", "9"}:
            self.low_light = True
            self.far_light = False
            self._update_state({"lights": "low", "headlights": "low"})

        elif code in {"1400", "56", "1500", "58"}:
            self._update_state({
                "lights": str(self._state.get("headlights") or "off"),
                "rearLights": "off",
            })

        elif code in {"1401", "57"}:
            self._update_state({
                "lights": "driving", "rearLights": "driving", "signals": "off"
            })

        elif code in {"1501", "59"}:
            self._update_state({
                "lights": "brake", "rearLights": "brake", "signals": "off"
            })

        elif code in {"0600", "10", "0602"}:
            self.window_top = self.minimum
            self._update_state({"sunroof": False})

        elif code in {"0601", "11", "0603"}:
            self.window_top = self.maximum
            self._update_state({"sunroof": True})

        elif code in {"1200", "35"}:
            self.window_left = self.minimum
            self.window_right = self.minimum
            self._update_state({"windows": [0, 0, 0, 0]})

        elif code in {"1201", "36"}:
            self.window_left = self.maximum
            self.window_right = self.maximum
            self._update_state({"windows": [100, 100, 100, 100]})

        elif code in {"0700", "14", "0703"}:
            self.window_left = self.minimum
            windows = list(
                self._state.get("windows", [0, 0, 0, 0])
            )
            windows[0] = 0
            windows[2] = 0
            self._update_state({"windows": windows})

        elif code in {"0701", "15", "0702"}:
            self.window_left = self.maximum
            windows = list(
                self._state.get("windows", [0, 0, 0, 0])
            )
            windows[0] = 100
            windows[2] = 100
            self._update_state({"windows": windows})

        elif code in {"0800", "18", "0803"}:
            self.window_right = self.minimum
            windows = list(
                self._state.get("windows", [0, 0, 0, 0])
            )
            windows[1] = 0
            windows[3] = 0
            self._update_state({"windows": windows})

        elif code in {"0801", "19", "0802"}:
            self.window_right = self.maximum
            windows = list(
                self._state.get("windows", [0, 0, 0, 0])
            )
            windows[1] = 100
            windows[3] = 100
            self._update_state({"windows": windows})

        elif code in {"0900", "22"}:
            self.mute = True
            self.volume_temp = self.volume
            self.volume = 0
            self._update_state({"volume": 0})

        elif code in {"0901", "23"}:
            if self.mute:
                self.mute = False
                self.volume = self.volume_temp or self.minimum
            percent = max(
                0,
                min(100, self.volume * 10 + 40),
            )
            self._update_state({"volume": percent})

        elif code in {"0902", "24"}:
            if self.mute:
                self.mute = False
                self.volume = self.volume_temp or self.minimum
            if self.volume > self.minimum:
                self.volume -= 1
            self._update_state({
                "volume": self.volume * 10 + 40
            })

        elif code in {"0903", "25"}:
            if self.mute:
                self.mute = False
                self.volume = self.volume_temp or self.minimum
            if self.volume < self.maximum:
                self.volume += 1
            self._update_state({
                "volume": self.volume * 10 + 40
            })

        elif code in {"1000", "26"}:
            self.ac_off = True
            self.ac_temp = self.ac
            self.ac = 12
            self.set_voice_text(
                "空調已關閉",
                "DRY RUN：未送出實際控制",
                "畫面預覽模式",
            )

        elif code in {"1001", "27"}:
            if self.ac_off:
                self.ac_off = False
                self.ac = self.ac_temp or 24
            self.set_voice_text(
                "空調已開啟",
                f"設定溫度 {self.ac} 度",
                "DRY RUN：未送出實際控制",
            )

        elif code in {"1002", "28"}:
            if self.ac_off:
                self.ac_off = False
                self.ac = self.ac_temp or 24
            if self.ac > self.ac_min:
                self.ac -= 3
            self.set_voice_text(
                "已降低溫度",
                f"目前設定 {self.ac} 度",
                "DRY RUN：未送出實際控制",
            )

        elif code in {"1003", "29"}:
            if self.ac_off:
                self.ac_off = False
                self.ac = self.ac_temp or 24
            if self.ac < self.ac_max:
                self.ac += 3
            self.set_voice_text(
                "已提高溫度",
                f"目前設定 {self.ac} 度",
                "DRY RUN：未送出實際控制",
            )

        elif code in {"1102", "31"}:
            if self.fan > self.minimum:
                self.fan -= 1
            self.set_voice_text(
                "已降低風量",
                f"目前風量 {self.fan}",
                "DRY RUN：未送出實際控制",
            )

        elif code in {"1103", "32"}:
            if self.fan < self.maximum:
                self.fan += 1
            self.set_voice_text(
                "已提高風量",
                f"目前風量 {self.fan}",
                "DRY RUN：未送出實際控制",
            )

        elif code in {"1104", "33"}:
            self.fan = self.minimum
            self.set_voice_text(
                "風量已調至最低",
                f"目前風量 {self.fan}",
                "DRY RUN：未送出實際控制",
            )

        elif code in {"1105", "34"}:
            self.fan = self.maximum
            self.set_voice_text(
                "風量已調至最高",
                f"目前風量 {self.fan}",
                "DRY RUN：未送出實際控制",
            )

        else:
            print(
                f"[HMI] 沒有可預覽的 command code：{code}",
                flush=True,
            )

        self.save_parameters(self.config_file_path)

    def control(self, predict: Any) -> bool:
        """更新 HMI，並嘗試執行實際硬體控制。

        執行順序固定為：
        1. 先更新 HMI。
        2. 再呼叫 CAN／系統音量。
        3. 硬體失敗時保留 UI 狀態，不讓例外往外中斷。
        """
        code = str(predict)

        # 舊版的螢幕黑屏旗標仍保留。
        if code in {"0100", "1"}:
            if (
                not self.is_black_screen
                and self.black_screen_mode
            ):
                self.is_black_screen = True
        elif code in {"0101", "2"}:
            if (
                self.is_black_screen
                and self.black_screen_mode
            ):
                self.is_black_screen = False

        # 先更新畫面。即使 can0 DOWN，畫面也必須反應。
        self.preview_control(code)

        try:
            if code in {"0300", "4"}:
                self.canbus.canbus_flash_light(False)

            elif code in {"0301", "5"}:
                self.canbus.canbus_flash_light(True)

            elif code in {"0400", "6"}:
                self.canbus.canbus_far_light(False)

            elif code in {"0401", "7"}:
                self.canbus.canbus_far_light(True)

            elif code in {"0500", "8"}:
                self.canbus.canbus_low_light(False)

            elif code in {"0501", "9"}:
                self.canbus.canbus_low_light(True)

            elif code in {"1400", "56"}:
                self.canbus.canbus_driving_light(False)

            elif code in {"1401", "57"}:
                self.canbus.canbus_driving_light(True)

            elif code in {"1500", "58"}:
                self.canbus.canbus_brake_light(False)

            elif code in {"1501", "59"}:
                self.canbus.canbus_brake_light(True)

            elif code in {"1300", "53"}:
                self.canbus.canbus_turn_signal("left")

            elif code in {"1301", "54"}:
                self.canbus.canbus_turn_signal("right")

            elif code in {"1302", "55"}:
                self.canbus.canbus_turn_signal("off")

            elif code in {"0600", "10", "0602"}:
                self.canbus.canbus_window_top(
                    self.window_top
                )

            elif code in {"0601", "11", "0603"}:
                self.canbus.canbus_window_top(
                    self.window_top
                )

            elif code in {"1200", "35"}:
                self.canbus.canbus_window_all(0)

            elif code in {"1201", "36"}:
                self.canbus.canbus_window_all(1)

            elif code in {"0700", "14", "0703"}:
                self.canbus.canbus_window_left(0)

            elif code in {"0701", "15", "0702"}:
                self.canbus.canbus_window_left(1)

            elif code in {"0800", "18", "0803"}:
                self.canbus.canbus_window_right(0)

            elif code in {"0801", "19", "0802"}:
                self.canbus.canbus_window_right(1)

            elif code in {"0900", "22"}:
                self.volume_control.mute()

            elif code in {"0901", "23", "0902", "24",
                          "0903", "25"}:
                percent = int(
                    self._state.get("volume", 50)
                )
                self.volume_control.set_volume(percent)

        except Exception as exc:
            print(
                "[HMI/HW] 實際控制失敗，"
                f"但 UI 已完成更新：code={code}, "
                f"error={exc}",
                file=sys.stderr,
                flush=True,
            )
            self.set_voice_text(
                "畫面已更新",
                "實際車輛控制失敗",
                f"CAN／硬體錯誤：{exc}",
            )
            return False

        return True

    def close(self) -> None:
        self._closed.set()
        with self._socket_lock:
            if self._socket is not None:
                try:
                    self._socket.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    self._socket.close()
                except OSError:
                    pass
                self._socket = None
        if self._server is not None:
            try:
                self._server.close()
            except OSError:
                pass
            self._server = None
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._process.kill()
        self._process = None

    def on_closing(self) -> None:
        self.close()


if __name__ == "__main__":
    dashboard = Dashboard(wide_screen_mode=False, black_screen_mode=False, linux_mode=False)

    def demo_statuses() -> None:
        sequence = ["wait", "record", "recognition", "register_over", "wait"]
        while True:
            for status in sequence:
                time.sleep(2)
                dashboard.set_status(status)

    threading.Thread(target=demo_statuses, daemon=True).start()
    dashboard.run_dashboard()
