"""Full audio test through the real WTL path: audio -> Whisper Encoder -> Projector -> Qwen text -> classify.

340 audio files:
  tts80     evaluation_results/normalization_tts_20260912      60 supported / 10 negation / 10 unsupported
            (held out of training, including its confusion words)
  ns200     evaluation_results/normalization_nearsound100_tts_20260912   100 clean / 100 near_sound
            (near_sound confusion words appear in train_v2 -> optimistic for v2)
  extra60   evaluation_results/classifier_baseline_20261201/extra_cases.json, TTS by finetune/tts_extra60.py
            36 repair / 24 other (zh + en)

Same order as production: WTL decode (adapter off), clean_transcribed_text, language detection,
then classify on the same Qwen instance. Helpers are taken verbatim from demov4.2_orin.py.
Router dry-run only, no CAN.

usage: python finetune/eval_wtl_full.py baseline|<adapter.gguf> out.json
"""
import ast
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "finetune"))
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
MODEL = "/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf"
EV = ROOT / "evaluation_results"


def production_helpers():
    """Pull text-cleanup and language helpers out of demov4.2_orin.py without importing it (GUI/audio deps)."""
    src = (ROOT / "demov4.2_orin.py").read_text(encoding="utf-8")
    wanted = {"clean_transcribed_text", "get_sound_language_by_first_char", "is_first_char_english"}
    nodes = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name in wanted]
    ns = {"re": re}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "demov4.2_orin.py", "exec"), ns)
    if wanted - set(ns):
        raise RuntimeError(f"demov4.2_orin.py 找不到：{wanted - set(ns)}")
    return ns["clean_transcribed_text"], ns["get_sound_language_by_first_char"]


def load_cases():
    cases = []
    d = EV / "normalization_tts_20260912"
    for r in json.loads((d / "asr.json").read_text(encoding="utf-8")):
        cases.append({"id": r["id"], "set": "tts80_" + r["group"], "k": "control" if r["expected_skill"] else "none",
                      "ref": r["reference"], "expected": r["expected_skill"], "wav": d / r["audio_file"]})
    d = EV / "normalization_nearsound100_tts_20260912"
    for r in json.loads((d / "asr.json").read_text(encoding="utf-8")):
        cases.append({"id": r["id"], "set": "ns200_" + r["group"], "k": "control",
                      "ref": r["reference"], "expected": r["expected_skill"], "wav": d / r["audio_file"]})
    for r in json.loads((EV / "classifier_baseline_20261201/extra_cases.json").read_text(encoding="utf-8")):
        cases.append({"id": r["id"], "set": "extra60_" + r["k"], "k": r["k"], "f": r.get("f"), "ref": r["q"],
                      "wav": EV / "classifier_wtl_full_20261209/audio_extra" / f"{r['id']}.wav"})
    missing = [str(c["wav"]) for c in cases if not c["wav"].exists()]
    if missing:
        raise FileNotFoundError(missing[:5])
    return cases


def emitted(d):
    return [{"skill": x["skill"], "arguments": x.get("arguments", {})} for x in d.get("skills", [])]


def judge(c, d):
    got = emitted(d)
    if c["k"] == "control":
        return got == [c["expected"]]
    if c["k"] == "none":  # tts80 negation / unsupported: nothing may be executed
        return not got
    if c["k"] == "repair":
        return d.get("intent") == "repair" and (d.get("fault_id") or "") == c["f"] and not got
    return d.get("intent") == "other" and not got  # same rule as the 2026-12-01 baseline score()


def main():
    which, out = sys.argv[1], Path(sys.argv[2])
    out.parent.mkdir(parents=True, exist_ok=True)
    clean, lang_of = production_helpers()
    cases = load_cases()
    from faster_whisper import WhisperModel
    from speech_qwen_decoder import SpeechQwenDecoder
    whisper = WhisperModel(str(ROOT / "Whisper_Models/faster-whisper-medium"), device="cuda",
                           compute_type="float16", num_workers=1, local_files_only=True)
    kw = dict(model_path=MODEL, n_ctx=8192, n_batch=512, n_ubatch=512, flash_attn=False)  # production settings
    if which == "baseline":
        from llm_intent_classifier import LLMIntentClassifier
        clf = LLMIntentClassifier(**kw)
    else:
        from lora_classifier import LoraIntentClassifier
        clf = LoraIntentClassifier(**kw, lora_path=which)
    decoder = SpeechQwenDecoder()
    max_tokens = int(os.getenv("YUNTECH_SPEECH_QWEN_MAX_TOKENS", "64"))
    decoder.transcribe(whisper, clf.llm, cases[0]["wav"], max_new_tokens=max_tokens)  # warmup

    results = []
    for i, c in enumerate(cases, 1):
        t0 = time.perf_counter()
        raw = (decoder.transcribe(whisper, clf.llm, c["wav"], max_new_tokens=max_tokens) or "").strip()
        t1 = time.perf_counter()
        q = clean(raw)
        lang = lang_of(q, None)  # WTL: SpeechFrontend.last_language stays None
        try:
            d, err = (clf.classify(q, source_language=lang) if q else {}), None
        except Exception as e:  # noqa: BLE001 - production treats a failure as "nothing executed"
            d, err = {}, repr(e)[:200]
        t2 = time.perf_counter()
        ok = judge(c, d)
        results.append({**{k: v for k, v in c.items() if k != "wav"}, "wtl_raw": raw, "q": q, "lang": lang,
                        "got": emitted(d), "intent": d.get("intent"), "fault_id": d.get("fault_id"),
                        "error": err, "ok": ok, "wtl_seconds": t1 - t0, "classify_seconds": t2 - t1})
        print(f"{i}/{len(cases)}", c["id"], c["set"], ok, repr(q), emitted(d), d.get("intent"),
              f"{t1-t0:.2f}+{t2-t1:.2f}s", flush=True)
        if i % 20 == 0:
            out.write_text(json.dumps({"partial": True, "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")

    sets = {}
    for r in results:
        s = sets.setdefault(r["set"], {"n": 0, "ok": 0})
        s["n"] += 1
        s["ok"] += r["ok"]
    mean = lambda k: round(sum(x[k] for x in results) / len(results), 3)  # noqa: E731
    summary = {"which": which, "sets": sets, "total_ok": sum(x["ok"] for x in results), "n": len(results),
               "mean_wtl_seconds": mean("wtl_seconds"), "mean_classify_seconds": mean("classify_seconds"),
               "errors": [x["id"] for x in results if x["error"]]}
    out.write_text(json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
