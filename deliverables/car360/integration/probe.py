import sys,os
from PyQt5.QtCore import QTimer,Qt,QUrl
from PyQt5.QtWebEngineWidgets import QWebEngineView,QWebEngineSettings
from PyQt5.QtWidgets import QApplication
app=QApplication([])
v=QWebEngineView()
v.resize(260,120)
v.settings().setAttribute(QWebEngineSettings.WebGLEnabled, True)
v.settings().setAttribute(QWebEngineSettings.Accelerated2dCanvasEnabled, True)
def done(res):
    print('WebGL',res,flush=True)
    app.exit(0 if res and 'nvidia' in str(res).lower() else 1)
def test(ok):
    v.page().runJavaScript("""(()=>{ const gl=document.createElement('canvas').getContext('webgl2')||document.createElement('canvas').getContext('webgl');if(!gl)return navigator.userAgent;const ext=gl.getExtension('WEBGL_debug_renderer_info');return [gl.getParameter(gl.VERSION),gl.getParameter(ext?ext.UNMASKED_RENDERER_WEBGL:gl.RENDERER)]})()""",done)
v.loadFinished.connect(test)
v.setHtml('<html><body style="background:#123;color:white">YunTech ONE GPU test</body></html>')
v.show()
QTimer.singleShot(12000,lambda: app.exit(2))
sys.exit(app.exec_())
