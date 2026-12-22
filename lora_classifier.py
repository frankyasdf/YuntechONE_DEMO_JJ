"""LLMIntentClassifier variant: short prompt + LoRA adapter applied only during classification.

The base GGUF stays shared with WTL / chat / repair generation. The adapter is
enabled on the llama context just for the classification call and cleared
afterwards; the KV cache is reset on both sides so no state computed with one
set of weights is reused by the other.
"""
from __future__ import annotations

import ctypes
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import llama_cpp  # noqa: E402

from llm_intent_classifier import LLMIntentClassifier  # noqa: E402

# Must match the system prompt used at training time exactly.
SHORT_SYSTEM = "你是中英車載語音路由器。只輸出一個短 JSON。"


class LoraIntentClassifier(LLMIntentClassifier):
    def __init__(self, *args: Any, lora_path: str | Path, **kwargs: Any) -> None:
        os.environ["YUNTECH_QWEN_PREFIX_CACHE"] = "0"  # short prompt: no prefix snapshot needed
        super().__init__(*args, **kwargs)
        llama = self.llm.model
        self._adapter = llama_cpp.llama_adapter_lora_init(llama._model.model, str(lora_path).encode("utf-8"))
        if not self._adapter:
            raise RuntimeError(f"無法載入 LoRA：{lora_path}")
        self.lora_path = str(lora_path)

    def warm_prefix_cache(self) -> None:  # not used with the short prompt
        return None

    def _classifier_messages(self, payload: dict[str, Any]) -> list[dict[str, str]]:
        return [
            {"role": "system", "content": SHORT_SYSTEM},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False, separators=(",", ":"))},
        ]

    def _set_adapter(self, enabled: bool) -> None:
        llama = self.llm.model
        if enabled:
            adapters = (llama_cpp.llama_adapter_lora_p_ctypes * 1)(self._adapter)
            scales = (ctypes.c_float * 1)(1.0)
            rc = llama_cpp.llama_set_adapters_lora(llama._ctx.ctx, adapters, 1, scales)
        else:
            rc = llama_cpp.llama_set_adapters_lora(llama._ctx.ctx, None, 0, None)
        if rc:
            raise RuntimeError(f"llama_set_adapters_lora 失敗 rc={rc}")
        llama.reset()  # drop KV computed under the other weights

    def _generate_classification(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        with self.llm._lock:
            self._set_adapter(True)
            try:
                result = self.llm.generate_result(messages, mode="fast", max_tokens=160)
            finally:
                self._set_adapter(False)
        return self._restore_evidence(result, messages)

    @staticmethod
    def _restore_evidence(result: dict[str, Any], messages: list[dict[str, str]]) -> dict[str, Any]:
        """v2 adapters do not emit "e" (it only echoed q); put the source text back for _normalize()."""
        try:
            q = json.loads(messages[-1]["content"])["q"]
            raw = json.loads(str(result.get("answer") or "").strip())
        except (ValueError, KeyError, TypeError):
            return result
        if not isinstance(raw, dict):
            return result
        if raw.get("k") == "repair":
            raw.setdefault("e", q)
        for item in raw.get("t") or []:
            if isinstance(item, dict):
                item.setdefault("e", q)
        result = dict(result)
        result["answer"] = json.dumps(raw, ensure_ascii=False, separators=(",", ":"))
        return result
