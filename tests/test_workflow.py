from datetime import datetime, timedelta
from email.message import Message
import io
import json
import tempfile
from pathlib import Path
import unittest
from argparse import Namespace
from contextlib import nullcontext
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError
from zoneinfo import ZoneInfo

from github_daily.core import Store, WorkflowError, load_config, lock, save_json
from github_daily.editorial import add_opening, post_metadata, script, validate_selection, validate_script
from github_daily.gpu import acquire
from github_daily.media import card_html, srt, timestamp, wrap_subtitle
from github_daily.publish import find_submission, playback_quality, publish, update
from github_daily.sources import canonical_repo, repos_in, request_json
from github_daily.__main__ import execute, stage, synthesize


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for name in ("data", "runs", "assets"):
            (self.root / name).mkdir()
        self.store = Store(self.root)
        self.cutoff = datetime(2026, 11, 30, 19, tzinfo=ZoneInfo("Asia/Shanghai"))

    def tearDown(self):
        self.store.db.close()
        self.temp.cleanup()

    def test_first_snapshot_does_not_invent_growth(self):
        self.assertIsNone(self.store.snapshot("owner/repo", 10000, self.cutoff))
        self.assertEqual(self.store.snapshot("owner/repo", 10025, self.cutoff + timedelta(days=1)), 25)
        self.assertEqual(self.store.snapshot("owner/repo", 9990, self.cutoff + timedelta(days=1, minutes=10)), -10)

    def test_stale_snapshot_is_not_called_daily_growth(self):
        self.store.snapshot("owner/repo", 10000, self.cutoff)
        self.assertIsNone(self.store.snapshot("owner/repo", 12000, self.cutoff + timedelta(days=3)))

    def test_featured_repositories_match_case_normalized_discovery_urls(self):
        run = self.store.create("2026-11-30", self.cutoff)
        self.store.mark_featured(run["id"], [{"name": "QwenLM/Qwen3-TTS"}])
        self.assertIn(canonical_repo("https://github.com/QwenLM/Qwen3-TTS"), self.store.recent(self.cutoff, 14))

    def test_normalize_and_reject_non_repository_links(self):
        self.assertEqual(canonical_repo("https://github.com/QwenLM/Qwen3-TTS/tree/main"), "qwenlm/qwen3-tts")
        self.assertEqual(canonical_repo("https://github.com/A/B.git"), "a/b")
        for url in ("https://github.com.evil.org/a/b", "https://github.com/topics/ai", "https://github.com/a/%2e%2e", "file:///etc/passwd", "https://github.com@evil.org/a/b"):
            self.assertIsNone(canonical_repo(url))
        self.assertEqual(repos_in("https://github.com/A/B https://github.com/a/b/tree/main"), {"a/b"})

    def test_model_cannot_select_invented_or_duplicate_repo(self):
        project = {"name": "a/b", "summary": "工具", "features": ["功能"], "workflow": ["输入", "处理", "输出"], "example": "具体例子", "audience": "开发者", "takeaway": "适合处理资料"}
        validate_selection({"projects": [project]}, {"a/b": {}}, 1)
        with self.assertRaises(ValueError):
            validate_selection({"projects": [{**project, "name": "invented/repo"}]}, {"a/b": {}}, 1)
        with self.assertRaises(ValueError):
            validate_selection({"projects": [project, project]}, {"a/b": {}, "a/c": {}}, 2)

    def test_chapter_order_must_match_selected_projects(self):
        section = {"project": None, "heading": "标题", "points": [], "sentences": ["一句话。"]}
        value = {"title": "日报", "description": "介绍", "sections": [section, {**section, "project": "a/b"}, section]}
        validate_script(value, ["a/b"])
        with self.assertRaises(ValueError):
            validate_script(value, ["a/c"])

    def test_overlong_script_is_rewritten_before_expensive_tts(self):
        section = {"project": None, "heading": "总览", "points": [], "sentences": ["字" * 650]}
        value = {"title": "日报", "description": "介绍", "sections": [section, {**section, "project": "a/b"}, section]}
        with self.assertRaisesRegex(ValueError, "超出2至4分钟预算"):
            validate_script(value, ["a/b"])

    def test_script_splits_paragraphs_for_project_card_switching(self):
        paragraph = "工具支持.NET。它能分析模块！比如你想追踪调用链？适合开发者。"
        section = {"project": None, "heading": "总览", "points": [], "sentences": ["看三个方向。接着逐个介绍。"]}
        value = {"title": "日报", "description": "介绍", "sections": [section.copy(), {**section, "project": "a/b", "sentences": [paragraph]}, section.copy()]}
        with patch("github_daily.editorial.DeepSeek") as deepseek:
            deepseek.return_value.generate.return_value = value
            result = script({"channel": "日报", "tags": []}, self.root, [{"name": "a/b", "github_url": "https://github.com/a/b"}])
        sentences = result["sections"][1]["sentences"]
        self.assertEqual(len(sentences), 4)
        self.assertEqual("".join(sentences), paragraph)
        self.assertEqual(sentences[0], "工具支持.NET。")
        self.assertEqual(len(result["sections"][0]["sentences"]), 2)

    def test_daily_title_and_full_links_are_idempotent(self):
        config = {"channel": "AI 日报"}
        projects = [{"name": "pingdotgg/t3code", "github_url": "https://github.com/pingdotgg/t3code"}]
        value = {"title": "2026-12-01｜GitHub AI 日报：编码助手", "description": "本期介绍。\n\n项目链接：\npingdotgg/t3code https://github.com/pingdotgg/t3code"}
        result = post_metadata(config, value, projects, "2026-12-01")
        self.assertEqual(result["title"], "2026-12-01｜AI 日报：编码助手")
        self.assertIn("pingdotgg/t3code\nhttps://github.com/pingdotgg/t3code", result["description"])
        self.assertEqual(result, post_metadata(config, result, projects, "2026-12-01"))
        custom = {"channel": "我的开源发现"}
        result = post_metadata(custom, value, projects, "2026-12-01")
        self.assertEqual(result, post_metadata(custom, result, projects, "2026-12-01"))

    def test_fixed_opening_precedes_overview_and_is_not_duplicated_on_resume(self):
        sentence = "大家好，我是陪你一起看ai世界的绊象。"
        overview = {"project": None, "sentences": ["今天看三个项目。", "接下来逐个介绍。"]}
        project = {"project": "a/b", "sentences": ["项目正文。"]}
        value = {"title": "日报", "sections": [overview, project]}
        config = {"opening_line": sentence}
        result = add_opening(config, value)
        self.assertEqual(result["sections"][0]["sentences"], [sentence, *overview["sentences"]])
        self.assertEqual(result["sections"][1], project)
        self.assertEqual(result, add_opening(config, result))
        self.assertEqual(len(value["sections"][0]["sentences"]), 2)

    def test_http_retry_respects_retry_after(self):
        headers = Message()
        headers["Retry-After"] = "4"
        response = io.BytesIO(b'{"ok": true}')
        with patch("github_daily.sources.urlopen", side_effect=[HTTPError("https://example.org", 429, "busy", headers, None), response]), patch("github_daily.sources.time.sleep") as sleep:
            self.assertEqual(request_json("https://example.org"), {"ok": True})
            sleep.assert_called_once_with(4)

    def test_auth_error_is_not_retried_or_logged_with_secrets(self):
        with patch("github_daily.sources.urlopen", side_effect=HTTPError("https://example.org", 401, "key=secret", Message(), None)), patch("github_daily.sources.time.sleep") as sleep:
            with self.assertRaises(WorkflowError) as caught:
                request_json("https://example.org", headers={"Authorization": "Bearer secret"})
            self.assertNotIn("secret", str(caught.exception))
            self.assertEqual(caught.exception.state, "needs_config")
            sleep.assert_not_called()

    def test_subtitle_timing_preserves_continuous_audio_without_inserted_pauses(self):
        manifest = [{"text": "第一句", "speech_start": 0.05, "speech_end": 1.01, "end": 1.1}, {"text": "第二句", "speech_start": 1.25, "speech_end": 3.15, "end": 3.3}]
        value, duration = srt(manifest)
        self.assertIn("00:00:00,050 --> 00:00:01,010", value)
        self.assertIn("00:00:01,250 --> 00:00:03,150", value)
        self.assertAlmostEqual(duration, 3.3)
        self.assertEqual(timestamp(3599.9996), "01:00:00,000")

    def test_subtitles_keep_english_words_intact(self):
        value = wrap_subtitle("其中 Reddit、HN、Polymarket 和 GitHub 无需 API Key 即可使用", width=18)
        self.assertIn("API", value)
        self.assertIn("GitHub", value)
        self.assertNotIn("A\nPI", value)

    def test_card_escapes_external_text(self):
        value = card_html({"channel": "日报", "root": self.root, "font": "font.otf"}, "2026-11-30", '<script>alert(1)</script>', ['<img src="https://evil.org">'])
        self.assertNotIn("<script>", value)
        self.assertNotIn('<img src="https://evil.org">', value)
        self.assertIn("&lt;script&gt;", value)

    def test_task_idempotency_and_path_boundary(self):
        first = self.store.create("2026-11-30", self.cutoff)
        second = self.store.create("2026-11-30", self.cutoff + timedelta(hours=1))
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(first["cutoff"], second["cutoff"])
        with self.assertRaises(WorkflowError):
            self.store.directory("../../etc")
        with self.assertRaises(WorkflowError):
            self.store.create("2026-11-30", self.cutoff, "../../bad")

    def test_already_submitted_never_opens_browser(self):
        run = self.store.create("2026-11-30", self.cutoff)
        self.store.submission(run["id"], {"bvid": "BVTest123", "status": "submitted"})
        with patch("github_daily.publish.sync_playwright") as browser:
            result = publish({"root": self.root}, self.store, run["id"], self.root)
            self.assertEqual(result["bvid"], "BVTest123")
            browser.assert_not_called()

    def test_update_requires_existing_video_and_never_creates_new_submission(self):
        run = self.store.create("2026-11-30", self.cutoff)
        with patch("github_daily.publish.sync_playwright") as browser:
            with self.assertRaisesRegex(WorkflowError, "没有已投稿的BV号"):
                update({"root": self.root}, self.store, run["id"], self.root)
        browser.assert_not_called()

    def test_review_does_not_require_old_video_to_match_new_render_format(self):
        run = self.store.create("2026-11-30", self.cutoff)
        args = Namespace(command="review", run_id=run["id"])
        with patch("github_daily.__main__.check") as check, patch("github_daily.__main__.publish", return_value={"bvid": "BVTest123", "status": "published"}):
            execute({"root": self.root}, self.store, args)
        check.assert_not_called()

    def test_published_card_without_status_label_uses_video_api(self):
        page = MagicMock()
        titles = page.get_by_text.return_value
        titles.count.return_value = 1
        row = titles.first.locator.return_value
        row.count.return_value = 1
        row.inner_text.return_value = "测试日报\n2026年12月01日 18:06:42\n编辑\n数据"
        links = row.locator.return_value
        links.count.return_value = 1
        links.nth.return_value.get_attribute.return_value = "https://www.bilibili.com/video/BV1931vzDE5s"
        page.request.get.return_value.json.return_value = {"code": 0, "data": {"state": 0}}
        result = find_submission(page, "测试日报")
        self.assertEqual(result["status"], "published")
        self.assertEqual(result["bvid"], "BV1931vzDE5s")

    def test_source_resolution_is_not_evidence_of_a_4k_playback_option(self):
        request = MagicMock()
        source = {"code": 0, "data": {"cid": 123, "dimension": {"width": 3840, "height": 2160}}}
        request.get.return_value.json.side_effect = [source, {"code": 0, "data": {"accept_quality": [80, 64], "accept_description": ["1080P", "720P"]}}]
        result = playback_quality(request, "BVTest123")
        self.assertEqual(result["source_dimensions"]["height"], 2160)
        self.assertFalse(result["has_4k"])

    def test_4k_option_is_reported_even_if_current_account_only_receives_1080p(self):
        request = MagicMock()
        request.get.return_value.json.side_effect = [
            {"code": 0, "data": {"cid": 123, "dimension": {"width": 3840, "height": 2160}}},
            {"code": 0, "data": {"quality": 80, "accept_quality": [120, 80], "accept_description": ["4K", "1080P"], "dash": {"video": [{"id": 80, "width": 1920, "height": 1080, "baseUrl": "private-cdn-url"}]}}},
        ]
        result = playback_quality(request, "BVTest123")
        self.assertTrue(result["has_4k"])
        self.assertEqual(result["streams"][0]["height"], 1080)
        self.assertNotIn("private-cdn-url", json.dumps(result))

    def test_uncertain_submission_never_clicks_submit_again(self):
        run = self.store.create("2026-11-30", self.cutoff)
        directory = self.store.directory(run["id"])
        save_json(directory / "script.json", {"title": "测试日报"})
        self.store.submission(run["id"], {"status": "submitting"})
        # Even if another pipeline stage changed the display state, the durable marker protects the submission.
        self.store.update(run["id"], "ready", "render")
        with patch("github_daily.publish.sync_playwright"), patch("github_daily.publish.context_for"), patch("github_daily.publish.require_login"), patch("github_daily.publish.challenge", return_value=False), patch("github_daily.publish.find_submission", return_value=None), patch("github_daily.publish.save_browser_state"), patch("github_daily.publish.fill_submission") as fill:
            with self.assertRaises(WorkflowError) as caught:
                publish({"root": self.root}, self.store, run["id"], directory)
            self.assertEqual(caught.exception.state, "submission_unknown")
            fill.assert_not_called()

    def test_resume_with_submission_record_preserves_original_artifacts(self):
        run = self.store.create("2026-11-30", self.cutoff)
        self.store.submission(run["id"], {"status": "submitting"})
        args = Namespace(command="resume", run_id=run["id"], no_publish=False)
        with patch("github_daily.__main__.produce") as produce, patch("github_daily.__main__.publish", return_value={"bvid": "BVTest123", "status": "submitted"}) as uploader:
            execute({"root": self.root}, self.store, args)
            produce.assert_not_called()
            uploader.assert_called_once()

    def test_explicit_retry_refreshes_cutoff_until_collection_is_completed(self):
        run = self.store.create("2026-11-30", self.cutoff)
        config = {"root": self.root, "publish": False}
        args = Namespace(command="run", date="2026-11-30", version="v1", no_publish=True)
        later = self.cutoff + timedelta(hours=2)
        with patch("github_daily.__main__.now", return_value=later), patch("github_daily.__main__.produce"):
            execute(config, self.store, args)
        self.assertEqual(self.store.get(run["id"])["cutoff"], later.isoformat())
        save_json(self.store.directory(run["id"]) / ".candidates.json", {"digest": "completed"})
        with patch("github_daily.__main__.now", return_value=later + timedelta(hours=1)), patch("github_daily.__main__.produce"):
            execute(config, self.store, args)
        self.assertEqual(self.store.get(run["id"])["cutoff"], later.isoformat())

    def test_missing_audio_is_regenerated_and_config_change_invalidates_cache(self):
        run = self.store.create("2026-11-30", self.cutoff)
        config = {"root": self.root, "timezone": "Asia/Shanghai"}
        wav = self.root / "voice.wav"
        calls = []

        def action():
            calls.append(True)
            wav.write_bytes(b"test audio")
            return [{"file": str(wav)}]

        stage(config, self.store, run, "audio", {"voice": "A"}, action)
        stage(config, self.store, run, "audio", {"voice": "A"}, action)
        self.assertEqual(len(calls), 1)
        wav.unlink()
        stage(config, self.store, run, "audio", {"voice": "A"}, action)
        stage(config, self.store, run, "audio", {"voice": "B"}, action)
        self.assertEqual(len(calls), 3)

    def test_gpu_requires_stable_eligible_card(self):
        config = {"root": self.root, "gpu_names": ["RTX 4090"], "gpu_wait_seconds": 0}
        idle = {"index": 2, "uuid": "GPU-test", "name": "NVIDIA RTX 4090", "free_mib": 24000, "util": 0}
        with patch("github_daily.gpu.devices", return_value=[idle]), patch("github_daily.gpu.time.sleep"):
            with acquire(config) as env:
                self.assertEqual(env["CUDA_VISIBLE_DEVICES"], "GPU-test")
        with patch("github_daily.gpu.devices", return_value=[{**idle, "util": 100}]), patch("github_daily.gpu.time.sleep"):
            with self.assertRaises(WorkflowError) as caught:
                with acquire(config):
                    pass
            self.assertEqual(caught.exception.state, "waiting_gpu")

    def test_online_voice_and_cpu_alignment_do_not_acquire_gpu(self):
        config = {"root": self.root, "tts_backend": "edge", "aligner_device": "cpu", "aligner_python": "python"}
        save_json(self.root / "audio.json", [{"file": "continuous.wav"}])
        with patch("github_daily.__main__.aligner_ready", return_value=True), patch("github_daily.__main__.acquire") as gpu, patch("github_daily.__main__.subprocess.run") as worker:
            worker.return_value.returncode = 0
            result = synthesize(config, self.root)
        gpu.assert_not_called()
        self.assertEqual(worker.call_count, 2)
        self.assertEqual(result[0]["file"], "continuous.wav")

    def test_local_voice_failure_never_falls_back_to_online_service(self):
        config = {"root": self.root, "tts_backend": "qwen", "aligner_device": "cpu", "aligner_python": "python"}
        with patch("github_daily.__main__.model_ready", return_value=True), patch("github_daily.__main__.aligner_ready", return_value=True), patch("github_daily.__main__.acquire", return_value=nullcontext({})), patch("github_daily.__main__.subprocess.run") as worker:
            worker.return_value.returncode = 1
            with self.assertRaises(WorkflowError) as error:
                synthesize(config, self.root)
        self.assertEqual(error.exception.state, "tts_failed")
        self.assertEqual(worker.call_count, 1)
        self.assertIn("github_daily.tts_worker", worker.call_args.args[0])

    def test_second_process_cannot_take_same_pipeline_lock(self):
        path = self.root / "data/pipeline.lock"
        with lock(path):
            with self.assertRaises(WorkflowError):
                with lock(path):
                    pass


if __name__ == "__main__":
    unittest.main()
