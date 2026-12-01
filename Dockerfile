FROM python:3.13-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg nodejs ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir yt-dlp

WORKDIR /app
COPY server/ /app/server/
COPY webapp/ /app/webapp/

EXPOSE 8765
CMD ["python", "-u", "/app/server/server.py"]
