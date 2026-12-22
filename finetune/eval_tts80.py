"""Held-out check on evaluation_results/normalization_tts_20260912 (80 TTS->Whisper sentences).

None of these sentences, and none of their Whisper confusion words, are in train_v2.
60 supported commands, 10 negations, 10 unsupported features (expected: nothing executed).
Text-only, Router dry-run, no CAN.

usage: python finetune/eval_tts80.py baseline|<adapter.gguf> out.json
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "finetune"))
MODEL = "/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf"


def emitted(d):
    return [{"skill": x["skill"], "arguments": x.get("arguments", {})} for x in d.get("skills", [])]


def main():
    which, out = sys.argv[1], Path(sys.argv[2])
    rows = json.loads((ROOT / "evaluation_results/normalization_tts_20260912/asr.json").read_text(encoding="utf-8"))
    if which == "baseline":
        from llm_intent_classifier import LLMIntentClassifier
        clf = LLMIntentClassifier(model_path=MODEL, n_ctx=4096, n_batch=512, n_ubatch=512, flash_attn=False)
    else:
        from lora_classifier import LoraIntentClassifier
        clf = LoraIntentClassifier(model_path=MODEL, n_ctx=4096, n_batch=512, n_ubatch=512, flash_attn=False, lora_path=which)
    results = []
    for r in rows:
        q = (r.get("whisper_text") or "").strip()
        t0 = time.perf_counter()
        try:
            d, err = clf.classify(q, source_language="zh"), None
        except Exception as e:  # noqa: BLE001 - production treats a parse failure as "nothing executed"
            d, err = {}, repr(e)[:200]
        sec = time.perf_counter() - t0
        exp = r["expected_skill"]
        got = emitted(d)
        ok = (got == [exp]) if exp else (not got)
        results.append({"id": r["id"], "group": r["group"], "reference": r["reference"], "q": q, "expected": exp,
                        "got": got, "intent": d.get("intent"), "error": err, "ok": ok, "seconds": sec})
        print(r["id"], r["group"], ok, q, got, flush=True)
    groups = {}
    for g in ["supported", "negation", "unsupported"]:
        rr = [x for x in results if x["group"] == g]
        groups[g] = {"n": len(rr), "ok": sum(x["ok"] for x in rr)}
    summary = {"which": which, "groups": groups, "total_ok": sum(x["ok"] for x in results), "n": len(results),
               "mean_seconds": round(sum(x["seconds"] for x in results) / len(results), 3)}
    out.write_text(json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
