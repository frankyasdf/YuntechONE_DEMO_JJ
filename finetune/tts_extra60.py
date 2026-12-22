"""Synthesize the 60 hand-written repair/other cases (no audio yet) with the production TTS, same settings as the 2026-09-12 sets."""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import numpy as np, soundfile as sf
from dual_language_tts import DualLanguageTTS
OUT = ROOT / "evaluation_results/classifier_wtl_full_20261209/audio_extra"
cases = json.loads((ROOT / "evaluation_results/classifier_baseline_20261201/extra_cases.json").read_text(encoding="utf-8"))
engine = DualLanguageTTS(output_path=OUT / "tmp.wav")
for c in cases:
    p = OUT / f"{c['id']}.wav"
    if p.exists():
        continue
    engine.output_path = p
    engine.synthesize(c["q"], language=c["l"])
    a, sr = sf.read(p)
    if not np.isfinite(a).all() or not np.any(a):
        raise RuntimeError(f"bad audio {p}")
    print(c["id"], c["l"], c["q"], round(len(a) / sr, 2), sr, flush=True)
