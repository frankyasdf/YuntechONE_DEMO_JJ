#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
LLM_PYTHON="/home/nvidia/miniconda3/envs/LLM/bin/python"
ASR_BACKEND="${YUNTECH_ASR_BACKEND:-wtl}"
INTENT_MODE="${YUNTECH_INTENT_MODE:-prompt}"

usage() {
    cat <<'EOF'
用法：./start_vehicle_hmi_can.sh [--asr wtl|whisper] [--intent prompt|lora]

  --asr wtl         Whisper Encoder → WTL Projector → Qwen 解碼（預設）
  --asr whisper     完整 Whisper Encoder + Decoder → 文字 → Qwen
  --intent prompt   意圖分類用原本的長規則 prompt（預設）
  --intent lora     意圖分類用微調 LoRA（finetune/adapters/qwen35_2b_intent_lora_v2_f16.gguf）
  -h, --help        顯示使用方式，不啟動 HMI

不帶參數時維持 WTL + 原本 prompt。也可用 YUNTECH_ASR_BACKEND、YUNTECH_INTENT_MODE
指定此輪啟動模式；命令列參數優先，結束後不會修改下一次啟動的預設值。
要換其他 LoRA 檔：YUNTECH_INTENT_LORA=路徑 ./start_vehicle_hmi_can.sh --intent lora
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --asr)
            if [[ $# -lt 2 ]]; then
                echo "錯誤：--asr 後需指定 wtl 或 whisper。" >&2
                exit 2
            fi
            ASR_BACKEND="$2"
            shift 2
            ;;
        --asr=*)
            ASR_BACKEND="${1#--asr=}"
            shift
            ;;
        --intent)
            if [[ $# -lt 2 ]]; then
                echo "錯誤：--intent 後需指定 prompt 或 lora。" >&2
                exit 2
            fi
            INTENT_MODE="$2"
            shift 2
            ;;
        --intent=*)
            INTENT_MODE="${1#--intent=}"
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "錯誤：不支援的參數：$1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

case "$ASR_BACKEND" in
    wtl|whisper) ;;
    *)
        echo "錯誤：不支援的 ASR 模式：$ASR_BACKEND（請選 wtl 或 whisper）。" >&2
        exit 2
        ;;
esac
export YUNTECH_ASR_BACKEND="$ASR_BACKEND"

case "$INTENT_MODE" in
    prompt|lora) ;;
    *)
        echo "錯誤：不支援的意圖分類模式：$INTENT_MODE（請選 prompt 或 lora）。" >&2
        exit 2
        ;;
esac
export YUNTECH_INTENT_MODE="$INTENT_MODE"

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
# 開機時預先載入 E5 + Reranker，避免第一次手冊沒命中時多等約 20 秒。
# 設 YUNTECH_RAG_PREWARM=1 可只預熱章節查詢（開機較快）。
export YUNTECH_RAG_PREWARM="${YUNTECH_RAG_PREWARM:-full}"

"$LLM_PYTHON" -m uvicorn vehicle_fault_rag_api:app \
    --host 127.0.0.1 --port 8010 --log-level warning &
RAG_API_PID=$!

cleanup() {
    kill "$RAG_API_PID" 2>/dev/null || true
    wait "$RAG_API_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "啟動 Vehicle HMI（LLM、維修手冊 RAG、CAN 顯示、實際車控）..."
echo "語音辨識模式：$YUNTECH_ASR_BACKEND"
"$LLM_PYTHON" demov4.2_orin.py
