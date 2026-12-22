#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
LLM_PYTHON="/home/nvidia/miniconda3/envs/LLM/bin/python"

if [[ ! -x "$LLM_PYTHON" ]]; then
    echo "錯誤：找不到 LLM Conda 環境的 Python：$LLM_PYTHON" >&2
    exit 1
fi

cd "$SCRIPT_DIR"

# 強制使用本機模型，避免無網路時連線 Hugging Face 並反覆重試。
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1

# 開啟 HMI CAN 車況接收及實際 CAN 車控命令。
export VEHICLE_HMI_ENABLE_CAN=1
export YUNTECH_REAL_EXECUTION=1
export YUNTECH_MUSIC_DIR="${YUNTECH_MUSIC_DIR:-$SCRIPT_DIR/歌單}"
export YUNTECH_REPAIR_MANUAL="${YUNTECH_REPAIR_MANUAL:-故障查修.pdf}"
export YUNTECH_FAULT_RAG_URL="http://127.0.0.1:8010/api/retrieve"

"$LLM_PYTHON" -m uvicorn vehicle_fault_rag_api:app \
    --host 127.0.0.1 --port 8010 --log-level warning &
RAG_API_PID=$!

cleanup() {
    kill "$RAG_API_PID" 2>/dev/null || true
    wait "$RAG_API_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "啟動 Vehicle HMI（LLM、維修手冊 RAG、CAN 顯示、實際車控）..."
"$LLM_PYTHON" demov4.2_orin.py
