FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"
# Dependencies first: they change far less often than the source, so this layer stays cached.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src src
COPY README.md ./
RUN uv sync --frozen --no-dev
USER nobody
CMD ["python", "-m", "mcp_prometheus"]
