import io
import json
import os
import unittest
from unittest.mock import patch
import urllib.error

from deck_maker import generator
from deck_maker.exceptions import AppError

ENV = {"GEMINI_API_KEY": "g-key", "GEMINI_MODEL": "main-model", "GROQ_API_KEY": "q-key", "GROQ_MODEL": "groq-model",
       "GEMINI_FALLBACK_MODELS": "small-1, small-2"}


def gemini_ok(text="hello"):
    return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
                                  "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 2}}).encode())


def groq_ok(text="from groq"):
    return io.BytesIO(json.dumps({"choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                                  "usage": {"prompt_tokens": 11, "completion_tokens": 3}}).encode())


def http_error(code, body="", headers=None):
    return urllib.error.HTTPError("https://x", code, "err", headers or {}, io.BytesIO(body.encode()))


def target(request):
    if "groq" in request.full_url:
        return "groq:" + json.loads(request.data)["model"]
    return "gemini:" + request.full_url.split("/models/")[1].split(":")[0]


class FallbackTests(unittest.TestCase):
    def setUp(self):
        generator.reset_rate_limits()
        self.events = []
        generator.USAGE_HOOKS.append(self.events.append)
        self.env = patch.dict(os.environ, ENV, clear=False)
        self.env.start()

    def tearDown(self):
        generator.USAGE_HOOKS.remove(self.events.append)
        self.env.stop()
        generator.reset_rate_limits()

    def run_chain(self, responses, **kwargs):
        calls = []

        def urlopen(request, timeout=None):
            name = target(request)
            calls.append(name)
            outcome = responses[name] if not isinstance(responses[name], list) else responses[name].pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome()

        text = generator.call_gemini("sys", "user", urlopen_fn=urlopen, sleep_fn=lambda s: None, **kwargs)
        return text, calls

    def test_chain_order(self):
        self.assertEqual([(p["provider"], p["model"]) for p in generator.llm_providers()],
                         [("gemini", "main-model"), ("groq", "groq-model"), ("gemini", "small-1"), ("gemini", "small-2")])

    def test_primary_answers(self):
        text, calls = self.run_chain({"gemini:main-model": gemini_ok})
        self.assertEqual((text, calls), ("hello", ["gemini:main-model"]))
        self.assertEqual(self.events[-1]["prompt_tokens"], 10)

    def test_rate_limit_falls_back_to_groq_then_skips_cooled_provider(self):
        responses = {"gemini:main-model": http_error(429, '{"error":{"details":[{"retryDelay":"40s"}]}}'),
                     "groq:groq-model": groq_ok}
        text, calls = self.run_chain(responses)
        self.assertEqual((text, calls), ("from groq", ["gemini:main-model", "groq:groq-model"]))
        # The next call skips the rate-limited main model without spending a request on it.
        text, calls = self.run_chain(responses)
        self.assertEqual(calls, ["groq:groq-model"])
        self.assertEqual([e["status"] for e in self.events], ["rate_limited", "ok", "ok"])

    def test_groq_failure_moves_to_smaller_gemini(self):
        responses = {"gemini:main-model": http_error(429), "groq:groq-model": http_error(413),
                     "gemini:small-1": http_error(400), "gemini:small-2": gemini_ok}
        with self.assertRaisesRegex(AppError, "HTTP 400"):  # a Gemini 400 is a real error, not a quota
            self.run_chain(responses)
        generator.reset_rate_limits()
        responses = {"gemini:main-model": http_error(429), "groq:groq-model": http_error(400),
                     "gemini:small-1": gemini_ok}
        text, calls = self.run_chain(responses)
        self.assertEqual(calls, ["gemini:main-model", "groq:groq-model", "gemini:small-1"])

    def test_transient_errors_retry_then_fall_back(self):
        responses = {"gemini:main-model": [http_error(503), http_error(503), http_error(503)],
                     "groq:groq-model": groq_ok}
        text, calls = self.run_chain(responses)
        self.assertEqual(calls, ["gemini:main-model"] * 3 + ["groq:groq-model"])

    def test_missing_models_do_not_stop_fallback_or_get_repeated(self):
        text, calls = self.run_chain({
            "gemini:main-model": http_error(429),
            "groq:groq-model": http_error(413),
            "gemini:small-1": http_error(404),
            "gemini:small-2": gemini_ok,
        })
        self.assertEqual(text, "hello")
        self.assertEqual(calls, ["gemini:main-model", "groq:groq-model", "gemini:small-1", "gemini:small-2"])
        self.assertEqual(self.events[-2]["status"], "unavailable")
        # Later writing calls skip the unavailable model as well as the limited providers.
        text, calls = self.run_chain({"gemini:small-2": gemini_ok})
        self.assertEqual(calls, ["gemini:small-2"])
        self.assertIn("small-1 (model unavailable)", generator.skipped_models())

    def test_missing_model_is_checked_again_after_cooldown(self):
        with patch.object(generator.time, "monotonic", return_value=100):
            text, calls = self.run_chain({"gemini:main-model": http_error(404), "groq:groq-model": groq_ok})
        self.assertEqual(calls, ["gemini:main-model", "groq:groq-model"])
        with patch.object(generator.time, "monotonic", return_value=101 + generator.UNAVAILABLE_COOLDOWN):
            text, calls = self.run_chain({"gemini:main-model": gemini_ok})
        self.assertEqual(calls, ["gemini:main-model"])

    def test_new_credential_does_not_inherit_missing_model_state(self):
        self.run_chain({"gemini:main-model": http_error(404), "groq:groq-model": groq_ok})
        with patch.dict(os.environ, {"GEMINI_API_KEY": "replacement-key"}):
            text, calls = self.run_chain({"gemini:main-model": gemini_ok})
        self.assertEqual(calls, ["gemini:main-model"])
        self.assertEqual(text, "hello")

    def test_gemini_authentication_error_is_not_hidden_by_fallback(self):
        calls = []

        def urlopen(request, timeout=None):
            calls.append(target(request))
            raise http_error(403)

        with self.assertRaisesRegex(AppError, "HTTP 403"):
            generator.call_gemini("sys", "user", urlopen_fn=urlopen, sleep_fn=lambda s: None)
        self.assertEqual(calls, ["gemini:main-model"])

    def test_all_limited(self):
        responses = {name: http_error(429) for name in
                     ("gemini:main-model", "groq:groq-model", "gemini:small-1", "gemini:small-2")}
        with self.assertRaisesRegex(AppError, "Every AI model is rate limited"):
            self.run_chain(responses)

    def test_groq_request_shape(self):
        seen = {}

        def urlopen(request, timeout=None):
            if "groq" in request.full_url:
                seen.update(json.loads(request.data), auth=request.get_header("Authorization"))
                return groq_ok('{"a": 1}')
            raise http_error(429)

        generator.call_gemini("sys", "user", json_output=True, max_tokens=60000, urlopen_fn=urlopen, sleep_fn=lambda s: 0)
        self.assertEqual(seen["response_format"], {"type": "json_object"})
        self.assertEqual(seen["max_tokens"], generator.GROQ_MAX_TOKENS)
        self.assertEqual(seen["messages"][0], {"role": "system", "content": "sys"})
        self.assertEqual(seen["auth"], "Bearer q-key")

    def test_groq_only(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            self.assertEqual([p["provider"] for p in generator.llm_providers()], ["groq"])


class ParseTests(unittest.TestCase):
    def test_misplaced_brackets_and_order(self):
        text = ('[{"slides":[{"frame":8,"title":"B","blocks":[{"type":"text","text":"y"}]}]},'
                '{"frame":7,"title":"A","blocks":[{"type":"text","text":"x"}]}]')
        self.assertEqual([s["title"] for s in generator.parse_written_slides(text, 2)], ["A", "B"])
        self.assertEqual(generator.parse_written_slides("not json", 2), [])


if __name__ == "__main__":
    unittest.main()


class CutOffAnswerTests(FallbackTests):
    def test_cut_off_or_empty_answer_moves_to_next_model(self):
        cut = lambda: io.BytesIO(json.dumps({"candidates": [{"content": {"parts": []}, "finishReason": "MAX_TOKENS"}]}).encode())  # noqa: E731
        empty = lambda: io.BytesIO(json.dumps({"choices": [{"message": {"content": ""}, "finish_reason": "stop"}]}).encode())  # noqa: E731
        text, calls = self.run_chain({"gemini:main-model": cut, "groq:groq-model": empty, "gemini:small-1": gemini_ok})
        self.assertEqual(text, "hello")
        self.assertEqual(calls, ["gemini:main-model", "groq:groq-model", "gemini:small-1"])


class ReferencesSlideTests(FallbackTests.__mro__[1]):
    def test_references_slide(self):
        self.assertIsNone(generator.references_slide([]))
        slide = generator.references_slide(["Book A"], "notes.pdf", [3, 4, 5], web_images=True)
        texts = [item["text"] for item in slide["blocks"][0]["items"]]
        self.assertEqual(slide["title"], "References")
        self.assertIn("pp. 3–5", texts[0])
        self.assertEqual(texts[1], "Book A")
        self.assertIn("Wikimedia", texts[2])
