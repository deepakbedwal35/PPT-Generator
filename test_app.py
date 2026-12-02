import io
import json
import os
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

import app


def gemini_reply(text, finish='STOP', thought=False):
    parts = ([{'thought': True, 'text': 'internal text'}] if thought else []) + [{'text': text}]
    return io.BytesIO(json.dumps({'candidates': [{'finishReason': finish, 'content': {'parts': parts}}]}).encode())


def fake_gemini(request, timeout=None):
    """Answer planner calls with a JSON plan and writer calls with JSON content for each requested slide."""
    payload = json.loads(request.data)
    user = payload['contents'][0]['parts'][0]['text']
    system = payload['systemInstruction']['parts'][0]['text']
    if system.startswith(app.deck_maker.generator.PLANNER_INSTRUCTIONS[:60]):
        count = int(user.split('array: ')[1].split()[0])
        slides = [{'title': f'Part {i}', 'layout': 'concept', 'key_points': ['A point'], 'detail': '', 'image': ''}
                  for i in range(count)]
        return gemini_reply(json.dumps({'title': 'Topic', 'subtitle': '', 'audience': '', 'objective': '',
                                        'refined_brief': '', 'slides': slides}), thought=True)
    numbers = [line.split(':')[0].split()[1] for line in user.splitlines() if line.startswith('FRAME ')]
    slides = [{'frame': int(n), 'title': f'S{n}', 'blocks': [{'type': 'text', 'text': 'x'}]} for n in numbers]
    return gemini_reply(json.dumps({'slides': slides}), thought=True)


class ValidationTests(unittest.TestCase):
    @patch.dict(os.environ, {'GEMINI_API_KEY': 'test-key'})
    def test_two_stage_generation(self):
        with patch('app.urllib.request.urlopen', side_effect=fake_gemini) as request:
            latex = app.generate_latex('Test', 12)
        self.assertEqual(app.deck_maker.generator.count_frames(latex), 12)
        self.assertNotIn('internal text', latex)
        self.assertEqual(request.call_count, 1 + 3)  # one plan + three writer batches

    @patch.dict(os.environ, {'GEMINI_API_KEY': 'test-key'})
    def test_transient_provider_retry(self):
        error = urllib.error.HTTPError('https://example.com', 503, 'unavailable', {}, None)
        calls = []

        def flaky(request, timeout=None):
            calls.append(1)
            if len(calls) == 1:
                raise error
            return fake_gemini(request, timeout)

        with patch('app.urllib.request.urlopen', side_effect=flaky):
            with patch('app.time.sleep'):
                self.assertEqual(app.deck_maker.generator.count_frames(app.generate_latex('Test', 3)), 3)
        self.assertEqual(len(calls), 3)

    @patch.dict(os.environ, {'GEMINI_API_KEY': 'test-key'})
    def test_generation_validates_count(self):
        for count in (True, 2, 101, '3'):
            with self.assertRaises(app.AppError):
                app.generate_latex('Test', count)

    @patch.dict(os.environ, {'GEMINI_API_KEY': 'test-key'})
    def test_generation_reports_truncation_and_quota(self):
        with patch('app.urllib.request.urlopen', return_value=gemini_reply('', finish='MAX_TOKENS')):
            with self.assertRaisesRegex(app.AppError, 'MAX_TOKENS'):
                app.generate_latex('Test', 3)
        error = urllib.error.HTTPError('https://example.com', 403, 'forbidden', {}, None)
        with patch('app.urllib.request.urlopen', side_effect=error):
            with self.assertRaisesRegex(app.AppError, 'API key'):
                app.generate_latex('Test', 3)

    def test_fenced_document_and_incomplete_source(self):
        source = app.SAMPLE_TEX.read_text()
        self.assertEqual(app.beamer_source('```latex\n' + source + '\n```'), source.strip())
        for invalid in (None, '', r'\documentclass{article}\begin{document}x\end{document}'):
            with self.assertRaises(app.AppError):
                app.beamer_source(invalid)

    def test_invalid_pdf_and_png(self):
        for value in (b'', b'not pdf'):
            with self.assertRaises(app.AppError):
                app.ensure_pdf(value)
        for value in (b'', b'\x89PNG\r\n\x1a\n' + bytes(16)):
            with self.assertRaises(app.AppError):
                app.png_dimensions(value)


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = app.ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def test_config_and_static_isolation(self):
        with urllib.request.urlopen(self.url + '/api/config') as response:
            config = json.load(response)
            self.assertNotIn('GEMINI_API_KEY', config)
        for path in ('/.env', '/app.py', '/api/missing', '/../.env'):
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(self.url + path)
            self.assertEqual(error.exception.code, 404)
            error.exception.close()

    def test_bad_requests_and_cross_origin(self):
        cases = [(b'{', 'application/json', {}, 400),
                 (b'[]', 'application/json', {}, 400),
                 (b'{}', 'text/plain', {}, 415),
                 (b'{}', 'application/json', {'Origin': 'https://example.com'}, 403)]
        for data, kind, headers, status in cases:
            request = urllib.request.Request(self.url + '/api/compile', data=data,
                                             headers={'Content-Type': kind, **headers})
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(request)
            self.assertEqual(error.exception.code, status)
            self.assertIn('error', json.load(error.exception))
            error.exception.close()


if __name__ == '__main__':
    unittest.main()
