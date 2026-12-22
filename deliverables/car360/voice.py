"""Local-only preview. No CAN imports or vehicle commands."""
import io, json, subprocess, os
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from threading import Thread, Lock
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parent
lock=Lock()
model=None

def recognize(data):
    global model
    with lock:
        if model is None:
            from faster_whisper import WhisperModel
            model=WhisperModel(str(ROOT.parents[1]/'Whisper_Models/whisper-base-ct2-final-20260709'),device='cpu',compute_type='float32',cpu_threads=4,local_files_only=True)
        parts,_=model.transcribe(io.BytesIO(data),language='zh',beam_size=2,condition_on_previous_text=False)
        return ''.join(x.text for x in parts)

class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        path=urlsplit(self.path).path
        if path not in {'/index.html','/BufferGeometryUtils.js','/RGBELoader.js','/motor.js','/panes.js','/three.min.js','/GLTFLoader.js','/data.js','/preview/index.html','/preview/styles.css','/preview/app.js','/preview/voice.js'} and not (path.startswith('/preview/assets/') and path.endswith(('.png','.svg','.webp')) and '..' not in path and '%' not in path):
            return self.send_error(404)
        super().do_GET()
    def do_HEAD(self):
        self.send_error(405)
    def do_POST(self):
        if self.path!='/recognize' or self.headers.get('Origin')!=origin:
            return self.send_error(403)
        size=int(self.headers.get('Content-Length','0'))
        if not 0<size<1000000:
            return self.send_error(400)
        try:
            result=json.dumps(recognize(self.rfile.read(size))).encode()
        except Exception as exc:
            print(exc,flush=True)
            return self.send_error(500)
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.end_headers()
        self.wfile.write(result)
if __name__=='__main__':
    os.chdir(ROOT)
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        origin=f'http://127.0.0.1:{server.server_port}'
        Thread(target=server.serve_forever,daemon=True).start()
        subprocess.run(['./open.sh'],env=dict(os.environ,ONE_PREVIEW_ORIGIN=origin),check=True)
