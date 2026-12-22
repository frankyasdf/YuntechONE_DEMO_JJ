#!/usr/bin/env python3
"""Syntax-only repair of one archived Ragas judge JSON response.

The raw model output stays in judge_calls.jsonl. This fixes an unescaped
quotation mark pair in a reason string; statements and verdicts are untouched.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ragas.metrics.collections import Faithfulness
from ragas.metrics.collections.faithfulness.util import NLIStatementOutput

from ragas_ocr_eval import dump, read_rows, summarize


def main() -> None:
    out = Path("evaluation_results/ragas_ocr_9b_vector_toc_step_30_20260924")
    sample_id = "hard-15"
    raw_calls = [
        row for row in read_rows(out / "judge_calls.jsonl")
        if row.get("sample_id") == sample_id
        and row.get("metric") == "faithfulness"
        and row.get("schema_name") == "NLIStatementOutput"
        and row.get("json_mode") == "prompt_json"
    ]
    if len(raw_calls) != 1:
        raise ValueError(f"Expected one raw NLI call, found {len(raw_calls)}")
    raw = raw_calls[0]["output"]
    titles = (
        "Power Control System Cooling Level Check",
        "Driver Motor Disassembly and Installation",
    )
    repaired = raw
    for title in titles:
        bad = '"' + title + '"'
        fixed = '\\"' + title + '\\"'
        if repaired.count(bad) != 1:
            raise ValueError(f"Expected exactly one unescaped quoted title: {title}")
        repaired = repaired.replace(bad, fixed, 1)
    verdicts = NLIStatementOutput.model_validate_json(repaired)
    value = float(Faithfulness._compute_score(None, verdicts))

    scores = read_rows(out / "scores.jsonl")
    if len(scores) != 30 or len({row["sample_id"] for row in scores}) != 30:
        raise ValueError("Expected 30 unique score rows")
    target = next(row for row in scores if row["sample_id"] == sample_id)
    if target["scores"].get("faithfulness") is not None:
        raise ValueError("Faithfulness already has a value")
    if "Invalid JSON" not in target["errors"].get("faithfulness", ""):
        raise ValueError("Expected JSON validation failure")
    target["scores"]["faithfulness"] = value
    target["errors"].pop("faithfulness")

    def digest(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    dump(out / "faithfulness_json_repair.json", {
        "sample_id": sample_id,
        "method": "Escaped two unescaped quote pairs in reason strings; no statement/verdict edits",
        "original_call_sha256": digest(raw),
        "repaired_output_sha256": digest(repaired),
        "replacement_count": len(titles),
        "verdict_n": len(verdicts.statements),
        "supported_n": sum(bool(item.verdict) for item in verdicts.statements),
        "ragas_faithfulness": value,
    })
    temp = out / "scores.jsonl.tmp"
    temp.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in scores), encoding="utf-8")
    temp.replace(out / "scores.jsonl")
    summarize(out, scores, len(scores))
    print(f"Repaired {sample_id}: {value:.6f} from {len(verdicts.statements)} verdicts")


if __name__ == "__main__":
    main()
