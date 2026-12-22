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
 text(s,.58,7.06,11,.25,'YunTech Vehicle HMI  |  WTL × Whisper medium × base  |  2026-11-05',10,GRAY)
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
base=json.loads((ROOT/'evaluation_results/whisper_base_20261105/summary.json').read_text())
systems=[('WTL', 'wtl'),('Whisper medium','medium'),('Whisper base','base')]
def get(b,k):
 return next(v for v in (base if k=='base' else summary) if v['branch']==b and (k=='base' or v['backend']==('wtl' if k=='wtl' else 'whisper')))
s=slide('三套系統效能比較','WTL · 完整 Whisper medium · 完整 Whisper base')
text(s,.75,1.95,11.8,1.2,'同一批音檔，整合三套系統\n各階段耗時、LLM 速度與辨識結果',30,bold=True)
table(s,['總耗時（秒）','WTL','Whisper medium','Whisper base'],[[names[b]]+[f"{get(b,k)['total_s']:.3f}" for _,k in systems] for b in names],[3,3,3,3.1],y=3.6,size=20,rh=.64)
text(s,.75,6.4,12,.4,'WTL／medium 為同輪測試；base 為後續同音檔補測。每組均暖機 1 次、正式 3 次。',16,GRAY)
s=slide('測試條件與音檔','三套使用相同音檔；每組暖機 1 次、正式 3 次平均。合計 36 次流程。')
table(s,['分支','測試音檔內容','音檔長度'],[[names[a['branch']],a['prompt'],f"{a['audio_s']:.3f} 秒"] for a in audio],[2,8,2.1],size=19)
text(s,.75,4.55,12,1.7,'• PrimeTTS 中文合成語音，16 kHz；Qwen3.5-2B-Q5_K_M。\n• Whisper：CUDA float16；WTL Projector：CPU。\n• WTL／medium 同輪交替執行；base 後續單獨補測，不是同輪三方對照。\n• 結果限於本次三段音檔，不能推論一般語音準確率。',18,GRAY)
s=slide('三套辨識路徑與模型','三套辨識後均進入同一套 Qwen 分類與分支處理邏輯。')
for y,title,flow in [(1.9,'WTL','Whisper medium Encoder → Projector → Qwen 文字解碼'),(3.2,'Whisper medium','faster-whisper-medium：Encoder ＋ Decoder → 文字'),(4.5,'Whisper base','whisper-base-ct2-final-20260709：Encoder ＋ Decoder → 文字')]:
 rect(s,.65,y,12,1.1,WHITE);text(s,.85,y+.1,11.5,.35,title,19,TEAL,True);text(s,.85,y+.5,11.5,.45,flow,19)
text(s,.8,6.1,11.8,.5,'辨識文字 → Qwen 意圖分類 → Router 驗證 / 維修 RAG / 一般對話回答',19,GRAY)
s=slide('各階段耗時｜車控與維修','單位：秒；— 代表未執行。車控採 dry-run，維修直接回傳手冊原文。')
rows=[]
for b in ['control','repair']:
 for label,k in systems:
  v=get(b,k);rows.append([names[b],label,f"{v['asr_s']:.3f}",f"{v['classify_s']:.3f}",f"{v['router_s']:.3f}" if b=='control' else '—',f"{v['retrieval_s']:.3f}" if b=='repair' else '—',f"{v['total_s']:.3f}"])
table(s,['分支','系統','辨識','LLM 分類','Router','RAG','總耗時'],rows,[1.65,2.6,1.5,1.75,1.5,1.5,1.6],size=16,rh=.56)
text(s,.75,6.2,11.9,.6,'車控正確性不同：medium 誤選全部車窗；WTL 與 base 都選到天窗。',18,'923B18')
s=slide('各階段耗時｜一般對話','單位：秒；分類完成後，再呼叫 Qwen 生成回答。')
rows=[]
for label,k in systems:
 v=get('conversation',k);rows.append([label,f"{v['asr_s']:.3f}",f"{v['classify_s']:.3f}",f"{v['answer_s']:.3f}",f"{v['total_s']:.3f}"])
table(s,['系統','語音辨識','LLM 分類','回答生成','總耗時'],rows,[3,2.2,2.3,2.3,2.3],size=20,rh=.75)
text(s,.75,5.1,11.8,1.15,'三套使用同一個 Qwen 模型，但辨識文字與輸出 token 數不同。\n總耗時差異不全來自語音辨識；回答速度需另看 tokens／秒。',21,GRAY)
s=slide('WTL 語音辨識｜分段計時','單位：秒；此分段來自 WTL／medium 同輪端到端測試，未混入獨立 ASR 重測。')
rows=[]
for b in names:
 v=get(b,'wtl');d=v['wtl_stages'];rows.append([names[b]]+[f"{d[k]:.3f}" for k in ['preprocess_s','encoder_s','projector_s','qwen_s']]+[f"{v['asr_s']:.3f}"])
table(s,['分支','前處理','Encoder','Projector','Qwen 解碼','合計'],rows,[2.1,2,2,2,2,1.6],size=18,rh=.7)
text(s,.75,4.95,11.9,1.45,'• 前處理包含讀檔與 mel；Encoder 包含編碼結果傳回 CPU。\n• Projector 於 CPU 執行；Qwen 包含 prefill、文字生成及清理。\n• 完整 Whisper medium／base 的 Encoder／Decoder 本次均合併計時。',19,GRAY)
s=slide('LLM 分類速度與回答速度','tokens／秒包含 prompt 處理；分類速度不等於回答生成速度。')
rows=[]
for label,k in systems:
 v=get('conversation',k);rows.append([label]+[f"{get(b,k)['classify_tokens_per_second']:.2f}" for b in names]+[f"{v['answer_tokens_per_second']:.2f}",str(int(v['answer_mean_output_tokens']))])
table(s,['系統','車控分類','維修分類','對話分類','對話回答','回答 tokens'],rows,[2.6,1.8,1.8,1.8,2,2.1],size=18,rh=.76)
text(s,.75,5.0,11.8,1.5,'一般對話回答：約 26.35–26.89 tokens/s。\n車控沒有額外回答 LLM；本次維修均直接回傳手冊，沒有回答 token。\n算法：三次輸出 token 總數 ÷ 三次 LLM 呼叫總時間。',19,GRAY)
s=slide('辨識結果｜三套同音檔比較','每組正式三次的辨識文字皆一致；保留原始繁簡體與標點。')
rows=[]
for b in names:rows.append([names[b]]+['；'.join(get(b,k)['transcripts']) for _,k in systems])
table(s,['分支','WTL','Whisper medium','Whisper base'],rows,[1.5,3.5,3.5,3.6],size=16,rh=.95)
text(s,.75,6.05,11.8,.65,'Base 車控觸發語言偵測異常及中英補辨識；補辨識時間已計入。',18,GRAY)
s=slide('車控正確性與計時限制','處理完成時間，不等於正確完成任務的時間。')
table(s,['系統','三次實際車控路由','結果'],[['WTL','開啟天窗','3 / 3 正確'],['Whisper medium','開啟全部車窗','3 / 3 誤判'],['Whisper base','開啟天窗','3 / 3 正確']],[3,6,3.1],size=20,rh=.7)
text(s,.75,4.95,11.8,1.4,'計時包含：語音辨識、Qwen 分類、Router 或 RAG／回答、RAG HTTP 傳輸。\n不包含：模型載入、錄音等待、TTS、HMI 更新及實際 CAN 動作。\n本次維修結果不能代表需要 LLM 生成長篇回答的情境。',18,GRAY)
s=slide('比較結論與資料來源','同音檔整合比較；不同測試輪次與辨識正確性需一併閱讀。')
text(s,.8,1.85,11.8,2.7,'• Base 三個案例的總耗時均較 WTL 與 medium 短。\n• WTL 辨識約 1.18–1.30 秒；medium 約 2.11–2.25 秒；\n  base 約 0.50–1.05 秒（車控包含補辨識）。\n• 三套一般對話的回答生成速度接近，約 26–27 tokens/s。\n• Medium 本次車控誤判；不能據此推論模型整體準確率。',21)
rect(s,.65,5.05,12,1.35,WHITE)
text(s,.85,5.17,11.6,1.1,'資料：evaluation_results/full_comparison_20261105/（WTL、medium）\n　　　evaluation_results/whisper_base_20261105/（base）\nsummary.json：平均數　runs.json：逐次紀錄　audio.json：音檔資訊',16,GRAY)
r.save(OUT/'三系統_WTL_Medium_Base_完整比較_20261105.pptx');print('saved',len(r.slides),'slides')
