# Padrão do uv para imagem: dependências numa camada, projeto noutra. Nenhuma imagem é publicada.
FROM python:3.13.18-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
COPY --from=ghcr.io/astral-sh/uv:0.11.32@sha256:df4cae8f3a96d175e2e5f992e597550000edbe78fdc2594d5cd8de1a217f504c /uv /bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY README.md ./
COPY src src
RUN uv sync --locked --no-dev
ENV PATH=/app/.venv/bin:$PATH \
    OTEL_SERVICE_NAME=pay-risk-ms \
    # Amostragem explícita (ADR-0017): segue a decisão de quem chama, o pay-command-ms.
    OTEL_TRACES_SAMPLER=parentbased_always_on
USER nobody
EXPOSE 50051
# opentelemetry-instrument liga o trace do gRPC aio e o exportador OTLP pelas variáveis OTEL_*.
CMD ["opentelemetry-instrument", "pay-risk-ms"]
