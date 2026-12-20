FROM python:3.13-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr \
      tesseract-ocr-fra tesseract-ocr-nld tesseract-ocr-eng tesseract-ocr-deu tesseract-ocr-osd \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY api/requirements.txt api/requirements.txt
RUN pip install --no-cache-dir -r api/requirements.txt
COPY api api
ENV PYTHONPATH=/app/api PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_THREAD_LIMIT=2
ENTRYPOINT ["python", "-m", "tools.extraction_test"]
