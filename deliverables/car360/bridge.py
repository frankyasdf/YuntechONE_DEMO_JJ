import json,os,sys,subprocess
from pathlib import Path
os.chdir(Path(__file__).parent)
root='/tmp/carpackages/usr'
tool='build_vehicle'
if '--stdio' in sys.argv:
 for line in sys.stdin:
  q=json.loads(line)
  if 'id' not in q:continue
  m=q['method']
  if m=='initialize':r=dict(protocolVersion='2024-11-05',capabilities={'tools':{}},serverInfo=dict(name='local-blender',version='1'))
  elif m=='tools/list':r={'tools':[dict(name=tool,description='Build YunTech car in Blender',inputSchema={'type':'object','properties':{}})]}
  elif m=='tools/call' and q['params']['name']==tool:
   env=dict(os.environ,LD_LIBRARY_PATH=root+'/lib:'+root+'/lib/aarch64-linux-gnu',BLENDER_SYSTEM_SCRIPTS=root+'/share/blender/scripts',PYTHONNOUSERSITE='1')
   p=subprocess.run([root+'/bin/blender','-b','-t','3','--factory-startup','--python-exit-code','1','-P','model.py'],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
   r=dict(isError=bool(p.returncode),content=[dict(type='text',text=p.stdout.decode(errors='replace')[-900:])])
  else:continue
  print(json.dumps(dict(jsonrpc='2.0',id=q['id'],result=r)),flush=True)
else:
 p=subprocess.Popen([sys.executable,__file__,'--stdio'],stdin=-1,stdout=-1,text=True)
 for i,m in enumerate(['initialize','notifications/initialized','tools/list','tools/call']):
  q=dict(jsonrpc='2.0',method=m,params=[dict(protocolVersion='2024-11-05',capabilities={},clientInfo=dict(name='preview',version='1')),{}, {},dict(name=tool,arguments={})][i])
  if i!=1:q['id']=i
  print(json.dumps(q),file=p.stdin,flush=True)
  if i!=1:print(json.loads(p.stdout.readline())['result'])
