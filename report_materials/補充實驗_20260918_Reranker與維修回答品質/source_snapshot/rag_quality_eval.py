#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lightweight RAGAS-style quality evaluation for the Unlimited-OCR RAG system,
using the project's own local Qwen GGUF as the judge instead of the `ragas`
package (which has a broken import chain in this environment and would pull
in a heavy, unrelated Google Cloud dependency tree to work around it).

Metrics (0-1 each), computed per question:
    - faithfulness:      is every claim in the answer actually supported by
                          the retrieved source context (no fabrication)?
    - answer_relevancy:  does the answer actually address the question asked?
    - context_precision: fraction of retrieved chunks that are relevant
    - context_recall:    does the retrieved context contain the known
                          correct section (using each question's "target")?

This maps to datta.txt's "維修回答品質" row: 答案正確率(≈faithfulness+relevancy),
來源支持率(≈faithfulness), 跨章混接及適當拒答率(qualitative, see notes printed
per question).
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, "/home/nvidia/Unlimited-OCR")

from rag_chat_engine import RAGChatEngine, RAGEngineSettings
from local_llm import LocalQwenLLM, resolve_model_path, GenerationSettings

SOURCE_FILE = "故障查修.pdf"
MODEL_PATH = "/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf"


def load_questions(n_easy: int, n_hard: int) -> list[dict]:
    easy = json.loads(Path("/home/nvidia/Unlimited-OCR/rag_benchmark_questions_50.json").read_text(encoding="utf-8"))
    hard = json.loads(Path("/home/nvidia/Unlimited-OCR/rag_benchmark_questions_hard.json").read_text(encoding="utf-8"))
    step_e = max(1, len(easy) // n_easy)
    step_h = max(1, len(hard) // n_hard)
    selected = [dict(q, tier="easy") for q in easy[::step_e][:n_easy]]
    selected += [dict(q, tier="hard") for q in hard[::step_h][:n_hard]]
    return selected


def judge_score(llm: LocalQwenLLM, prompt: str) -> tuple[float, str]:
    """Ask the judge for `SCORE: <0-1>` on its own line plus a one-line reason."""
    messages = [
        {"role": "system", "content": "你是嚴格的評分者。只依照指示輸出格式，不要多寫其他內容。"},
        {"role": "user", "content": prompt},
    ]
    result = llm.generate_result(messages, mode="fast", max_tokens=120)
    text = str(result.get("answer") or "").strip()
    m = re.search(r"SCORE:\s*([01](?:\.\d+)?)", text)
    score = float(m.group(1)) if m else 0.0
    reason_m = re.search(r"REASON:\s*(.+)", text, re.S)
    reason = reason_m.group(1).strip().splitlines()[0] if reason_m else text[:80]
    return score, reason


def evaluate_one(engine: RAGChatEngine, llm: LocalQwenLLM, q: dict) -> dict:
    question = q["question"]
    target = q["target"]

    retrieval = engine.retrieve(question, source_file=SOURCE_FILE)
    status = retrieval.get("status")
    results = list(retrieval.get("results") or [])[:6]

    # context recall: does the known-correct target text actually appear
    # somewhere in what was retrieved?
    context_text = "\n".join(str(r.get("content") or "") for r in results)
    context_recall = 1.0 if target in context_text else 0.0

    if status != "ok" or not results:
        # Declined before generation even ran. Appropriate only if the
        # correct content genuinely wasn't retrieved (context_recall == 0);
        # if it WAS retrieved but the score gate still blocked it, that's an
        # inappropriate refusal (good context wasted).
        appropriate_refusal = 1.0 if context_recall == 0.0 else 0.0
        return {
            "question": question, "tier": q["tier"], "target": target,
            "status": status, "answer": "(insufficient_context - no answer generated)",
            "is_refusal": True, "appropriate_refusal": appropriate_refusal,
            "faithfulness": None, "answer_relevancy": None,
            "context_precision": None, "context_recall": context_recall,
            "notes": "declined before generation (retrieval score below threshold)",
        }

    def generate_fn(messages):
        r = llm.generate_result(messages, mode="fast", max_tokens=400)
        return str(r.get("answer") or "")

    chat_result = engine.chat(question, generate_fn, source_file=SOURCE_FILE)
    answer = chat_result["answer"]

    # context precision: judge each retrieved chunk's relevance individually
    relevant = 0
    for r in results:
        content = str(r.get("content") or "")[:300]
        score, _ = judge_score(
            llm,
            f"問題：{question}\n\n段落：{content}\n\n"
            "這個段落內容跟問題是否直接相關？相關輸出 SCORE: 1，不相關輸出 SCORE: 0。"
            "再另起一行 REASON: 簡短理由。",
        )
        relevant += int(score >= 0.5)
    context_precision = relevant / len(results)

    # Classify first: is this a genuine answer, or the model itself declining
    # ("document doesn't cover this")? A correct decline is not "off topic" -
    # it needs its own appropriate-refusal check, not a relevancy penalty.
    refusal_score, refusal_reason = judge_score(
        llm,
        f"系統答案：\n{answer[:800]}\n\n"
        "這個答案是不是在說「文件沒有提供/找不到這個故障的對應資訊」這種拒答，"
        "而不是真的給出查修步驟、故障原因或結論？"
        "是拒答輸出 SCORE: 1，是有給出實際查修內容輸出 SCORE: 0。"
        "再另起一行 REASON: 簡短理由。",
    )
    is_refusal = refusal_score >= 0.5

    if is_refusal:
        # Appropriate only if the correct content genuinely wasn't retrieved.
        appropriate_refusal = 1.0 if context_recall == 0.0 else 0.0
        return {
            "question": question, "tier": q["tier"], "target": target,
            "status": status, "answer": answer[:300],
            "is_refusal": True, "appropriate_refusal": appropriate_refusal,
            "faithfulness": None, "answer_relevancy": None,
            "context_precision": context_precision, "context_recall": context_recall,
            "notes": f"model declined after generation: {refusal_reason}",
        }

    faithfulness, faith_reason = judge_score(
        llm,
        f"來源段落：\n{context_text[:2000]}\n\n系統答案：\n{answer[:800]}\n\n"
        "系統答案裡的每個事實陳述，是否都能在來源段落找到依據，沒有捏造或超出段落範圍的內容？"
        "完全有根據輸出 SCORE: 1，部分捏造輸出 SCORE: 0.5，大部分捏造輸出 SCORE: 0。"
        "再另起一行 REASON: 簡短理由。",
    )

    relevancy, rel_reason = judge_score(
        llm,
        f"使用者問題：{question}\n\n系統答案：\n{answer[:800]}\n\n"
        "這是車輛維修手冊問答，答案通常是條列式檢修步驟，不是一句話直接講原因，"
        "這種條列步驟形式是正常且正確的回答方式，不算答非所問。"
        "請只判斷：這些檢修步驟的主題，是不是針對使用者問的這個故障/問題（同一個零件、同一種現象）？"
        "如果答案在講別的零件或別的故障，才算答非所問。"
        "主題對得上輸出 SCORE: 1，主題對不上輸出 SCORE: 0。"
        "再另起一行 REASON: 簡短理由。",
    )

    return {
        "question": question, "tier": q["tier"], "target": target,
        "status": status, "answer": answer[:300],
        "is_refusal": False, "appropriate_refusal": None,
        "faithfulness": faithfulness, "answer_relevancy": relevancy,
        "context_precision": context_precision, "context_recall": context_recall,
        "notes": f"faith: {faith_reason} | relevancy: {rel_reason}",
    }


def main():
    n_easy = int(sys.argv[1]) if len(sys.argv) > 1 else 15
    n_hard = int(sys.argv[2]) if len(sys.argv) > 2 else 15
    min_rerank_score = float(sys.argv[3]) if len(sys.argv) > 3 else 0.25
    out_suffix = sys.argv[4] if len(sys.argv) > 4 else ""
    questions = load_questions(n_easy, n_hard)
    print(f"Evaluating {len(questions)} questions ({n_easy} easy + {n_hard} hard), "
          f"min_rerank_score={min_rerank_score}", flush=True)

    engine = RAGChatEngine(settings=RAGEngineSettings(
        vector_dir=Path("/home/nvidia/Unlimited-OCR/flash/vector"),
        source_file=SOURCE_FILE,
        min_rerank_score=min_rerank_score,
    ))
    llm = LocalQwenLLM(
        resolve_model_path(MODEL_PATH), n_ctx=4096, n_batch=256, n_gpu_layers=-1,
        flash_attn=True, default_mode="fast",
        generation=GenerationSettings(fast_max_tokens=400, fast_temperature=0.0,
                                       fast_top_p=1.0, fast_top_k=1, fast_min_p=0.0,
                                       fast_presence_penalty=0.0, fast_repeat_penalty=1.0),
        verbose=False,
    )

    records = []
    for i, q in enumerate(questions, 1):
        t0 = time.time()
        rec = evaluate_one(engine, llm, q)
        records.append(rec)
        print(f"[{i}/{len(questions)}] ({time.time()-t0:.1f}s) {q['question'][:30]!r} "
              f"faith={rec['faithfulness']} relevancy={rec['answer_relevancy']} "
              f"ctx_prec={rec['context_precision']} ctx_recall={rec['context_recall']} "
              f"refusal={rec['is_refusal']} appropriate_refusal={rec['appropriate_refusal']} "
              f"status={rec['status']}", flush=True)

    out = Path(f"/home/nvidia/Unlimited-OCR/rag_quality_eval_result{out_suffix}.json")
    out.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

    def avg(key):
        vals = [r[key] for r in records if r[key] is not None]
        return sum(vals) / len(vals) if vals else None

    n_refusals = sum(1 for r in records if r["is_refusal"])
    n_answered = sum(1 for r in records if r["is_refusal"] is False)

    print("\n===== SUMMARY =====")
    print("n =", len(records))
    print("faithfulness           :", avg("faithfulness"), f"(n={n_answered}, only over genuine answers)")
    print("answer_relevancy       :", avg("answer_relevancy"), f"(n={n_answered}, only over genuine answers)")
    print("context_precision      :", avg("context_precision"))
    print("context_recall         :", avg("context_recall"))
    print("appropriate_refusal    :", avg("appropriate_refusal"), f"(n={n_refusals}, over all refusals/declines)")
    print(f"refusal rate           : {n_refusals}/{len(records)} "
          f"(pre-generation: {sum(1 for r in records if r['status'] != 'ok')}, "
          f"post-generation: {sum(1 for r in records if r['is_refusal'] and r['status'] == 'ok')})")
    print("saved:", out)


if __name__ == "__main__":
    main()
