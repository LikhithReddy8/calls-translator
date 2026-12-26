# Calls Translator: production image (aiohttp server, no build step)
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8000 \
    CACHE_DIR=/data/caches \
    USAGE_PATH=/data/usage.jsonl

WORKDIR /srv/app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY calls_translator ./calls_translator
COPY web ./web
COPY demo_assets ./demo_assets
COPY usage.py .
# The model router reads its measured routing table from evals/; without it, it silently uses defaults.
COPY evals/routing_table.json ./evals/routing_table.json

RUN useradd --create-home --uid 10001 app \
    && mkdir -p /data/caches \
    && chown -R app:app /data
USER app
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/status',timeout=4)" || exit 1

# SARVAM_API_KEY must be supplied at runtime (-e / --env-file); never baked into the image.
CMD ["python", "-m", "calls_translator.server"]
