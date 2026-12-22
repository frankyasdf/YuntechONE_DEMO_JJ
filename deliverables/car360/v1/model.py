import bpy as b,math,os
from math import *
b.ops.wm.read_factory_settings(use_empty=True)
def mat(name,col,metal=.25):
 m=b.data.materials.new(name);m.diffuse_color=(*col,1);m.metallic=metal;m.roughness=.25;return m
paint=mat('Lagoon',(.008,.59,.52),.36)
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
 for x,w,z,t,u in rows:
  i=len(v)
  ring=[(w*.92,z),(w,z+.12*(t-z)),(w*.99,z+.8*(t-z)),(u,t-.035),(u*.82,t),(0,t+.012)]
  ring+= [(-y,h) for y,h in ring[-2::-1]]
  v.extend((x,y,h) for y,h in ring)
  n=len(ring)
  if i:
   for k in range(n):
    j=(k+1)%n;f.append((i-n+k,i-n+j,i+j,i+k))
 f+=[tuple(reversed(range(n))),tuple(range(i,i+n))]
 mesh=b.data.meshes.new(m.name);mesh.from_pydata(v,[],f);o=b.data.objects.new(m.name,mesh);b.context.collection.objects.link(o);b.context.view_layer.objects.active=o;finish(m,r)
loft(paint,[(-2.26,.73,.22,.72,.65),(-2.14,.88,.18,.83,.76),(-1.72,.94,.17,.94,.83),(-1.12,.93,.17,1.01,.83),(.32,.91,.17,1.04,.81),(1.48,.96,.17,1.09,.84),(2.08,.91,.19,1.05,.81),(2.24,.8,.28,.99,.75)],.065)
loft(glass,[(-1.19,.826,.96,1.025,.79),(-.59,.79,.98,1.38,.705),(-.28,.786,1,1.475,.68),(.21,.79,1,1.515,.69),(.94,.808,1,1.49,.69),(1.22,.81,1,1.435,.71),(1.98,.803,1,1.074,.74)],.042)
loft(black,[(-.53,.69,1.36,1.43,.65),(-.22,.713,1.427,1.515,.655),(.32,.717,1.465,1.55,.65),(1.03,.72,1.416,1.518,.65),(1.32,.735,1.405,1.46,.69)],.025)
def wheel(m,x,y,z,r,d):
 b.ops.mesh.primitive_cylinder_add(vertices=48,radius=r,depth=d,location=(x,y,z),rotation=(pi/2,0,0));finish(m,min(.036,d*.25))
for s in (-1,1):
 for x in (-1.43,1.42):
  for m,y,r,d in [(black,.923,.403,.068),(rubber,.925,.365,.155),(steel,1,.286,.02),(black,1.012,.266,.012),(steel,1.033,.068,.024),(paint,1.05,.036,.01)]:wheel(m,x,y*s,.37,r,d)
  for j in range(10):
   a=j*pi/5
   box(steel,x+.155*sin(a),s*1.026,.37+.155*cos(a),.035,.018,.225,.007).rotation_euler.y=a+.17
 box(black,0,s*.89,.223,2.07,.09,.086)
 box(black,.22,s*.779,1.263,.086,.051,.47).rotation_euler.x=s*.165
 for x in (-.1,.91):box(black,x,s*.922,.876,.215,.036,.038)
 box(black,-.91,s*.893,1.042,.115,.24,.06)
 box(paint,-.89,s*1.012,1.103,.224,.18,.122,.055)
 box(glass,-.776,s*1.012,1.103,.012,.143,.084)
 box(black,-2.248,s*.53,.641,.075,.418,.135,.036)
 box(led,-2.29,s*.53,.676,.024,.375,.032)
 box(red,2.234,s*.55,.823,.044,.447,.104)
box(black,-2.248,0,.388,.09,1.42,.215,.043)
for z in (.34,.395,.45):box(steel,-2.297,0,z,.01,1.26,.009)
box(black,-2.25,0,.235,.102,1.52,.075)
box(led,-2.27,0,.675,.02,.69,.015)
box(black,2.2,0,.36,.109,1.56,.146)
box(red,2.247,0,.84,.016,1.28,.025)
box(black,2.142,0,1.044,.17,1.61,.052)
b.context.preferences.filepaths.save_version=0
b.ops.wm.save_as_mainfile(filepath=os.path.abspath('ONE.blend'))
b.ops.export_scene.gltf(filepath=os.path.abspath('ONE.glb'),export_apply=True)
