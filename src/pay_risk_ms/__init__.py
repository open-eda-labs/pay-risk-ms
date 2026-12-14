import asyncio
import logging
from pathlib import Path

import grpc
from psycopg_pool import AsyncConnectionPool
from pydantic_settings import BaseSettings
from yoyo import get_backend, read_migrations

from pay_risk_ms.gen.risk.v1 import risk_pb2_grpc
from pay_risk_ms.service import RiskService


class Settings(BaseSettings):
    database_url: str


def migrate(url):
    # yoyo escolhe o driver pelo esquema da URL; DATABASE_URL vem no formato do libpq.
    backend = get_backend("postgresql+psycopg://" + url.split("://", 1)[1])
    with backend.lock():
        migrations = read_migrations(str(Path(__file__).parent / "migrations"))
        backend.apply_migrations(backend.to_apply(migrations))


async def serve(url):
    # 2 quentes: abrir conexão na hora estoura os 50 ms do cliente. 8 cobre a janela de 32
    # comandos do pay-command-ms com consultas de cerca de 1 ms.
    async with AsyncConnectionPool(url, min_size=2, max_size=8) as pool:
        server = grpc.aio.server()
        # 30 ms: o cliente espera 50 ms; sobra tempo para responder degradado em vez de calar.
        risk_pb2_grpc.add_RiskServiceServicer_to_server(RiskService(pool, 0.03), server)
        server.add_insecure_port("[::]:50051")
        await server.start()
        await server.wait_for_termination()


def main():
    logging.basicConfig(level=logging.INFO)
    url = Settings().database_url
    # Banco fora do ar ao subir: a migração falha, o processo sai e o Kubernetes tenta de novo.
    migrate(url)
    asyncio.run(serve(url))
