'use strict'
const $=s=>document.querySelector(s)
const all=s=>[...document.querySelectorAll(s)]
const icons={
 sound:'M3 9h4l5-4v14l-5-4H3z M16 8q4 4 0 8 M19 5q7 7 0 14',
 expand:'M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5',
 collapse:'M4 9h5V4m6 0v5h5M4 15h5v5m6 0v-5h5',
 temp:'M9 14V5a3 3 0 016 0v9a4.7 4.7 0 11-6 0M12 10v8m-1 0h2',
 lock:'M5 10h14v11H5zM8 10V7a4 4 0 018 0v3m-4 5v2',
 window:'M3 18v-4l5-7q1-1 3-1h10v12zM8 15l5-6m-1 6 4-5',
 front:'M2 18v-4l6-7q1-1 3-1h10v12zM10 15l4-5',
 rearwindow:'M3 18V6h10q2 0 3 2l6 7v3zM9 15l4-5',
 roof:'M4 17 7 7h10l3 10zM8 11h8m-10 9h12',
 up:'M12 20V4m-7 7 7-7 7 7',down:'M12 4v16m-7-7 7 7 7-7',
 left:'M21 12H3l7-7m-7 7 7 7',right:'M3 12h18l-7-7m7 7-7 7',
 low:'M11 6q10-2 10 6t-10 6zM7 7 2 9m5 3-5 2m5 3-5 2',
 high:'M11 6q10-2 10 6t-10 6zM7 7H2m5 5H2m5 5H2',
 rear:'M5 6h14l3 5-2 6H4l-2-6zM3 11h5l1 2H4m17-2h-5l-1 2h5',
 flash:'M14 2 4 14h7l-1 8 10-13h-7z',hazard:'M12 3 1 21h22zM12 10v4m0 3v.1',
 brake:'M12 9v4m0 3v.1M5 4q-8 8 0 16M19 4q8 8 0 16M12 5a7 7 0 100 14 7 7 0 100-14',
 mic:'M8 6a4 4 0 018 0v5a4 4 0 01-8 0zM5 11a7 7 0 0014 0m-7 7v4m-3 0h6',
 history:'M3 11a9 9 0 119 10q-5 0-7-4M3 5v6h6m3-4v5l4 2',
 rotate:'M8 16c-9-2-7-9 4-9s13 7 2 9m3-3-3 3 3 3',
 reset:'M5 6a9 9 0 11-2 10M5 2v5h5',
 top:'M5 7q0-4 3-4h8q3 0 3 4v11q0 3-3 3H8q-3 0-3-3zM8 8q4-2 8 0l-1 2H9zm0 9h8',
 side:'M4 16H2v-5l5-1 3-4h6l4 5 2 1v4h-2m-5 0H9M6.5 14a2 2 0 100 4 2 2 0 100-4m11 0a2 2 0 100 4 2 2 0 100-4',
 note:'M9 18V6l11-3v12M9 9l11-3M9 18a3.3 2.5 0 11-6.6 0A3.3 2.5 0 019 18m11-3a3.3 2.5 0 11-6.6 0A3.3 2.5 0 0120 15',
 play:'M8 5v14l11-7z',pause:'M8 5v14h2V5zm6 0v14h2V5z',
 previous:'M6 6v12M18 6v12L9 12z',next:'M18 6v12M6 6v12l9-6z',close:'M5 5l14 14M5 19 19 5'
}
function icon(el,name){
 el.querySelector('svg')?.remove()
 el.insertAdjacentHTML('afterbegin','<svg aria-hidden="true" viewBox="0 0 24 24"><path d="'+icons[name]+'" '+(['play','pause','previous','next'].includes(name)?'fill="currentColor"':'')+'/></svg>')
}
const names=['左前','右前','左後','右後']
names.forEach((name,i)=>{
 const row=document.createElement('div')
 row.className='row window-row'
 row.dataset.window=i
 row.innerHTML='<span data-icon="'+(i<2?'front':'rearwindow')+'"></span><b>'+name+'車窗</b><div class="segments"></div>'
 ;['關閉','半開','全開'].forEach((label,index)=>{
  const button=document.createElement('button')
  button.textContent=label
  button.dataset.level=index*50
  button.setAttribute('aria-label',name+'車窗'+label)
  button.onclick=()=>previewState({windows:state.windows.map((v,j)=>i===j?index*50:v)})
  row.lastChild.append(button)
 })
 $('#window-list').append(row)
})
all('[data-icon]').forEach(el=>icon(el,el.dataset.icon))
const state={windows:[0,0,0,0],headlights:'off',rearLights:'off',signals:'off',sunroof:false,chatMessages:[]}
const frame=$('iframe')
const send=data=>frame.contentWindow.postMessage(data,'*')
function refresh(){
 const {windows,headlights,rearLights,signals,sunroof}=state
 const count=windows.filter(x=>x>0).length
 $('#summary').textContent=count?count+' 扇已開啟':'全部已關閉'
 all('.window-row').forEach((row,i)=>{
  row.classList.toggle('active',windows[i]>0)
  row.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',+b.dataset.level===windows[i]))
 })
 $('#roof button').setAttribute('aria-checked',sunroof)
 $('#roof small').textContent=sunroof?'已開啟':'已關閉'
 $('#roof').classList.toggle('active',sunroof)
 all('[data-headlight]').forEach(b=>b.setAttribute('aria-pressed',headlights===b.dataset.headlight))
 all('[data-signal]').forEach(b=>b.setAttribute('aria-pressed',signals===b.dataset.signal))
 all('[data-tail]').forEach(b=>b.setAttribute('aria-pressed',rearLights===b.dataset.tail))
 const labels={low:'近燈',high:'遠燈',driving:'行車燈',brake:'煞車燈',left:'左轉',right:'右轉',hazard:'警示燈',off:'已關閉',flash:'閃爍中'}
 $('#head-status').textContent=labels[headlights]
 $('#tail-status').textContent=labels[rearLights]
 $('#signal-status').textContent=labels[signals]
 send({windows,headlights,rearLights,signals,sunroof})
}
function log(messages){
 state.chatMessages=messages.slice(-30)
 $('#messages').replaceChildren()
 for(const m of state.chatMessages){
  const p=document.createElement('p'),small=document.createElement('small')
  small.textContent=m.role==='user'?'你':m.role==='alert'?'車況通知':'ONE'
  p.append(small,document.createTextNode(m.content))
  $('#messages').append(p)
 }
}
function previewState(patch){
 if(Array.isArray(patch.windows))state.windows=state.windows.map((v,i)=>{
  const n=patch.windows[i]
  return typeof n==='boolean'?+n*100:Number.isFinite(n)?Math.max(0,Math.min(100,n)):v
 })
 for(const k of ['headlights','rearLights','signals','sunroof'])if(k in patch)state[k]=patch[k]
 if('doors' in patch){
  const open=['frontLeft','frontRight','rearLeft','rearRight'].map((k,i)=>patch.doors[k]?names[i]:'').filter(Boolean)
  $('.doors').classList.toggle('warning',!!open.length)
  $('#door-summary').textContent=open.length?open.join('、')+'門開啟':'車門已關閉'
 }
 if(Number.isFinite(patch.vehicleSpeed))$('#speed-value').textContent=Math.round(patch.vehicleSpeed)
 if(Number.isFinite(patch.batteryPower)){
  const pct=Math.round(patch.batteryPower)+'%'
  $('#battery-value').textContent=pct
  $('#battery-bar').style.width=pct
 }
 if(Number.isFinite(patch.batteryTemp))$('#battery-temp').textContent=patch.batteryTemp+'°C'
 if(patch.chatMessages)log(patch.chatMessages)
 if(patch.voiceHeading)$('#voice-title').textContent=patch.voiceHeading
 if(patch.voiceMessage)$('#voice-message').textContent=patch.voiceMessage
 if('listening' in patch)$('#voice-panel').classList.toggle('listening',patch.listening)
 refresh()
}
window.previewState=previewState
window.getPaneLevels=()=>state.windows.slice()
window.addEventListener('message',e=>{
 if(e.source!==frame.contentWindow)return
 if(e.data==='ready360'){$('#loading').hidden=true;refresh()}
 if(e.data?.camera){
  $('#spin').setAttribute('aria-pressed',e.data.camera==='spin')
  all('[data-angle]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.angle===e.data.camera))
 }
})
previewState({vehicleSpeed:0,batteryPower:82,batteryTemp:28})
all('[data-tab]').forEach(b=>b.onclick=()=>{
 all('[data-tab]').forEach(t=>t.setAttribute('aria-pressed',b===t))
 all('.page').forEach(p=>p.hidden=p.id!==b.dataset.tab)
})
all('[data-all-windows]').forEach(b=>b.onclick=()=>previewState({windows:Array(4).fill(b.dataset.allWindows==='open'?100:0)}))
$('#roof button').onclick=()=>previewState({sunroof:!state.sunroof})
let flashTimer,restore='off'
for(const [attr,key] of [['headlight','headlights'],['tail','rearLights'],['signal','signals']]){
 all('[data-'+attr+']').forEach(b=>b.onclick=()=>{
  const mode=b.dataset[attr]
  if(key==='headlights'){
   clearTimeout(flashTimer)
   if(mode==='flash'){
    if(state.headlights!=='flash')restore=state.headlights
    flashTimer=setTimeout(()=>previewState({headlights:restore}),1200)
   }
  }
  previewState({[key]:state[key]===mode&&mode!=='flash'?'off':mode})
 })
}
$('#spin').onclick=()=>send({angle:'spin'})
all('[data-angle]').forEach(b=>b.onclick=()=>send({angle:b.dataset.angle}))
$('#enlarge').onclick=()=>{
 const big=document.body.classList.toggle('wide')
 $('#enlarge').setAttribute('aria-pressed',big)
 $('#enlarge').setAttribute('aria-label',big?'縮小車輛':'放大車輛')
 icon($('#enlarge'),big?'collapse':'expand')
}
$('#screen').onclick=()=>document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen()
document.onfullscreenchange=()=>icon($('#screen'),document.fullscreenElement?'collapse':'expand')
function time(){
 const now=new Date()
 $('#clock').textContent=now.toLocaleTimeString('zh-TW',{hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
 $('#date').textContent=now.toLocaleDateString('zh-TW',{month:'long',day:'numeric',weekday:'short'})
}
time();setInterval(time,10000)
for(let i=0;i<60;i++){
 const bar=document.createElement('i')
 bar.style.height=(8+Math.pow(Math.sin(i*.053),2)*(14+55*Math.pow(Math.sin(i*.32)*Math.cos(i*1.18),2)))+'%'
 bar.style.animationDelay=-i*.09+'s'
 $('#waveform').append(bar)
}
$('#history').onclick=()=>{$('#log').showModal();$('#messages').scrollTop=$('#messages').scrollHeight}
$('#audio-settings').onclick=()=>$('#volume').showModal()
all('dialog .group button').forEach(b=>b.onclick=()=>b.closest('dialog').close())
const audio=$('#audio')
$('#level').oninput=()=>{audio.volume=$('#level').value/100;$('output').value=$('#level').value+'%'}
$('#level').oninput()
let tracks=[],current=0
function playTrack(i){
 if(!tracks.length){$('#files').click();return}
 current=(i+tracks.length)%tracks.length
 const track=tracks[current]
 audio.src=track.url
 $('#track').textContent=track.name.replace(/\.[^.]+$/,'')
 $('#artist').textContent='本機音樂   '+(current+1)+' / '+tracks.length
 $('#seek').hidden=false
 audio.play().catch(()=>$('#artist').textContent='無法播放此歌曲')
}
$('#choose').onclick=()=>$('#files').click()
$('#files').onchange=e=>{
 if(!e.target.files.length)return
 tracks.forEach(t=>URL.revokeObjectURL(t.url))
 tracks=[...e.target.files].map(f=>({name:f.name,url:URL.createObjectURL(f)}))
 playTrack(0)
}
$('#play').onclick=()=>!tracks.length?$('#files').click():audio.paused?audio.play():audio.pause()
$('#previous').onclick=()=>playTrack(current-1)
$('#next').onclick=audio.onended=()=>playTrack(current+1)
audio.onplay=audio.onpause=()=>{
 icon($('#play'),audio.paused?'play':'pause')
 $('#play').setAttribute('aria-label',audio.paused?'播放':'暫停')
}
audio.ontimeupdate=()=>$('#seek').value=audio.duration?audio.currentTime/audio.duration*1000:0
$('#seek').oninput=()=>{if(audio.duration)audio.currentTime=audio.duration*$('#seek').value/1000}
