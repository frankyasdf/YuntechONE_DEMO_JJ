"""YunTech ONE V5. Orthographic section lofts in reference-image pixel coordinates.
X points rearward. Blender Y negative is driver's side. q increases down the sheet.
One unit in the mesh is 280 px. The scale is for display, not metrology."""
import bpy as b, os
from math import sin,cos,pi,sqrt,atan2
from pathlib import Path
base=Path(__file__).resolve().parent
b.ops.wm.read_factory_settings(use_empty=True)
def sheet(name):
    im=b.data.images.load(str(base/'reference'/name))
    im.pack()
    return im
views=sheet('ONE-views.png')
plan=sheet('ONE-top.png')
def material(name,image=None,color=(1,1,1),metal=.12,rough=.3):
    m=b.data.materials.new(name)
    m.use_nodes=True
    m.use_backface_culling=False
    graph=m.node_tree
    p=graph.nodes['Principled BSDF']
    p.inputs['Base Color'].default_value=(*color,1)
    p.inputs['Metallic'].default_value=metal
    p.inputs['Roughness'].default_value=rough
    if image:
        tex=graph.nodes.new('ShaderNodeTexImage')
        tex.image=image
        tex.location=(-360,290)
        graph.links.new(tex.outputs[0],p.inputs['Base Color'])
    return m
body=material('Jade shell',views)
hood=material('Jade hood',plan)
front=material('Front fascia',views)
tail=material('Rear fascia',views)
roof=material('Carbon',plan,metal=.29,rough=.22)
wind=material('Windshield',plan,metal=.26,rough=.17)
glass=material('Side glass',views,metal=.2,rough=.18)
rubber=material('Rubber',color=(.012,.014,.017),rough=.78)
rim=material('Wheel face',views,metal=.37)
trim=material('Shadowline',color=(.009,.013,.016))
seat=material('Cabin',color=(.035,.042,.052),rough=.64)
chrome=material('Alloy',color=(.45,.51,.57),metal=.84)
def space(p):
    u,v,q=p[:3]
    return ((u-770)/280,v/280,(465-q)/280)
def mesh(name,m,verts,faces,smooth=True):
    data=b.data.meshes.new(name)
    data.from_pydata([space(p) for p in verts],[],faces)
    data.materials.append(m)
    uv=data.uv_layers.new(name='Sheet')
    for loop in data.loops:
        pt=verts[loop.vertex_index]
        a,c=pt[3:5] if len(pt)>3 else (pt[0],pt[2])
        uv.data[loop.index].uv=(a/1024,1-c/1536) if m in (hood,wind,roof) else (a/1536,1-c/1024)
    for p in data.polygons:p.use_smooth=smooth
    data.update()
    obj=b.data.objects.new(name,data)
    b.context.collection.objects.link(obj)
    return obj
def grid(name,m,rows,flip=False,smooth=True,closed=False):
    w=len(rows[0]); assert all(len(row)==w for row in rows)
    faces=[]
    for k in range(len(rows)-1):
        for j in range(w if closed else w-1):
            a=k*w+j;d=k*w+(j+1)%w
            face=(a,d,d+w,a+w)
            faces.append(face[::-1] if flip else face)
    return mesh(name,m,[p for row in rows for p in row],faces,smooth)
def mix(a,d,r):return a+(d-a)*r
def line(table,x):
    if x<=table[0][0]:return table[0][1:]
    for a,d in zip(table,table[1:]):
        if x<=d[0]:
            return tuple(mix(v,w,(x-a[0])/(d[0]-a[0])) for v,w in zip(a[1:],d[1:]))
    return table[-1][1:]
def steps(n):return [i/n for i in range(n+1)]
def cushion(name,m,u,v,q,l,w,h,r=4):
    b.ops.mesh.primitive_cube_add(size=1,location=space((u,v,q)))
    o=b.context.object;o.name=name;o.dimensions=(l/280,w/280,h/280)
    b.ops.object.transform_apply(location=False,rotation=False,scale=True)
    o.data.materials.append(m)
    mod=o.modifiers.new('Edge radius','BEVEL');mod.width=r/280;mod.segments=4
    o.data.use_auto_smooth=True
    o.modifiers.new('Weighted normals','WEIGHTED_NORMAL')
    return o
# Per section: x, height of outside shoulder (q), outside width, center q,
# setback at center, half-width on overhead image, image station.
crown=[
 (174,250,237,247,-51,221,145),(199,232,240,229,-37,229,176),
 (244,210,241,201,-26,236,215),(304,190,239,180,-18,241,279),
 (365,175,235,166,-15,240,340),(402,166,231,160,-17,238,374),
 (448,161,224,155,-27,231,406),
 (490,134,216,129,-29,222,449),(545,102,204,94,-35,210,505),
 (601,73,192,65,-31,198,553),(643,53,182,45,-25,191,591),
 (676,43,178,35,-18,186,616),
 (732,34,175,27,-10,184,675),(830,29,174,23,0,184,787),
 (960,29,174,23,0,184,925),(1065,36,175,28,8,185,1042),
 (1123,46,177,36,15,188,1110),
 (1180,72,190,56,20,199,1160),(1240,100,205,84,22,214,1219),
 (1301,132,222,120,17,227,1294),(1327,141,231,134,12,233,1310),
 (1367,159,241,151,41,232,1343)]
def topsection(rec):
    x,q,w,z,dx,tw,ty=rec
    out=[]
    for f in [-1,-.984,-.95,-.895,-.83,-.775,-.69,-.55,-.38,-.2,0,.2,.38,.55,.69,.775,.83,.895,.95,.984,1]:
        k=abs(f)
        h=mix(z,q,k*k)
        if x<=448:h-=max(0,1-abs(k-.77)*5)*min(7,(x-174)*.16,(448-x)*.09)
        u=x+dx*(1-k**6 if x in (174,1367) else 1-k*k)
        out.append((u,w*f,h,512+tw*f,ty+((1 if x<740 else -1)*k**2*min(31,abs(dx)))))
    return out
for name,m,a,d in [('Bonnet',hood,0,6),('Curved front screen',wind,6,11),('Panoramic canopy',roof,11,16),('Rear glass',wind,16,20),('Deck lid',hood,20,21)]:
    grid(name,m,[topsection(r) for r in crown[a:d+1]],True)
# The upper edge of each full-depth flank follows the lower window seal.
belt=[(x,q,w) for x,q,w,*_ in crown[:7]]+[(477,177,228),(554,176,228),(822,163,229),(1115,151,230),(1190,147,229),(1327,141,231),(1367,159,241)]
widths=[(174,246),(234,254),(296,263),(350,266),(417,261),(510,255),(724,253),(972,256),(1060,262),(1154,267),(1244,264),(1300,259),(1367,252)]
def width(x,y):
    h,w=line(belt,x)
    a=line(widths,x)[0]
    return line([(h,w),(h+12,mix(w,a,.48)),(h+31,a-5),(h+52,a),(h+57,a+.45),(h+65,a-1),(326,a-4),(345,a-7),(353,a-11),(375,a-13),(382,a-10),(401,a-9)],y)[0]
def endq(x):return line([(174,401),(450,402),(1031,402),(1154,409),(1268,397),(1367,372)],x)[0]
def wheelcut(x):
    r=min(abs(x-348),abs(x-1154))
    return 365-sqrt(max(0,114*114-r*r)) if r<=114 else endq(x)
for s in (-1,1):
    for a,d,arch in [(174,234,False),(234,462,True),(462,1040,False),(1040,1268,True),(1268,1367,False)]:
        if arch:
            xs=[a+114-114*cos(t*pi) for t in steps(52)]
        else:xs=[mix(a,d,t) for t in steps(max(6,int((d-a)/12)))]
        xs=sorted(set(xs+[x for x,*_ in belt if a<x<d]))
        rows=[]
        for x in xs:
            h=line(belt,x)[0];bottom=wheelcut(x) if arch else endq(x)
            row=[]
            for t in [0,.06,.15,.226,.25,.28,.45,.63,.73,.77,.81,.88,.91,1]:
                q=mix(h,bottom,t)
                bulge=2*max(0,1-(bottom-q)/15)*min(1,(x-a)/16,(d-x)/16) if arch else 0
                row.append((x,s*(width(x,q)+bulge),q))
            rows.append(row)
        grid('Contoured flank',body,rows,s<0)
        if arch:
            # Occlude opposite tire and floor at low camera angles.
            wall=[(x,s*174,q) for x,y,q in [row[-1] for row in rows]]
            wall.extend([(xs[-1],s*174,399),(xs[0],s*174,399)])
            mesh('Arch liner',rubber,wall,[tuple(range(len(wall)))])
            grid('Recessed wheel well',rubber,[[(x,y,q),(x,s*174,q)] for x,y,q in [row[-1] for row in rows]])
    # Canted glazing built as independent panels, with stationary posts.
    pairs=[(448,448),(490,477),(545,522),(601,588),(643,639),(676,674),(732,730),(840,822),(861,850),(1058,1080),(1080,1115),(1169,1179),(1180,1195),(1240,1250),(1301,1300),(1327,1327)]
    sections=[]
    for xt,xb in pairs:
        qt,wt,*_=line(crown,xt);qb,wb=line(belt,xb)
        row=[]
        for t in (0,.115,.155,.38,.62,.84,.94,.975,1):
            x=mix(xt,xb,t);q=mix(qt,qb,t);v=mix(wt,wb,t)+4*sin(t*pi)
            # Suppress the mirror baked into the A-pillar. The real pod is 3D.
            row.append((x,s*v,q,610+min(90,x-450),min(157,128+.15*(q-110))) if 475<=x<565 and q>125 else (x,s*v,q))
        sections.append(row)
    for a,d,name,m in [(0,2,'A pillar',body),(2,7,'Pane'+str(int(s>0)),glass),(7,8,'B pillar',body),(8,9,'Pane'+str(2+int(s>0)),glass),(9,10,'Rear divider',body),(10,11,'Quarter glass',glass),(11,15,'Sail panel',body)]:
        part=sections[a:d+1]
        if name.startswith('Pane'):
            grid('Upper reveal',body,[p[:3] for p in part],s<0)
            grid('Belt seal',body,[p[-3:] for p in part],s<0)
            part=[p[2:-2] for p in part]
        grid(name,m,part,s<0)
    # Under-glass return and interior, kept below the window openings.
    grid('Inner sill',trim,[[(x,s*w,q),(x,s*(w-16),q+13),(x,s*(w-16),277)] for x,q,w in belt[6:-1]])
    for u in (753,1032):
        cushion('Seat back',seat,u,s*104,149,49,129,101,16).rotation_euler.y=.15
        cushion('Head restraint',seat,u+8,s*104,84,40,78,50,13)
        cushion('Headrest stitching',trim,u+8,s*104,102,42,77,4,1)
    for q,x,w,v in [(164,505,18,244),(154,519,19,263)]:
        cushion('Mirror arm',trim,x,s*v,q,w,49,10,4)
    # Rounded two-piece mirror cap projected onto its own 3D shell.
    rows=[]
    for t in steps(14):
        a=pi*t
        row=[]
        for j in range(28):
            ang=2*pi*j/28
            x=540+29*sin(a)*cos(ang);q=147+19*cos(a)
            y=s*(275+28*sin(a)*sin(ang))
            row.append((x,y,q,542+(x-540)*.87,q+1))
        rows.append(row)
    grid('Mirror pod',body,rows,closed=True)
    cushion('Mirror lens',trim,564,s*275,148,4,46,24,2)
# Main end panels taper into the wheel shoulders. UV coordinates stay on
# the corresponding single view even when the surface steps into a recess.
for isfront,x0,m,xc in [(True,174,front,420),(False,1367,tail,1126)]:
    levels=[(250,714,123),(255,718,127),(261,725,133),(279,744,137),(286,748,134),(292,758,120),(298,762,120),(349,842,123),(358,850,125),(364,858,130),(368,864,125),(390,883,123),(401,892,129)] if isfront else [(159,653,1408),(165,658,1404),(176,667,1400),(216,702,1399),(221,705,1398),(238,726,1411),(246,732,1413),(322,815,1412),(330,822,1416),(339,833,1418),(366,873,1413),(372,885,1410)]
    rows=[]
    for i,(q,v,tip) in enumerate(levels):
        row=[]
        for f in [-1,-.978,-.94,-.905,-.882,-.853,-.773,-.6,-.52,-.46,-.3,0,.3,.46,.52,.6,.773,.853,.882,.905,.94,.978,1]:
            k=abs(f);wid=width(x0,q)
            margin=(1-k*k)
            if isfront:
                # Body-coloured outer blades wrap around the inset optic strip.
                x=mix(tip,174,k**6)
                if 1<=i<=4:x+=min(1,(1-k)/.1)*3
                if 5<=i<=9:x+=min(1,max(0,(k-.5)/.09))*6*(1-max(0,(k-.88)/.12))
                if i>=9:x+=4*(1-k)
                u=xc+f*(274 if i<9 else 271)
            else:
                x=mix(tip,1367,k**5)
                u=xc-f*267
            if i==0:x=mix(tip,x0,k**6)
            row.append((x,f*wid,q-(3 if isfront else 8)*margin*(1 if i==0 else 0),u,v))
        rows.append(row)
    grid('Recessed nose' if isfront else 'Tailgate',m,rows,not isfront,False)
# Turned tire profile and dished, textured turbine wheel faces.
for s in (-1,1):
    for cx in (348,1154):
        def ring(r,depth):
            return [(cx+r*cos(a),s*depth,365+r*sin(a)) for a in [2*pi*j/96 for j in range(96)]]
        grid('Tread',rubber,[ring(r,d) for r,d in [(71,184),(91,184),(98,189),(100,198),(100,207),(98,208),(98,210),(100,211),(100,220),(98,221),(98,223),(100,224),(100,232),(98,233),(98,235),(100,236),(99,244),(97,248)]],s>0,closed=True)
        grid('Diamond cut wheel',rim,[ring(r,d) for r,d in [(97,248),(93,252),(85,253),(78,251),(75,251),(73,253),(70,253),(68,250),(58,249),(44,246),(27,244),(17,248),(13,249),(10,250),(.01,250)]],s>0,closed=True)
        cushion('Axle',trim,cx,s*125,365,29,141,30)
cushion('Floor',trim,776,0,383,814,366,29)
cushion('Front lower valance',trim,226,0,389,151,410,21)
cushion('Undertray',trim,1285,0,375,180,389,20)
for sign in (-1,1):
    cushion('Rocker return',trim,750,sign*230,395,572,20,13)
    cushion('Rear seat base',seat,971,sign*104,191,137,130,32,12)
    cushion('Seat base',seat,693,sign*104,191,137,130,32,12)
    cushion('Interior door pad',trim,783,sign*209,182,628,15,34,6)
    for u in (753,1032):
        cushion('Headrest post',chrome,u,sign*104,109,10,26,25,2)
cushion('Parcel shelf',trim,1167,0,158,260,392,12)
cushion('Dashboard',trim,539,0,165,202,399,26,11)
cushion('Interior tub',trim,780,0,210,615,424,27,7)
cushion('Console',seat,724,0,180,149,60,33)
b.ops.mesh.primitive_torus_add(major_radius=.146,minor_radius=.014,major_segments=40,minor_segments=8,location=space((631,-113,139)),rotation=(0,1.09,0))
b.context.object.data.materials.append(trim)
# Collection remains editable. Every UV atlas is embedded in both deliveries.
b.context.preferences.filepaths.save_version=0
b.ops.wm.save_as_mainfile(filepath=str(base/'ONE.blend'))
b.ops.export_scene.gltf(filepath=str(base/'ONE.glb'),export_apply=True)
