"""Create editable draw.io diagrams and matching SVG/PNG previews from source."""

from __future__ import annotations

import base64
import html
import json
import math
from pathlib import Path
from urllib.parse import quote, unquote
import xml.etree.ElementTree as ET
import zlib

from PIL import Image, ImageDraw, ImageFont, PngImagePlugin


OUT = Path(__file__).resolve().parent
WIDTH, HEIGHT = 1460, 1100
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
INK = "#30343B"
MUTED = "#606975"
BLUE = "#215A91"


def node(key, x, y, w, h, title, *lines, shape="rect", accent=False):
    return dict(id=key, x=x, y=y, w=w, h=h, title=title, lines=lines,
                shape=shape, accent=accent)


def edge(source, target, points, label="", label_at=None):
    return dict(source=source, target=target, points=points,
                label=label, label_at=label_at)


VOICE = dict(
    id="voice", name="01 語音指令主流程",
    title="Whisper–WTL–LLM 車載語音系統流程圖",
    subtitle="語音指令主流程｜依 start_vehicle_hmi_can.sh → demov4.2_orin.py 的實際呼叫繪製",
    nodes=[
        node("start", 140, 135, 170, 52, "開始／待命", shape="round"),
        node("wake", 95, 240, 260, 80, "喚醒詞偵測", "OpenWakeWord"),
        node("manual", 475, 240, 235, 80, "HMI 語音按鍵", "手動觸發收音"),
        node("record", 95, 375, 260, 70, "使用者語音輸入", "指令錄音 · 16 kHz", shape="input"),
        node("whisper", 95, 495, 260, 80, "Whisper Encoder", "Medium · 語音特徵 1024 維"),
        node("wtl", 95, 625, 260, 80, "WTL 語音特徵轉接", "已訓練 Projector · 1024 → 2048", accent=True),
        node("decode", 95, 755, 260, 80, "Qwen 語音解碼成文字", "Qwen3.5-2B · llama.cpp"),
        node("clean", 95, 885, 260, 70, "轉錄文字清理", "移除重複文字與異常標點"),
        node("router", 565, 885, 260, 70, "LLM Router（Qwen）", "意圖判斷／工具選擇"),
        node("intent", 585, 675, 220, 130, "處理類型", shape="diamond"),
        node("parse", 565, 500, 260, 80, "工具呼叫解析與驗證", "Skill Router · 參數／規則"),
        node("execute", 565, 365, 260, 80, "後端工具執行", "CAN 車控／導航／音樂等"),
        node("rag", 1050, 690, 280, 100, "RAG 維修手冊檢索", "故障名稱比對／E5 向量檢索", "FAISS 索引＋重排序"),
        node("repair", 1050, 500, 280, 100, "維修回覆", "命中故障名：直接使用手冊原文", "症狀問題：Qwen 依據檢索回答"),
        node("chat", 1050, 885, 280, 70, "Qwen 一般對話", "生成對話回覆"),
        node("reply", 1050, 365, 280, 80, "回覆整合／HMI 顯示", "回答文字或工具執行結果"),
        node("tts", 1050, 235, 280, 80, "TTS 語音輸出", "PrimeTTS（中）／Piper（英）"),
    ],
    edges=[
        edge("start", "wake", [(225, 187), (225, 240)]),
        edge("start", "manual", [(225, 187), (225, 210), (592.5, 210), (592.5, 240)]),
        edge("wake", "record", [(225, 320), (225, 375)]),
        edge("manual", "record", [(592.5, 320), (592.5, 345), (405, 345), (405, 410), (355, 410)]),
        edge("record", "whisper", [(225, 445), (225, 495)]),
        edge("whisper", "wtl", [(225, 575), (225, 625)], "語音特徵", (282, 601)),
        edge("wtl", "decode", [(225, 705), (225, 755)], "語音 embeddings", (311, 731)),
        edge("decode", "clean", [(225, 835), (225, 885)], "轉錄文字", (282, 861)),
        edge("clean", "router", [(355, 920), (565, 920)]),
        edge("router", "intent", [(695, 885), (695, 805)]),
        edge("intent", "parse", [(695, 675), (695, 580)], "車控／工具", (755, 630)),
        edge("parse", "execute", [(695, 500), (695, 445)]),
        edge("execute", "reply", [(825, 405), (1050, 405)], "執行結果", (937, 390)),
        edge("intent", "rag", [(805, 740), (1050, 740)], "維修問題", (927, 724)),
        edge("rag", "repair", [(1190, 690), (1190, 600)]),
        edge("repair", "reply", [(1190, 500), (1190, 445)]),
        edge("intent", "chat", [(750, 772.5), (920, 772.5), (920, 920), (1050, 920)], "一般對話", (972, 904)),
        edge("chat", "reply", [(1330, 920), (1390, 920), (1390, 405), (1330, 405)]),
        edge("reply", "tts", [(1190, 365), (1190, 315)]),
        edge("tts", "start", [(1190, 235), (1190, 161), (310, 161)], "回到待命", (895, 146)),
    ],
    notes=[
        "WTL 載入 WTL_model/projector_best.safetensors；語音主路徑由 Qwen 產生轉錄文字。",
        "語音解碼、意圖分類與回答共用同一個常駐 Qwen，依序執行；E5 用於維修文件檢索。",
        "CAN 自動告警見第 2 頁；完整 Whisper 與 WTL 的兩路對照見第 3 頁。",
    ],
)


CAN = dict(
    id="can", name="02 CAN 車況與自動告警",
    title="CAN 車況監控與自動告警流程圖",
    subtitle="與語音主流程並行執行｜CAN 接收 → 異常偵測 → 維修建議／即時警告 → HMI 與 TTS",
    nodes=[
        node("can_start", 165, 145, 240, 58, "啟動 CAN 接收", shape="round"),
        node("can_rx", 155, 265, 260, 80, "接收／解析 CAN 訊框", "SocketCAN · 預設 can0"),
        node("can_hmi", 600, 265, 260, 80, "更新 HMI 車況", "電池／車速／車門等"),
        node("monitor", 155, 415, 260, 80, "車況異常監控", "門檻／持續時間／遲滯"),
        node("abnormal", 175, 560, 220, 120, "觸發異常？", shape="diamond"),
        node("need_rag", 600, 560, 220, 120, "需要查手冊？", shape="diamond"),
        node("can_rag", 1080, 555, 280, 100, "維修手冊 RAG 檢索", "章節比對／E5 檢索", "有原文則直接使用"),
        node("can_answer", 1080, 745, 280, 100, "產生／驗證維修建議", "必要時使用 Qwen 回答", "來源驗證失敗則回退原文"),
        node("fixed", 580, 745, 260, 100, "即時安全警告", "固定安全訊息", "例如：超速／行駛中車門開啟"),
        node("warning", 155, 755, 260, 80, "組合警告訊息", "異常名稱＋數值＋處理建議"),
        node("can_output", 155, 895, 260, 80, "HMI 警示＋TTS 播報", "持續監控車況"),
    ],
    edges=[
        edge("can_start", "can_rx", [(285, 203), (285, 265)]),
        edge("can_rx", "can_hmi", [(415, 305), (600, 305)]),
        edge("can_rx", "monitor", [(285, 345), (285, 415)]),
        edge("monitor", "abnormal", [(285, 495), (285, 560)]),
        edge("abnormal", "can_rx", [(175, 620), (85, 620), (85, 305), (155, 305)], "否", (111, 610)),
        edge("abnormal", "need_rag", [(395, 620), (600, 620)], "是", (498, 602)),
        edge("need_rag", "can_rag", [(820, 620), (950, 620), (950, 605), (1080, 605)], "是：電池溫度／低電量", (951, 581)),
        edge("need_rag", "fixed", [(710, 680), (710, 745)], "否", (739, 713)),
        edge("can_rag", "can_answer", [(1220, 655), (1220, 745)]),
        edge("fixed", "warning", [(580, 795), (415, 795)]),
        edge("can_answer", "warning", [(1220, 845), (1220, 870), (470, 870), (470, 820), (415, 820)]),
        edge("warning", "can_output", [(285, 835), (285, 895)]),
        edge("can_output", "can_rx", [(285, 975), (285, 995), (50, 995), (50, 305), (155, 305)]),
    ],
    notes=[
        "CAN 接收持續執行；告警由獨立工作執行緒處理，等待 Qwen 的 CAN 告警具有較高優先序。",
        "若 RAG 或回答發生錯誤，使用程式內建的安全預設訊息；相同異常解除後才允許再次觸發。",
        "資料依據：demov4.2_orin.py 的 VehicleFaultMonitor、monitor_vehicle_can 與 vehicle_fault_worker。",
    ],
)


COMPARE = dict(
    id="compare", name="03 完整 Whisper 與 WTL 對照",
    title="兩條語音辨識路徑：完整 Whisper 與 WTL",
    subtitle="依 both_whisper_LLM.py 的兩路比較繪製；目前 HMI 主程式採用右側 WTL 路徑",
    nodes=[
        node("audio", 590, 135, 280, 65, "同一段語音／音檔", shape="input"),
        node("full_route", 170, 260, 360, 75, "完整 Whisper 路徑", "基準對照測試／舊版 HMI", shape="round"),
        node("wtl_route", 930, 260, 360, 75, "WTL 路徑", "目前 HMI 採用", shape="round"),
        node("full_encoder", 190, 390, 320, 80, "Whisper Encoder", "抽取語音特徵"),
        node("wtl_encoder", 950, 390, 320, 80, "Whisper Encoder", "抽取語音特徵"),
        node("full_decoder", 190, 535, 320, 80, "Whisper Decoder", "由 Whisper 解碼產生文字"),
        node("wtl_projector", 950, 535, 320, 80, "WTL Projector", "語音特徵轉接 · 1024 → 2048", accent=True),
        node("full_transcript", 190, 680, 320, 80, "Whisper 轉錄文字", "此路徑不使用 WTL"),
        node("wtl_transcript", 950, 680, 320, 80, "Qwen 語音解碼成文字", "此路徑以 LLM 產生轉錄文字"),
        node("shared_answer", 540, 855, 380, 85, "對照測試：Qwen 文字回答", "兩路共用相同 Qwen 與生成設定"),
    ],
    edges=[
        edge("audio", "full_route", [(730, 200), (730, 230), (350, 230), (350, 260)]),
        edge("audio", "wtl_route", [(730, 200), (730, 230), (1110, 230), (1110, 260)]),
        edge("full_route", "full_encoder", [(350, 335), (350, 390)]),
        edge("wtl_route", "wtl_encoder", [(1110, 335), (1110, 390)]),
        edge("full_encoder", "full_decoder", [(350, 470), (350, 535)]),
        edge("wtl_encoder", "wtl_projector", [(1110, 470), (1110, 535)]),
        edge("full_decoder", "full_transcript", [(350, 615), (350, 680)]),
        edge("wtl_projector", "wtl_transcript", [(1110, 615), (1110, 680)]),
        edge("full_transcript", "shared_answer", [(350, 760), (350, 897.5), (540, 897.5)]),
        edge("wtl_transcript", "shared_answer", [(1110, 760), (1110, 897.5), (920, 897.5)]),
    ],
    notes=[
        "完整 Whisper：original_whisper_asr()；WTL：run_new_pipeline()，皆位於 both_whisper_LLM.py。",
        "tools/benchmark_production_speech_frontend.py 也保留兩路對照；舊版 HMI 使用 transcribe_fast()。",
        "目前啟動腳本只走 WTL；HMI 的後續路由見第 1 頁，主程式尚無雙路自動切換或 Whisper 備援設定。",
    ],
)

PAGES = (VOICE, CAN, COMPARE)
PREVIEW_STEMS = {"voice": "01_voice_wtl", "can": "02_can_alerts", "compare": "03_whisper_wtl_comparison"}


def label_html(n):
    result = f'<b>{html.escape(n["title"])}</b>'
    for line in n["lines"]:
        result += f'<br><span style="font-size:16px">{html.escape(line)}</span>'
    return result


def graph(page):
    model = ET.Element("mxGraphModel", dx="1460", dy="1100", grid="1", gridSize="10",
                       guides="1", tooltips="1", connect="1", arrows="1", fold="1",
                       page="1", pageScale="1", pageWidth=str(WIDTH), pageHeight=str(HEIGHT),
                       math="0", shadow="0", background="#FFFFFF")
    root = ET.SubElement(model, "root")
    ET.SubElement(root, "mxCell", id="0")
    ET.SubElement(root, "mxCell", id="1", parent="0")

    def text_cell(key, value, x, y, w, h, size=16, color=INK, bold=False):
        style = (f"text;html=1;strokeColor=none;fillColor=none;align=center;verticalAlign=middle;"
                 f"whiteSpace=wrap;rounded=0;fontFamily=Noto Sans CJK TC;fontSize={size};"
                 f"fontColor={color};fontStyle={1 if bold else 0};")
        cell = ET.SubElement(root, "mxCell", id=key, value=value, style=style, vertex="1", parent="1")
        ET.SubElement(cell, "mxGeometry", x=str(x), y=str(y), width=str(w), height=str(h), **{"as": "geometry"})

    text_cell("title", page["title"], 50, 20, 1360, 42, 29, bold=True)
    text_cell("subtitle", page["subtitle"], 50, 69, 1360, 25, 16, MUTED)
    nodes = {n["id"]: n for n in page["nodes"]}
    for n in page["nodes"]:
        shape = {"rect": "rounded=0;", "round": "rounded=1;arcSize=38;",
                 "diamond": "rhombus;", "input": "shape=parallelogram;perimeter=parallelogramPerimeter;"}[n["shape"]]
        style = (shape + "whiteSpace=wrap;html=1;align=center;verticalAlign=middle;"
                 "fontFamily=Noto Sans CJK TC;fontSize=20;spacing=8;"
                 f"strokeColor={BLUE if n['accent'] else INK};strokeWidth=1.6;"
                 f"fillColor={'#EAF3FC' if n['accent'] else '#FFFFFF'};fontColor={INK};")
        c = ET.SubElement(root, "mxCell", id=n["id"], value=label_html(n), style=style, vertex="1", parent="1")
        ET.SubElement(c, "mxGeometry", x=str(n["x"]), y=str(n["y"]), width=str(n["w"]), height=str(n["h"]), **{"as": "geometry"})
    for i, e in enumerate(page["edges"]):
        a, b = nodes[e["source"]], nodes[e["target"]]
        first, last = e["points"][0], e["points"][-1]
        ex, ey = (first[0]-a["x"])/a["w"], (first[1]-a["y"])/a["h"]
        ix, iy = (last[0]-b["x"])/b["w"], (last[1]-b["y"])/b["h"]
        style = ("edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=1;"
                 f"strokeColor={INK};strokeWidth=1.6;endArrow=block;endFill=1;"
                 f"exitX={ex};exitY={ey};exitDx=0;exitDy=0;exitPerimeter=0;"
                 f"entryX={ix};entryY={iy};entryDx=0;entryDy=0;entryPerimeter=0;")
        c = ET.SubElement(root, "mxCell", id=f"edge_{i}", style=style, edge="1", parent="1", source=e["source"], target=e["target"])
        g = ET.SubElement(c, "mxGeometry", relative="1", **{"as": "geometry"})
        if len(e["points"]) > 2:
            arr = ET.SubElement(g, "Array", **{"as": "points"})
            for x, y in e["points"][1:-1]:
                ET.SubElement(arr, "mxPoint", x=str(x), y=str(y))
        if e["label"]:
            x, y = e["label_at"]
            text_cell(f"edge_label_{i}", e["label"], x-130, y-12, 260, 24, 15)
    for i, note in enumerate(page["notes"]):
        text_cell(f"note_{i}", note, 50, 1013+i*25, 1360, 25, 14, MUTED)
    return model


def svg(page, embedded_xml):
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}" content="{html.escape(embedded_xml, quote=True)}">',
             '<defs><marker id="arrow" markerWidth="9" markerHeight="9" refX="8" refY="4" orient="auto" markerUnits="userSpaceOnUse"><path d="M0,0 L8,4 L0,8 Z" fill="#30343B"/></marker></defs>',
             '<rect width="100%" height="100%" fill="white"/>']

    def text(x, y, content, size=20, bold=False, color=INK):
        parts.append(f'<text x="{x}" y="{y}" text-anchor="middle" dominant-baseline="central" font-family="Noto Sans CJK TC, Noto Sans CJK JP, sans-serif" font-size="{size}" font-weight="{700 if bold else 400}" fill="{color}">{html.escape(content)}</text>')

    text(730, 42, page["title"], 29, True)
    text(730, 82, page["subtitle"], 16, color=MUTED)
    parts.append('<path d="M50,107 H1410 M50,1007 H1410" stroke="#DEE3E8" fill="none"/>')
    for e in page["edges"]:
        path = "M" + " L".join(f"{x},{y}" for x,y in e["points"])
        parts.append(f'<path d="{path}" fill="none" stroke="{INK}" stroke-width="1.6" marker-end="url(#arrow)"/>')
    for n in page["nodes"]:
        x,y,w,h = (n[k] for k in ("x","y","w","h"))
        color = BLUE if n["accent"] else INK
        common = f'fill="{"#EAF3FC" if n["accent"] else "white"}" stroke="{color}" stroke-width="1.6"'
        if n["shape"] == "diamond":
            parts.append(f'<polygon points="{x+w/2},{y} {x+w},{y+h/2} {x+w/2},{y+h} {x},{y+h/2}" {common}/>')
        elif n["shape"] == "input":
            parts.append(f'<polygon points="{x+20},{y} {x+w},{y} {x+w-20},{y+h} {x},{y+h}" {common}/>')
        else:
            parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{19 if n["shape"] == "round" else 0}" {common}/>')
        lines = [n["title"], *n["lines"]]
        line_height = 27
        for i, line in enumerate(lines):
            text(x+w/2, y+h/2+(i-(len(lines)-1)/2)*line_height, line, 20 if i==0 else 16, i==0)
    for e in page["edges"]:
        if e["label"]:
            x,y = e["label_at"]
            width = len(e["label"])*14+12
            parts.append(f'<rect x="{x-width/2}" y="{y-12}" width="{width}" height="24" fill="white"/>')
            text(x,y,e["label"],15)
    for i, note in enumerate(page["notes"]):
        text(730, 1025+i*25, note, 14, color=MUTED)
    parts.append("</svg>")
    return "".join(parts)


def png(page, embedded_xml, target):
    # Draw from the same geometry; do not flatten an input image.
    scale = 2
    im = Image.new("RGB", (WIDTH*scale, HEIGHT*scale), "white")
    d = ImageDraw.Draw(im)
    fonts = {}

    def text(x,y,value,size=20,bold=False,color=INK):
        key = size,bold
        if key not in fonts:
            fonts[key] = ImageFont.truetype(BOLD if bold else FONT, size*scale)
        d.text((x*scale,y*scale),value,font=fonts[key],fill=color,anchor="mm")

    def line(points,fill=INK,width=2):
        d.line([(int(x*scale),int(y*scale)) for x,y in points],fill=fill,width=round(width*scale))

    text(730,42,page["title"],29,True)
    text(730,82,page["subtitle"],16,color=MUTED)
    line([(50,107),(1410,107)],"#DEE3E8",1)
    line([(50,1007),(1410,1007)],"#DEE3E8",1)
    for e in page["edges"]:
        line(e["points"],width=1.6)
        x,y = e["points"][-1]
        px,py = e["points"][-2]
        angle = math.atan2(y-py,x-px)
        pts = [(x,y),(x-10*math.cos(angle)+4*math.sin(angle),y-10*math.sin(angle)-4*math.cos(angle)),
               (x-10*math.cos(angle)-4*math.sin(angle),y-10*math.sin(angle)+4*math.cos(angle))]
        d.polygon([(int(a*scale),int(b*scale)) for a,b in pts],fill=INK)
    for n in page["nodes"]:
        x,y,w,h = (n[k] for k in ("x","y","w","h"))
        fill,stroke = ("#EAF3FC",BLUE) if n["accent"] else ("white",INK)
        if n["shape"] in ("diamond","input"):
            pts = ([(x+w/2,y),(x+w,y+h/2),(x+w/2,y+h),(x,y+h/2)] if n["shape"]=="diamond"
                   else [(x+20,y),(x+w,y),(x+w-20,y+h),(x,y+h)])
            scaled = [(int(a*scale),int(b*scale)) for a,b in pts]
            d.polygon(scaled,fill=fill)
            d.line([*scaled,scaled[0]],fill=stroke,width=3)
        else:
            box=(int(x*scale),int(y*scale),int((x+w)*scale),int((y+h)*scale))
            d.rounded_rectangle(box,radius=(19*scale if n["shape"]=="round" else 0),fill=fill,outline=stroke,width=3)
        lines = [n["title"],*n["lines"]]
        for i,t in enumerate(lines):
            text(x+w/2,y+h/2+(i-(len(lines)-1)/2)*27,t,20 if i==0 else 16,i==0)
    for e in page["edges"]:
        if e["label"]:
            x,y = e["label_at"]
            font=ImageFont.truetype(FONT,15*scale)
            width=d.textlength(e["label"],font=font)+12*scale
            d.rectangle((x*scale-width/2,(y-12)*scale,x*scale+width/2,(y+12)*scale),fill="white")
            text(x,y,e["label"],15)
    for i,note in enumerate(page["notes"]):
        text(730,1025+i*25,note,14,color=MUTED)
    meta=PngImagePlugin.PngInfo()
    meta.add_text("mxfile",quote(embedded_xml,safe="~()*!.'-_"))
    im.save(target,pnginfo=meta,optimize=True)


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    mxfile=ET.Element("mxfile",host="app.diagrams.net",agent="Codex",version="24.7.17",type="device")
    for page in PAGES:
        diagram=ET.SubElement(mxfile,"diagram",id=page["id"],name=page["name"])
        diagram.append(graph(page))
    xml=ET.tostring(mxfile,encoding="unicode")
    ET.indent(mxfile,space="  ")
    (OUT/"vehicle_hmi_wtl_flowchart.drawio").write_text(ET.tostring(mxfile,encoding="unicode"),encoding="utf-8")
    encoded=quote(xml,safe="~()*!.'-_").encode("utf-8")
    compressor=zlib.compressobj(9,zlib.DEFLATED,-15)
    compressed=compressor.compress(encoded)+compressor.flush()
    payload=base64.b64encode(compressed).decode("ascii")
    link="https://app.diagrams.net/?lang=zh-tw&mode=device#R"+quote(payload,safe="~()*!.'-_")
    # Verify the precise link payload can reconstruct every editable page.
    assert unquote(zlib.decompress(base64.b64decode(unquote(link.split("#R",1)[1])),-15).decode("utf-8"))==xml
    assert len(ET.fromstring(xml).findall("diagram"))==len(PAGES)
    (OUT/"edit_link.txt").write_text(link+"\n",encoding="utf-8")
    for page in PAGES:
        stem=PREVIEW_STEMS[page["id"]]
        (OUT/f"{stem}.drawio.svg").write_text(svg(page,xml),encoding="utf-8")
        png(page,xml,OUT/f"{stem}.drawio.png")
    preview=f'''<!doctype html>
<html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Whisper–WTL–LLM 車載系統流程圖</title>
<style>body{{margin:0;background:#f4f6f8;color:#20262e;font:16px/1.7 system-ui,"Noto Sans CJK TC",sans-serif}}main{{max-width:1460px;margin:28px auto;padding:0 24px}}h1{{font-size:26px;margin-bottom:8px}}p{{margin:8px 0 18px}}a{{color:#215a91}}.button{{display:inline-block;background:#215a91;color:white;text-decoration:none;padding:12px 22px;border-radius:8px;margin-right:16px}}section{{margin-top:30px}}img{{width:100%;height:auto;border:1px solid #dce2e8;background:white}}h2{{font-size:19px}}small{{color:#596472}}</style>
<main><h1>Whisper–WTL–LLM 車載系統流程圖</h1>
<p>使用 Microsoft Visio 開啟 .vsdx 檔，即可修改方框、文字與連線；共三頁：目前 HMI 主流程、CAN 自動告警、完整 Whisper／WTL 兩路對照。</p>
<p><a class="button" href="vehicle_hmi_wtl_flowchart.vsdx" download>下載 Visio 流程圖（.vsdx）</a>
<a href="vehicle_hmi_wtl_flowchart.pdf" target="_blank" rel="noopener">查看 PDF 預覽</a></p>
<p><a href="vehicle_hmi_wtl_flowchart.drawio" download>其他格式：draw.io 原始檔</a></p>
<section><h2>第 1 頁：語音指令主流程</h2><img src="01_voice_wtl.drawio.svg" alt="Whisper Encoder 經過 WTL Projector，由 Qwen 解碼文字後進行車控、維修或一般對話。"></section>
<section><h2>第 2 頁：CAN 車況與自動告警</h2><img src="02_can_alerts.drawio.svg" alt="CAN 訊框解析、異常監控、維修建議與 HMI／語音告警。"></section>
<section><h2>第 3 頁：完整 Whisper 與 WTL 兩路對照</h2><img src="03_whisper_wtl_comparison.drawio.svg" alt="完整 Whisper Encoder 與 Decoder 產生文字，再交給 Qwen；另一條使用 Whisper Encoder、WTL Projector 及 Qwen 產生文字。"></section>
<p><small>依 start_vehicle_hmi_can.sh、demov4.2_orin.py、speech_qwen_decoder.py、vehicle_fault_rag_api.py 與 skill_router.py 繪製。圖中使用程式預設模型；未啟動車控。</small></p></main></html>'''
    (OUT/"preview_and_edit.html").write_text(preview,encoding="utf-8")
    (OUT/"README.md").write_text("""# 車載系統可編輯流程圖

- `vehicle_hmi_wtl_flowchart.vsdx`：Microsoft Visio 可編輯原始檔，共三頁。方框含可編輯文字，連接線兩端黏附於對應節點。
- `vehicle_hmi_wtl_flowchart.pdf`：從 Visio 檔實際開啟匯出的三頁 PDF 預覽。
- `preview_and_edit.html`：預覽三頁流程圖，下載 Visio 原始檔。
- `vehicle_hmi_wtl_flowchart.drawio`：三頁可編輯原始檔，使用 draw.io「檔案 → 從裝置開啟」。
- `edit_link.txt`：已嵌入完整圖表資料的線上編輯連結；不依賴本機伺服器。
- `01_voice_wtl.drawio.svg` / `.png`：目前語音流程預覽，內含三頁原始圖表資料。
- `02_can_alerts.drawio.svg` / `.png`：CAN 告警流程預覽，內含三頁原始圖表資料。
- `03_whisper_wtl_comparison.drawio.svg` / `.png`：完整 Whisper 與 WTL 兩路對照。
- `build_diagram.py`：從同一組節點、連線座標重新產生圖表。
- `export_visio.py`：從相同節點與連線資料產生原生 .vsdx 檔。

線上編輯連結開啟目前版本。修改後請在 draw.io 另存，或重新匯出分享連結。

圖表依目前程式碼繪製，並非執行結果。語音主流程為 Whisper Encoder → WTL Projector → Qwen 文字解碼 → 意圖分類。E5 僅用於維修文件檢索；命中故障名稱可直接回覆手冊原文。CAN 自動告警獨立並行，車控成功回覆可由固定模板／回覆規則產生，因此未將所有回覆畫成必經回答 LLM。

完整 Whisper 路徑確實存在：`both_whisper_LLM.py:193` 的 `original_whisper_asr()` 呼叫 `whisper.transcribe()` 完成 Encoder＋Decoder，`run_original_pipeline()` 接著以 Qwen 文字模型回答。`tools/benchmark_production_speech_frontend.py:42` 的 `full_whisper_asr()` 亦保留完整 Whisper 對照。舊版 HMI（例如 `demov4.2_orin.py.bak_20260924_speech_qwen_e5:1941`）以 `transcribe_fast()` 辨識指令。目前 HMI 主迴圈固定呼叫 `SpeechQwenDecoder`，並未自動切換至完整 Whisper。`transcribe_confirmation()` 雖然仍保留 Whisper 呼叫，但主流程的二次確認已停用。

來源：`start_vehicle_hmi_can.sh`、`demov4.2_orin.py`、`speech_qwen_decoder.py`、`both_whisper_LLM.py`、`tools/benchmark_production_speech_frontend.py`、`llm_intent_classifier.py`、`skill_router.py`、`vehicle_fault_rag_api.py`；E5／FAISS／重排序實作見 `/home/nvidia/Unlimited-OCR/rag_chat_engine.py`。
""",encoding="utf-8")
    print(json.dumps({"directory":str(OUT),"pages":len(PAGES),"editable_nodes":sum(len(p["nodes"]) for p in PAGES),"edit_url_characters":len(link)},ensure_ascii=False))


if __name__=="__main__":
    main()
