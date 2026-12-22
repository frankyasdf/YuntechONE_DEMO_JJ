"""Is WTL decoding unstable by itself, or does the LoRA adapter / classification in between change it?

mode A: base classifier object, never classify      (pure WTL)
mode B: LoRA loaded, adapter never enabled           (does loading alone matter?)
mode C: LoRA, v2 classify after every decode         (production --intent lora)
mode D: base classifier, classify after every decode (production default)
Each mode: same 10 files x 5 repeats, separate process. No CAN.
usage: python finetune/wtl_stability.py A|B|C|D out.json
"""
import json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "finetune"))
os.environ["HF_HUB_OFFLINE"] = "1"; os.environ["TRANSFORMERS_OFFLINE"] = "1"
from eval_wtl_full import MODEL, load_cases, production_helpers
IDS = ["T002", "T006", "T025", "T028", "T037", "T055", "P18_clean", "P28_clean", "R08", "R25"]
mode, out = sys.argv[1], Path(sys.argv[2])
clean, lang_of = production_helpers()
cases = {c["id"]: c for c in load_cases()}
from faster_whisper import WhisperModel
from speech_qwen_decoder import SpeechQwenDecoder
whisper = WhisperModel(str(ROOT / "Whisper_Models/faster-whisper-medium"), device="cuda", compute_type="float16",
                       num_workers=1, local_files_only=True)
kw = dict(model_path=MODEL, n_ctx=8192, n_batch=512, n_ubatch=512, flash_attn=False)
if mode in "BC":
    from lora_classifier import LoraIntentClassifier
    clf = LoraIntentClassifier(**kw, lora_path=str(ROOT / "finetune/adapters/qwen35_2b_intent_lora_v2_f16.gguf"))
else:
    from llm_intent_classifier import LLMIntentClassifier
    clf = LLMIntentClassifier(**kw)
dec = SpeechQwenDecoder()
dec.transcribe(whisper, clf.llm, cases["T001"]["wav"], max_new_tokens=64)
res = {i: [] for i in IDS}
for rep in range(5):
    for i in IDS:
        t = (dec.transcribe(whisper, clf.llm, cases[i]["wav"], max_new_tokens=64) or "").strip()
        res[i].append(t)
        if mode in "CD":
            q = clean(t)
            try:
                clf.classify(q, source_language=lang_of(q, None))
            except Exception:  # noqa: BLE001
                pass
        print(mode, rep, i, t, flush=True)
summary = {i: len(set(v)) for i, v in res.items()}
out.write_text(json.dumps({"mode": mode, "distinct_per_file": summary, "runs": res}, ensure_ascii=False, indent=1))
print(mode, "distinct transcripts per file:", summary, flush=True)
