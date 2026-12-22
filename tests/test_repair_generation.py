"""Line-based repair generation (no llama.cpp grammar) with streaming display.

The grammar-constrained JSON version was removed on 2026-11-23: it decoded ~4x
slower on Orin. The original grammar tests are in archive/backup_20261123/.
"""
import copy
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from repair_answer import generate_repair_answer
from repair_generation import display_partial, generate_structured_repair, parse_repair_lines


def chunks(text, finish="stop", size=3):
    pieces = [text[i:i + size] for i in range(0, len(text), size)] or [""]
    for index, piece in enumerate(pieces):
        yield {"choices": [{"text": piece, "finish_reason": finish if index == len(pieces) - 1 else None}]}


def fake_llm(text, finish="stop"):
    model = Mock()
    model.tokenize.return_value = [1] * 20
    model.create_completion.side_effect = lambda **_kw: chunks(text, finish)
    return SimpleNamespace(model=model, n_ctx=8192, _lock=threading.Lock(),
                           _build_qwen_prompt=lambda m, **kw: str(m)), model


def chapter(count):
    rows = []
    for index in range(1, count + 1):
        rows.extend([f"[P0008-L{index * 2:04d}] {index} 檢查元件{index}狀況",
                     f"[P0008-L{index * 2 + 1:04d}] 1. 檢查元件{index}是否損壞。"])
    return [{"role": "user", "content": "\n".join(rows)}]


class RepairGenerationTests(unittest.TestCase):
    def test_no_grammar_and_numeric_sources_expand_back(self):
        messages = [{"role": "user", "content": "[P0008-L0041] 檢查接頭。\n[P0009-L0002] 檢查冷卻迴路。"}]
        before = copy.deepcopy(messages)
        llm, model = fake_llm("檢查冷卻迴路與接頭[2][1]\n")
        result = generate_structured_repair(llm, messages)
        self.assertEqual(result["answer"], "1. 檢查冷卻迴路與接頭[P0009-L0002][P0008-L0041]")
        options = model.create_completion.call_args.kwargs
        self.assertNotIn("grammar", options)
        self.assertTrue(options["stream"])
        self.assertIn("[1] 檢查接頭", options["prompt"])
        self.assertNotIn("P0008-L0041", options["prompt"])
        self.assertEqual(messages, before)

    def test_prompt_requires_every_direction(self):
        llm, model = fake_llm("檢查元件1是否損壞[2]\n")
        generate_structured_repair(llm, chapter(4))
        prompt = model.create_completion.call_args.kwargs["prompt"]
        self.assertIn("共有以下 4 個檢查方向，必須依序全部列出", prompt)

    def test_budget_and_deadline_scale_with_direction_count(self):
        llm, model = fake_llm("檢查元件1是否損壞[2]\n")
        generate_structured_repair(llm, chapter(13))
        self.assertEqual(model.create_completion.call_args.kwargs["max_tokens"], 40 * 13 + 32)
        llm, model = fake_llm("檢查接頭[1]\n")
        generate_structured_repair(llm, [{"role": "user", "content": "[P0008-L0041] 檢查接頭。"}])
        self.assertEqual(model.create_completion.call_args.kwargs["max_tokens"], 320)

    def test_full_procedure_retains_larger_output_budget(self):
        llm, model = fake_llm("檢查接頭[1]\n")
        generate_structured_repair(llm, [{"role": "user", "content": "[P0008-L0041] 檢查接頭。"}], max_tokens=1800)
        self.assertEqual(model.create_completion.call_args.kwargs["max_tokens"], 1800)

    def test_stream_shows_numbered_text_without_source_numbers(self):
        llm, _ = fake_llm("檢查保險絲是否燒毀[3]\n檢查繼電器[4][5]\n")
        shown = []
        generate_structured_repair(llm, [{"role": "user", "content":
            "[P0001-L0001] a\n[P0001-L0002] b\n[P0001-L0003] c\n[P0001-L0004] d\n[P0001-L0005] e"}],
            on_text=shown.append)
        self.assertGreater(len(shown), 3)
        self.assertEqual(shown[-1], "1. 檢查保險絲是否燒毀\n2. 檢查繼電器")
        self.assertTrue(all("[" not in partial for partial in shown))

    def test_unknown_numbers_and_uncited_lines_are_dropped(self):
        answer = parse_repair_lines("說明文字\n1. 檢查接頭[1][9]\n檢查電壓\n", {1: "P0008-L0041"})
        self.assertEqual(answer, "1. 檢查接頭[P0008-L0041]")
        self.assertEqual(display_partial("1. 檢查接頭[1"), "1. 檢查接頭")

    def test_copied_basis_word_and_duplicate_items_are_removed(self):
        answer = parse_repair_lines("檢查保險絲是否燒毀，依據[1]\n檢查VCU導通性[2]\n檢查 VCU導通性[2]\n",
                                    {1: "P0002-L0083", 2: "P0003-L0055"})
        self.assertEqual(answer, "1. 檢查保險絲是否燒毀[P0002-L0083]\n2. 檢查VCU導通性[P0003-L0055]")
        self.assertEqual(display_partial("檢查保險絲是否燒毀，依據[1]"), "1. 檢查保險絲是否燒毀")

    def test_truncated_output_is_not_rendered(self):
        llm, _ = fake_llm("檢查接頭[1]\n檢查", finish="length")
        result = generate_structured_repair(llm, [{"role": "user", "content": "[P0008-L0041] 檢查接頭。"}])
        self.assertEqual(result, {"answer": "", "finish_reason": "length"})

    def test_deadline_stops_decode(self):
        now = [0.0]
        model = Mock()
        model.tokenize.return_value = [1]

        def complete(**options):
            stop = options["stopping_criteria"]
            now[0] = 11.9
            self.assertFalse(stop([], []))
            now[0] = 12.1
            self.assertTrue(stop([], []))
            return chunks("檢查接頭[1]")

        model.create_completion.side_effect = complete
        llm = SimpleNamespace(model=model, n_ctx=8192, _lock=threading.Lock(),
                              _build_qwen_prompt=lambda messages, **kwargs: str(messages))
        with patch("repair_generation.time.perf_counter", side_effect=lambda: now[0]):
            result = generate_structured_repair(llm, [{"role": "user", "content": "[P0008-L0041] 檢查接頭。"}])
        self.assertEqual(result, {"answer": "", "finish_reason": "timeout"})


class DirectionCompletionTests(unittest.TestCase):
    def test_missing_directions_are_filled_from_manual_in_order(self):
        lines = [{"id": f"P0008-L{index:04d}", "page": 8, "text": text} for index, text in enumerate([
            "1 檢查保險絲", "1. 檢查保險絲是否燒毀。",
            "2 檢查繼電器", "1. 檢查繼電器線圈端子之間是否導通。",
            "3 檢查搭鐵", "1. 檢查搭鐵電 路是否斷路。",
        ], start=1)]
        grounding = {"context_lines": lines,
                     "sections": [{"title": "測試", "line_ids": [line["id"] for line in lines]}]}
        llm_answer = "1. 檢查繼電器線圈是否導通[P0008-L0004]"
        reply = generate_repair_answer(lambda _m: {"answer": llm_answer, "finish_reason": "stop"},
                                       [], grounding, concise=True, max_attempts=1)
        self.assertEqual(reply, "1. 檢查保險絲：檢查保險絲是否燒毀。\n"
                                "2. 檢查繼電器線圈是否導通\n"
                                "3. 檢查搭鐵：檢查搭鐵電路是否斷路。")


if __name__ == "__main__":
    unittest.main()
