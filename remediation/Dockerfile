FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"
# Dependencies first: they change far less often than the source, so this layer stays cached.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src src
COPY policy.yaml README.md ./
RUN uv sync --frozen --no-dev
# NOT `USER nobody`, unlike the MCP servers, and the difference is the point of this service:
# it writes the flag file and talks to the Docker socket, both of which are owned by root on
# the host. Running unprivileged here would mean every action failing with EACCES at the
# moment it was approved. The compensating controls are the policy gate, the independent
# approval check and the fact that this image contains no shell tooling beyond Python.
CMD ["python", "-m", "remediation"]
