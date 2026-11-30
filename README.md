# 📈 Bolsa de Valores — Simulador Multiplayer (Sistemas Distribuídos)

Simulador distribuído de Bolsa de Valores Multiplayer desenvolvido para a disciplina de **Sistemas Distribuídos (COMP0470)** da **Universidade Federal de Sergipe (UFS)**.

> **Documentação Técnica Completa (Revisão Parte 1 + Entrega Parte 2):** [docs/DOCUMENTACAO_TECNICA.md](docs/DOCUMENTACAO_TECNICA.md)  
> **Relatório de Testes de Carga:** [docs/RELATORIO_TESTES.md](docs/RELATORIO_TESTES.md)

---

## 🎯 Visão Geral

Múltiplos investidores humanos e agentes automatizados (IA) conectam-se simultaneamente para negociar ativos fictícios (`ORAT`, `BAC`, `LISB`). O sistema implementa:

- **Matching Engine com Prioridade Preço-Tempo (*Price-Time Priority*):** ordens limitadas de compra e venda, execução parcial e total, preço da ordem passiva (*maker*), estorno automático da melhoria de preço e prevenção de auto-negociação (*Self-Trade Prevention*).
- **Consistência Forte e Concorrência Segura:** transações ACID no PostgreSQL 15 com bloqueios pessimistas em **ordem canônica** (`Ativo` → `Carteira` → `Posição`) prevenindo *race conditions*, gasto duplo, *lost updates* e *deadlocks*.
- **Idempotência de Ordens:** deduplicação por `(usuario_id, client_order_id)` para reenvios seguros após falhas de rede.
- **Tempo Real e Reconciliação:** WebSocket autenticado com numeração monotônica (`sequencia_evento`) contra eventos fora de ordem, *backoff* exponencial na reconexão e reconciliação automática via HTTP.
- **Serviço Independente de Agentes IA e Eventos Econômicos:** 4 perfis autônomos (Conservador, Moderado, Agressivo e Market Maker) rodando em contêiner próprio via HTTP/REST e reagindo a notícias/eventos econômicos em tempo real.
- **Segurança e Observabilidade:** senhas com PBKDF2-HMAC-SHA256, tokens armazenados via hash SHA-256 com expiração e revogação, CORS explícito (sem curinga), logs estruturados em JSON com `X-Correlation-ID`, métricas em `/metrics` e trilha auditável por ordem (`ORDER_RECEIVED → ... → CLIENTS_NOTIFIED`).

---

## 🏗️ Arquitetura Distribuída (4 Contêineres)

```mermaid
flowchart LR
    U["Navegadores (Home Brokers)"] -->|"HTTP/REST & WS :5173"| FE["frontend (Nginx + React 19)"]
    FE -->|"Proxy /api e /ws"| BE["backend (FastAPI + Matching Engine :8000)"]
    AG["agents (IA + Eventos Econômicos)"] -->|"HTTP/REST"| BE
    BE -->|"ACID / SELECT FOR UPDATE"| DB[("db (PostgreSQL 15)")]
```

| Serviço | Tecnologia | Porta | Responsabilidade |
| :--- | :--- | :---: | :--- |
| `frontend` | React 19 + Vite + Nginx | `5173` | Interface Home Broker em produção + reverse proxy `/api` e `/ws` |
| `backend` | Python 3.11 + FastAPI + Uvicorn | `8000` | API REST, Matching Engine, WebSocket sequenciado, auditoria e métricas |
| `agents` | Python 3.11 + httpx | — | 4 agentes automatizados (Conservador, Moderado, Agressivo, Market Maker) e gerador de eventos econômicos |
| `db` | PostgreSQL 15 Alpine | `5432` | Persistência relacional ACID com volume `postgres_data` |

---

## 🚀 Como Executar (Tudo via Docker Compose)

### Pré-requisitos
- **Docker** e **Docker Compose** (v2+)

### 1. Clonar e subir toda a plataforma
```bash
git clone https://github.com/raissabac/Bolsa-de-Valores.git
cd Bolsa-de-Valores
docker compose up --build -d
docker compose ps
```

### 2. Acessar os serviços
- **Home Broker (Web):** http://localhost:5173
- **Swagger UI (API):** http://localhost:8000/docs
- **Healthcheck:** http://localhost:8000/health
- **Métricas (Observabilidade):** http://localhost:8000/metrics

> **Desenvolvimento local do frontend (opcional):** caso prefira rodar o Vite em modo hot-reload fora do Docker, execute `cd frontend && npm install && npm run dev` (o proxy do Vite encaminha `/api` e `/ws` para `http://localhost:8000`).

### 3. Encerrar os serviços
```bash
# Encerra preservando os dados no volume PostgreSQL:
docker compose down

# Para resetar completamente o banco de dados do zero:
docker compose down -v
```

---

## 👤 Contas de Demonstração Pré-Cadastradas

Além do cadastro livre pela interface (**Criar conta** / `POST /auth/register`), o banco inicializa com:

| Investidor | E-mail | Senha | Posição Inicial |
| :--- | :--- | :---: | :--- |
| Ana Silva | `ana@email.com` | `ana123` | R$ 10.000,00 + 10 ORAT, 20 BAC |
| Bruno Santos | `bruno@email.com` | `bruno123` | R$ 10.000,00 (sem ações) |
| Carlos Oliveira | `carlos@email.com` | `123456` | R$ 10.000,00 + 25 ORAT, 15 LISB |
| Diana Costa | `diana@email.com` | `123456` | R$ 10.000,00 + 40 BAC, 20 LISB |
| Eduardo Lima | `eduardo@email.com` | `123456` | R$ 10.000,00 + 15 ORAT, 15 BAC, 15 LISB |
| Fernanda / Gabriel / Helena | `fernanda@email.com` (etc.) | `123456` | R$ 10.000,00 (sem ações) |

---

## 🧪 Executando os Testes (Funcionais, Concorrência, Carga e Falhas)

Com os contêineres rodando (`docker compose up -d`), execute:

```bash
# 1. Testes funcionais e de concorrência (gasto duplo, idempotência, matching, WS, segurança)
pytest tests/test_functional.py tests/test_concurrency.py -v

# 2. Testes de carga (5, 20, 50 e 100 usuários simultâneos — gera docs/RELATORIO_TESTES.md)
python3 tests/load_test.py

# 3. Demonstração automatizada de tolerância a falhas controlada
python3 tests/fault_tolerance_demo.py
```

### Demonstração Manual de Falha Controlada (Apresentação)
1. **Falha dos agentes:** `docker compose stop agents` → investidores humanos continuam operando normalmente → `docker compose start agents`.
2. **Falha temporária do backend:** `docker compose stop backend` → o Home Broker exibe desconexão com *backoff* exponencial → `docker compose start backend` → o Home Broker reconecta e reconcilia todo o estado persistido no PostgreSQL automaticamente.

---

## 📂 Estrutura do Repositório

```text
Bolsa-de-Valores/
├── backend/                  # API FastAPI modular + Matching Engine
│   ├── routers/              # auth, market, portfolio, orders, events, observability
│   ├── migrations/           # Scripts SQL incrementais (Parte 1 -> Parte 2)
│   ├── matching_engine.py    # Motor Price-Time Priority com locks ordenados
│   ├── models.py             # Modelos ORM SQLAlchemy
│   ├── schemas.py            # Contratos Pydantic v2
│   ├── security.py           # PBKDF2-SHA256 + sessões SHA-256 com TTL
│   ├── observability.py      # Logs JSON + métricas + auditoria
│   └── websocket_manager.py  # Broadcast sequenciado + sessões online
├── agents/                   # Serviço containerizado de Agentes IA e Eventos Econômicos
├── frontend/                 # Home Broker React 19 + Dockerfile + Nginx
├── tests/                    # Testes funcionais, concorrência, carga e tolerância a falhas
├── docs/                     # Documentação técnica e relatório de testes
├── docker-compose.yml        # Orquestração dos 4 contêineres
└── schema.sql                # Esquema completo PostgreSQL 15 + massa inicial
```

---

## 👥 Integrantes

- **Fábio Henrique Lisboa de Souza**
- **Luan Amaro dos Santos Aragão**
- **Raíssa Cavalcante de Albuquerque Bitencurte**

**Instituição:** Universidade Federal de Sergipe (UFS) — Disciplina de Sistemas Distribuídos (Prof. Rafael Oliveira Vasconcelos)
