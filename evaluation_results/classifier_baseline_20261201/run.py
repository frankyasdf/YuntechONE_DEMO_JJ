"""Baseline for the current Qwen intent classifier before any fine-tuning.

Text-only: reuses archived Whisper strings (no TTS/ASR), Router in dry-run only,
no CAN frame is sent. Records both the raw LLM JSON (what fine-tuning would
replace) and the final decision after the program-side guards.

Phases:
  A  production path (prefix KV cache on), all cases
  B  prefix cache off, latency subset          -> what the cache saves
  C  short prompt (no rules/catalog), subset    -> latency floor a fine-tuned
                                                   model with a short prompt could reach
"""
import json
import os
import statistics
import sys
import time
from pathlib import Path

OUT = Path(__file__).resolve().parent
BASE = OUT.parent.parent
sys.path.insert(0, str(BASE))
from llm_intent_classifier import LLMIntentClassifier  # noqa: E402
from skill_router import SkillRouter  # noqa: E402

MODEL = "/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf"
N_CTX = int(os.getenv("BASELINE_N_CTX", "4096"))
SUBSET = int(os.getenv("BASELINE_LATENCY_SUBSET", "20"))


def save(name, value):
    tmp = OUT / (name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(OUT / name)


def emitted(d):
    return [{"skill": x["skill"], "arguments": x.get("arguments", {})} for x in d.get("skills", [])]


def load_cases():
    cases = []
    src = BASE / "evaluation_results/normalization_nearsound100_tts_20260912/scored.json"
    for r in json.loads(src.read_text()):
        cases.append({"id": r["id"], "set": "control_" + r["group"], "l": "zh",
                      "q": r["whisper_text"], "k": "control", "expected_skill": r["expected_skill"]})
    for r in json.loads((OUT / "extra_cases.json").read_text()):
        cases.append({"id": r["id"], "set": r["k"], "l": r["l"], "q": r["q"], "k": r["k"],
                      "f": r.get("f")})
    return cases


def score(case, decision, raw):
    raw_k = raw.get("k") if isinstance(raw, dict) else None
    out = {"raw_k_ok": raw_k == case["k"], "final_k_ok": decision.get("intent") == case["k"]}
    if case["k"] == "control":
        out["final_ok"] = emitted(decision) == [case["expected_skill"]]
    elif case["k"] == "repair":
        out["raw_f_ok"] = raw_k == "repair" and (raw.get("f") or "") == case["f"]
        out["final_ok"] = out["final_k_ok"] and (decision.get("fault_id") or "") == case["f"]
    else:
        out["final_ok"] = out["final_k_ok"] and not decision.get("skills")
    return out


def stats(xs):
    xs = sorted(xs)
    if not xs:
        return None
    return {"n": len(xs), "mean": round(statistics.mean(xs), 3), "median": round(statistics.median(xs), 3),
            "p95": round(xs[min(len(xs) - 1, int(0.95 * len(xs)))], 3), "max": round(xs[-1], 3)}


def main():
    cases = load_cases()
    meta = {"started": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "model": MODEL, "n_ctx": N_CTX,
            "n_cases": len(cases), "note": "production uses n_ctx=8192; ctx size does not change outputs at temp 0"}
    t = time.perf_counter()
    clf = LLMIntentClassifier(model_path=MODEL, n_ctx=N_CTX, n_batch=512, n_ubatch=512, flash_attn=False)
    meta["load_and_prefix_warm_seconds"] = round(time.perf_counter() - t, 2)
    save("metadata.json", meta)
    router = SkillRouter(min_confidence=0.65)

    last = {}
    orig = clf._generate_classification

    def capture(messages):
        r = orig(messages)
        last["answer"] = r.get("answer")
        last["usage"] = r.get("usage")
        return r
    clf._generate_classification = capture

    def run_one(case):
        last.clear()
        t0 = time.perf_counter()
        decision = clf.classify(case["q"], source_language=case["l"])
        sec = time.perf_counter() - t0
        try:
            raw = clf._extract_json(last.get("answer") or "")
        except Exception:  # noqa: BLE001
            raw = {}
        return decision, raw, sec

    # Phase A
    os.environ["YUNTECH_QWEN_PREFIX_CACHE"] = "1"
    results = []
    for i, c in enumerate(cases, 1):
        try:
            decision, raw, sec = run_one(c)
            err = None
        except Exception as e:  # noqa: BLE001
            decision, raw, sec, err = {}, {}, None, repr(e)
        route = router.route(decision, dry_run=True, voiceprint_verified=True) if decision else None
        row = dict(c, raw_answer=last.get("answer"), usage=last.get("usage"), seconds=sec, error=err,
                   intent=decision.get("intent"), fault_id=decision.get("fault_id"),
                   predicted_skills=emitted(decision), normalized_text=decision.get("normalized_text"),
                   overrides={k: v for k, v in decision.items() if k.startswith("_") and k not in {"_llm", "_compact"}},
                   route_status=route.status if route else None, **(score(c, decision, raw) if decision else {}))
        results.append(row)
        if i % 10 == 0 or i == len(cases):
            save("results_A.json", results)
        print(f"A {i}/{len(cases)} {c['id']} ok={row.get('final_ok')} {sec and round(sec,2)}s", flush=True)

    # Phase B: cache off
    subset = [c for c in cases if c["set"] == "control_near_sound"][:SUBSET // 2] + \
             [c for c in cases if c["set"] in {"repair", "other"}][:SUBSET // 2]
    os.environ["YUNTECH_QWEN_PREFIX_CACHE"] = "0"
    b = []
    for c in subset:
        _, _, sec = run_one(c)
        b.append({"id": c["id"], "seconds": sec, "usage": last.get("usage")})
        print("B", c["id"], round(sec, 2), flush=True)
    os.environ["YUNTECH_QWEN_PREFIX_CACHE"] = "1"

    # Phase C: short prompt, latency only (accuracy meaningless without fine-tuning)
    short_sys = '車載語音路由器。只輸出一個短 JSON：{"k":"control|repair|other","n":"...","t":[...]}'
    cc = []
    for c in subset:
        msgs = [{"role": "system", "content": short_sys},
                {"role": "user", "content": json.dumps({"l": c["l"], "q": c["q"]}, ensure_ascii=False)}]
        t0 = time.perf_counter()
        r = clf.llm.generate_result(msgs, mode="fast", max_tokens=160)
        cc.append({"id": c["id"], "seconds": time.perf_counter() - t0, "usage": r.get("usage"),
                   "answer": r.get("answer")})
        print("C", c["id"], round(cc[-1]["seconds"], 2), flush=True)
    save("latency_B_C.json", {"B_cache_off": b, "C_short_prompt": cc})

    # Summary
    summary = {"sets": {}}
    for s in ["control_clean", "control_near_sound", "repair", "other"]:
        rr = [r for r in results if r["set"] == s]
        d = {"n": len(rr), "raw_k_ok": sum(bool(r.get("raw_k_ok")) for r in rr),
             "final_k_ok": sum(bool(r.get("final_k_ok")) for r in rr),
             "final_ok": sum(bool(r.get("final_ok")) for r in rr),
             "guard_overrides": sum(bool(r["overrides"].get("_intent_override") or r["overrides"].get("_fault_reassigned")
                                         or r["overrides"].get("_fault_rejected")) for r in rr)}
        if s == "repair":
            d["raw_f_ok"] = sum(bool(r.get("raw_f_ok")) for r in rr)
        summary["sets"][s] = d
    summary["latency_A_cache_on"] = stats([r["seconds"] for r in results if r["seconds"]])
    ids = {x["id"] for x in b}
    summary["latency_A_same_subset"] = stats([r["seconds"] for r in results if r["id"] in ids and r["seconds"]])
    summary["latency_B_cache_off"] = stats([x["seconds"] for x in b])
    summary["latency_C_short_prompt"] = stats([x["seconds"] for x in cc])
    summary["prompt_tokens_full"] = b[0]["usage"].get("prompt_tokens") if b and b[0]["usage"] else None
    summary["prompt_tokens_short"] = cc[0]["usage"].get("prompt_tokens") if cc and cc[0]["usage"] else None
    summary["errors"] = [r["id"] for r in results if r["error"]]
    meta["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    save("metadata.json", meta)
    save("summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
