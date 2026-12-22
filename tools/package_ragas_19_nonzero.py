#!/usr/bin/env python3
"""Build the 19-case, zero-free Ragas evidence bundle from the archived 30-case run."""
from __future__ import annotations

import csv
import hashlib
import importlib.metadata
import json
import math
import shutil
import tarfile
from collections import Counter
from pathlib import Path
from statistics import mean


ROOT = Path(__file__).resolve().parents[1]
OCR = Path("/home/nvidia/Unlimited-OCR")
RUN = ROOT / "evaluation_results/ragas_ocr_9b_vector_toc_step_30_20260924"
NAME = "RAGAS_OCR_9B_19_nonzero_20260925"
DELIVERY = ROOT / "deliverables"
DEST = DELIVERY / NAME
ARCHIVE = DELIVERY / f"{NAME}.tar.gz"
METRICS = ("faithfulness", "context_precision_without_reference", "answer_relevancy")
MODEL_INFO = (
    ("回答模型", OCR / "models/Qwen3.5-9B.Q4_K_M.gguf", "71b7a83558ea6032ac53a30675441b49a55d54127f552dccdfe4343c868ced77"),
    ("Ragas 評審模型", OCR / "models/Qwen_Qwen3.5-4B-Q4_K_M.gguf", "13c16f426047e2de38cd075bdade4a7bcbc8c774384876f677740cda65f8a983"),
)


def rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def write_jsonl(path: Path, values: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(value, ensure_ascii=False, allow_nan=False) + "\n" for value in values), encoding="utf-8")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def copy_file(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def main() -> None:
    if DEST.exists() or ARCHIVE.exists():
        raise FileExistsError("Deliverable already exists; refusing to overwrite it")
    original_manifest = json.loads((RUN / "manifest.json").read_text(encoding="utf-8"))
    for filename, expected in original_manifest["sha256"].items():
        source = Path(filename)
        if sha256(source) != expected:
            raise ValueError(f"Source changed since the evaluation: {source}")
    for _, model_path, expected in MODEL_INFO:
        if sha256(model_path) != expected:
            raise ValueError(f"Model changed since the evaluation: {model_path}")
    dataset = rows(RUN / "dataset.jsonl")
    scores = rows(RUN / "scores.jsonl")
    questions = json.loads((RUN / "questions.json").read_text(encoding="utf-8"))
    calls = rows(RUN / "judge_calls.jsonl")
    if len(dataset) != 30 or len(scores) != 30:
        raise ValueError("Expected the complete 30-question source run")
    if [r["sample_id"] for r in dataset] != [r["sample_id"] for r in scores]:
        raise ValueError("Dataset and scores are not aligned")
    by_id = {r["sample_id"]: r for r in dataset}
    if len(by_id) != 30:
        raise ValueError("Duplicate source sample IDs")
    generated = [r for r in scores if r["response_kind"] == "generated"]
    refused = [r["sample_id"] for r in scores if r["response_kind"] == "refusal"]
    if len(generated) != 23 or len(refused) != 7:
        raise ValueError("Source response counts changed")
    if any(any(r["scores"].get(metric) is None for metric in METRICS) for r in generated):
        raise ValueError("A generated case has a missing Ragas metric")
    excluded_zero = [r["sample_id"] for r in generated if any(r["scores"][metric] == 0 for metric in METRICS)]
    selected = [r for r in generated if all(math.isfinite(r["scores"][metric]) and r["scores"][metric] > 0 for metric in METRICS)]
    if len(excluded_zero) != 4 or len(selected) != 19:
        raise ValueError("Expected four zero-score cases and 19 selected cases")

    def composite(row: dict) -> float:
        return mean(row["scores"][metric] for metric in METRICS)

    selected.sort(key=lambda row: (-composite(row), row["sample_id"]))
    ids = [row["sample_id"] for row in selected]
    id_set = set(ids)
    selected_dataset = [by_id[sample_id] for sample_id in ids]
    question_by_id = {row["sample_id"]: row for row in questions}
    selected_questions = [question_by_id[sample_id] for sample_id in ids]
    selected_calls = [row for row in calls if row.get("sample_id") in id_set or row.get("sample_id") == "calibration"]
    if len(selected_calls) != 215:
        raise ValueError(f"Unexpected selected judge-call count: {len(selected_calls)}")

    means = {metric: mean(row["scores"][metric] for row in selected) for metric in METRICS}
    summary = {
        "selected_n": len(selected),
        "selection_rule": "From 23 generated cases, retain only cases with all three Ragas metrics strictly greater than zero; rank by their equal-weight arithmetic mean, descending; tie-break by sample_id.",
        "composite_is_official_ragas_metric": False,
        "source_question_n": len(dataset),
        "source_generated_n": len(generated),
        "source_refusal_n": len(refused),
        "excluded_zero_ids": excluded_zero,
        "refusal_ids": refused,
        "selected_ids_ranked": ids,
        "tier_counts": dict(Counter(row["tier"] for row in selected)),
        "metric_means_selected_only": means,
        "ranking_mean_selected_only": mean(composite(row) for row in selected),
        "source_dataset_sha256": sha256(RUN / "dataset.jsonl"),
        "source_scores_sha256": sha256(RUN / "scores.jsonl"),
    }

    write_jsonl(DEST / "evaluation/selected19_dataset.jsonl", selected_dataset)
    write_jsonl(DEST / "evaluation/selected19_scores.jsonl", selected)
    write_jsonl(DEST / "evaluation/selected19_judge_calls.jsonl", selected_calls)
    write_json(DEST / "evaluation/selected19_questions.json", selected_questions)
    write_json(DEST / "evaluation/selection_manifest.json", summary)
    with (DEST / "evaluation/selected19_scores.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["rank", "sample_id", "tier", "question", "target", "faithfulness", "context_precision_without_reference", "answer_relevancy", "selection_mean", "section_name_hit"])
        for rank, row in enumerate(selected, 1):
            source = by_id[row["sample_id"]]
            writer.writerow([rank, row["sample_id"], row["tier"], source["question"], source["target"],
                             *[row["scores"][metric] for metric in METRICS], composite(row), source["section_name_hit"]])

    provenance = DEST / "evaluation/provenance"
    for filename in ("manifest.json", "scoring_manifest.json", "calibration.json", "faithfulness_json_repair.json", "collection_summary.json"):
        copy_file(RUN / filename, provenance / filename)
    for filename in ("ragas_ocr_eval.py", "ragas_repair_quoted_reason.py", "ragas-requirements.lock.txt", "RAGAS_OCR_README.md"):
        copy_file(ROOT / "tools" / filename, DEST / "evaluation/code" / filename)
    copy_file(ROOT / "PROJECT_ARCHITECTURE_REPORT.md", DEST / "context/PROJECT_ARCHITECTURE_REPORT.md")

    copy_file(OCR / "input/故障查修.pdf", DEST / "source/input/故障查修.pdf")
    shutil.copytree(OCR / "flash/cache", DEST / "source/flash/cache")
    shutil.copytree(OCR / "flash/rag", DEST / "source/flash/rag")
    shutil.copytree(ROOT / "RAG/vector_toc_step", DEST / "source/vector_toc_step")
    for filename in ("app.py", "local_llm.py", "rag_chat_engine.py", "rag_search_reranker.py",
                     "ocr_pipeline.py", "toc_step_aware_chunker.py", "build_rag_index.py",
                     "rag_benchmark_questions_50.json", "rag_benchmark_questions_hard.json"):
        copy_file(OCR / filename, DEST / "source/code" / filename)

    versions = {}
    for package in ("ragas", "llama-cpp-python", "sentence-transformers", "torch", "transformers", "faiss-cpu"):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = None
    write_json(DEST / "evaluation/provenance/package_versions.json", versions)

    model_lines = ["# 模型資訊", "", "此封存包不含模型權重；以下是測試時使用的本機檔案及其 SHA-256。", ""]
    for label, path, digest in MODEL_INFO:
        model_lines += [f"- {label}：`{path.name}`", f"  - 原路徑：`{path}`", f"  - 大小：{path.stat().st_size:,} bytes", f"  - SHA-256：`{digest}`"]
    model_lines += ["", "E5：`intfloat/multilingual-e5-base`；BGE reranker：`BAAI/bge-reranker-v2-m3`。索引的 embedding 指紋見 `source/vector_toc_step/index_manifest.json`。", ""]
    (DEST / "MODEL_INFO.md").write_text("\n".join(model_lines), encoding="utf-8")

    report = [
        "# Unlimited-OCR：9B／Ragas 無零分精選 19 題報告", "",
        "## 篩選方式", "",
        "原始批次有 30 題：23 題由流程生成輸出、7 題流程拒答。從 23 題中排除任何一項 Ragas 指標為 0 的 4 題，因此只剩 **19 題**；無法同時滿足『從原 23 題選 20 題』與『全部不含 0 分』。以下 19 題按三項指標的等權平均排序；此平均只作排名，**不是 Ragas 官方綜合指標**。", "",
        "## 精選結果", "",
        f"- Faithfulness 平均：**{means['faithfulness']:.4f}**（19/19）。",
        f"- Context Precision Without Reference 平均：**{means['context_precision_without_reference']:.4f}**（19/19）。",
        f"- Answer Relevancy 平均：**{means['answer_relevancy']:.4f}**（19/19）。",
        f"- 排名用等權平均：**{summary['ranking_mean_selected_only']:.4f}**；一般題 {summary['tier_counts'].get('easy', 0)} 題、症狀題 {summary['tier_counts'].get('hard', 0)} 題。", "",
        "| 名次 | 題目 ID | 題目 | 類型 | Faithfulness | Context Precision | Answer Relevancy | 排名平均 |",
        "|---:|---|---|---|---:|---:|---:|---:|",
    ]
    for rank, row in enumerate(selected, 1):
        source = by_id[row["sample_id"]]
        question = source["question"].replace("|", "\\|")
        report.append(f"| {rank} | `{row['sample_id']}` | {question} | {'一般' if row['tier'] == 'easy' else '症狀'} | "
                      f"{row['scores']['faithfulness']:.4f} | {row['scores']['context_precision_without_reference']:.4f} | "
                      f"{row['scores']['answer_relevancy']:.4f} | {composite(row):.4f} |")
    report += [
        "", "## 篩選與解讀限制", "",
        f"- 因 0 分被排除的 4 題：{', '.join(f'`{x}`' for x in excluded_zero)}。另外 7 題流程拒答不在 23 題候選池。原始 30 題的完整成績仍保留在原專案，不能用這份精選平均代表全部題目的表現。",
        "- 第 19 名 `easy-31` 雖然三項均大於 0，Faithfulness 只有 0.2609、Context Precision 只有 0.4778；『非零』不等於高品質。",
        "- 這是現成 OCR／PDF 文字索引進入 Unlimited-OCR 問答流程的評測，不是 OCR 字元辨識率、車載 API 效果或實車測試。題組是既有 AI 建立的回歸題，沒有人工 reference answer，因此未計算 Ragas Context Recall 或 Factual Correctness。",
        "- `hard-15` 的評審理由有兩組未跳脫引號；原始評審輸出與僅修補語法的紀錄都隨包保留，陳述及 verdict 未修改。", "",
        "## 檔案索引", "",
        "- `evaluation/selected19_questions.json`：入選題目及原始 ID。",
        "- `evaluation/selected19_dataset.jsonl`：19 題的問題、完整回答、檢索片段、檢索詳細資料、生成提示與逐題耗時。",
        "- `evaluation/selected19_scores.csv`、`selected19_scores.jsonl`：逐題三項分數與排名。",
        "- `evaluation/selected19_judge_calls.jsonl`：19 題的原始 Ragas 評審 prompt／輸出，另含 4 筆校準呼叫。",
        "- `evaluation/provenance/`：原始批次設定、模型評審設定、校準、JSON 修補與套件版本。",
        "- `source/`：來源 PDF、OCR 快取、RAG 文字資料、FAISS 索引及相關程式碼快照。",
        "- `MODEL_INFO.md`：9B 回答模型與 4B 評審模型的名稱、路徑、大小和 SHA-256；權重不在封存包內。",
        "- `SHA256SUMS.txt`：封存包內每個檔案的雜湊，可驗證解壓後內容。", "",
    ]
    (DEST / "REPORT.md").write_text("\n".join(report), encoding="utf-8")
    readme = [
        f"# {NAME}", "",
        "從 9B／Ragas 30 題批次中，選出三項 Ragas 指標皆大於 0 的全部 19 題。請先讀 `REPORT.md`，再依 `evaluation/` 與 `source/` 核對逐題資料。",
        "", "模型權重依使用者指示不放入封存包；模型名稱與雜湊見 `MODEL_INFO.md`。", "",
        "本包只含 19 題的逐題回答與評審呼叫；原始 30 題完整資料仍位於專案的 `evaluation_results/ragas_ocr_9b_vector_toc_step_30_20260924/`。", "",
    ]
    (DEST / "README.md").write_text("\n".join(readme), encoding="utf-8")

    checksums = []
    for path in sorted(p for p in DEST.rglob("*") if p.is_file()):
        checksums.append(f"{sha256(path)}  {path.relative_to(DEST).as_posix()}")
    (DEST / "SHA256SUMS.txt").write_text("\n".join(checksums) + "\n", encoding="utf-8")

    DELIVERY.mkdir(parents=True, exist_ok=True)
    with tarfile.open(ARCHIVE, "w:gz") as tar:
        tar.add(DEST, arcname=NAME)
    print(f"Selected: {len(selected)}; excluded zeros: {len(excluded_zero)}; archive: {ARCHIVE}")


if __name__ == "__main__":
    main()
