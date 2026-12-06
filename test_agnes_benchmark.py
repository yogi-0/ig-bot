import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import video_benchmark
import agnes_omnimodal_benchmark as omnimodal


class AgnesVideoRetryTests(unittest.TestCase):
    def test_video_url_extractor_accepts_common_fields(self):
        self.assertEqual(video_benchmark.find_video_url({"video_url": "https://cdn.example/video.mp4"}), "https://cdn.example/video.mp4")
        self.assertEqual(video_benchmark.find_video_url({"result": {"url": "https://cdn.example/result.mp4"}}), "https://cdn.example/result.mp4")
        self.assertEqual(video_benchmark.find_video_url({"data": {"video_url": "https://cdn.example/nested.mp4"}}), "https://cdn.example/nested.mp4")

    def test_video_id_extractor_accepts_nested_task_id(self):
        self.assertEqual(video_benchmark.find_video_id({"data": {"id": 123}}), "123")
        self.assertEqual(video_benchmark.find_video_id({"task_id": "task-1"}), "task-1")

    @patch.dict("os.environ", {"AGNES_VIDEO_MAX_RETRIES": "2"}, clear=False)
    @patch("video_benchmark.time.sleep")
    @patch("video_benchmark.requests.post")
    def test_queue_full_retries_then_succeeds(self, post, sleep):
        busy = Mock(status_code=503, headers={"Retry-After": "1"})
        busy.json.return_value = {"error": "video queue is full, please retry later"}
        ok = Mock(status_code=200, headers={"x-request-id": "req-1"})
        ok.json.return_value = {"video_id": "vid-1"}
        post.side_effect = [busy, ok]
        response, data, retries = video_benchmark.post_agnes_with_queue_retry("https://example.test/v1/videos", {}, {})
        self.assertIs(response, ok)
        self.assertEqual(data["video_id"], "vid-1")
        self.assertEqual(retries, 1)
        sleep.assert_called_once_with(1.0)

    @patch.dict("os.environ", {"AGNES_VIDEO_MAX_RETRIES": "1"}, clear=False)
    @patch("video_benchmark.time.sleep")
    @patch("video_benchmark.requests.post")
    def test_queue_full_exhaustion_is_clear(self, post, sleep):
        busy = Mock(status_code=429, headers={})
        busy.json.return_value = {"message": "video queue is full"}
        post.return_value = busy
        with self.assertRaisesRegex(RuntimeError, "queue is full"):
            video_benchmark.post_agnes_with_queue_retry("https://example.test/v1/videos", {}, {})


class AgnesVisionTests(unittest.TestCase):
    def test_vision_uses_local_image_as_data_url(self):
        png = bytes([137, 80, 78, 71, 13, 10, 26, 10]) + b"0" * 100
        testcase = self
        class Completions:
            def create(self, **kwargs):
                image_url = kwargs["messages"][0]["content"][1]["image_url"]["url"]
                testcase.assertTrue(image_url.startswith("data:image/png;base64,"))
                testcase.assertEqual(base64.b64decode(image_url.split(",", 1)[1]), png)
                return Mock(choices=[Mock(message=Mock(content="A lunar scene."))])
        client = Mock(chat=Mock(completions=Completions()))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.png"
            path.write_bytes(png)
            result = omnimodal.run_vision(client, path)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["input_source"], "local_base64_data_url")


if ( __name__ == "__main__" ):
    unittest.main()
