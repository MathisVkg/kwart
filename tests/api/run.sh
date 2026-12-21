#!/bin/sh
# Tests the image "kwart-api" against an empty PostgreSQL that lives in memory. Uses nothing of the real app.
set -e
cd "$(dirname "$0")"
export MSYS_NO_PATHCONV=1
docker build -q -t kwart-api-test . > /dev/null
trap 'docker rm -f kwart-test-db > /dev/null 2>&1; docker network rm kwart-test > /dev/null 2>&1' EXIT
docker network create kwart-test > /dev/null
docker run -d --name kwart-test-db --network kwart-test --tmpfs /var/lib/postgresql -e POSTGRES_USER=kwart -e POSTGRES_DB=kwart \
  -e POSTGRES_PASSWORD=test postgres:18-alpine -c fsync=off > /dev/null
docker run --rm --network kwart-test -e KWART_DB_HOST=kwart-test-db -e KWART_SECRETS=/tmp/secrets \
  --tmpfs /files:mode=0700 kwart-api-test sh -c '
  python api/tools/keys.py generate /tmp/secrets > /dev/null && chmod 644 /tmp/secrets/db_password && echo test > /tmp/secrets/db_password &&
  python -c "
import time
from kwart.db import engine
for left in range(60, -1, -1):
    try: engine().connect().close(); break
    except Exception:
        if not left: raise
        time.sleep(0.5)" &&
  python -m unittest tests/api/test_foundation.py tests/api/test_sign_in.py tests/api/test_documents.py'
