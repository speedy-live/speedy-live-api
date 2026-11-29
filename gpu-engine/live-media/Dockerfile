FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/speedy-live
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt     && useradd --system --uid 10001 signaling
COPY app.py .
USER signaling
EXPOSE 8788
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8788"]
