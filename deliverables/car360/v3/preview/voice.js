function parseWindow(text){
 const s=text.replace(/\s/g,'').replaceAll('车','車').replaceAll('开','開').replaceAll('关','關').replaceAll('启','啟')
 if(!s.includes('窗')||/天窗|不要|取消/.test(s))return null
 const close=/關|升起|升上/.test(s),open=/開|降|放下/.test(s)
 if(close===open)return null
 const which=['左前','右前','左後','右後']
 return which.map(pos=>['左','右','前','後'].every(k=>!s.replaceAll('后','後').includes(k)||pos.includes(k))?(s.includes('半')?50:open?100:0):null)
}
if(typeof module!=='undefined')module.exports=parseWindow
else {
 const tip=document.querySelector('.voice-tip span')
 const label=document.querySelector('#voice-message')
 const button=document.createElement('button')
 const local=location.hostname==='127.0.0.1'
 button.textContent=local?'按下說話':'輸入指令'
 button.style.cssText='color:#a4f7eb;border:1px solid #39787b;background:#113137;border-radius:15px;padding:6px 14px'
 tip.replaceChildren(button)
 document.getElementById("mic").addEventListener("click",()=>button.click())
 document.querySelector('#voice-title').textContent='車窗模擬'
 label.textContent='試試「開啟車窗」'
 button.onclick=async()=>{
  button.disabled=true
  let stream
  try{
   let text
   if(local){
    stream=await navigator.mediaDevices.getUserMedia({audio:true})
    const rec=new MediaRecorder(stream),chunks=[]
    rec.ondataavailable=e=>chunks.push(e.data)
    label.textContent='請說話 · 錄音 3 秒'
    await new Promise((ok,fail)=>{rec.onstop=ok;rec.onerror=fail;rec.start();setTimeout(()=>rec.stop(),3000)})
    stream.getTracks().forEach(t=>t.stop())
    label.textContent='本機辨識中…'
    const res=await fetch('/recognize',{method:'POST',body:new Blob(chunks)})
    if(!res.ok)throw Error('辨識失敗')
    text=await res.json()
   }else text=prompt('輸入車窗指令','開啟車窗')
   if(!text){label.textContent='未收到指令';return}
   const targets=parseWindow(text)
   label.textContent=targets?text:'未辨識車窗動作 · '+text
   if(targets)window.previewState({windows:targets.map((v,i)=>v??window.getPaneLevels()[i])})
  }catch(err){label.textContent='請檢查麥克風或辨識服務 · '+err.message}
  finally{stream?.getTracks().forEach(t=>t.stop());button.disabled=false}
 }
}
