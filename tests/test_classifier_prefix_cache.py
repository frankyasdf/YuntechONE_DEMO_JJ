"""Classifier prefix KV snapshot: reuse, rebuild on prompt change, fallback, and opt-out.

No model is loaded and no CAN frame is sent.
"""
import os
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import llm_intent_classifier as module


class FakeModel:
    """Tokenizes one character per token; records eval/load calls."""

    def __init__(self):
        self.calls = []

    def tokenize(self, data, special=True):
        return list(data.decode("utf-8"))

    def reset(self):
        self.calls.append("reset")

    def eval(self, tokens):
        self.calls.append(("eval", len(tokens)))

    def save_state(self):
        self.calls.append("save")
        return object()

    def load_state(self, state):
        self.calls.append("load")


def classifier(model=None):
    instance = module.LLMIntentClassifier.__new__(module.LLMIntentClassifier)
    instance.tool_id_to_skill = {i: item["skill"] for i, item in enumerate(module._full_catalog())}
    instance.catalog = module._compact_catalog()
    instance.fault_catalog = module._fault_catalog_with_examples()
    instance.model_path = Path("/unused/model.gguf")
    model = model or FakeModel()
    instance.llm = SimpleNamespace(
        model=model, _lock=threading.RLock(),
        _build_qwen_prompt=lambda messages, thinking=False: "".join(
            f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in messages),
        generate_result=Mock(return_value={"answer": '{"k":"other","n":"x","r":"","t":[]}'}),
    )
    return instance, model


class PrefixCacheTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.dict(os.environ, {"YUNTECH_QWEN_PREFIX_CACHE": "1"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_prefix_built_once_and_loaded_before_every_classification(self):
        c, model = classifier()
        c.warm_prefix_cache()
        built = [call for call in model.calls if isinstance(call, tuple)]
        self.assertEqual(len(built), 1)
        model.calls.clear()
        c.classify("今天天氣如何")
        c.classify("講個笑話")
        self.assertEqual(model.calls, ["load", "load"])  # no re-eval of the fixed prefix
        self.assertEqual(c.llm.generate_result.call_count, 2)

    def test_prefix_excludes_the_final_user_payload(self):
        c, model = classifier()
        c.classify("今天天氣如何")
        prefix_len = next(call[1] for call in model.calls if isinstance(call, tuple))
        prompt = c.llm._build_qwen_prompt(c._classifier_messages({"l": "zh", "q": "今天天氣如何"}))
        self.assertEqual(prompt[:prefix_len], prompt[:prompt.rfind("<|im_start|>user")])
        self.assertNotIn("今天天氣如何", prompt[:prefix_len])

    def test_prompt_change_rebuilds_the_snapshot(self):
        c, model = classifier()
        c.classify("今天天氣如何")
        c.catalog = c.catalog[:-1]  # e.g. a control tool was removed
        c.classify("今天天氣如何")
        self.assertEqual(sum(isinstance(call, tuple) for call in model.calls), 2)

    def test_failure_falls_back_to_full_prompt_and_stays_disabled(self):
        model = FakeModel()
        model.load_state = Mock(side_effect=RuntimeError("state mismatch"))
        c, _ = classifier(model)
        decision = c.classify("今天天氣如何")
        self.assertEqual(decision["intent"], "other")
        self.assertTrue(c._prefix_cache_failed)
        model.calls.clear()
        c.classify("講個笑話")
        self.assertEqual(model.calls, [])  # cache no longer touched
        self.assertEqual(c.llm.generate_result.call_count, 2)

    def test_env_flag_disables_cache(self):
        with patch.dict(os.environ, {"YUNTECH_QWEN_PREFIX_CACHE": "0"}):
            c, model = classifier()
            c.warm_prefix_cache()
            c.classify("今天天氣如何")
        self.assertEqual(model.calls, [])


if __name__ == "__main__":
    unittest.main()
