import os
from pathlib import Path
from urllib.parse import urlsplit

import grpc
import psycopg
import pytest
from opentelemetry import trace
from opentelemetry.instrumentation.grpc import GrpcAioInstrumentorServer
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from psycopg_pool import AsyncConnectionPool

from pay_risk_ms import migrate
from pay_risk_ms.gen.risk.v1 import risk_pb2_grpc
from pay_risk_ms.service import RiskService

ROOT = Path(__file__).parent.parent


def as_role(url, role):
    parts = urlsplit(url)
    return parts._replace(netloc=f"{role}@{parts.hostname}:{parts.port}").geturl()


@pytest.fixture(scope="session")
def admin_url():
    if url := os.environ.get("DATABASE_URL"):
        yield url  # compose já aplicou db/roles.sql
        return
    from testcontainers.community.postgres import PostgresContainer

    with PostgresContainer("postgres:18.7", driver=None).with_env(
        "POSTGRES_HOST_AUTH_METHOD",
        "trust",  # papéis do roles.sql não têm senha
    ) as pg:
        url = pg.get_connection_url()
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute((ROOT / "contract/db/roles.sql").read_text())
        yield url


@pytest.fixture(scope="session")
def risk_url(admin_url):
    url = as_role(admin_url, "pay_risk")
    migrate(url)
    return url


@pytest.fixture(scope="session")
def spans():
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    GrpcAioInstrumentorServer().instrument()
    return exporter


async def start(conninfo, timeout):
    pool = AsyncConnectionPool(conninfo, open=False)
    await pool.open(wait=False)
    server = grpc.aio.server()
    risk_pb2_grpc.add_RiskServiceServicer_to_server(RiskService(pool, timeout), server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    return pool, server, grpc.aio.insecure_channel(f"127.0.0.1:{port}")


@pytest.fixture
async def connect(spans):
    spans.clear()
    opened = []

    # 1 s por padrão: o prazo de produção (30 ms) faria o teste depender da máquina.
    async def factory(conninfo, timeout=1.0):
        pool, server, channel = await start(conninfo, timeout)
        opened.append((pool, server, channel))
        return risk_pb2_grpc.RiskServiceStub(channel)

    yield factory
    for pool, server, channel in opened:
        await channel.close()
        await server.stop(None)
        await pool.close()


@pytest.fixture
async def stub(connect, risk_url):
    return await connect(risk_url)


@pytest.fixture
def locked(admin_url, risk_url):
    """Histórico travado por outra transação: toda consulta do Score espera."""
    with psycopg.connect(admin_url) as conn:
        conn.execute("LOCK TABLE risk.scored_payment IN ACCESS EXCLUSIVE MODE")
        yield
        conn.rollback()
