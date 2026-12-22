"""Merge the three existing diagrams into one editable PowerPoint slide."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
from zipfile import ZipFile

from PIL import ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE, MSO_CONNECTOR
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt


OUT = Path(__file__).resolve().parent
WIDTH, HEIGHT = 3400, 1870
INK, MUTED, BLUE = "30343B", "606975", "215A91"
GRAY, TEAL = "7A828C", "35736B"
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
TITLE = "車載語音與 CAN 告警整合流程圖"


def node(key, x, y, w, h, title, *lines, shape="rect", accent=False, historical=False):
    return dict(id=key, x=x, y=y, w=w, h=h, title=title, lines=list(lines),
                shape=shape, accent=accent, historical=historical)


def edge(source, target, points, label="", label_at=None, dashed=False, ink=INK):
    return dict(source=source, target=target, points=points, label=label,
                label_at=label_at, dashed=dashed, ink=ink)


NODES = [
    node("start",1580,140,320,70,"開始／系統待命",shape="round"),
    node("wake",110,350,330,80,"喚醒詞偵測","OpenWakeWord"),
    node("manual",670,350,330,80,"HMI 語音按鍵","手動觸發收音"),
    node("record",390,500,350,85,"使用者語音輸入","指令錄音 · 16 kHz",shape="input"),
    node("encoder",390,650,350,90,"Whisper Medium Encoder","抽取語音特徵 · 1024 維"),
    node("full_decoder",110,850,330,100,"Whisper Decoder","完整 ASR 解碼為文字",historical=True),
    node("full_text",110,1070,330,100,"Whisper 轉錄文字","舊版 HMI／對照測試",historical=True),
    node("wtl",670,850,330,100,"WTL Projector","語音特徵轉接 · 1024 → 2048",accent=True),
    node("decode",670,1070,330,100,"Qwen 語音解碼成文字","目前 HMI 的辨識路徑"),
    node("clean",390,1290,350,90,"轉錄文字清理","移除重複文字與異常標點"),
    node("router",1650,405,380,95,"LLM Router（Qwen）","意圖判斷／工具選擇"),
    node("intent",1690,640,300,150,"處理類型",shape="diamond"),
    node("parse",1280,850,340,100,"工具呼叫解析與驗證","Skill Router · 參數／規則"),
    node("execute",1280,1060,340,110,"後端工具執行","CAN 車控／導航／音樂等"),
    node("chat",1670,1060,340,110,"Qwen 一般對話","生成對話回覆"),
    node("rag",2140,850,340,110,"RAG 維修手冊檢索","故障名稱／章節比對","E5＋FAISS＋重排序"),
    node("repair",2140,1060,340,130,"維修回覆／建議","故障名命中：回覆手冊原文", "症狀問題：Qwen 依據檢索回答","CAN：來源驗證／回退原文"),
    node("reply",1650,1370,380,100,"回覆整合／HMI 顯示","語音：回答或工具結果","CAN：異常名稱＋數值＋建議"),
    node("tts",1650,1550,380,90,"語音播報（TTS）","PrimeTTS（中）／Piper（英）"),
    node("can_rx",2850,350,350,85,"接收／解析 CAN 訊框","SocketCAN · 預設 can0"),
    node("can_hmi",2850,510,350,85,"更新 HMI 即時車況","電池／車速／車門等"),
    node("monitor",2850,670,350,90,"車況異常監控","門檻／持續時間／遲滯"),
    node("abnormal",2870,830,310,140,"觸發異常？",shape="diamond"),
    node("need_manual",2870,1050,310,140,"需要查手冊？",shape="diamond"),
    node("fixed",2850,1300,350,100,"即時安全警告","超速／行駛中車門開啟","使用內建安全訊息"),
]

EDGES = [
    edge("start","wake",[(1740,210),(1740,240),(275,240),(275,350)]),
    edge("start","manual",[(1740,210),(1740,240),(835,240),(835,350)]),
    edge("start","can_rx",[(1740,210),(1740,240),(3360,240),(3360,392.5),(3200,392.5)],ink=TEAL),
    edge("wake","record",[(275,430),(275,470),(565,470),(565,500)]),
    edge("manual","record",[(835,430),(835,470),(565,470),(565,500)]),
    edge("record","encoder",[(565,585),(565,650)]),
    edge("encoder","full_decoder",[(565,740),(565,790),(275,790),(275,850)],"完整 Whisper：舊版／對照",(275,817),True,GRAY),
    edge("encoder","wtl",[(565,740),(565,790),(835,790),(835,850)],"WTL：目前 HMI",(835,817)),
    edge("full_decoder","full_text",[(275,950),(275,1070)],dashed=True,ink=GRAY),
    edge("full_text","clean",[(275,1170),(275,1335),(390,1335)],dashed=True,ink=GRAY),
    edge("wtl","decode",[(835,950),(835,1070)],"語音 embeddings",(945,1010)),
    edge("decode","clean",[(835,1170),(835,1335),(740,1335)]),
    edge("clean","router",[(740,1335),(1130,1335),(1130,452.5),(1650,452.5)],"清理後文字",(1380,430)),
    edge("router","intent",[(1840,500),(1840,640)]),
    edge("intent","parse",[(1690,715),(1450,715),(1450,850)],"車控／工具",(1450,790)),
    edge("parse","execute",[(1450,950),(1450,1060)]),
    edge("execute","reply",[(1450,1170),(1450,1420),(1650,1420)],"執行結果",(1450,1280)),
    edge("intent","chat",[(1840,790),(1840,1060)],"一般對話",(1840,960)),
    edge("chat","reply",[(1840,1170),(1840,1370)]),
    edge("intent","rag",[(1990,715),(2310,715),(2310,850)],"維修問題",(2310,790)),
    edge("rag","repair",[(2310,960),(2310,1060)]),
    edge("repair","reply",[(2310,1190),(2310,1270),(2080,1270),(2080,1420),(2030,1420)]),
    edge("reply","tts",[(1840,1470),(1840,1550)]),
    edge("tts","start",[(1840,1640),(1840,1690),(40,1690),(40,175),(1580,175)],"回到待命（CAN 持續接收）",(1120,1668)),
    edge("can_rx","can_hmi",[(3025,435),(3025,510)],ink=TEAL),
    edge("can_hmi","monitor",[(3025,595),(3025,670)],ink=TEAL),
    edge("monitor","abnormal",[(3025,760),(3025,830)],ink=TEAL),
    edge("abnormal","can_rx",[(3180,900),(3290,900),(3290,392.5),(3200,392.5)],"否／持續監控",(3240,635),ink=TEAL),
    edge("abnormal","need_manual",[(3025,970),(3025,1050)],"是",(3070,1010),ink=TEAL),
    edge("need_manual","rag",[(2870,1120),(2680,1120),(2680,905),(2480,905)],"是／查手冊",(2600,878),ink=TEAL),
    edge("need_manual","fixed",[(3025,1190),(3025,1300)],"否／即時警告",(3145,1245),ink=TEAL),
    edge("fixed","reply",[(2850,1350),(2680,1350),(2680,1420),(2030,1420)],ink=TEAL),
]

NOTES = [
    "實線為目前 HMI 流程；灰色虛線為完整 Whisper 的舊版／對照路徑。圖示整合架構，現行啟動腳本尚無雙路切換。",
    "WTL 使用 projector_best.safetensors；語音解碼、路由與回答共用常駐 Qwen。等待中的 CAN 故障任務優先取得模型。",
    "CAN 接收與語音處理並行；RAG 失敗使用安全預設訊息，相同異常解除後才允許再次告警。",
]


def unit(value):
    return Inches(value/100)


def rgb(value):
    return RGBColor.from_string(value.lstrip("#"))


def font_width(text, size, bold=False):
    return ImageFont.truetype(BOLD if bold else FONT, round(size*4)).getlength(text)/4


def format_text(shape, lines, title_size=26, body_size=21, bold_title=True, color=INK,
                margin=10):
    frame=shape.text_frame
    frame.clear()
    frame.word_wrap=False
    frame.margin_left=frame.margin_right=unit(margin)
    frame.margin_top=frame.margin_bottom=unit(4)
    frame.vertical_anchor=MSO_ANCHOR.MIDDLE
    available=shape.width/unit(1)-2*margin
    for i,line in enumerate(lines):
        para=frame.paragraphs[0] if i==0 else frame.add_paragraph()
        para.alignment=PP_ALIGN.CENTER
        para.space_before=para.space_after=Pt(0)
        size=title_size if i==0 else body_size
        while font_width(line,size,bold_title and i==0)>available and size>16:
            size-=.5
        para.line_spacing=Pt(30*.72)
        run=para.add_run()
        run.text=line
        run.font.name="Noto Sans CJK TC"
        run.font.size=Pt(size*.72)
        run.font.bold=bool(i==0 and bold_title)
        run.font.color.rgb=rgb(color)
        properties=run._r.get_or_add_rPr()
        face=OxmlElement("a:ea")
        face.set("typeface","Noto Sans CJK TC")
        properties.append(face)


def text_box(slide,x,y,w,h,text,size=22,bold=False,color=INK,white=False):
    shape=slide.shapes.add_textbox(unit(x),unit(y),unit(w),unit(h))
    if white:
        shape.fill.solid()
        shape.fill.fore_color.rgb=rgb("FFFFFF")
    format_text(shape,[text],size,size,bold,color,margin=2)
    return shape


def arrow(connector):
    tail=OxmlElement("a:tailEnd")
    tail.set("type","triangle")
    tail.set("w","med")
    tail.set("len","med")
    connector.line._get_or_add_ln().append(tail)


def closest_site(n, point):
    x,y,w,h=(n[k] for k in ("x","y","w","h"))
    sites=[(x+w/2,y),(x,y+h/2),(x+w/2,y+h),(x+w,y+h/2)]
    return min(range(4),key=lambda i:(sites[i][0]-point[0])**2+(sites[i][1]-point[1])**2)


def write_pptx(path):
    r=Presentation()
    r.slide_width,r.slide_height=unit(WIDTH),unit(HEIGHT)
    s=r.slides.add_slide(r.slide_layouts[6])
    s.background.fill.solid()
    s.background.fill.fore_color.rgb=rgb("FFFFFF")
    types={"rect":MSO_AUTO_SHAPE_TYPE.RECTANGLE,"round":MSO_AUTO_SHAPE_TYPE.ROUNDED_RECTANGLE,
           "input":MSO_AUTO_SHAPE_TYPE.PARALLELOGRAM,"diamond":MSO_AUTO_SHAPE_TYPE.DIAMOND}
    objects={}
    for n in NODES:
        shape=s.shapes.add_shape(types[n["shape"]],unit(n["x"]),unit(n["y"]),unit(n["w"]),unit(n["h"]))
        shape.name=n["id"]
        shape.fill.solid()
        shape.fill.fore_color.rgb=rgb("EAF3FC" if n["accent"] else "FFFFFF")
        shape.line.color.rgb=rgb(BLUE if n["accent"] else GRAY if n["historical"] else INK)
        shape.line.width=Pt(1.25)
        if n["historical"]:
            shape.line.dash_style=MSO_LINE_DASH_STYLE.DASH
        format_text(shape,[n["title"],*n["lines"]])
        objects[n["id"]]=shape
    lookup={n["id"]:n for n in NODES}
    for i,e in enumerate(EDGES):
        for k,(a,b) in enumerate(zip(e["points"],e["points"][1:])):
            connector=s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,unit(a[0]),unit(a[1]),unit(b[0]),unit(b[1]))
            connector.name=f"edge_{i}_segment_{k}"
            connector.line.color.rgb=rgb(e["ink"])
            connector.line.width=Pt(1.25)
            if e["dashed"]:
                connector.line.dash_style=MSO_LINE_DASH_STYLE.DASH
            if k==0:
                connector.begin_connect(objects[e["source"]],closest_site(lookup[e["source"]],a))
            if k==len(e["points"])-2:
                connector.end_connect(objects[e["target"]],closest_site(lookup[e["target"]],b))
                arrow(connector)
            # Place every edge behind the editable node shapes.
            tree=s.shapes._spTree
            tree.remove(connector._element)
            tree.insert(2,connector._element)
        if e["label"]:
            x,y=e["label_at"]
            width=max(100,font_width(e["label"],20)+24)
            label=text_box(s,x-width/2,y-18,width,36,e["label"],20,color=e["ink"],white=True)
            label.name=f"edge_label_{i}"
    text_box(s,80,25,3240,60,TITLE,42,True)
    text_box(s,80,92,3240,38,"三頁整合：語音辨識雙路徑 × LLM／工具／RAG × CAN 車況與自動告警",24,color=MUTED)
    for center,title,ink,width in [(565,"語音輸入與辨識",INK,1000),(1840,"Qwen 路由、工具與維修問答",INK,1260),(3025,"CAN 車況與自動告警",TEAL,650)]:
        text_box(s,center-width/2,285,width,43,title,27,True,ink)
        divider=s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,unit(center-width/2),unit(332),unit(center+width/2),unit(332))
        divider.line.color.rgb=rgb("DEE3E8")
        divider.line.width=Pt(.7)
    for i,note in enumerate(NOTES):
        text_box(s,100,1735+i*38,3200,34,note,22,color=MUTED)
    s.notes_slide.notes_text_frame.text=(
        "此單張流程圖整合原 PPTX 三頁：語音主流程、CAN 車況／自動告警、完整 Whisper／WTL 對照。\n"
        "灰色虛線代表舊版 HMI 與基準對照中的完整 Whisper 路徑；現行 start_vehicle_hmi_can.sh 固定使用 WTL，未新增程式切換。\n"
        "共同的 Whisper Encoder 是架構層次的整理；對照測試仍分別執行完整 Whisper 與 Encoder／Projector／Qwen。\n"
        "CAN 與語音共用文件檢索、回答資源和輸出元件，但各自保留原有的檢索政策與告警來源資訊。\n"
        "來源：demov4.2_orin.py、speech_qwen_decoder.py、vehicle_fault_rag_api.py、both_whisper_LLM.py、tools/benchmark_production_speech_frontend.py。"
    )
    r.save(path)


def verify(path):
    r=Presentation(path)
    assert len(r.slides)==1
    slide=r.slides[0]
    names={sh.name for sh in slide.shapes}
    assert all(n["id"] in names for n in NODES)
    text="\n".join(sh.text for sh in slide.shapes if sh.has_text_frame)
    assert all(x in text for x in ("Whisper Decoder","WTL Projector","RAG 維修手冊檢索","接收／解析 CAN 訊框","語音播報（TTS）"))
    assert not any(sh.shape_type==13 for sh in slide.shapes)
    for sh in slide.shapes:
        assert sh.left>=0 and sh.top>=0,(sh.name,"negative origin")
        assert sh.left+sh.width<=r.slide_width,(sh.name,"outside width")
        assert sh.top+sh.height<=r.slide_height,(sh.name,"outside height")
    with ZipFile(path) as z:
        assert z.testzip() is None
        page=z.read("ppt/slides/slide1.xml")
        assert page.count(b"<a:stCxn ")==len(EDGES)
        assert page.count(b"<a:endCxn ")==len(EDGES)
    print(json.dumps(dict(slides=1,nodes=len(NODES),logical_connections=len(EDGES),editable_shapes=len(slide.shapes)),ensure_ascii=False))


def main():
    source=OUT/"vehicle_hmi_wtl_flowchart_editable.pptx"
    backup=OUT/"vehicle_hmi_wtl_flowchart_editable_before_merge.pptx"
    merged=OUT/"vehicle_hmi_wtl_flowchart_merged.pptx"
    write_pptx(merged)
    verify(merged)
    if not backup.exists():
        shutil.copy2(source,backup)
    shutil.copy2(merged,source)
    (OUT/"merged_flowchart_layout.json").write_text(json.dumps(dict(width=WIDTH,height=HEIGHT,nodes=NODES,edges=EDGES),ensure_ascii=False,indent=2),encoding="utf-8")
    print("Updated:",source)
    print("Merged copy:",merged)
    print("Original backup:",backup)


if __name__=="__main__":
    main()
