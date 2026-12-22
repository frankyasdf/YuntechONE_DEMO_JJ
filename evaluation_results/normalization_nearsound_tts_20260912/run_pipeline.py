"""Run isolated TTS, ASR, and classifier processes with stage logs."""
import subprocess
import sys
from pathlib import Path

out=Path(__file__).resolve().parent
for stage in ['tts','asr','llm','score']:
    print('START',stage,flush=True)
    with (out/f'{stage}.log').open('a',encoding='utf-8') as log:
        subprocess.run([sys.executable,'-B','-u',str(out/'evaluate.py'),stage],
                       cwd=out.parent.parent,stdout=log,stderr=subprocess.STDOUT,check=True)
    print('DONE',stage,flush=True)
