#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Same RAGAS-style evaluation as rag_quality_eval.py, but exercising the NEW
line-level citation + post-generation validation path added to app.py
(AppRuntime.prepare_stream + validate_citations), instead of the old
RAGChatEngine.chat() generic path. Run on the same 30 questions for a direct
before/after comparison of faithfulness.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, "/home/nvidia/Unlimited-OCR")

import app as appmod
from rag_quality_eval import load_questions, judge_score

SOURCE_FILE = "故障查修.pdf"
MODEL_PATH = "/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf"


def evaluate_one(runtime: "appmod.AppRuntime", q: dict) -> dict:
    question = q["question"]
    target = q["target"]

    prepared = runtime.prepare_stream(question=question, history=[], source_file=SOURCE_FILE)
    results = list((prepared.get("retrieval") or {}).get("results") or [])[:6]
    context_text = "\n".join(str(r.get("content") or "") for r in results)
    context_recall = 1.0 if target in context_text else 0.0

    if prepared["status"] != "ok":
        appropriate_refusal = 1.0 if context_recall == 0.0 else 0.0
        return {
            "question": question, "tier": q["tier"], "target": target,
            "status": prepared["status"], "answer": "(insufficient_context)",
            "is_refusal": True, "citation_rejected": False,
            "appropriate_refusal": appropriate_refusal,
            "faithfulness": None, "answer_relevancy": None, "context_recall": context_recall,
            "notes": "declined before generation",
            "retry_count": 0,
        }

    result = runtime.llm.generate_result(prepared["messages"], mode="fast", max_tokens=400)
    answer = str(result.get("answer") or "")

    citation_ok, invalid_ids = appmod.validate_citations(
        answer, prepared.get("valid_citation_ids") or set()
    )

    # Mirrors the retry now built into app.py's chat_submit: citation format
    # compliance is sampling-dependent (~40% per try at temperature 0.7), so
    # retry a couple of times before giving up on an otherwise-fine answer.
    retry_count = 0
    while not citation_ok and retry_count < 2:
        retry_count += 1
        result = runtime.llm.generate_result(prepared["messages"], mode="fast", max_tokens=400)
        answer = str(result.get("answer") or "")
        citation_ok, invalid_ids = appmod.validate_citations(
            answer, prepared.get("valid_citation_ids") or set()
        )

    if not citation_ok:
        # Mirrors app.py's real behaviour: reject the ungrounded answer and
        # fall back to verbatim source text instead of showing it.
        return {
            "question": question, "tier": q["tier"], "target": target,
            "status": "ok", "answer": answer[:300],
            "is_refusal": False, "citation_rejected": True,
            "appropriate_refusal": None,
            "faithfulness": None, "answer_relevancy": None, "context_recall": context_recall,
            "notes": f"citation validation failed after {retry_count} retries, "
                     f"invalid_ids={invalid_ids}; fell back to raw excerpt",
            "retry_count": retry_count,
        }

    if appmod._INSUFFICIENT_PHRASE in answer:
        appropriate_refusal = 1.0 if context_recall == 0.0 else 0.0
        return {
            "question": question, "tier": q["tier"], "target": target,
            "status": "ok", "answer": answer[:300],
            "is_refusal": True, "citation_rejected": False,
            "appropriate_refusal": appropriate_refusal,
            "faithfulness": None, "answer_relevancy": None, "context_recall": context_recall,
            "notes": "model declined after generation (insufficient content)",
            "retry_count": retry_count,
        }

    faithfulness, faith_reason = judge_score(
        runtime.llm,
        f"來源段落：\n{context_text[:2000]}\n\n系統答案：\n{answer[:800]}\n\n"
        "系統答案裡的每個事實陳述，是否都能在來源段落找到依據，沒有捏造或超出段落範圍的內容？"
        "完全有根據輸出 SCORE: 1，部分捏造輸出 SCORE: 0.5，大部分捏造輸出 SCORE: 0。"
        "再另起一行 REASON: 簡短理由。",
    )
    relevancy, rel_reason = judge_score(
        runtime.llm,
        f"使用者問題：{question}\n\n系統答案：\n{answer[:800]}\n\n"
        "這是車輛維修手冊問答，答案通常是條列式檢修步驟，這種形式正常且正確，不算答非所問。"
        "請只判斷：這些檢修步驟的主題，是不是針對使用者問的這個故障/問題？"
        "主題對得上輸出 SCORE: 1，主題對不上輸出 SCORE: 0。再另起一行 REASON: 簡短理由。",
    )

    return {
        "question": question, "tier": q["tier"], "target": target,
        "status": "ok", "answer": answer[:300],
        "is_refusal": False, "citation_rejected": False,
        "appropriate_refusal": None,
        "faithfulness": faithfulness, "answer_relevancy": relevancy, "context_recall": context_recall,
        "notes": f"faith: {faith_reason} | relevancy: {rel_reason}",
        "retry_count": retry_count,
    }


def main():
    n_easy = int(sys.argv[1]) if len(sys.argv) > 1 else 15
    n_hard = int(sys.argv[2]) if len(sys.argv) > 2 else 15
    min_rerank_score = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0072
    questions = load_questions(n_easy, n_hard)
    print(f"Evaluating {len(questions)} questions with GROUNDED+VALIDATED pipeline, "
          f"min_rerank_score={min_rerank_score}", flush=True)

    runtime = appmod.AppRuntime(
        model_path=Path(MODEL_PATH), n_ctx=8192, n_batch=256, rag_context_chars=7000,
        reranker_device="auto", min_rerank_score=min_rerank_score, stream_char_delay=0.0,
        ocr_timeout=1800, index_batch_size=4, verbose_llama=False,
    )
    runtime.ensure_loaded()

    records = []
    for i, q in enumerate(questions, 1):
        t0 = time.time()
        rec = evaluate_one(runtime, q)
        records.append(rec)
        print(f"[{i}/{len(questions)}] ({time.time()-t0:.1f}s) {q['question'][:30]!r} "
              f"faith={rec['faithfulness']} relevancy={rec['answer_relevancy']} "
              f"citation_rejected={rec['citation_rejected']} refusal={rec['is_refusal']} "
              f"status={rec['status']}", flush=True)

    out = Path("/home/nvidia/Unlimited-OCR/rag_quality_eval_result_grounded.json")
    out.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

    def avg(key):
        vals = [r[key] for r in records if r[key] is not None]
        return sum(vals) / len(vals) if vals else None

    n_answered = sum(1 for r in records if not r["is_refusal"] and not r["citation_rejected"])
    n_refusals = sum(1 for r in records if r["is_refusal"])
    n_rejected = sum(1 for r in records if r["citation_rejected"])

    print("\n===== SUMMARY (grounded + validated pipeline) =====")
    print("n =", len(records))
    print(f"faithfulness       : {avg('faithfulness')} (n={n_answered})")
    print(f"answer_relevancy   : {avg('answer_relevancy')} (n={n_answered})")
    print(f"context_recall     : {avg('context_recall')}")
    print(f"appropriate_refusal: {avg('appropriate_refusal')} (n={n_refusals})")
    print(f"refusal rate       : {n_refusals}/{len(records)}")
    print(f"citation_rejected  : {n_rejected}/{len(records)} "
          f"(answers caught and swapped for raw excerpt instead of shown)")
    n_needed_retry = sum(1 for r in records if r.get("retry_count", 0) > 0)
    n_saved_by_retry = sum(
        1 for r in records if r.get("retry_count", 0) > 0 and not r["citation_rejected"]
    )
    print(f"needed >=1 retry   : {n_needed_retry}/{len(records)}, "
          f"of which recovered by retry: {n_saved_by_retry}")
    print("saved:", out)


if __name__ == "__main__":
    main()
