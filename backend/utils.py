import logging
import os
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

logger = logging.getLogger(__name__)

# Supported video formats
SUPPORTED_FORMATS = {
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
}

# Maximum file size (500MB)
MAX_FILE_SIZE = 500 * 1024 * 1024  # 500MB in bytes


def validate_video_file(filename: str) -> tuple[bool, str]:
    """
    Validate video file format and size.

    Args:
        filename: Name of the uploaded file
    Returns:
        Tuple of (is_valid, error_message)
    """
    if not filename:
        return False, "A video or audio file is required"

    # Check file extension
    file_ext = Path(filename).suffix.lower()
    if file_ext not in SUPPORTED_FORMATS:
        return (
            False,
            f"Unsupported file format. Supported formats: {', '.join(sorted(SUPPORTED_FORMATS))}",
        )

    return True, ""


@contextmanager
def temporary_file(suffix: str = "") -> Generator[Path, None, None]:
    """
    Context manager for creating and automatically cleaning up temporary files.

    Args:
        suffix: File extension (e.g., '.mp4', '.wav')

    Yields:
        Path object of the temporary file
    """
    temp_file = None
    try:
        # Create temporary file
        fd, temp_path = tempfile.mkstemp(suffix=suffix)
        os.close(fd)  # Close the file descriptor
        temp_file = Path(temp_path)
        logger.debug("Created temporary file: %s", temp_file)
        yield temp_file
    finally:
        # Cleanup
        if temp_file and temp_file.exists():
            try:
                temp_file.unlink()
                logger.debug("Deleted temporary file: %s", temp_file)
            except OSError as e:
                logger.error("Failed to delete temporary file %s: %s", temp_file, e)


def format_timestamp(seconds: float) -> str:
    """
    Format seconds into HH:MM:SS.mmm format for subtitles.

    Args:
        seconds: Time in seconds

    Returns:
        Formatted timestamp string
    """
    hours, remainder = divmod(round(seconds * 1000), 3600000)
    minutes, remainder = divmod(remainder, 60000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"


def generate_srt(segments: list[dict]) -> str:
    """
    Generate SRT subtitle format from Whisper segments.

    Args:
        segments: List of segment dictionaries with 'start', 'end', and 'text'

    Returns:
        SRT formatted string
    """
    srt_content = []
    for i, segment in enumerate(segments, 1):
        start_time = format_timestamp(segment["start"])
        end_time = format_timestamp(segment["end"])
        text = segment["text"].strip()

        srt_content.append(f"{i}")
        srt_content.append(
            f"{start_time.replace('.', ',')} --> {end_time.replace('.', ',')}"
        )
        srt_content.append(text)
        srt_content.append("")  # Empty line between subtitles

    return "\n".join(srt_content)
