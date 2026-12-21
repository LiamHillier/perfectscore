#!/usr/bin/env bash
# Deploy the checked-out commit to the Dokploy server.
#
# Uploads `git archive HEAD` (committed files only), builds the image on the server, and creates
# the `perfectscore` service or updates it to the new image. The Clients' data volume
# (`perfectscore-clients`) and the environment file are kept as they are.
#
# A first deploy starts locked: Traefik asks for a login nobody has until
# `ssh -t vultrserver /etc/dokploy/perfectscore/secrets.sh` sets one.
#
# Usage, from anywhere in the repository (Git Bash on Windows is fine):
#   bash deploy/deploy.sh
# PERFECTSCORE_HOST (default vultrserver) and PERFECTSCORE_DOMAIN
# (default perfectscore.pixeldev.com.au) override where it goes.
set -euo pipefail

HOST="${PERFECTSCORE_HOST:-vultrserver}"
DOMAIN="${PERFECTSCORE_DOMAIN:-perfectscore.pixeldev.com.au}"
REMOTE=/etc/dokploy/perfectscore

cd "$(git rev-parse --show-toplevel)"
SHA="$(git rev-parse --short HEAD)"
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "Uncommitted changes are not deployed: deploying commit $SHA as committed." >&2
fi

ARCHIVE="$(mktemp)"
trap 'rm -f "$ARCHIVE"' EXIT
# Committed bytes, whatever core.autocrlf does to this checkout.
git -c core.autocrlf=false archive --format=tar.gz -o "$ARCHIVE" HEAD

echo "Uploading $SHA to $HOST..."
ssh "$HOST" "sudo mkdir -p $REMOTE && sudo chown \"\$(id -un)\": $REMOTE"
scp -q "$ARCHIVE" "$HOST:$REMOTE/src.tar.gz"

ssh "$HOST" "REMOTE='$REMOTE' SHA='$SHA' DOMAIN='$DOMAIN' bash -s" <<'ON_SERVER'
set -euo pipefail
cd "$REMOTE"
rm -rf src && mkdir src && tar -xzf src.tar.gz -C src && rm src.tar.gz
install -m 755 src/deploy/secrets.sh secrets.sh

echo "Building perfectscore:$SHA..."
docker build --quiet -t "perfectscore:$SHA" -t perfectscore:latest src >/dev/null

# The environment file is the app's settings (models, prices, the API key). The container's user
# must read it and nobody else should, so it belongs to that user with mode 600.
APP_UID="$(docker run --rm --entrypoint id "perfectscore:$SHA" -u)"
if [ ! -f perfectscore.env ]; then
  sudo install -m 600 /dev/null perfectscore.env
fi
sudo chown "$APP_UID:$APP_UID" perfectscore.env
sudo chmod 600 perfectscore.env

if docker service inspect perfectscore >/dev/null 2>&1; then
  echo "Updating the perfectscore service..."
  docker service update --quiet --image "perfectscore:$SHA" perfectscore >/dev/null
else
  echo "Creating the perfectscore service (locked until secrets.sh sets a login)..."
  # A login made of a random password nobody keeps: the site refuses everyone until
  # secrets.sh replaces it.
  LOCKED="$(head -c 48 /dev/urandom | base64 | docker run --rm -i httpd:2.4-alpine htpasswd -niB locked | tr -d '\r\n')"
  docker service create --quiet --name perfectscore \
    --network dokploy-network \
    --mount type=volume,src=perfectscore-clients,dst=/app/clients \
    --mount "type=bind,src=$REMOTE/perfectscore.env,dst=/app/.env,readonly" \
    --env "OUTREACH_PUBLIC_HOSTS=$DOMAIN" \
    --env TZ=Australia/Brisbane \
    --restart-condition any \
    --update-order stop-first \
    --label traefik.enable=true \
    --label traefik.swarm.network=dokploy-network \
    --label "traefik.http.routers.perfectscore-web.rule=Host(\`$DOMAIN\`)" \
    --label traefik.http.routers.perfectscore-web.entrypoints=web \
    --label traefik.http.routers.perfectscore-web.middlewares=redirect-to-https@file \
    --label "traefik.http.routers.perfectscore.rule=Host(\`$DOMAIN\`)" \
    --label traefik.http.routers.perfectscore.entrypoints=websecure \
    --label traefik.http.routers.perfectscore.tls.certresolver=letsencrypt \
    --label traefik.http.routers.perfectscore.middlewares=perfectscore-auth \
    --label "traefik.http.middlewares.perfectscore-auth.basicauth.users=$LOCKED" \
    --label traefik.http.middlewares.perfectscore-auth.basicauth.realm=Partner-outreach \
    --label traefik.http.services.perfectscore.loadbalancer.server.port=8000 \
    "perfectscore:$SHA" >/dev/null
fi

# Keep the image running now and the one before it; remove older builds.
docker image ls perfectscore --format '{{.Tag}}' \
  | grep -vxE "latest|$SHA" | tail -n +2 \
  | xargs -r -I{} docker image rm "perfectscore:{}" >/dev/null 2>&1 || true

status="$(curl -sk -o /dev/null -w '%{http_code}' --max-time 20 \
  --resolve "$DOMAIN:443:127.0.0.1" "https://$DOMAIN/" || true)"
echo "Deployed $SHA to https://$DOMAIN/ (it answers $status without a login; 401 is right)."
ON_SERVER
