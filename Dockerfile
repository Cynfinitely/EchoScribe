FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt backend/constraints.txt /app/backend/
RUN pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu -c /app/backend/constraints.txt torch==2.15.0+cpu && \
    pip install --no-cache-dir -r /app/backend/requirements.txt

COPY backend/ /app/backend/
COPY frontend/ /app/frontend/

ENV PYTHONUNBUFFERED=1
ENV WHISPER_MODEL=base
ENV HOST=0.0.0.0
ENV PORT=8000
ENV PYTHONPATH=/app/backend

WORKDIR /app/backend

RUN useradd --create-home --uid 10001 echoscribe && mkdir -p /home/echoscribe/.cache/whisper && chown -R echoscribe:echoscribe /home/echoscribe/.cache
USER echoscribe
EXPOSE 8000

CMD ["python", "main.py"]
