import json
import math
from pathlib import Path
import struct
import shutil
import subprocess
import tempfile
import tomllib
import unittest
import wave

from github_daily.core import ROOT, load_config, executable, save_json
from github_daily.media import H264, render, run_command


class RenderTests(unittest.TestCase):
    def test_real_1080p_render_with_music_and_continuous_audio(self):
        config = load_config()
        for key in ("ffmpeg", "ffprobe"):
            config[key] = shutil.which(executable(config, config[key])) or executable(config, config[key])
        if not Path(config["ffmpeg"]).exists():
            self.skipTest("先安装 FFmpeg 后运行成片集成测试")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config["root"] = root
            (root / "assets").mkdir()
            directory = root / "run"
            directory.mkdir()
            wav = directory / "fixture.wav"
            with wave.open(str(wav), "wb") as stream:
                stream.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
                stream.writeframes(b"".join(struct.pack("<h", round(1000 * math.sin(2 * math.pi * 440 * i / 24000)) if i < 6000 else 0) for i in range(24000)))
            run_command([config["ffmpeg"], "-hide_banner", "-y", "-f", "lavfi", "-i", "color=c=0x123344:s=640x360:r=30", "-t", "0.4", *H264, "-pix_fmt", "yuv420p", root / "assets/intro.mp4"])
            projects = [{"name": "fixture/tool", "github_url": "https://github.com/fixture/tool", "summary": "成片测试项目", "features": ["第一项功能", "第二项功能"], "stars": 1234, "observed_at": "2026-11-30T19:00:00+08:00"}]
            sections = [
                {"project": None, "heading": "部署集成测试", "points": ["画面和字幕"], "sentences": ["第一句测试。"]},
                {"project": "fixture/tool", "heading": "测试", "points": ["功能"], "sentences": ["第二句测试。"]},
            ]
            manifest = [{"section": i, "file": str(wav), "duration": 0.5, "sample_rate": 24000, "text": s["sentences"][0], "start": i * 0.5, "end": (i + 1) * 0.5, "speech_start": i * 0.5 + 0.05, "speech_end": (i + 1) * 0.5 - 0.05} for i, s in enumerate(sections)]
            save_json(directory / "audio.json", manifest)
            result = render(config, {"date": "2026-11-30"}, directory, {"sections": sections}, projects)
            self.assertEqual(result["width"], 1920)
            self.assertEqual(result["height"], 1080)
            self.assertLess(result["audio_video_delta"], 0.1)
            self.assertAlmostEqual(result["duration"], 1.0, delta=0.1)
            self.assertTrue((directory / "cover.png").exists())
            self.assertIn("第二句测试", (directory / "subtitles.srt").read_text())
            self.assertTrue((directory / "music.json").exists())
            decoded = subprocess.run([config["ffmpeg"], "-v", "error", "-ss", "0.6", "-i", str(directory / "video.mp4"), "-t", "0.2", "-f", "s16le", "-ac", "1", "-"], capture_output=True, check=True).stdout
            samples = struct.unpack(f"<{len(decoded)//2}h", decoded)
            self.assertGreater(sum(sample * sample for sample in samples) / len(samples), 10, "没有人声的片段也应该听得到背景音乐")


if __name__ == "__main__":
    unittest.main()
