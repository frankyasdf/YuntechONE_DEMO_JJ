#!/usr/bin/env python3
"""Classify unique benchmark transcripts and preview routing without CAN I/O."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from llm_intent_classifier import LLMIntentClassifier
from skill_router import SkillRouter


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paired-csv", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--language", default="zh", choices=["zh", "en"])
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    with args.paired_csv.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    transcripts = sorted({
        row[key].strip()
        for row in rows
        for key in ("original_transcript", "projector_transcript")
        if row[key].strip()
    })
    classifier = LLMIntentClassifier(
        model_path="/home/nvidia/Unlimited-OCR/models/Qwen3.5-2B-Q5_K_M.gguf",
        n_ctx=8192, n_batch=512, n_ubatch=512, flash_attn=False,
    )
    router = SkillRouter(min_confidence=0.65)
    results = []
    for transcript in transcripts:
        decision = classifier.classify(transcript, source_language=args.language)
        route = router.route(
            decision, confirmed=True, voiceprint_verified=True, dry_run=True
        )
        results.append({
            "transcript": transcript,
            "decision": decision,
            "dry_run_route": route.to_dict(),
        })
    output = {
        "input_csv": str(args.paired_csv.resolve()),
        "source_language": args.language,
        "notice": "Classifier and SkillRouter only; no executor, HMI, or CAN called",
        "results": results,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({
        "out": str(args.out.resolve()),
        "results": [{
            "transcript": item["transcript"],
            "intent": item["decision"].get("intent"),
            "normalized_text": item["decision"].get("normalized_text"),
            "skills": item["decision"].get("skills"),
            "route_status": item["dry_run_route"].get("status"),
            "route_approved": item["dry_run_route"].get("approved"),
            "routes": item["dry_run_route"].get("routes"),
        } for item in results],
    }, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
