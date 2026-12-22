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
await call('Page.navigate',{url:'file://'+process.cwd()+'/preview/index.html'})
await wait(1000)
for(let i=0;i<50;i++){
 if(await js('document.querySelector("#loading")?.hidden'))break
 await wait(400)
}
await wait(1200)
if(!await js('document.querySelector("#loading").hidden'))throw Error('Model failed to load')
await snap('dashboard')
const check=async()=>console.log(await js(`[innerWidth,innerHeight,...[...document.querySelectorAll('main,footer,aside,.row,.segments,.panel,.all,.camera,.tabs,.lamps,button')].filter(e=>e.scrollWidth>e.clientWidth+3||e.scrollHeight>e.clientHeight+3).map(e=>[e.id||e.className||e.tagName,e.scrollWidth-e.clientWidth,e.scrollHeight-e.clientHeight])]`))
await check()
await js(`document.querySelector('#mic').click();document.querySelector('.examples button').click()`)
await wait(3200);if(!await js('getPaneLevels().every(v=>v===100)'))throw Error('all windows failed')
await js(`document.querySelector('[data-tab=lights]').click();document.querySelector('[data-headlight=high]').click()`)
await wait(1800)
await snap('lights')
await check()
await js(`document.querySelector('[data-tab=windows]').click();document.querySelector('[data-all-windows=close]').click();document.querySelector('[data-level="50"]').click();document.querySelector('#roof button').click();document.querySelector('[data-angle=top]').click()`)
await wait(3500)
await snap('top')
if(!await js('getPaneLevels().join()==="50,0,0,0"'))throw Error('individual control failed')
await js(`document.querySelector('[data-angle=home]').click()`)
for(const [width,height] of [[800,480],[1920,720]]){
 await call('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false})
 await wait(1200)
 await check()
 await snap('/tmp/yuntech-'+width)
}
console.log('Verified controls and viewport sizes');ws.close()
}finally{child.kill();clearTimeout(timeout)}
