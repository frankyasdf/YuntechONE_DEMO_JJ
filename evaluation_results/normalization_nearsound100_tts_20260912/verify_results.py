"""Check completeness, provenance and arithmetic without rerunning inference."""
import ast
import hashlib
import json
import re
import wave
from html.parser import HTMLParser
from pathlib import Path

OUT=Path(__file__).resolve().parent
def read(name):return json.loads((OUT/name).read_text())
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
manifest=read('manifest.json');rows=read('scored.json');meta=read('metadata.json');s=read('summary.json')
assert len(manifest)==len(rows)==200
assert len({r['reference'] for r in manifest})==200
assert {r['id'] for r in manifest}=={r['id'] for r in rows}
assert sha(OUT/'manifest.json')==meta['manifest_sha256']
assert sha(OUT/'evaluate.py')==meta['frozen_evaluation_sha256']
for file,digest in meta['sources_sha256'].items():assert sha(file)==digest,file
for r in rows:
    wav=OUT/r['audio_file'];assert sha(wav)==r['audio_sha256'],r['id']
    with wave.open(str(wav)) as w:assert w.getframerate()==16000 and w.getnframes()==r['frames']
for condition in ['clean','near_sound']:
    g=s['groups'][condition];rr=[r for r in rows if r['group']==condition]
    assert len(rr)==g['n']==100
    assert g['before_command_correct']+len(g['corrected_ids'])-len(g['regressed_ids'])==g['after_command_correct']
    assert sum(r['skill_correct'] for r in rr)==g['skill_correct']
for pid in {r['pair_id'] for r in rows}:
    pair=[r for r in rows if r['pair_id']==pid];assert len(pair)==2
    assert {r['group'] for r in pair}=={'clean','near_sound'}
    assert pair[0]['expected_skill']==pair[1]['expected_skill']
class AudioLinks(HTMLParser):
    def __init__(self):super().__init__();self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=='audio':self.links.append(dict(attrs)['src'])
parser=AudioLinks();parser.feed((OUT/'音檔與結果.html').read_text());assert len(parser.links)==200
for link in parser.links:assert (OUT/link).is_file()
source=OUT.parent.parent/'demov4.2_orin.py';tree=ast.parse(source.read_text())
fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='clean_transcribed_text')
env={'re':re};exec(compile(ast.Module(body=[fn],type_ignores=[]),'<production_cleanup>','exec'),env)
diffs=[{'id':r['id'],'raw':r['whisper_text'],'cleaned':env['clean_transcribed_text'](r['whisper_text'])} for r in rows if env['clean_transcribed_text'](r['whisper_text'])!=r['whisper_text']]
(OUT/'production_cleanup_check.json').write_text(json.dumps({'n':200,'differences':diffs},ensure_ascii=False,indent=2),encoding='utf-8')
record={'rows':200,'pairs':100,'audio_files_verified':200,'html_audio_links':len(parser.links),'manifest_and_source_hashes_match':True,'recovery_arithmetic_valid':True,'production_cleanup_difference_count':len(diffs)}
(OUT/'verification.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(record,ensure_ascii=False,indent=2))
