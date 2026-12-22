from pathlib import Path
from io import BytesIO
import json, statistics, csv
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.xmlchemy import OxmlElement
ROOT=Path('/home/nvidia/YuntechONE_DEMO_JJ')
OUT=ROOT/'reports/20261002_progress'
tpl=Presentation('/home/nvidia/Downloads/Whisper_Qwen35_開發進度簡報_20260923.pptx')
assets={i:[(x.image.blob,x.left,x.top,x.width,x.height) for x in tpl.slides[i].shapes if x.shape_type==13] for i in [0,1]}
# Retain original theme, masters and layouts, and reuse the exact background and logo assets.
for sid in list(tpl.slides._sldIdLst):
 tpl.part.drop_rel(sid.rId);tpl.slides._sldIdLst.remove(sid)
p=tpl
S=json.loads((OUT/'best15_summary.json').read_text()); M=S['means']; keys=list(M)
BLACK='111111'; MAG='C00063'; GREEN='008B00'; BLUE='28659B'; GRAY='666666'
def text(s,t,x,y,w,h,size=20,color=BLACK,bold=False,align=None):
 sh=s.shapes.add_textbox(Inches(x),Inches(y),Inches(w),Inches(h));tf=sh.text_frame;tf.word_wrap=True
 tf.margin_left=tf.margin_right=Inches(.03);tf.margin_top=tf.margin_bottom=0
 for i,line in enumerate(t.split('\n')):
  q=tf.paragraphs[0] if i==0 else tf.add_paragraph();q.text=line;q.font.name='Noto Serif CJK TC';q.font.size=Pt(size);q.font.bold=bold;q.font.color.rgb=RGBColor.from_string(color);q.space_after=Pt(5)
  if align is not None:q.alignment=align
  for r in q.runs:
   ea=OxmlElement('a:ea');ea.set('typeface','Noto Serif CJK TC');r._r.get_or_add_rPr().append(ea)
 return sh
def rect(s,x,y,w,h,fill='EEF3F8',line=None):
 sh=s.shapes.add_shape(MSO_SHAPE.RECTANGLE,Inches(x),Inches(y),Inches(w),Inches(h));sh.fill.solid();sh.fill.fore_color.rgb=RGBColor.from_string(fill)
 if line:sh.line.color.rgb=RGBColor.from_string(line)
 else:sh.line.fill.background()
 return sh
def slide(title,source='',cover=False):
 s=p.slides.add_slide(p.slide_layouts[0])
 for b,x,y,w,h in assets[0 if cover else 1]:s.shapes.add_picture(BytesIO(b),x,y,w,h)
 if title:text(s,title,.78,.48,11.2,.65,28)
 if source:text(s,source,.92,6.53,11.2,.27,10,GRAY)
 return s
def bullets(s,items,y=1.65):
 for title,detail in items:
  text(s,'❖',.88,y,.35,.4,23,MAG);text(s,title,1.32,y,10.95,.48,22)
  text(s,'➢',1.27,y+.61,.3,.32,18,GREEN);text(s,detail,1.63,y+.6,10.65,.84,17)
  y+=1.47
def callout(s,t,y=5.72):
 rect(s,.98,y,11.35,.57,'F1F5FA');text(s,t,1.13,y+.1,11.02,.41,16,BLUE)
def table(s,headers,rows,widths,y=1.65,rowh=.55,size=16):
 x0=.93
 for ri,row in enumerate([headers]+rows):
  x=x0
  for j,val in enumerate(row):
   rect(s,x,y+ri*rowh,widths[j],rowh, 'DEE8F2' if ri==0 else ('F4F6F8' if ri%2 else 'FFFFFF'),'BBC5CF')
   text(s,str(val),x+.07,y+ri*rowh+.09,widths[j]-.14,rowh-.12,size,BLACK,ri==0)
   x+=widths[j]
def notes(s,t):s.notes_slide.notes_text_frame.text=t
s=slide('',cover=True)
text(s,'Whisper Encoder 與 Qwen3.5',1.35,1.35,10.6,.65,34,align=PP_ALIGN.CENTER)
text(s,'語音延遲／OCR 文件問答測試',1.2,2.1,11,.7,31,align=PP_ALIGN.CENTER)
text(s,'語音：2026.10.01　｜　Ragas：2026.09.24 最佳 15 題',1.4,3.1,10.6,.5,19,BLUE,align=PP_ALIGN.CENTER)
text(s,'Advisor: Ching-Lung Su, Ph.D.\n指導學長：王偉霖、謝佳穎\nPresent by: 邱浚杰、雲笙峻\nDate: 2026.10.02',3.85,5.05,6,1.5,18,align=PP_ALIGN.CENTER)
s=slide('本次進度與重點')
bullets(s,[('完成語音前端配對測速','19 個 WAV、95 組有效配對；比較完整 Whisper 與 Projector＋Qwen 轉錄。'),('整理 OCR 文件問答的 Ragas 正式評估','使用 9B 回答模型與 4B 評審；依三項指標等權平均選取最佳 15 題。'),('呈現速度與回答品質兩個面向','語音平均延遲降低 41.3%；文件問答最佳 15 題三指標另行統計。')])
s=slide('語音測試：比較路徑與計時範圍','來源：speech_projector_latency_20261001_battery_folder／REPORT.md、summary.json')
for y,label,flow in [(1.8,'完整 Whisper','WAV → Whisper Medium Encoder → Whisper Decoder → 轉錄文字'),(3.0,'Projector＋Qwen','WAV → Whisper Encoder → WTL Projector → Qwen3.5-2B → 轉錄文字')]:
 text(s,label,1,y,11,.4,22,MAG);rect(s,1,y+.5,11.3,.66);text(s,flow,1.15,y+.67,11,.4,17)
text(s,'• 每個音檔執行 6 組，排除第 1 組暖機；兩路交替順序。\n• 從既有 WAV 開始處理至完整轉錄文字產生；不含模型載入。\n• 不含錄音、意圖分類、Router、CAN、HMI 與 TTS。',1.05,4.5,11.25,1.3,18)
notes(s,'Whisper beam_size=1, best_of=1, language=None，自動語言偵測，VAD 開啟。Projector 路徑最多生成64 tokens。兩路均產生文字。')
s=slide('語音測試結果：平均延遲降低 41.3%','來源：2026.10.01 語音配對測速；19 音檔 × 5 組＝95 組有效配對')
for y,label,val,col in [(2,'完整 Whisper',2161.8,GRAY),(3.1,'Projector＋Qwen',1269.2,BLUE)]:
 text(s,label,1,y,3,.45,22);rect(s,4,y+.05,val/2400*6.3,.5,col);text(s,f'{val:,.1f} ms',4+val/2400*6.3+.15,y,2,.5,21,col)
for x,big,small in [(1.25,'892.6 ms','平均節省'),(5.05,'41.3%','平均延遲降低'),(8.9,'1.70×','速度倍率')]:
 text(s,big,x,4.45,3.15,.65,31,MAG,align=PP_ALIGN.CENTER);text(s,small,x,5.17,3.15,.4,18,align=PP_ALIGN.CENTER)
callout(s,'19 個音檔的平均延遲均下降；各音檔降低率介於 36.2%～45.5%。')
s=slide('語音轉錄觀察與後續驗證','來源：REPORT.md 轉錄結果；以下為兩路輸出示例，非人工標準答案')
table(s,['音檔簡稱','Whisper 輸出','Projector＋Qwen 輸出'],[
 ['battery3','打開車窗','打開車窗（5/5）'],['battery12','溫度過高怎麼辦','溫度過高怎麼辦？（5/5）'],['battery13','剎車失靈怎麼辦','沙車失靈怎麼辦？（3/5）'],['battery18','Close the windows','跨了Windows（3/5）']], [2,4.1,5.3],rowh=.67,size=18)
text(s,'❖ 中文關鍵詞與英文語句仍可出現差異，同一音檔也可能有不同輸出。\n❖ 本輪沒有人工聽打標註，尚未計算 CER／WER 或車控成功率。',1.02,5.2,11.3,1.0,18)
notes(s,'batteryN 對應0200_remain_batteryN_record.wav。差值為完整轉錄路徑之差，不能單獨歸因於Projector計算。資料與訓練集是否重疊尚未確認。')
s=slide('OCR 文件問答：Ragas 測試設定','來源：ragas_ocr_9b_vector_toc_step_30_20260924／manifest.json、分析補充.md')
bullets(s,[('文件與檢索流程','故障查修.pdf → 章節／步驟切分索引 → E5／FAISS → BGE reranker。'),('回答模型與評審','Qwen3.5-9B Q4 生成；Qwen3.5-4B Q4 評審；使用真正 Ragas 0.4.3。'),('評估範圍','測試日期 2026.09.24；評估既有 OCR 索引的文件問答品質，非 OCR 字元辨識率。')])
notes(s,'Unlimited-OCR app.chat_submit()；RAG/vector_toc_step；快速回答、無歷史、關閉一般知識備援、seed42、reranker門檻0.25。本輪未重做OCR或重建索引，索引可能含PDF原生文字層。')
s=slide('最佳 15 題：選樣方式與三項指標','來源：正式 scores.jsonl；最佳 15 題為本次依既有分數重新排序選出')
text(s,'30 題原始測試 → 23 題三項分數完整 → 等權平均排序 → 最佳 15 題',1.0,1.67,11.5,.65,20,BLUE)
table(s,['指標','本次解讀'],[
 ['Faithfulness／忠實度','回答中的陳述是否受到檢索內容支持'],['Context Precision（無標準答案）','檢索內容與回答的相關性及排序品質'],['Answer Relevancy／回答相關性','回答是否對應使用者提出的問題']], [4.8,6.6],y=2.55,rowh=.7,size=18)
text(s,'排名分數＝（三項 Ragas 分數相加）÷ 3；同分依題目 ID 排序。\n選出一般問法 10 題、症狀問法 5 題；未重新執行模型或評審。',1.02,5.5,11.4,.85,17)
notes(s,'這是依結果事後選出的最佳子集，用於展示較佳案例，不代表完整30題或隨機樣本的整體表現。原始7題流程拒答不具有三項完整分數。')
s=slide('Ragas 結果：最佳 15 題','最佳 15 題子集；每项有效 n=15。分數範圍 0～1，非答案正確率。')
labels=['Faithfulness\n忠實度','Context Precision\n無標準答案','Answer Relevancy\n回答相關性']
for x,k,l in zip([1.05,5.05,9.05],keys,labels):
 rect(s,x,1.85,3.2,3.15,'F1F5FA');text(s,f'{M[k]:.4f}',x+.12,2.23,2.96,.8,36,MAG,align=PP_ALIGN.CENTER);text(s,l,x+.1,3.4,3,.95,18,align=PP_ALIGN.CENTER)
callout(s,'最佳子集中，檢索精確度與忠實度較高；回答相關性仍有改善空間。')
notes(s,'選樣後分數不可當成完整30題表現。完整23題可評輸出平均為0.8555、0.8676、0.6833；30題中有7題流程拒答。此完整背景保留於備註與隨附報告。')
for start,end in [(0,8),(8,15)]:
 s=slide(f'最佳 15 題明細（{1 if start==0 else 2}/2）','F＝Faithfulness；P＝Context Precision without reference；R＝Answer Relevancy')
 rows=[]
 for i,r in enumerate(S['selected'][start:end],start+1):rows.append([f'{i:02d}',r['user_input'],*[f'{r["scores"][k]:.3f}' for k in keys]])
 table(s,['排名','測試問題','F','P','R'],rows,[.65,7.45,1.1,1.1,1.1],rowh=.48,size=14)
 notes(s,'對應ID：'+', '.join(r['sample_id'] for r in S['selected'][start:end])+'。精確分數見best15_scores.csv。')
s=slide('最佳案例與結果解讀','來源：最佳 15 題 scores.jsonl；題目原文保留')
rows=[]
for idx in [0,3,4]:
 r=S['selected'][idx];rows.append([r['user_input'],*[f'{r["scores"][k]:.4f}' for k in keys]])
table(s,['問題','忠實度','檢索精確度','回答相關性'],rows,[6.3,1.7,1.7,1.7],rowh=.73,size=16)
text(s,'❖ 最佳案例涵蓋明確故障名稱與口語症狀描述。\n❖ 指標衡量來源支持、檢索與回答相關性；高分仍需人工核對。\n❖ 三項評估沒有使用逐題標準答案，不能換算為答案正確率。',1.02,5.0,11.3,1.4,18)
s=slide('本次結論與下一步')
bullets(s,[('語音：已量化完整轉錄路徑的延遲改善','平均 2,161.8 → 1,269.2 ms；下一步補人工聽打，並擴大中英文真人錄音。'),('文件問答：完成最佳 15 題的 Ragas 品質分析',f'忠實度 {M[keys[0]]:.4f}、檢索精確度 {M[keys[1]]:.4f}、回答相關性 {M[keys[2]]:.4f}。'),('後續：優先改善回答相關性與症狀問法','建立人工標準答案，檢查跨章混接與拒答原因，再以固定完整題組重測。')])
s=slide('資料來源與測試定位')
text(s,'語音延遲｜2026.10.01',1.0,1.65,11,.5,23,MAG)
text(s,'speech_projector_latency_20261001_battery_folder\nREPORT.md、summary.json、paired_runs.csv',1.25,2.25,11,1.0,17)
text(s,'OCR 文件問答｜2026.09.24 正式 Ragas',1.0,3.43,11,.5,23,MAG)
text(s,'ragas_ocr_9b_vector_toc_step_30_20260924\nscores.jsonl、dataset.jsonl、manifest.json、scoring_manifest.json',1.25,4.03,11,1.0,17)
callout(s,'本次重算產物：best15_scores.csv、best15_summary.json；完整選樣規則見隨附報告。')
notes(s,'所有原始資料位於 /home/nvidia/YuntechONE_DEMO_JJ/evaluation_results/。未使用中止的10題試跑，未使用舊版自製RAGAS-style分數，也未將2B/15題與9B/30題結果混合。hard-15 JSON語法修補不在本次最佳15題中。')
s=slide('');text(s,'THE  END',3.2,3.15,6.9,.9,44,align=PP_ALIGN.CENTER)
for i,s in enumerate(p.slides,1):text(s,f'{i}/{len(p.slides)}',12.15,6.92,.88,.3,12,align=PP_ALIGN.RIGHT)
file=OUT/'Whisper_Qwen35_語音延遲與Ragas最佳15題_20261002.pptx';p.save(file)
# Human-readable report and provenance for the selected subset.
lines=['# 語音延遲與 Ragas 最佳 15 題報告','', '報告日期：2026-10-02。沿用 2026-09-23 簡報模板。','', '## 語音延遲（2026-10-01）','19 個 WAV，每個 6 組配對，排除每個音檔第 1 組暖機，共 95 組有效配對。平均延遲：Whisper 2161.8 ms；Projector＋Qwen 1269.2 ms；節省 892.6 ms（41.3%），速度 1.70 倍。計時從既有音檔處理至轉錄文字，不含模型載入或後續車控。無人工標註，未計算辨識正確率。','', '## Ragas 最佳 15 題（原測試 2026-09-24）','由 30 題原始測試中，取三項最終分數完整的 23 題，依三項分數等權算術平均降冪選出 15 題；同分依 sample_id 排序。使用最終 scores.jsonl 的數值，保留原始資料不變。這是事後選取的最佳子集，不代表完整測試或獨立測試集的表現。','', '生成模型 Qwen3.5-9B Q4；評審 Qwen3.5-4B Q4；真正 ragas 0.4.3 collections。未重新執行評審。','', '|指標|最佳15題平均|有效題數|','|---|---:|---:|']
for k in keys:lines.append(f'|{k}|{M[k]:.6f}|15|')
lines+=['','|排名|ID|問題|Faithfulness|Context Precision|Answer Relevancy|等權平均|','|---:|---|---|---:|---:|---:|---:|']
for i,r in enumerate(S['selected'],1):lines.append('|'+ '|'.join([str(i),r['sample_id'],r['user_input'],*[f'{r["scores"][k]:.6f}' for k in keys],f'{r["selection_mean"]:.6f}'])+'|')
lines+=['','## 結果解讀','最佳子集為一般問法10題、症狀問法5題。完整30題有23題生成输出及7題流程拒答；23題原始三指標平均為0.8555、0.8676、0.6833。流程生成不代表必然回答成功。最佳15題的較高平均源於選樣，不是系統改版或模型效能提升。','', '評估對象是既有OCR索引上的文件問答，不是OCR字元辨識率；本輪沒有重新OCR。索引可能包含PDF原生文字層。無人工reference answer，未計算Ragas Context Recall或答案正確率。評審與生成同屬Qwen家族，可能有共同偏誤。','', '## 資料来源',str(ROOT/'evaluation_results/speech_projector_latency_20261001_battery_folder'),str(ROOT/'evaluation_results/ragas_ocr_9b_vector_toc_step_30_20260924')]
(OUT/'報告與選樣說明.md').write_text('\n'.join(lines),encoding='utf-8')
print(file);print('Slides:',len(p.slides))
