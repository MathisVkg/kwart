#!/bin/sh
# Tests the image "kwart-api" (all test files, or the ones named) against an empty PostgreSQL that lives in memory. Uses nothing of the real app.
set -e
cd "$(dirname "$0")"
export MSYS_NO_PATHCONV=1
tests=${*:-test_foundation.py test_sign_in.py test_direction.py test_documents.py test_entries.py test_overview.py test_vat.py test_backups.py}
name=kwart-test-$$   # its own names, so two runs don't meet
docker build -q -t kwart-api-test . > /dev/null
trap 'docker rm -f $name-db > /dev/null 2>&1; docker network rm $name > /dev/null 2>&1' EXIT
docker network create $name > /dev/null
docker run -d --name $name-db --network $name --tmpfs /var/lib/postgresql -e POSTGRES_USER=kwart -e POSTGRES_DB=kwart \
  -e POSTGRES_PASSWORD=test postgres:18-alpine -c fsync=off > /dev/null
docker run --rm --network $name -e TESTS="$tests" -e KWART_DB_HOST=$name-db -e KWART_SECRETS=/tmp/secrets \
  --tmpfs /files:mode=0700 --tmpfs /small:size=300k kwart-api-test sh -c '
  python api/tools/keys.py generate /tmp/secrets > /dev/null && chmod 644 /tmp/secrets/db_password && echo test > /tmp/secrets/db_password &&
  python -c "
import time
from kwart.db import engine
for left in range(60, -1, -1):
    try: engine().connect().close(); break
    except Exception:
        if not left: raise
        time.sleep(0.5)" &&
  cd tests/api && for file in $TESTS; do set -- "$@" "$file"; done && python -m unittest "$@"'
