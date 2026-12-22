"""Check voice repair retrieval against the indexed, multi-page PDF section."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import vehicle_fault_rag_api as api


VECTOR_DIR = Path(__file__).resolve().parents[1] / "RAG/vector_toc_step"


class IndexedPdfRetrievalTests(TestCase):
    def test_named_battery_fault_includes_both_pdf_pages(self):
        with patch.object(api, "VECTOR_DIR", VECTOR_DIR):
            result = api.retrieve(api.RetrieveRequest(
                question="電池組溫度過高",
                original_question="電子溫度過高",
                e5_only=True,
            ))
        self.assertEqual(result.mode, "named_fault_original")
        self.assertEqual([source["page"] for source in result.sources], [8, 9])
        self.assertIn("鋰離子電池組冷卻迴路", result.direct_answer)
        self.assertNotIn("煞車控制故障", result.direct_answer)

    def test_symptom_uses_e5_match_then_pdf_section(self):
        class FakeEngine:
            def retrieve(self, question, *, mode):
                self.question = question
                return {"status": "ok", "results": [
                    {"source_metadata": {"section_path": ["溫度過高", "電池組溫度過高"]}}
                ]}

        engine = FakeEngine()
        with patch.object(api, "VECTOR_DIR", VECTOR_DIR), patch.object(api, "get_engine", return_value=engine):
            result = api.retrieve(api.RetrieveRequest(
                question="電池組溫度過高",
                original_question="電池組有電但溫度過高",
                e5_only=True,
            ))
        self.assertEqual(result.mode, "indexed_pdf_e5")
        self.assertIsNone(result.direct_answer)
        self.assertEqual([source["page"] for source in result.sources], [8, 9])
        self.assertIn("電池組有電但溫度過高", engine.question)
