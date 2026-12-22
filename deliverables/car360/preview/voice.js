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
 const button=$('#mic'),label=$('#voice-message'),local=location.hostname==='127.0.0.1'
 const input=$('#input'),command=$('#command')
 label.textContent=(local?'按下說話':'點按輸入')+' · 試試「開啟車窗」'
 function execute(text){
  const targets=parseWindow(text)
  label.textContent=targets?text:'未辨識車窗動作 · '+text
  const reply=targets?'已設定車窗開度':'請說明要開啟或關閉哪扇車窗'
  log([...state.chatMessages,{role:'user',content:text},{role:'assistant',content:reply}])
  if(targets)previewState({windows:targets.map((v,i)=>v??getPaneLevels()[i])})
 }
 input.onclose=()=>{if(input.returnValue==='ok'&&command.value.trim())execute(command.value.trim())}
 $('.actions .primary').type='submit'
 $('.actions button').type='button'
 $('.actions button').onclick=()=>input.close('cancel')
 all('.examples button').forEach(b=>b.onclick=()=>{command.value=b.textContent;input.close('ok')})
 button.onclick=async()=>{
  if(!local){input.returnValue='';command.value='';input.showModal();command.focus();return}
  button.disabled=true
  let stream
  try{
   audio.pause()
   stream=await navigator.mediaDevices.getUserMedia({audio:true})
   const rec=new MediaRecorder(stream),chunks=[]
   rec.ondataavailable=e=>chunks.push(e.data)
   label.textContent='請說話 · 錄音 3 秒'
   $('#voice-panel').classList.add('listening')
   await new Promise((ok,fail)=>{rec.onstop=ok;rec.onerror=fail;rec.start();setTimeout(()=>rec.stop(),3000)})
   stream.getTracks().forEach(t=>t.stop())
   $('#voice-panel').classList.remove('listening')
   label.textContent='本機辨識中…'
   const res=await fetch('/recognize',{method:'POST',body:new Blob(chunks)})
   if(!res.ok)throw Error('辨識失敗')
   const text=await res.json()
   if(text)execute(text)
   else label.textContent='未收到指令'
  }catch(err){label.textContent='請檢查麥克風或辨識服務 · '+err.message}
  finally{stream?.getTracks().forEach(t=>t.stop());button.disabled=false;$('#voice-panel').classList.remove('listening')}
 }
}
