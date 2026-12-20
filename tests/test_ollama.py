import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from apps.worker.ollama import MUSE_GLIMMER_MODEL, OllamaClient, OllamaError
from apps.worker.ollama_benchmark import main, measure


class OllamaTests(unittest.TestCase):
    def test_health_and_benchmark_use_expected_paths_and_no_text_in_output(self):
        calls = []

        def fake(host, port, timeout, method, path, body):
            calls.append((host, port, timeout, method, path, body))
            if path == "/api/version":
                return 200, b'{"version":"0.12.1"}'
            return 200, b'{"done":true,"response":"56","eval_count":2,"eval_duration":100000000,"load_duration":5000000}'

        client = OllamaClient(transport=fake)
        with patch("apps.worker.ollama_benchmark.OllamaClient", return_value=client):
            with redirect_stdout(io.StringIO()) as captured:
                self.assertEqual(main(["health"]), 0)
        self.assertEqual(json.loads(captured.getvalue()), {"status": "ok", "version": "0.12.1"})
        benchmark = measure(client, {"reply": "model:local", "decision": "other:local"}, 2)
        self.assertEqual(benchmark["mode"], "role_split")
        self.assertEqual(benchmark["results"]["decision"]["median_tokens_per_second"], 20)
        self.assertNotIn("text", benchmark["results"]["reply"])
        self.assertNotIn("response", benchmark["results"]["reply"])
        self.assertEqual(calls[0][3:], ("GET", "/api/version", None))
        self.assertEqual(len(calls), 5)
        self.assertTrue(all(c[:3] == ("127.0.0.1", 11434, 20.0) for c in calls))
        self.assertTrue(all(c[3:5] == ("POST", "/api/generate") for c in calls[1:]))
        self.assertFalse(json.loads(calls[1][5])["stream"])

    def test_only_numeric_loopback_and_single_non_success_response(self):
        with self.assertRaises(ValueError):
            OllamaClient("localhost")
        with self.assertRaises(ValueError):
            OllamaClient(timeout=float("inf"))
        with self.assertRaisesRegex(OllamaError, "non-success"):
            OllamaClient(transport=lambda *args: (302, b"unused")).version()

    def test_oversize_and_incomplete_results_fail_clearly(self):
        with self.assertRaisesRegex(OllamaError, "too large"):
            OllamaClient(transport=lambda *args: (200, b"x" * (128 * 1024 + 1))).version()
        with self.assertRaisesRegex(OllamaError, "did not complete"):
            OllamaClient(transport=lambda *args: (200, b'{"done":false}')).generate("model", "short")

    def test_muse_uses_low_latency_reply_without_changing_other_models(self):
        requests = []
        def fake(host, port, timeout, method, path, body):
            requests.append(json.loads(body))
            return 200, b'{"done":true,"response":"56","thinking":"not a public reply"}'

        client = OllamaClient(transport=fake)
        self.assertEqual(client.generate(MUSE_GLIMMER_MODEL, "7x8").text, "56")
        self.assertIs(requests[-1]["think"], False)
        self.assertEqual(requests[-1]["options"], {"num_predict": 64})
        client.generate("another:model", "7x8")
        self.assertNotIn("think", requests[-1])

    def test_empty_reply_is_not_success(self):
        client = OllamaClient(transport=lambda *args: (200, b'{"done":true,"response":"   "}'))
        with self.assertRaisesRegex(OllamaError, "empty reply"):
            client.generate(MUSE_GLIMMER_MODEL, "7x8")
