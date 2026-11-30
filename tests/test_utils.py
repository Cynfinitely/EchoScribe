import unittest

from backend.utils import MAX_FILE_SIZE, generate_srt, validate_video_file


class MediaTests(unittest.TestCase):
    def test_file_validation(self):
        self.assertTrue(validate_video_file("sample.MP4", MAX_FILE_SIZE)[0])
        self.assertFalse(validate_video_file("sample.txt", 100)[0])
        self.assertFalse(validate_video_file("sample.mp4", MAX_FILE_SIZE + 1)[0])

    def test_subtitle_timing(self):
        subtitle = generate_srt([{"start": 1.25, "end": 62.5, "text": " Hello "}])
        self.assertEqual(subtitle, "1\n00:00:01,250 --> 00:01:02,500\nHello\n")
