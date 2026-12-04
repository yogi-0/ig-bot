import contextlib
import io
import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import requests

import bot


class BotTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        patcher = patch.object(bot, "MODEL_STATS_FILE", Path(temp.name) / "model_stats.json")
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(bot, "MODEL_CATALOG_FILE", Path(temp.name) / "model_catalog.json")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_gemini_catalog_follows_pages_and_reports_methods(self):
        pages = [
            {"models": [{"name": "models/first", "supportedGenerationMethods": ["generateContent"]}],
             "nextPageToken": "next"},
            {"models": [{"name": "models/second", "supportedGenerationMethods": ["embedContent"]}]},
        ]
        responses = [Mock(json=Mock(return_value=page)) for page in pages]
        with patch.object(bot.requests, "get", side_effect=responses) as get:
            result = bot.provider_catalog("gemini", "secret")
        self.assertEqual(result, [
            {"id": "first", "supported_generation_methods": ["generateContent"]},
            {"id": "second", "supported_generation_methods": ["embedContent"]},
        ])
        self.assertEqual(get.call_args_list[1].kwargs["params"]["pageToken"], "next")
        self.assertEqual(get.call_args_list[0].kwargs["headers"], {"x-goog-api-key": "secret"})

    def test_gemini_catalog_rejects_repeated_page_token(self):
        page = {"models": [], "nextPageToken": "repeat"}
        response = Mock(json=Mock(return_value=page))
        with patch.object(bot.requests, "get", return_value=response):
            with self.assertRaisesRegex(ValueError, "page token"):
                bot.provider_catalog("gemini", "secret")

    def test_openai_compatible_catalogs_use_provider_endpoint_and_bearer_key(self):
        response = Mock(json=Mock(return_value={"data": [
            {"id": "model/one", "active": True}, {"id": "audio/model"}
        ]}))
        for provider, url in (("groq", bot.GROQ_CATALOG), ("nvidia", bot.NVIDIA_CATALOG)):
            with self.subTest(provider=provider), patch.object(bot.requests, "get", return_value=response) as get:
                self.assertEqual(bot.provider_catalog(provider, "secret"),
                                 [{"id": "model/one", "active": True}, {"id": "audio/model"}])
                self.assertEqual(get.call_args.args[0], url)
                self.assertEqual(get.call_args.kwargs["headers"], {"Authorization": "Bearer secret"})

    def test_catalog_partial_failure_persists_results_without_secret_or_enabling_models(self):
        response = requests.Response()
        response.status_code = 401
        failure = requests.HTTPError("sensitive-secret", response=response)
        env = {"FREE_TIER_CONFIRMED": "1", "GEMINIAPIKEY": "sensitive-secret",
               "GROQAPIKEY": "groq-secret"}
        output = io.StringIO()
        with patch.dict("os.environ", env, clear=True), contextlib.redirect_stdout(output):
            before = bot.configured_models("caption")
            with patch.object(bot, "provider_catalog", side_effect=[failure, [{"id": "discovered"}]]):
                with self.assertRaisesRegex(RuntimeError, "catalogs failed"):
                    bot.discover_catalogs()
            self.assertEqual(bot.configured_models("caption"), before)
        catalog_text = bot.MODEL_CATALOG_FILE.read_text(encoding="utf-8")
        catalog = json.loads(catalog_text)
        self.assertEqual(catalog["providers"], {"groq": [{"id": "discovered"}]})
        self.assertEqual(catalog["errors"], {"gemini": "HTTP 401"})
        self.assertEqual(catalog["skipped"], ["nvidia"])
        self.assertNotIn("sensitive-secret", output.getvalue() + catalog_text)
        self.assertNotIn("groq-secret", output.getvalue() + catalog_text)

    def test_catalog_requires_confirmation_and_a_key(self):
        with patch.dict("os.environ", {"GEMINIAPIKEY": "key"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "FREE_TIER_CONFIRMED"):
                bot.discover_catalogs()
        with patch.dict("os.environ", {"FREE_TIER_CONFIRMED": "1"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "at least one"):
                bot.discover_catalogs()

    def test_catalog_rejects_malformed_provider_data_and_saves_error(self):
        response = Mock(json=Mock(return_value={"data": [{"name": "missing id"}]}))
        env = {"FREE_TIER_CONFIRMED": "1", "GROQAPIKEY": "key"}
        with patch.dict("os.environ", env, clear=True), patch.object(bot.requests, "get", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "catalogs failed"):
                bot.discover_catalogs()
        catalog = json.loads(bot.MODEL_CATALOG_FILE.read_text(encoding="utf-8"))
        self.assertEqual(catalog["errors"], {"groq": "KeyError"})
        self.assertNotIn("groq", catalog["providers"])

    def test_catalog_mode_does_not_load_state_or_publish(self):
        with patch("sys.argv", ["bot.py", "--mode", "catalog"]):
            with patch.object(bot, "discover_catalogs") as discover, patch.object(bot, "load_state") as load:
                bot.main()
                discover.assert_called_once_with()
                load.assert_not_called()

    def test_preview_does_not_publish(self):
        with patch("sys.argv", ["bot.py", "--mode", "preview", "--topic", "test"]):
            with patch.object(bot, "make_reel", return_value=(Path("preview.mp4"), "caption")), patch.object(bot, "publish") as publish:
                bot.main()
                publish.assert_not_called()

    def test_requires_free_tier_confirmation_before_calling_provider(self):
        with patch.dict("os.environ", {"GEMINIAPIKEY": "key"}, clear=True):
            with patch.object(bot, "call_model", new_callable=AsyncMock) as call:
                with self.assertRaisesRegex(RuntimeError, "FREE_TIER_CONFIRMED"):
                    bot.ask_ai("test", "caption")
                call.assert_not_called()

    def test_falls_back_to_second_provider(self):
        async def fake_call(session, provider, model, key, prompt, probe=False):
            if provider == "gemini":
                raise bot.ModelRequestError("HTTP 503")
            return "OK" if probe else "Hello"
        with patch.dict("os.environ", {"FREE_TIER_CONFIRMED": "1", "GEMINIAPIKEY": "key", "GROQAPIKEY": "key", "NVIDIAKEY": ""}, clear=True):
            with patch.object(bot, "call_model", new_callable=AsyncMock, side_effect=fake_call) as call:
                self.assertEqual(bot.ask_ai("test", "caption"), "Hello")
                self.assertEqual(bot.ask_ai("again", "caption"), "Hello")
                self.assertEqual(call.call_args_list[3].args[1], "groq")
        stats = bot.load_model_stats()
        self.assertEqual(stats["tasks"]["caption"]["models"]["gemini/gemini-4-hydrogen"]["failures"], 1)
        self.assertEqual(stats["tasks"]["caption"]["models"]["groq/llama-3.3-70b-versatile"]["successes"], 2)

    def test_fails_when_all_models_fail(self):
        with patch.dict("os.environ", {"FREE_TIER_CONFIRMED": "1", "GEMINIAPIKEY": "key"}, clear=True):
            with patch.object(bot, "call_model", new_callable=AsyncMock, side_effect=bot.ModelRequestError("HTTP 503")):
                with self.assertRaisesRegex(RuntimeError, "HTTP 503"):
                    bot.ask_ai("test", "caption")

    def test_ranking_is_separate_for_each_task(self):
        providers = [("gemini", "a", "key"), ("groq", "b", "key")]
        good = {"recent": [{"ok": True, "seconds": 2}], "successes": 1, "failures": 0}
        bad = {"recent": [{"ok": False, "seconds": 0.1}], "successes": 0, "failures": 1}
        captions = {"calls": 1, "models": {"gemini/a": good, "groq/b": bad}}
        reels = {"calls": 1, "models": {"gemini/a": bad, "groq/b": good}}
        self.assertEqual(bot.ordered_models(providers, captions)[0][0], "gemini")
        self.assertEqual(bot.ordered_models(providers, reels)[0][0], "groq")

    def test_task_eligibility_filter_uses_provider_and_model(self):
        env = {"GEMINIAPIKEY": "key", "GROQAPIKEY": "key",
               "AI_MODELS_REEL_SCRIPT": "groq/llama-3.3-70b-versatile"}
        with patch.dict("os.environ", env, clear=True):
            providers = bot.configured_models("reel_script")
            self.assertEqual([(item[0], item[1]) for item in providers],
                             [("groq", "llama-3.3-70b-versatile")])
            self.assertEqual(len(bot.configured_models("caption")), 3)
            with patch.dict("os.environ", {"AI_MODELS_CAPTION": "groq/not-enabled"}):
                with self.assertRaisesRegex(RuntimeError, "AI_MODELS_CAPTION"):
                    bot.configured_models("caption")

    def test_occasionally_explores_less_used_models(self):
        providers = [("gemini", "a", "key"), ("groq", "b", "key")]
        stats = {"calls": 10, "models": {
            "gemini/a": {"recent": [{"ok": True, "seconds": 1}], "successes": 9, "failures": 0},
            "groq/b": {"recent": [{"ok": False, "seconds": 1}], "successes": 0, "failures": 1},
        }}
        self.assertEqual(bot.ordered_models(providers, stats)[0][0], "groq")

    def test_statistics_display_health_and_task_metrics(self):
        stats = {"tasks": {"caption": {"calls": 1, "models": {}}}, "health": {}}
        bot.record_attempt(stats["health"], "groq/example", True, 0.4, "")
        bot.record_attempt(stats["tasks"]["caption"]["models"], "groq/example", True, 4.4, "", 4.0)
        bot.save_model_stats(stats)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            bot.print_model_stats()
        self.assertIn("caption:", output.getvalue())
        self.assertIn("groq/example | 1/1 | 4.00s | 1/1 | 0.40s", output.getvalue())

    def test_invalid_reel_response_falls_back_and_counts_failure(self):
        async def fake_call(session, provider, model, key, prompt, probe=False):
            if probe:
                return "OK"
            if provider == "gemini":
                return "not JSON"
            return json.dumps({"title": "Title", "scenes": ["One.", "Two.", "Three."], "caption": "Caption"})
        with patch.dict("os.environ", {"FREE_TIER_CONFIRMED": "1", "GEMINIAPIKEY": "key", "GROQAPIKEY": "key"}, clear=True):
            with patch.object(bot, "call_model", new_callable=AsyncMock, side_effect=fake_call):
                result = bot.ask_ai("test", "reel_script")
        self.assertEqual(json.loads(result)["title"], "Title")
        self.assertEqual(bot.load_model_stats()["tasks"]["reel_script"]["models"]["gemini/gemini-4-hydrogen"]["failures"], 1)

    def test_three_second_health_timeout_allows_longer_generation(self):
        events = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers["Content-Length"])
                request = json.loads(self.rfile.read(length))
                model = request["model"]
                probe = request["messages"][0]["content"] == "Reply with OK."
                events.append((model, probe, time.monotonic()))
                if model == "slow-probe":
                    time.sleep(4)
                elif not probe:
                    time.sleep(3.2)
                body = json.dumps({"choices": [{"message": {"content": "OK" if probe else "Long answer"}}]}).encode()
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    pass

            def log_message(self, format, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        endpoint = f"http://127.0.0.1:{server.server_port}/"
        env = {"FREE_TIER_CONFIRMED": "1", "GROQAPIKEY": "key",
               "GROQ_MODELS": "slow-probe,fast-probe"}
        with patch.dict("os.environ", env, clear=True), patch.object(bot, "GROQ_ENDPOINT", endpoint):
            self.assertEqual(bot.ask_ai("Generate content", "caption"), "Long answer")
        self.assertEqual([(item[0], item[1]) for item in events], [
            ("slow-probe", True), ("fast-probe", True), ("fast-probe", False)
        ])
        self.assertGreaterEqual(events[1][2] - events[0][2], 2.8)
        self.assertLess(events[1][2] - events[0][2], 4.5)
        stats = bot.load_model_stats()
        self.assertEqual(stats["health"]["groq/slow-probe"]["failures"], 1)
        self.assertEqual(stats["tasks"]["caption"]["models"]["groq/fast-probe"]["successes"], 1)

    def test_uncertain_publication_is_saved_and_blocks_retry(self):
        state = {"last_post_date": "", "replied_comments": []}
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(bot, "STATE_FILE", Path(tmp) / "state.json"):
                with patch.dict("os.environ", {"IGUSERID": "123"}, clear=True):
                    with patch.object(bot, "ask_ai", return_value="text"), patch.object(bot, "generate_image", return_value="https://example.com/image.jpg"), patch.object(bot, "wait_for_container"), patch.object(bot, "graph", side_effect=[{"id": "container"}, requests.Timeout()]):
                        with self.assertRaises(requests.Timeout):
                            bot.publish(state, "image", "topic")
                    persisted = json.loads(bot.STATE_FILE.read_text(encoding="utf-8"))
                    self.assertEqual(persisted["pending_publish"]["container_id"], "container")
                    with self.assertRaisesRegex(RuntimeError, "uncertain outcome"):
                        bot.publish(persisted, "image", "topic")

    def test_uncertain_reply_is_not_retried(self):
        state = {"last_post_date": "", "replied_comments": []}
        results = [
            {"username": "own"},
            {"data": [{"id": "post"}]},
            {"data": [{"id": "comment", "username": "other", "text": "Hi"}]},
            requests.Timeout(),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(bot, "STATE_FILE", Path(tmp) / "state.json"):
                with patch.dict("os.environ", {"IGUSERID": "123"}, clear=True):
                    with patch.object(bot, "ask_ai", return_value="Hello"), patch.object(bot, "graph", side_effect=results):
                        with self.assertRaises(RuntimeError):
                            bot.reply_to_comments(state)
                    self.assertEqual(state["pending_replies"], ["comment"])
                    again = results[:3]
                    with patch.object(bot, "graph", side_effect=again) as call:
                        with self.assertRaises(RuntimeError):
                            bot.reply_to_comments(state)
                        self.assertEqual(call.call_count, 3)

    def test_own_comment_is_skipped(self):
        state = {"last_post_date": "", "replied_comments": []}
        results = [{"username": "MyAccount"}, {"data": [{"id": "p"}]},
                   {"data": [{"id": "c", "username": "myaccount"}]}]
        with patch.dict("os.environ", {"IGUSERID": "123"}, clear=True):
            with patch.object(bot, "graph", side_effect=results), patch.object(bot, "ask_ai") as ai:
                bot.reply_to_comments(state)
                ai.assert_not_called()


if __name__ == "__main__":
    unittest.main()
