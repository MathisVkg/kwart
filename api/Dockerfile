# The API and the extraction test tool share one image.
FROM python:3.13-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr \
      tesseract-ocr-fra tesseract-ocr-nld tesseract-ocr-eng tesseract-ocr-deu tesseract-ocr-osd \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --no-create-home --uid 1000 kwart
WORKDIR /app
COPY api/requirements.txt api/constraints.txt api/
RUN pip install --no-cache-dir -r api/requirements.txt -c api/constraints.txt
COPY api api
# Files from a NAS share can arrive without read permission.
RUN chmod -R u=rwX,go=rX /app
ENV PYTHONPATH=/app/api PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_THREAD_LIMIT=2
USER kwart
EXPOSE 8000
CMD ["python", "-m", "kwart.start"]
