import unittest

from backend.utils import generate_srt, validate_video_file


class MediaTests(unittest.TestCase):
    def test_file_validation(self):
        self.assertTrue(validate_video_file("sample.MP4")[0])
        self.assertFalse(validate_video_file("sample.txt")[0])
        self.assertTrue(validate_video_file("sample.mp3")[0])

    def test_subtitle_timing(self):
        subtitle = generate_srt([{"start": 1.25, "end": 62.5, "text": " Hello "}])
        self.assertEqual(subtitle, "1\n00:00:01,250 --> 00:01:02,500\nHello\n")
