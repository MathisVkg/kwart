# The API, the backup service and the extraction test tool share one image.
FROM python:3.13-slim
# Backups need the tools of the same PostgreSQL version as the database, which Debian doesn't have yet.
ADD --chmod=644 --checksum=sha256:0144068502a1eddd2a0280ede10ef607d1ec592ce819940991203941564e8e76 \
    https://www.postgresql.org/media/keys/ACCC4CF8.asc /usr/share/keyrings/postgresql.asc
RUN . /etc/os-release \
 && echo "deb [signed-by=/usr/share/keyrings/postgresql.asc] https://apt.postgresql.org/pub/repos/apt $VERSION_CODENAME-pgdg main" \
      > /etc/apt/sources.list.d/postgresql.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends postgresql-client-18 tesseract-ocr \
      tesseract-ocr-fra tesseract-ocr-nld tesseract-ocr-eng tesseract-ocr-deu tesseract-ocr-osd \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --no-create-home --uid 1000 kwart \
 && install -d -o kwart -g kwart -m 700 /backups /nas
WORKDIR /app
COPY api/requirements.txt api/constraints.txt api/
RUN pip install --no-cache-dir -r api/requirements.txt -c api/constraints.txt
COPY api api
# Files from a network share can arrive without read permission.
RUN chmod -R u=rwX,go=rX /app \
 && printf '#!/bin/sh\nexec python -m tools.restore "$@"\n' > /usr/local/bin/restore && chmod 755 /usr/local/bin/restore
ENV PYTHONPATH=/app/api PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_THREAD_LIMIT=2
USER kwart
EXPOSE 8000
CMD ["python", "-m", "kwart.start"]
