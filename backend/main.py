import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from whisper.tokenizer import LANGUAGES, TO_LANGUAGE_CODE

from models import ALLOWED_MODELS, DEFAULT_MODEL, MODEL_DETAILS
from transcriber import (
    AudioExtractionError,
    JobCancelled,
    get_model,
    loaded_model_name,
    transcribe_video,
)
from upload_limit import UploadLimit
from utils import (
    MAX_FILE_SIZE,
    generate_srt,
    temporary_file,
    validate_video_file,
)

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    capacity = int(os.getenv("MAX_CONCURRENT_JOBS", "1"))
    if capacity < 1:
        raise ValueError("MAX_CONCURRENT_JOBS must be positive")
    app.state.jobs = asyncio.Semaphore(capacity)
    if os.getenv("PRELOAD_MODEL", "false").lower() == "true":
        await asyncio.to_thread(get_model, DEFAULT_MODEL)
    yield


app = FastAPI(
    lifespan=lifespan,
    title="EchoScribe",
    description="Video transcription service using OpenAI Whisper",
    version="1.1.0",
)

DEFAULT_CORS = "http://localhost:8000,http://127.0.0.1:8000"
cors_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", DEFAULT_CORS).split(",")
    if origin.strip()
]
app.add_middleware(UploadLimit, limit=MAX_FILE_SIZE + 1024 * 1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
CHUNK_SIZE = 1024 * 1024


class SrtResponse(BaseModel):
    srt: str
    language: str
    duration: float
    model_used: str


class Segment(BaseModel):
    start: float
    end: float
    text: str


class TranscriptionResponse(SrtResponse):
    text: str
    segments: list[Segment]


def _validate_model(model: str) -> None:
    if model not in ALLOWED_MODELS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid model name. Choose from: {', '.join(ALLOWED_MODELS)}",
        )


def model_languages(model: str) -> dict[str, str]:
    # The "large" alias uses large-v3. Earlier tokenizers lack Cantonese.
    return {code: name for code, name in LANGUAGES.items() if code != "yue" or model == "large"}


async def _save_upload(file: UploadFile, destination: Path) -> int:
    total = 0
    with destination.open("wb") as buffer:
        while True:
            chunk = await file.read(CHUNK_SIZE)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_FILE_SIZE:
                raise HTTPException(
                    status_code=413,
                    detail=f"File size exceeds maximum limit of {MAX_FILE_SIZE / (1024 * 1024):.0f}MB",
                )
            buffer.write(chunk)
    return total


async def transcribe_upload(
    request: Request,
    file: UploadFile,
    model: str,
    language: str | None,
) -> dict:
    filename = file.filename or ""
    _validate_model(model)
    if language:
        language = language.strip().lower()
        language = TO_LANGUAGE_CODE.get(language, language)
        if language not in model_languages(model):
            raise HTTPException(
                status_code=400, detail=f"Unsupported transcription language for the {model} model."
            )

    is_valid, error_message = validate_video_file(filename)
    if not is_valid:
        logger.warning("Invalid file: %s", error_message)
        raise HTTPException(status_code=400, detail=error_message)

    file_ext = Path(filename).suffix
    with temporary_file(suffix=file_ext) as temp_video_path:
        logger.debug("Saving uploaded file to %s", temp_video_path)
        if await request.is_disconnected():
            raise JobCancelled
        size = await _save_upload(file, temp_video_path)
        if size == 0:
            raise HTTPException(status_code=400, detail="Uploaded file is empty")

        loop = asyncio.get_running_loop()

        def check_connected() -> None:
            disconnected = asyncio.run_coroutine_threadsafe(
                request.is_disconnected(), loop
            )
            if disconnected.result():
                raise JobCancelled

        async with request.app.state.jobs:
            if await request.is_disconnected():
                raise JobCancelled
            result = await asyncio.to_thread(
                transcribe_video, temp_video_path, model, language, check_connected
            )
        result["srt"] = generate_srt(result["segments"])
        result["model_used"] = model
        logger.info("Transcription successful: %s characters", len(result["text"]))
        return result


@app.get("/api")
async def api_info():
    return {
        "service": "EchoScribe",
        "status": "running",
        "version": app.version,
        "description": "Video transcription service using OpenAI Whisper",
    }


@app.get("/health")
async def health_check():
    name = loaded_model_name()
    return {
        "status": "healthy",
        "model_loaded": name is not None,
        "model_name": name,
    }


@app.get("/models")
async def list_models():
    return {
        "models": [
            {
                "name": name,
                "description": MODEL_DETAILS[name][0],
                "size": MODEL_DETAILS[name][1],
                "languages": model_languages(name),
            }
            for name in ALLOWED_MODELS
        ],
        "default": DEFAULT_MODEL,
    }


async def process_upload(
    request: Request,
    file: UploadFile = File(..., description="Video or audio file to transcribe"),
    model: str = Form(default=DEFAULT_MODEL, description="Whisper model to use"),
    language: str | None = Form(default=None, description="Language code (optional)"),
):
    """Transcribe a video file to text with timestamped segments."""
    logger.info(
        "Received transcription request: file=%s, model=%s", file.filename, model
    )
    try:
        return await transcribe_upload(request, file, model, language)
    except JobCancelled as e:
        raise HTTPException(status_code=499, detail="Client disconnected") from e
    except HTTPException:
        raise
    except AudioExtractionError as e:
        logger.exception("Could not decode media")
        raise HTTPException(status_code=422, detail=str(e)) from e
    except Exception as e:
        logger.exception("Transcription error")
        raise HTTPException(
            status_code=500, detail="Transcription failed. Please try again."
        ) from e
    finally:
        await file.close()


@app.post("/transcribe", response_model=TranscriptionResponse)
async def transcribe(result: dict = Depends(process_upload)):
    return result


@app.post("/transcribe/srt", response_model=SrtResponse)
async def transcribe_to_srt(result: dict = Depends(process_upload)):
    return result


if FRONTEND_DIR.exists():
    app.mount(
        "/",
        StaticFiles(directory=str(FRONTEND_DIR), html=True),
        name="frontend",
    )
else:
    logger.warning("Frontend directory not found at %s", FRONTEND_DIR)


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    host = os.getenv("HOST", "127.0.0.1")
    uvicorn.run(app, host=host, port=port)
