FROM python:3.12-slim

WORKDIR /app

# ffmpeg is needed to convert ElevenLabs MP3 replies into OGG/Opus
# voice notes. Without it, replies are sent as regular MP3 audio.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY data ./data

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
