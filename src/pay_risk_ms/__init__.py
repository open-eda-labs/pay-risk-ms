import asyncio
import logging
import signal
from pathlib import Path

import grpc
from psycopg_pool import AsyncConnectionPool
from pydantic_settings import BaseSettings
from yoyo import get_backend, read_migrations

from pay_risk_ms.gen.risk.v1 import risk_pb2_grpc
from pay_risk_ms.service import LOOKUP_TIMEOUT, RiskService


class Settings(BaseSettings):
    database_url: str
    port: int = 50051


# Termina as notas em voo, cada uma com até 50 ms; o Kubernetes espera 30 s antes do SIGKILL.
STOP_GRACE = 5


def migrate(url):
    # yoyo escolhe o driver pelo esquema da URL; DATABASE_URL vem no formato do libpq.
    backend = get_backend("postgresql+psycopg://" + url.split("://", 1)[1])
    with backend.lock():
        migrations = read_migrations(str(Path(__file__).parent / "migrations"))
        backend.apply_migrations(backend.to_apply(migrations))


async def serve(url, port):
    # 2 quentes: abrir conexão na hora estoura os 50 ms do cliente. 8 cobre a janela de 32
    # comandos do pay-command-ms com consultas de cerca de 1 ms.
    async with AsyncConnectionPool(url, min_size=2, max_size=8) as pool:
        server = grpc.aio.server()
        service = RiskService(pool, LOOKUP_TIMEOUT)
        risk_pb2_grpc.add_RiskServiceServicer_to_server(service, server)
        # Sem TLS nem autenticação, como o compose (decisão 4 do PROGRESSO.md do pay-platform):
        # a autenticação por serviço entra em deploy/, na onda 2.
        server.add_insecure_port(f"[::]:{port}")
        await server.start()
        stopping = asyncio.Event()
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stopping.set)
        await stopping.wait()
        await server.stop(STOP_GRACE)


def main():
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    # Banco fora do ar ao subir: a migração falha, o processo sai e o Kubernetes tenta de novo.
    migrate(settings.database_url)
    asyncio.run(serve(settings.database_url, settings.port))
