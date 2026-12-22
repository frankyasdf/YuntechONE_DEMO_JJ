"""Regression checks against the configured OCR repair manual (no LLM needed)."""

import unittest

from vehicle_fault_rag_api import RetrieveRequest, retrieve


class VehicleFaultRetrievalTests(unittest.TestCase):
    def test_battery_temperature_uses_complete_battery_section(self):
        questions = [
            "電池溫度過高",
            "電池組溫度過高",
            "請問電池溫度過高該怎麼處理？",
            "車輛偵測到「電池溫度過高」，目前數值 60.2°C。"
            "請只根據故障查修手冊說明安全注意事項與建議查修方向，"
            "用繁體中文簡短回答；不得宣稱已完成檢修。",
        ]
        for question in questions:
            with self.subTest(question=question):
                result = retrieve(RetrieveRequest(question=question, grouped_sections=True))
                self.assertTrue(result.found)
                self.assertEqual(result.section_title, "電池組溫度過高")
                if question in {"電池溫度過高", "電池組溫度過高"}:
                    self.assertIsNotNone(result.direct_answer)
                answer = result.messages[1]["content"]
                self.assertIn("系統斷電程序", answer)
                self.assertIn("1 檢查接頭端子狀況", answer)
                self.assertIn("2 檢查鋰離子電池組冷卻迴路狀況", answer)
                self.assertIn("否 Ø 到2。", answer)
                self.assertIn("否 Ø 更換鋰離子電池組", answer)
                self.assertNotIn("F-123", answer)

    def test_ambiguous_pump_keeps_two_sections_separate(self):
        result = retrieve(RetrieveRequest(question="電動水泵有電但不會動", grouped_sections=True))
        self.assertEqual([s["title"] for s in result.sections],
                         ["動力控制系統電動水泵無作用", "鋰離子電池組電動水泵無作用"])
        first, second = result.sections
        self.assertFalse(set(first["line_ids"]) & set(second["line_ids"]))
        self.assertEqual(result.messages[1]["content"].count("【本章結束】"), 2)
        self.assertNotIn("檢查高速風扇", result.messages[1]["content"])
        self.assertNotIn("F-123", result.fallback_answer)
        self.assertIsNone(result.direct_answer)

    def test_brake_fault_alias_uses_original(self):
        result = retrieve(RetrieveRequest(question="煞車控制異常", grouped_sections=True))
        self.assertEqual(result.mode, "named_fault_original")
        self.assertIn("檢查真空泵電源電路", result.direct_answer)
        self.assertIn("OK → 更換EVPCU", result.direct_answer)
        self.assertIn("NG → 到3", result.direct_answer)

    def test_normalization_cannot_erase_a_specific_symptom(self):
        result = retrieve(RetrieveRequest(question="動力控制系統電動水泵無作用",
                          original_question="電動水泵有電但不會動", grouped_sections=True))
        self.assertIsNone(result.direct_answer)

    def test_other_overheat_faults_keep_their_own_sections(self):
        for title in ["OBC溫度過高", "MCU溫度過高", "驅動馬達溫度過高"]:
            with self.subTest(title=title):
                result = retrieve(RetrieveRequest(
                    question=f"車輛偵測到「{title}」，目前數值 80°C。請簡短回答。", grouped_sections=True
                ))
                self.assertEqual(result.section_title, title)

    def test_can_warning_keeps_direct_answer(self):
        result = retrieve(RetrieveRequest(question="電池溫度過高"))
        self.assertEqual(result.section_title, "電池組溫度過高")
        self.assertIsNotNone(result.direct_answer)


if __name__ == "__main__":
    unittest.main()
