# pay-risk-ms

Nota de risco de cada pagamento do workload de pagamentos do open-eda-labs. Serviço Python com gRPC aio; implementa `risk.v1.RiskService/Score` do contrato em `contract/` (cópia de `pay-platform`, commit em `contract/COMMIT`).

Especificação: [pagamentos.md](https://github.com/open-eda-labs/pay-platform/blob/main/docs/pagamentos.md). Plano: [plano-nuvem.md](https://github.com/open-eda-labs/pay-platform/blob/main/docs/plano-nuvem.md), tarefa 4.

## Regra da nota

Nota de 1 a 1000, mais alto é mais risco; 0 é inválido. A regra é determinística (`src/pay_risk_ms/service.py`):

| Condição | Soma | Motivo |
|---|---|---|
| sempre | 100 | |
| valor a partir de R$ 5.000,00 | 400 | `HIGH_AMOUNT` |
| conta sem pagamento anterior | 300 | `COLD_START` |
| valor acima de 10 vezes o maior anterior | 300 | `ABOVE_HISTORY` |
| histórico fora do ar ou acima de 30 ms | 300 | `HISTORY_UNAVAILABLE`, com `degraded = true` |

O histórico fica no esquema `risk` (tabela `scored_payment`), gravado pelo próprio `Score`. Nenhum campo que identifique pagamento ou conta vai para log ou trace: só nota, motivos, `degraded` e valor.

## Código gerado

`src/pay_risk_ms/gen/` sai de `contract/proto` pelo `grpcio-tools` e fica no Git: o `uv_build` não roda gerador no build. `tests/test_generated.py` falha se ele diverge do contrato. Para gerar de novo:

```bash
uv run python -m grpc_tools.protoc -Ipay_risk_ms/gen=contract/proto --python_out=src --grpc_python_out=src contract/proto/risk/v1/risk.proto
```

## Comandos

```bash
uv sync --locked
uvx ruff@0.17.7 check && uvx ruff@0.17.7 format --check
uv run --frozen pytest   # usa DATABASE_URL; sem ela, sobe postgres:18.7 pelo Testcontainers
docker build -t pay-risk-ms .
```

`contract/db/roles.sql` é a cópia de `db/roles.sql` do `pay-platform`, para o teste criar papéis e esquemas como o compose.
