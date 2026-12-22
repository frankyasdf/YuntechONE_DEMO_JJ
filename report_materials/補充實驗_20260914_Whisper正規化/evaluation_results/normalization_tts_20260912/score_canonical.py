"""Canonicalize script variants symmetrically; keep the original frozen score."""
import json
import re
import shutil
import unicodedata
from opencc import OpenCC
import evaluate as evaluation

# Technical correction identified during the first ASR batch, before Qwen inference.
# s2t alone preserves original 啟 but converts simplified 启 to 啓. Apply t2s first
# on BOTH references and outputs, then s2t to the canonical simplified form.
# Target/action rules, labels, data and model outputs are unchanged.
to_s = OpenCC('t2s')
to_t = OpenCC('s2t')
def canonical(text):
    text = to_t.convert(to_s.convert(unicodedata.normalize('NFKC', text)))
    return re.sub(r'[^\w\u3400-\u9fff]', '', text).lower()

def check():
    # The matcher uses literal traditional spelling. Convert its input back to
    # common Taiwan 啟 instead of 啓, consistently on both reference/output sides.
    assert canonical('開啟') == canonical('开启') == canonical('開啓')
    assert canonical('左側車窗') == canonical('左侧车窗')
    assert canonical('車窗') != canonical('籌窗')

def normalized(text):
    return canonical(text).replace('啓', '啟')

if __name__ == '__main__':
    check()
    assert evaluation.sha(__file__) == evaluation.read('scoring_correction.json')['sha256']
    assert evaluation.sha(evaluation.OUT/'manifest.json') == evaluation.read('metadata.json')['manifest_sha256']
    assert evaluation.sha(evaluation.__file__) == evaluation.read('metadata.json')['frozen_evaluation_sha256']
    evaluation.score()
    old = evaluation.OUT/'original_script_conversion_score'
    old.mkdir(exist_ok=True)
    for name in ['scored.json','summary.json','逐筆結果.csv']:
        shutil.copy2(evaluation.OUT/name, old/name)
    evaluation.norm = normalized
    for row in evaluation.read('manifest.json'):
        assert evaluation.command(row['reference']) == row['expected_skill'], row
    evaluation.score()
