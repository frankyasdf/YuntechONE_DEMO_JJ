#!/usr/bin/env python3
"""Package the 2026-09-25 Whisper/WTL latency evidence without model weights."""

from __future__ import annotations

import csv
import hashlib
import importlib.metadata
import json
import shutil
import tarfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUN_REL = Path("evaluation_results/speech_projector_latency_20260925")
RUN = ROOT / RUN_REL
NAME = "SPEECH_PROJECTOR_LATENCY_20260925"
DEST = ROOT / "deliverables" / NAME
ARCHIVE = ROOT / "deliverables" / f"{NAME}.tar.gz"
USER_WAV = Path(
    "/home/nvidia/Downloads/Dataset_Maker_0702/Dataset_Maker/dataset/audio/"
    "record_wake_EN/0200_remain_battery/0200_remain_battery3_record.wav"
)
OCR_ROOT = Path("/home/nvidia/Unlimited-OCR")

MODELS = [
    ("Whisper Encoder／原流程 Decoder", ROOT / "Whisper_Models/faster-whisper-medium/model.bin"),
    ("訓練的 WTL SpeechProjector", ROOT / "WTL_model/projector_best.safetensors"),
    ("語音轉錄與車控意圖分類 Qwen3.5-2B Q5_K_M", OCR_ROOT / "models/Qwen3.5-2B-Q5_K_M.gguf"),
]


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def copy_source(source: Path, relative: Path, manifest: list[dict]) -> None:
    if not source.is_file():
        raise FileNotFoundError(source)
    if source.suffix.lower() in {".gguf", ".safetensors", ".bin", ".pt", ".pth"}:
        raise ValueError(f"Refusing to package model weights: {source}")
    target = DEST / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    source_hash = digest(source)
    if digest(target) != source_hash:
        raise ValueError(f"Copy verification failed: {source}")
    manifest.append({
        "original_path": str(source.resolve()),
        "package_path": relative.as_posix(),
        "size_bytes": source.stat().st_size,
        "sha256": source_hash,
    })


def validate_results() -> None:
    with (RUN / "user_window_recording/paired_runs.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    measured = [row for row in rows if row["warmup"] == "0"]
    if len(rows) != 6 or len(measured) != 5:
        raise ValueError("Expected six window WAV runs, including one warm-up")
    if any(row["original_transcript"] != "打開車窗" or row["projector_transcript"] != "打開車窗" for row in measured):
        raise ValueError("Window transcript evidence changed")
    summary = json.loads((RUN / "user_window_recording/summary.json").read_text(encoding="utf-8"))
    if summary["measured_runs"] != 5 or not (44.0 < summary["pooled"]["reduction_pct"] < 45.5):
        raise ValueError("Window latency summary changed")
    classification = json.loads((RUN / "user_window_recording/intent_dry_run.json").read_text(encoding="utf-8"))
    item = classification["results"][0]
    route = item["dry_run_route"]
    if item["transcript"] != "打開車窗" or not route["dry_run"] or route["status"] != "dry_run_ready":
        raise ValueError("Dry-run route evidence changed")
    skills = item["decision"].get("skills", [])
    if len(skills) != 1 or skills[0]["skill"] != "vehicle.window.all.set" or skills[0]["arguments"] != {"action": "open"}:
        raise ValueError("Window skill evidence changed")
    original = json.loads((RUN / "production_frontend/summary.json").read_text(encoding="utf-8"))
    if original["measured_runs"] != 12:
        raise ValueError("Expected 12 measured runs in the three-audio benchmark")


def main() -> None:
    if DEST.exists() or ARCHIVE.exists():
        raise FileExistsError("Deliverable already exists; refusing to overwrite it")
    validate_results()
    manifest: list[dict] = []

    # Preserve the evaluation's original relative layout and Markdown links.
    for source in sorted(path for path in RUN.rglob("*") if path.is_file()):
        copy_source(source, source.relative_to(ROOT), manifest)

    project_files = [
        "PROJECT_ARCHITECTURE_REPORT.md",
        "both_whisper_LLM.py",
        "speech_qwen_decoder.py",
        "llm_intent_classifier.py",
        "skill_router.py",
        "skill_registry.py",
        "start_vehicle_hmi_can.sh",
        "demov4.2_orin.py",
        "tools/benchmark_production_speech_frontend.py",
        "tools/check_speech_intent_dry_run.py",
        "tools/package_speech_projector_latency.py",
        "audio/test.wav",
        "audio/tts_examples/01_單一指令_開啟天窗.wav",
        "audio/tts_examples/03_三指令_開啟天窗_提高音量_降低溫度.wav",
    ]
    for relative in project_files:
        copy_source(ROOT / relative, Path(relative), manifest)
    copy_source(OCR_ROOT / "local_llm.py", Path("external_code/Unlimited-OCR/local_llm.py"), manifest)
    copy_source(USER_WAV, Path("audio/user_window_recording.wav"), manifest)

    model_records = []
    model_lines = [
        "# 模型資訊", "",
        "本包依使用者要求**不包含任何模型權重**。下列路徑是測試主機的原始位置；換機重現時須自行提供相同模型。", "",
    ]
    for label, model in MODELS:
        record = {
            "role": label,
            "name": model.name,
            "original_path": str(model),
            "size_bytes": model.stat().st_size,
            "sha256": digest(model),
        }
        model_records.append(record)
        model_lines += [
            f"## {label}", "",
            f"- 檔名：`{record['name']}`",
            f"- 原路徑：`{record['original_path']}`",
            f"- 大小：{record['size_bytes']:,} bytes",
            f"- SHA-256：`{record['sha256']}`", "",
        ]
    (DEST / "MODEL_INFO.md").write_text("\n".join(model_lines), encoding="utf-8")
    write_json(DEST / "provenance/model_manifest.json", model_records)

    versions = {}
    for name in ("faster-whisper", "ctranslate2", "llama-cpp-python", "torch", "safetensors", "numpy"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    write_json(DEST / "provenance/package_versions.json", versions)
    write_json(DEST / "provenance/source_manifest.json", manifest)

    report = [
        "# Whisper → Projector → Qwen 延遲與車控路由實測封存包", "",
        "## 指定錄音：打開車窗", "",
        "指定的 1.920 秒真人錄音在完整 Whisper 與現行 Projector＋Qwen 路徑中，暖機後各 5/5 次輸出「打開車窗」。完整 Whisper 平均 2,181.4 ms，現行路徑平均 1,207.4 ms，節省 **974.1 ms（44.7%；1.81 倍速）**。車載 Qwen 意圖分類輸出「打開全部車窗」，dry-run Router 通過 `vehicle.window.all.set(action=open)`，命令碼 `1201`。沒有實際送出 CAN。", "",
        "完整逐次數據、分類輸出及限制見 [指定錄音報告](evaluation_results/speech_projector_latency_20260925/user_window_recording/REPORT.md)。原音檔複本為 [user_window_recording.wav](audio/user_window_recording.wav)。", "",
        "## 三段音檔比較", "",
        "另三段不同長度音檔在正式 `SpeechQwenDecoder.transcribe()` 路徑上共 12 組有效配對，語音轉錄前段平均節省 795.3 ms（31.4%）。其中兩段合成車控音檔的轉錄明顯失真，不能用速度數字代表車控成功率。專案原有獨立 benchmark 的中性 Qwen 回答時間另有逐次 CSV；它不是正式 HMI／CAN 全流程。詳見 [三段比較報告與架構圖](evaluation_results/speech_projector_latency_20260925/REPORT.md)。", "",
        "## 檔案內容", "",
        "- `evaluation_results/speech_projector_latency_20260925/`：所有原始 CSV、JSON、兩份完整報告。",
        "- `audio/`：指定真人錄音、專案測試 WAV 及兩段合成指令 WAV。",
        "- `tools/`：正式語音測速、dry-run 意圖檢查及本封存腳本。",
        "- 專案根目錄與 `external_code/`：測試相關的車載原始碼快照與 Unlimited-OCR 的本機 Qwen wrapper。",
        "- `MODEL_INFO.md`：Whisper、WTL Projector、Qwen3.5-2B 模型名稱、原路徑、大小、SHA-256；**不含權重**。",
        "- `provenance/`：來源對照表、模型清單與軟體版本。",
        "- `SHA256SUMS.txt`：包內各檔雜湊。", "",
        "測試只包含已存在 WAV 到文字及單次 dry-run 分類／路由；沒有麥克風、喚醒、CAN 傳送或實車動作。指定音檔在 Dataset_Maker 目錄，尚未確認是否與 Projector 訓練資料重疊。", "",
    ]
    (DEST / "REPORT.md").write_text("\n".join(report), encoding="utf-8")
    (DEST / "README.md").write_text(
        "# 語音加速實測封存包\n\n先讀 `REPORT.md`。本包包含指定錄音、全部本輪原始測試結果、架構圖和重現程式；不含模型權重。\n",
        encoding="utf-8",
    )

    checksums = [
        f"{digest(path)}  {path.relative_to(DEST).as_posix()}"
        for path in sorted(path for path in DEST.rglob("*") if path.is_file())
    ]
    (DEST / "SHA256SUMS.txt").write_text("\n".join(checksums) + "\n", encoding="utf-8")
    if any(path.suffix.lower() in {".gguf", ".safetensors", ".bin", ".pt", ".pth"} for path in DEST.rglob("*") if path.is_file()):
        raise ValueError("Model weight file found in package")
    with tarfile.open(ARCHIVE, "w:gz") as tar:
        tar.add(DEST, arcname=NAME)
    print(json.dumps({
        "archive": str(ARCHIVE),
        "files": len(checksums) + 1,
        "archive_bytes": ARCHIVE.stat().st_size,
        "model_weights_included": False,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
