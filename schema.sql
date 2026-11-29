-- Schema completo do Simulador de Bolsa de Valores Multiplayer (Parte 2)
-- Compatível com PostgreSQL 15.

CREATE TABLE IF NOT EXISTS usuarios (
    id SERIAL PRIMARY KEY,
    nome VARCHAR(100) NOT NULL,
    email VARCHAR(100) NOT NULL UNIQUE,
    senha_hash VARCHAR(255) NOT NULL,
    eh_agente BOOLEAN NOT NULL DEFAULT FALSE,
    data_criacao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sessoes (
    id SERIAL PRIMARY KEY,
    usuario_id INT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    token_hash VARCHAR(64) NOT NULL UNIQUE,
    expira_em TIMESTAMP NOT NULL,
    revogada BOOLEAN NOT NULL DEFAULT FALSE,
    data_criacao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ultimo_acesso TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ativos (
    id SERIAL PRIMARY KEY,
    codigo VARCHAR(10) NOT NULL UNIQUE,
    nome_empresa VARCHAR(100) NOT NULL,
    preco_inicial DECIMAL(10, 2) NOT NULL CHECK (preco_inicial > 0),
    preco_atual DECIMAL(10, 2) NOT NULL CHECK (preco_atual > 0),
    volume_negociado BIGINT NOT NULL DEFAULT 0 CHECK (volume_negociado >= 0),
    ultima_atualizacao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS carteiras (
    id SERIAL PRIMARY KEY,
    usuario_id INT NOT NULL UNIQUE REFERENCES usuarios(id) ON DELETE CASCADE,
    saldo_disponivel DECIMAL(14, 2) NOT NULL DEFAULT 10000.00 CHECK (saldo_disponivel >= 0),
    saldo_reservado DECIMAL(14, 2) NOT NULL DEFAULT 0.00 CHECK (saldo_reservado >= 0)
);

CREATE TABLE IF NOT EXISTS posicoes (
    id SERIAL PRIMARY KEY,
    carteira_id INT NOT NULL REFERENCES carteiras(id) ON DELETE CASCADE,
    ativo_id INT NOT NULL REFERENCES ativos(id),
    quantidade INT NOT NULL DEFAULT 0 CHECK (quantidade >= 0),
    quantidade_reservada INT NOT NULL DEFAULT 0 CHECK (quantidade_reservada >= 0 AND quantidade_reservada <= quantidade),
    preco_medio DECIMAL(10, 2) NOT NULL DEFAULT 0.00 CHECK (preco_medio >= 0),
    CONSTRAINT uq_posicoes_carteira_ativo UNIQUE (carteira_id, ativo_id)
);

CREATE SEQUENCE IF NOT EXISTS ordens_sequencia_seq START 1;

CREATE TABLE IF NOT EXISTS ordens (
    id SERIAL PRIMARY KEY,
    sequencia BIGINT NOT NULL UNIQUE DEFAULT nextval('ordens_sequencia_seq'),
    usuario_id INT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    ativo_id INT NOT NULL REFERENCES ativos(id),
    tipo_operacao VARCHAR(10) NOT NULL CHECK (tipo_operacao IN ('COMPRA', 'VENDA')),
    quantidade INT NOT NULL CHECK (quantidade > 0),
    quantidade_executada INT NOT NULL DEFAULT 0 CHECK (quantidade_executada >= 0 AND quantidade_executada <= quantidade),
    preco_limite DECIMAL(10, 2) NOT NULL CHECK (preco_limite > 0),
    valor_reservado DECIMAL(14, 2) NOT NULL DEFAULT 0.00 CHECK (valor_reservado >= 0),
    status VARCHAR(30) NOT NULL DEFAULT 'ABERTA'
        CHECK (status IN ('ABERTA', 'PARCIALMENTE_EXECUTADA', 'EXECUTADA', 'CANCELADA', 'REJEITADA')),
    client_order_id VARCHAR(64),
    motivo_rejeicao VARCHAR(255),
    data_criacao TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizada_em TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_ordens_usuario_client_order
    ON ordens (usuario_id, client_order_id)
    WHERE client_order_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_ordens_book_match
    ON ordens (ativo_id, tipo_operacao, status, preco_limite, sequencia);

CREATE INDEX IF NOT EXISTS idx_ordens_usuario_data
    ON ordens (usuario_id, data_criacao DESC);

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

CREATE INDEX IF NOT EXISTS idx_negociacoes_ativo_data
    ON negociacoes (ativo_id, data_execucao DESC);

CREATE INDEX IF NOT EXISTS idx_negociacoes_participantes
    ON negociacoes (comprador_id, vendedor_id, data_execucao DESC);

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

CREATE INDEX IF NOT EXISTS idx_auditoria_ordem
    ON eventos_auditoria (ordem_id, id ASC);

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

-- ============================================================================
-- MASSA INICIAL DE DADOS (Alinhada à Seção 2.1 da Documentação Técnica)
-- ============================================================================

-- 4 investidores humanos com ações iniciais + 4 apenas com saldo inicial
-- Senhas: ana -> ana123 | bruno -> bruno123 | demais humanos -> 123456 | agentes -> agente123
INSERT INTO usuarios (nome, email, senha_hash, eh_agente) VALUES
    ('Ana Silva', 'ana@email.com', 'pbkdf2_sha256$600000$a345f3228055761cdc7385d95459b062$67e5be9fd067814830a32354908fa8edcf043bb3c1b91e95fd63d8b2b933a783', FALSE),
    ('Bruno Santos', 'bruno@email.com', 'pbkdf2_sha256$600000$729cd5475e6196caad10b5bd139c5b71$50617b20f7db9d6a2c15e1f1c54a3e434b3e30c145dc16ade2ff04da43239f71', FALSE),
    ('Carlos Oliveira', 'carlos@email.com', 'pbkdf2_sha256$600000$ae735bd08842fcad1fbba3bb1ccd37ed$8b0aff4ad0e4024139ba9e333cdd2d22800b4d4d4aae2e2a7eeced0f04188228', FALSE),
    ('Diana Costa', 'diana@email.com', 'pbkdf2_sha256$600000$85851a08b29ba365746ec9dc9fd5b806$ceda277cfcd747adf5879333d6bef3b240bbf32f3f906f99625e2f125aaff3a6', FALSE),
    ('Eduardo Lima', 'eduardo@email.com', 'pbkdf2_sha256$600000$ae7ddaf5486651906b7c1fc1fa65e98f$3b27ed0d4611f91c505942420be6fe4925406bf5516ff28516372ab0f17e706f', FALSE),
    ('Fernanda Rocha', 'fernanda@email.com', 'pbkdf2_sha256$600000$3f85789d756df34cfead059c86dc35b5$02985f62f1d39de209cf347ddbd6a44ef8b994035c08101b17bb7e11df3cd49e', FALSE),
    ('Gabriel Mendes', 'gabriel@email.com', 'pbkdf2_sha256$600000$2105f4f4d583632d2822dedc198e122a$d1300da75f54955422df074a7512a82bb84986bda2069d12b587a2f1cdeeba8b', FALSE),
    ('Helena Souza', 'helena@email.com', 'pbkdf2_sha256$600000$d3cfc9fd21b4aa6c121c6427225df06b$0d67a8141911271534dea37fa225f4f30e842db48a7a9de5eea253f698519786', FALSE),
    ('Agente Conservador', 'agente.conservador@bolsa.local', 'pbkdf2_sha256$600000$12288dca8d7ea560a511f33404e02211$a70db004ce088c1587dc66d31f3371d93e506027b06fc0fa640533c753c8dd2d', TRUE),
    ('Agente Moderado', 'agente.moderado@bolsa.local', 'pbkdf2_sha256$600000$cbe2d80be309ab6206e7d3df6836479a$80688d6dc19fefde2aed30c27509baca0ab3e333e990fa568f1ae9d202ed4c37', TRUE),
    ('Agente Agressivo', 'agente.agressivo@bolsa.local', 'pbkdf2_sha256$600000$7cb39dcf7e0af238b652347fa2e899b9$4615664740c7ae90d72c434ac4ff8db422c55a84b5b625742335aa3f1e141e33', TRUE),
    ('Agente Market Maker', 'agente.marketmaker@bolsa.local', 'pbkdf2_sha256$600000$0c3f93211f3ad4281c91c3f621ab9c89$2946a23930d8f8f826989a67ab32d8e504b61cc9b730c8775e7808fa40cf2b5e', TRUE)
ON CONFLICT (email) DO NOTHING;

INSERT INTO ativos (codigo, nome_empresa, preco_inicial, preco_atual) VALUES
    ('ORAT', 'Orama Tecnologia', 25.00, 25.00),
    ('BAC', 'Bacar Business', 20.00, 20.00),
    ('LISB', 'Lisboa Systems', 28.00, 28.00)
ON CONFLICT (codigo) DO NOTHING;

-- Carteiras iniciais: R$ 10.000,00 para humanos; R$ 25.000,00 para agentes de liquidez
INSERT INTO carteiras (usuario_id, saldo_disponivel, saldo_reservado)
SELECT u.id, CASE WHEN u.eh_agente THEN 25000.00 ELSE 10000.00 END, 0.00
FROM usuarios AS u
WHERE NOT EXISTS (
    SELECT 1 FROM carteiras AS c WHERE c.usuario_id = u.id
);

-- Posições iniciais para os 4 investidores humanos com ações (Ana, Carlos, Diana, Eduardo)
INSERT INTO posicoes (carteira_id, ativo_id, quantidade, quantidade_reservada, preco_medio)
SELECT c.id, a.id, v.qtd, 0, a.preco_inicial
FROM (VALUES
    ('ana@email.com', 'ORAT', 10),
    ('ana@email.com', 'BAC', 20),
    ('carlos@email.com', 'ORAT', 25),
    ('carlos@email.com', 'LISB', 15),
    ('diana@email.com', 'BAC', 40),
    ('diana@email.com', 'LISB', 20),
    ('eduardo@email.com', 'ORAT', 15),
    ('eduardo@email.com', 'BAC', 15),
    ('eduardo@email.com', 'LISB', 15),
    -- Posições iniciais dos agentes automatizados para garantir liquidez nos 3 ativos
    ('agente.conservador@bolsa.local', 'ORAT', 80),
    ('agente.conservador@bolsa.local', 'BAC', 80),
    ('agente.conservador@bolsa.local', 'LISB', 80),
    ('agente.moderado@bolsa.local', 'ORAT', 100),
    ('agente.moderado@bolsa.local', 'BAC', 100),
    ('agente.moderado@bolsa.local', 'LISB', 100),
    ('agente.agressivo@bolsa.local', 'ORAT', 120),
    ('agente.agressivo@bolsa.local', 'BAC', 120),
    ('agente.agressivo@bolsa.local', 'LISB', 120),
    ('agente.marketmaker@bolsa.local', 'ORAT', 300),
    ('agente.marketmaker@bolsa.local', 'BAC', 300),
    ('agente.marketmaker@bolsa.local', 'LISB', 300)
) AS v(email, codigo, qtd)
JOIN usuarios AS u ON u.email = v.email
JOIN carteiras AS c ON c.usuario_id = u.id
JOIN ativos AS a ON a.codigo = v.codigo
ON CONFLICT (carteira_id, ativo_id) DO NOTHING;
