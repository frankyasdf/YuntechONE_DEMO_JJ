import unittest
from unittest.mock import Mock
from repair_answer import generate_repair_answer, generate_section_answers


class RepairAnswerTests(unittest.TestCase):
    def setUp(self):
        self.grounding = {
            "context_lines": [{"id": "P0004-L0001"}, {"id": "P0006-L0001"}],
            "sections": [
                {"title": "動力水泵", "pages": [4], "line_ids": ["P0004-L0001"]},
                {"title": "電池水泵", "pages": [6], "line_ids": ["P0006-L0001"]},
            ],
        }

    def test_bad_citation_retries_then_returns_valid_answer(self):
        calls = []
        def generate(messages):
            calls.append(messages)
            return {"answer": "查線路[P9999-L0001]" if len(calls) == 1 else
                    "動力水泵：查線路[P0004-L0001]\n電池水泵：查接頭[P0006-L0001]"}
        answer = generate_repair_answer(generate, [], self.grounding)
        self.assertEqual(len(calls), 2)
        self.assertIn("unknown_citation", calls[1][-1]["content"])
        self.assertEqual(answer, "動力水泵：查線路\n電池水泵：查接頭")

    def test_failure_returns_sources_not_raw_chunks(self):
        self.grounding["fallback_answer"] = "大量混雜原文"
        answer = generate_repair_answer(lambda _: {"answer": "沒有引用"}, [], self.grounding)
        self.assertIn("無法產生通過來源檢查", answer)
        self.assertIn("PDF 第 6 頁", answer)
        self.assertNotIn("大量混雜原文", answer)

    def test_omitted_second_component_is_rejected(self):
        answer = generate_repair_answer(lambda _: {"answer": "動力水泵[P0004-L0001]"}, [], self.grounding)
        self.assertIn("無法產生通過來源檢查", answer)

    def test_swapped_section_citations_are_rejected(self):
        answer = generate_repair_answer(lambda _: {"answer":
            "動力水泵：查接頭[P0006-L0001]\n電池水泵：查線路[P0004-L0001]"}, [], self.grounding)
        self.assertIn("無法產生通過來源檢查", answer)

    def test_shortened_headings_are_recovered_without_retry(self):
        self.grounding["sections"][0]["title"] = "動力控制系統電動水泵無作用"
        self.grounding["sections"][1]["title"] = "鋰離子電池組電動水泵無作用"
        calls = []
        def generate(messages):
            calls.append(messages)
            return {"answer": "動力水泵：查線路[P0004-L0001]\n電池水泵：查接頭[P0006-L0001]"}
        answer = generate_repair_answer(generate, [], self.grounding)
        self.assertEqual(len(calls), 1)
        self.assertIn("動力控制系統電動水泵無作用", answer)
        self.assertIn("鋰離子電池組電動水泵無作用", answer)

    def test_mixed_citations_cannot_be_used_to_invent_headings(self):
        answer = generate_repair_answer(lambda _: {"answer":
            "檢查水泵[P0004-L0001][P0006-L0001]"}, [], self.grounding)
        self.assertIn("無法產生通過來源檢查", answer)

    def test_sections_have_isolated_prompts_and_independent_answers(self):
        self.grounding["context_lines"][0]["text"] = "動力水泵專用資料"
        self.grounding["context_lines"][1]["text"] = "電池水泵專用資料"
        calls = []
        def generate(messages):
            calls.append(messages)
            content = messages[1]["content"]
            if "動力水泵專用資料" in content:
                self.assertNotIn("電池水泵專用資料", content)
                return {"answer": "查線路[P0004-L0001]"}
            self.assertNotIn("動力水泵專用資料", content)
            return {"answer": "查接頭[P0006-L0001]"}
        answer = generate_section_answers(generate, self.grounding, "水泵沒電怎麼修")
        self.assertEqual(len(calls), 2)
        self.assertEqual(answer, "動力水泵\n查線路\n\n電池水泵\n查接頭")

    def test_truncated_retry_starts_over_with_short_answer_instruction(self):
        calls = []
        grounding = {**self.grounding, "sections": self.grounding["sections"][:1]}
        def generate(messages):
            calls.append(messages)
            if len(calls) == 1:
                return {"answer": "未完成的步驟[P0004-L0001]", "finish_reason": "length"}
            self.assertNotIn("未完成的步驟", str(messages))
            self.assertIn("180字", messages[-1]["content"])
            return {"answer": "檢查電源[P0004-L0001]", "finish_reason": "stop"}
        self.assertEqual(generate_repair_answer(generate, [], grounding, concise=True), "檢查電源")

    def test_reversed_replacement_conclusion_not_accepted_as_summary(self):
        grounding = {**self.grounding, "sections": self.grounding["sections"][:1]}
        answer = generate_repair_answer(lambda _: {"answer":
            "檢查電壓，若為NG則更換EVPCU。[P0004-L0001]"}, [], grounding, concise=True)
        self.assertIn("無法產生通過來源檢查", answer)

    def test_source_warning_retained_even_when_model_omits_it(self):
        grounding = {"sections": [self.grounding["sections"][0]],
                     "context_lines": [{"id": "P0004-L0001", "text": "警告：維修前必須執行系統斷電程序。"}]}
        answer = generate_section_answers(lambda _: {"answer": "檢查接頭。[P0004-L0001]"}, grounding, "電池過熱")
        self.assertIn("警告：維修前必須執行系統斷電程序。", answer)

    def test_heading_only_answer_is_refined_into_concrete_source_supported_checks(self):
        lines = [
            {"id": "P0008-L0001", "text": "1 檢查接頭端子狀況"},
            {"id": "P0008-L0002", "text": "1. 檢查端子是否損壞、彎曲、退出或腐蝕。"},
            {"id": "P0009-L0001", "text": "2 檢查冷卻迴路狀況"},
            {"id": "P0009-L0002", "text": "1. 檢查冷卻迴路有無洩漏。"},
        ]
        grounding = {"context_lines": lines, "sections": [
            {"title": "電池組溫度過高", "pages": [8, 9], "line_ids": [line["id"] for line in lines]},
        ]}
        calls = []
        def generate(messages):
            calls.append(messages)
            if len(calls) == 1:
                return {"answer": "1. 檢查接頭端子狀況。[P0008-L0001]"}
            self.assertIn("不固定數量", messages[-1]["content"])
            return {"answer": "1. 檢查端子是否損壞、彎曲、退出或腐蝕。[P0008-L0002]\n"
                              "2. 檢查冷卻迴路有無洩漏。[P0009-L0002]"}
        answer = generate_repair_answer(generate, [], grounding, concise=True)
        self.assertEqual(len(calls), 2)
        self.assertIn("腐蝕", answer)
        self.assertIn("洩漏", answer)

    def test_specific_question_can_receive_one_detailed_answer_without_forcing_other_directions(self):
        grounding = {"context_lines": [
            {"id": "P0008-L0001", "text": "1 檢查端子狀況"},
            {"id": "P0008-L0002", "text": "1. 檢查端子是否腐蝕。"},
            {"id": "P0008-L0003", "text": "2 檢查冷卻迴路狀況"},
            {"id": "P0008-L0004", "text": "1. 檢查冷卻迴路有無洩漏。"},
        ], "sections": [{"title": "電池組溫度過高", "pages": [8],
                          "line_ids": [f"P0008-L{index:04d}" for index in range(1, 5)]}]}
        calls = []
        def generate(messages):
            calls.append(messages)
            return {"answer": "1. 檢查端子是否腐蝕。[P0008-L0002]"}
        self.assertIn("端子是否腐蝕", generate_repair_answer(generate, [], grounding, concise=True))
        self.assertEqual(len(calls), 1)

    def test_already_concrete_source_heading_is_accepted(self):
        grounding = {"context_lines": [
            {"id": "P0008-L0001", "text": "1 檢查電路是否短路到搭鐵"},
            {"id": "P0008-L0002", "text": "1. 檢查電路的導通性。"},
        ], "sections": [{"title": "電路故障", "pages": [8],
                          "line_ids": ["P0008-L0001", "P0008-L0002"]}]}
        calls = []
        def generate(messages):
            calls.append(messages)
            return {"answer": "1. 檢查電路是否短路到搭鐵。[P0008-L0001]"}
        self.assertIn("是否短路", generate_repair_answer(generate, [], grounding, concise=True))
        self.assertEqual(len(calls), 1)

    def test_ocr_space_in_concrete_heading_does_not_reject_conduction_check(self):
        grounding = {"context_lines": [
            {"id": "P0006-L0075", "text": "6 檢查VCU與ECM主電源繼電器之間電路的導 通性"},
            {"id": "P0006-L0080", "text": "3. 檢查VCU與ECM主電源繼電器之間電路的導通性。"},
        ], "sections": [{"title": "水泵無作用", "pages": [6],
                          "line_ids": ["P0006-L0075", "P0006-L0080"]}]}
        generate = Mock(return_value={"answer":
            "1. 檢查 VCU 與 ECM 主電源繼電器之間電路導通性。[P0006-L0080]"})
        answer = generate_repair_answer(generate, [], grounding, concise=True)
        generate.assert_called_once()
        self.assertIn("電路導通性", answer)
        self.assertNotIn("摘錄", answer)

    def test_voice_failure_uses_all_source_checks_without_a_second_generation(self):
        lines = [
            {"id": "P0008-L0001", "text": "警告：維修前必須執行系統斷電程序。"},
            {"id": "P0008-L0002", "text": "1 檢查接頭端子狀況"},
            {"id": "P0008-L0003", "text": "1. 檢查端子是否損壞、彎曲或腐蝕。"},
            {"id": "P0008-L0004", "text": "否 Ø 更換元件，檢查其他系統。"},
            {"id": "P0009-L0001", "text": "2 檢查冷卻迴路狀況"},
            {"id": "P0009-L0002", "text": "1. 檢查冷卻迴路有無洩漏。 表格雜訊"},
        ]
        grounding = {"context_lines": lines, "sections": [
            {"title": "電池組溫度過高", "pages": [8, 9], "line_ids": [line["id"] for line in lines]}]}
        for failure in ({"answer": "", "finish_reason": "timeout"},
                        {"answer": "", "finish_reason": "length"},
                        {"answer": "1. 檢查端子。[P9999-L0001]"}, RuntimeError("inference failed")):
            with self.subTest(failure=failure):
                generate = Mock(side_effect=failure) if isinstance(failure, Exception) else Mock(return_value=failure)
                answer = generate_section_answers(generate, grounding, "電池組有電但溫度過高")
                generate.assert_called_once()
                self.assertIn("已找到相關手冊內容", answer)
                self.assertIn("PDF 第 8,9 頁", answer)
                self.assertIn("損壞、彎曲或腐蝕", answer)
                self.assertIn("有無洩漏", answer)
                self.assertEqual(answer.count("警告："), 1)
                self.assertNotIn("查無", answer)
                self.assertNotIn("表格雜訊", answer)
                self.assertNotIn("更換元件", answer)
                self.assertNotIn("P9999", answer)

    def test_full_flow_fallback_preserves_switch_conditions_and_branches(self):
        lines = [
            {"id": "P0008-L0001", "text": "1 檢查電源電路"},
            {"id": "P0008-L0002", "text": "1. 將電源開關OFF。"},
            {"id": "P0008-L0003", "text": "2. 檢查電路的導通性。"},
            {"id": "P0008-L0004", "text": "OK Ø 到2。"},
            {"id": "P0008-L0005", "text": "NG Ø 修理線束或接頭。"},
        ]
        grounding = {"context_lines": lines, "sections": [
            {"title": "水泵無作用", "pages": [8], "line_ids": [line["id"] for line in lines]}]}
        generate = Mock(return_value={"answer": "", "finish_reason": "timeout"})
        answer = generate_section_answers(generate, grounding, "請列出完整查修步驟")
        generate.assert_called_once()
        for line in lines:
            self.assertIn(line["text"], answer)
