#!/bin/sh
# Starts a second, empty copy of the stack on port 3100, tests it in a browser, and removes it with its data.
# Uses the images kwart-api and kwart-web as they are: build them first. Needs: npm ci --prefix tests/e2e
# KWART_PORT=3101 PARTS=entries runs one part (pages, documents, entries, settings, overview, reminders, vat or direction) beside another one.
# HTTPS=1 puts a real reverse proxy with a test certificate in front, on the port after it. PARTS=https is enough then.
set -e
cd "$(dirname "$0")/../.."
export MSYS_NO_PATHCONV=1 KWART_PORT=${KWART_PORT:-3100} KWART_BIND=127.0.0.1
export COMPOSE_FILE=compose.yaml,tests/e2e/clock.yaml COMPOSE_PATH_SEPARATOR=,
export COMPOSE_PROJECT_NAME=kwart-e2e-$$   # its own name, so it always starts empty
proxy=$COMPOSE_PROJECT_NAME-proxy
trap 'docker rm -f $proxy > /dev/null 2>&1; docker compose --progress quiet down -v; rm -rf "$certs"' EXIT

if [ -n "$HTTPS" ]; then
  port=$((KWART_PORT + 1)) certs=$(mktemp -d)
  export KWART_URL=https://kwart.test:$port HERE=https://localhost:$port KWART_PROXY=10.255.255.1   # not the proxy: corrected below
  (cd "$certs" && openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 2 -keyout key.pem -out cert.pem \
    -subj /CN=kwart.test -addext subjectAltName=DNS:kwart.test,DNS:localhost 2> /dev/null)
  CERTIFICATE=$(cd "$certs" && openssl x509 -in cert.pem -pubkey -noout | openssl pkey -pubin -outform der | openssl dgst -sha256 -binary | openssl base64)
  export CERTIFICATE
  # Without KWART_PROXY, it refuses to start and says why
  if said=$(docker run --rm -e ORIGIN=$KWART_URL kwart-web 2>&1); then echo "FAILED: web starts over HTTPS without KWART_PROXY"; exit 1; fi
  case $said in *"KWART_PROXY is missing"*) echo "ok   without KWART_PROXY, web refuses to start over HTTPS and says why" ;; *) echo "FAILED: $said"; exit 1 ;; esac
fi
export KWART_URL=${KWART_URL:-http://localhost:$KWART_PORT}
docker compose --progress quiet up -d --wait --no-build
docker compose exec -T backup sh -c 'mkdir -p /nas/backups && touch /nas/backups/kwart-nas-marker.txt'   # plays the NAS

if [ -n "$HTTPS" ]; then
  docker create --name $proxy --network ${COMPOSE_PROJECT_NAME}_outside -p 127.0.0.1:$port:443 nginx:alpine > /dev/null
  docker cp -q tests/e2e/proxy.conf $proxy:/etc/nginx/conf.d/default.conf
  (cd "$certs" && docker cp -q . $proxy:/etc/nginx/certs)
  docker start $proxy > /dev/null
  PROXY_ADDRESS=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' $proxy)
  for try in 1 2 3 4 5 6 7 8 9 10; do
    status=$(curl -sk -o /dev/null -w '%{http_code}' $HERE/ || true); [ "$status" = 000 ] || break; sleep 1
  done
  [ "$status" = 502 ] || { echo "FAILED: with another KWART_PROXY, the proxy got $status"; exit 1; }
  docker compose logs web | grep -q "Refused a connection from $PROXY_ADDRESS" || { echo "FAILED: the log doesn't name the proxy"; exit 1; }
  echo "ok   a proxy that isn't KWART_PROXY is refused, and the log says which address to use"
  export PROXY_ADDRESS KWART_PROXY=$PROXY_ADDRESS
  docker compose --progress quiet up -d --wait --no-build web
  [ -z "$MSYSTEM" ] || certs=$(cygpath -m "$certs")
  export NODE_EXTRA_CA_CERTS=$certs/cert.pem
fi
{
  cat tests/api/samples.py
  cat <<'PYTHON'
import base64, json
files = dict(pdf=sample_2(), again=sample_2(), eu=sample_3(), xml=sample_6(), photo=sample_7(), credit=sample_5(), dollars=dollars(), blank=blank_photo(),
  one=close_pair()[0], other=close_pair()[1], copy=close_pair()[0] + b"\n%", premium=premium(), bare=bare_receipt(), sale=sale(), purchase=purchase(),
  strangers=sides(["Bill from", "Musterfirma Nirgendwo GmbH", "Phantasiestraße 3", "10115 Berlin", "Deutschland", "USt-IdNr.: " + D3], ["Bill to", *BRITISH]))
print(json.dumps(dict(name=OWN_NAME, vat=OWN_VAT, files={k: base64.b64encode(v).decode() for k, v in files.items()})))
PYTHON
} | docker run --rm -i --network none kwart-api python - | node tests/e2e/e2e.mjs
