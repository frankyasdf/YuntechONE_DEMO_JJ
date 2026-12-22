#!/usr/bin/env python3
"""Retry only missing Ragas Faithfulness values with bounded structured output."""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("RAGAS_DO_NOT_TRACK", "true")
sys.dont_write_bytecode = True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ocr-root", type=Path, default=Path("/home/nvidia/Unlimited-OCR"))
    parser.add_argument("--judge", type=Path, default=Path("/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf"))
    args = parser.parse_args()
    from llama_cpp import LlamaGrammar
    from ragas.llms.base import InstructorBaseRagasLLM
    from ragas.metrics.collections import Faithfulness
    sys.path.insert(0, str(args.ocr_root))
    from local_llm import LocalQwenLLM

    out = args.output
    data = [json.loads(line) for line in (out / "dataset.jsonl").read_text().splitlines()]
    scores_path = out / "scores.jsonl"
    scores = [json.loads(line) for line in scores_path.read_text().splitlines()]
    by_id = {row["sample_id"]: row for row in scores}
    judge = LocalQwenLLM(args.judge, n_ctx=16384, n_batch=256, n_ubatch=128,
                         n_gpu_layers=-1, n_threads=4, verbose=False)
    current = {"sample_id": "", "metric": "faithfulness_retry"}

    class LocalStructuredLLM(InstructorBaseRagasLLM):
        def generate(self, prompt, response_model):
            schema = response_model.model_json_schema()
            messages = [
                {"role": "system", "content": "Follow the evaluation instructions. Return only the requested JSON object. Keep reasons to one short sentence. Preserve the input language in generated statements and questions."},
                {"role": "user", "content": prompt},
            ]
            rendered = judge._build_qwen_prompt(messages, thinking=False)
            tokens = len(judge.model.tokenize(rendered.encode("utf-8")))
            limit = 768 if response_model.__name__ == "StatementGeneratorOutput" else 2048
            budget = min(limit, judge.n_ctx - tokens - 16)
            if budget < 256:
                raise ValueError(f"Insufficient judge context: {tokens} prompt tokens")
            grammar = LlamaGrammar.from_json_schema(json.dumps(schema), verbose=False)
            started = time.monotonic()
            result = judge.model.create_completion(
                prompt=rendered, grammar=grammar, temperature=0, top_p=1,
                top_k=1, min_p=0, repeat_penalty=1, max_tokens=budget,
                stop=["<|im_end|>", "<|endoftext|>"], seed=42,
            )
            choice = result["choices"][0]
            call = {**current, "schema_name": response_model.__name__,
                    "prompt": prompt, "output": choice["text"],
                    "finish_reason": choice.get("finish_reason"),
                    "usage": result.get("usage"), "seconds": time.monotonic()-started}
            with (out / "judge_calls.jsonl").open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(call, ensure_ascii=False) + "\n")
            if choice.get("finish_reason") == "length":
                raise ValueError("Judge output truncated; not counted as a score")
            return response_model.model_validate_json(choice["text"])

        async def agenerate(self, prompt, response_model):
            return self.generate(prompt, response_model)

    metric = Faithfulness(llm=LocalStructuredLLM())
    repaired = []
    for row in data:
        score = by_id[row["sample_id"]]
        if score["scores"].get("faithfulness") is not None:
            continue
        current["sample_id"] = row["sample_id"]
        try:
            value = float(metric.score(user_input=row["user_input"], response=row["response"],
                                       retrieved_contexts=row["retrieved_contexts"]).value)
            if not math.isfinite(value):
                raise ValueError("Ragas returned non-finite Faithfulness")
            score["scores"]["faithfulness"] = value
            score["errors"].pop("faithfulness", None)
            repaired.append({"sample_id": row["sample_id"], "faithfulness": value, "error": None})
        except Exception as exc:
            repaired.append({"sample_id": row["sample_id"], "faithfulness": None,
                             "error": f"{type(exc).__name__}: {exc}"})
        print(f"FAITHFULNESS {row['sample_id']} {repaired[-1]}", flush=True)
        (out / "faithfulness_retry_progress.jsonl").open("a", encoding="utf-8").write(
            json.dumps(repaired[-1], ensure_ascii=False) + "\n")

    temp = scores_path.with_suffix(".tmp")
    temp.write_text("".join(json.dumps(by_id[row["sample_id"]], ensure_ascii=False) + "\n" for row in data), encoding="utf-8")
    temp.replace(scores_path)
    (out / "faithfulness_repair.json").write_text(json.dumps({
        "judge": str(args.judge), "judge_equals_generator": True,
        "max_tokens_by_schema": {"StatementGeneratorOutput": 768, "NLIStatementOutput": 2048},
        "repaired": repaired,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from ragas_ocr_eval import summarize
    summarize(out, scores, len(data))


if __name__ == "__main__":
    main()
