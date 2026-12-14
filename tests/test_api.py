import threading
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

import main
import transcriber
from upload_limit import UploadLimit
from utils import generate_srt


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("PRELOAD_MODEL", "false")
    with TestClient(main.app) as session:
        yield session


def upload(client, route="/transcribe", filename="clip.mp3", body=b"audio", **fields):
    return client.post(route, files={"file": (filename, body)}, data=fields)


def result(*args):
    return {
        "text": "Hi",
        "language": "en",
        "duration": 8,
        "internal": True,
        "segments": [{"start": 0, "end": 1, "text": "Hi"}],
    }


@pytest.mark.parametrize(
    ("filename", "body", "fields"),
    [
        ("bad.txt", b"test", {}),
        ("clip.wav", b"", {}),
        ("clip.mp4", b"x", {"model": "large"}),
        ("clip.ogg", b"x", {"language": "bogus"}),
    ],
)
def test_bad_input(client, filename, body, fields):
    assert upload(client, filename=filename, body=body, **fields).status_code == 400


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (transcriber.AudioExtractionError("Invalid media"), 422),
        (RuntimeError("private data"), 500),
        (transcriber.JobCancelled(), 499),
    ],
)
def test_processing_errors(client, monkeypatch, error, status):
    monkeypatch.setattr(main, "transcribe_video", Mock(side_effect=error))
    response = upload(client)
    assert response.status_code == status and "private data" not in response.text


def test_response_models(client, monkeypatch):
    monkeypatch.setattr(main, "transcribe_video", result)
    full = upload(client).json()
    assert full["text"] == "Hi" and "internal" not in full
    subtitles = upload(client, "/transcribe/srt").json()
    assert subtitles == {
        key: full[key] for key in ("language", "model_used", "duration", "srt")
    }


@pytest.mark.parametrize("with_length", [True, False])
def test_request_size_limit(client, with_length):
    with TestClient(UploadLimit(main.app, 512)) as limited:
        body = b"x" * 520
        response = limited.post(
            "/transcribe",
            content=body if with_length else iter([body]),
            headers={"content-type": "multipart/form-data; boundary=a"},
        )
        assert response.status_code == 413


def test_file_size_limit(client, monkeypatch):
    monkeypatch.setattr(main, "MAX_FILE_SIZE", 4)
    assert upload(client, body=b"12345").status_code == 413


@pytest.mark.parametrize(
    ("end", "timestamp"),
    [
        (59.9996, "00:01:00,000"),
        (3599.9999, "01:00:00,000"),
        (5.9996, "00:00:06,000"),
    ],
)
def test_rollover(end, timestamp):
    assert timestamp in generate_srt([{"start": 0, "end": end, "text": "Hi"}])


def test_queue(client, monkeypatch):
    active = threading.Lock()

    def work(*args):
        assert active.acquire(blocking=False)
        try:
            time.sleep(0.05)
            return result()
        finally:
            active.release()

    monkeypatch.setattr(main, "transcribe_video", work)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: upload(client).status_code, range(2))) == [
            200,
            200,
        ]


def test_disconnect_after_extraction(monkeypatch, tmp_path):
    load = Mock()
    monkeypatch.setattr(transcriber, "extract_audio", Mock())
    monkeypatch.setattr(transcriber, "get_model", load)
    check = Mock(side_effect=[None, transcriber.JobCancelled()])
    with pytest.raises(transcriber.JobCancelled):
        transcriber.transcribe_video(tmp_path / "clip.wav", check_connected=check)
    load.assert_not_called()


def test_preload_and_catalog(monkeypatch):
    monkeypatch.setenv("PRELOAD_MODEL", "true")
    load = Mock()
    monkeypatch.setattr(main, "get_model", load)
    monkeypatch.setattr(main, "loaded_model_name", lambda: main.DEFAULT_MODEL)
    with TestClient(main.app) as client:
        load.assert_called_once_with(main.DEFAULT_MODEL)
        assert client.get("/health").json()["model_name"] == main.DEFAULT_MODEL
        models = client.get("/models").json()
        assert [model["name"] for model in models["models"]] == main.ALLOWED_MODELS


@pytest.mark.parametrize("cuda", [False, True])
def test_precision_follows_device(monkeypatch, tmp_path, cuda):
    model = Mock()
    model.transcribe.return_value = {"text": "Hi", "language": "en", "segments": []}
    monkeypatch.setattr(transcriber, "get_model", lambda _: model)
    monkeypatch.setattr(transcriber, "extract_audio", Mock())
    monkeypatch.setattr(transcriber, "media_duration", lambda *_: 12)
    monkeypatch.setattr(transcriber.torch.cuda, "is_available", lambda: cuda)
    transcriber.transcribe_video(tmp_path / "clip.mp3")
    assert model.transcribe.call_args.kwargs["fp16"] is cuda


def test_parallel_model_loading(monkeypatch):
    monkeypatch.setattr(transcriber, "_model_name", None)
    monkeypatch.setattr(transcriber, "_model", None)
    load = Mock(return_value=object())
    monkeypatch.setattr(transcriber.whisper, "load_model", load)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(transcriber.get_model, ["tiny", "tiny"])
    assert first is second
    load.assert_called_once_with("tiny")


def test_model_language_validation(client, monkeypatch):
    worker = Mock(side_effect=result)
    monkeypatch.setattr(main, "transcribe_video", worker)
    response = upload(client, model="tiny", language="yue")
    assert response.status_code == 400 and "tiny" in response.json()["detail"]
    worker.assert_not_called()
    for language in ("fi", "en"):
        assert upload(client, model="tiny", language=language).status_code == 200
        assert worker.call_args.args[2] == language
    assert "yue" in main.model_languages("large")
