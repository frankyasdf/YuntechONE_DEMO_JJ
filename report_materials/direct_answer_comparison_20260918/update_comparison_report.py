from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from lxml import etree as E
import ast
import json

ROOT=Path('/home/nvidia/YuntechONE_DEMO_JJ/report_materials')
SOURCE=ROOT/'Whisper_Qwen35_開發進度簡報_20260918_實測更新版.pptx'
OUT=ROOT/'Whisper_Qwen35_開發進度簡報_20260918_直接回答速度比較版.pptx'
SUMMARY=json.loads((Path(__file__).parent/'summary.json').read_text())
NS={'p':'http://schemas.openxmlformats.org/presentationml/2006/main','a':'http://schemas.openxmlformats.org/drawingml/2006/main','r':'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}
REL='http://schemas.openxmlformats.org/package/2006/relationships'
CT='http://schemas.openxmlformats.org/package/2006/content-types'
with ZipFile(SOURCE) as z: files={n:z.read(n) for n in z.namelist()}
# Reuse the existing report's XML helpers without running its build steps.
source=ast.parse((Path(__file__).parent/'report_helpers.py').read_text())
helpers=ast.Module(body=[n for n in source.body if isinstance(n,ast.FunctionDef)],type_ignores=[])
exec(compile(helpers,'report_helpers','exec'))

r=blank('直接回答：省略中間轉錄文字')
box(r,.92,1.48,11.48,.67,['Qwen 直接接收映射後的語音 embedding，在同一段序列中生成回答。'],21,fill='DCF3EC',bold=True)
box(r,.92,2.30,11.48,.94,['兩階段：語音 embedding → Qwen 產生轉錄 → 轉錄文字重新輸入 Qwen → 回答',
 '直接回答：文字前綴 + 語音 embedding + 回答前綴 → Qwen 直接生成回答'],18)
box(r,.92,3.35,11.48,.64,['本次輸入：溫度過高怎麼辦（依音檔標註）｜3.584 秒',
 'Whisper 特徵 (180, 1024) → Projector (45, 2048)；沒有中間 Transcript。'],17)
box(r,.92,4.12,11.48,1.62,['Answer（使用者提供之實測輸出節錄）：',
 '您好！您提到「溫度過高怎麼辦」，但您沒有提供具體的溫度數值或相關情境（例如：是車內溫度過高、設備溫度過高，還是其他情況？）。',
 '請告訴我更多細節，例如：'],18,fill='F0F4F8')
box(r,.92,5.87,11.48,.65,['回答能引用語音中的問題並追問情境；此個案支持直接回答流程已可運作。',
 '原輸出為 64 tokens，達生成上限、句尾未完成；不能據此宣稱所有問題皆能正確回答。'],14,color='555555')
write_slide(14,r)

r=blank('直接回答實測：耗時與原始紀錄比較')
rows=[('直接回答處理階段','耗時'),('Whisper Encoder + feature','1345.3 ms'),('Projector 映射','24.2 ms'),('文字 prefix / 語音 prefill / suffix','312.1 / 176.6 / 27.7 ms'),('Answer generation（64 tokens）','2221.8 ms'),('Warm single-pass total','4107.8 ms')]
for j,(label,value) in enumerate(rows):
    yy=1.55+j*.48; fill='00CDA0' if j==0 else ('E7F6EF' if j%2 else 'D0F0E2'); color='FFFFFF' if j==0 else '202B33'
    box(r,.92,yy,6.40,.47,[label],16,color=color,fill=fill,bold=j==0)
    box(r,7.33,yy,5.07,.47,[value],16,color=color,fill=fill,bold=j in [0,5])
box(r,.92,4.60,11.48,.62,['GGUF 載入 1.973 秒｜One-shot 9.401 秒｜Prompt（含語音位置）82 tokens'],17)
box(r,.92,5.22,11.48,.79,['原貼文：兩階段 2.952 秒（2.560 秒音訊、回答 29 tokens）',
 '原貼文：直接回答 4.108 秒（3.584 秒音訊、回答 64 tokens）'],17,fill='F0F4F8')
box(r,.92,6.08,11.48,.48,['兩筆使用不同音檔與回答長度，不能用這組數字判定速度優劣；同音檔重測見下一頁。'],14,color='555555')
write_slide(15,r)

a=SUMMARY['two_stage']; b=SUMMARY['direct']; matched=SUMMARY['matched_64_token_pairs']; reduction=matched['reduction_percent']; speedup=matched['speedup']
r=blank('速度比較：同音檔、同提示詞、同回答上限')
box(r,.92,1.47,11.48,.66,['音檔：0200_remain_battery12_record.wav（溫度過高怎麼辦，3.584 秒）',
 '同模型與 system prompt；greedy；回答上限 64 tokens；各 3 次、交替順序執行。'],16)
values=[('Warm 耗時（括號為回答 tokens）','先轉錄再回答','直接回答'),
 ('第 1 次','5.120 秒（64）','4.337 秒（64）'),
 ('第 2 次','4.801 秒（64）','4.494 秒（64）'),
 ('第 3 次','4.828 秒（64）','2.594 秒（15）'),
 ('三次平均（輸出長度不同）',f"{a['mean_ms']/1000:.3f} 秒",f"{b['mean_ms']/1000:.3f} 秒"),
 ('前兩組平均（皆為 64 tokens）',f"{matched['two_stage_mean_ms']/1000:.3f} 秒",f"{matched['direct_mean_ms']/1000:.3f} 秒")]
for j,row in enumerate(values):
    yy=2.30+j*.48; fill='00CDA0' if j==0 else ('E7F6EF' if j%2 else 'D0F0E2'); color='FFFFFF' if j==0 else '202B33'
    for x,w,value in zip([.92,6.03,9.22],[5.10,3.18,3.18],row):
        box(r,x,yy,w,.47,[value],16,color=color,fill=fill,bold=j in [0,3])
verdict=f"前兩組直接回答省下 {(matched['two_stage_mean_ms']-matched['direct_mean_ms'])/1000:.3f} 秒（{reduction:.1f}%），約 {speedup:.2f} 倍速度。"
box(r,.92,5.35,11.48,.57,[verdict],19,fill='DCF3EC',bold=True)
box(r,.92,5.96,11.48,.76,['第 3 次直接回答僅產生一般招呼、未回應問題；其短輸出不能視為有效加速。',
 '前兩組為事後同長度比較；單音檔、回覆內容與模板不同，仍需擴大驗證。',
 'Warm 排除載入等開銷，是階段加總；每次重啟，非模型常駐暖機平均。'],12,color='555555')
write_slide(16,r)

r=slide(5)
replace_paragraphs(r,98,[
 '本週進度1：完成 Projector 映射模型訓練',
 '產出 projector_best.safetensors（631萬參數），串接 Qwen3.5-2B GGUF',
 'Qwen 已能依映射後的 Whisper Encoder 特徵產生轉錄，也可直接回答',
 '本週進度2：完成兩種推論流程與速度比較',
 '新增「溫度過高怎麼辦」直接回答實測，不產生中間轉錄文字',
 f'同音檔各測 3 次；前兩組同為 64 tokens，直接回答耗時減少 {reduction:.1f}%',
])
write_slide(5,r)
r=slide(8)
replace_paragraphs(r,128,[
 'Projector 映射模型已完成訓練。Qwen 可利用映射後的 Whisper Encoder 特徵產生转錄文字，亦已實現省略中間轉錄的直接回答流程。'.replace('转','轉'),
 f'同音檔各測 3 次。前兩组回答皆為 64 tokens：兩階段平均 {matched["two_stage_mean_ms"]/1000:.3f} 秒，直接回答 {matched["direct_mean_ms"]/1000:.3f} 秒，階段合計減少 {reduction:.1f}%。'.replace('组','組'),
 '直接回答前兩次能引用溫度問題並追問，第三次僅輸出一般招呼（15 tokens）。已具備直接回答能力，但仍有重測不一致；需擴大驗證回答品質與穩定性，再評估系統整合。',
],size=2200)
write_slide(8,r)
r=slide(10)
replace(r,'Projector 映射模型訓練與語音轉文字實測','Projector 訓練、轉錄／直接回答與速度比較')
write_slide(10,r)

pres=read('ppt/presentation.xml'); rels=read('ppt/_rels/presentation.xml.rels'); ct=read('[Content_Types].xml')
lst=pres.find('p:sldIdLst',NS)
pos=next(i for i,s in enumerate(lst) if s.get(q('r:id'))=='rId31')+1
for k,num in enumerate([14,15,16]):
    rid=f'rId{32+k}'
    E.SubElement(rels,'{'+REL+'}Relationship',Id=rid,Type=NS['r']+'/slide',Target=f'slides/slide{num}.xml')
    node=E.Element(q('p:sldId'),id=str(302+k)); node.set(q('r:id'),rid); lst.insert(pos+k,node)
    E.SubElement(ct,'{'+CT+'}Override',PartName=f'/ppt/slides/slide{num}.xml',ContentType='application/vnd.openxmlformats-officedocument.presentationml.slide+xml')
    sr=E.Element('{'+REL+'}Relationships',nsmap={None:REL})
    E.SubElement(sr,'{'+REL+'}Relationship',Id='rId1',Type=NS['r']+'/slideLayout',Target='../slideLayouts/slideLayout1.xml')
    save(f'ppt/slides/_rels/slide{num}.xml.rels',sr)
targets={v.get('Id'):v.get('Target') for v in rels}
for i,s in enumerate(lst,1):
    name='ppt/'+targets[s.get(q('r:id'))]; r=read(name)
    for sp in r.xpath('.//p:sp[p:nvSpPr/p:nvPr/p:ph[@type="sldNum"]]',namespaces=NS):
        ts=sp.findall('.//a:t',NS); ts[0].text=f'{i}/{len(lst)}'
        for t in ts[1:]: t.text=''
    save(name,r)
save('ppt/presentation.xml',pres); save('ppt/_rels/presentation.xml.rels',rels); save('[Content_Types].xml',ct)
app=read('docProps/app.xml')
for e in app:
    if E.QName(e).localname=='Slides': e.text=str(len(lst))
save('docProps/app.xml',app)
with ZipFile(OUT,'w',ZIP_DEFLATED) as z:
    for n,data in files.items(): z.writestr(n,data)
print(OUT)
print(verdict)
