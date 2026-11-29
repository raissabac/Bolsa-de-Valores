-- Migração idempotente da Parte 1 para a Parte 2
-- Pode ser executada sobre um banco PostgreSQL já inicializado na Parte 1.
BEGIN;

ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS eh_agente BOOLEAN NOT NULL DEFAULT FALSE;

-- Atualiza tabela de sessões para armazenar hash SHA-256 do token e expiração
ALTER TABLE sessoes ADD COLUMN IF NOT EXISTS token_hash VARCHAR(64);
ALTER TABLE sessoes ADD COLUMN IF NOT EXISTS expira_em TIMESTAMP NOT NULL DEFAULT (CURRENT_TIMESTAMP + INTERVAL '24 hours');
ALTER TABLE sessoes ADD COLUMN IF NOT EXISTS revogada BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE sessoes ADD COLUMN IF NOT EXISTS ultimo_acesso TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'sessoes' AND column_name = 'token_sessao'
    ) THEN
        DELETE FROM sessoes;
        ALTER TABLE sessoes DROP COLUMN token_sessao;
    END IF;
END $$;

ALTER TABLE sessoes ALTER COLUMN token_hash SET NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_sessoes_token_hash ON sessoes (token_hash);

-- Atualiza ativos com preço atual e volume
ALTER TABLE ativos ADD COLUMN IF NOT EXISTS preco_atual DECIMAL(10, 2);
UPDATE ativos SET preco_atual = preco_inicial WHERE preco_atual IS NULL;
ALTER TABLE ativos ALTER COLUMN preco_atual SET NOT NULL;
ALTER TABLE ativos ADD COLUMN IF NOT EXISTS volume_negociado BIGINT NOT NULL DEFAULT 0;
ALTER TABLE ativos ADD COLUMN IF NOT EXISTS ultima_atualizacao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP;

-- Atualiza carteiras com reserva de saldo e unicidade por usuário
ALTER TABLE carteiras ADD COLUMN IF NOT EXISTS saldo_reservado DECIMAL(14, 2) NOT NULL DEFAULT 0.00;
CREATE UNIQUE INDEX IF NOT EXISTS uq_carteiras_usuario_id ON carteiras (usuario_id);

-- Atualiza posições com quantidade reservada e unicidade por carteira/ativo
ALTER TABLE posicoes ADD COLUMN IF NOT EXISTS quantidade_reservada INT NOT NULL DEFAULT 0;
CREATE UNIQUE INDEX IF NOT EXISTS uq_posicoes_carteira_ativo_idx ON posicoes (carteira_id, ativo_id);

-- Atualiza ordens para suportar sequência autoritativa, execução parcial, reserva e idempotência
CREATE SEQUENCE IF NOT EXISTS ordens_sequencia_seq START 1;
ALTER TABLE ordens ADD COLUMN IF NOT EXISTS sequencia BIGINT DEFAULT nextval('ordens_sequencia_seq');
UPDATE ordens SET sequencia = nextval('ordens_sequencia_seq') WHERE sequencia IS NULL;
ALTER TABLE ordens ALTER COLUMN sequencia SET NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_ordens_sequencia ON ordens (sequencia);

ALTER TABLE ordens ADD COLUMN IF NOT EXISTS quantidade_executada INT NOT NULL DEFAULT 0;
ALTER TABLE ordens ADD COLUMN IF NOT EXISTS valor_reservado DECIMAL(14, 2) NOT NULL DEFAULT 0.00;
ALTER TABLE ordens ADD COLUMN IF NOT EXISTS client_order_id VARCHAR(64);
ALTER TABLE ordens ADD COLUMN IF NOT EXISTS motivo_rejeicao VARCHAR(255);
ALTER TABLE ordens ADD COLUMN IF NOT EXISTS atualizada_em TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP;

UPDATE ordens SET status = 'ABERTA' WHERE status = 'REGISTRADA';

CREATE UNIQUE INDEX IF NOT EXISTS uq_ordens_usuario_client_order
    ON ordens (usuario_id, client_order_id)
    WHERE client_order_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_ordens_book_match
    ON ordens (ativo_id, tipo_operacao, status, preco_limite, sequencia);

-- Cria tabelas de negociações, auditoria e eventos econômicos
CREATE TABLE IF NOT EXISTS negociacoes (
    id SERIAL PRIMARY KEY,
    ordem_compra_id INT NOT NULL REFERENCES ordens(id),
    ordem_venda_id INT NOT NULL REFERENCES ordens(id),
    comprador_id INT NOT NULL REFERENCES usuarios(id),
    vendedor_id INT NOT NULL REFERENCES usuarios(id),
    ativo_id INT NOT NULL REFERENCES ativos(id),
    quantidade INT NOT NULL CHECK (quantidade > 0),
    preco_execucao DECIMAL(10, 2) NOT NULL CHECK (preco_execucao > 0),
    valor_total DECIMAL(14, 2) NOT NULL CHECK (valor_total > 0),
    data_execucao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS eventos_auditoria (
    id SERIAL PRIMARY KEY,
    correlation_id VARCHAR(64) NOT NULL,
    ordem_id INT REFERENCES ordens(id) ON DELETE SET NULL,
    negociacao_id INT REFERENCES negociacoes(id) ON DELETE SET NULL,
    usuario_id INT REFERENCES usuarios(id) ON DELETE SET NULL,
    tipo_evento VARCHAR(50) NOT NULL,
    detalhes TEXT,
    data_criacao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS eventos_economicos (
    id SERIAL PRIMARY KEY,
    ativo_id INT REFERENCES ativos(id) ON DELETE SET NULL,
    titulo VARCHAR(140) NOT NULL,
    descricao TEXT NOT NULL,
    impacto VARCHAR(20) NOT NULL CHECK (impacto IN ('POSITIVO', 'NEGATIVO', 'NEUTRO')),
    intensidade DECIMAL(4, 2) NOT NULL DEFAULT 0.03 CHECK (intensidade >= 0 AND intensidade <= 0.50),
    origem VARCHAR(40) NOT NULL DEFAULT 'SIMULADOR',
    data_criacao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMIT;
