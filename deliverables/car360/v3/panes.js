const motors=Array.from({length:4},()=>new Regulator())
let panes=[],pending=0,last=0,remainder=0
function tick(t){
  pending=0
  remainder+=Math.min(2.5,(t-last)/1000)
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
 const data=new T.RGBELoader().parse(Uint8Array.from(atob(studioHDR),c=>c.charCodeAt(0)).buffer)
 const env=new T.DataTexture(data.data,data.width,data.height,T.RGBAFormat,data.type)
 env.flipY=true;env.mapping=T.EquirectangularReflectionMapping
 env.minFilter=env.magFilter=T.LinearFilter;env.needsUpdate=true
 scene.environment=env
 const paints={}
 car.traverse(o=>{if(o.isMesh){
  const m=o.material
  if(!paints[m.name]){
   const mat=new T.MeshStandardMaterial()
   T.MeshStandardMaterial.prototype.copy.call(mat,m)
   
   mat.envMapIntensity=.223
   if(m.name==='Solar glass'){mat.color.setHex(0x101924);mat.envMapIntensity=.073;mat.metalness=.83;mat.roughness=.069}
   if(m.name==='Lagoon'){mat.color.setHex(0x229780);mat.metalness=.52;mat.roughness=.17}
   if(m.name==='Rubber'){mat.color.setHex(0x101115);mat.envMapIntensity=.104;mat.roughness=.74}
   if(m.name==='Carbon'){mat.envMapIntensity=.124;mat.roughness=.34;mat.color.setHex(0x121519)}
   if(m.name==='Alloy'){mat.metalness=.84;mat.roughness=.21}
   if(m.name==='Ice LED'){mat.emissive.setHex(0xbce9ff);mat.emissiveIntensity=2}
   if(m.name==='Tail'){mat.emissive.setHex(0xa50308);mat.emissiveIntensity=1.6}
   paints[m.name]=mat
  }
  o.material=paints[m.name]
 }})
 panes=motors.map((m,i)=>car.getObjectByName('Pane'+i))
 // Batch static surfaces by finish. Keep all four glass regulators separate.
 car.updateMatrixWorld(true)
 const batches=new Map()
 car.traverse(o=>{
  if(!o.isMesh||panes.includes(o))return
  const g=o.geometry
  for(const attr in g.attributes)if(!['position','normal'].includes(attr))g.deleteAttribute(attr)
  g.applyMatrix4(o.matrixWorld)
  if(!batches.has(o.material))batches.set(o.material,[])
  batches.get(o.material).push(g)
 })
 for(const [mat,group] of batches){
  const merged=T.BufferGeometryUtils.mergeBufferGeometries(group)
  if(merged)scene.add(new T.Mesh(merged,mat))
  else group.forEach(g=>scene.add(new T.Mesh(g,mat)))
 }
 panes.forEach(p=>scene.attach(p))
 draw()
 if(mini)parent.postMessage('ready360','*')
 document.title='ONE ready'
}
