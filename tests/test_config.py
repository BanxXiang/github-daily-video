from pathlib import Path
import tempfile
import unittest

from github_daily.core import executable, load_config


class ConfigTests(unittest.TestCase):
    def test_machine_overrides_leave_portable_defaults_unchanged(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "config.toml").write_text('publish = false\nffmpeg = "ffmpeg"\n')
            (root / "config.local.toml").write_text('publish = true\nfont = "fonts/cjk.otf"\n')
            config = load_config(root)
            self.assertTrue(config["publish"])
            self.assertIn("publish = false", (root / "config.toml").read_text())
            self.assertEqual(executable(config, config["ffmpeg"]), "ffmpeg")
            self.assertEqual(executable(config, ".tools/bin/ffmpeg"), str(root / ".tools/bin/ffmpeg"))
