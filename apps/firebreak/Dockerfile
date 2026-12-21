FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src src
COPY README.md ./
RUN uv sync --frozen --no-dev
USER nobody
CMD ["uvicorn", "firebreak.main:app", "--host=0.0.0.0", "--port=8000", "--no-access-log"]
