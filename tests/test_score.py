import logging
import os
import signal
import socket
import subprocess
import sys
import uuid
from pathlib import Path

import grpc
import pytest
from conftest import as_role

from pay_risk_ms.gen.risk.v1 import risk_pb2_grpc
from pay_risk_ms.gen.risk.v1.risk_pb2 import ScoreRequest
from pay_risk_ms.service import LOOKUP_TIMEOUT, rate


def request(amount_cents, account_id=None, payment_id=None):
    return ScoreRequest(
        payment_id=payment_id or f"pay-{uuid.uuid4()}",
        account_id=account_id or f"acc-{uuid.uuid4()}",
        amount_cents=amount_cents,
    )


@pytest.mark.parametrize(
    ("amount_cents", "prior_max_cents", "score", "reasons"),
    [
        (1_000, 1_000, 100, []),
        (499_999, 50_000, 100, []),
        (500_000, 50_000, 500, ["HIGH_AMOUNT"]),
        (10_000, 1_000, 100, []),
        (10_001, 1_000, 400, ["ABOVE_HISTORY"]),
        (1_000, 0, 400, ["COLD_START"]),
        (1_000, None, 400, ["HISTORY_UNAVAILABLE"]),
        (500_000, None, 800, ["HIGH_AMOUNT", "HISTORY_UNAVAILABLE"]),
    ],
)
def test_rate(amount_cents, prior_max_cents, score, reasons):
    assert rate(amount_cents, prior_max_cents) == (score, reasons)


@pytest.mark.parametrize(
    "bad",
    [
        request(0),
        request(-1),
        ScoreRequest(account_id="acc-1", amount_cents=1),
        ScoreRequest(payment_id="pay-1", amount_cents=1),
    ],
)
async def test_invalid_request_is_rejected(stub, bad):
    with pytest.raises(grpc.aio.AioRpcError) as err:
        await stub.Score(bad)
    assert err.value.code() == grpc.StatusCode.INVALID_ARGUMENT


async def test_cold_start_is_flagged(stub):
    account_id = f"acc-{uuid.uuid4()}"
    # 1 centavo: o menor valor válido também é aceito.
    first = await stub.Score(request(1, account_id))
    second = await stub.Score(request(1, account_id))
    assert (first.score, list(first.reasons), first.degraded) == (
        400,
        ["COLD_START"],
        False,
    )
    assert (second.score, list(second.reasons), second.degraded) == (100, [], False)


async def test_repeated_payment_is_not_its_own_history(stub):
    req = request(1_000)
    await stub.Score(req)
    again = await stub.Score(req)
    assert list(again.reasons) == ["COLD_START"]


# Inalcançável (o pool espera até o prazo) e papel sem o esquema risk no search_path (o banco
# responde UndefinedTable).
FAILURES = ["postgresql://pay_risk@127.0.0.1:1/none", "pay_recon"]


@pytest.mark.parametrize("failure", FAILURES)
async def test_failure_returns_degraded_never_zero(connect, admin_url, failure):
    conninfo = failure if "://" in failure else as_role(admin_url, failure)
    stub = await connect(conninfo)
    response = await stub.Score(request(1_000_000))
    assert response.score == 800
    assert response.degraded
    assert list(response.reasons) == ["HIGH_AMOUNT", "HISTORY_UNAVAILABLE"]


async def test_request_fields_absent_from_logs(
    connect, risk_url, admin_url, spans, caplog
):
    caplog.set_level(logging.DEBUG)
    markers = ("MARKER-PAY-7f3a9c", "MARKER-ACC-91c2e4")
    for conninfo in (risk_url, as_role(admin_url, "pay_recon")):
        stub = await connect(conninfo)
        await stub.Score(request(1_000, payment_id=markers[0], account_id=markers[1]))
    finished = spans.get_finished_spans()
    # Sem log nem span a prova passaria vazia.
    assert "score=" in caplog.text and "HISTORY_UNAVAILABLE" in caplog.text
    assert len(finished) == 2
    dumped = caplog.text + "".join(span.to_json() for span in finished)
    for marker in markers:
        assert marker not in dumped


async def test_own_deadline_returns_degraded(connect, risk_url, locked):
    stub = await connect(risk_url, LOOKUP_TIMEOUT)
    response = await stub.Score(request(1_000), timeout=2)
    assert response.degraded
    assert list(response.reasons) == ["HISTORY_UNAVAILABLE"]


async def test_client_deadline_shorter_than_own_returns_degraded(
    connect, risk_url, locked
):
    stub = await connect(risk_url, 1.0)
    response = await stub.Score(request(1_000), timeout=0.5)
    assert response.degraded


def test_sigterm_stops_gracefully(risk_url):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    proc = subprocess.Popen(
        [Path(sys.executable).parent / "pay-risk-ms"],
        env={**os.environ, "DATABASE_URL": risk_url, "PORT": str(port)},
    )
    try:
        with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
            grpc.channel_ready_future(channel).result(timeout=10)
            stub = risk_pb2_grpc.RiskServiceStub(channel)
            assert stub.Score(request(1_000), timeout=5).score == 400
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=10) == 0
    finally:
        proc.kill()
