// Run the actual desktop Chromium with an isolated profile and a private DevTools pipe.
// No network debug port, microphone, CAN process or automation of the user's browser.
import {spawn} from 'node:child_process'
import fs from 'node:fs'
import {once} from 'node:events'
import {setTimeout as wait} from 'node:timers/promises'
const bin=process.env.HOME+'/.cache/ms-playwright/chromium-1243/chrome-linux-arm64/chrome'
async function benchmark(angle,folder,frames){
 const dir=fs.mkdtempSync('/tmp/one-perf-')
 const flags=['--ozone-platform=x11','--use-gl=angle','--use-angle='+angle,'--ignore-gpu-blocklist']
 flags.push('--disable-software-rasterizer')
 const child=spawn(bin,[...flags,'--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-extensions','--disable-sync','--remote-debugging-pipe','--user-data-dir='+dir,'--window-size=820,520','--app=about:blank'],{stdio:['ignore','ignore','pipe','pipe','pipe']})
 let seq=0,buf='',pending=new Map(),errors=''
 child.stderr.on('data',s=>{if(/egl|gpu|webgl|sandbox/i.test(s))errors=(errors+s).slice(-800)})
 child.stdio[3].on('error',()=>{})
 child.stdio[4].on('data',s=>{
  buf+=s.toString()
  while(buf.includes('\0')){
   let pos=buf.indexOf('\0'),m=JSON.parse(buf.slice(0,pos));buf=buf.slice(pos+1)
   if(pending.has(m.id)){pending.get(m.id)(m);pending.delete(m.id)}
   if(m.method==='Runtime.exceptionThrown')console.log(m.params.exceptionDetails.exception?.description)
  }
 })
 const send=(method,params,sessionId)=>new Promise((ok,fail)=>{
  const id=++seq,t=setTimeout(()=>fail(Error('timeout '+method)),30000)
  pending.set(id,m=>{clearTimeout(t);m.error?fail(Error(m.error.message)):ok(m.result)})
  child.stdio[3].write(JSON.stringify({method,params,id,sessionId})+'\0')
 })
 let name=''
 try{
  let page
  for(let n=0;n<40&&!page;n++){page=(await send('Target.getTargets',{})).targetInfos.find(t=>t.type==='page');if(!page)await wait(100)}
  const {sessionId}=await send('Target.attachToTarget',{targetId:page.targetId,flatten:true})
  const call=(name,opts={})=>send(name,opts,sessionId)
  const js=async expression=>{
   const res=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true})
   if(res.exceptionDetails)throw Error(res.exceptionDetails.exception.description)
   return res.result.value
  }
  await call('Runtime.enable')
  await call('Emulation.setDeviceMetricsOverride',{width:760,height:415,deviceScaleFactor:1,mobile:false})
  name=await js(`(()=>{let g=document.createElement('canvas').getContext('webgl2');if(!g)return '';let ext=g.getExtension('WEBGL_debug_renderer_info');return g.getParameter(ext?ext.UNMASKED_RENDERER_WEBGL:g.RENDERER)})()`)
  console.log('backend',angle,name)
  if(!/NVIDIA|tegra/i.test(name)||/swiftshader|llvmpipe/i.test(name))return false
  const start=Date.now()
  await call('Page.navigate',{url:'file://'+process.cwd()+'/'+folder+'/index.html'})
  for(let i=0;i<200;i++){
   await wait(150)
   if(await js('document.title==="ONE ready"'))break
   if(i===199)throw Error('model load timed out')
  }
  const first=await js(`(()=>{draw();r.getContext().readPixels(0,0,1,1,6408,5121,new Uint8Array(4));return [Math.round(performance.now()),r.info.render.calls,r.info.render.triangles]})()`)
  console.log('load ms, draws, triangles',first,'wall ms',Date.now()-start)
  const info=await js(`new Promise(done=>{let begin=performance.now(),n=0;function f(t){yaw+=.04;draw();if(++n>=${frames}||t-begin>4500){r.getContext().readPixels(0,0,1,1,6408,5121,new Uint8Array(4));done([n,Math.round(performance.now()-begin),+(1000*n/(performance.now()-begin)).toFixed(1)])}else requestAnimationFrame(f)}requestAnimationFrame(f)})`)
  console.log('rotation [frames, ms, fps]',info)
  console.log('windows',await js(`new Promise(done=>{let t=performance.now(),n=0;setPanes([100,100,100,100]);function check(){n++;if(!pending||performance.now()-t>6000)done([Math.round(performance.now()-t),n,panes.map(p=>p.position.y)]);else requestAnimationFrame(check)}requestAnimationFrame(check)})`))
  return true
 }catch(e){console.error(e.message,errors);return false}
 finally{
  if(!name)console.log(errors)
  if(child.exitCode===null&&!child.signalCode){
   const closed=once(child,'exit')
   child.stdio[3].write(JSON.stringify({method:'Browser.close',id:++seq})+'\0')
   const tid=setTimeout(()=>child.kill(),2500)
   await closed;clearTimeout(tid)
  }
  fs.rmSync(dir,{recursive:true,force:true,maxRetries:2})
 }
}
const modes=process.argv[2]||'gl,gles'
for(const angle of modes.split(',')){
 if(await benchmark(angle,process.argv[3]||'.',100))break
}
