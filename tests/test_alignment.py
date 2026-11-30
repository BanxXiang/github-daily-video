import unittest

from github_daily.align_worker import sentence_manifest
from github_daily.core import WorkflowError


class AlignmentTests(unittest.TestCase):
    def test_sentence_boundaries_share_one_unmodified_audio_source(self):
        speech = {"file": "one-voice.wav", "duration": 4.0, "sample_rate": 24000, "segments": [{"section": 0, "text": "你好。"}, {"section": 1, "text": "再见。"}]}
        words = [{"start_time": 0.1, "end_time": 0.8}, {"start_time": 0.8, "end_time": 1.5}, {"start_time": 2.0, "end_time": 2.6}, {"start_time": 2.6, "end_time": 3.5}]
        value = sentence_manifest(speech, words, [2, 2])
        self.assertEqual({item["file"] for item in value}, {"one-voice.wav"})
        self.assertEqual(value[0]["start"], 0)
        self.assertEqual(value[0]["end"], value[1]["start"])
        self.assertEqual(value[-1]["end"], 4.0)
        self.assertEqual(value[1]["speech_start"], 2.0)

    def test_missing_alignment_does_not_fabricate_subtitle_timestamps(self):
        with self.assertRaises(WorkflowError):
            sentence_manifest({"duration": 3}, [], [2])


if __name__ == "__main__":
    unittest.main()
