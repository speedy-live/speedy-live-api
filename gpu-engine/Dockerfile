FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv/speedy-engine

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --system engine \
    && useradd --system --gid engine --home-dir /srv/speedy-engine --no-create-home engine \
    && mkdir -p /srv/speedy-engine/models \
    && chown -R engine:engine /srv/speedy-engine

COPY --chown=engine:engine app ./app

USER engine:engine

EXPOSE 8090

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8090/health', timeout=3)" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8090", "--workers", "1"]
