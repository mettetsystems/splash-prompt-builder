import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from backend.research_pipeline import GapResearch, deduplicate, passages
from backend.research import Providers


def source(**overrides):
    return dict(id='S1', title='A study', url='https://example.org/paper', text='Comparative methods expose assumptions.', provider='crossref', level='abstract', gap_ids=['G1'], **overrides)


class EvidenceTests(unittest.TestCase):
    def test_doi_dedup_keeps_rich_text_and_all_gaps_without_mutating_cache(self):
        a = source(doi='10.1/ABC', publication_type='preprint')
        b = {**a, 'id': 'S2', 'title': 'Different title', 'url': 'https://other.org/full', 'doi': 'https://doi.org/10.1/abc', 'level': 'full_text_excerpt', 'gap_ids': ['G2']}
        original = copy.deepcopy([a, b])
        result = deduplicate([a, b])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['level'], 'full_text_excerpt')
        self.assertEqual(result[0]['gap_ids'], ['G1', 'G2'])
        self.assertEqual([a, b], original)

    def test_selects_late_exact_passage(self):
        text = 'irrelevant ' * 200 + 'Comparative methods expose assumptions.'
        passage = passages(text, 'comparative assumptions', 100)
        self.assertIn('Comparative', passage)
        self.assertIn(passage, text)


class PipelineTests(unittest.IsolatedAsyncioTestCase):
    def pipeline(self, response=None, ready=True):
        self.models = SimpleNamespace(status={'state': 'ready' if ready else 'unloaded'}, generate=AsyncMock())
        self.tools = SimpleNamespace(call=AsyncMock(return_value={'sources': [source()]}))
        self.agents = SimpleNamespace(models=self.models, tools=self.tools)
        self.project = {'agent': 'splash-search', 'draft': {'text': 'Compare methods. Do not infer causality.'}, 'settings': {'scholar': False}, 'documents': [{'text': 'PRIVATE DOCUMENT SECRET'}]}
        if response:
            self.models.generate.side_effect = response
        return GapResearch(self.agents, self.project)

    async def test_grounded_suggestion_and_queries_never_include_documents(self):
        async def generate(messages, **kwargs):
            instruction = messages[0]['content']
            if instruction.startswith('Diagnose'):
                output = [{'type': 'reasoning', 'question': 'Which assumptions need testing?', 'query': 'comparative methods assumptions'}]
            elif instruction.startswith('Assess'):
                output = {'status': 'supported', 'reason': 'Methods address assumptions.', 'query': ''}
            else:
                output = {'instruction': 'Which assumptions should the comparison examine?', 'rationale': 'Makes assumptions explicit.', 'source_id': 'S1', 'quote': 'Comparative methods expose assumptions.'}
            return {'text': json.dumps(output)}
        pipeline = self.pipeline(generate)
        result = await pipeline.run()
        self.assertEqual(result['suggestions']['https://example.org/paper']['gap_type'], 'reasoning')
        self.assertEqual(result['followup_rounds'], 0)
        self.assertEqual(len(result['queries']), 2)
        self.assertNotIn('PRIVATE', str([call.args[2] for call in self.tools.call.call_args_list]))
        self.assertNotIn('PRIVATE', str(self.models.generate.call_args_list))
        self.assertEqual(self.project['draft']['text'], 'Compare methods. Do not infer causality.')

    async def test_rejects_fabricated_quotes(self):
        pipeline = self.pipeline()
        self.models.generate.side_effect = [
            {'text': json.dumps([{'type': 'knowledge', 'question': 'What methods?', 'query': 'methods'}])},
            {'text': json.dumps({'status': 'supported', 'reason': 'Relevant abstract.', 'query': ''})},
            {'text': json.dumps({'instruction': 'Use invented result.', 'rationale': 'Reason.', 'source_id': 'S1', 'quote': 'Invented quotation.'})}]
        result = await pipeline.run()
        self.assertFalse(result['suggestions'])
        self.assertTrue(any('withheld' in error for error in result['errors']))

    async def test_no_sources_bounds_followups_and_preserves_failures(self):
        pipeline = self.pipeline(ready=False)
        self.tools.call.side_effect = RuntimeError('provider unavailable')
        result = await pipeline.run()
        self.assertEqual(len(result['queries']), 10)
        self.assertEqual(result['followup_rounds'], 1)
        self.assertTrue(all(g['assessment']['status'] == 'insufficient' for g in result['gaps']))
        self.assertEqual(len(result['errors']), 10)
        self.assertFalse(result['suggestions'])
        self.assertTrue(all(q['arguments']['provider'] != 'google_scholar' for q in result['queries']))

    async def test_no_gap_no_search(self):
        pipeline = self.pipeline()
        self.models.generate.return_value = {'text': '[]'}
        result = await pipeline.run()
        self.tools.call.assert_not_awaited()
        self.assertFalse(result['gaps'])

    async def test_malformed_diagnosis_complete_fallback(self):
        pipeline = self.pipeline()
        self.models.generate.return_value = {'text': '[{"type":"knowledge","question":"Methods?","query":"methods"},null]'}
        result = await pipeline.diagnose()
        self.assertEqual(len(result), 3)
        self.assertTrue(all(g['diagnosis'] == 'fallback' for g in result))

    async def test_provider_retains_doi_and_preprint_metadata(self):
        provider = Providers()
        provider.request = AsyncMock(return_value=(json.dumps({'data': [{'title': 'Paper', 'url': 'https://arxiv.org/abs/1', 'abstract': 'Abstract', 'externalIds': {'DOI': '10.1/test', 'ArXiv': '1'}}]}).encode(), '', ''))
        result = await provider.scholarly('test')
        self.assertEqual(result[0]['doi'], '10.1/test')
        self.assertEqual(result[0]['publication_type'], 'preprint')

    async def test_contradictory_evidence_triggers_one_recheck(self):
        pipeline = self.pipeline()
        self.models.generate.side_effect = [
            {'text': json.dumps([{'type': 'reasoning', 'question': 'Are assumptions consistent?', 'query': 'methods assumptions'}])},
            {'text': json.dumps({'status': 'contradictory', 'reason': 'Different assumptions.', 'query': 'methods assumptions replication'})},
            {'text': json.dumps({'status': 'insufficient', 'reason': 'Still unresolved.', 'query': 'another query'})},
            {'text': 'null'}]
        result = await pipeline.run()
        self.assertEqual(len(result['queries']), 4)
        self.assertEqual(result['gaps'][0]['initial_assessment']['status'], 'contradictory')
        self.assertEqual(result['gaps'][0]['assessment']['status'], 'insufficient')
        self.assertEqual(result['followup_rounds'], 1)

    async def test_metadata_cannot_be_marked_supported(self):
        pipeline = self.pipeline()
        pipeline.sources = [{**source(), 'level': 'metadata', 'text': ''}]
        self.models.generate.return_value = {'text': json.dumps({'status': 'supported', 'reason': 'Title matches.', 'query': ''})}
        gap = {'id': 'G1', 'type': 'retrieval', 'question': 'What evidence?', 'query': 'methods'}
        result = await pipeline.assess(gap)
        self.assertEqual(result['status'], 'insufficient')
