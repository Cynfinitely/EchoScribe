import logging
import math
import wave
from collections.abc import Callable
from pathlib import Path
from threading import Lock

import ffmpeg
import torch
import whisper

from utils import temporary_file

logger = logging.getLogger(__name__)


class AudioExtractionError(Exception):
    """The upload could not be decoded into audio; the message is safe to show users."""


class JobCancelled(Exception):
    """The client disconnected before the next stage began."""


_model = None
_model_name = None
_model_lock = Lock()


def loaded_model_name() -> str | None:
    return _model_name


def get_model(model_name: str = "base") -> whisper.Whisper:
    global _model, _model_name
    with _model_lock:
        if _model_name != model_name:
            logger.info("Loading Whisper model: %s", model_name)
            _model = whisper.load_model(model_name)
            _model_name = model_name
        return _model


def extract_audio(video_path: Path, audio_path: Path) -> None:
    """
    Extract audio from video file using FFmpeg.

    Args:
        video_path: Path to the input video file
        audio_path: Path to save the extracted audio

    Raises:
        Exception: If audio extraction fails
    """
    try:
        logger.info("Extracting audio")

        # Extract audio using ffmpeg-python
        stream = ffmpeg.input(str(video_path))
        stream = ffmpeg.output(
            stream, str(audio_path), acodec="pcm_s16le", ac=1, ar="16k"
        )
        ffmpeg.run(
            stream, overwrite_output=True, capture_stdout=True, capture_stderr=True
        )

        logger.debug("Audio extracted to %s", audio_path)
    except ffmpeg.Error as e:
        error_message = e.stderr.decode(errors="replace") if e.stderr else str(e)
        logger.debug("FFmpeg diagnostic: %s", error_message)
        raise AudioExtractionError(
            "Could not extract audio from this file. Check that it is a valid video or audio file."
        ) from e


def media_duration(video_path, audio_path) -> float:
    """Read the container duration, falling back to the decoded audio length."""
    try:
        duration = float(ffmpeg.probe(str(video_path))["format"]["duration"])
        if math.isfinite(duration) and duration >= 0:
            return duration
    except (ffmpeg.Error, KeyError, TypeError, ValueError):
        pass
    with wave.open(str(audio_path), "rb") as audio:
        return audio.getnframes() / audio.getframerate()


def transcribe_video(
    video_path: Path,
    model_name: str = "base",
    language: str | None = None,
    check_connected: Callable[[], None] = lambda: None,
) -> dict:
    with temporary_file(suffix=".wav") as audio_path:
        check_connected()
        extract_audio(video_path, audio_path)
        check_connected()
        model = get_model(model_name)
        check_connected()
        options = {"fp16": torch.cuda.is_available(), "verbose": False}
        if language:
            options["language"] = language
        logger.info("Transcribing with model %s", model_name)
        result = model.transcribe(str(audio_path), **options)
        check_connected()
        return {
            "text": result["text"].strip(),
            "segments": [
                {key: segment[key] for key in ("start", "end", "text")}
                for segment in result.get("segments", [])
            ],
            "language": result.get("language", "unknown"),
            "duration": media_duration(video_path, audio_path),
        }
