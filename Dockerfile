# Stedra server image: the API, the scheduler and the engine CLIs (Claude Code, Copilot,
# Codex, Cursor and Antigravity).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    STEDRA_HOME=/data

# The engine CLIs are pinned: a rebuild installs the releases reviewed here, or fails when a
# download doesn't match its digest. To update one, change its version and digests together
# (docs/deploy.md, "Updating the engine CLIs").
#   Claude Code, GitHub Copilot, OpenAI Codex: deploy/engines/package-lock.json
#   Cursor, Antigravity: the values below
ARG CURSOR_VERSION=2026.12.23-045d656
ARG CURSOR_SHA256_AMD64=a3e30342107d18925ec8f0caaddfdaea187ea05b7d8498259c34e3bbb5635094
ARG CURSOR_SHA256_ARM64=9e4036633c7f34754a335156876a5bd257c97387e8f2de39277205ecbaaa004d
ARG AGY_VERSION=1.6.4-4620199824064512
ARG AGY_SHA512_AMD64=ec5844c3130cd78b9ccdb10ec9bf6f6ec960933b4cc3efe7c23c6a80b4635591d2a4b3cc9d8e25c5afe0b60adddca3452cbea67112bade42f09240ad5e1d3272
ARG AGY_SHA512_ARM64=4ccca64dd7eb8aafcc0513350f4d7f3b46c71c2a71751eca329a0c492b4c59fe627d9e741786dcba0fb02c70143747392eb1380573ce0629690868afee409265

COPY deploy/engines/package.json deploy/engines/package-lock.json /opt/engines/

# git for repos, Node 22 (from NodeSource) for `npx skills` and the npm engine CLIs
RUN set -eux \
 && apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl git gnupg \
 && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
 && apt-get install -y --no-install-recommends nodejs \
 && npm ci --prefix /opt/engines --omit=dev \
 && ln -s /opt/engines/node_modules/.bin/claude /opt/engines/node_modules/.bin/copilot \
      /opt/engines/node_modules/.bin/codex /usr/local/bin/ \
 && npm cache clean --force \
 && case "$(dpkg --print-architecture)" in \
      amd64) cursor=x64; cursor_sha="$CURSOR_SHA256_AMD64"; \
             agy=linux-x64/cli_linux_x64; agy_sha="$AGY_SHA512_AMD64" ;; \
      arm64) cursor=arm64; cursor_sha="$CURSOR_SHA256_ARM64"; \
             agy=linux-arm/cli_linux_arm64; agy_sha="$AGY_SHA512_ARM64" ;; \
      *) echo "no engine CLIs for this architecture" >&2; exit 1 ;; \
    esac \
 && curl -fsSL -o /tmp/cursor.tar.gz \
      "https://downloads.cursor.com/lab/$CURSOR_VERSION/linux/$cursor/agent-cli-package.tar.gz" \
 && echo "$cursor_sha  /tmp/cursor.tar.gz" | sha256sum -c - \
 && mkdir -p /opt/cursor \
 && tar --strip-components=1 -xzf /tmp/cursor.tar.gz -C /opt/cursor \
 && ln -s /opt/cursor/cursor-agent /usr/local/bin/cursor-agent \
 && curl -fsSL -o /tmp/agy.tar.gz \
      "https://storage.googleapis.com/antigravity-public/antigravity-cli/$AGY_VERSION/$agy.tar.gz" \
 && echo "$agy_sha  /tmp/agy.tar.gz" | sha512sum -c - \
 && tar -xzf /tmp/agy.tar.gz -C /tmp antigravity \
 && install -m 0755 /tmp/antigravity /usr/local/bin/agy \
 && rm -f /tmp/cursor.tar.gz /tmp/agy.tar.gz /tmp/antigravity \
 && claude --version && copilot --version && codex --version \
 && cursor-agent --version && agy --version \
 && apt-get purge -y --auto-remove curl gnupg \
 && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.5.11 /uv /usr/local/bin/uv

# stedra, installed from this source tree
WORKDIR /src
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv pip install --system --no-cache .

RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin stedra \
 && mkdir -p /data \
 && chown stedra:stedra /data

USER stedra
WORKDIR /data
VOLUME /data
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8765/health', timeout=4).status == 200 else 1)"

CMD ["sted", "serve", "--host", "0.0.0.0", "--port", "8765"]
