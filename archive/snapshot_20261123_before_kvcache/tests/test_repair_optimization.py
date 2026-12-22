"""Check faster repair retrieval/answers without loading inference models."""
from __future__ import annotations

import ast
from contextlib import nullcontext, redirect_stdout
from io import StringIO
import json
import re
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import vehicle_fault_rag_api as api
from repair_answer import generate_section_answers, spoken_repair_reply, manual_source_reply, general_knowledge_answer
from repair_text import source_warnings


class FastRepairRetrievalTests(unittest.TestCase):
    def test_battery_symptom_uses_complete_correct_section_without_loading_models(self):
        with patch.object(api, "get_engine", side_effect=AssertionError("unnecessary model load")):
            result = api.retrieve(api.RetrieveRequest(
                question="電池組溫度過高", original_question="電磁組有電，但溫度過高，要檢查哪裡？",
                e5_only=True, prefer_indexed_section=True,
            ))
        self.assertEqual(result.mode, "indexed_pdf_fast")
        self.assertIsNone(result.direct_answer)  # Qwen must still generate the symptom answer.
        self.assertEqual(result.section_title, "電池組溫度過高")
        self.assertEqual([item["page"] for item in result.sources], [8, 9])
        self.assertLess(len(result.context_lines), 25)
        context = result.messages[1]["content"]
        self.assertIn("系統斷電程序", context)
        self.assertIn("鋰離子電池組冷卻迴路", context)
        self.assertNotIn("目錄", context)
        self.assertNotIn("F-113", context)
        self.assertNotIn("驅動馬達", context)

    def test_named_fault_keeps_direct_manual_behavior(self):
        with patch.object(api, "get_engine", side_effect=AssertionError("unnecessary model load")):
            result = api.retrieve(api.RetrieveRequest(
                question="電池組溫度過高", e5_only=True, prefer_indexed_section=True,
            ))
        self.assertEqual(result.mode, "named_fault_original")
        self.assertIn("系統斷電程序", result.direct_answer)

    def test_unknown_heading_still_uses_semantic_retrieval(self):
        engine = Mock()
        engine.retrieve.return_value = {"status": "ok", "results": [
            {"page_start": 8, "content": "1 檢查接頭端子狀況\n檢查線束接頭。"},
        ]}
        with patch.object(api, "get_engine", return_value=engine):
            result = api.retrieve(api.RetrieveRequest(
                question="車輛偶爾有異音要檢查哪裡", e5_only=True, prefer_indexed_section=True,
            ))
        engine.retrieve.assert_called_once()
        self.assertEqual(result.mode, "dynamic_chunks")

    def test_legacy_index_table_of_contents_is_excluded(self):
        engine = Mock()
        engine.retrieve.return_value = {"status": "ok", "results": [
            {"page_start": 1, "content": "目錄\n電池組溫度過高 ........ 8\n煞車故障 ........ 9"},
            {"page_start": 8, "content": "1 檢查接頭端子狀況\n檢查線束接頭。"},
        ]}
        with patch.object(api, "get_engine", return_value=engine):
            context = api._retrieved_chunks_context("電池組檢查")
        self.assertEqual(context["pages"], [8])
        self.assertNotIn("目錄", str(context["lines"]))

    def test_bundled_index_requires_matching_pdf_fingerprint(self):
        self.assertEqual(api._default_vector_dir(), Path(__file__).resolve().parents[1] / "RAG/vector_toc_step")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "input").mkdir()
            (root / "input" / api.SOURCE_FILE).write_bytes(b"changed PDF")
            with patch.object(api, "OCR_ROOT", root):
                self.assertEqual(api._default_vector_dir(), root / "flash/vector")

    def test_default_warmup_prepares_documents_without_semantic_models(self):
        with patch.object(api, "_warmup_result", None), patch.object(api, "get_engine") as engine:
            result = api.warmup()
            self.assertFalse(result["semantic"])
            self.assertTrue(api.warmup()["cached"])
            engine.assert_not_called()

    def test_full_warmup_can_upgrade_document_warmup_and_is_reused(self):
        with patch.object(api, "_warmup_result", None), patch.object(api, "get_engine") as engine:
            api.warmup()
            self.assertTrue(api.warmup(semantic=True)["semantic"])
            self.assertTrue(api.warmup(semantic=True)["cached"])
            engine.return_value.retrieve.assert_called_once_with("電池組溫度過高", mode="detail")


class RepairNoticesAndSpeechTests(unittest.TestCase):
    def test_wrapped_warning_is_complete_and_empty_duplicates_disappear(self):
        rows = [
            {"text": "警告："}, {"text": "z 若要維修高壓電系統，請務必先執"},
            {"text": "行系統斷電程序。"}, {"text": "1. 將電源開關OFF。"},
            {"text": "警告：若要維修高壓電系統，請務必先執行系統斷電程序。"},
            {"text": "2. 檢查接頭。"}, {"text": "警告："},
        ]
        self.assertEqual(source_warnings(rows), ["警告：若要維修高壓電系統，請務必先執行系統斷電程序。"])

    def test_complete_source_warning_is_added_when_qwen_omits_it(self):
        grounding = {"sections": [{"title": "電池組溫度過高", "line_ids": ["P0008-L0001", "P0008-L0002", "P0008-L0003"]}],
                     "context_lines": [
                         {"id": "P0008-L0001", "text": "警告："},
                         {"id": "P0008-L0002", "text": "維修前必須執行系統斷電程序。"},
                         {"id": "P0008-L0003", "text": "1. 檢查接頭。"},
                     ]}
        answer = generate_section_answers(
            lambda _: {"answer": "1. 檢查接頭。[P0008-L0003]"}, grounding, "電池有電但溫度過高",
        )
        self.assertIn("警告：維修前必須執行系統斷電程序。", answer)
        self.assertEqual(answer.count("警告："), 1)

    def test_brief_voice_keeps_warning_and_first_whole_check(self):
        answer = ("電池組溫度過高 電池有電但溫度過高要檢查哪裡\n"
                  "警告：維修前必須執行系統斷電程序。請參閱3-XX，“維修前的斷電程序＂。\n"
                  "1. 檢查接頭端子是否損壞。\n2. 檢查電池組冷卻迴路是否洩漏。\n3. 檢查冷卻液位。")
        spoken = spoken_repair_reply(answer)
        self.assertIn("維修前必須執行系統斷電程序。", spoken)
        self.assertIn("檢查接頭端子是否損壞。", spoken)
        self.assertNotIn("3-XX", spoken)
        self.assertNotIn("電池有電但", spoken)
        self.assertNotIn("檢查冷卻液位", spoken)
        self.assertIn("請看畫面", spoken)
        self.assertLess(len(spoken), len(answer))

    def test_long_safety_notice_is_never_cut_to_fit_voice_budget(self):
        notice = "警告：" + "維修前必須執行系統斷電程序。" * 9
        answer = "電池組溫度過高\n" + notice + "\n1. 檢查接頭。"
        self.assertIn(notice, spoken_repair_reply(answer))

    def test_reference_with_additional_safety_requirement_is_retained(self):
        answer = "警告：請參閱第3章並完成系統斷電程序。\n1. 檢查接頭。"
        self.assertIn("請參閱第3章並完成系統斷電程序。", spoken_repair_reply(answer))

    def test_reference_followed_by_required_action_is_not_removed(self):
        answer = "警告：操作前要閱讀手冊。請參閱第3章，完成系統斷電後才能維修。\n1. 檢查接頭。"
        self.assertIn("完成系統斷電後才能維修。", spoken_repair_reply(answer))

    def test_ambiguous_components_are_not_spoken_without_their_identity(self):
        answer = "動力水泵\n1. 檢查動力水泵接頭。\n\n電池水泵\n1. 檢查電池水泵接頭。"
        spoken = spoken_repair_reply(answer)
        self.assertIn("動力水泵：檢查動力水泵接頭", spoken)
        self.assertIn("電池水泵：檢查電池水泵接頭", spoken)


class StartupWarmupTests(unittest.TestCase):
    def setUp(self):
        import os
        import time
        tree = ast.parse((Path(__file__).resolve().parents[1] / "demov4.2_orin.py").read_text())
        node = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                    and node.name == "warmup_repair_retrieval")
        self.requests = Mock()
        self.requests.post.return_value.json.return_value = {"ok": True}
        namespace = {"os": os, "time": time, "requests": self.requests}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "main-warmup", "exec"), namespace)
        self.warmup = namespace[node.name]

    def test_default_startup_prepares_only_document_lookup(self):
        with patch.dict("os.environ", {"YUNTECH_RAG_PREWARM": "1"}):
            self.warmup()
        self.assertEqual(self.requests.post.call_args.kwargs["params"], {"semantic": "false"})

    def test_optional_full_warmup_and_disable(self):
        with patch.dict("os.environ", {"YUNTECH_RAG_PREWARM": "full"}):
            self.warmup()
        self.assertEqual(self.requests.post.call_args.kwargs["params"], {"semantic": "true"})
        self.requests.reset_mock()
        with patch.dict("os.environ", {"YUNTECH_RAG_PREWARM": "0"}):
            self.warmup()
        self.requests.post.assert_not_called()

    def test_unavailable_api_does_not_prevent_hmi_startup(self):
        self.requests.post.side_effect = RuntimeError("unavailable")
        with patch.dict("os.environ", {"YUNTECH_RAG_PREWARM": "1"}):
            self.warmup()  # Errors are reported; startup can continue.


class RepairHandlerTests(unittest.TestCase):
    def run_handler(self, question, normalized, generator, retrieve, section_generator=generate_section_answers,
                    text_result=None):
        path = (Path(__file__).resolve().parents[1] / "demov4.2_orin.py")
        tree = ast.parse(path.read_text())
        handler = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                       and node.name == "process_qwen_command")
        speaker, dashboard, canbus, router = Mock(), Mock(), Mock(), Mock()
        classifier = Mock()
        classifier.classify.return_value = {"intent": "repair", "skills": [], "normalized_text": normalized}
        # Repair text answers stream to the HMI (逐字輸出) through stream_generate_result.
        if isinstance(text_result, BaseException):
            classifier.llm.stream_generate_result.side_effect = text_result
        else:
            final = text_result or {"answer": ""}
            answer = str(final.get("answer") or "")
            classifier.llm.stream_generate_result.side_effect = (
                lambda *_a, **_k: iter([answer[:n] for n in range(1, len(answer) + 1)]))
            classifier.llm.last_result = final
        self.classifier = classifier
        namespace = {
            "time": time, "json": json, "re": re,
            "LLM_LOCK": SimpleNamespace(voice=nullcontext), "TTS_LOCK": object(),
            "start_processing_ack": Mock(), "REPAIR_SPEECH": speaker,
            "retrieve_vehicle_fault_messages": retrieve,
            "generate_structured_repair": generator,
            "generate_section_answers": section_generator,
            "manual_source_reply": manual_source_reply,
            "general_knowledge_answer": general_knowledge_answer,
            "clean_llm_reply_text": lambda value: str(value or ""),
            "spoken_repair_reply": spoken_repair_reply,
        }
        exec(compile(ast.Module(body=[handler], type_ignores=[]), str(path), "exec"), namespace)
        with patch.object(api, "get_engine", side_effect=AssertionError("unnecessary model load")), redirect_stdout(StringIO()):
            ok = namespace[handler.name](
                question, source_language="zh", classifier=classifier, router=router,
                tts=object(), dashboard=dashboard, recorder=None, model=None,
                beam_size=1, task="transcribe", vad_filter=True, condition_on_previous_text=False,
                canbus=canbus, navigation_commands={}, real_execution=True, skill_executor=None,
            )
        self.assertTrue(ok)
        classifier.generate_conversation_reply.assert_not_called()
        router.route.assert_not_called()
        canbus.send.assert_not_called()
        return dashboard, speaker

    def retrieve(self, question, **options):
        self.assertTrue(options["prefer_indexed_section"])
        result = api.retrieve(api.RetrieveRequest(question=question, **options))
        self.assertIsNone(result.direct_answer)
        return result.messages, result.sources, result.model_dump()

    def test_fast_section_still_calls_qwen_and_keeps_full_text_on_screen(self):
        for question, budget in (("電池組有電但溫度過高，要檢查哪裡", 320),
                                 ("電池組有電但溫度過高，請列出完整查修步驟", 1800)):
            with self.subTest(question=question):
                generator = Mock(return_value={"answer":
                    "1. 檢查接頭端子是否損壞、彎曲、退出或腐蝕。[P0008-L0062]\n"
                    "2. 檢查冷卻迴路有無洩漏。[P0009-L0002]"})
                dashboard, speaker = self.run_handler(question, "電池組溫度過高", generator, self.retrieve)
                generator.assert_called_once()
                self.assertEqual(generator.call_args.kwargs["max_tokens"], budget)
                self.assertIn("檢查冷卻迴路", dashboard.add_chat_message.call_args.args[1])
                self.assertNotIn("檢查冷卻迴路", speaker.speak.call_args.args[1])
                self.assertIn("系統斷電程序", speaker.speak.call_args.args[1])

    def test_reported_pump_timeout_shows_nine_manual_checks_and_pages(self):
        generator = Mock(return_value={"answer": "", "finish_reason": "timeout"})
        dashboard, speaker = self.run_handler(
            "水滯沒電怎麼辦？", "鋰離子電池組電動水泵無作用", generator, self.retrieve,
        )
        generator.assert_called_once()
        reply = dashboard.add_chat_message.call_args.args[1]
        self.assertIn("已找到相關手冊內容", reply)
        self.assertIn("PDF 第 5,6,7 頁", reply)
        self.assertEqual(len(re.findall(r"^\d+\. ", reply, re.M)), 9)
        for word in ("保險絲", "電源電", "ECM", "VCU", "搭鐵", "控制訊"):
            self.assertIn(word, reply)
        self.assertNotIn("找不到", reply)
        self.assertIn("請看畫面", speaker.speak.call_args.args[1])
        self.assertTrue(any(call.args[0] == "已找到維修手冊" for call in dashboard.set_voice_text.call_args_list))

    def test_reported_second_answer_is_accepted_after_ocr_heading_fix(self):
        generator = Mock(return_value={"answer":
            "1. 檢查保險絲 FR-01 與 FR-15 是否燒毀，確認電源狀態。[P0005-L0095]\n"
            "2. 檢查保險絲 FR-01 與 FR-15 與 ECM 主電源繼電器之間電路導通性。[P0006-L0049]\n"
            "3. 檢查 ECM 主電源繼電器線圈側端子與接點側端子間是否有導通。[P0006-L0070]\n"
            "4. 檢查 VCU 與 ECM 主電源繼電器之間電路導通性。[P0006-L0080]\n"
            "5. 檢查 VCU 與電動水泵入口側線束接頭 F-113 之間電路導通性。[P0007-L0031]"})
        dashboard, _ = self.run_handler(
            "水滯沒電怎麼辦？", "鋰離子電池組電動水泵無作用", generator, self.retrieve,
        )
        generator.assert_called_once()
        reply = dashboard.add_chat_message.call_args.args[1]
        self.assertIn("FR-01", reply)
        self.assertIn("線圈側端子", reply)
        self.assertNotIn("摘錄", reply)
        self.assertNotIn("無法產生", reply)

    def test_processing_failure_after_retrieval_keeps_found_manual(self):
        dashboard, _ = self.run_handler(
            "電池組有電但溫度過高", "電池組溫度過高", Mock(), self.retrieve,
            section_generator=Mock(side_effect=RuntimeError("processing failed")),
        )
        reply = dashboard.add_chat_message.call_args.args[1]
        self.assertIn("已找到相關手冊內容", reply)
        self.assertIn("系統斷電程序", reply)
        self.assertNotIn("找不到", reply)

    def test_no_match_or_unavailable_service_answers_from_general_knowledge(self):
        for failure in (LookupError("no match"), RuntimeError("service offline")):
            with self.subTest(failure=failure):
                generator = Mock()
                dashboard, _ = self.run_handler(
                    "水泵怎麼了", "水泵故障", generator, Mock(side_effect=failure),
                    text_result={"answer": "可能是水泵馬達或保險絲異常，請交由技師檢查。"},
                )
                generator.assert_not_called()
                self.classifier.llm.stream_generate_result.assert_called_once()
                self.classifier.llm.generate_result.assert_not_called()
                # The first partial reaches the chat bubble while decoding.
                first = dashboard.stream_chat_message.call_args_list[0].args[0]
                self.assertTrue(first.startswith("維修手冊沒有相關內容"))
                reply = dashboard.add_chat_message.call_args.args[1]
                self.assertIn("維修手冊沒有相關內容，以下依一般常識回答", reply)
                self.assertIn("可能是水泵馬達或保險絲異常", reply)

    def test_llm_failure_keeps_distinct_fixed_messages(self):
        for failure, expected in ((LookupError("no match"), "找不到足夠相關"),
                                  (RuntimeError("service offline"), "無法讀取維修手冊")):
            with self.subTest(failure=failure):
                dashboard, _ = self.run_handler(
                    "水泵怎麼了", "水泵故障", Mock(), Mock(side_effect=failure),
                    text_result=RuntimeError("llm busy"),
                )
                self.assertIn(expected, dashboard.add_chat_message.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
