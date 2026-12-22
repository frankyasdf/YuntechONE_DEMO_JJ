from pathlib import Path
import json
from pptx import Presentation
from pptx.util import Inches,Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.enum.shapes import MSO_SHAPE
ROOT=Path('/home/nvidia/YuntechONE_DEMO_JJ');OUT=Path(__file__).parent
DATA=ROOT/'evaluation_results/whisper_base_20261105'
summary=json.loads((DATA/'summary.json').read_text());audio=json.loads((DATA/'audio.json').read_text())
r=Presentation();r.slide_width=Inches(13.333);r.slide_height=Inches(7.5)
BG='F4F7FB';NAVY='14263D';TEAL='087F8C';BLUE='4267CC';GRAY='53647A';WHITE='FFFFFF'
FONT='Noto Sans CJK TC'
def rect(s,x,y,w,h,color):
 sh=s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h));sh.fill.solid();sh.fill.fore_color.rgb=RGBColor.from_string(color);sh.line.fill.background();return sh
def text(s,x,y,w,h,value,size=20,color=NAVY,bold=False):
 tf=s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame;tf.word_wrap=True
 for i,line in enumerate(value.split('\n')):
  p=tf.paragraphs[0] if i==0 else tf.add_paragraph();p.text=line;p.font.name=FONT;p.font.size=Pt(size);p.font.bold=bold;p.font.color.rgb=RGBColor.from_string(color)
 return tf
def slide(title,sub=''):
 s=r.slides.add_slide(r.slide_layouts[6]);s.background.fill.solid();s.background.fill.fore_color.rgb=RGBColor.from_string(BG)
 rect(s,0,0,13.333,.12,TEAL);text(s,.55,.37,12.2,.65,title,29,bold=True)
 if sub:text(s,.58,1.12,12,.6,sub,15,GRAY)
 text(s,.58,7.06,11,.25,'YunTech Vehicle HMI  |  Whisper base 完整流程  |  2026-11-05',10,GRAY)
 text(s,12.3,7.02,.5,.3,str(len(r.slides)),11,GRAY)
 s.notes_slide.notes_text_frame.text='資料來源：evaluation_results/whisper_base_20261105/summary.json、audio.json、runs.json。所有正式結果來自同一輪；每組暖機 1 次，正式 3 次。'
 return s
def table(s,heads,rows,widths,y=1.95,size=17,rh=.63):
 sh=s.shapes.add_table(len(rows)+1,len(heads), Inches(.6), Inches(y), Inches(sum(widths)), Inches(rh*(len(rows)+1)))
 t=sh.table
 for j,w in enumerate(widths):t.columns[j].width=Inches(w)
 for i,row in enumerate([heads]+rows):
  for j,v in enumerate(row):
   c=t.cell(i,j);c.text=str(v);c.fill.solid();c.fill.fore_color.rgb=RGBColor.from_string(NAVY if i==0 else (WHITE if i%2 else 'E9EFF7'))
   c.margin_left=Inches(.1);c.margin_top=Inches(.1)
   for p in c.text_frame.paragraphs:
    p.font.name=FONT;p.font.size=Pt(size);p.font.bold=(i==0);p.font.color.rgb=RGBColor.from_string(WHITE if i==0 else NAVY)
 return t
names={'control':'車控','repair':'維修 RAG','conversation':'一般對話'}
def find(b,system):return next(v for v in summary if v['branch']==b and v['backend']==system)
old=json.loads((ROOT/'evaluation_results/full_comparison_20261105/summary.json').read_text())
s=slide('Whisper base｜完整語音流程實測','指定模型：whisper-base-ct2-final-20260709 · 2026-11-05')
text(s,.75,2,11.8,1.15,'三個案例的總耗時較前次 medium 短\n本次車控三次皆正確選擇「開啟天窗」',29,bold=True)
for i,v in enumerate(summary):
 x=.7+i*4.15;rect(s,x,3.65,3.95,1.6,WHITE);text(s,x+.2,3.8,3.5,.4,names[v['branch']],20,GRAY)
 text(s,x+.2,4.3,3.5,.55,f"{v['total_s']:.3f} 秒",29,TEAL,True)
text(s,.8,5.7,11.7,.8,'每組暖機 1 次、正式 3 次取平均。\n比較使用相同音檔；medium 為前次紀錄，未在本輪同步重測。',19,GRAY)
s=slide('測試設定與輸入音檔','完整 Whisper Encoder ＋ Decoder → 文字 → Qwen 分類 → 分支處理')
table(s,['分支','音檔內容','音檔長度'],[[names[a['branch']],a['prompt'],f"{a['audio_s']:.3f} 秒"] for a in audio],[2,8,2.1],size=19)
text(s,.7,4.55,12,1.85,'• 中文合成語音，16 kHz；每組暖機 1 次、正式 3 次，共 12 次。\n• ASR：指定 Whisper base CT2 模型，CUDA float16。\n• LLM：Qwen3.5-2B-Q5_K_M；RAG 經本機 HTTP API。\n• 保留正式 SpeechFrontend 的語言偵測與補辨識邏輯。',18,GRAY)
s=slide('完整流程｜各階段耗時','單位：秒；正式 3 次平均。總時間由現成音檔輸入至文字結果／Router 驗證完成。')
rows=[]
for v in summary:
 rows.append([names[v['branch']],f"{v['asr_s']:.3f}",f"{v['classify_s']:.3f}",f"{v['router_s']:.3f}" if v['branch']=='control' else '—',f"{v['retrieval_s']:.3f}" if v['branch']=='repair' else '—',f"{v['answer_s']:.3f}" if v['branch']=='conversation' else '手冊原文' if v['branch']=='repair' else '—',f"{v['total_s']:.3f}"])
table(s,['分支','ASR 辨識','LLM 分類','Router','RAG','回答生成','總耗時'],rows,[1.8,1.7,1.7,1.5,1.5,2.1,1.8],size=17,rh=.72)
text(s,.75,5.1,11.8,1.25,'車控：ASR 含語言偵測異常後的中英補辨識時間。\n維修：命中手冊原文，沒有額外回答 LLM。\n一般對話：先進行意圖分類，再生成回答文字。',19,GRAY)
s=slide('LLM 分類與回答速度','tokens／秒：三次輸出 token 總數 ÷ 三次 LLM 呼叫總時間，包含 prompt 處理。')
rows=[]
for v in summary:rows.append([names[v['branch']],str(int(v['classify_mean_output_tokens'])),f"{v['classify_tokens_per_second']:.2f}",str(int(v['answer_mean_output_tokens'])) if v['answer_mean_output_tokens'] else '—',f"{v['answer_tokens_per_second']:.2f}" if v['answer_tokens_per_second'] else '未生成'])
table(s,['分支','分類 token 數','分類 tokens/s','回答 token 數','回答 tokens/s'],rows,[2,2.4,2.5,2.4,2.7],size=18,rh=.74)
text(s,.8,5.05,11.8,1.15,'一般對話平均輸出 46 tokens，回答速度為 26.84 tokens/s。\n這是整次 LLM 呼叫的有效速度，不是排除 prompt 處理後的純解碼速度。',21,GRAY)
s=slide('辨識結果與車控正確性','三個案例的正式三次辨識結果皆一致。')
table(s,['分支','原始內容','實際辨識'],[[names[v['branch']],a['prompt'],'；'.join(v['transcripts'])] for a,v in zip(audio,summary)],[1.7,5.1,5.3],size=17,rh=.82)
rect(s,.65,5.4,12,1.05,'E1F2ED');text(s,.85,5.52,11.6,.8,'本次 base：三次皆選擇 vehicle.sunroof.set / open（開啟天窗）。\n前次 medium：將「天窗」辨識為「填窗」，三次都誤選開啟全部車窗。',18,TEAL,True)
s=slide('與前次 medium 比較｜總流程時間','同一批音檔；medium 為前次測試資料，並非本輪同步比較。')
rows=[]
for v in summary:
 m=next(x for x in old if x['backend']=='whisper' and x['branch']==v['branch']);delta=m['total_s']-v['total_s']
 rows.append([names[v['branch']],f"{m['total_s']:.3f}",f"{v['total_s']:.3f}",f'{delta:.3f}',f"{100*delta/m['total_s']:.1f}%"])
table(s,['分支','Medium 秒','Base 秒','減少秒數','減少比例'],rows,[2.5,2.4,2.4,2.4,2.4],size=19,rh=.75)
text(s,.75,5.05,11.8,1.25,'辨識文字、分類輸出與回答 token 數可能不同，總耗時差不全來自 ASR。\n車控正確性也不同，不能把此表視為相同成功任務的純速度比較。',20,GRAY)
s=slide('與前次 medium 比較｜語音辨識時間','單位：秒；包含前處理、Encoder／Decoder、語言偵測及可能的補辨識。')
rows=[]
for v in summary:
 m=next(x for x in old if x['backend']=='whisper' and x['branch']==v['branch'])
 rows.append([names[v['branch']],f"{m['asr_s']:.3f}",f"{v['asr_s']:.3f}",f"{100*(1-v['asr_s']/m['asr_s']):.1f}%"])
table(s,['分支','Medium 辨識秒','Base 辨識秒','辨識時間減少'],rows,[3,3,3,3.1],size=20,rh=.75)
text(s,.75,5.0,11.8,1.25,'車控的 base 辨識約 1.05 秒，包含中英補辨識。\n維修與一般對話約 0.50–0.54 秒；本輪未將 Encoder／Decoder 另行拆分。',21,GRAY)
s=slide('測試範圍與資料追溯','本次僅測試指定模型，未變更 HMI 預設模型。')
text(s,.8,1.9,11.8,2.7,'• 總耗時包含本機 RAG HTTP 傳輸；車控使用 dry-run。\n• 不含模型載入、錄音、TTS、HMI 更新或實際 CAN 動作。\n• 維修直接回傳手冊原文，不能代表長篇維修回答生成的時間。\n• 結果只代表本次三段合成音檔，不代表一般語音辨識準確率。',22)
rect(s,.65,5,12,1.3,WHITE);text(s,.85,5.12,11.6,1.1,'資料目錄：evaluation_results/whisper_base_20261105/\nREPORT.md：完整報告　summary.csv：數據表格\nruns.json：逐次耗時／usage／路由　audio.json：音檔資訊',17,GRAY)
r.save(OUT/'Whisper_Base_完整流程測試_20261105.pptx');print('saved',len(r.slides),'slides')
