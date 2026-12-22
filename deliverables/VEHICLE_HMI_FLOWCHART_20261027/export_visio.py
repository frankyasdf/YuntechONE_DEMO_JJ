"""Write a native, editable Visio VSDX package with glued connector endpoints.

Format reference:
https://learn.microsoft.com/en-us/office/client-developer/visio/introduction-to-the-visio-file-formatvsdx
"""

from __future__ import annotations

from collections import defaultdict
import json
import math
from pathlib import PurePosixPath
import posixpath
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree as E

from build_diagram import BLUE, HEIGHT, INK, MUTED, OUT, PAGES, WIDTH


NS = "http://schemas.microsoft.com/office/visio/2012/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
VR = "http://schemas.microsoft.com/visio/2010/relationships/"


def element(name, parent=None, **attrs):
    qname = f"{{{NS}}}{name}"
    if parent is None:
        return E.Element(qname, nsmap={None: NS, "r": REL}, **attrs)
    return E.SubElement(parent, qname, **attrs)


def value(n):
    return f"{n:.12g}" if isinstance(n, (float, int)) else str(n)


def cell(parent, name, val, formula=None):
    attrs = dict(N=name, V=value(val))
    if formula is not None:
        attrs["F"] = formula
    return element("Cell", parent, **attrs)


def cells(parent, mapping):
    for k, v in mapping.items():
        cell(parent, k, v)


def xml(root):
    return E.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)


def relationships(items):
    root = E.Element(f"{{{PKG}}}Relationships", nsmap={None: PKG})
    for rid, kind, target in items:
        E.SubElement(root, f"{{{PKG}}}Relationship", Id=rid, Type=kind, Target=target)
    return xml(root)


def text_style(shape, size=20, bold=True, ink=INK):
    cells(shape, {"VerticalAlign": 1, "LeftMargin": .045, "RightMargin": .045,
                  "TopMargin": .025, "BottomMargin": .025, "TxtAngle": 0})
    section = element("Section", shape, N="Character")
    for index, font_size in ((0, size), (1, 16)):
        row = element("Row", section, IX=str(index))
        cells(row, {"Font": 0, "AsianFont": 0, "Size": font_size/100,
                    "Color": ink, "Style": 1 if bold and index == 0 else 0,
                    "LangID": 1028})
    section = element("Section", shape, N="Paragraph")
    row = element("Row", section, IX="0")
    cells(row, {"HorzAlign": 1, "IndFirst": 0, "IndLeft": 0, "IndRight": 0,
                "SpBefore": 0, "SpAfter": 0, "SpLine": -1.15})


def set_text(shape, lines):
    text = element("Text", shape)
    for i, line in enumerate(lines):
        marker = element("cp", text, IX="0" if i == 0 else "1")
        marker.tail = line + ("\n" if i < len(lines)-1 else "")


def box(shapes, sid, name, x, y, w, h, *, shape="rect", fill="#FFFFFF", stroke=INK,
        line=True, size=20, bold=True, ink=INK, points=()):
    result = element("Shape", shapes, ID=str(sid), NameU=name, Name=name,
                     Type="Shape", LineStyle="0", FillStyle="0", TextStyle="0")
    cells(result, {"PinX": (x+w/2)/100, "PinY": (HEIGHT-y-h/2)/100,
                   "Width": w/100, "Height": h/100, "LocPinX": w/200,
                   "LocPinY": h/200, "Angle": 0, "LineColor": stroke,
                   "LineWeight": .016, "LinePattern": int(line),
                   "FillForegnd": fill, "FillPattern": int(line),
                   "FillBkgnd": "#FFFFFF", "Rounding": .19 if shape=="round" else 0})
    for name, val, formula in (
        ("TxtPinX", w/200, "Width*0.5"),
        ("TxtPinY", h/200, "Height*0.5"),
        ("TxtWidth", w/100, "Width"),
        ("TxtHeight", h/100, "Height"),
        ("TxtLocPinX", w/200, "TxtWidth*0.5"),
        ("TxtLocPinY", h/200, "TxtHeight*0.5"),
    ):
        cell(result, name, val, formula)
    text_style(result, size, bold, ink)
    geo = element("Section", result, N="Geometry", IX="0")
    cells(geo, {"NoFill": int(not line), "NoLine": int(not line),
                "NoShow": 0, "NoSnap": 0})
    polygon = ([(.5,1),(1,.5),(.5,0),(0,.5),(.5,1)] if shape=="diamond" else
               [(20/w,1),(1,1),(1-20/w,0),(0,0),(20/w,1)] if shape=="input" else
               [(0,0),(1,0),(1,1),(0,1),(0,0)])
    for index, (a,b) in enumerate(polygon):
        row = element("Row", geo, T="RelMoveTo" if index==0 else "RelLineTo", IX=str(index+1))
        cells(row, {"X": a, "Y": b})
    if points:
        connection = element("Section", result, N="Connection")
        for index,(px,py) in enumerate(points):
            a,b = (px-x)/w, 1-(py-y)/h
            row = element("Row", connection, IX=str(index))
            cell(row,"X",a*w/100,f"Width*{value(a)}")
            cell(row,"Y",b*h/100,f"Height*{value(b)}")
            cells(row,{"DirX": 0,"DirY": 0,"Type": 0})
    return result


def connector(shapes, connects, sid, edge, node_ids, ports):
    points=[(x/100,(HEIGHT-y)/100) for x,y in edge["points"]]
    (bx,by),(ex,ey)=points[0],points[-1]
    length=math.hypot(ex-bx,ey-by)
    angle=math.atan2(ey-by,ex-bx)
    shape=element("Shape",shapes,ID=str(sid),NameU=f"Connector.{sid}",Type="Shape",
                  LineStyle="0",FillStyle="0",TextStyle="0")
    cell(shape,"PinX",(bx+ex)/2,"(BeginX+EndX)/2")
    cell(shape,"PinY",(by+ey)/2,"(BeginY+EndY)/2")
    cell(shape,"Width",length,"SQRT((EndX-BeginX)^2+(EndY-BeginY)^2)")
    cell(shape,"Height",0)
    cell(shape,"LocPinX",length/2,"Width/2")
    cell(shape,"LocPinY",0)
    cell(shape,"Angle",angle,"ATAN2(EndY-BeginY,EndX-BeginX)")
    for prefix,key,point,coords in (("Begin",edge["source"],edge["points"][0],(bx,by)),
                                    ("End",edge["target"],edge["points"][-1],(ex,ey))):
        port=ports[key].index(point)+1
        target=node_ids[key]
        formula=f"PAR(PNT(Sheet.{target}!Connections.X{port},Sheet.{target}!Connections.Y{port}))"
        cell(shape,prefix+"X",coords[0],formula)
        cell(shape,prefix+"Y",coords[1],formula)
        element("Connect",connects,FromSheet=str(sid),FromCell=prefix+"X",
                FromPart="9" if prefix=="Begin" else "12",ToSheet=str(target),
                ToCell=f"Connections.X{port}",ToPart=str(100+port-1))
    cells(shape,{"LineColor":INK,"LinePattern":1,"LineWeight":.016,
                 "BeginArrow":0,"EndArrow":4,"EndArrowSize":2,"FillPattern":0,
                 "ShapeRouteStyle":1,"ConFixedCode":3,"ConLineRouteExt":0,
                 "GlueType":2,"ObjType":2})
    section=element("Section",shape,N="Geometry",IX="0")
    cells(section,{"NoFill":1,"NoLine":0,"NoShow":0,"NoSnap":0})
    for index,(x,y) in enumerate(points):
        dx,dy=x-bx,y-by
        lx=dx*math.cos(angle)+dy*math.sin(angle)
        ly=-dx*math.sin(angle)+dy*math.cos(angle)
        row=element("Row",section,T="MoveTo" if index==0 else "LineTo",IX=str(index+1))
        cell(row,"X",lx,f"Width*{value(lx/length)}")
        cell(row,"Y",ly,f"Width*{value(ly/length)}")


def page_contents(page):
    root=element("PageContents")
    root.set("{http://www.w3.org/XML/1998/namespace}space","preserve")
    shapes=element("Shapes",root)
    connects=element("Connects",root)
    ids={node["id"]:i+1 for i,node in enumerate(page["nodes"])}
    ports=defaultdict(list)
    for edge in page["edges"]:
        for key,point in ((edge["source"],edge["points"][0]),(edge["target"],edge["points"][-1])):
            if point not in ports[key]:
                ports[key].append(point)
    for i,edge in enumerate(page["edges"]):
        connector(shapes,connects,1000+i,edge,ids,ports)
    for n in page["nodes"]:
        s=box(shapes,ids[n["id"]],n["id"],n["x"],n["y"],n["w"],n["h"],
              shape=n["shape"],fill="#EAF3FC" if n["accent"] else "#FFFFFF",
              stroke=BLUE if n["accent"] else INK,points=ports[n["id"]])
        lines=[n["title"],*n["lines"]]
        if n["id"]=="wtl":
            lines[1]="Projector · 1024 → 2048"
        set_text(s,lines)
    sid=2000
    def label(name,text,x,y,w,h,size=16,bold=False,ink=INK):
        nonlocal sid
        shape=box(shapes,sid,name,x,y,w,h,line=False,size=size,bold=bold,ink=ink)
        set_text(shape,[text])
        sid+=1
    label("Title",page["title"],50,20,1360,42,29,True)
    label("Subtitle",page["subtitle"],50,69,1360,25,16,ink=MUTED)
    for i,edge in enumerate(page["edges"]):
        if edge["label"]:
            x,y=edge["label_at"]
            label(f"BranchLabel.{i}",edge["label"],x-130,y-12,260,24,15)
    for i,note in enumerate(page["notes"]):
        label(f"Note.{i}",note,50,1013+i*25,1360,25,14,ink=MUTED)
    return root


def document():
    root=element("VisioDocument")
    element("DocumentSettings",root,TopPage="0",DefaultTextStyle="0",
            DefaultLineStyle="0",DefaultFillStyle="0",DefaultGuideStyle="0")
    colors=element("Colors",root)
    element("ColorEntry",colors,IX="0",RGB="#000000")
    element("ColorEntry",colors,IX="1",RGB="#FFFFFF")
    faces=element("FaceNames",root)
    element("FaceName",faces,NameU="Noto Sans CJK TC",UnicodeRanges="-1 -1 -1 -1",
            CharSets="-1 -1",Panose="2 11 5 0 0 0 0 0 0 0",Flags="325")
    styles=element("StyleSheets",root)
    style=element("StyleSheet",styles,ID="0",NameU="No Style",Name="No Style")
    cells(style,{"EnableLineProps":1,"EnableFillProps":1,"EnableTextProps":1,
                 "LineColor":INK,"LineWeight":.016,"LinePattern":1,
                 "FillForegnd":"#FFFFFF","FillPattern":1})
    text_style(style,20,False)
    sheet=element("DocumentSheet",root,NameU="TheDoc",Name="TheDoc",
                  LineStyle="0",FillStyle="0",TextStyle="0")
    cell(sheet,"DocLangID","zh-TW")
    return root


def build():
    parts={}
    parts["_rels/.rels"]=relationships([
        ("rId1",VR+"document","visio/document.xml"),
        ("rId2","http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties","docProps/core.xml")])
    parts["visio/document.xml"]=xml(document())
    parts["visio/_rels/document.xml.rels"]=relationships([
        ("rId1",VR+"pages","pages/pages.xml"),
        ("rId2",VR+"windows","windows.xml")])
    windows=element("Windows")
    window=element("Window",windows,ID="0",WindowType="Drawing",WindowState="1073741824",
                   Page="0",ViewScale="0.6",ViewCenterX="7.3",ViewCenterY="5.5")
    parts["visio/windows.xml"]=xml(windows)
    pages=element("Pages")
    links=[]
    for i,page in enumerate(PAGES):
        entry=element("Page",pages,ID=str(i),NameU=page["id"],Name=page["name"])
        sheet=element("PageSheet",entry,LineStyle="0",FillStyle="0",TextStyle="0")
        cells(sheet,{"PageWidth":WIDTH/100,"PageHeight":HEIGHT/100,
                     "PageScale":1,"DrawingScale":1,"DrawingSizeType":0,
                     "DrawingScaleType":0,"ShdwOffsetX":0,"ShdwOffsetY":0})
        element("Rel",entry,**{f"{{{REL}}}id":f"rId{i+1}"})
        links.append((f"rId{i+1}",VR+"page",f"page{i+1}.xml"))
        parts[f"visio/pages/page{i+1}.xml"]=xml(page_contents(page))
    parts["visio/pages/pages.xml"]=xml(pages)
    parts["visio/pages/_rels/pages.xml.rels"]=relationships(links)
    core=E.Element("{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}coreProperties",
                   nsmap={"cp":"http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
                          "dc":"http://purl.org/dc/elements/1.1/"})
    E.SubElement(core,"{http://purl.org/dc/elements/1.1/}title").text="Whisper–WTL–LLM 車載系統流程圖"
    E.SubElement(core,"{http://purl.org/dc/elements/1.1/}creator").text="YunTech ONE"
    parts["docProps/core.xml"]=xml(core)
    content=E.Element(f"{{{CT}}}Types",nsmap={None:CT})
    E.SubElement(content,f"{{{CT}}}Default",Extension="rels",ContentType="application/vnd.openxmlformats-package.relationships+xml")
    E.SubElement(content,f"{{{CT}}}Default",Extension="xml",ContentType="application/xml")
    for name,kind in [
        ("visio/document.xml","application/vnd.ms-visio.drawing.main+xml"),
        ("visio/pages/pages.xml","application/vnd.ms-visio.pages+xml"),
        ("visio/windows.xml","application/vnd.ms-visio.windows+xml"),
        ("docProps/core.xml","application/vnd.openxmlformats-package.core-properties+xml")]:
        E.SubElement(content,f"{{{CT}}}Override",PartName="/"+name,ContentType=kind)
    for i in range(len(PAGES)):
        E.SubElement(content,f"{{{CT}}}Override",PartName=f"/visio/pages/page{i+1}.xml",
                     ContentType="application/vnd.ms-visio.page+xml")
    parts["[Content_Types].xml"]=xml(content)
    path=OUT/"vehicle_hmi_wtl_flowchart.vsdx"
    with ZipFile(path,"w",ZIP_DEFLATED) as package:
        for name,data in parts.items():
            package.writestr(name,data)
    verify(path)
    print(path)


def verify(path):
    counts=[]
    with ZipFile(path) as package:
        assert package.testzip() is None
        names=set(package.namelist())
        for name in names:
            root=E.fromstring(package.read(name))
            if name.endswith(".rels"):
                base="" if name=="_rels/.rels" else str(PurePosixPath(name).parent.parent)
                for rel in root:
                    target=posixpath.normpath(posixpath.join(base,rel.get("Target")))
                    assert target in names,(name,target)
        pages=E.fromstring(package.read("visio/pages/pages.xml"))
        assert len(pages)==len(PAGES)
        for i in range(1,len(PAGES)+1):
            root=E.fromstring(package.read(f"visio/pages/page{i}.xml"))
            ns={"v":NS}
            shapes=root.findall("v:Shapes/v:Shape",ns)
            ids={s.get("ID") for s in shapes}
            joins=root.findall("v:Connects/v:Connect",ns)
            for join in joins:
                assert join.get("FromSheet") in ids
                assert join.get("ToSheet") in ids
            connectors=[s for s in shapes if s.find("v:Cell[@N='BeginX']",ns) is not None]
            assert len(joins)==len(connectors)*2
            assert not root.findall(".//v:ForeignData",ns)
            counts.append(dict(page=i,shapes=len(shapes),connectors=len(connectors),glued_endpoints=len(joins)))
    print(json.dumps({"package":"valid","pages":counts},ensure_ascii=False))


if __name__=="__main__":
    build()
