import {spawn} from 'node:child_process'
import fs from 'node:fs'
const dir=fs.mkdtempSync('/tmp/one-test-')
const child=spawn(process.env.HOME+'/.cache/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-linux-arm64/chrome-headless-shell',['--remote-debugging-port=0','--user-data-dir='+dir,'--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--window-size=1120,680','about:blank'])
const wait=n=>new Promise(r=>setTimeout(r,n))
const timeout=setTimeout(()=>{child.kill();process.exit(1)},160000)
try{
while(!fs.existsSync(dir+'/DevToolsActivePort')){if(child.exitCode!==null)throw Error('startup');await wait(100)}
let port=fs.readFileSync(dir+'/DevToolsActivePort','utf8').split('\n')[0]
const ws=new WebSocket((await(await fetch('http://127.0.0.1:'+port+'/json')).json())[0].webSocketDebuggerUrl)
await new Promise(r=>ws.onopen=r)
let i=0,q={}
ws.onmessage=e=>{let m=JSON.parse(e.data);if(m.id)q[m.id](m.result);else if(m.method==='Runtime.exceptionThrown')console.error(m.params.exceptionDetails.exception?.description)}
const call=(method,params={})=>new Promise(r=>{q[++i]=r;ws.send(JSON.stringify({id:i,method,params}))})
const js=async expression=>(await call('Runtime.evaluate',{expression,returnByValue:true})).result.value
async function snap(name){fs.writeFileSync(name+'.png',Buffer.from((await call('Page.captureScreenshot')).data,'base64'))}
await call('Runtime.enable')
for(const path of ['index.html','preview/index.html']){
 await call('Page.navigate',{url:'file://'+process.cwd()+'/'+path});await wait(6500)
 if(path==='index.html'){
 console.log(await js('document.title'));await snap('closed')
 await js('setPanes([100,100,100,100])');for(let j=0;j<40;j++){await wait(450);if(await js('panes[0].position.y<-.504'))break}console.log(await js('panes.map(p=>p.position.y)'));await snap('opened');await js('yaw=2.35;draw()');await wait(700);await snap('rear')
 }else{
 await js('window.prompt=()=>"開啟車窗";document.getElementById("mic").click()');await wait(4300);console.log(await js("window.getPaneLevels()"));await snap("dashboard")
 }}
ws.close()
}finally{child.kill();clearTimeout(timeout)}
