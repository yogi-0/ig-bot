import argparse
import base64
import asyncio
import contextlib
import io
import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import requests

import bot
import viral_discovery
import video_benchmark


class VideoBenchmarkTests(unittest.TestCase):
    @patch.dict("os.environ", {"AGNES_API_KEY": "", "AGNES_BENCHMARK_ALLOW_GENERATION": "1"}, clear=False)
    def test_agnes_without_key_is_skipped_without_network_call(self):
        result = video_benchmark.run_agnes()
        self.assertEqual(result["status"], "skipped")
        self.assertIn("AGNES_API_KEY", result["reason"])

    @patch.dict("os.environ", {"AGNES_API_KEY": "test-key", "AGNES_BENCHMARK_ALLOW_GENERATION": "0"}, clear=False)
    def test_agnes_generation_requires_explicit_opt_in(self):
        result = video_benchmark.run_agnes()
        self.assertEqual(result["status"], "skipped")
        self.assertIn("not explicitly enabled", result["reason"])

    @patch.dict("os.environ", {"REPLICATE_API_TOKEN": "", "VIDEO_BENCHMARK_ALLOW_PAID": "0"}, clear=False)
    def test_replicate_without_key_is_skipped(self):
        result = video_benchmark.run_replicate()
        self.assertEqual(result["status"], "skipped")

    @patch.dict("os.environ", {"REPLICATE_API_TOKEN": "test-token", "VIDEO_BENCHMARK_ALLOW_PAID": "0"}, clear=False)
    def test_replicate_is_opt_in_even_when_key_exists(self):
        result = video_benchmark.run_replicate()
        self.assertEqual(result["status"], "skipped")
        self.assertIn("not explicitly enabled", result["reason"])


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
        patcher = patch.object(bot, "_forced_refresh_done", False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_reel_script_prompt_uses_curiosity_loop_and_factual_counterpoint(self):
        prompt = bot.reel_script_prompt("Why people misunderstand sleep", "mixed")
        self.assertIn("SCENE 1 — HOOK", prompt)
        self.assertIn("SCENE 2 — TENSION", prompt)
        self.assertIn("SCENE 3 — PAYOFF", prompt)
        self.assertIn("three distinct hook approaches", prompt)
        self.assertIn("never write Hindi words in Roman script", prompt)
        self.assertIn("fake controversy", prompt)
        self.assertIn("nuance, exception", prompt)
        self.assertIn("Why people misunderstand sleep", prompt)

    def test_google_trends_rss_parser_keeps_india_trending_topics(self):
        xml = b"""<rss><channel><item><title>AI tools</title><link>https://trends.google.com/trends/explore?q=ai</link><pubDate>Sat, 06 Dec 2026 08:00:00 GMT</pubDate></item></channel></rss>"""
        items = viral_discovery.parse_news_rss(
            xml, source="google_trends_india"
        )
        self.assertEqual(items[0]["source"], "google_trends_india")
        self.assertEqual(items[0]["title"], "AI tools")

    def test_reddit_atom_parser_extracts_public_discussion_links(self):
        xml = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Why do people use AI agents?</title><link href="https://www.reddit.com/r/technology/comments/abc/example/"/><published>2026-12-06T08:00:00+00:00</published></entry></feed>"""
        items = viral_discovery.parse_atom_feed(xml)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["source"], "reddit_rss")
        self.assertIn("AI agents", items[0]["title"])

    def test_youtube_popular_maps_public_statistics_and_short_candidates(self):
        class Response:
            def raise_for_status(self):
                return None
            def json(self):
                return {"items": [{
                    "id": "video123",
                    "snippet": {
                        "title": "A useful technology explainer",
                        "channelTitle": "Example Channel",
                        "publishedAt": "2026-12-06T07:00:00Z",
                    },
                    "statistics": {"viewCount": "10000", "likeCount": "500", "commentCount": "50"},
                    "contentDetails": {"duration": "PT45S"},
                }]}
        calls = []
        def http_get(url, **kwargs):
            calls.append((url, kwargs))
            return Response()
        items, errors = viral_discovery.fetch_youtube_popular(
            "test-key", http_get=http_get
        )
        self.assertEqual(errors, [])
        self.assertEqual(items[0]["view_count"], 10000)
        self.assertTrue(items[0]["short_candidate"])
        self.assertEqual(items[0]["url"], "https://www.youtube.com/watch?v=video123")
        self.assertEqual(calls[0][1]["params"]["regionCode"], "IN")

    def test_cross_source_topic_opportunities_prioritize_repeated_topics(self):
        report = viral_discovery.build_discovery_report(
            [], [], [], [],
            youtube=[{"title": "AI agents are changing work"}],
            trends=[{"title": "AI agents in business"}],
            reddit=[{"title": "How do AI agents work?"}],
        )
        self.assertTrue(report["topic_opportunities"])
        top = report["topic_opportunities"][0]
        self.assertIn("ai agents", top["topic"].lower())
        self.assertGreaterEqual(top["source_count"], 2)
        rendered = viral_discovery.render_markdown(report)
        self.assertIn("Best topic opportunities", rendered)
        self.assertIn("YouTube India popular videos", rendered)

    def test_discovery_history_marks_new_and_rising_topics(self):
        with tempfile.TemporaryDirectory() as tmp:
            history_path = Path(tmp) / "discovery" / "history.jsonl"
            first = viral_discovery.build_discovery_report(
                [], [], [], [],
                youtube=[{"title": "AI agents are changing work"}],
                reddit=[{"title": "How do AI agents work?"}],
                generated_at="2026-12-05T08:00:00+00:00",
            )
            viral_discovery.add_historical_signals(first, history_path)
            self.assertEqual(first["topic_opportunities"][0]["momentum"], "new")

            second = viral_discovery.build_discovery_report(
                [], [], [], [],
                youtube=[{"title": "AI agents are changing work"}],
                trends=[{"title": "AI agents in business"}],
                reddit=[{"title": "How do AI agents work?"}],
                generated_at="2026-12-06T08:00:00+00:00",
            )
            viral_discovery.add_historical_signals(second, history_path)
            ai_agents = next(
                item for item in second["topic_opportunities"]
                if item["topic"] == "ai agents"
            )
            self.assertEqual(ai_agents["momentum"], "rising")
            self.assertEqual(ai_agents["historical_runs"], 1)
            self.assertGreater(ai_agents["score_change"], 0)
            self.assertEqual(second["historical_context"]["snapshots_analyzed"], 1)

    def test_instagram_hashtag_discovery_uses_graph_api_metadata_only(self):
        calls = []
        def graph_get(path, params):
            calls.append((path, params))
            if path == "ig_hashtag_search":
                return {"data": [{"id": "tag-123"}]}
            return {"data": [{
                "id": "media-1",
                "caption": "A useful public caption",
                "permalink": "https://www.instagram.com/reel/ABC123/",
                "timestamp": "2026-12-05T10:00:00+00:00",
                "like_count": 100,
                "comments_count": 10,
                "media_type": "VIDEO",
            }]}
        items, errors = viral_discovery.discover_instagram_hashtags(
            graph_get, "ig-user", ["#technology"], per_hashtag=5
        )
        self.assertEqual(errors, [])
        self.assertEqual(items[0]["url"], "https://www.instagram.com/reel/ABC123/")
        self.assertEqual(items[0]["interaction_score"], 120)
        self.assertEqual(calls[0][0], "ig_hashtag_search")
        self.assertEqual(calls[1][0], "tag-123/top_media")
        self.assertIn("permalink", calls[1][1]["fields"])

    def test_instagram_discovery_records_api_errors_without_aborting(self):
        def graph_get(path, params):
            raise requests.HTTPError("permission denied")
        items, errors = viral_discovery.discover_instagram_hashtags(
            graph_get, "ig-user", ["technology"]
        )
        self.assertEqual(items, [])
        self.assertEqual(errors, [{"hashtag": "technology", "error": "HTTPError"}])

    def test_manual_references_accept_only_instagram_permalink_urls(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trend_sources.json"
            path.write_text(json.dumps([
                {"url": "https://www.instagram.com/reel/ABC123/", "title": "Reference", "notes": "Hook structure"},
                {"url": "https://example.com/reel/ABC123", "title": "External"},
                {"url": "http://instagram.com/reel/ABC123/", "title": "Insecure"},
            ]), encoding="utf-8")
            items = viral_discovery.load_manual_references(path)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Reference")

    def test_news_rss_and_report_rendering(self):
        xml = b"""<rss><channel><item><title>New science discovery</title><link>https://news.example/story</link><pubDate>Fri, 05 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
        news = viral_discovery.parse_news_rss(xml)
        report = viral_discovery.build_discovery_report([], news, [], [])
        rendered = viral_discovery.render_markdown(report)
        self.assertIn("New science discovery", rendered)
        self.assertIn("https://news.example/story", rendered)
        self.assertIn("does not download or repost source media", rendered)
        self.assertEqual(report["niche"], "mixed")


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

    def test_discovery_probes_all_models_once_and_uses_passed_models(self):
        async def fake_call(session, provider, model, key, prompt, probe=False):
            if probe and model == "broken":
                raise bot.ModelRequestError("HTTP 404")
            return "OK" if probe else "Generated text"

        env = {"FREE_TIER_CONFIRMED": "1", "AUTO_MODEL_DISCOVERY": "1",
               "GROQAPIKEY": "secret", "AI_MODELS_CAPTION": "groq/working"}
        items = [{"id": "working"}, {"id": "broken"}]
        with patch.dict("os.environ", env, clear=True):
            with patch.object(bot, "provider_catalog", return_value=items) as catalog:
                with patch.object(bot, "call_model", new_callable=AsyncMock, side_effect=fake_call) as call:
                    self.assertEqual(bot.ask_ai("first", "caption"), "Generated text")
                    self.assertEqual(bot.ask_ai("second", "caption"), "Generated text")
                    self.assertEqual(catalog.call_count, 1)
                    self.assertEqual([c.args[2] for c in call.call_args_list], [
                        "working", "broken", "working", "working"
                    ])
                    self.assertEqual([c.kwargs.get("probe", False) for c in call.call_args_list],
                                     [True, True, False, False])
        saved = json.loads(bot.MODEL_CATALOG_FILE.read_text(encoding="utf-8"))
        self.assertTrue(saved["providers"]["groq"][0]["probe"]["ok"])
        self.assertEqual(saved["providers"]["groq"][1]["probe"]["error"], "HTTP 404")
        self.assertNotIn("secret", json.dumps(saved))

    def test_old_catalog_is_reused_and_partial_errors_are_visible(self):
        env = {"FREE_TIER_CONFIRMED": "1", "AUTO_MODEL_DISCOVERY": "1",
               "GROQAPIKEY": "key", "GEMINIAPIKEY": "key"}
        response = requests.Response()
        response.status_code = 503
        failure = requests.HTTPError("private", response=response)
        async def fake_call(session, provider, model, key, prompt, probe=False):
            return "OK" if probe else "text"
        def fake_catalog(provider, key):
            if provider == "gemini":
                raise failure
            return [{"id": "working"}]
        output = io.StringIO()
        with patch.dict("os.environ", env, clear=True), contextlib.redirect_stdout(output):
            with patch.object(bot, "provider_catalog", side_effect=fake_catalog) as catalog:
                with patch.object(bot, "call_model", new_callable=AsyncMock, side_effect=fake_call):
                    self.assertEqual(bot.ask_ai("first", "caption"), "text")
                    saved = json.loads(bot.MODEL_CATALOG_FILE.read_text(encoding="utf-8"))
                    saved["probe_date"] = "2000-01-01"
                    bot.MODEL_CATALOG_FILE.write_text(json.dumps(saved), encoding="utf-8")
                    self.assertEqual(bot.ask_ai("second", "caption"), "text")
                    self.assertEqual(catalog.call_count, 2)
        self.assertIn('Provider catalog failures: {"gemini": "HTTP 503"}', output.getvalue())

    def test_manual_catalog_preserves_existing_probe_results(self):
        env = {"FREE_TIER_CONFIRMED": "1", "AUTO_MODEL_DISCOVERY": "1", "GROQAPIKEY": "key"}
        async def fake_call(session, provider, model, key, prompt, probe=False):
            return "OK" if probe else "text"
        with patch.dict("os.environ", env, clear=True):
            with patch.object(bot, "provider_catalog", side_effect=lambda *args: [{"id": "working"}]):
                with patch.object(bot, "call_model", new_callable=AsyncMock, side_effect=fake_call) as call:
                    bot.ask_ai("first", "caption")
                    bot.discover_catalogs()
                    bot.ask_ai("second", "caption")
                    self.assertEqual(sum(bool(c.kwargs.get("probe")) for c in call.call_args_list), 1)

    def test_requested_refresh_runs_only_once_per_process(self):
        env = {"FREE_TIER_CONFIRMED": "1", "AUTO_MODEL_DISCOVERY": "1", "GROQAPIKEY": "key"}
        async def fake_call(session, provider, model, key, prompt, probe=False):
            return "OK" if probe else "text"
        with patch.dict("os.environ", env, clear=True):
            with patch.object(bot, "provider_catalog", side_effect=lambda *args: [{"id": "working"}]) as catalog:
                with patch.object(bot, "call_model", new_callable=AsyncMock, side_effect=fake_call) as call:
                    bot.ask_ai("first", "caption")
                    with patch.dict("os.environ", {"REFRESH_MODEL_CACHE": "1"}):
                        bot.ask_ai("second", "caption")
                        bot.ask_ai("third", "caption")
                    self.assertEqual(catalog.call_count, 2)
                    self.assertEqual(sum(bool(c.kwargs.get("probe")) for c in call.call_args_list), 2)

    def test_requested_refresh_requires_automatic_discovery_opt_in(self):
        env = {"FREE_TIER_CONFIRMED": "1", "REFRESH_MODEL_CACHE": "1", "GROQAPIKEY": "key"}
        with patch.dict("os.environ", env, clear=True), patch.object(bot, "provider_catalog") as catalog:
            with self.assertRaisesRegex(RuntimeError, "AUTO_MODEL_DISCOVERY"):
                bot.ask_ai("text", "caption")
            catalog.assert_not_called()

    def test_discovery_fails_if_no_models_pass(self):
        env = {"FREE_TIER_CONFIRMED": "1", "AUTO_MODEL_DISCOVERY": "1", "GROQAPIKEY": "key"}
        with patch.dict("os.environ", env, clear=True):
            with patch.object(bot, "provider_catalog", return_value=[{"id": "broken"}]):
                with patch.object(bot, "call_model", new_callable=AsyncMock, side_effect=bot.ModelRequestError("HTTP 404")):
                    with self.assertRaisesRegex(RuntimeError, "No catalog models passed"):
                        bot.ask_ai("text", "caption")
        saved = json.loads(bot.MODEL_CATALOG_FILE.read_text(encoding="utf-8"))
        self.assertEqual(saved["providers"]["groq"][0]["probe"]["error"], "HTTP 404")

    def test_catalog_probe_continues_after_null_model_content(self):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers["Content-Length"])
                request = json.loads(self.rfile.read(length))
                content = None if request["model"] == "null-content" else "OK"
                body = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        endpoint = f"http://127.0.0.1:{server.server_port}/"
        env = {"FREE_TIER_CONFIRMED": "1", "AUTO_MODEL_DISCOVERY": "1", "GROQAPIKEY": "key"}
        items = [{"id": "null-content"}, {"id": "working"}]
        with patch.dict("os.environ", env, clear=True), patch.object(bot, "GROQ_ENDPOINT", endpoint):
            with patch.object(bot, "provider_catalog", return_value=items):
                self.assertEqual(bot.ask_ai("test", "caption"), "OK")
        saved = json.loads(bot.MODEL_CATALOG_FILE.read_text(encoding="utf-8"))
        self.assertEqual(saved["providers"]["groq"][0]["probe"]["error"], "response content is not text")
        self.assertTrue(saved["providers"]["groq"][1]["probe"]["ok"])
        self.assertIn("probe_date", saved)

    def test_gemini_null_text_is_a_model_failure(self):
        response = Mock(status=200, text=AsyncMock(return_value=json.dumps({
            "candidates": [{"content": {"parts": [{"text": None}]}}]
        })))
        context = MagicMock()
        context.__aenter__ = AsyncMock(return_value=response)
        context.__aexit__ = AsyncMock(return_value=False)
        session = Mock()
        session.post.return_value = context
        with self.assertRaisesRegex(bot.ModelRequestError, "response content is not text"):
            asyncio.run(bot.call_model(session, "gemini", "model", "key", "prompt"))

    def test_provider_non_json_http_body_is_a_recoverable_model_failure(self):
        response = Mock(status=200, text=AsyncMock(return_value="<html>temporarily unavailable</html>"))
        context = MagicMock()
        context.__aenter__ = AsyncMock(return_value=response)
        context.__aexit__ = AsyncMock(return_value=False)
        session = Mock()
        session.post.return_value = context
        with self.assertRaisesRegex(bot.ModelRequestError, "invalid JSON response"):
            asyncio.run(bot.call_model(session, "groq", "model", "key", "prompt"))

    def test_invalid_storyboard_response_falls_back_to_next_provider(self):
        valid = json.dumps({"visuals": [
            "A detailed cinematic scene showing a glowing city and connected neural networks.",
            "A detailed cinematic scene showing a person navigating a complex information maze.",
            "A detailed cinematic scene showing a clear path emerging from a field of ideas.",
        ]})

        async def fake_call(session, provider, model, key, prompt, probe=False):
            if probe:
                return "OK"
            return "not JSON" if provider == "gemini" else valid

        with patch.dict("os.environ", {
            "FREE_TIER_CONFIRMED": "1", "GEMINIAPIKEY": "key", "GROQAPIKEY": "key"
        }, clear=True), patch.object(
            bot, "call_model", new_callable=AsyncMock, side_effect=fake_call
        ):
            self.assertEqual(bot.ask_ai("storyboard", "reel_storyboard"), valid)
        stats = bot.load_model_stats()["tasks"]["reel_storyboard"]["models"]
        self.assertEqual(stats["gemini/gemini-4-hydrogen"]["failures"], 1)
        self.assertEqual(stats["groq/llama-3.3-70b-versatile"]["successes"], 1)

    def test_voice_selection_prefers_hindi_for_devanagari(self):
        with patch.dict("os.environ", {"REEL_VOICE_HI": "hi-IN-SwaraNeural"}, clear=True):
            self.assertEqual(bot.voice_for_text("यह एक हिन्दी वाक्य है"), "hi-IN-SwaraNeural")

    def test_voice_selection_uses_english_for_latin_script(self):
        with patch.dict("os.environ", {"REEL_VOICE_EN": "en-US-AriaNeural"}, clear=True):
            self.assertEqual(bot.voice_for_text("A clear English sentence"), "en-US-AriaNeural")

    def test_descriptive_voice_setting_falls_back_to_default(self):
        with patch.dict("os.environ", {
            "REEL_VOICE_EN": "Edge TTS voice for Latin-script scenes (default: en-US-AriaNeural)"
        }, clear=True):
            self.assertEqual(bot.voice_for_text("A clear English sentence"), "en-US-AriaNeural")

    def test_sarvam_tts_sends_hinglish_payload_and_decodes_audio(self):
        audio = base64.b64encode(b"fake-mp3-audio").decode("ascii")
        response = Mock()
        response.json.return_value = {"audios": [audio]}
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {
            "SARVAM_API_KEY": "test-key",
            "REEL_LANGUAGE": "mixed",
            "SARVAM_TTS_SPEAKER": "ishita_enhi_stories",
        }, clear=True), patch("bot.requests.post", return_value=response) as post:
            output = Path(directory) / "scene.mp3"
            bot.generate_sarvam_audio("आज AI आपके काम करने का तरीका बदल रहा है।", output)
            self.assertEqual(output.read_bytes(), b"fake-mp3-audio")
        kwargs = post.call_args.kwargs
        self.assertEqual(kwargs["headers"]["api-subscription-key"], "test-key")
        self.assertEqual(kwargs["json"]["model"], "bulbul:v4-flash")
        self.assertEqual(kwargs["json"]["speaker"], "ishita_enhi_companion")
        self.assertTrue(kwargs["json"]["enable_preprocessing"])
        self.assertEqual(kwargs["json"]["language_code"], "hi-IN")
        self.assertEqual(kwargs["json"]["output_audio_codec"], "mp3")

    def test_sarvam_tts_surfaces_api_validation_error(self):
        response = Mock()
        response.ok = False
        response.status_code = 400
        response.status = 400
        response.json.return_value = {"error": {"message": "Speaker is not compatible with model", "request_id": "test-request"}}
        with patch.dict("os.environ", {"SARVAM_API_KEY": "test-key"}, clear=True), patch(
            "bot.requests.post", return_value=response
        ):
            with self.assertRaisesRegex(RuntimeError, "Speaker is not compatible with model"):
                bot.generate_sarvam_audio("नमस्ते", "unused.mp3")

    def test_sarvam_tts_requires_api_key(self):
        with patch.dict("os.environ", {}, clear=True), self.assertRaisesRegex(RuntimeError, "SARVAM_API_KEY"):
            bot.generate_sarvam_audio("नमस्ते", "unused.mp3")

    def test_parse_reel_visuals_requires_three_useful_prompts(self):
        prompts = ["A detailed visual scene description with subject and lighting." for _ in range(3)]
        self.assertEqual(bot.parse_reel_visuals(json.dumps({"visuals": prompts})), prompts)
        for invalid in (
            {"visuals": prompts[:2]},
            {"visuals": ["too short", prompts[1], prompts[2]]},
            {"visuals": "not a list"},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                bot.parse_reel_visuals(json.dumps(invalid))

    def test_generate_reel_visual_saves_portrait_image_and_checks_billing_guard(self):
        image_buffer = io.BytesIO()
        bot.Image.new("RGB", (640, 640), "navy").save(image_buffer, format="PNG")
        generated = Mock()
        generated.json.return_value = {"data": [{"url": "https://gen.pollinations.ai/generated.jpg"}]}
        downloaded = Mock()
        downloaded.content = image_buffer.getvalue()
        with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {
            "FREE_TIER_CONFIRMED": "1", "POLLINATIONSKEY": "test-key",
        }, clear=True), patch.object(bot.requests, "post", return_value=generated) as post, patch.object(
            bot.requests, "get", return_value=downloaded
        ):
            target = Path(directory) / "scene.jpg"
            bot.generate_reel_visual("A luminous neural network connecting people", target, 1)
            with bot.Image.open(target) as result:
                self.assertEqual(result.size, (720, 1280))
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer test-key")
        self.assertEqual(post.call_args.kwargs["json"]["size"], "720x1280")
        self.assertIn("portrait 720x1280", post.call_args.kwargs["json"]["prompt"])
        self.assertIn("Do not include any words", post.call_args.kwargs["json"]["prompt"])

    def test_generate_reel_visual_requires_billing_confirmation(self):
        with patch.dict("os.environ", {"POLLINATIONSKEY": "test-key"}, clear=True), patch.object(
            bot.requests, "post"
        ) as post:
            with self.assertRaisesRegex(RuntimeError, "FREE_TIER_CONFIRMED"):
                bot.generate_reel_visual("A scene", "unused.jpg", 1)
            post.assert_not_called()

    def test_mix_background_music_uses_voice_ducking_and_replaces_video(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "reel.mp4"
            music = root / "background.mp3"
            video.write_bytes(b"original-video")
            music.write_bytes(b"music")
            calls = []
            def fake_run(command, **kwargs):
                calls.append(command)
                if command[0] == "ffprobe":
                    return Mock(stdout="12.5\n")
                Path(command[-1]).write_bytes(b"mixed-video")
                return Mock(stdout="", stderr="")
            with patch("bot.subprocess.run", side_effect=fake_run):
                result = bot.mix_background_music(video, music)
            self.assertEqual(result, video)
            self.assertEqual(video.read_bytes(), b"mixed-video")
            self.assertEqual(len(calls), 2)
            render_command = calls[1]
            self.assertIn("-stream_loop", render_command)
            graph = render_command[render_command.index("-filter_complex") + 1]
            self.assertIn("sidechaincompress", graph)
            self.assertIn("loudnorm", graph)
            self.assertIn("afade=t=out:st=11.500:d=1", graph)
            self.assertIn("-shortest", render_command)

    def test_mix_background_music_skips_missing_optional_track(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "reel.mp4"
            video.write_bytes(b"original-video")
            with patch("bot.subprocess.run") as run:
                result = bot.mix_background_music(video, Path(directory) / "missing.mp3")
            self.assertEqual(result, video)
            self.assertEqual(video.read_bytes(), b"original-video")
            run.assert_not_called()

    def test_scene_frame_timings_are_contiguous_and_rounded_up(self):
        self.assertEqual(bot.scene_frame_timings([1.0, 1.01, 0.5]), [
            {"startFrame": 0, "endFrame": 30},
            {"startFrame": 30, "endFrame": 61},
            {"startFrame": 61, "endFrame": 76},
        ])

    def test_scene_frame_timings_reject_invalid_durations(self):
        for durations in ([0], [-1], ["1"]):
            with self.subTest(durations=durations), self.assertRaises(ValueError):
                bot.scene_frame_timings(durations)

    def test_publish_requires_explicit_approval(self):
        state = {"last_post_date": "", "replied_comments": []}
        with patch.dict("os.environ", {"IGUSERID": "123"}, clear=True):
            with patch.object(bot, "graph") as graph:
                with self.assertRaisesRegex(RuntimeError, "Publishing is blocked"):
                    bot.publish(state, "image", "topic")
                graph.assert_not_called()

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
                            bot.publish(state, "image", "topic", approval="APPROVE")
                    persisted = json.loads(bot.STATE_FILE.read_text(encoding="utf-8"))
                    self.assertEqual(persisted["pending_publish"]["container_id"], "container")
                    with self.assertRaisesRegex(RuntimeError, "uncertain outcome"):
                        bot.publish(persisted, "image", "topic", approval="APPROVE")

    def test_uncertain_reply_is_not_retried(self):
        state = {"last_post_date": "", "replied_comments": []}
        results = [
            {"username": "own"},
            {"data": [{"id": "post", "timestamp": "2026-01-01T00:00:00+0000"}]},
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
        results = [{"username": "MyAccount"}, {"data": [{"id": "p", "timestamp": "2026-01-01T00:00:00+0000"}]},
                   {"data": [{"id": "c", "username": "myaccount"}]}]
        with patch.dict("os.environ", {"IGUSERID": "123"}, clear=True):
            with patch.object(bot, "graph", side_effect=results), patch.object(bot, "ask_ai") as ai:
                bot.reply_to_comments(state)
                ai.assert_not_called()

    def test_comments_check_requested_newest_posts_across_pages(self):
        state = {"last_post_date": "", "replied_comments": []}
        results = [
            {"username": "own"},
            {"data": [{"id": "older", "timestamp": "2025-01-01T00:00:00+0000"},
                      {"id": "newest", "timestamp": "2026-04-01T00:00:00+0000"}],
             "paging": {"next": "opaque URL", "cursors": {"after": "next-cursor"}}},
            {"data": [{"id": "middle", "timestamp": "2026-03-01T00:00:00+0000"}]},
            {"data": []},
            {"data": []},
        ]
        with patch.dict("os.environ", {"IGUSERID": "123"}, clear=True):
            with patch.object(bot, "graph", side_effect=results) as graph:
                bot.reply_to_comments(state, 2)
        self.assertEqual(graph.call_args_list[2].kwargs["params"]["after"], "next-cursor")
        self.assertEqual([call.args[1] for call in graph.call_args_list[3:]],
                         ["newest/comments", "middle/comments"])

    def test_media_pagination_rejects_repeated_cursor(self):
        page = {"data": [], "paging": {"next": "next", "cursors": {"after": "same"}}}
        with patch.object(bot, "graph", return_value=page):
            with self.assertRaisesRegex(RuntimeError, "repeated cursor"):
                bot.recent_media("123", 3)

    def test_media_pagination_supports_time_cursor_without_reusing_next_url(self):
        pages = [
            {"data": [], "paging": {"next": "https://example.com/ignored?until=123&access_token=secret"}},
            {"data": [{"id": "p", "timestamp": "2026-01-01T00:00:00+0000"}]},
        ]
        with patch.object(bot, "graph", side_effect=pages) as graph:
            self.assertEqual(bot.recent_media("123", 1), ["p"])
        self.assertEqual(graph.call_args.args[1], "123/media")
        self.assertEqual(graph.call_args.kwargs["params"],
                         {"fields": "id,timestamp", "limit": 100, "until": "123"})

    def test_comments_mode_validates_and_passes_post_count(self):
        with patch("sys.argv", ["bot.py", "--mode", "comments", "--posts", "12"]):
            with patch.object(bot, "load_state", return_value={}), patch.object(bot, "reply_to_comments") as reply:
                bot.main()
                reply.assert_called_once_with({}, 12)
        for value in ("0", "-1", "abc"):
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                bot.positive_post_count(value)


if __name__ == "__main__":
    unittest.main()
