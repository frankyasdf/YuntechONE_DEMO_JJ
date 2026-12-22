"""Headings-only chapters (28-10) and RAG misses must still get an LLM answer, never the heading string.

No model is loaded and no CAN frame is sent.
"""

import unittest

from repair_answer import general_knowledge_answer, generate_section_answers
from vehicle_fault_rag_api import RetrieveRequest, retrieve


def voice_request(question, original=None):
    return RetrieveRequest(question=question, original_question=original or question,
                           e5_only=True, prefer_indexed_section=True)


GROUNDING = {
    "content_status": "headings_only",
    "section_title": "電流過大",
    "context_lines": [{"id": "P0010-L0001", "page": 10,
                       "text": "電流過大 一般處置 高壓線束絕緣測試 驅動馬達 電池組"}],
    "sections": [{"title": "電流過大", "pages": [10], "line_ids": ["P0010-L0001"]}],
}


def structured_must_not_run(_messages):
    raise AssertionError("headings-only chapters must not use the structured step generator")


class HeadingsOnlyRetrievalTests(unittest.TestCase):
    def test_page_10_chapters_are_flagged_and_not_direct(self):
        for question, original in [("電流過大", "電流過大怎麼查"),
                                   ("驅動馬達故障", "踩油門車子不會動"),
                                   ("高壓線束絕緣測試怎麼做", None)]:
            with self.subTest(question=question):
                result = retrieve(voice_request(question, original))
                self.assertTrue(result.found)
                self.assertEqual(result.content_status, "headings_only")
                self.assertIsNone(result.direct_answer)

    def test_chapters_with_procedures_are_unchanged(self):
        for question in ["電池組溫度過高", "冷卻風扇故障", "入檔異常", "煞車控制故障"]:
            with self.subTest(question=question):
                result = retrieve(voice_request(question))
                self.assertTrue(result.found)
                self.assertEqual(result.content_status, "ok")


class E5FullSectionTests(unittest.TestCase):
    def test_voice_e5_chunks_expand_to_complete_chapter(self):
        # Real case 2026-11-23: three overlapping cooling-fan chunks gave 3 (duplicated) directions.
        from unittest.mock import patch
        import vehicle_fault_rag_api as api
        path = ["冷卻風扇故障", "動力控制系統冷卻風扇不作動或持續作動"]
        engine = type("Engine", (), {"retrieve": lambda self, q, mode: {"status": "ok", "results": [
            {"content": "5 檢查保險絲", "page_start": 2, "page_end": 2, "source_metadata": {"section_path": path}},
            {"content": "6 檢查保險絲與風扇繼電器之間電路的導通性", "page_start": 2, "page_end": 3,
             "source_metadata": {"section_path": path}},
            {"content": "6 檢查保險絲與風扇繼電器之間電路的導通性", "page_start": 3, "page_end": 3,
             "source_metadata": {"section_path": path}},
        ]}})()
        with patch.object(api, "get_engine", return_value=engine):
            result = retrieve(voice_request("風扇不會轉，但是保險絲有電"))
        self.assertTrue(result.found)
        self.assertEqual(result.mode, "e5_full_section")
        self.assertEqual(result.section_title, "冷卻風扇故障")
        self.assertIsNone(result.direct_answer)
        from repair_text import source_check_groups
        self.assertEqual(len(source_check_groups(result.context_lines)), 13)


class OriginalHeadingTests(unittest.TestCase):
    def test_users_exact_heading_beats_wrong_normalized_fault(self):
        result = retrieve(voice_request("鋰離子電池組電動水泵無作用", "電動真空泵無作用的完整查修步驟"))
        self.assertEqual(result.section_title, "電動真空泵無作用")
        self.assertEqual([p for s in result.sections for p in s["pages"]], [9])


class HeadingsOnlyAnswerTests(unittest.TestCase):
    def test_llm_answers_from_general_knowledge_with_note(self):
        seen = {}

        def generate_text(messages):
            seen["messages"] = messages
            return {"answer": "可能是高壓元件絕緣不良。"}

        reply = generate_section_answers(structured_must_not_run, GROUNDING, "電流過大怎麼查",
                                         generate_text=generate_text)
        self.assertEqual(reply, "電流過大\n以下依一般常識回答。\n可能是高壓元件絕緣不良。"
                                "此問題涉及高壓電或行車安全系統，請交由專業技師處理。")
        self.assertIn("電流過大", seen["messages"][1]["content"])

    def test_llm_failure_falls_back_to_fixed_sentence(self):
        def broken(_messages):
            raise RuntimeError("model busy")

        reply = generate_section_answers(structured_must_not_run, GROUNDING, "電流過大怎麼查",
                                         generate_text=broken)
        self.assertEqual(reply, "電流過大\n維修手冊的「電流過大」章節只有標題，沒有載明查修步驟，請查閱完整維修手冊。")

    def test_without_text_generator_never_reads_heading_string(self):
        reply = generate_section_answers(structured_must_not_run, GROUNDING, "電流過大怎麼查")
        self.assertNotIn("一般處置 高壓線束絕緣測試", reply)


class GeneralKnowledgeAnswerTests(unittest.TestCase):
    def test_not_found_question_still_gets_an_answer(self):
        reply = general_knowledge_answer(
            lambda _m: {"answer": "可能是雨刷馬達或保險絲故障，可先確認雨刷保險絲。"}, "雨刷不會動")
        self.assertEqual(reply, "以下依一般常識回答。\n"
                                "可能是雨刷馬達或保險絲故障，可先確認雨刷保險絲。")

    def test_unrelated_topic_has_no_safety_reminder(self):
        reply = general_knowledge_answer(
            lambda _m: {"answer": "可能是雨刷馬達故障。若涉及高壓電或煞車系統，務必交由專業技師處理。"}, "雨刷不會動")
        self.assertEqual(reply, "以下依一般常識回答。\n可能是雨刷馬達故障。")

    def test_model_sentences_about_the_manual_are_removed(self):
        reply = general_knowledge_answer(
            lambda _m: {"answer": "若手冊無相關指引，可依經驗判斷。可能是胎壁損傷。"}, "輪胎胎壓不足")
        self.assertEqual(reply, "以下依一般常識回答。\n可能是胎壁損傷。")

    def test_safety_topic_gets_exactly_one_reminder(self):
        reply = general_knowledge_answer(
            lambda _m: {"answer": "可能是煞車油不足。請交由專業技師檢查。"}, "煞車踩起來軟軟的")
        self.assertTrue(reply.endswith("可能是煞車油不足。此問題涉及高壓電或行車安全系統，請交由專業技師處理。"))
        self.assertEqual(reply.count("技師"), 1)

    def test_truncated_answer_ends_on_a_full_sentence(self):
        reply = general_knowledge_answer(
            lambda _m: {"answer": "可能是雨刷馬達故障。也可能是連桿", "finish_reason": "length"}, "雨刷不會動")
        self.assertTrue(reply.endswith("可能是雨刷馬達故障。"))

    def test_english_note(self):
        reply = general_knowledge_answer(lambda _m: {"answer": "Check the wiper fuse."},
                                         "The wipers do not work", language="en")
        self.assertTrue(reply.startswith("The following is based on general knowledge."))

    def test_unavailable_llm_returns_empty_so_caller_uses_fixed_message(self):
        self.assertEqual(general_knowledge_answer(None, "雨刷不會動"), "")


if __name__ == "__main__":
    unittest.main()
