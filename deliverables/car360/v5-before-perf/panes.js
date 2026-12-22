const motors=Array.from({length:4},()=>new Regulator())
let panes=[],pending=0,last=0,remainder=0
function tick(t){
  pending=0
  remainder+=Math.min(2.5,(t-last)/1000)
  last=t
  while(remainder>=1/120){motors.forEach(m=>m.step());remainder-=1/120}
  panes.forEach((p,i)=>{
    p.position.y=-.505*motors[i].x
    p.position.z=(i%2?-1:1)*.036*motors[i].x
  })
  draw()
  if(motors.some(m=>m.x!==m.goal||m.v))pending=requestAnimationFrame(tick)
}
function setPanes(values){
  values.slice(0,4).forEach((v,i)=>{
    if(typeof v==='boolean'||Number.isFinite(v))motors[i].target(typeof v==='boolean'?Number(v):v/100)
  })
  if(panes.length&&!pending&&motors.some(m=>m.x!==m.goal||m.v)){last=performance.now();pending=requestAnimationFrame(tick)}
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
   
   mat.envMapIntensity=.10
   if(mat.map){
    // Preserve the calibrated sheet's local contrasts; the reflected lobe
    // and part of the diffuse illumination follow the camera and lights.
    mat.map.anisotropy=Math.min(4,r.capabilities.getMaxAnisotropy())
    mat.toneMapped=false
    mat.color.setScalar(1)
    mat.metalness=.05;mat.roughness=.38
    mat.envMapIntensity=.055
    mat.emissiveMap=mat.map
    mat.emissive.setScalar(.62)
    if(m.name==='Jade hood'){mat.emissive.setScalar(.46);mat.roughness=.33}
    if(m.name==='Side glass'||m.name==='Windshield'||m.name==='Carbon'){
      mat.metalness=.32;mat.roughness=.32;mat.envMapIntensity=.043
      mat.emissive.setScalar(.42)
    }
    // The atlas contains softbox highlights. Limit additional direct glare
    // to avoid clipping the hood and windshield as the camera crosses a lamp.
    mat.onBeforeCompile=shader=>{
     shader.fragmentShader=shader.fragmentShader.replace('#include <output_fragment>',
       'outgoingLight = min(outgoingLight, diffuseColor.rgb * 1.22 + vec3(.023)) ;\n#include <output_fragment>')
    }
    if(m.name==='Wheel face'){mat.roughness=.29;mat.envMapIntensity=.058}
   }
   if(m.name==='Rubber'){mat.roughness=.82;mat.envMapIntensity=.075}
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
  for(const attr in g.attributes)if(!['position','normal','uv'].includes(attr))g.deleteAttribute(attr)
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
 if(mini)setupStudio(paints)
 draw()
 if(mini)parent.postMessage('ready360','*')
 document.title='ONE ready'
}

function setupStudio(paints){
 const floor=new T.Mesh(new T.PlaneGeometry(16,16),new T.ShaderMaterial({
  transparent:true,depthWrite:false,
  vertexShader:'varying vec2 p;void main(){p=position.xy;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
  fragmentShader:`
  varying vec2 p;
  void main(){
    float d=length(p);
    float a=atan(p.y,p.x);
    float ring=abs(d-2.92);
    float w=max(.003,fwidth(d));
    float line=1.-smoothstep(.0,w*1.2,ring);
    float fine=1.-smoothstep(.0,w,abs(d-3.04));
    float mark=(1.-smoothstep(.015,.085,abs(sin(12.*a))))*(1.-smoothstep(.025,.035,abs(d-2.99)));
    float glow=.34*exp(-ring*11.);
    float value=glow+.68*line+.2*fine+.32*mark;
    gl_FragColor=vec4(.49,.88,1.,value*smoothstep(.04,.34,abs(normalize(cameraPosition).y)+.18)*.69);
  }`
 }))
 floor.scale.set(.908,.908,1);floor.rotation.x=-Math.PI/2;floor.position.y=-.008;floor.renderOrder=-2;scene.add(floor)
 // Use an incision in the roof material, leaving the window regulators independent.
 const liner=new T.Mesh(new T.BoxGeometry(2.09,.017,1.43),new T.MeshStandardMaterial({color:0x11161e,roughness:.88,envMapIntensity:.06}))
 liner.position.set(.29,.995,0)
 scene.add(liner)
 const roofOpen={value:0},carbon=paints.Carbon
 carbon.onBeforeCompile=shader=>{
  shader.uniforms.roofOpen=roofOpen
  shader.fragmentShader=shader.fragmentShader.replace('#include <output_fragment>', 'outgoingLight=min(outgoingLight,diffuseColor.rgb*1.1+vec3(.014));\n#include <output_fragment>')
  shader.vertexShader='varying vec3 carPos;\n'+shader.vertexShader.replace('#include <begin_vertex>','#include <begin_vertex>\n carPos=position;')
  shader.fragmentShader='varying vec3 carPos; uniform float roofOpen;\n'+shader.fragmentShader.replace('#include <clipping_planes_fragment>','#include <clipping_planes_fragment>\n if(carPos.y>1.425 && abs(carPos.z)<0.52 && carPos.x>-.11 && carPos.x<-.11+.81*roofOpen) discard;')
 }
 const tex=document.createElement('canvas');tex.width=tex.height=128
 const ctx=tex.getContext('2d'),g=ctx.createRadialGradient(64,64,0,64,64,64)
 for(const [a,b] of [[0,'#fff'],[.1,'#ffffffd0'],[.23,'#ffffff50'],[.52,'#ffffff18'],[1,'#fff0']])g.addColorStop(a,b)
 ctx.fillStyle=g;ctx.fillRect(0,0,128,128)
 const map=new T.CanvasTexture(tex)
 const lamps=[]
 function glow(type,x,y,z,color){
  const obj=new T.Sprite(new T.SpriteMaterial({map,color,blending:T.AdditiveBlending,depthWrite:false,transparent:true,toneMapped:false}))
  obj.position.set(x,y,z);obj.visible=false
  lamps.push({type,obj,z});scene.add(obj)
 }
 for(const z of [-1,1]){
  for(const off of [.49,.593,.695])glow('head',-2.32,.692,off*z,0xc2ebff)
  glow('tail',2.291,.954,z*.61,0xff2016)
  glow('turn',-2.32,.704,z*.734,0xff9b10)
  glow('turn',2.296,.962,z*.73,0xff9b10)
 }
 const tailStrip=new T.Mesh(new T.BoxGeometry( .01,.019,1.39),new T.MeshBasicMaterial({color:0xff1510,transparent:true,toneMapped:false}))
 tailStrip.position.set(2.275,.98,0);tailStrip.visible=false;scene.add(tailStrip)
 let timer=0,blink=true
 let lastConfig=''
 addEventListener('message',e=>{
  if(e.source!==parent||!e.data?.headlights)return
  const {headlights:h,rearLights:r,signals:s,sunroof}=e.data
  const signature=[h,r,s,sunroof].join()
  if(signature===lastConfig)return
  lastConfig=signature
  clearInterval(timer);blink=true
  roofOpen.value=sunroof?1:0
  function update(){
   const front=h==='flash'?blink:h!=='off'
   tailStrip.visible=r!=='off'
   tailStrip.material.opacity=r==='brake'?1:.66
   for(const {type,obj,z} of lamps){
    const side=z>0?'left':'right'
    obj.visible=type==='head'?front:type==='tail'?r!=='off':blink&&(s===side||s==='hazard')
    const k=type==='head'?(h==='low'?.34:.59):type==='tail'?(r==='brake'?.84:.38):.56
    obj.scale.set(k,k*.75,1)
   }
   draw();blink=!blink
  }
  update()
  if(h==='flash'||s!=='off')timer=setInterval(update,h==='flash'?190:480)
 })
}
