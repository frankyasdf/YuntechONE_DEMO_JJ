from pathlib import Path
from base64 import b64encode
Path('data.js').write_text(''.join(f"const {var}='{b64encode(Path(src).read_bytes()).decode()}'\n" for var,src in [('model','ONE.glb'),('studioHDR','studio.hdr')]))
