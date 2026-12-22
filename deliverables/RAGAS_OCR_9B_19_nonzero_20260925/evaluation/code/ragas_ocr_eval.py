#!/usr/bin/env python3
"""Evaluate existing Unlimited-OCR outputs with the actual Ragas package.

Collection runs with the original LLM Python; scoring uses .venv-ragas.
No PDF re-OCR, reindexing, vehicle controls, or remote inference is performed.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import sys
import time
from collections import Counter
from pathlib import Path

for key, value in {
    "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
    "HF_DATASETS_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
    "RAGAS_DO_NOT_TRACK": "true", "GRADIO_ANALYTICS_ENABLED": "False",
    "TOKENIZERS_PARALLELISM": "false", "PYTHONDONTWRITEBYTECODE": "1",
}.items():
    os.environ.setdefault(key, value)
sys.dont_write_bytecode = True


def dump(path, data):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(path)


def append(path, data):
    with Path(path).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(data, ensure_ascii=False, allow_nan=False) + "\n")


def read_rows(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()] if Path(path).exists() else []


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def response_kind(response, debug):
    """Classify the final visible answer, not mentions of refusal inside an answer."""
    if debug.get("status") == "insufficient_context" or response.lstrip().startswith("文件內容不足以回答這個問題"):
        return "refusal"
    if "系統回答未通過來源驗證" in response:
        return "source_fallback"
    if not response or debug.get("status") not in {"ok", "general_answer"}:
        return "pipeline_error"
    return "generated"


def finalize_dataset(out):
    dataset_path = out / "dataset.jsonl"
    rows = read_rows(dataset_path)
    questions = json.loads((out / "questions.json").read_text())
    expected = [q["sample_id"] for q in questions]
    actual = [row["sample_id"] for row in rows]
    if actual != expected:
        raise ValueError(f"Dataset is incomplete or out of order: {len(rows)}/{len(expected)} rows")
    corrections = []
    for row in rows:
        kind = response_kind(row["response"], row["debug"])
        if kind != row["response_kind"]:
            corrections.append({"sample_id": row["sample_id"], "from": row["response_kind"], "to": kind})
            row["response_kind"] = kind
    if corrections:
        backup = out / "dataset_before_classification_fix.jsonl"
        backup.write_bytes(dataset_path.read_bytes())
        temporary = dataset_path.with_suffix(".tmp")
        temporary.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
        temporary.replace(dataset_path)
    dump(out / "classification_corrections.json", corrections)
    dump(out / "collection_summary.json", {
        "n": len(rows), "kinds": dict(Counter(row["response_kind"] for row in rows)),
        "dataset_sha256": sha256(dataset_path), "classification_corrections": len(corrections),
    })
    return rows


def collect(args):
    # app.py reads the vector directory at import time.
    os.environ["YUNTECH_RAG_VECTOR_DIR"] = str(args.vector_dir)
    sys.path.insert(0, str(args.ocr_root))
    import app as application
    import torch

    torch.set_num_threads(4)
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    dataset_path = out / "dataset.jsonl"
    questions = []
    for tier, filename, count in [
        ("easy", "rag_benchmark_questions_50.json", args.easy),
        ("hard", "rag_benchmark_questions_hard.json", args.hard),
    ]:
        pool = json.loads((args.ocr_root / filename).read_text())
        if count:
            if count > len(pool):
                raise ValueError("Requested more questions than available")
            step = max(1, len(pool) // count)
            questions.extend(dict(q, tier=tier, sample_id=f"{tier}-{q['id']}") for q in pool[::step][:count])
    questions_path = out / "questions.json"
    if questions_path.exists() and json.loads(questions_path.read_text()) != questions:
        raise ValueError("Question selection changed; use a fresh output directory")
    dump(questions_path, questions)
    tracked_code = ["app.py", "local_llm.py", "rag_chat_engine.py", "rag_search_reranker.py",
                    "rag_benchmark_questions_50.json", "rag_benchmark_questions_hard.json"]
    tracked_index = ["index_manifest.json", "chunk_metadata.jsonl", "chunk.index",
                     "document_metadata.jsonl", "document.index"]
    tracked = [args.ocr_root / p for p in tracked_code] + [args.vector_dir / p for p in tracked_index]
    manifest = {
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "scope": "Existing OCR index -> Unlimited-OCR app.chat_submit; not OCR character accuracy",
        "source_file": args.source, "questions": len(questions),
        "vector_dir": str(args.vector_dir),
        "model": str(args.generator), "min_rerank_score": args.threshold,
        "n_ctx": 8192, "rag_context_chars": 7000,
        "generation": "Original app fast defaults; seed set to 42 before each question",
        "allow_general_answer": False,
        "reference_answer": None,
        "dataset_limitations": "Existing AI-authored regression questions, not independent human ground truth",
        "sha256": {str(p): sha256(p) for p in tracked},
    }
    manifest_path = out / "manifest.json"
    if manifest_path.exists():
        old = json.loads(manifest_path.read_text())
        for key in ["source_file", "questions", "vector_dir", "model", "min_rerank_score", "n_ctx", "rag_context_chars", "sha256"]:
            if old[key] != manifest[key]:
                raise ValueError(f"Collection configuration changed ({key}); use a fresh output directory")
    else:
        dump(manifest_path, manifest)
    completed = read_rows(dataset_path)
    expected = [q["sample_id"] for q in questions]
    actual = [row["sample_id"] for row in completed]
    if actual != expected[:len(actual)]:
        raise ValueError("Existing dataset is not a contiguous prefix of the selected questions")
    print(f"RESUME {len(completed)}/{len(questions)}", flush=True)
    runtime = application.AppRuntime(
        model_path=args.generator, n_ctx=8192, n_batch=256,
        rag_context_chars=7000, reranker_device="auto", min_rerank_score=args.threshold,
        stream_char_delay=0, ocr_timeout=1800, index_batch_size=4, verbose_llama=False,
    )
    application.RUNTIME = runtime
    application.setup_logging()
    runtime.ensure_loaded()
    original_prepare = runtime.prepare_stream
    captured = {}

    def prepare(**kwargs):
        result = original_prepare(**kwargs)
        captured.clear()
        captured.update(result)
        return result

    runtime.prepare_stream = prepare
    for index, q in enumerate(questions, 1):
        if index <= len(completed):
            continue
        started = time.monotonic()
        captured.clear()
        runtime.llm.model.set_seed(42)
        final = None
        for event in application.chat_submit(q["question"], [], args.source, "快速回答", False):
            final = event
        if final is None:
            raise RuntimeError("app.chat_submit returned no event")
        history, _, status_text, debug = final
        response = history[-1]["content"] if history and history[-1]["role"] == "assistant" else ""
        retrieval = captured.get("retrieval") or {}
        chunks = list(retrieval.get("results") or [])
        contexts = [str(chunk.get("content") or "") for chunk in chunks if chunk.get("content")]
        kind = response_kind(response, debug)
        record = {
            **q, "user_input": q["question"], "response": response,
            "retrieved_contexts": contexts, "response_kind": kind,
            "section_name_hit": any(q["target"] in text for text in contexts),
            "elapsed_seconds": time.monotonic() - started,
            "status_text": status_text, "debug": debug,
            "retrieval": retrieval, "generation_messages": captured.get("messages", []),
        }
        append(dataset_path, record)
        print(f"COLLECT {index}/{len(questions)} {q['sample_id']} {kind} {record['elapsed_seconds']:.1f}s", flush=True)
    runtime.release_models()
    finalize_dataset(out)


def score(args):
    import asyncio
    import importlib.metadata
    import torch
    from ragas.llms.base import InstructorBaseRagasLLM
    from ragas.embeddings.base import BaseRagasEmbedding
    from ragas.metrics.collections import Faithfulness, AnswerRelevancy, ContextPrecisionWithoutReference
    from llama_cpp import LlamaGrammar
    from sentence_transformers import SentenceTransformer
    sys.path.insert(0, str(args.ocr_root))
    from local_llm import LocalQwenLLM

    torch.set_num_threads(4)
    out = args.output
    dataset = finalize_dataset(out)
    judge = LocalQwenLLM(args.judge, n_ctx=16384, n_batch=256, n_ubatch=128,
                         n_gpu_layers=args.gpu_layers, n_threads=4, verbose=False)
    current = {"sample_id": "calibration", "metric": "calibration"}

    class LocalStructuredLLM(InstructorBaseRagasLLM):
        """Only a model adapter: prompts and score formulas belong to Ragas."""
        def generate(self, prompt, response_model):
            schema = response_model.model_json_schema()
            max_tokens = (
                768 if response_model.__name__ == "StatementGeneratorOutput"
                else (4096 if args.judge_json_mode == "prompt_json" else 2048)
                if response_model.__name__ == "NLIStatementOutput"
                else 512
            )
            messages = [
                {"role": "system", "content": "Follow the evaluation instructions. Return only the requested JSON object. Keep reasons concise. Preserve the input language in generated statements and questions."},
                {"role": "user", "content": prompt},
            ]
            rendered = judge._build_qwen_prompt(messages, thinking=False)
            tokens = len(judge.model.tokenize(rendered.encode("utf-8")))
            budget = min(max_tokens, judge.n_ctx - tokens - 16)
            if budget < 512:
                raise ValueError(f"Judge context capacity exceeded: {tokens} input tokens")
            grammar = (
                LlamaGrammar.from_json_schema(json.dumps(schema), verbose=False)
                if args.judge_json_mode == "schema_grammar" else None
            )
            started = time.monotonic()
            result = judge.model.create_completion(
                prompt=rendered, grammar=grammar, temperature=0, top_p=1,
                top_k=1, min_p=0, repeat_penalty=1, max_tokens=budget,
                stop=["<|im_end|>", "<|endoftext|>"], seed=42,
            )
            choice = result["choices"][0]
            append(out / "judge_calls.jsonl", {
                **current, "schema_name": response_model.__name__, "prompt": prompt,
                "output": choice["text"], "finish_reason": choice.get("finish_reason"),
                "json_mode": args.judge_json_mode,
                "usage": result.get("usage"), "seconds": time.monotonic() - started,
            })
            if choice.get("finish_reason") == "length":
                raise ValueError("Judge output truncated; not counted as a score")
            output = choice["text"].strip()
            if args.judge_json_mode == "prompt_json":
                # Ragas supplies a JSON schema and examples in its own prompt.
                # Accept a surrounding code fence/text only when one JSON object
                # can still be parsed and validated against the Ragas model.
                begin, end = output.find("{"), output.rfind("}")
                if begin >= 0 and end >= begin:
                    output = output[begin:end + 1]
            return response_model.model_validate_json(output)

        async def agenerate(self, prompt, response_model):
            return self.generate(prompt, response_model)

    class LocalEmbedding(BaseRagasEmbedding):
        def __init__(self):
            super().__init__()
            self.model = SentenceTransformer("intfloat/multilingual-e5-base", device="cpu", local_files_only=True)

        def embed_text(self, text, **kwargs):
            return self.model.encode("query: " + text, normalize_embeddings=True).tolist()

        async def aembed_text(self, text, **kwargs):
            return self.embed_text(text)

    llm = LocalStructuredLLM()
    metrics = {
        "faithfulness": Faithfulness(llm=llm),
        "context_precision_without_reference": ContextPrecisionWithoutReference(llm=llm),
        "answer_relevancy": AnswerRelevancy(llm=llm, embeddings=LocalEmbedding(), strictness=3),
    }
    scoring_manifest = {
        "ragas_version": importlib.metadata.version("ragas"),
        "judge": str(args.judge), "judge_sha256": sha256(args.judge),
        "judge_temperature": 0, "judge_n_ctx": 16384,
        "judge_json_mode": args.judge_json_mode,
        "judge_max_tokens_by_schema": {"StatementGeneratorOutput": 768,
                                       "NLIStatementOutput": 4096 if args.judge_json_mode == "prompt_json" else 2048,
                                       "other": 512},
        "judge_gpu_layers": args.gpu_layers,
        "embedding": "intfloat/multilingual-e5-base, query prefix for both compared questions",
        "metrics": list(metrics), "answer_relevancy_strictness": 3,
        "dataset_sha256": sha256(out / "dataset.jsonl"),
        "references": None, "context_recall": "not measured: no reference answers",
        "notes": (
            "Official Ragas collections prompts/formulas; local prompt-JSON output "
            "validated against Ragas schema. Same Qwen family as generator; "
            "no independent human validation."
            if args.judge_json_mode == "prompt_json" else
            "Official Ragas collections prompts/formulas; local grammar-constrained "
            "model adapter. Same Qwen family as generator; no independent human validation."
        ),
    }
    manifest_path = out / "scoring_manifest.json"
    if manifest_path.exists():
        old_manifest = json.loads(manifest_path.read_text())
        token_keys = {"judge_max_tokens", "judge_max_tokens_by_schema"}
        old_fixed = {k: v for k, v in old_manifest.items() if k not in token_keys}
        new_fixed = {k: v for k, v in scoring_manifest.items() if k not in token_keys}
        if old_fixed != new_fixed:
            raise ValueError("Scoring configuration or dataset changed; use a fresh scoring output directory")
        if old_manifest != scoring_manifest:
            dump(out / "scoring_manifest_before_token_limits.json", old_manifest)
    dump(manifest_path, scoring_manifest)
    if not (out / "calibration.json").exists():
        calibration = []
        for response, expected in [("測試車的電池電量是百分之二十。", 1.0), ("測試車的電池電量是百分之八十。", 0.0)]:
            value = asyncio.run(metrics["faithfulness"].ascore(
                user_input="測試車的電池電量是多少？", response=response,
                retrieved_contexts=["測試紀錄：測試車的電池電量為百分之二十。"],
            )).value
            calibration.append({"response": response, "expected": expected, "actual": value})
        dump(out / "calibration.json", calibration)
    calibration = json.loads((out / "calibration.json").read_text())
    if not all(math.isfinite(x["actual"]) and abs(x["actual"] - x["expected"]) < 0.01 for x in calibration):
        raise RuntimeError("Judge failed basic faithfulness sanity check; inspect calibration.json")
    records = read_rows(out / "scores.jsonl")
    records_by_id = {r["sample_id"]: r for r in records}
    metric_names = ["faithfulness", "context_precision_without_reference", "answer_relevancy"]
    for index, row in enumerate(dataset, 1):
        existing = records_by_id.get(row["sample_id"])
        if existing and all(
            existing["scores"].get(name) is not None
            or existing["errors"].get(name, "").startswith("not_applicable:")
            for name in metric_names
        ):
            continue
        rec = existing or {key: row[key] for key in ["sample_id", "tier", "user_input", "response_kind", "section_name_hit"]}
        rec.setdefault("scores", {})
        rec.setdefault("errors", {})
        for name, metric in metrics.items():
            if rec["scores"].get(name) is not None or rec["errors"].get(name, "").startswith("not_applicable:"):
                continue
            current.update(sample_id=row["sample_id"], metric=name)
            if row["response_kind"] in {"refusal", "pipeline_error"}:
                rec["scores"][name] = None
                rec["errors"][name] = "not_applicable:" + row["response_kind"]
                continue
            try:
                kwargs = {"user_input": row["user_input"], "response": row["response"]}
                if name != "answer_relevancy":
                    kwargs["retrieved_contexts"] = row["retrieved_contexts"]
                result = asyncio.run(metric.ascore(**kwargs))
                value = float(result.value)
                if not math.isfinite(value):
                    raise ValueError("Ragas returned a non-finite score")
                rec["scores"][name] = value
            except Exception as exc:
                rec["scores"][name] = None
                rec["errors"][name] = f"{type(exc).__name__}: {exc}"
            print(f"SCORE {index}/{len(dataset)} {row['sample_id']} {name}={rec['scores'][name]}", flush=True)
        if existing is None:
            append(out / "scores.jsonl", rec)
            records.append(rec)
            records_by_id[row["sample_id"]] = rec
        else:
            records = [rec if item["sample_id"] == row["sample_id"] else item for item in records]
            records_by_id[row["sample_id"]] = rec
            temp_scores = out / "scores.tmp"
            temp_scores.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in records), encoding="utf-8")
            temp_scores.replace(out / "scores.jsonl")
        summarize(out, records, len(dataset))


def summarize(out, records, total):
    dataset = read_rows(out / "dataset.jsonl")
    scoring = json.loads((out / "scoring_manifest.json").read_text())
    source = json.loads((out / "manifest.json").read_text())
    result = {"dataset_n": total, "processed_n": len(records),
              "response_kinds": dict(Counter(r["response_kind"] for r in records)),
              "retrieval_section_name_hit": {
                  "hit_n": sum(bool(r["section_name_hit"]) for r in dataset),
                  "total_n": len(dataset),
                  "definition": "Target chapter name occurs as a substring in one of the retrieved chunks; diagnostic only, not Ragas Context Recall",
              }, "groups": {}}
    for group in ["all_answered", "generated", "source_fallback", "easy", "hard"]:
        selected = [r for r in records if
                    (group == "all_answered" and r["response_kind"] in {"generated", "source_fallback"})
                    or r["response_kind"] == group or r["tier"] == group]
        result["groups"][group] = {}
        for metric in ["faithfulness", "context_precision_without_reference", "answer_relevancy"]:
            values = [r["scores"][metric] for r in selected if r["scores"].get(metric) is not None]
            result["groups"][group][metric] = {"mean": sum(values)/len(values) if values else None,
                "valid_n": len(values), "group_n": len(selected), "missing_n": len(selected)-len(values)}
    dump(out / "summary.json", result)
    metric_names = ["faithfulness", "context_precision_without_reference", "answer_relevancy"]
    with (out / "scores.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["sample_id", "tier", "user_input", "response_kind"] + metric_names + ["errors"])
        writer.writeheader()
        for row in records:
            writer.writerow({**{k: row[k] for k in ["sample_id", "tier", "user_input", "response_kind"]},
                             **row["scores"], "errors": json.dumps(row["errors"], ensure_ascii=False)})
    labels = {"all_answered": "可評的非流程拒答輸出", "generated": "模型生成輸出",
              "source_fallback": "原文備援", "easy": "一般題", "hard": "症狀題"}
    lines = ["# OCR 文件問答 Ragas 實測", "",
             f"資料集 {total} 題，已評分／記錄 {len(records)} 題。", "",
             "評測對象是現有 OCR 索引進入問答流程後的品質；不是 OCR 字元辨識正確率。", "",
             "## 回答狀態", "", "|狀態|題數|", "|---|---:|"]
    if not any(row["tier"] == "hard" for row in dataset):
        lines[3:3] = ["本輪題目均為一般問法，未涵蓋症狀式問法。", ""]
    lines.extend(f"|{kind}|{count}|" for kind, count in result["response_kinds"].items())
    hit = result["retrieval_section_name_hit"]
    lines += ["", f"章節名稱字串命中：{hit['hit_n']}/{hit['total_n']}。這是自訂檢查，並非 Ragas Context Recall。"]
    lines += ["", "## Ragas 指標", "", "每格為平均分數（有效評分題數／該組總題數）。缺失或拒答不補零。", "",
              "|組別|Faithfulness|Context Precision 無標準答案|Answer Relevancy|", "|---|---:|---:|---:|"]
    for group, label in labels.items():
        cells = []
        for name in metric_names:
            value = result["groups"][group][name]
            mean = f"{value['mean']:.4f}" if value["mean"] is not None else "N/A"
            cells.append(f"{mean}（{value['valid_n']}/{value['group_n']}）")
        lines.append("|" + "|".join([label] + cells) + "|")
    lines += ["", "## 解讀限制", "",
              "- 正常生成與原文備援須分開看：照抄原文可能提高 Faithfulness，但不等於生成能力較好。",
              "- `generated` 代表問答流程產生了文字，不保證語意上已回答；若文字說無法直接回答，Ragas Answer Relevancy 可能給 0 分。",
              "- 題目沒有 reference answer，因此未計算 Ragas Context Recall 或答案正確率。",
              f"- 評審模型：{Path(scoring['judge']).name}；生成模型：{Path(source['model']).name}。兩題 sanity check 通過不代表評審已經過完整校準。",
              "- 題組為既有 AI 自建回歸資料，沒有獨立人工標註，單次取樣不能證明穩定性。",
              "- 分數來自真正 ragas 0.4.3 collections；不是先前自寫的 RAGAS 風格分數，不能直接當成前後提升比較。",
              "- 檢索門檻固定 0.25；此輪未調整 OCR、索引、prompt 或引用驗證規則。",
              "- 此輪走 Unlimited-OCR `app.chat_submit()` 與現成索引，可能含 PDF 原生文字層；不能推論 OCR 逐字辨識率或車載 API 效果。",
              "- `hard-15` 的評審 JSON 有兩組未跳脫引號；僅修正理由欄位語法後，保留原 verdict 依 Ragas 公式補計，詳見 `faithfulness_json_repair.json`。",
              "", "完整設定見 manifest.json 與 scoring_manifest.json；原始評審輸出見 judge_calls.jsonl。", ""]
    (out / "結果說明.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["collect", "score"])
    parser.add_argument("--ocr-root", type=Path, default=Path("/home/nvidia/Unlimited-OCR"))
    parser.add_argument("--vector-dir", type=Path, default=Path("/home/nvidia/YuntechONE_DEMO_JJ/RAG/vector_toc_step"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", default="故障查修.pdf")
    parser.add_argument("--easy", type=int, default=15)
    parser.add_argument("--hard", type=int, default=15)
    parser.add_argument("--threshold", type=float, default=0.25)
    parser.add_argument("--generator", type=Path, default=Path("/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf"))
    parser.add_argument("--judge", type=Path, default=Path("/home/nvidia/Unlimited-OCR/models/Qwen_Qwen3.5-4B-Q4_K_M.gguf"))
    parser.add_argument("--gpu-layers", type=int, default=-1)
    parser.add_argument("--judge-json-mode", choices=["schema_grammar", "prompt_json"], default="schema_grammar")
    args = parser.parse_args()
    args.ocr_root = args.ocr_root.expanduser().resolve()
    args.vector_dir = args.vector_dir.expanduser().resolve()
    (collect if args.stage == "collect" else score)(args)


if __name__ == "__main__":
    main()
