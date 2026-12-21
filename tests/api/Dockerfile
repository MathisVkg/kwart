# The API image, plus the tests and what only they need.
FROM kwart-api
USER root
RUN pip install --no-cache-dir httpx==0.28.1
COPY . /app/tests/api
