"""Replay Qwen repair output: faults outside the manual must not be forced into the catalog.

No model is loaded and no CAN frame is sent.
"""

from pathlib import Path
import unittest

import llm_intent_classifier as module


def classifier():
    instance = module.LLMIntentClassifier.__new__(module.LLMIntentClassifier)
    instance.tool_id_to_skill = {
        i: item["skill"] for i, item in enumerate(module._full_catalog())
    }
    instance.catalog = module._compact_catalog()
    instance.fault_catalog = module._fault_catalog_with_examples()
    instance.model_path = Path("/unused/model.gguf")
    return instance


def repair(fault_id, name, text):
    raw = {"k": "repair", "f": fault_id, "n": name, "e": text, "t": []}
    return classifier()._normalize(raw, language="zh", user_text=text)


class FaultCatalogGuardTests(unittest.TestCase):
    def test_out_of_manual_faults_keep_source_text(self):
        # Observed 2026-11-23: Qwen3.5-2B mapped all of these to unrelated faults.
        for fault_id, name, text in [
            ("cooling_fan", "冷卻風扇故障", "雨刷不會動"),
            ("obc_overheat", "OBC溫度過高", "音響沒有聲音"),
            ("battery_pump", "鋰離子電池組電動水泵無作用", "車窗馬達故障"),
            ("cooling_fan", "冷卻風扇故障", "後視鏡無法調整"),
        ]:
            with self.subTest(text=text):
                decision = repair(fault_id, name, text)
                self.assertEqual(decision["intent"], "repair")
                self.assertEqual(decision["skills"], [])
                self.assertIsNone(decision["fault_id"])
                self.assertEqual(decision["normalized_text"], text)
                self.assertEqual(decision["_fault_rejected"], fault_id)

    def test_name_only_mismatch_is_rejected(self):
        decision = repair("", "冷卻風扇故障", "雨刷故障怎麼查")
        self.assertEqual(decision["normalized_text"], "雨刷故障怎麼查")
        self.assertEqual(decision["_fault_rejected"], "cooling_fan")

    def test_matching_faults_keep_catalog_name(self):
        for fault_id, name, text in [
            ("drive_motor", "驅動馬達故障", "踩油門車子不會動"),
            ("brake_control", "煞車控制故障", "煞車變很硬"),
            ("gear_selection", "入檔異常", "入檔一場"),
            ("cooling_fan", "冷卻風扇故障", "冷卻風扇不會轉但保險絲有電"),
            ("battery_overheat", "電池組溫度過高", "電池組溫度過高"),
            ("gear_selection", "入檔異常", "打不進D檔"),
            ("obc_overheat", "OBC溫度過高", "OBC過熱"),
            # Real WTL transcript on 2026-11-23 (煞車→搭車, 真空泵→真空爆).
            ("brake_control", "煞車控制故障", "搭車有電，但真空爆不會動了"),
        ]:
            with self.subTest(text=text):
                decision = repair(fault_id, name, text)
                self.assertEqual(decision["fault_id"], fault_id)
                self.assertEqual(decision["normalized_text"], name)
                self.assertNotIn("_fault_rejected", decision)

    def test_wrong_choice_is_reassigned_when_only_one_fault_matches(self):
        # Real case 2026-11-23: Qwen mapped 風扇不會轉 to drive_motor.
        decision = repair("drive_motor", "驅動馬達故障", "風扇不會轉，但是保險絲有電")
        self.assertEqual(decision["fault_id"], "cooling_fan")
        self.assertEqual(decision["normalized_text"], "冷卻風扇故障")
        self.assertEqual(decision["_fault_rejected"], "drive_motor")
        self.assertEqual(decision["_fault_reassigned"], "cooling_fan")

    def test_homophone_normalization_is_kept(self):
        # Real case 2026-11-23: ASR 殺車 (sha che) = 煞車; Qwen normalized it correctly.
        for text in ["殺車動不了", "沙車沒反應"]:
            with self.subTest(text=text):
                decision = repair("brake_control", "煞車控制故障", text)
                self.assertEqual(decision["fault_id"], "brake_control")
                self.assertEqual(decision["normalized_text"], "煞車控制故障")
                self.assertNotIn("_fault_rejected", decision)

    def test_sound_alike_does_not_let_unrelated_faults_through(self):
        for fault_id, name, text in [("cooling_fan", "冷卻風扇故障", "雨刷不會動"),
                                     ("battery_overheat", "電池組溫度過高", "輪胎胎壓不足")]:
            with self.subTest(text=text):
                self.assertIsNone(repair(fault_id, name, text)["fault_id"])

    def test_shared_word_dian_dong_does_not_confirm_a_different_pump(self):
        # Real case 2026-11-23: 電動真空泵 was mapped to the battery 電動水泵 chapter.
        decision = repair("battery_pump", "鋰離子電池組電動水泵無作用", "電動真空泵無作用的完整查修步驟")
        self.assertEqual(decision["_fault_rejected"], "battery_pump")
        self.assertEqual(decision["fault_id"], "brake_control")

    def test_ambiguous_component_is_not_guessed(self):
        for fault_id, name, text in [("cooling_fan", "冷卻風扇故障", "水泵有電但不會動"),
                                     ("battery_pump", "鋰離子電池組電動水泵無作用", "車窗馬達故障")]:
            with self.subTest(text=text):
                decision = repair(fault_id, name, text)
                self.assertIsNone(decision["fault_id"])
                self.assertEqual(decision["normalized_text"], text)
                self.assertNotIn("_fault_reassigned", decision)

    def test_control_decisions_are_untouched(self):
        raw = {"k": "control", "n": "打開全部車窗", "t": [
            {"i": 8, "a": {"action": "open"}, "e": "打開車窗"}]}
        decision = classifier()._normalize(raw, language="zh", user_text="打開車窗")
        self.assertEqual(decision["intent"], "control")
        self.assertNotIn("_fault_rejected", decision)


if __name__ == "__main__":
    unittest.main()
