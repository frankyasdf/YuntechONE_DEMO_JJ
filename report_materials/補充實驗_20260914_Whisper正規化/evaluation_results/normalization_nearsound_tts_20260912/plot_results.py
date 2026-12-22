"""Standalone report figure using measured paired counts."""
import os
from pathlib import Path
OUT=Path(__file__).resolve().parent
os.environ.setdefault('MPLCONFIGDIR',str(OUT/'matplotlib_cache'))
import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
font=FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
s=json.loads((OUT/'summary.json').read_text())
fig,ax=plt.subplots(figsize=(8.4,5.1))
colors=['#657f99','#138a87']
for i,key in enumerate(['clean','near_sound']):
    g=s['groups'][key]
    for j,metric in enumerate(['before_command_correct','after_command_correct']):
        count=g[metric];height=100*count/g['n'];x=i+(j-.5)*.3
        ax.bar(x,height,width=.27,color=colors[j],label=['Whisper 輸出','Qwen 正規化後'][j] if i==0 else None)
        ax.text(x,height+2,f'{count}/{g["n"]}\n{height:.0f}%',ha='center',va='bottom',fontsize=11)
ax.set_xticks([0,1],['正確說法','故意近音說法'],fontproperties=font,fontsize=12)
ax.set_ylabel('預期指令規則匹配率（%）',fontproperties=font,fontsize=11)
ax.set_title('近音語句的指令還原：20 組配對合成語音',fontproperties=font,fontsize=15,pad=16)
ax.set_ylim(0,118);ax.set_yticks([0,20,40,60,80,100]);ax.set_xlim(-.6,1.6)
ax.spines[['top','right']].set_visible(False);ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
ax.legend(prop=font,loc='upper center',bbox_to_anchor=(.5,-.12),ncol=2,frameon=False)
fig.text(.5,.025,'單一 PrimeTTS 聲音；人工設計近音詞；固定規則評分；不是實車控制成功率。',ha='center',fontproperties=font,fontsize=9,color='#536477')
fig.tight_layout(rect=(0,.09,1,1))
for suffix in ['png','svg']:
    fig.savefig(OUT/f'近音指令還原比較.{suffix}',dpi=200,facecolor='white')
plt.close(fig)
