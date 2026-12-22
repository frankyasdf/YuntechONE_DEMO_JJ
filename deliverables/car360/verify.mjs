import {spawn} from 'node:child_process'
import fs from 'node:fs'
const dir=fs.mkdtempSync('/tmp/one-test-')
const child=spawn(process.env.HOME+'/.cache/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-linux-arm64/chrome-headless-shell',['--remote-debugging-port=0','--user-data-dir='+dir,'--use-gl=angle','--use-angle=gl','--ignore-gpu-blocklist','--disable-software-rasterizer','--window-size=1280,720','about:blank'])
const wait=n=>new Promise(r=>setTimeout(r,n))
const timeout=setTimeout(()=>{child.kill();process.exit(1)},220000)
try{
while(!fs.existsSync(dir+'/DevToolsActivePort')){if(child.exitCode!==null||child.signalCode)throw Error('startup');await wait(100)}
let port=fs.readFileSync(dir+'/DevToolsActivePort','utf8').split('\n')[0]
const ws=new WebSocket((await(await fetch('http://127.0.0.1:'+port+'/json')).json())[0].webSocketDebuggerUrl)
await new Promise(r=>ws.onopen=r)
let i=0,q={}
ws.onmessage=e=>{let m=JSON.parse(e.data);if(m.method==='Log.entryAdded'&&m.params.entry.level==='error')console.error(m.params.entry.text);if(m.id)q[m.id](m.result);else if(m.method==='Runtime.exceptionThrown')console.error(m.params.exceptionDetails.exception?.description)}
const call=(method,params={})=>new Promise(r=>{q[++i]=r;ws.send(JSON.stringify({id:i,method,params}))})
const js=async expression=>(await call('Runtime.evaluate',{expression,returnByValue:true})).result.value
async function snap(name){fs.writeFileSync(name+'.png',Buffer.from((await call('Page.captureScreenshot')).data,'base64'))}
await call('Runtime.enable')
await call('Log.enable')
const go=async path=>{
 await call('Page.navigate',{url:'file://'+process.cwd()+'/'+path})
 await wait(500)
 for(let i=0;i<100;i++){
  if(await js(path==='index.html'?'document.title==="ONE ready"':'document.getElementById("loading")?.hidden'))return
  await wait(350)
 }
 throw Error('Model failed to load')
}
await go('preview/index.html')
await wait(600)
await snap('dashboard')
console.log('dashboard')
await js("document.getElementById('mic').click();document.querySelector('.examples button').click()")
await wait(3000)
if(!await js('getPaneLevels().every(n=>n===100)'))throw Error('command failed')
await js("document.querySelector('[data-tab=lights]').click();document.querySelector('[data-headlight=low]').click()")
await wait(1400)
await snap('lights')
console.log('lights')
await js("document.querySelector('[data-tab=windows]').click();document.querySelector('[data-all-windows=close]').click();document.querySelector('#roof button').click();document.querySelector('[data-angle=top]').click()")
await wait(2800)
await snap('top')
console.log('top')
await go('index.html')
await snap('closed')
console.log('closed')
await js("yaw=-.15;pitch=.11;setPanes([100,100,100,100])")
for(let j=0;j<50;j++){await wait(250);if(await js('panes[0].position.y<-.504'))break}
console.log('window displacement',await js('panes.map(p=>p.position.y)'))
await snap('opened')
if(!await js('panes.length===4 && panes.every(p=>p.position.y<-.50)'))throw Error('travel failed')
await js('yaw=0;pitch=.055;setPanes([50,50,50,50])')
for(let j=0;j<50;j++){await wait(250);if(await js('Math.abs(panes[0].position.y+.2525)<.001'))break}
console.log('half',await js('panes.map(p=>p.position.y)'))
await snap('half')
await js('yaw=2.38;pitch=.2;setPanes([0,0,0,0])')
for(let j=0;j<50;j++){await wait(250);if(await js('panes[0].position.y===0'))break}
console.log('closed',await js('panes.map(p=>p.position.y)'))
await wait(400)
await snap('rear')
console.log('rear')
ws.close()
}finally{child.kill();clearTimeout(timeout)}
