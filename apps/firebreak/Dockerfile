FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src src
COPY migrations migrations
COPY alembic.ini README.md ./
RUN uv sync --frozen --no-dev
# Bake the retrieval models into the image rather than downloading them on first use. Three
# reasons: the container runs as `nobody` and cannot write a cache into $HOME; a download during
# an incident is a dependency on HuggingFace being up at the worst possible moment; and the first
# retrieval of a run should not also be the first model load. About 150 MB, ONNX, no torch.
ENV FASTEMBED_CACHE_PATH=/opt/models HF_HOME=/opt/models
RUN mkdir -p /opt/models && python -c "\
from fastembed import TextEmbedding; \
from fastembed.rerank.cross_encoder import TextCrossEncoder; \
TextEmbedding('BAAI/bge-small-en-v1.5'); \
TextCrossEncoder('Xenova/ms-marco-MiniLM-L-6-v2')" \
    && chmod -R a+rX /opt/models

COPY docker-entrypoint.sh /usr/local/bin/
USER nobody
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["uvicorn", "firebreak.main:app", "--host=0.0.0.0", "--port=8000", "--no-access-log"]
