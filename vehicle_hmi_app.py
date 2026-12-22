#!/usr/bin/env python3
"""PyQt5 HMI process used by Dashboard_GUI_v2.

The voice/Whisper program owns the microphone.  This process only renders the
offline HTML interface and exchanges JSON state/commands over localhost.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Any


# Only the Qt display process uses GLX. Keep explicit deployment overrides.
os.environ.setdefault("QT_XCB_GL_INTEGRATION", "xcb_glx")
os.environ.setdefault("QT_OPENGL", "desktop")
os.environ.setdefault(
    "QTWEBENGINE_CHROMIUM_FLAGS",
    "--enable-webgl --ignore-gpu-blocklist --disable-software-rasterizer",
)
if os.environ.get("VEHICLE_HMI_NO_SANDBOX", "0") == "1":
    os.environ["QTWEBENGINE_DISABLE_SANDBOX"] = "1"

try:
    from PyQt5.QtCore import QObject, Qt, QUrl, pyqtSignal, pyqtSlot
    from PyQt5.QtWebChannel import QWebChannel
    from PyQt5.QtWebEngineWidgets import QWebEngineSettings, QWebEngineView
    from PyQt5.QtWidgets import QApplication
    from hmi_recovery import DisplayRecovery
except ImportError as exc:
    print("[HMI] Conda 環境缺少 PyQt5 / PyQtWebEngine", file=sys.stderr)
    print(
        "[HMI] 請安裝：conda install -c conda-forge pyqt=5.15 pyqtwebengine=5.15",
        file=sys.stderr,
    )
    raise SystemExit(1) from exc


MUSIC_SUFFIXES = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac"}


def scan_music_library(music_dir: Path) -> list[dict[str, str]]:
    """Scan a local folder and return browser-safe file URLs in stable order."""
    resolved_dir = music_dir.resolve()
    if not resolved_dir.is_dir():
        return []
    tracks: list[dict[str, str]] = []
    candidates = sorted(
        resolved_dir.rglob("*"),
        key=lambda path: path.name.casefold(),
    )
    for path in candidates:
        if not path.is_file() or path.suffix.lower() not in MUSIC_SUFFIXES:
            continue
        tracks.append({
            "name": path.name,
            "url": QUrl.fromLocalFile(str(path.resolve())).toString(),
        })
        if len(tracks) >= 500:
            break
    return tracks


class VehicleBridge(QObject):
    """Bridge exposed to JavaScript through QWebChannel."""

    stateChanged = pyqtSignal(str)

    def __init__(
        self,
        host: str,
        port: int,
        music_dir: Path,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._music_dir = music_dir.resolve()
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._window_lock_end = 0.0
        self._closed = threading.Event()
        self._state: dict[str, Any] = {"connected": False}
        self._socket = socket.create_connection((host, port), timeout=10.0)
        self._socket.settimeout(None)
        self._state["connected"] = True
        self._reader = threading.Thread(
            target=self._read_loop,
            name="vehicle-hmi-bridge",
            daemon=True,
        )
        self._reader.start()

    @pyqtSlot(str)
    def sendCommand(self, raw_command: str) -> None:  # noqa: N802
        """Receive a JSON command from the UI and forward it to Dashboard."""
        try:
            command = json.loads(raw_command)
        except json.JSONDecodeError as exc:
            print(f"[HMI] 忽略無效 UI JSON：{exc}", file=sys.stderr, flush=True)
            return
        if not isinstance(command, dict):
            return
        if str(command.get("type", "")).startswith(("window.", "windows.")):
            self._window_lock_end = time.monotonic() + 10.0
        self._send_packet({"kind": "command", "payload": command})

    @pyqtSlot(result=str)
    def getState(self) -> str:  # noqa: N802
        """Return the latest complete state when the HTML page becomes ready."""
        with self._state_lock:
            state = dict(self._state)
        remaining = int(1000 * (self._window_lock_end - time.monotonic()))
        if remaining > 0:
            state["_windowLockMs"] = remaining
        return json.dumps(state, ensure_ascii=False)

    @pyqtSlot(result=str)
    def getMusicLibrary(self) -> str:  # noqa: N802
        """Return playable files from the project's persistent music folder."""
        if not self._music_dir.is_dir():
            return "[]"
        try:
            tracks = scan_music_library(self._music_dir)
        except OSError as exc:
            print(f"[HMI/MUSIC] 無法掃描歌單：{exc}", file=sys.stderr, flush=True)
            tracks = []
        print(
            f"[HMI/MUSIC] 已從 {self._music_dir} 載入 {len(tracks)} 首歌曲",
            flush=True,
        )
        return json.dumps(tracks, ensure_ascii=False)

    def _send_packet(self, packet: dict[str, Any]) -> None:
        raw = (json.dumps(packet, ensure_ascii=False) + "\n").encode("utf-8")
        with self._lock:
            if self._closed.is_set():
                return
            try:
                self._socket.sendall(raw)
            except OSError as exc:
                print(f"[HMI] 無法傳送命令：{exc}", file=sys.stderr, flush=True)

    def _read_loop(self) -> None:
        try:
            with self._socket.makefile("r", encoding="utf-8") as stream:
                for line in stream:
                    if self._closed.is_set():
                        break
                    try:
                        packet = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(packet, dict) or packet.get("kind") != "state":
                        continue
                    patch = packet.get("payload")
                    if not isinstance(patch, dict):
                        continue
                    with self._state_lock:
                        self._state.update(patch)
                    self.stateChanged.emit(json.dumps(patch, ensure_ascii=False))
        except OSError as exc:
            if not self._closed.is_set():
                print(f"[HMI] 主程式連線中斷：{exc}", file=sys.stderr, flush=True)
        finally:
            with self._state_lock:
                self._state["connected"] = False
            self.stateChanged.emit('{"connected": false}')

    @pyqtSlot()
    def close(self) -> None:
        if self._closed.is_set():
            return
        self._closed.set()
        with self._lock:
            try:
                self._socket.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self._socket.close()
            except OSError:
                pass


class HmiView(QWebEngineView):
    def keyPressEvent(self, event: Any) -> None:
        if event.key() == Qt.Key_Escape:
            if self.isFullScreen():
                self.showNormal()
            else:
                self.close()
            return
        super().keyPressEvent(event)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="車輛語音助理 HMI 子程序")
    parser.add_argument("--bridge-host", required=True)
    parser.add_argument("--bridge-port", required=True, type=int)
    parser.add_argument("--ui-dir", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--windowed", action="store_true")
    mode.add_argument("--fullscreen", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    html_path = (args.ui_dir / "index.html").resolve()
    if not html_path.is_file():
        print(f"[HMI] 找不到介面：{html_path}", file=sys.stderr)
        return 1

    app = QApplication([sys.argv[0]])
    app.setApplicationName("Vehicle HMI")

    configured_music_dir = os.environ.get("YUNTECH_MUSIC_DIR")
    music_dir = (
        Path(configured_music_dir).expanduser()
        if configured_music_dir
        else args.ui_dir.parent / "歌單"
    )

    try:
        bridge = VehicleBridge(args.bridge_host, args.bridge_port, music_dir)
    except OSError as exc:
        print(f"[HMI] 無法連接主程式：{exc}", file=sys.stderr)
        return 1

    view = HmiView()
    view.setWindowTitle("車輛語音助理")
    view.setContextMenuPolicy(Qt.NoContextMenu)
    app.aboutToQuit.connect(bridge.close)

    recovery = DisplayRecovery(view, QUrl.fromLocalFile(str(html_path)), bridge)
    app.aboutToQuit.connect(recovery.stop)
    recovery.load()
    if args.windowed:
        view.resize(1280, 720)
        view.show()
    else:
        view.showFullScreen()
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
