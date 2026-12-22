"""Display-only smoke test. Never import the vehicle controller or open a CAN socket."""
import json, sys, os, time, traceback
from pathlib import Path
out=Path(__file__).resolve().parent
root=out.parents[2]
sys.path.insert(0,str(root))
os.environ.setdefault('QT_QPA_PLATFORM','xcb')
from vehicle_hmi_app import (HmiView, QApplication, QObject, pyqtSignal, pyqtSlot,
    QWebChannel,QWebEngineSettings,QUrl)
from PyQt5.QtCore import QTimer, QEventLoop
from PyQt5.QtWebEngineWidgets import QWebEnginePage
class Page(QWebEnginePage):
    def javaScriptConsoleMessage(self,level,text,line,source):
        print(level,text[:360],line,source[-45:],flush=True)
class Fake(QObject):
    stateChanged=pyqtSignal(str)
    @pyqtSlot(str)
    def sendCommand(self,raw):
        commands.append(json.loads(raw))
    @pyqtSlot(result=str)
    def getState(self):
        return json.dumps({'connected':True,'windows':[0]*4,'doors':{},'headlights':'off','rearLights':'off','signals':'off'})
    @pyqtSlot(result=str)
    def getMusicLibrary(self):return '[]'
    def emit(self,**patch):self.stateChanged.emit(json.dumps(patch))
commands=[]
app=QApplication([])
view=HmiView()
view.setWindowTitle('YunTech ONE — GPU test • no CAN')
page=Page(view)
view.setPage(page)
view.settings().setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls,True)
view.settings().setAttribute(QWebEngineSettings.WebGLEnabled,True)
channel=QWebChannel(page)
bridge=Fake()
channel.registerObject('vehicleBridge',bridge)
page.setWebChannel(channel)
view.resize(1280,720)
def wait(ms):
    loop=QEventLoop()
    QTimer.singleShot(ms,loop.quit)
    loop.exec_()
def js(code):
    result=[]
    page.runJavaScript(code,lambda r:result.append(r))
    for _ in range(150):
        if result: return result[0]
        wait(10)
    raise RuntimeError('No JS response')
def snap(name):
    assert view.grab().save(str(out/(name+'.png')))
def test():
    t=time.monotonic()
    view.load(QUrl.fromLocalFile(str(root/'vehicle_hmi_ui'/'index.html')))
    view.show()
    wait(900)
    for _ in range(48):
        if js("!!document.querySelector('#car-stage.model-active')"):break
        wait(220)
    print('ready seconds',round(time.monotonic()-t,2),flush=True)
    info=js("""(()=>{const c=document.querySelector('#one-model');return [navigator.userAgent,c&&c.dataset.renderer,c&&c.width,c&&c.height,document.querySelector('#bridge-status').textContent]})()""")
    print(info,flush=True)
    wait(300);snap('dashboard')
    assert info and 'nvidia' in str(info[1]).lower()
    assert js("!!document.querySelector('#car-stage.model-active')")
    js("""window.framesONE=0;window.firstONE=null;window.lastONE=null;
    const renderONE=THREE.WebGLRenderer.prototype.render;
    const origDraw=WebGL2RenderingContext.prototype.drawElements;
    WebGL2RenderingContext.prototype.drawElements=function(...args){
       if(this.canvas.id==='one-model'&&args[1]===window.leadCount) {
           let t=performance.now();if(!firstONE)firstONE=t;lastONE=t;framesONE++;
       }
       if(!window.leadCount)window.leadCount=args[1];
       return origDraw.apply(this,args)
    }""")
    bridge.emit(windows=[100,100,100,100])
    wait(3050)
    snap('windows')
    print('window state, frames, duration ms',js("[document.getElementById('car-stage').dataset.windows,framesONE,lastONE-firstONE]"),flush=True)
    assert js("document.querySelector('#car-stage').dataset.windows==='0111'")
    wait(1200)
    snap('after-window')
    assert js("!!document.querySelector('#car-stage.model-active:not(.detail-view)')")
    bridge.emit(doors={'rearLeft':True})
    wait(420);snap('door')
    assert js("!!document.querySelector('#door-rear-left.open') && !document.querySelector('.model-active')")
    bridge.emit(doors={},headlights='low',signals='right',sunroof=True)
    wait(450);snap('lamps')
    assert js("!!document.querySelector('.model-active.lights-low.signal-right.sunroof-open')")
    assert not commands, commands
    js("""document.querySelector('[data-all-windows=close]').click()""")
    wait(300)
    assert len(commands)==1 and commands[0]['type']=='windows.all.set' and commands[0]['value']==False, commands
    assert js("document.querySelector('[data-all-windows=open]').disabled")
    wait(10100)
    assert js("""!document.querySelector('[data-all-windows=open]').disabled &&
        document.querySelector('[data-window="0"] button').disabled &&
        document.querySelector('[data-window="1"] button').disabled""")
    print('PASS: model, state-only packets, doors, lamps, command and lock',flush=True)
try:test()
finally:
    view.close()
    app.processEvents()
