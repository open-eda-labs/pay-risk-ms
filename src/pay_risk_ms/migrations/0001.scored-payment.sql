-- Histórico de cada conta, gravado pelo próprio Score: o pay-risk-ms não lê eventos.
CREATE TABLE scored_payment (
    payment_id text PRIMARY KEY,
    account_id text NOT NULL,
    amount_cents bigint NOT NULL CHECK (amount_cents > 0),
    scored_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX scored_payment_account ON scored_payment (account_id);
