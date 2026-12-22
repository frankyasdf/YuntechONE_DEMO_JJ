import json
import copy
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from repair_generation import generate_structured_repair


class RepairGenerationTests(unittest.TestCase):
    def test_grammar_restricts_sources_and_renderer_attaches_citations(self):
        model = Mock()
        model.tokenize.return_value = [1] * 20
        model.create_completion.return_value = {"choices": [{"finish_reason": "stop", "text":
            json.dumps({"items": [{"text": "檢查接頭。", "sources": [1]}]})}]}
        llm = SimpleNamespace(model=model, n_ctx=8192, _lock=threading.Lock(),
                              _build_qwen_prompt=lambda m, **kw: str(m))
        messages = [{"role": "user", "content": "[P0008-L0041] 檢查接頭。"}]
        with patch("llama_cpp.LlamaGrammar.from_json_schema") as grammar:
            result = generate_structured_repair(llm, messages)
            schema = json.loads(grammar.call_args.args[0])
            allowed = schema["properties"]["items"]["items"]["properties"]["sources"]["items"]["enum"]
            self.assertEqual(allowed, [1])
        self.assertEqual(result["answer"], "1. 檢查接頭。[P0008-L0041]")
        self.assertEqual(model.create_completion.call_args.kwargs["max_tokens"], 320)

    def test_numeric_sources_expand_back_in_order_without_mutating_input(self):
        messages = [{"role": "user", "content": "[P0008-L0041] 檢查接頭。\n[P0009-L0002] 檢查冷卻迴路。"}]
        before = copy.deepcopy(messages)
        model = Mock()
        model.tokenize.return_value = [1] * 20
        model.create_completion.return_value = {"choices": [{"finish_reason": "stop", "text":
            json.dumps({"items": [{"text": "檢查冷卻迴路與接頭。", "sources": [2, 1]}]})}]}
        llm = SimpleNamespace(model=model, n_ctx=8192, _lock=threading.Lock(),
                              _build_qwen_prompt=lambda m, **kw: str(m))
        with patch("llama_cpp.LlamaGrammar.from_json_schema"):
            result = generate_structured_repair(llm, messages)
        self.assertEqual(result["answer"], "1. 檢查冷卻迴路與接頭。[P0009-L0002][P0008-L0041]")
        prompt = model.create_completion.call_args.kwargs["prompt"]
        self.assertIn("[1] 檢查接頭", prompt)
        self.assertNotIn("P0008-L0041", prompt)
        self.assertEqual(messages, before)

    def test_full_procedure_retains_larger_output_budget(self):
        model = Mock()
        model.tokenize.return_value = [1]
        model.create_completion.return_value = {"choices": [{"finish_reason": "stop", "text":
            json.dumps({"items": [{"text": "檢查接頭。", "sources": [1]}]})}]}
        llm = SimpleNamespace(model=model, n_ctx=8192, _lock=threading.Lock(),
                              _build_qwen_prompt=lambda m, **kw: str(m))
        with patch("llama_cpp.LlamaGrammar.from_json_schema") as grammar:
            generate_structured_repair(llm, [{"role": "user", "content": "[P0008-L0041] 檢查接頭。"}], max_tokens=1800)
        schema = json.loads(grammar.call_args.args[0])
        self.assertNotIn("maxItems", schema["properties"]["items"])
        self.assertEqual(model.create_completion.call_args.kwargs["max_tokens"], 1800)

    def test_numeric_reference_grammar_compiles_with_real_parser(self):
        from llama_cpp import LlamaGrammar
        model = Mock()
        model.tokenize.return_value = [1]
        model.create_completion.return_value = {"choices": [{"finish_reason": "stop", "text":
            json.dumps({"items": [{"text": "檢查接頭。", "sources": [1]}]})}]}
        llm = SimpleNamespace(model=model, n_ctx=8192, _lock=threading.Lock(),
                              _build_qwen_prompt=lambda m, **kw: str(m))
        result = generate_structured_repair(llm, [{"role": "user", "content": "[P0008-L0041] 檢查接頭。"}])
        self.assertIsInstance(model.create_completion.call_args.kwargs["grammar"], LlamaGrammar)
        self.assertIn("[P0008-L0041]", result["answer"])

    def test_truncated_json_is_not_rendered(self):
        model = Mock()
        model.tokenize.return_value = [1]
        model.create_completion.return_value = {"choices": [{"finish_reason": "length", "text": '{"items":['}]}
        llm = SimpleNamespace(model=model, n_ctx=8192, _lock=threading.Lock(),
                              _build_qwen_prompt=lambda m, **kw: str(m))
        with patch("llama_cpp.LlamaGrammar.from_json_schema"):
            result = generate_structured_repair(llm, [{"role": "user", "content": "[P0008-L0041] 檢查接頭。"}])
        self.assertEqual(result, {"answer": "", "finish_reason": "length"})

    def test_summary_has_no_fixed_item_count_for_four_source_directions(self):
        rows = []
        for index in range(1, 5):
            rows.extend([f"[P0008-L{index * 2:04d}] {index} 檢查元件{index}狀況",
                         f"[P0008-L{index * 2 + 1:04d}] 1. 檢查元件{index}是否損壞。"])
        model = Mock()
        model.tokenize.return_value = [1]
        model.create_completion.return_value = {"choices": [{"finish_reason": "stop", "text":
            json.dumps({"items": [{"text": f"檢查元件{index}是否損壞。", "sources": [index * 2]}
                                  for index in range(1, 5)]})}]}
        llm = SimpleNamespace(model=model, n_ctx=8192, _lock=threading.Lock(),
                              _build_qwen_prompt=lambda messages, **kwargs: str(messages))
        with patch("llama_cpp.LlamaGrammar.from_json_schema") as grammar:
            result = generate_structured_repair(llm, [{"role": "user", "content": "\n".join(rows)}])
        items = json.loads(grammar.call_args.args[0])["properties"]["items"]
        self.assertEqual(items["minItems"], 1)
        self.assertEqual(items["maxItems"], 4)
        self.assertNotIn("prefixItems", items)
        self.assertEqual(len(result["answer"].splitlines()), 4)
        self.assertEqual(model.create_completion.call_args.kwargs["max_tokens"], 320)

    def test_deadline_stops_decode_and_does_not_parse_partial_json(self):
        now = [0.0]
        model = Mock()
        model.tokenize.return_value = [1]

        def complete(**options):
            stop = options["stopping_criteria"]
            now[0] = 11.9
            self.assertFalse(stop([], []))
            now[0] = 12.1
            self.assertTrue(stop([], []))
            # llama.cpp reports a stopping-criteria break as "stop", even
            # when the JSON is incomplete. It must still be treated as timeout.
            return {"choices": [{"finish_reason": "stop", "text": '{"items":['}]}

        model.create_completion.side_effect = complete
        llm = SimpleNamespace(model=model, n_ctx=8192, _lock=threading.Lock(),
                              _build_qwen_prompt=lambda messages, **kwargs: str(messages))
        with patch("repair_generation.time.perf_counter", side_effect=lambda: now[0]):
            result = generate_structured_repair(llm, [{"role": "user", "content": "[P0008-L0041] 檢查接頭。"}])
        self.assertEqual(result, {"answer": "", "finish_reason": "timeout"})
        model.create_completion.assert_called_once()

    def test_nine_direction_chapter_never_inflates_token_budget(self):
        rows = []
        for index in range(1, 10):
            rows.extend([f"[P0008-L{index * 2:04d}] {index} 檢查元件{index}狀況",
                         f"[P0008-L{index * 2 + 1:04d}] 1. 檢查元件{index}是否損壞。"])
        model = Mock()
        model.tokenize.return_value = [1]
        model.create_completion.return_value = {"choices": [{"finish_reason": "length", "text": '{"items":['}]}
        llm = SimpleNamespace(model=model, n_ctx=8192, _lock=threading.Lock(),
                              _build_qwen_prompt=lambda messages, **kwargs: str(messages))
        # Compile the chapter-dependent ceiling using the actual parser.
        result = generate_structured_repair(llm, [{"role": "user", "content": "\n".join(rows)}])
        self.assertEqual(result["finish_reason"], "length")
        self.assertEqual(model.create_completion.call_args.kwargs["max_tokens"], 320)
