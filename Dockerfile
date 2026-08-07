# API e worker do observatório. Um Dockerfile só: os dois rodam o mesmo código,
# só muda o comando — separar em duas imagens duplicaria a build sem ganho.
FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Dependências primeiro: mudar código não invalida esta camada.
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .

# Metodologia e política moram em arquivo versionado, não no banco — então
# precisam estar na imagem para a API e o worker enxergarem.
COPY migrations ./migrations
COPY alembic.ini catalog-policy.yaml sources-watch.yaml ./
COPY benchmarks ./benchmarks
COPY leaderboards ./leaderboards

# O banco e os artefatos brutos vivem num volume: a imagem é descartável, os
# dados não.
# O pacote fica em site-packages; os arquivos versionados ficam aqui. Sem
# `OBSV_ROOT`, a deducao pelo caminho do modulo apontaria para o lugar errado e
# politica, suites e leaderboards sumiriam dentro do container.
ENV OBSV_ROOT=/app
ENV OBSV_DATA_DIR=/data
VOLUME ["/data"]

EXPOSE 8787
CMD ["uvicorn", "obsv.api.app:api", "--host", "0.0.0.0", "--port", "8787"]
