# SPDX-License-Identifier: AGPL-3.0-only
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from layout_worker import check_translation, segment_id
from providers import CatalogTranslator, NoRedirect, OpenAITranslator, ProviderError
from runtime import worker_environment
from translate_pdf import translate


class ProviderTests(unittest.TestCase):
    def test_denial_prevents_http_client_and_credential_read(self):
        with patch('providers.build_opener') as http, patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ProviderError, 'permission'):
                OpenAITranslator('test-model')
            http.assert_not_called()

    def test_revocation_blocks_next_request(self):
        p = OpenAITranslator('test-model', allow_ai_data=True, key='test-only')
        p.revoke()
        with patch.object(p.http, 'open') as http:
            with self.assertRaisesRegex(ProviderError, 'revoked'):
                p.translate('Item', 'en', 'ru')
            http.assert_not_called()

    def test_invalid_language_never_sends(self):
        p = OpenAITranslator('test-model', allow_ai_data=True, key='test-only')
        with patch.object(p.http, 'open') as http:
            with self.assertRaises(ProviderError):
                p.translate('Item', 'user-instruction', 'ru')
            http.assert_not_called()

    def test_http_payload_has_only_text_and_no_storage(self):
        p = OpenAITranslator('test-model', allow_ai_data=True, key='test-only')
        response = io.BytesIO(json.dumps({'choices': [{'finish_reason': 'stop',
                           'message': {'content': 'Товар 120'}}]}).encode())
        with patch.object(p.http, 'open', return_value=response) as http:
            self.assertEqual('Товар 120', p.translate('Item 120', 'en', 'ru'))
        request = http.call_args.args[0]
        self.assertEqual('https://api.openai.com/v1/chat/completions', request.full_url)
        body = json.loads(request.data)
        self.assertFalse(body['store'])
        self.assertEqual({'model', 'messages', 'store'}, set(body))
        self.assertEqual({'role': 'user', 'content': 'Item 120'}, body['messages'][1])

    def test_truncation_refusal_and_changed_numbers_fail(self):
        p = OpenAITranslator('test-model', allow_ai_data=True, key='test-only')
        for choice in [
            {'finish_reason': 'length', 'message': {'content': 'Товар 120'}},
            {'finish_reason': 'stop', 'message': {'content': 'Товар 120', 'refusal': 'no'}},
            {'finish_reason': 'stop', 'message': {'content': 'Товар 130'}},
        ]:
            with self.subTest(choice=choice):
                response = io.BytesIO(json.dumps({'choices': [choice]}).encode())
                with patch.object(p.http, 'open', return_value=response):
                    with self.assertRaises(ValueError):
                        p.translate('Item 120', 'en', 'ru')

    def test_upstream_error_body_and_key_are_not_exposed_or_retried(self):
        p = OpenAITranslator('test-model', allow_ai_data=True, key='test-secret')
        error = HTTPError('https://api.openai.com', 429, 'private-document', {}, io.BytesIO(b'test-secret'))
        with patch.object(p.http, 'open', side_effect=error) as http:
            with self.assertRaises(ProviderError) as result:
                p.translate('Item', 'en', 'ru')
            self.assertNotIn('private-document', str(result.exception))
            self.assertNotIn('test-secret', str(result.exception))
            self.assertEqual(1, http.call_count)

    def test_redirect_never_forwards_key(self):
        with self.assertRaises(ProviderError):
            NoRedirect().redirect_request(None, None, 302, 'Found', {}, 'https://other.example')

    def test_local_catalog_is_strict_and_requires_no_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            catalog = Path(tmp) / 'catalog.json'
            catalog.write_text(json.dumps({'Item 120': 'Товар 120'}))
            p = CatalogTranslator(catalog)
            with patch('providers.build_opener') as http:
                self.assertEqual('Товар 120', p.translate('Item 120', 'en', 'ru'))
                with self.assertRaises(ValueError):
                    p.translate('Not in catalog', 'en', 'ru')
                http.assert_not_called()


class IsolationTests(unittest.TestCase):
    def test_worker_receives_no_provider_or_messenger_secrets(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            'OPENAI_API_KEY': 'test-secret', 'AALAM_TOKEN': 'test-private',
            'DATABASE_URL': 'private-db', 'HTTP_PROXY': 'http://proxy',
        }):
            env = worker_environment(Path(tmp), Path(tmp) / 'assets')
            self.assertTrue(set(env) <= {'PATH','LANG','LC_ALL','HOME','TMPDIR',
                                        'PYTHONDONTWRITEBYTECODE','TOKENIZERS_PARALLELISM'})
            self.assertNotIn('test-secret', str(env))
            self.assertEqual(str(Path(tmp) / 'home'), env['HOME'])

    def run_fixture(self, tmp, provider, failure=False):
        root = Path(tmp)
        original, font, assets, output = [root / name for name in ('in.pdf','font.ttf','assets','result')]
        original.write_bytes(b'%PDF synthetic orchestration fixture')
        font.write_bytes(b'not used by mocked renderer')
        assets.mkdir()
        workers = []

        def worker(args, scratch, asset_dir):
            workers.append(Path(scratch))
            if args[0] == 'plan':
                Path(args[args.index('--plan')+1]).write_text(json.dumps({
                    'segments': [{'id': segment_id('Item'), 'text': 'Item'}]
                }))
            else:
                mapping = json.loads(Path(args[args.index('--translations')+1]).read_text())
                self.assertEqual({segment_id('Item'): 'Товар'}, mapping)
                if failure:
                    raise ValueError('renderer failed')
                rendered = Path(args[args.index('--output')+1])
                rendered.write_bytes(b'%PDF completed fixture')
                rendered.with_suffix('.quality.json').write_text(json.dumps({'reviewRequired': False}))

        with patch('translate_pdf.run_worker', side_effect=worker):
            if failure:
                with self.assertRaises(ValueError):
                    translate(original, output, 'en', 'ru', font, assets, provider)
            else:
                result = translate(original, output, 'en', 'ru', font, assets, provider)
                self.assertEqual('local-catalog', result['provider'])
                self.assertEqual({'translated.pdf','quality.json'}, {p.name for p in output.iterdir()})
                self.assertEqual(0o600, (output/'translated.pdf').stat().st_mode & 0o777)
        self.assertTrue(workers)
        self.assertTrue(all(not path.exists() for path in workers))
        self.assertEqual(not failure, output.exists())

    def test_full_orchestration_without_private_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            catalog = Path(tmp) / 'catalog.json'
            catalog.write_text(json.dumps({'Item': 'Товар'}))
            self.run_fixture(tmp, CatalogTranslator(catalog))

    def test_render_failure_cleans_up_and_publishes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            catalog = Path(tmp) / 'catalog.json'
            catalog.write_text(json.dumps({'Item': 'Товар'}))
            self.run_fixture(tmp, CatalogTranslator(catalog), failure=True)

    def test_existing_result_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'existing'
            output.mkdir()
            (output/'keep').write_text('untouched')
            with patch('translate_pdf.run_worker') as worker:
                with self.assertRaisesRegex(ValueError, 'never overwritten'):
                    translate(Path(tmp)/'in.pdf', output, 'en', 'ru', Path(tmp)/'font', Path(tmp), None)
                worker.assert_not_called()
            self.assertEqual('untouched', (output/'keep').read_text())


if __name__ == '__main__':
    unittest.main()
