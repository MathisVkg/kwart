#!/bin/sh
# Starts a second, empty copy of the stack on port 3100, tests it in a browser, and removes it with its data.
# Uses the images kwart-api and kwart-web as they are: build them first. Needs: npm ci --prefix tests/e2e
# KWART_PORT=3101 PARTS=entries runs one part (pages, documents or entries) beside another one.
set -e
cd "$(dirname "$0")/../.."
export MSYS_NO_PATHCONV=1 KWART_PORT=${KWART_PORT:-3100} KWART_BIND=127.0.0.1
export KWART_URL=${KWART_URL:-http://localhost:$KWART_PORT} COMPOSE_PROJECT_NAME=kwart-e2e-$$   # its own name, so it always starts empty
trap 'docker compose --progress quiet down -v' EXIT
docker compose --progress quiet up -d --wait --no-build
{
  cat tests/api/samples.py
  cat <<'PYTHON'
import base64, json
files = dict(pdf=sample_2(), again=sample_2(), eu=sample_3(), xml=sample_6(), photo=sample_7(), credit=sample_5(), dollars=dollars(), blank=blank_photo(),
  one=close_pair()[0], other=close_pair()[1], copy=close_pair()[0] + b"\n%", premium=premium(), bare=bare_receipt())
print(json.dumps(dict(name=OWN_NAME, vat=OWN_VAT, files={k: base64.b64encode(v).decode() for k, v in files.items()})))
PYTHON
} | docker run --rm -i --network none kwart-api python - | node tests/e2e/e2e.mjs
