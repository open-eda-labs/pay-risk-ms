-- Um esquema e um papel por serviço (pagamentos.md, Armazenamento). As tabelas são de cada
-- serviço, criadas pelas migrações dele. O papel só enxerga o próprio esquema.
-- Senha: nenhuma aqui. No compose local a autenticação é trust; no cluster, o operador gera.

CREATE ROLE pay_command LOGIN;
CREATE ROLE pay_ledger LOGIN;
CREATE ROLE pay_query LOGIN;
CREATE ROLE pay_risk LOGIN;
CREATE ROLE pay_spi_sim LOGIN;
-- Única exceção ao isolamento: lê todos os esquemas, sem escrever.
CREATE ROLE pay_recon LOGIN;

CREATE SCHEMA command AUTHORIZATION pay_command;
CREATE SCHEMA ledger AUTHORIZATION pay_ledger;
CREATE SCHEMA query AUTHORIZATION pay_query;
CREATE SCHEMA risk AUTHORIZATION pay_risk;
CREATE SCHEMA spi_sim AUTHORIZATION pay_spi_sim;

ALTER ROLE pay_command SET search_path = command;
ALTER ROLE pay_ledger SET search_path = ledger;
ALTER ROLE pay_query SET search_path = query;
ALTER ROLE pay_risk SET search_path = risk;
ALTER ROLE pay_spi_sim SET search_path = spi_sim;

-- Desde o PostgreSQL 15 o esquema public não aceita CREATE de qualquer papel; nada a revogar.

GRANT USAGE ON SCHEMA command, ledger, query, risk, spi_sim TO pay_recon;
ALTER DEFAULT PRIVILEGES FOR ROLE pay_command IN SCHEMA command GRANT SELECT ON TABLES TO pay_recon;
ALTER DEFAULT PRIVILEGES FOR ROLE pay_ledger IN SCHEMA ledger GRANT SELECT ON TABLES TO pay_recon;
ALTER DEFAULT PRIVILEGES FOR ROLE pay_query IN SCHEMA query GRANT SELECT ON TABLES TO pay_recon;
ALTER DEFAULT PRIVILEGES FOR ROLE pay_risk IN SCHEMA risk GRANT SELECT ON TABLES TO pay_recon;
ALTER DEFAULT PRIVILEGES FOR ROLE pay_spi_sim IN SCHEMA spi_sim GRANT SELECT ON TABLES TO pay_recon;
ALTER ROLE pay_recon SET default_transaction_read_only = on;
