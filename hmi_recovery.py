"""Recover just the local HTML display, keeping its Qt bridge and CAN owner alive."""
import logging
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PyQt5.QtCore import QEvent, QObject, Qt, QTimer, QUrl
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import QLabel
from PyQt5.QtWebChannel import QWebChannel
from PyQt5.QtWebEngineWidgets import QWebEnginePage, QWebEngineSettings


def _logger():
    log = logging.getLogger("vehicle.display")
    if not log.handlers:
        log.setLevel(logging.INFO)
        log.propagate = False
        log.addHandler(logging.StreamHandler())
        try:
            path = Path.home() / ".cache" / "Vehicle HMI" / "display.log"
            path.parent.mkdir(parents=True, exist_ok=True)
            log.addHandler(RotatingFileHandler(path, maxBytes=256 * 1024, backupCount=2))
        except OSError as exc:
            log.warning("Cannot open display log: %s", exc)
        for handler in log.handlers:
            handler.setFormatter(logging.Formatter("%(asctime)s [HMI] %(message)s"))
    return log


def memory_mib():
    """Linux reports MemAvailable and SwapFree in KiB."""
    try:
        stats = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            if key in ("MemAvailable", "SwapFree"):
                stats[key] = int(value.split()[0]) // 1024
        return stats["MemAvailable"], stats["SwapFree"]
    except (OSError, ValueError, KeyError):
        return None


class ModelPage(QWebEnginePage):
    def javaScriptConsoleMessage(self, level, message, line, source):
        if message.startswith("[ONE] "):
            _logger().info("%s", message[:240])
        else:
            super().javaScriptConsoleMessage(level, message, line, source)


class DisplayRecovery(QObject):
    """Only load the local entry page. Never replay a command or restart the backend."""

    def __init__(self, view, url, bridge, page_type=ModelPage):
        super().__init__(view)
        self.view = view
        self.bridge = bridge
        self.page_type = page_type
        self.page = None
        self.url = QUrl(url)
        self.log = _logger()
        self.cover = QLabel(view)
        self.cover.setAlignment(Qt.AlignCenter)
        self.cover.setStyleSheet("background:#090f14;color:#badbd8;font-size:18px")
        self.cover.setGeometry(view.rect())
        view.installEventFilter(self)
        self.active = False
        self.ready = False
        self.failed = 0
        self.generation = 0
        self.model_enabled = False
        self.normal_since = None
        self.retry = QTimer(self)
        self.retry.setSingleShot(True)
        self.retry.timeout.connect(self.load)
        self.watchdog = QTimer(self)
        self.watchdog.setSingleShot(True)
        self.watchdog.timeout.connect(lambda: self._failure("page/bridge readiness timeout"))
        self.monitor = QTimer(self)
        self.monitor.setInterval(3000)
        self.monitor.timeout.connect(self._check_memory)

    def _new_page(self):
        # A killed Qt 5 renderer can leave the old web-channel transport unusable.
        # Only the channel is page-scoped. The Python bridge keeps its live socket.
        old = self.page
        if old is not None:
            old.renderProcessTerminated.disconnect(self._terminated)
            old.loadFinished.disconnect(self._loaded)
            old.setWebChannel(None)
            self.channel.deregisterObject(self.bridge)
        self.page = self.page_type(self)
        self.page.setBackgroundColor(QColor("#090f14"))
        self.page.settings().setAttribute(QWebEngineSettings.WebGLEnabled, True)
        self.page.settings().setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        self.channel = QWebChannel(self.page)
        self.channel.registerObject("vehicleBridge", self.bridge)
        self.page.setWebChannel(self.channel)
        self.view.setPage(self.page)
        if old is not None:
            old.deleteLater()
        self.page.renderProcessTerminated.connect(self._terminated)
        self.page.loadFinished.connect(self._loaded)

    def eventFilter(self, obj, event):
        if obj is self.view:
            if event.type() == QEvent.Resize:
                self.cover.setGeometry(obj.rect())
            elif event.type() == QEvent.Close:
                self.stop()
        return False

    def stop(self):
        self.active = False
        self.generation += 1
        self.monitor.stop()
        self.watchdog.stop()
        self.retry.stop()

    def _message(self, text):
        self.cover.setText(text)
        self.cover.show()
        self.cover.raise_()

    def load(self):
        self.active = True
        self.generation += 1
        self.ready = self.model_enabled = False
        self.normal_since = None
        self._new_page()
        self._message("正在恢復車輛介面…" if self.failed else "正在載入車輛介面…")
        url = QUrl(self.url)
        url.setQuery(f"display={self.generation}")
        self.watchdog.start(30000)
        self.page.load(url)

    def _terminated(self, status, code):
        self._failure(f"renderer terminated status={int(status)} exit={code}")

    def _failure(self, reason):
        if not self.active or self.retry.isActive():
            return
        self.generation += 1
        self.ready = False
        self.watchdog.stop()
        self.monitor.stop()
        self.failed += 1
        delay = min(60, 2 ** min(self.failed - 1, 6))
        self.log.warning("%s; retry=%ds memory_mib(available,swap_free)=%s",
                         reason, delay, memory_mib())
        self._message(f"車輛介面暫時中斷，將於 {delay} 秒後重試")
        self.retry.start(delay * 1000)

    def _loaded(self, ok):
        if not self.active or self.retry.isActive():
            return
        if not ok:
            self._failure("load failed")
            return
        self.log.info("page loaded generation=%d; waiting for state", self.generation)
        self._probe(self.generation)

    def _probe(self, generation):
        if not self.active or generation != self.generation or self.ready:
            return

        def complete(result):
            if not self.active or generation != self.generation or self.ready:
                return
            if result != str(generation):
                QTimer.singleShot(200, lambda: self._probe(generation))
                return
            self.ready = True
            self.ready_at = time.monotonic()
            self.watchdog.stop()
            self.cover.hide()
            self.log.info("display ready generation=%d pid=%s memory_mib=%s",
                          generation, self.page.renderProcessPid(), memory_mib())
            self._check_memory(initial=True)
            self.monitor.start()

        self.page.runJavaScript("document.documentElement.dataset.hmiReady || ''", complete)

    def _check_memory(self, initial=False):
        # Keep the dashboard interactive on the original PNGs during pressure.
        # Require sustained headroom before allocating GPU textures again.
        if not self.active or not self.ready:
            return
        now = time.monotonic()
        if now - self.ready_at >= 90:
            self.failed = 0
        mem = memory_mib()
        critical = mem and (mem[0] < 256 or (mem[0] < 512 and mem[1] < 256))
        # A second renderer crash in the same recovery window calls for
        # more headroom. A single transient dip should not pin the UI to PNG.
        reserve, delay = (1280, 30) if self.failed > 1 else (768, 6)
        enough = mem is None or mem[0] >= reserve
        if not enough:
            self.normal_since = None
        elif self.normal_since is None:
            self.normal_since = now
        if self.model_enabled:
            if not critical:
                return
            self.model_enabled = False
        else:
            if critical or (initial and self.failed):
                if initial:
                    self.log.warning("starting with original images; memory_mib=%s", mem)
                return
            if not initial and (self.normal_since is None or now - self.normal_since < delay):
                return
            self.model_enabled = True
        compact = bool(mem and mem[0] < 1280)
        self.log.info("GPU model requested=%s compact=%s memory_mib=%s",
                      self.model_enabled, compact, mem)
        self.page.runJavaScript("if(window.setVehicleModelEnabled) window.setVehicleModelEnabled("
                                + f"{str(self.model_enabled).lower()}, {str(compact).lower()})")
