"""Check the exported preview assets without starting the car or the browser."""
from pathlib import Path
from base64 import b64encode
import struct, json
root=Path(__file__).resolve().parent
raw=(root/'ONE.glb').read_bytes()
magic,version,total,length,part=struct.unpack_from('<4sIII4s',raw)
assert magic==b'glTF' and version==2 and total==len(raw) and part==b'JSON'
doc=json.loads(raw[20:20+length])
binary=memoryview(raw)[28+length:]
assert {n['name'] for n in doc['nodes'] if n['name'].startswith('Pane')}=={'Pane0','Pane1','Pane2','Pane3'}
assert len(doc['images'])==2
for img in doc['images']:
    view=doc['bufferViews'][img['bufferView']]
    start=view.get('byteOffset',0)
    data=binary[start:start+view['byteLength']]
    source=root/'reference'/(img['name']+'.png')
    assert data==source.read_bytes(),str(source)
tris=0
for mesh in doc['meshes']:
    for p in mesh['primitives']:
        assert 'TEXCOORD_0' in p['attributes']
        tris+=doc['accessors'][p['indices']]['count']//3
assert b64encode(raw) in (root/'data.js').read_bytes()
print('Verified both embedded image sources, 4 regulators, UV coordinates and browser package.')
print(len(doc['meshes']),'meshes,',tris,'triangles')
