import asyncio
import logging

import grpc
import psycopg
from opentelemetry import trace

from pay_risk_ms.gen.risk.v1 import risk_pb2, risk_pb2_grpc

log = logging.getLogger(__name__)

HIGH_AMOUNT_CENTS = 500_000
ABOVE_HISTORY_FACTOR = 10
# 30 ms: o cliente espera 50 ms; sobra tempo para responder degradado em vez de calar.
LOOKUP_TIMEOUT = 0.03
# Folga para montar e enviar a resposta antes do prazo do cliente.
REPLY_MARGIN = 0.02

# Grava este pagamento e lê o histórico anterior da conta numa ida só ao banco.
HISTORY = """
WITH new AS (
    INSERT INTO scored_payment (payment_id, account_id, amount_cents)
    VALUES (%(payment_id)s, %(account_id)s, %(amount_cents)s)
    ON CONFLICT DO NOTHING
)
SELECT coalesce(max(amount_cents), 0) FROM scored_payment
WHERE account_id = %(account_id)s AND payment_id <> %(payment_id)s
"""


def rate(amount_cents, prior_max_cents):
    """Nota de 100 a 800, nunca 0. prior_max_cents: maior valor anterior da conta, 0 se não
    há, None se o histórico não respondeu."""
    score, reasons = 100, []
    if amount_cents >= HIGH_AMOUNT_CENTS:
        score, reasons = score + 400, ["HIGH_AMOUNT"]
    if prior_max_cents is None:
        reason = "HISTORY_UNAVAILABLE"
    elif prior_max_cents == 0:
        reason = "COLD_START"
    elif amount_cents > ABOVE_HISTORY_FACTOR * prior_max_cents:
        reason = "ABOVE_HISTORY"
    else:
        return score, reasons
    return score + 300, [*reasons, reason]


class RiskService(risk_pb2_grpc.RiskServiceServicer):
    def __init__(self, pool, timeout):
        self.pool = pool
        self.timeout = timeout

    async def Score(self, request, context):
        if (
            request.amount_cents <= 0
            or not request.payment_id
            or not request.account_id
        ):
            await context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                "payment_id, account_id e amount_cents > 0 são obrigatórios",
            )
        timeout = self.timeout
        if (remaining := context.time_remaining()) is not None:
            timeout = min(timeout, remaining - REPLY_MARGIN)
        try:
            async with asyncio.timeout(timeout):
                async with self.pool.connection() as conn:
                    cursor = await conn.execute(
                        HISTORY,
                        {
                            "payment_id": request.payment_id,
                            "account_id": request.account_id,
                            "amount_cents": request.amount_cents,
                        },
                    )
                    (prior_max_cents,) = await cursor.fetchone()
        except (psycopg.Error, TimeoutError) as error:
            # Só o tipo: a mensagem do banco pode citar valores da requisição.
            log.warning("history unavailable: %s", type(error).__name__)
            prior_max_cents = None
        score, reasons = rate(request.amount_cents, prior_max_cents)
        degraded = prior_max_cents is None
        # Lista permitida: nada que identifique pagamento ou conta vai para log ou trace.
        allowed = {
            "risk.score": score,
            "risk.degraded": degraded,
            "risk.amount_cents": request.amount_cents,
        }
        trace.get_current_span().set_attributes(allowed)
        log.info("score=%d degraded=%s reasons=%s", score, degraded, reasons)
        return risk_pb2.ScoreResponse(score=score, reasons=reasons, degraded=degraded)
