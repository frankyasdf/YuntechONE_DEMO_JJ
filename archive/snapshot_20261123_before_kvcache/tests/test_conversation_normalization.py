import json
import unittest
from pathlib import Path
from unittest.mock import Mock
from llm_intent_classifier import LLMIntentClassifier, SYSTEM_PROMPT

class ConversationNormalizationTests(unittest.TestCase):
    def classify(self, text, raw):
        c = LLMIntentClassifier.__new__(LLMIntentClassifier)
        c.catalog = []
        c.fault_catalog = []
        c.tool_id_to_skill = {}
        c.model_path = Path('unused.gguf')
        c.llm = Mock()
        c.llm.generate_result.return_value = {'answer': json.dumps(raw), 'usage': {}}
        return c.classify(text, source_language='zh')

    def test_reported_prompt_echo(self):
        result = self.classify('你是什麼模型？', {'k':'other', 'n':SYSTEM_PROMPT.split('\n')[0], 't':[]})
        self.assertEqual(result['normalized_text'], '你是什麼模型？')
        self.assertEqual(result['_normalized_text_fallback'], 'conversation_preserve_source')
        self.assertEqual(result['intent'], 'other')
        self.assertEqual(result['skills'], [])

    def test_answer_is_not_a_user_rewrite(self):
        result = self.classify('你好', {'k':'other','n':'我是車載助理，可以幫你操作車輛','t':[]})
        self.assertEqual(result['normalized_text'], '你好')

    def test_correct_source_unchanged(self):
        result = self.classify('你好', {'k':'other','n':'你好','t':[]})
        self.assertEqual(result['normalized_text'], '你好')
        self.assertNotIn('_normalized_text_fallback', result)

if __name__ == '__main__': unittest.main()
