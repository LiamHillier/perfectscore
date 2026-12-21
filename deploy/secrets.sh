#!/usr/bin/env bash
# Set the login Traefik asks for in front of the hosted Partner outreach, and the Anthropic API key
# in its environment file. It prompts for each, and nothing typed is shown or kept anywhere else:
# the password is stored only as a bcrypt hash.
#
# Usage, from your own machine:
#   ssh -t vultrserver /etc/dokploy/perfectscore/secrets.sh
# Leave an answer blank to keep what is set now.
set -euo pipefail

DIR=/etc/dokploy/perfectscore
ENV_FILE="$DIR/perfectscore.env"
SERVICE=perfectscore

if ! docker service inspect "$SERVICE" >/dev/null 2>&1; then
  echo "There is no $SERVICE service yet: run deploy/deploy.sh first." >&2
  exit 1
fi

read -r -p "Dashboard username (blank keeps the current login): " user
if [ -n "$user" ]; then
  if ! [[ "$user" =~ ^[A-Za-z0-9._-]+$ ]]; then
    echo "A username is letters, digits, dots, dashes and underscores; nothing was changed." >&2
    exit 1
  fi
  read -r -s -p "Password (at least 12 characters): " password; echo
  read -r -s -p "The same password again: " again; echo
  if [ "$password" != "$again" ]; then
    echo "The two passwords differ; nothing was changed." >&2
    exit 1
  fi
  if [ "${#password}" -lt 12 ]; then
    echo "That password is shorter than 12 characters; nothing was changed." >&2
    exit 1
  fi
  entry="$(printf '%s\n' "$password" | docker run --rm -i httpd:2.4-alpine htpasswd -niB "$user" | tr -d '\r\n')"
  unset password again
  docker service update --quiet \
    --label-add "traefik.http.middlewares.perfectscore-auth.basicauth.users=$entry" \
    "$SERVICE" >/dev/null
  echo "The login is now $user."
fi

read -r -s -p "Anthropic API key (blank keeps the current one): " key; echo
if [ -n "$key" ]; then
  # Written in place through sudo tee, so the file keeps the owner and mode deploy.sh gave it
  # (the container's user, 600), and the key never appears on a command line.
  others="$(sudo cat "$ENV_FILE" | grep -v '^ANTHROPIC_API_KEY=' || true)"
  {
    if [ -n "$others" ]; then printf '%s\n' "$others"; fi
    printf 'ANTHROPIC_API_KEY=%s\n' "$key"
  } | sudo tee "$ENV_FILE" >/dev/null
  unset key others
  # The app reads the environment file each time it needs a setting, and the file was written in
  # place, so the running app uses the new key without a restart.
  echo "The API key is set."
fi
