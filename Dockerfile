# compose server image: the API, the scheduler and the engine CLIs (Claude Code, Copilot,
# Codex, Cursor and Antigravity).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    COMPOSE_HOME=/data

# git for repos, Node 22 (from NodeSource) for `npx skills` and the engine CLIs:
# Claude Code, GitHub Copilot and OpenAI Codex from npm; Cursor and Antigravity from their
# own installers, which check each download's checksum. Each CLI is the latest at build time.
# Cursor's installer only installs under $HOME, so it gets a home of its own in /opt/cursor.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl git gnupg \
 && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
 && apt-get install -y --no-install-recommends nodejs \
 && npm install -g @anthropic-ai/claude-code @github/copilot @openai/codex \
 && npm cache clean --force \
 && curl -fsSL https://cursor.com/install | HOME=/opt/cursor bash \
 && ln -s "$(readlink -f /opt/cursor/.local/bin/cursor-agent)" /usr/local/bin/cursor-agent \
 && curl -fsSL https://antigravity.google/cli/install.sh | HOME=/tmp/agy bash -s -- --dir /usr/local/bin \
 && rm -rf /tmp/agy \
 && cursor-agent --version && codex --version && agy --version \
 && apt-get purge -y --auto-remove curl gnupg \
 && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.5.11 /uv /usr/local/bin/uv

# compose, installed from this source tree
WORKDIR /src
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv pip install --system --no-cache .

RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin compose \
 && mkdir -p /data \
 && chown compose:compose /data

USER compose
WORKDIR /data
VOLUME /data
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8765/health', timeout=4).status == 200 else 1)"

CMD ["compose", "serve", "--host", "0.0.0.0", "--port", "8765"]
