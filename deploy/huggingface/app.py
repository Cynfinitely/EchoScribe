"""
EchoScribe - Video Transcription with Whisper
Hugging Face Spaces Deployment (Gradio UI)

Standalone: it does not import backend/. Deploy guide: DEPLOY_FREE.md.
"""

import html
import json
import logging
import math
import os
import re
import stat
import tempfile
import time
import wave
from pathlib import Path
from threading import Thread

import ffmpeg
import gradio as gr
import torch
import whisper

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("echoscribe")

MODELS = [
    name.strip()
    for name in os.getenv("ALLOWED_MODELS", "tiny,base,small").split(",")
    if name.strip()
]
if not MODELS or set(MODELS).difference({"tiny", "base", "small", "medium", "large"}):
    raise ValueError("ALLOWED_MODELS must contain supported Whisper model names")


def language_choices(model: str):
    return [("Auto-detect", "Auto-detect")] + sorted(
        (name.title(), code)
        for code, name in whisper.tokenizer.LANGUAGES.items()
        if code != "yue" or model == "large"
    )


MEDIA_TYPES = [
    ".mp4",
    ".avi",
    ".mov",
    ".mkv",
    ".flv",
    ".wmv",
    ".webm",
    ".m4v",
    ".mpg",
    ".mpeg",
    ".mp3",
    ".wav",
    ".m4a",
    ".ogg",
]

# Gradio keeps uploads and the transcript downloads in its cache. Every 15 minutes,
# delete cached files older than an hour so nothing outlives a session.
CACHE_SWEEP_SECONDS = 15 * 60
CACHE_MAX_AGE_SECONDS = 60 * 60
DOWNLOAD_DIR = Path(gr.utils.get_upload_folder()) / "echoscribe-exports"
DOWNLOAD_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)


def expire_downloads(directory: Path, now: float) -> None:
    for path in directory.glob("tmp*"):
        try:
            if path.is_symlink():
                continue
            if path.is_dir():
                for file in path.iterdir():
                    if (
                        file.suffix in {".txt", ".srt", ".json", ".vtt"}
                        and file.lstat().st_mtime <= now - CACHE_MAX_AGE_SECONDS
                    ):
                        file.unlink(missing_ok=True)
                if (
                    not any(path.iterdir())
                    and path.stat().st_mtime <= now - CACHE_MAX_AGE_SECONDS
                ):
                    path.rmdir()
            elif (
                path.suffix in {".txt", ".srt", ".json", ".vtt"}
                and path.stat().st_mtime <= now - CACHE_MAX_AGE_SECONDS
            ):
                path.unlink(missing_ok=True)
        except FileNotFoundError:
            continue


def sweep_downloads() -> None:
    # The fixed directory also covers exports left by an earlier process.
    while True:
        try:
            now = time.time()
            expire_downloads(DOWNLOAD_DIR, now)
            # Migrate staging files created by the previous Linux Space release.
            if hasattr(os, "getuid"):
                for legacy in Path(tempfile.gettempdir()).glob(
                    "echoscribe-downloads-*"
                ):
                    info = legacy.lstat()
                    if (
                        stat.S_ISDIR(info.st_mode)
                        and info.st_uid == os.getuid()
                        and stat.S_IMODE(info.st_mode) == 0o700
                    ):
                        expire_downloads(legacy, now)
        except OSError:
            logger.exception("Could not expire transcript exports")
        time.sleep(CACHE_SWEEP_SECONDS)


# Load model (cached after first load)
DEFAULT_MODEL = os.getenv("WHISPER_MODEL", "base" if "base" in MODELS else MODELS[0])
if DEFAULT_MODEL not in MODELS:
    raise ValueError("WHISPER_MODEL must be included in ALLOWED_MODELS")
_model_name = DEFAULT_MODEL
logger.info("Loading Whisper model: %s", _model_name)
_model = whisper.load_model(_model_name)


def get_model(name: str) -> whisper.Whisper:
    """Return the requested Whisper model, loading it if it isn't the cached one."""
    global _model, _model_name
    if name != _model_name:
        logger.info("Switching to model: %s", name)
        _model = whisper.load_model(name)
        _model_name = name
    return _model


def format_timestamp(seconds: float) -> str:
    """Format seconds to HH:MM:SS,mmm for SRT format."""
    hours, remainder = divmod(round(seconds * 1000), 3600000)
    minutes, remainder = divmod(remainder, 60000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def generate_srt(segments: list) -> str:
    """Generate SRT subtitle format from segments."""
    srt_lines = []
    for i, seg in enumerate(segments, 1):
        start = format_timestamp(seg["start"])
        end = format_timestamp(seg["end"])
        text = seg["text"].strip()
        srt_lines.append(f"{i}\n{start} --> {end}\n{text}\n")
    return "\n".join(srt_lines)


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


def transcribe_video(video_path: str | None, model_choice: str, language: str):
    """
    Transcribe a video file using Whisper.

    Returns:
        Transcript data and a user-facing status message
    """
    if video_path is None:
        return None, "Please upload a video or audio file."
    if model_choice not in MODELS:
        return None, "Please choose a valid model."

    if (
        language
        and language != "Auto-detect"
        and language not in {code for _, code in language_choices(model_choice)}
    ):
        return None, f"Unsupported transcription language for the {model_choice} model."

    with tempfile.TemporaryDirectory() as work_dir:
        audio_path = str(Path(work_dir) / "audio.wav")
        try:
            stream = ffmpeg.input(video_path)
            stream = ffmpeg.output(
                stream, audio_path, acodec="pcm_s16le", ac=1, ar="16k"
            )
            ffmpeg.run(
                stream, overwrite_output=True, capture_stdout=True, capture_stderr=True
            )
        except ffmpeg.Error as e:
            logger.error("FFmpeg error: %s", e.stderr.decode() if e.stderr else e)
            return (
                None,
                "❌ Could not extract audio from this file. Check that it is a valid video or audio file.",
            )

        try:
            duration = media_duration(video_path, audio_path)
            transcribe_options = {"fp16": torch.cuda.is_available(), "verbose": False}
            if language and language != "Auto-detect":
                transcribe_options["language"] = language
            result = get_model(model_choice).transcribe(
                audio_path, **transcribe_options
            )
        except Exception:
            logger.exception("Transcription failed")
            return None, "❌ Transcription failed. Please try again."

    text = result["text"].strip()
    segments = result.get("segments", [])
    if not text and not any(seg["text"].strip() for seg in segments):
        return (
            None,
            "No speech detected. Try a different language or upload another recording.",
        )
    detected_lang = result.get("language", "unknown")
    hours, remainder = divmod(int(duration), 3600)
    minutes, seconds = divmod(remainder, 60)
    time_text = (f"{hours}h " if hours else "") + f"{minutes}m {seconds}s"
    status = (
        f"✅ Transcription complete! Language: {detected_lang.upper()}, "
        f"Duration: {time_text}"
    )
    return {
        "text": text,
        "segments": [
            {key: item[key] for key in ("start", "end", "text")} for item in segments
        ],
        "srt": generate_srt(segments),
        "duration": duration,
        "language": detected_lang,
        "model_used": model_choice,
    }, status


def generate_vtt(segments):
    cues = ["WEBVTT"]
    for segment in segments:
        start, end = (
            format_timestamp(segment[key]).replace(",", ".") for key in ("start", "end")
        )
        text = html.escape(segment["text"].strip(), quote=False)
        if text:
            cues.append(
                f"{start} --> {end}\n"
                + "\n".join(line for line in text.splitlines() if line.strip())
            )
    return "\n\n".join(cues) + "\n"


def export_files(video, data):
    directory = Path(tempfile.mkdtemp(dir=DOWNLOAD_DIR))
    stem = re.sub(r"[^\w .-]", "_", Path(video).stem).strip(". ")[:55] or "transcript"
    files = []
    for extension, content in (
        ("txt", data["text"]),
        ("srt", data["srt"]),
        ("json", json.dumps(data, ensure_ascii=False)),
        ("vtt", generate_vtt(data["segments"])),
    ):
        path = directory / f"{stem}.{extension}"
        path.write_text(content, encoding="utf-8")
        files.append(str(path))
    return files


# Gradio Interface
with gr.Blocks(
    title="EchoScribe - Video Transcription",
    delete_cache=(CACHE_SWEEP_SECONDS, CACHE_MAX_AGE_SECONDS),
) as demo:
    gr.Markdown(
        """
        # 🎬 EchoScribe
        ### Transcribe video and audio

        Upload video or audio and get accurate transcriptions powered by OpenAI Whisper.
        Extracted audio is removed when processing ends. Cached uploads and downloads
        are eligible for cleanup after an hour.
        """
    )

    with gr.Row(), gr.Column(scale=1):
        video_input = gr.File(
            label="Upload video or audio", file_types=MEDIA_TYPES, type="filepath"
        )

        with gr.Row():
            model_dropdown = gr.Dropdown(
                choices=MODELS,
                value=DEFAULT_MODEL,
                label="Model Quality",
                info="Larger models use more memory and take longer.",
            )
            language_dropdown = gr.Dropdown(
                choices=language_choices(DEFAULT_MODEL),
                # Direct API calls can select a different model in the same request.
                # Validate the pair in transcribe_video, independent of UI state.
                allow_custom_value=True,
                value="Auto-detect",
                label="Language",
                info="Leave as Auto-detect for best results",
            )

        def update_languages(model, current):
            choices = language_choices(model)
            value = (
                current if current in {code for _, code in choices} else "Auto-detect"
            )
            return gr.Dropdown(choices=choices, value=value, allow_custom_value=True)

        model_dropdown.change(
            update_languages, [model_dropdown, language_dropdown], language_dropdown
        )
        transcribe_btn = gr.Button("🎯 Transcribe", variant="primary", size="lg")

    status_output = gr.Markdown(label="Status")

    with gr.Tabs():
        with gr.TabItem("📝 Transcription"):
            text_output = gr.Textbox(
                label="Transcription Text (select all and copy)",
                lines=12,
                placeholder="Transcription will appear here...",
            )
            txt_download = gr.File(label="Download TXT")

        with gr.TabItem("🎬 Subtitles (SRT)"):
            srt_output = gr.Textbox(
                label="SRT Subtitles (select all and copy)",
                lines=12,
                placeholder="SRT subtitles will appear here...",
            )
            srt_download = gr.File(label="Download SRT")

        with gr.TabItem("WebVTT"):
            vtt_download = gr.File(label="Download WebVTT")

        with gr.TabItem("JSON"):
            json_download = gr.File(label="Download JSON")

    gr.Markdown(
        """
        ---
        **Tips:**
        - 🚀 Use **base** model for fast, accurate results
        - 🎯 Use **small** for better accuracy
        - 🌍 Supports 99+ languages with auto-detection
        - 🔒 Privacy-focused: files are deleted after an hour, during periodic cleanup

        *Powered by [OpenAI Whisper](https://github.com/openai/whisper)*
        """
    )

    def process_video(video, model_choice, language):
        data, status = transcribe_video(video, model_choice, language)
        if data is None:
            return "", "", status, None, None, None, None
        return data["text"], data["srt"], status, *export_files(video, data)

    outputs = [
        text_output,
        srt_output,
        status_output,
        txt_download,
        srt_download,
        json_download,
        vtt_download,
    ]
    job = transcribe_btn.click(
        fn=process_video,
        inputs=[video_input, model_dropdown, language_dropdown],
        outputs=outputs,
    )
    video_input.change(
        lambda: ("", "", "", None, None, None, None),
        outputs=outputs,
        cancels=[job],
        queue=False,
        api_visibility="private",
        trigger_mode="always_last",
    )


if __name__ == "__main__":
    Thread(target=sweep_downloads, daemon=True, name="expire-transcripts").start()
    demo.launch()
