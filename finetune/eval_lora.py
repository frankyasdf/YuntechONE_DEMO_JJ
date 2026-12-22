"""Evaluate the LoRA classifier on the same 260 cases as the 2026-12-01 baseline.

Text-only, Router dry-run, no CAN. Also checks that the base model (adapter
cleared) still answers identically to before, i.e. WTL/chat are unaffected.

usage: python finetune/eval_lora.py path/to/adapter.gguf [out_dir]
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evaluation_results/classifier_baseline_20261201"))
import run as baseline  # noqa: E402  (load_cases, score, stats, emitted)
from skill_router import SkillRouter  # noqa: E402

from lora_classifier import LoraIntentClassifier  # noqa: E402

MODEL = baseline.MODEL


def main():
    adapter = Path(sys.argv[1]).resolve()
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "evaluation_results" / ("classifier_lora_" + time.strftime("%Y%m%d"))
    out.mkdir(parents=True, exist_ok=True)

    def save(name, value):
        (out / name).write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")

    cases = baseline.load_cases()
    clf = LoraIntentClassifier(model_path=MODEL, n_ctx=4096, n_batch=512, n_ubatch=512, flash_attn=False, lora_path=adapter)
    router = SkillRouter(min_confidence=0.65)

    # Base model must be untouched when the adapter is cleared (WTL / chat path).
    probe = [{"role": "user", "content": "用一句話介紹雲林。"}]
    base_before = clf.llm.generate_result(probe, mode="fast", max_tokens=40)["answer"]

    last = {}
    orig = clf._generate_classification

    def capture(messages):
        r = orig(messages)
        last["answer"], last["usage"] = r.get("answer"), r.get("usage")
        return r
    clf._generate_classification = capture

    results = []
    for i, c in enumerate(cases, 1):
        last.clear()
        t0 = time.perf_counter()
        try:
            decision, err = clf.classify(c["q"], source_language=c["l"]), None
        except Exception as e:  # noqa: BLE001
            decision, err = {}, repr(e)
        sec = time.perf_counter() - t0
        try:
            raw = clf._extract_json(last.get("answer") or "")
        except Exception:  # noqa: BLE001
            raw = {}
        route = router.route(decision, dry_run=True, voiceprint_verified=True) if decision else None
        results.append(dict(c, raw_answer=last.get("answer"), usage=last.get("usage"), seconds=sec, error=err,
                            intent=decision.get("intent"), fault_id=decision.get("fault_id"),
                            predicted_skills=baseline.emitted(decision), normalized_text=decision.get("normalized_text"),
                            overrides={k: v for k, v in decision.items() if k.startswith("_") and k not in {"_llm", "_compact"}},
                            route_status=route.status if route else None, **(baseline.score(c, decision, raw) if decision else {})))
        print(f"{i}/{len(cases)} {c['id']} ok={results[-1].get('final_ok')} {sec:.2f}s", flush=True)
    save("results.json", results)

    base_after = clf.llm.generate_result(probe, mode="fast", max_tokens=40)["answer"]

    old = {r["id"]: r for r in json.loads((ROOT / "evaluation_results/classifier_baseline_20261201/results_A.json").read_text())}
    summary = {"adapter": str(adapter), "sets": {}}
    for s in ["control_clean", "control_near_sound", "repair", "other"]:
        rr = [r for r in results if r["set"] == s]
        d = {"n": len(rr),
             "baseline_final_ok": sum(bool(old[r["id"]].get("final_ok")) for r in rr),
             "lora_final_ok": sum(bool(r.get("final_ok")) for r in rr),
             "lora_raw_k_ok": sum(bool(r.get("raw_k_ok")) for r in rr),
             "fixed": [r["id"] for r in rr if r.get("final_ok") and not old[r["id"]].get("final_ok")],
             "broken": [r["id"] for r in rr if not r.get("final_ok") and old[r["id"]].get("final_ok")]}
        if s == "repair":
            d["lora_raw_f_ok"] = sum(bool(r.get("raw_f_ok")) for r in rr)
        summary["sets"][s] = d
    summary["total"] = {"baseline": sum(bool(r.get("final_ok")) for r in old.values()),
                        "lora": sum(bool(r.get("final_ok")) for r in results), "n": len(results)}
    summary["latency_lora"] = baseline.stats([r["seconds"] for r in results])
    summary["latency_baseline_A"] = baseline.stats([r["seconds"] for r in old.values() if r["seconds"]])
    summary["prompt_tokens"] = results[0]["usage"].get("prompt_tokens") if results[0].get("usage") else None
    summary["base_model_unchanged"] = base_before == base_after
    summary["base_probe"] = [base_before, base_after]
    summary["errors"] = [r["id"] for r in results if r["error"]]
    save("summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
