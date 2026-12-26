"""Exercise the hosted app locally through its public Gradio API."""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from gradio_client import Client, handle_file

ROOT = Path(__file__).resolve().parents[1]
CLIP = ROOT / "tests/fixtures/sunny.mp4"
PORT = 17862


def smoke():
    with tempfile.TemporaryDirectory() as work:
        cache = Path(work) / "gradio"
        exports = cache / "echoscribe-exports"
        exports.mkdir(parents=True)
        stale = exports / "tmp-old.txt"
        stale.write_text("expired")
        os.utime(stale, (1, 1))
        env = dict(
            os.environ,
            GRADIO_TEMP_DIR=str(cache),
            WHISPER_MODEL="tiny",
            GRADIO_SERVER_NAME="127.0.0.1",
            GRADIO_SERVER_PORT=str(PORT),
            GRADIO_ANALYTICS_ENABLED="False",
            OMP_NUM_THREADS="2",
        )
        url = f"http://127.0.0.1:{PORT}"
        server = subprocess.Popen(
            [sys.executable, str(ROOT / "deploy/huggingface/app.py")], env=env
        )
        try:
            for _ in range(180):
                if server.poll() is not None:
                    raise RuntimeError("Space exited during startup")
                try:
                    with urlopen(url + "/config", timeout=2):
                        break
                except OSError:
                    time.sleep(1)
            else:
                raise TimeoutError("Space did not start")
            assert not stale.exists(), (
                "Restart should expire old exports before any new download"
            )
            client = Client(url, download_files=work)
            rejected = client.predict(
                handle_file(str(CLIP)), "tiny", "yue", api_name="/process_video"
            )
            assert (
                "Unsupported transcription language for the tiny model" in rejected[2]
            )
            assert rejected[3:] == (None, None, None, None)
            text, srt, status, txt_file, srt_file, json_file, vtt_file = client.predict(
                handle_file(str(CLIP)), "tiny", "Auto-detect", api_name="/process_video"
            )
            assert Path(vtt_file).name == "sunny.vtt"
            assert Path(vtt_file).read_text().startswith("WEBVTT\n\n00:00:")
            data = json.loads(Path(json_file).read_text())
            assert "water" in text.lower() and "12s" in status
            assert Path(txt_file).read_text() == data["text"] == text
            assert "-->" in srt and Path(srt_file).read_text() == data["srt"] == srt
            assert (
                data["language"] == "en"
                and data["duration"] == 12
                and data["model_used"] == "tiny"
            )
            assert all(
                set(segment) == {"start", "end", "text"} for segment in data["segments"]
            )
            assert 0 < data["segments"][-1]["end"] <= 12
            print("Space transcription, downloads and restart cleanup passed.")
        finally:
            server.terminate()
            server.wait(timeout=30)


def check_idle_expiry():
    # Advance the clock across two scheduled sweeps with no download calls.
    from unittest.mock import patch

    sys.path.insert(0, str(ROOT / "deploy/huggingface"))
    os.environ["WHISPER_MODEL"] = "tiny"
    import app

    with tempfile.TemporaryDirectory() as work:
        directory = Path(work)
        assert "01:00:00.000 --> 01:00:01.000\n&lt;A&gt; &amp; B" in app.generate_vtt(
            [{"start": 3599.9999, "end": 3601, "text": "<A> & B"}]
        )
        with patch.object(app, "DOWNLOAD_DIR", directory):
            data = {"text": "Hi", "srt": "", "segments": []}
            a, b = (app.export_files("café.mp4", data) for _ in range(2))
            assert a != b and Path(a[0]).name == "café.txt"
            for file in a + b:
                os.utime(file, (100, 100))
        with patch.object(
            app._model, "transcribe", return_value={"text": " ", "segments": []}
        ):
            empty, status = app.transcribe_video(str(CLIP), "tiny", "Auto-detect")
            assert empty is None and "No speech" in status
        recent = directory / "tmp-export.json"
        recent.write_text("{}")
        os.utime(recent, (100, 100))
        with (
            patch.object(app, "DOWNLOAD_DIR", directory),
            patch.object(app.tempfile, "gettempdir", return_value=work),
            patch.object(
                app.time, "time", side_effect=[100, 100 + app.CACHE_MAX_AGE_SECONDS]
            ),
            patch.object(app.time, "sleep", side_effect=[None, StopIteration]),
        ):
            try:
                app.sweep_downloads()
            except StopIteration:
                pass
        assert not recent.exists() and not any(Path(f).exists() for f in a + b)


if __name__ == "__main__":
    smoke()
    check_idle_expiry()
