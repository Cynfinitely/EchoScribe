import os

MODEL_DETAILS = {
    "tiny": ("Fastest, least accurate", "39M"),
    "base": ("Balanced speed and accuracy", "74M"),
    "small": ("Better accuracy", "244M"),
    "medium": ("High accuracy", "769M"),
    "large": ("Best accuracy, slowest", "1550M"),
}
ALLOWED_MODELS = list(
    dict.fromkeys(
        name.strip()
        for name in os.getenv("ALLOWED_MODELS", "tiny,base,small").split(",")
        if name.strip()
    )
)
if not ALLOWED_MODELS or set(ALLOWED_MODELS).difference(MODEL_DETAILS):
    raise ValueError("ALLOWED_MODELS must contain supported Whisper model names")
DEFAULT_MODEL = os.getenv(
    "WHISPER_MODEL", "base" if "base" in ALLOWED_MODELS else ALLOWED_MODELS[0]
)
if DEFAULT_MODEL not in ALLOWED_MODELS:
    raise ValueError("WHISPER_MODEL must be included in ALLOWED_MODELS")
