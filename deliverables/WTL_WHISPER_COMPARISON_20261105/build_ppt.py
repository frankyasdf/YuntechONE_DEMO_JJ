from pathlib import Path
import json
from pptx import Presentation
from pptx.util import Inches,Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.enum.shapes import MSO_SHAPE
ROOT=Path('/home/nvidia/YuntechONE_DEMO_JJ');OUT=Path(__file__).parent
DATA=ROOT/'evaluation_results/full_comparison_20261105'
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
 text(s,.58,7.06,11,.25,'YunTech Vehicle HMI  |  WTL × 完整 Whisper  |  2026-11-05',10,GRAY)
 text(s,12.3,7.02,.5,.3,str(len(r.slides)),11,GRAY)
 s.notes_slide.notes_text_frame.text='資料來源：evaluation_results/full_comparison_20261105/summary.json、audio.json、runs.json。所有正式結果來自同一輪；每組暖機 1 次，正式 3 次。'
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
s=slide('WTL 與完整 Whisper｜語音互動效能實測','同一輪重測 · 三類應用 · 分段耗時與 LLM token 速度')
text(s,.7,2.05,11.9,1.1,'WTL 在本次三個案例的\n平均總耗時皆較短',33,bold=True)
for j,b in enumerate(names):
 w=find(b,'wtl');h=find(b,'whisper');x=.7+j*4.15
 rect(s,x,3.65,3.95,1.65,WHITE);text(s,x+.2,3.8,3.6,.4,names[b],19,GRAY)
 text(s,x+.2,4.28,3.6,.6,f"{w['total_s']:.2f} / {h['total_s']:.2f} 秒",27,TEAL,True)
text(s,.8,5.65,11.8,.9,'數字依序為 WTL／完整 Whisper。這是特定合成語音案例的耗時比較；\nWhisper 車控指令判錯，不代表兩套系統都正確完成相同命令。',18,GRAY)
s=slide('測試設計與音檔','固定音檔公平比較；每組暖機 1 次、正式 3 次，共 24 次推論流程')
table(s,['分支','測試音檔內容','音檔長度'],[[names[v['branch']],v['prompt'],f"{v['audio_s']:.3f} 秒"] for v in audio],[2,8,2.1],size=19)
text(s,.7,4.7,12,1.6,'• 音檔：PrimeTTS 中文合成語音，16 kHz；兩系統使用相同檔案。\n• 模型：faster-whisper-medium（CUDA float16）＋ Qwen3.5-2B-Q5_K_M。\n• WTL 使用既有訓練 Projector，於 CPU 執行；兩系統交替先後順序。',18,GRAY)
s=slide('兩套語音路徑與計時邊界','總耗時：從現成音檔輸入，到文字回答或 Router 驗證完成')
for yy,label,flow,c in [(2,'WTL','音訊前處理 → Whisper Encoder → Projector → Qwen 文字解碼',TEAL),(3.5,'完整 Whisper','音訊前處理 → Whisper Encoder ＋ Decoder → 文字',BLUE)]:
 rect(s,.65,yy,12,1.12,WHITE);text(s,.85,yy+.12,2,.4,label,21,c,True);text(s,2.8,yy+.25,9.5,.6,flow,19)
text(s,.8,5.05,11.9,1.4,'兩者辨識完成後 → Qwen 意圖分類 → 車控 / 維修 RAG / 一般對話\n包含本機 RAG HTTP 傳輸；不包含模型載入、錄音等待、TTS、HMI 更新與實際 CAN 動作。',20,GRAY)
s=slide('各階段耗時比較','單位：秒；同一輪正式 3 次平均。— 表示未執行該階段。')
rows=[]
for v in summary:
 rows.append([names[v['branch']],'WTL' if v['backend']=='wtl' else 'Whisper',f"{v['asr_s']:.3f}",f"{v['classify_s']:.3f}",f"{v['router_s']:.3f}" if v['branch']=='control' else '—',f"{v['retrieval_s']:.3f}" if v['branch']=='repair' else '—',f"{v['answer_s']:.3f}" if v['branch']=='conversation' else '原文' if v['branch']=='repair' else '—',f"{v['total_s']:.3f}"])
table(s,['分支','系統','辨識','分類','Router','RAG','回答','總耗時'],rows,[1.65,1.45,1.45,1.45,1.4,1.4,1.4,1.5],size=16,rh=.56)
text(s,.7,6.15,12,.55,'維修題命中手冊原文，沒有額外回答 LLM；車控僅驗證指令，未送出 CAN。',17,GRAY)
s=slide('WTL 語音辨識｜分開計時','單位：秒；這些分段直接來自同一輪端到端測試。')
rows=[]
for b in names:
 v=find(b,'wtl');d=v['wtl_stages'];rows.append([names[b]]+[f'{d[k]:.3f}' for k in ['preprocess_s','encoder_s','projector_s','qwen_s']]+[f"{v['asr_s']:.3f}"])
table(s,['分支','前處理','Encoder','Projector','Qwen 解碼','辨識合計'],rows,[2.1,2,2,2,2,1.6],size=18)
text(s,.75,4.8,12,1.65,'• 前處理：讀取 WAV 與產生 mel 特徵。\n• Encoder：包含編碼結果傳回 CPU；Projector 包含特徵裁切與轉換。\n• Qwen 解碼：包含語音 prefill、文字 token 生成與清理，尚未進行分類。\n• 完整 Whisper 本輪以整段辨識計時，未拆分 Encoder／Decoder。',17,GRAY)
s=slide('LLM 分類與回答速度','單位：tokens／秒。分類與回答分開統計，不能互相替代。')
rows=[]
for v in summary:rows.append([names[v['branch']],'WTL' if v['backend']=='wtl' else 'Whisper',f"{v['classify_tokens_per_second']:.2f}",str(int(v['answer_mean_output_tokens'])) if v['answer_mean_output_tokens'] else '—',f"{v['answer_tokens_per_second']:.2f}" if v['answer_tokens_per_second'] else '未生成'])
table(s,['分支','系統','分類 tokens/s','回答 token 數','回答 tokens/s'],rows,[2.2,2,2.6,2.6,2.8],size=18,rh=.55)
text(s,.7,6.05,12, .8,'速度 = 三次輸出 token 總數 ÷ 三次 LLM 呼叫總時間，包含 prompt 處理。\n車控無額外回答生成；維修直接回傳手冊原文。',16,GRAY)
s=slide('辨識與車控結果｜速度之外也要核對正確性','以下為正式三次的辨識結果，各組三次相同。')
table(s,['分支','WTL','完整 Whisper'],[[names[b],'；'.join(find(b,'wtl')['transcripts']),'；'.join(find(b,'whisper')['transcripts'])] for b in names],[1.7,5.2,5.2],size=17,rh=.75)
rect(s,.65,5.25,12,.95,'FCE8DF');text(s,.85,5.38,11.6,.65,'車控：WTL 三次都選擇「開啟天窗」；Whisper 三次都誤選「開啟全部車窗」。',19,'923B18',True)
s=slide('結果解讀與資料追溯','結論僅適用於本次三段合成音檔與此設備、模型及設定。')
text(s,.8,1.9,11.8,2.5,'• 一般對話回答速度：WTL 26.35、Whisper 26.89 tokens/s。\n• WTL 本輪辨識約 1.18–1.30 秒；Whisper 約 2.11–2.25 秒。\n• 維修題直接回傳手冊，不能代表需 LLM 生成長篇維修回答的時間。\n• 車控存在正確性差異，不能把耗時比較解讀成相同成功任務的速度差。',22)
rect(s,.65,4.9,12,1.35,WHITE)
text(s,.85,5.04,11.6,1.1,'資料目錄：evaluation_results/full_comparison_20261105/\nREPORT.md：完整說明　summary.csv：可編輯表格\nruns.json：逐次耗時、token usage、回答與路由　audio.json：音檔長度與雜湊',16,GRAY)
r.save(OUT/'WTL_Whisper_效能測試統整_20261105.pptx')
print('saved',len(r.slides),'slides')
