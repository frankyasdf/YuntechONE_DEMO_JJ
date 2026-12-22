import bpy as b,math,os
from math import *
b.ops.wm.read_factory_settings(use_empty=True)
def mat(name,col,metal=.25):
 m=b.data.materials.new(name);m.diffuse_color=(*col,1);m.metallic=metal;m.roughness=.25;return m
paint=mat('Lagoon',(.034,.375,.277),.36)
glass=mat('Solar glass',(.026,.053,.082))
black=mat('Carbon',(.012,.017,.023))
rubber=mat('Rubber',(.019,.022,.027),0)
steel=mat('Alloy',(.5,.59,.65),.55)
led=mat('Ice LED',(.66,1,1),0)
red=mat('Tail',(1,.018,.025),0)
def finish(m,r=0):
 o=b.context.object;o.data.materials.append(m);o.name=m.name
 if r:
  mod=o.modifiers.new('Round','BEVEL');mod.width=r;mod.segments=4
  o.data.use_auto_smooth=True
  o.modifiers.new('Normals','WEIGHTED_NORMAL')
 return o
def box(m,x,y,z,a,d,h,r=.015):
 b.ops.mesh.primitive_cube_add(size=1,location=(x,y,z));o=b.context.object;o.dimensions=(a,d,h);b.ops.object.transform_apply(location=False,rotation=False,scale=True);return finish(m,r)
def loft(m,rows,r):
 v=[];f=[]
 rows=[rows[0],(rows[0][0]+.035,*rows[0][1:]),*rows[1:-1],(rows[-1][0]-.035,*rows[-1][1:]),rows[-1]]
 for x,w,z,t,u in rows:
  i=len(v)
  ring=[(w*.92,z),(w,z+.12*(t-z)),(w*.99,z+.8*(t-z)),(u,t-.035),(u*.82,t),(0,t+.012)]
  if m==paint:
   ring=[(w*.94,z),(w*.983,z+.025),(w*.99,z+.095),(w*.985,z+.131),(w*.991,z+.16),(w*1.008,t-.253),(w*1.011,t-.175),(w*1.006,t-.139),(w*.994,t-.118),(w*.987,t-.093),(u+.034,t-.041),(u,t-.019),(u-.048,t-.014),(u*.68,t+.003),(0,t+.021)]
  ring+= [(-y,h) for y,h in ring[-2::-1]]
  v.extend((x,y,h) for y,h in ring)
  n=len(ring)
  if i:
   for k in range(n):
    j=(k+1)%n;f.append((i-n+k,i-n+j,i+j,i+k))
 f+=[tuple(reversed(range(n))),tuple(range(i,i+n))]
 mesh=b.data.meshes.new(m.name);mesh.from_pydata(v,[],f);o=b.data.objects.new(m.name,mesh);b.context.collection.objects.link(o);b.context.view_layer.objects.active=o;finish(m)
 for f in mesh.polygons:f.use_smooth=True
 sub=o.modifiers.new('Flow','SUBSURF');sub.levels=2;sub.render_levels=2
def panel(m,points,thick=.012):
 mesh=b.data.meshes.new(m.name);mesh.from_pydata(points,[],[tuple(range(len(points)))])
 o=b.data.objects.new(m.name,mesh);b.context.collection.objects.link(o);b.context.view_layer.objects.active=o;finish(m)
 o.modifiers.new('Skin','SOLIDIFY').thickness=thick
 mod=o.modifiers.new('Edge','BEVEL');mod.width=.006;mod.segments=3
 return o
def rail(m,p,q,w):
 from mathutils import Vector
 a,d=Vector(p),Vector(q)
 o=box(m,*((a+d)/2),w,w,(a-d).length,w*.28)
 o.rotation_euler=(a-d).to_track_quat('Z','Y').to_euler()
body=[(-2.29,.881,.169,.836,.827),(-2.17,.914,.162,.874,.821),(-1.79,.949,.152,.949,.813),(-1.46,.958,.15,.99,.817),(-1.12,.93,.15,1.011,.818),(-.81,.924,.15,1.018,.824),(.16,.918,.15,1.026,.828),(.96,.927,.15,1.036,.83),(1.4,.955,.15,1.055,.83),(1.86,.946,.18,1.034,.82),(2.23,.886,.24,.994,.788)]
loft(paint,body,.035)
hull=b.context.object
for x in (-1.43,1.42):
 b.ops.mesh.primitive_cylinder_add(vertices=80,radius=.414,depth=2.5,location=(x,0,.362),rotation=(pi/2,0,0))
 cut=b.context.object
 mod=hull.modifiers.new('Arch','BOOLEAN');mod.operation='DIFFERENCE';mod.object=cut
 b.context.view_layer.objects.active=hull
 for mod in list(hull.modifiers):b.ops.object.modifier_apply(modifier=mod.name)
 b.data.objects.remove(cut,do_unlink=True)
mod=hull.modifiers.new('Lip','BEVEL');mod.width=.012;mod.segments=3
loft(black,[(-.54,.673,1.371,1.422,.646),(-.33,.701,1.429,1.489,.676),(-.08,.708,1.46,1.526,.679),(.48,.711,1.468,1.535,.679),(.96,.715,1.441,1.509,.677),(1.21,.72,1.40,1.467,.685),(1.37,.722,1.366,1.43,.69)],.023)
def across(m,profile):
 verts=[];faces=[]
 for (x,z,w),(xx,zz,ww) in zip(profile,profile[1:]):
  for i in range(10 if xx==profile[-1][0] else 9):
   t=i/9
   for j in range(33):
    u=j/16-1;v=len(verts)
    verts.append((x+(xx-x)*t+copysign(.048,x)*(1-u*u),u*(w+(ww-w)*t),z+(zz-z)*t+.018*(1-u*u)))
    if v>=33 and j:faces.append((v-34,v-1,v,v-33))
 mesh=b.data.meshes.new('Curved safety glass');mesh.from_pydata(verts,[],faces)
 for f in mesh.polygons:f.use_smooth=True
 o=b.data.objects.new('Windshield',mesh);b.context.collection.objects.link(o);b.context.view_layer.objects.active=o;finish(m)
 o.modifiers.new('Glass','SOLIDIFY').thickness=.014
across(glass,[(-1.193,1.014,.82),(-.536,1.417,.678),(-.293,1.481,.675)])
across(glass,[(1.26,1.436,.694),(2.021,1.007,.81)])
box(black,.31,0,1.024,2.39,1.596,.04)
leather=mat('Upholstery',(.028,.036,.045),0)
disc=mat('Rotor',(.105,.117,.119),.69)
rim=mat('Graphite',(.035,.042,.048),.75)
for s in (-1,1):
 def side(m,coords,offset=0):
  return panel(m,[(x,s*(.824-.29*(z-1)+offset),z) for x,z in coords])
 front=[(-1.102,1.02),(-.491,1.398),(-.275,1.455),(-.065,1.477),(.184,1.478),(.14,1.029)]
 rear=[(.215,1.029),(.263,1.478),(.93,1.456),(1.119,1.432),(1.242,1.042)]
 for i,pts in enumerate([front,rear]):
  o=side(glass,pts);o.name='Pane'+str(2*i+int(s>0))
 side(black,[(.133,1.024),(.18,1.49),(.27,1.49),(.221,1.029)],.009)
 side(black,[(-1.203,1.008),(-.535,1.435),(-.27,1.49),(-.262,1.447),(-.47,1.385),(-1.084,1.021)],.009)
 side(black,[(1.105,1.451),(1.174,1.43),(1.31,1.041),(1.23,1.039)],.01)
 side(glass,[(1.167,1.431),(1.298,1.403),(1.707,1.04),(1.294,1.04)])
 side(paint,[(1.297,1.412),(1.378,1.399),(2.062,1.013),(1.694,1.036)],.005)
 for x in (-.008,.986):
  box(leather,x,s*.394,1.134,.182,.457,.299,.075).rotation_euler.y=.17
  box(black,x+.039,s*.394,1.335,.152,.271,.171,.063)
 for pts in [[(-1.14,1.022),(-.94,.789),(-.888,.267)],[(.175,1.028),(.143,.799),(.114,.268)],[(1.28,1.042),(1.31,.816),(1.032,.614),(.916,.271)]]:
  for (x,z),(xx,zz) in zip(pts,pts[1:]):
   def pt(x,z):return (x,s*((.841 if z>1 else .933)+.029*max(0,abs(x)-.6)),z)
   rail(black,pt(x,z),pt(xx,zz),.009)
 for a,d in zip(front[:4]+[rear[1],rear[2]],front[1:5]+[rear[2],rear[3]]):
  rail(steel,(a[0],s*(.835-.29*(a[1]-1)),a[1]),(d[0],s*(.835-.29*(d[1]-1)),d[1]),.012)
 rail(black,(-1.13,s*.838,1.014),(1.69,s*.842,1.039),.024)
 box(black,0,s*.915,.265,1.905,.028,.033)
 box(paint,0,s*.906,.208,1.968,.063,.076)
 for x in (-.06,1.01):
  box(black,x,s*(.914 if x<0 else .933),.874,.164,.036,.044)
  box(paint,x,s*(.931 if x<0 else .948),.88,.19,.03,.029)
 rail(black,(-.925,s*.817,1.036),(-.894,s*1.005,1.103),.042)
 box(paint,-.902,s*1.023,1.111,.116,.192,.071,.028)
 box(glass,-.844,s*1.023,1.111,.008,.168,.053)
 def wheel(m,x,y,z,r,d):
  b.ops.mesh.primitive_cylinder_add(vertices=64,radius=r,depth=d,location=(x,s*y,z),rotation=(pi/2,0,0));finish(m,min(.028,d*.24))
 for x in (-1.43,1.42):
  for m,y,r,d in [(black,.665,.444,.096),(rubber,.813,.37,.215),(black,.919,.287,.015),(steel,.935,.048,.023),(paint,.952,.033,.008)]:wheel(m,x,y,.37,r,d)
  wheel(disc,x,.929,.37,.206,.006)
  wheel(rim,x,.934,.37,.102,.009)
  for j in range(5):
   a=j*2*pi/5
   wheel(steel,x+.065*cos(a),.944,.37+.065*sin(a),.009,.011)
  for radius in [.298,.305,.343,.35]:
   b.ops.mesh.primitive_torus_add(major_radius=radius,minor_radius=.0024,major_segments=72,minor_segments=6,location=(x,s*.92,.37),rotation=(pi/2,0,0));finish(rubber)
  for radius,thick in [(.279,.009),(.252,.004)]:
   b.ops.mesh.primitive_torus_add(major_radius=radius,minor_radius=thick,major_segments=64,minor_segments=8,location=(x,s*.929,.37),rotation=(pi/2,0,0));finish(steel)
  for j in range(7):
   a=j*2*pi/7
   def polar(r,b):return (x+r*sin(a+b),s*(.944 if outer else .931),.37+r*cos(a+b))
   for k in (-1,1):
    outer=False
    rail(rim,polar(.048,.09*k),polar(.185,.269*k),.031)
    rail(rim,polar(.185,.269*k),polar(.275,.244*k),.025)
    outer=True
    rail(steel,polar(.048,.09*k),polar(.185,.269*k),.018)
    rail(steel,polar(.185,.269*k),polar(.275,.244*k),.014)
 box(paint,-2.317,s*.807,.501,.115,.134,.662,.021)
 box(black,-2.335,s*.517,.746,.086,.427,.12,.022)
 for y in (.425,.534,.643):
  b.ops.mesh.primitive_cylinder_add(vertices=32,radius=.034,depth=.014,location=(-2.389,s*y,.744),rotation=(0,pi/2,0));finish(disc,.004)
  b.ops.mesh.primitive_uv_sphere_add(segments=20,ring_count=10,location=(-2.398,s*y,.744));o=finish(glass);o.scale=(.008,.029,.029)
  box(led,-2.409,s*y,.756,.003,.022,.004)
 for y in range(8):box(rim,-2.396,s*(.225+.016*y),.741,.006,.007,.059)
 box(black,-2.371,s*.611,.381,.018,.243,.101,.009)
 for h in range(3):box(rim,-2.383,s*.611,.35+.029*h,.012,.225,.009)
 box(led,-2.394,s*.529,.794,.012,.363,.009)
 box(red,2.232,s*.541,.833,.039,.474,.098)
 rail(black,(-2.288,s*.747,.837),(-1.16,s*.754,1.023),.009)
box(black,-2.325,0,.751,.092,1.51,.145)
box(paint,-2.318,0,.497,.105,1.46,.323,.032)
box(black,-2.342,0,.259,.102,1.491,.186)
for i in range(4):box(rim,-2.398,0,.208+i*.027,.016,1.21,.009)
box(black,-2.378,0,.426,.016,.527,.121)
box(steel,-2.376,0,.747,.009,.105,.031)
box(black,2.203,0,.353,.103,1.56,.144)
box(red,2.248,0,.84,.015,1.28,.022)
b.context.preferences.filepaths.save_version=0
b.ops.wm.save_as_mainfile(filepath=os.path.abspath('ONE.blend'))
b.ops.export_scene.gltf(filepath=os.path.abspath('ONE.glb'),export_apply=True)
