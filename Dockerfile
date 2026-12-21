# The hosted app: `outreach serve` for every Client in /app/clients on port 8000, the dashboard
# and its API with the MCP server at /mcp. Built from the repository's committed files (see
# README.md, Hosting). At run time /app/clients is a volume, and the environment file is mounted
# read-only at /app/.env, readable by the user below (uid 10001).

# uv pinned to the version the lock file is written with, on Python 3.14 (Debian trixie).
FROM ghcr.io/astral-sh/uv:0.12.12-python3.14-trixie-slim

# uv compiles the packages' bytecode at install, copies rather than links, keeps no cache, and
# uses the image's Python rather than downloading one. The project's commands are on PATH.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

# The user the app runs as, with a fixed id so the environment file on the host can be made
# readable by it. It owns the clients folder, and so the volume Docker seeds from it.
RUN groupadd --gid 10001 outreach \
    && useradd --uid 10001 --gid 10001 --create-home outreach \
    && install --directory --owner=10001 --group=10001 /app/clients

WORKDIR /app

# The dependencies alone first, so a change to the code alone reuses this layer.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

# The project, installed editable (uv's default), so it finds its files from /app: the
# dashboard's build in dashboard/dist, the clients folder and the environment file /app/.env.
COPY src ./src
COPY dashboard/dist ./dashboard/dist
RUN uv sync --frozen --no-dev

# Each Client's own files. Docker copies them into the clients volume when it first starts
# empty; after that the volume holds the Clients, and a new image leaves them as they are.
COPY --chown=10001:10001 clients ./clients

# Only the proxy in front reaches this port, so the scheme it forwards is believed.
ENV FORWARDED_ALLOW_IPS="*"

USER outreach
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["/app/.venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/clients', timeout=4)"]

# The host names the MCP server answers besides this machine's come from OUTREACH_PUBLIC_HOSTS,
# set on the service, or from --public-hosts in a command given in place of this one.
CMD ["/app/.venv/bin/outreach", "serve", "--clients", "/app/clients", "--host", "0.0.0.0", "--port", "8000"]
