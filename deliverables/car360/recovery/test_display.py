"""Qt display integration test. Only this test's isolated renderer may be killed."""
import json
import logging
import os
from pathlib import Path
import signal
import socket
import sys
import time

out = Path(__file__).resolve().parent
root = out.parents[2]
sys.path.insert(0, str(root))
os.environ.setdefault('QT_QPA_PLATFORM', 'xcb')
from vehicle_hmi_app import (VehicleBridge, DisplayRecovery, QApplication, QWebChannel,
                             HmiView, QWebEngineSettings, QUrl)
from PyQt5.QtCore import QTimer, QEventLoop
import hmi_recovery
logger = logging.getLogger('vehicle.display')
logger.setLevel(logging.INFO)
logger.addHandler(logging.StreamHandler())
logger.propagate = False
initial_memory_reader=hmi_recovery.memory_mib

def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec_()

def until(predicate, seconds=15):
    deadline = time.monotonic() + seconds
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError(predicate)
        wait(60)

def js(script):
    result = []
    guard.page.runJavaScript(script, result.append)
    until(lambda: result, 3)
    return result[0]

def patch(**state):
    peer.sendall((json.dumps({'kind':'state','payload':state})+'\n').encode())

def stop_test_renderer():
    pid = guard.page.renderProcessPid()
    proc = Path('/proc') / str(pid)
    assert pid > 1 and b'--type=renderer' in (proc/'cmdline').read_bytes()
    # Never signal an unrelated process, including another open HMI.
    parent = pid
    while parent != os.getpid():
        assert parent > 1
        parent = int((Path('/proc')/str(parent)/'stat').read_text().rsplit(')',1)[1].split()[1])
    os.kill(pid,signal.SIGKILL)

def check_rotation():
    from PyQt5.QtCore import Qt, QPoint, QPointF, QEvent
    from PyQt5.QtGui import QMouseEvent
    from PyQt5.QtTest import QTest
    outdir = out.parent/'free-view'
    outdir.mkdir(exist_ok=True)
    js("""(() => {
      const p = THREE.PerspectiveCamera.prototype, look = p.lookAt;
      p.lookAt = function(...args) {
        if (this.fov === 24) window.cameraXYZ = this.position.toArray();
        return look.apply(this,args);
      };
    })()""")
    def camera():
        return js("window.cameraXYZ")
    def drag(dx,dy=0):
        before = camera()
        x,y = js("""(() => {const r=document.getElementById('one-model').getBoundingClientRect();
                    return [Math.round(r.x+r.width/2), Math.round(r.y+r.height/2)]})()""")
        target = view.focusProxy()
        start, end = QPoint(x,y), QPoint(x+dx,y+dy)
        QTest.mousePress(target,Qt.LeftButton,Qt.NoModifier,start)
        wait(65)
        QApplication.sendEvent(target,QMouseEvent(QEvent.MouseMove,QPointF(end),Qt.NoButton,Qt.LeftButton,Qt.NoModifier))
        wait(85)
        QTest.mouseRelease(target,Qt.LeftButton,Qt.NoModifier,end)
        until(lambda:camera() and camera()!=before, 2)
        return camera()
    def snap(name):
        wait(90)
        assert view.grab().save(str(outdir/(name+'.png')))
    pose = drag(18,-18)
    for lamp in ['low','high','flash']:
        js(f"""document.querySelector('#headlights [data-headlight="{lamp}"]').click()""")
        wait(100)
        assert pose == camera(), lamp
        if lamp == 'low': snap('low')
        pose = drag(-12,4)
    patch(headlights='off',rearLights='brake',sunroof=True)
    wait(1300)
    assert pose == camera()
    pose = drag(-124)
    snap('brake')
    for direction in ['left','right']:
        patch(signals=direction)
        wait(100)
        assert camera() == pose
        pose = drag(-6)
        snap(direction)
        wait(600)
        assert camera() == pose
    patch(windows=[0,100,100,100])
    until(lambda:js("!!document.querySelector('.model-active.detail-view')"))
    assert camera() == pose
    pose = drag(35,-30)
    wait(5600)
    assert camera() == pose
    print('PASS: Qt pointer drag during lights, signals, sunroof and windows; no camera reset',flush=True)

def check_gpu():
    patch(connected=True, headlights='off', windows=[0,0,0,0], doors={})
    guard.load()
    view.show()
    until(lambda:guard.ready)
    angled = "!!document.querySelector('#car-stage.model-active:not(.detail-view)')"
    until(lambda:js(angled))
    assert 'nvidia' in js("document.querySelector('#one-model').dataset.renderer").lower()
    if '--rotate' in sys.argv:
        return check_rotation()
    patch(headlights='low')
    until(lambda:js("!!document.querySelector('.model-active.lights-low')"))
    patch(headlights='off')
    until(lambda:js(angled))
    patch(doors={'rearRight':True})
    until(lambda:js("!document.querySelector('.model-active')"))
    patch(doors={})
    until(lambda:js(angled))
    patch(windows=[0,100,100,100])
    until(lambda:js("!!document.querySelector('.model-active.detail-view')"))
    until(lambda:js(angled))
    print("Live GPU memory_mib(available,swap_free)", initial_memory_reader(), flush=True)
    if '--smoke' in sys.argv:
        return
    js("document.querySelector('#one-model').getContext('webgl2').getExtension('WEBGL_lose_context').loseContext()")
    until(lambda:js("!document.querySelector('#one-model')"))
    until(lambda:js(angled))
    hmi_recovery.memory_mib=lambda:(472,179)
    guard._check_memory()
    until(lambda:js("!document.querySelector('#one-model')"))
    hmi_recovery.memory_mib=lambda:(750,400)
    guard._check_memory()
    assert not guard.model_enabled
    hmi_recovery.memory_mib=lambda:(850,400)
    guard._check_memory()
    assert not guard.model_enabled
    until(lambda:js(angled))
    assert js("document.querySelectorAll('#one-model').length===1")
    assert js("!document.querySelector('#one-model').getContext('webgl2').getContextAttributes().antialias")
    view.grab().save(str(out/'compact.png'))
    patch(windows=[0,0,0,0])
    until(lambda:js("!!document.querySelector('.model-active.detail-view')"))
    until(lambda:js(angled))
    print('PASS: GPU angles, doors, windows, WebGL context recovery, 850 MiB resume',flush=True)

def run():
    patch(connected=True, vehicleSpeed=31, headlights='low', windows=[0,0,0,0],
          doors={}, batteryPower=67, canConnected=True)
    guard.load()
    view.show()
    until(lambda:guard.ready)
    until(lambda:js("!!document.querySelector('#car-stage.model-active')"))
    print('GPU',js("document.querySelector('#one-model').dataset.renderer"),flush=True)
    # Trigger the actual Qt signal while a command lock is ongoing.
    js("document.querySelector('[data-all-windows=open]').click()")
    wait(240)
    peer.settimeout(2)
    raw=peer.recv(4096)
    assert len(raw.splitlines()) == 1 and json.loads(raw)['payload']['type']=='windows.all.set',raw
    patch(windows=[100,100,100,100])
    wait(200)
    old=guard.page.renderProcessPid()
    started=time.monotonic()
    stop_test_renderer()
    until(lambda:not guard.ready)
    assert guard.cover.isVisible()
    patch(vehicleSpeed=42,batteryPower=70)
    until(lambda:guard.ready and guard.page.renderProcessPid()!=old)
    print('recovered in',round(time.monotonic()-started,2),'s',flush=True)
    assert js("document.querySelector('#speed-value').textContent==='42.0'")
    assert js("document.querySelector('#car-stage').dataset.windows==='0111'")
    assert js("!!document.querySelector('.lights-low:not(.detail-view)')")
    assert js("document.querySelector('[data-all-windows=close]').disabled")
    assert not guard.model_enabled
    wait(350)
    view.grab().save(str(out/'recovered.png'))
    patch(vehicleSpeed=38)
    until(lambda:js("document.querySelector('#speed-value').textContent==='38.0'"))
    guard.normal_since=time.monotonic()-31
    guard._check_memory()
    until(lambda:js("!!document.querySelector('.model-active')"))
    # Exercise shedding using injected memory figures, never allocate to exhaustion.
    hmi_recovery.memory_mib=lambda:(170,0)
    guard._check_memory()
    until(lambda:js("!document.querySelector('#one-model')"))
    assert not guard.model_enabled
    patch(doors={'frontRight':True},headlights='off')
    until(lambda:js("!!document.querySelector('#door-front-right.open')"))
    patch(doors={})
    hmi_recovery.memory_mib=lambda:(2048,2000)
    guard._check_memory()
    assert not guard.model_enabled
    guard.normal_since=time.monotonic()-31
    guard._check_memory()
    until(lambda:js("!!document.querySelector('#car-stage.model-active')"))
    wait(250)
    view.grab().save(str(out/'gpu.png'))
    until(lambda:js("!document.querySelector('[data-all-windows=close]').disabled"))
    assert js("document.querySelector('[data-window=\"0\"] button').disabled && document.querySelector('[data-window=\"1\"] button').disabled")
    peer.settimeout(.25)
    try: raise AssertionError('unexpected command '+str(peer.recv(2048)))
    except socket.timeout:pass
    if '--repeat' in sys.argv:
        real_memory=initial_memory_reader
        hmi_recovery.memory_mib=real_memory
        for i in range(2):
            old=guard.page.renderProcessPid()
            stop_test_renderer()
            until(lambda:not guard.ready)
            patch(vehicleSpeed=18+i)
            until(lambda:guard.ready and guard.page.renderProcessPid()!=old)
            assert js("document.querySelector('#speed-value').textContent") == str(18+i)+'.0'
            assert not guard.model_enabled
        print('Waiting for actual 30s GPU recovery grace period',flush=True)
        until(lambda:guard.model_enabled,40)
        elapsed=time.monotonic()-guard.ready_at
        assert elapsed>=30,elapsed
        until(lambda:js("!!document.querySelector('#car-stage.model-active')"))
        print('GPU returned after',round(time.monotonic()-guard.ready_at,2),'s',flush=True)
        assert js("document.querySelectorAll('#one-model').length===1")
        try: raise AssertionError('replayed command '+str(peer.recv(2048)))
        except socket.timeout:pass
        js("document.querySelector('[data-all-windows=close]').click()")
        wait(350)
        cmds=peer.recv(4096).splitlines()
        assert len(cmds)==1 and json.loads(cmds[0])['payload']['value'] is False
    print('PASS: actual renderer termination, state updates, lock, no command replay, GPU shedding and reactivation',flush=True)

if __name__=='__main__':
    app=QApplication([])
    app.setApplicationName('ONE recovery test')
    with socket.socket() as server:
        server.bind(('127.0.0.1',0))
        server.listen(1)
        bridge=VehicleBridge(*server.getsockname(),out/'no-music')
        peer,_=server.accept()
    view=HmiView()
    view.resize(1280,720)
    view.setWindowTitle('YunTech ONE • recovery test only • no CAN')
    guard=DisplayRecovery(view,QUrl.fromLocalFile(str(root/'vehicle_hmi_ui'/'index.html')),bridge)
    try:
        if '--gpu' in sys.argv: check_gpu()
        else: run()
    finally:
        guard.stop()
        view.close()
        bridge.close()
        peer.close()
        app.processEvents()
