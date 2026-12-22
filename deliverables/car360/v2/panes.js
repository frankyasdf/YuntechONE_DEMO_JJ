const motors=Array.from({length:4},()=>new Regulator())
let panes=[],pending=0,last=0,remainder=0
function tick(t){
  pending=0
  remainder+=Math.min(.25,(t-last)/1000)
  last=t
  while(remainder>=1/120){motors.forEach(m=>m.step());remainder-=1/120}
  panes.forEach((p,i)=>{
    p.position.y=-.505*motors[i].x
    p.position.z=(i%2?-1:1)*.068*motors[i].x
  })
  draw()
  if(motors.some(m=>m.x!==m.goal||m.v))pending=requestAnimationFrame(tick)
}
function setPanes(values){
  values.slice(0,4).forEach((v,i)=>{
    if(typeof v==='boolean'||Number.isFinite(v))motors[i].target(typeof v==='boolean'?Number(v):v/100)
  })
  if(panes.length&&!pending){last=performance.now();pending=requestAnimationFrame(tick)}
}
window.addEventListener('message',e=>{
 if(e.source===parent&&Array.isArray(e.data?.windows))setPanes(e.data.windows)
})
function install(car){
 const studio=document.createElement('canvas')
 studio.width=1024;studio.height=512
 const ctx=studio.getContext('2d'),gradient=ctx.createLinearGradient(0,0,0,512)
 for(const [at,color] of [[0,'#789dbb'],[.25,'#dffaff'],[.42,'#506880'],[.46,'#f8ffff'],[.51,'#293647'],[.64,'#141e26'],[1,'#637688']])gradient.addColorStop(at,color)
 ctx.fillStyle=gradient;ctx.fillRect(0,0,1024,512)
 ctx.fillStyle='#fff';for(let x of [30,310,530,830])ctx.fillRect(x,135,100,73)
 const env=new T.CanvasTexture(studio);env.mapping=T.EquirectangularReflectionMapping;env.encoding=T.sRGBEncoding
 scene.environment=env
 car.traverse(o=>{if(o.isMesh){
  const m=o.material
  m.envMapIntensity=.72
  if(m.name==='Solar glass'){m.metalness=.61;m.roughness=.11}
  if(m.name==='Lagoon'){m.metalness=.49;m.roughness=.2}
  if(m.name==='Rubber')m.roughness=.85
 }})
 panes=motors.map((m,i)=>car.getObjectByName('Pane'+i))
 scene.add(car);setPanes([]);draw()
 if(mini)parent.postMessage('ready360','*')
 document.title='ONE ready'
}
