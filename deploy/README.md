# Hosting

The app is hosted at **https://perfectscore.pixeldev.com.au**: the dashboard, and the MCP server at `/mcp`.

- **The login.** Traefik, the proxy in front of the app, asks for a username and password before anything on the domain, the dashboard and the MCP server alike. The app has no login of its own. Cloudflare proxies the domain.
- **The service.** The app runs as the Docker Swarm service `perfectscore` on the Dokploy server (`ssh vultrserver`), on Dokploy's `dokploy-network`, from the image the repository's [Dockerfile](../Dockerfile) builds: `outreach serve` for every Client in `/app/clients`, on port 8000, as a user with no root rights (uid 10001). The service sets `OUTREACH_PUBLIC_HOSTS=perfectscore.pixeldev.com.au`, the name the MCP server answers to besides the container's own. Docker asks the app for its Clients every 30 seconds and replaces the container if it stops answering.
- **The Clients.** The Docker volume `perfectscore-clients`, mounted at `/app/clients`, holds the Clients' folders and everything a run writes into them. Docker filled it from the repository's `clients/` folder when the service first started. Since then the volume is the truth: changing `clients/` in the repository, and redeploying, no longer changes the hosted Clients. Change them on the hosted dashboard (Setup, New Client).
- **Settings.** The environment file is `/etc/dokploy/perfectscore/perfectscore.env` on the server, mounted read-only at `/app/.env` in the container. It holds the same settings as a local `.env`. Set or change the site's login and the Anthropic API key with `ssh -t vultrserver /etc/dokploy/perfectscore/secrets.sh`, which prompts for each. A first deploy starts locked: Traefik refuses every login until this sets one. The app reads the file each time it needs a setting, so a change in place needs no restart; a tool that writes a new file instead (such as `sed -i`) needs `docker service update --force perfectscore`.
- **Redeploying.** `bash deploy/deploy.sh` deploys the checked-out commit (committed files only, so commit first): it uploads it, builds the image on the server and updates the service. The volume is kept, so the Clients and their memory carry over.
- **The command line** on the hosted Clients runs inside the service's container:

  ```
  ssh vultrserver 'docker exec $(docker ps -q -f name=perfectscore) outreach runs perfect-score'
  ```
