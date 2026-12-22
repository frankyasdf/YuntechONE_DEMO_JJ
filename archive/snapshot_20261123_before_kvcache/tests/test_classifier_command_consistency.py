"""Regression checks for reported command inversions and rewritten evidence."""
import unittest
from llm_intent_classifier import LLMIntentClassifier, _explicit_audio_or_low_beam_command, _evidence_is_verbatim


class CommandConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.classifier = LLMIntentClassifier.__new__(LLMIntentClassifier)
        self.classifier.tool_id_to_skill = {4: 'vehicle.light.low_beam.set', 9: 'audio.volume.set'}

    def normalize(self, text, raw):
        return self.classifier._normalize(raw, language='zh', user_text=text)

    def test_reported_mute_inversion_is_corrected_in_text_and_tool(self):
        raw = {'k':'control', 'n':'請把音量開啟', 't':[{'i':9,'a':{'action':'unmute'},'e':'請把靜音開啟'}]}
        result = self.normalize('請把靜音開啟', raw)
        self.assertEqual(result['normalized_text'], '開啟靜音')
        self.assertEqual(result['skills'][0]['arguments'], {'action':'mute'})
        self.assertEqual(raw['n'], '請把音量開啟')

    def test_reported_near_light_keeps_real_source_evidence(self):
        text = '請幫我開啟靜燈'
        result = self.normalize(text, {'k':'control','n':'請把近燈打開','t':[{'i':4,'a':{'enabled':True},'e':'請把近燈打開'}]})
        self.assertEqual(result['skills'][0]['skill'], 'vehicle.light.low_beam.set')
        self.assertEqual(result['skills'][0]['arguments'], {'enabled':True})
        self.assertEqual(result['_evidence'], [text])
        self.assertEqual(result['intent'], 'control')

    def test_both_word_orders_scripts_and_inverse_actions(self):
        cases = [('请把静音开启。','audio.volume.set',{'action':'mute'}),
                 ('请把镜灯关闭','vehicle.light.low_beam.set',{'enabled':False}),
                 ('请启动静音','audio.volume.set',{'action':'mute'}),
                 ('麻煩你關閉靜音','audio.volume.set',{'action':'unmute'}),
                 ('现在帮我取消静音','audio.volume.set',{'action':'unmute'}),
                 ('請將近光燈關閉','vehicle.light.low_beam.set',{'enabled':False}),
                 ('請把鏡燈打開一下','vehicle.light.low_beam.set',{'enabled':True}),
                 ('關閉緊燈','vehicle.light.low_beam.set',{'enabled':False})]
        for text, skill, args in cases:
            with self.subTest(text=text):
                result = self.normalize(text, {'k':'other','n':'不知道','t':[]})
                self.assertEqual([(v['skill'],v['arguments']) for v in result['skills']], [(skill,args)])
                self.assertTrue(_evidence_is_verbatim(result['_evidence'][0], text))

    def test_grammar_does_not_capture_unsafe_or_ambiguous_contexts(self):
        for text in ['不要開啟靜音','別把近燈打開','不要取消靜音', '幫我開啟靜音好嗎？',
                     '他說開啟靜音','「開啟靜音」','昨天開啟靜音','如果開啟近燈',
                     '近燈無法開啟','開啟靜音和近燈','開啟警燈','打開圓燈','調高份量',
                     '請幫我開啟靜音然後取消靜音']:
            with self.subTest(text=text):
                self.assertIsNone(_explicit_audio_or_low_beam_command(text))

    def test_rewritten_evidence_does_not_block_model_control(self):
        text='請把右邊車窗打開'
        result=self.normalize(text,{'k':'control','n':'打開右車窗','t':[{'skill':'vehicle.window.right.set','a':{'action':'open'},'e':'打開右車窗'}]})
        self.assertEqual(result['action'],'execute_skills')
        self.assertEqual(result['skills'][0]['skill'],'vehicle.window.right.set')
        self.assertEqual(result['_evidence'],['打開右車窗'])

    def test_corrected_light_still_requires_existing_voiceprint_check(self):
        from skill_router import SkillRouter
        result=self.normalize('請幫我開啟靜燈',{'k':'other','n':'不知道','t':[]})
        router=SkillRouter()
        blocked=router.route(result,dry_run=True)
        self.assertFalse(blocked.approved)
        self.assertEqual(blocked.item_results[0]['status'],'voiceprint_required')
        allowed=router.route(result,dry_run=True,voiceprint_verified=True)
        self.assertEqual(allowed.status,'dry_run_ready')
        self.assertTrue(allowed.dry_run)


if __name__=='__main__':
    unittest.main()
