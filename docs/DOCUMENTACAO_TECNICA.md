# SIMULADOR DE BOLSA DE VALORES MULTIPLAYER

**UNIVERSIDADE FEDERAL DE SERGIPE — DEPARTAMENTO DE COMPUTAÇÃO**  
**DISCIPLINA:** Sistemas Distribuídos (COMP0470)  
**PROFESSOR:** Rafael Oliveira Vasconcelos  
**INTEGRANTES:** Fábio Henrique Lisboa de Souza, Luan Amaro dos Santos Aragão, Raíssa Cavalcante de Albuquerque Bitencurte  
**REPOSITÓRIO:** https://github.com/raissabac/Bolsa-de-Valores  
**VERSÃO DO DOCUMENTO:** 2.0 — Revisão da Parte 1 e Especificação/Entrega Final da Parte 2  
**DATA:** 30/11/2026

---

## Sumário de Revisões da Parte 1 para a Parte 2

Antes da implementação da segunda etapa, o documento original da Parte 1 (v0.1) foi auditado em relação ao enunciado oficial da disciplina e ao estado real do repositório. A tabela abaixo registra cada ajuste realizado e sua justificativa técnica:

| Seção Original | Ponto Identificado na Revisão (v0.1) | Alteração Aplicada (v2.0) | Justificativa |
| :--- | :--- | :--- | :--- |
| **Seção 2.1** (Ativos e participantes) | Documentava 3–4 jogadores com ações e 4 sem ações, mas `schema.sql` possuía apenas 2 contas (`ana` e `bruno`), e `mockData.js` exibia dados divergentes (`Lula Silva`, `AMAR(o)`). Não havia cadastro de novos usuários. | Padronizada massa inicial com 4 investidores humanos com ações (`ana`, `carlos`, `diana`, `eduardo`), 4 sem ações (`bruno`, `fernanda`, `gabriel`, `helena`) e 4 agentes automatizados com liquidez nos 3 ativos (`ORAT`, `BAC`, `LISB`), além de `POST /auth/register`. | Garante alinhamento com o escopo definido, liquidez real nos 3 ativos desde a inicialização e atendimento ao requisito 7.4 (cadastro/login). |
| **Seção 2.2** (Regras de negociação) | Não especificava política para auto-casamento (*Self-Trade Prevention*) nem o estorno explícito da diferença de preço em execuções com melhoria de preço. | Adicionadas regras explícitas: (1) estorno imediato de `(preco_limite - preco_execucao) * qtd` para o comprador quando o trade ocorre abaixo do limite; (2) prevenção de *self-trade* (ordem que cruzaria oferta aberta do próprio investidor é rejeitada); (3) cancelamento de ordem aberta/parcial com liberação atômica de reservas. | Evita bloqueio permanente de saldo, impede manipulação de preço/volume por auto-negociação e mantém o livro de ofertas livre de cruzamentos inválidos. |
| **Seção 4.1 e 11.1** (Arquitetura e contêineres) | Adotava monólito único com frontend fora do Docker Compose (`db` e `backend` apenas). | Evoluída para arquitetura distribuída de **4 serviços containerizados** (`frontend` Nginx+React, `backend` API + Matching Engine modularizado, `agents` serviço autônomo de IA/eventos econômicos e `db` PostgreSQL 15), todos orquestrados em `docker-compose.yml` com políticas `restart: unless-stopped` e `healthcheck`. | Atende aos requisitos 7.1 (serviços distribuídos), R15 (todos os componentes em contêineres) e viabiliza demonstrações reais de falha isolada por serviço (Seção 15). |
| **Seção 5** (Tecnologias) | Descrevia React como *"ferramentas nativas da web; menor dependência de frameworks"* e na Seção 15 falava em *"frontend web sem framework obrigatório"*. | Corrigida a justificativa para **React 19 + Vite + Nginx**, explicando o valor da componentização reativa para atualização de livro de ofertas, carteira e eventos WebSocket em tempo real. | Elimina imprecisão conceitual identificada na revisão da documentação. |
| **Seção 7.1** (Modelo de dados) | Tabela `ordens` usava status `REGISTRADA` sem `quantidade_executada`, sem `client_order_id`, sem `sequencia` autoritativa e sem reserva persistente em `carteiras`/`posicoes`. Faltavam tabelas `negociacoes`, `eventos_auditoria` e `eventos_economicos`, além de restrições `UNIQUE`/`CHECK`. | Esquema completo atualizado (`schema.sql` + migração `002_parte2_matching_and_audit.sql`) com `saldo_reservado`, `quantidade_reservada`, `preco_atual`, `volume_negociado`, `token_hash` + `expira_em` em `sessoes`, `sequencia`, `client_order_id`, tabelas `negociacoes`, `eventos_auditoria` e `eventos_economicos`, e restrições `UNIQUE`/`CHECK`. | Garante integridade no próprio SGBD, suporte a execuções parciais, idempotência, auditoria ponta a ponta e segurança de sessão. |
| **Seção 8.2** (Concorrência e ordenação) | Mencionava `SELECT ... FOR UPDATE` como plano futuro sem detalhar prevenção de *deadlocks* ou ordenação de eventos WebSocket. | Especificada e implementada aquisição de locks em **ordem canônica** (`Ativo` -> `Carteiras` ordenadas por `id ASC` -> `Posicoes` ordenadas), `sequencia` monotônica de ordens no servidor, `client_order_id` idempotente e `sequencia_evento` crescente no WebSocket. | Elimina *race conditions*, *lost updates*, *double spending*, *deadlocks* entre transações cruzadas e aplicação de eventos fora de ordem no cliente. |
| **Seção 9.2** (Segurança e CORS) | Continha contradição interna: um parágrafo afirmava CORS restrito sem curinga, enquanto outro afirmava CORS aberto (e o código tinha `allow_origins=["*"]`). Tokens eram salvos em texto puro sem expiração e WebSocket não autenticava usuários. | Removida a contradição; CORS configurado por lista explícita via variável `CORS_ORIGINS` (sem curinga); tokens armazenados como hash SHA-256 com TTL (`expira_em`) e revogação; WebSocket autenticado via token de sessão com rastreamento de investidores conectados. | Corrige vulnerabilidade de segurança e alinha documentação com implementação real. |
| **Seção 5.1 / 5.2 / 9 do Enunciado** (Home Broker e Eventos Econômicos) | Home Broker da Parte 1 não exibia lucro/prejuízo, variação %, volume, livro de ofertas Bid/Ask, histórico de negociações, cancelamento, ranking ou eventos econômicos. | Implementados integralmente no backend e no Home Broker React, incluindo reconexão WebSocket com *backoff* exponencial e reconciliação automática via HTTP. | Garante atendimento completo aos requisitos obrigatórios R1–R15 e diferenciais do enunciado. |

---

## 1. Introdução e Objetivos

### 1.1 Contextualização
O projeto consiste em um **Simulador de Bolsa de Valores Multiplayer**, no qual diversos investidores humanos e agentes automatizados participam simultaneamente de um mercado financeiro virtual. O domínio financeiro atua como cenário prático para explorar problemas clássicos de Sistemas Distribuídos: comunicação em rede, concorrência, consistência transacional, ordenação de eventos, sincronização de estado em tempo real, persistência, tolerância a falhas, segurança, escalabilidade e observabilidade.

### 1.2 Objetivos
- **Geral:** Construir uma plataforma distribuída, executável integralmente via contêineres Docker, capaz de receber ordens simultâneas de múltiplos clientes, casar ofertas por prioridade de preço e tempo, liquidar operações atomicamente, propagar atualizações em tempo real e resistir a falhas controladas.
- **Parte 1 (Concluída e Revisada):** Definição de regras de mercado, arquitetura inicial, autenticação, Home Broker básico e comunicação REST + WebSocket.
- **Parte 2 (Entrega Final):** Matching Engine completo com reserva/estorno atômico de recursos, livro de ofertas público em tempo real, carteira com preço médio e lucro/prejuízo, serviço independente de agentes automatizados (IA) e eventos econômicos, segurança reforçada, observabilidade estruturada, tolerância a falhas com reconciliação e bateria completa de testes (funcionais, concorrência, carga com 5/20/50/100 usuários e falha controlada).

---

## 2. Regras e Modelo do Mercado

### 2.1 Ativos e Participantes
O mercado disponibiliza três ativos fictícios com preços iniciais de referência:

| Código | Empresa Fictícia | Preço Inicial |
| :---: | :--- | :---: |
| **ORAT** | Orama Tecnologia | R$ 25,00 |
| **BAC** | Bacar Business | R$ 20,00 |
| **LISB** | Lisboa Systems | R$ 28,00 |

Cada investidor inicia com **R$ 10.000,00** virtuais em saldo disponível. Novos investidores podem se cadastrar dinamicamente pela rota `POST /auth/register` (ou pela tela de login do Home Broker), recebendo automaticamente carteira inicial de R$ 10.000,00.

Para viabilizar negociações imediatas e testes reproduzíveis, a base inicial (`schema.sql`) inclui:
- **4 investidores humanos com ações iniciais** (`ana@email.com`, `carlos@email.com`, `diana@email.com`, `eduardo@email.com`), com posições distribuídas em `ORAT`, `BAC` e `LISB`;
- **4 investidores humanos apenas com saldo inicial** (`bruno@email.com`, `fernanda@email.com`, `gabriel@email.com`, `helena@email.com`);
- **4 investidores automatizados (agentes IA)** com contas dedicadas e posições iniciais nos 3 ativos para prover liquidez contínua no livro de ofertas.

### 2.2 Regras de Negociação
O mercado opera com **ordens limitadas** de `COMPRA` e `VENDA`, obedecendo às regras abaixo:

1. **Ordens de compra:** informam ativo, quantidade inteira positiva e preço máximo aceito por ação.
2. **Ordens de venda:** informam ativo, quantidade inteira positiva e preço mínimo aceito por ação.
3. **Validação estrita:** preços devem ser positivos com no máximo duas casas decimais (`Decimal`, `> 0`); quantidades devem ser inteiras positivas (`> 0`). Compras exigem `saldo_disponivel >= quantidade * preco_limite`; vendas exigem `(quantidade_total - quantidade_reservada) >= quantidade`.
4. **Prioridade Preço-Tempo (*Price-Time Priority*):**
   - **Compra (Bids):** maior `preco_limite` primeiro; em caso de empate, menor `sequencia` autoritativa atribuída pelo servidor.
   - **Venda (Asks):** menor `preco_limite` primeiro; em caso de empate, menor `sequencia` autoritativa atribuída pelo servidor.
5. **Compatibilidade:** ocorre casamento (*match*) quando `preco_limite_compra >= preco_limite_venda` para o mesmo ativo.
6. **Preço de execução:** utiliza-se o preço da ordem passiva (*maker*), ou seja, a ordem que já estava registrada no livro de ofertas.
7. **Execução parcial:** se as quantidades divergirem, executa-se `min(qtd_restante_compra, qtd_restante_venda)`. A parcela não atendida permanece aberta no livro com estado `PARCIALMENTE_EXECUTADA` até ser completada ou cancelada.
8. **Reserva e estorno de recursos:**
   - Ao registrar compra, o valor máximo (`quantidade * preco_limite`) é transferido de `saldo_disponivel` para `saldo_reservado`.
   - Ao executar compra por preço inferior ao limite (`preco_execucao < preco_limite`), apenas `qtd_trade * preco_execucao` é debitado para o vendedor; a economia `(preco_limite - preco_execucao) * qtd_trade` é imediatamente devolvida de `saldo_reservado` para `saldo_disponivel`.
   - Ao registrar venda, a quantidade ofertada é adicionada a `quantidade_reservada` na posição do investidor. Ao executar, ambas `quantidade` e `quantidade_reservada` são reduzidas, e o valor `qtd_trade * preco_execucao` é creditado em `saldo_disponivel` do vendedor.
   - Ao cancelar uma ordem (`ABERTA` ou `PARCIALMENTE_EXECUTADA`), exatamente a reserva restante é devolvida ao disponível.
9. **Prevenção de Auto-Negociação (*Self-Trade Prevention*):** uma ordem que cruzaria uma oferta aberta do próprio investidor é rejeitada antes de alterar o livro, evitando manipulação artificial de preço/volume e mantendo o livro sem cruzamento interno.
10. **Atualização do mercado e preço médio:** cada negociação atualiza `ativos.preco_atual` para `preco_execucao`, soma `quantidade` a `ativos.volume_negociado` e recalcula o `preco_medio` ponderado da posição do comprador:  
    $$\text{preco\_medio}_{\text{novo}} = \frac{(\text{qtd}_{\text{ant}} \times \text{pm}_{\text{ant}}) + (\text{qtd}_{\text{trade}} \times \text{preco}_{\text{exec}})}{\text{qtd}_{\text{ant}} + \text{qtd}_{\text{trade}}}$$

### 2.3 Exemplo Completo de Liquidação
1. Ana possui 10 `ORAT` (preço médio R$ 25,00) e envia venda de 10 `ORAT` a R$ 25,00 -> `quantidade_reservada` passa para 10; ordem fica `ABERTA`.
2. Bruno (saldo R$ 10.000,00) envia compra de 6 `ORAT` a R$ 27,00 -> reserva inicial de `6 × 27,00 = R$ 162,00` (`saldo_disponivel = R$ 9.838,00`, `saldo_reservado = R$ 162,00`).
3. O Matching Engine casa 6 ações ao preço da ordem passiva (Ana): **R$ 25,00**, totalizando **R$ 150,00**.
4. Liquidação atômica:
   - Bruno recebe 6 `ORAT` a preço médio R$ 25,00; `saldo_reservado` reduz R$ 162,00 para R$ 0,00 e a diferença de **R$ 12,00** retorna para `saldo_disponivel` (saldo final: **R$ 9.850,00**); ordem de Bruno muda para `EXECUTADA`.
   - Ana recebe **R$ 150,00** em `saldo_disponivel` (R$ 10.150,00), passa a ter 4 `ORAT` (4 reservadas); sua ordem muda para `PARCIALMENTE_EXECUTADA` (`quantidade_executada = 6`).
   - `ORAT` atualiza `preco_atual = R$ 25,00` e `volume_negociado += 6`.

---

## 3. Arquitetura Distribuída

### 3.1 Visão Geral e Evolução Arquitetural
Na Parte 1, o sistema operava como protótipo monolítico com o frontend fora de contêineres. Para a Parte 2, o sistema foi estruturado em **quatro serviços containerizados e desacoplados** orquestrados via Docker Compose:

1. **Frontend (`frontend` — React 19 + Vite + Nginx):** interface web Home Broker empacotada em produção e servida por Nginx, que também atua como *reverse proxy* para `/api/*` (HTTP/REST) e `/ws` (WebSocket).
2. **Backend Core (`backend` — Python 3.11 + FastAPI + Uvicorn):** núcleo autoritativo do mercado, modularizado internamente em camadas (`routers/`, `matching_engine.py`, `websocket_manager.py`, `security.py`, `observability.py`, `models.py`, `schemas.py`). Responsável por autenticação, validação, livro de ofertas, Matching Engine, eventos econômicos, auditoria, métricas e sincronização WebSocket.
3. **Serviço de Agentes Automatizados (`agents` — Python 3.11 + httpx):** processo independente em contêiner próprio executando múltiplos agentes IA com perfis distintos (Conservador, Moderado, Agressivo e Market Maker) e o gerador periódico de eventos econômicos. Os agentes autenticam-se e enviam ordens exclusivamente via rede (HTTP/REST) para o `backend`, comportando-se como clientes distribuídos reais.
4. **Banco de Dados (`db` — PostgreSQL 15 Alpine):** armazenamento relacional persistente com transações ACID, controle de concorrência pessimista (`SELECT ... FOR UPDATE`), restrições de integridade e volume persistente `postgres_data`.

### 3.2 Diagrama de Arquitetura e Componentes

```mermaid
flowchart LR
    subgraph Clients["Clientes Web (Navegadores)"]
        U1["Investidor 1 (Home Broker)"]
        U2["Investidor N (Home Broker)"]
    end

    subgraph Docker["Rede Docker (bolsa_net)"]
        FE["Container: frontend\n(Nginx + React Build)\n:5173 -> :80"]

        subgraph BE["Container: backend (FastAPI + Uvicorn :8000)"]
            API["Routers REST\n(auth, market, portfolio,\norders, events, metrics)"]
            ME["Matching Engine\n(Price-Time Priority +\nLocks Ordenados)"]
            WS["WebSocket Manager\n(Sessões Online +\nBroadcast Sequenciado)"]
            OBS["Observabilidade\n(Logs JSON + Métricas\n+ Auditoria)"]
        end

        AG["Container: agents\n(IA Baseada em Regras +\nEventos Econômicos)"]

        DB[("Container: db\nPostgreSQL 15\nVolume: postgres_data")]
    end

    U1 -->|"HTTP/REST & WS"| FE
    U2 -->|"HTTP/REST & WS"| FE
    FE -->|"Proxy /api & /ws"| API
    FE -->|"Proxy /ws"| WS
    AG -->|"HTTP/REST (Bearer Token)"| API
    API --> ME
    API --> OBS
    ME --> WS
    ME --> OBS
    ME -->|"Transações ACID\nSELECT FOR UPDATE"| DB
    API -->|"SQLAlchemy Pool"| DB
```

### 3.3 Diagrama de Sequência — Processamento de Ordem e Fluxo Observável

```mermaid
sequenceDiagram
    actor C1 as Investidor (Home Broker)
    participant API as Backend FastAPI
    participant ME as Matching Engine
    participant DB as PostgreSQL 15
    participant WS as WebSocket Manager
    actor C2 as Outros Clientes

    C1->>API: POST /ordens (Bearer Token + client_order_id)
    API->>DB: Valida sessão (SHA-256) e checa idempotência (client_order_id)
    API->>ME: processar_ordem(correlation_id)
    Note over ME: Evento: ORDER_RECEIVED
    ME->>DB: BEGIN TRANSACTION
    ME->>DB: SELECT ativos ... FOR UPDATE (serialização por ativo)
    ME->>DB: Valida saldo/posição e Self-Trade Prevention
    Note over ME: Evento: ORDER_VALIDATED
    ME->>DB: Reserva saldo/ações + INSERT ordem (sequencia)
    Note over ME: Evento: ORDER_BOOK_INSERTED
    loop Enquanto houver oferta compatível (Price-Time)
        Note over ME: Evento: MATCH_FOUND
        ME->>DB: Lock carteiras/posições em ordem crescente de ID
        ME->>DB: INSERT negociacoes + liquida saldos/estorno/preço médio
        Note over ME: Eventos: TRADE_EXECUTED, PORTFOLIO_UPDATED
    end
    ME->>DB: Atualiza ativo (preco_atual, volume) + INSERT eventos_auditoria
    ME->>DB: COMMIT
    API->>WS: Publica eventos com sequencia_evento monotônica
    WS-->>C1: Atualização de livro, trade e carteira privada
    WS-->>C2: Broadcast de mercado (ORDER_BOOK_UPDATED / TRADE_EXECUTED)
    Note over WS: Evento: CLIENTS_NOTIFIED
    API-->>C1: 201 Created (ordem + negociações executadas)
```

---

## 4. Tecnologias e Justificativas

| Camada | Tecnologia | Justificativa Técnica |
| :--- | :--- | :--- |
| **Frontend** | React 19 + Vite + Nginx | Componentização reativa eficiente para atualizar livro de ofertas, carteira, gráficos/variações e eventos WebSocket sem recarregar a página; Nginx serve o bundle estático e faz proxy reverso para `/api` e `/ws`. |
| **Backend** | Python 3.11 + FastAPI + Uvicorn | Suporte nativo a REST e WebSocket assíncrono, validação rigorosa via Pydantic v2 (incluindo `Decimal`), injeção de dependências para autenticação e documentação OpenAPI automática em `/docs`. |
| **Persistência** | PostgreSQL 15 Alpine + SQLAlchemy 2 | Transações ACID reais, integridade referencial, restrições `CHECK`/`UNIQUE` e bloqueios pessimistas em nível de linha (`SELECT ... FOR UPDATE`) indispensáveis para evitar gasto duplo e condições de corrida. |
| **Agentes IA** | Python 3.11 + httpx (serviço separado) | Executa em contêiner independente comunicando-se via rede HTTP, simulando carga real de múltiplos investidores com estratégias baseadas em regras. |
| **Observabilidade** | Logging JSON + `psutil` + Auditoria SQL | Rastreamento completo por `correlation_id`, exposição de métricas de latência/throughput/CPU/memória em `/metrics` e trilha auditável de cada ordem no banco. |
| **Contêineres** | Docker + Docker Compose | Empacotamento reprodutível dos 4 serviços com `healthcheck`, `depends_on` e `restart: unless-stopped`, permitindo subir todo o ambiente com um único comando. |

---

## 5. Protocolos e Contratos de Comunicação

### 5.1 Protocolos
- **HTTP/REST (TCP):** usado para comandos e consultas com resposta determinística (cadastro, login, logout, envio/cancelamento de ordens, consulta de carteira, livro de ofertas, histórico, ranking, eventos econômicos, métricas e rastreamento).
- **WebSocket (TCP):** canal persistente bidirecional (`/ws?token=<token>`) para propagação de eventos em tempo real iniciados pelo servidor:
  - `NOVA_ORDEM` / `ORDER_BOOK_UPDATED`
  - `ORDEM_CANCELADA`
  - `TRADE_EXECUTED`
  - `MARKET_UPDATED`
  - `PORTFOLIO_UPDATED` (enviado diretamente aos investidores afetados pelo trade)
  - `ECONOMIC_EVENT`
  - `ONLINE_USERS_UPDATED`

Cada mensagem WebSocket carrega um campo `sequencia_evento` inteiro estritamente crescente gerado pelo servidor, permitindo ao frontend descartar eventos fora de ordem ou duplicados.

### 5.2 Principais Endpoints da API

| Método | Endpoint | Autenticação | Descrição |
| :---: | :--- | :---: | :--- |
| `GET` | `/health` | Pública | Verifica disponibilidade da API e conectividade com o PostgreSQL. |
| `POST` | `/auth/register` | Pública | Cadastra novo investidor e cria carteira com R$ 10.000,00. |
| `POST` | `/auth/login` | Pública | Autentica credenciais (PBKDF2-SHA256) e emite token Bearer com expiração. |
| `POST` | `/auth/logout` | Bearer | Revoga a sessão atual no banco de dados. |
| `GET` | `/auth/me` | Bearer | Valida sessão ativa e retorna dados do investidor (usado na reconexão). |
| `GET` | `/ativos` | Pública | Lista ativos com `preco_inicial`, `preco_atual`, `variacao_percentual`, `volume_negociado`, `melhor_compra` e `melhor_venda`. |
| `GET` | `/livro-ofertas` | Pública | Retorna o livro de ofertas agrupado/ordenado (Bids desc, Asks asc), filtrável por `?ativo_codigo=`. |
| `GET` | `/carteira` | Bearer | Retorna `saldo_disponivel`, `saldo_reservado`, `patrimonio_total`, `lucro_prejuizo_total`, `rentabilidade_percentual` e posições detalhadas. |
| `POST` | `/ordens` | Bearer | Valida, reserva recursos, executa o Matching Engine e retorna ordem + trades; suporta `client_order_id` idempotente. |
| `DELETE` | `/ordens/{ordem_id}` | Bearer | Cancela ordem `ABERTA` ou `PARCIALMENTE_EXECUTADA` do próprio usuário e devolve reserva restante. |
| `GET` | `/ordens/abertas` | Pública | Lista ordens abertas/parcialmente executadas do mercado. |
| `GET` | `/ordens/minhas` | Bearer | Histórico completo de ordens do investidor autenticado. |
| `GET` | `/ordens/{ordem_id}` | Bearer | Consulta status detalhado de uma ordem pertencente ao investidor. |
| `GET` | `/ordens/{ordem_id}/rastreamento` | Bearer | Retorna a trilha completa de observabilidade (`ORDER_RECEIVED -> ... -> CLIENTS_NOTIFIED`). |
| `GET` | `/negociacoes` | Pública | Histórico recente de negociações executadas no mercado. |
| `GET` | `/negociacoes/minhas` | Bearer | Histórico de negociações em que o investidor foi comprador ou vendedor. |
| `GET` | `/ranking` | Pública | Ranking dos investidores por patrimônio total e rentabilidade. |
| `GET` | `/eventos-economicos` | Pública | Lista eventos econômicos recentes do mercado. |
| `POST` | `/eventos-economicos` | Bearer | Dispara evento econômico (global ou por ativo), persiste e propaga por WebSocket para clientes e agentes. |
| `GET` | `/mercado/online` | Pública | Quantidade e identificação dos investidores atualmente conectados via WebSocket. |
| `GET` | `/metrics` | Pública | Métricas de desempenho, latência (p50/p95/p99), throughput, CPU, memória e status do banco. |

---

## 6. Modelo de Dados e Persistência

### 6.1 Diagrama Entidade-Relacionamento (DER)

```mermaid
erDiagram
    USUARIOS ||--o{ SESSOES : possui
    USUARIOS ||--|| CARTEIRAS : detem
    USUARIOS ||--o{ ORDENS : envia
    CARTEIRAS ||--o{ POSICOES : contem
    ATIVOS ||--o{ POSICOES : compoe
    ATIVOS ||--o{ ORDENS : referencia
    ATIVOS ||--o{ NEGOCIACOES : negociado_em
    ORDENS ||--o{ NEGOCIACOES : ordem_compra
    ORDENS ||--o{ NEGOCIACOES : ordem_venda
    ORDENS ||--o{ EVENTOS_AUDITORIA : rastreia
    NEGOCIACOES ||--o{ EVENTOS_AUDITORIA : registra
    ATIVOS ||--o{ EVENTOS_ECONOMICOS : impacta

    USUARIOS {
        int id PK
        varchar nome
        varchar email UK
        varchar senha_hash
        boolean eh_agente
        timestamp data_criacao
    }
    SESSOES {
        int id PK
        int usuario_id FK
        varchar token_hash UK
        timestamp expira_em
        boolean revogada
        timestamp data_criacao
    }
    ATIVOS {
        int id PK
        varchar codigo UK
        varchar nome_empresa
        decimal preco_inicial
        decimal preco_atual
        bigint volume_negociado
    }
    CARTEIRAS {
        int id PK
        int usuario_id FK, UK
        decimal saldo_disponivel
        decimal saldo_reservado
    }
    POSICOES {
        int id PK
        int carteira_id FK
        int ativo_id FK
        int quantidade
        int quantidade_reservada
        decimal preco_medio
    }
    ORDENS {
        int id PK
        bigint sequencia UK
        int usuario_id FK
        int ativo_id FK
        varchar tipo_operacao
        int quantidade
        int quantidade_executada
        decimal preco_limite
        decimal valor_reservado
        varchar status
        varchar client_order_id
        timestamp data_criacao
    }
    NEGOCIACOES {
        int id PK
        int ordem_compra_id FK
        int ordem_venda_id FK
        int comprador_id FK
        int vendedor_id FK
        int ativo_id FK
        int quantidade
        decimal preco_execucao
        decimal valor_total
        timestamp data_execucao
    }
    EVENTOS_AUDITORIA {
        int id PK
        varchar correlation_id
        int ordem_id FK
        int negociacao_id FK
        int usuario_id FK
        varchar tipo_evento
        text detalhes
        timestamp data_criacao
    }
    EVENTOS_ECONOMICOS {
        int id PK
        int ativo_id FK
        varchar titulo
        text descricao
        varchar impacto
        decimal intensidade
        timestamp data_criacao
    }
```

### 6.2 Integridade e Migrações
- Restrições de unicidade no banco: `usuarios(email)`, `ativos(codigo)`, `carteiras(usuario_id)`, `posicoes(carteira_id, ativo_id)`, `ordens(usuario_id, client_order_id)` (parcial para `client_order_id IS NOT NULL`).
- Restrições `CHECK`: `saldo_disponivel >= 0`, `saldo_reservado >= 0`, `quantidade >= 0`, `quantidade_reservada >= 0`, `quantidade_reservada <= quantidade`, `preco_limite > 0`, `quantidade_executada <= quantidade`.
- O esquema inicial está em [schema.sql](file:///home/raiz/GitHub/Bolsa-de-Valores/schema.sql), e a evolução incremental sobre bancos já existentes da Parte 1 está em [002_parte2_matching_and_audit.sql](file:///home/raiz/GitHub/Bolsa-de-Valores/backend/migrations/002_parte2_matching_and_audit.sql).

---

## 7. Consistência, Concorrência e Ordenação

### 7.1 Modelo de Consistência Híbrido
O sistema adota **dois modelos de consistência explicitamente separados**, conforme a criticidade de cada dado:

1. **Consistência Forte (Linearizabilidade por Ativo / ACID) no Núcleo Transacional:**
   - Aplicada a reservas de saldo/ações, inserção no livro de ofertas, casamento de ordens, liquidação financeira e cancelamentos.
   - Implementada via transações do PostgreSQL combinadas com bloqueio pessimista (`SELECT ... FOR UPDATE`).
   - **Serialização por ativo:** toda operação que modifica o livro de ofertas de um ativo adquire primeiro o lock sobre a linha correspondente em `ativos` (`SELECT ... FROM ativos WHERE id = :id FOR UPDATE`). Isso serializa o matching por ativo de maneira segura, permitindo inclusive escalar horizontalmente o backend sem perder a ordem total de execução daquele ativo.
   - **Prevenção de Deadlocks:** ao liquidar um trade entre dois investidores, o Matching Engine sempre bloqueia as linhas de `carteiras` e `posicoes` em **ordem crescente de chave primária (`id ASC`)**, eliminando ciclos de espera (condição de espera circular de Coffman).
2. **Consistência Eventual com Reconciliação na Visualização do Home Broker:**
   - As atualizações de mercado são propagadas assincronamente por WebSocket após o `COMMIT` no banco de dados.
   - Cada evento recebe `sequencia_evento` crescente; o cliente descarta eventos com sequência inferior à última processada (mitigando eventos fora de ordem).
   - Em caso de desconexão, perda de pacotes ou reconexão, o Home Broker dispara automaticamente uma **reconciliação completa via HTTP** (`/ativos`, `/carteira`, `/livro-ofertas`, `/ordens/minhas`, `/negociacoes`, `/ranking`, `/eventos-economicos`), convergindo para o estado autoritativo persistido no PostgreSQL.

### 7.2 Ordenação Temporal e Idempotência
- **Relógio Lógico / Sequência Autoritativa:** o servidor atribui a coluna `ordens.sequencia` (`BIGSERIAL` / sequência monotônica) no momento da aceitação transacional, garantindo desempate determinístico independente de desvios de relógio nos clientes.
- **Idempotência de Ordens:** o cliente envia um UUID único em `client_order_id` por intenção de ordem. Se ocorrer falha de rede após o `COMMIT` e o cliente reenviar a mesma requisição, o backend identifica o par `(usuario_id, client_order_id)` existente e retorna o resultado original sem duplicar a ordem ou o débito.

---

## 8. Tolerância a Falhas, Segurança e Observabilidade

### 8.1 Tolerância a Falhas e Recuperação
- **Desconexão de clientes:** o `ConnectionManager` detecta falhas de envio/fechamento de socket e limpa automaticamente conexões mortas. No frontend, o cliente WebSocket utiliza **reconexão automática com *backoff* exponencial** (1s, 2s, 4s, até 15s) e executa reconciliação completa do estado via REST assim que a conexão é restabelecida.
- **Indisponibilidade temporária do PostgreSQL:** o SQLAlchemy utiliza `pool_pre_ping=True` para detectar conexões rompidas; um *exception handler* global intercepta falhas de banco (`OperationalError`) retornando `503 Service Unavailable` sem derrubar o processo da API, que retoma o atendimento automaticamente assim que o banco volta.
- **Falha de serviço de agentes (`agents`):** como os agentes rodam em contêiner independente, sua parada não interrompe o mercado para investidores humanos; quando reiniciado, o serviço reautentica-se automaticamente e retoma a liquidez.
- **Falha do backend (`backend`):** políticas `restart: unless-stopped` no Docker Compose + dados confirmados no volume `postgres_data` garantem recuperação integral do livro de ofertas, carteiras e histórico após reinício.

### 8.2 Segurança
- **Senhas:** derivadas com **PBKDF2-HMAC-SHA256** (600.000 iterações + salt individual de 16 bytes) e comparação em tempo constante (`secrets.compare_digest`).
- **Sessões:** tokens UUID4/aleatórios de alta entropia armazenados no banco apenas como **hash SHA-256** (`token_hash`), com expiração configurável (`SESSION_TTL_HOURS`, padrão 24h) e revogação explícita no logout.
- **Autorização e Titularidade:** o `usuario_id` é sempre derivado da sessão autenticada; operações de cancelamento (`DELETE /ordens/{id}`) e consulta privada (`GET /ordens/{id}`) verificam estritamente `ordem.usuario_id == usuario_autenticado`, retornando `403 Forbidden` em tentativas de acesso a recursos de terceiros.
- **CORS Restrito:** lista explícita de origens configurável via `CORS_ORIGINS` (padrão `http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173`), sem origem curinga `*`.
- **Sanitização de Logs:** tokens e senhas nunca são registrados nos logs JSON estruturados.

### 8.3 Observabilidade
- **Logs Estruturados (JSON):** cada requisição recebe um `X-Correlation-ID` (propagado nos logs e na resposta HTTP) e grava eventos estruturados com timestamp UTC, nível, evento, latência e identificadores de negócio.
- **Fluxo Auditável por Ordem:** a tabela `eventos_auditoria` e o endpoint `GET /ordens/{id}/rastreamento` permitem acompanhar o ciclo completo exigido no enunciado:  
  `ORDER_RECEIVED` → `ORDER_VALIDATED` → `ORDER_BOOK_INSERTED` → `MATCH_FOUND` → `TRADE_EXECUTED` → `PORTFOLIO_UPDATED` → `CLIENTS_NOTIFIED`.
- **Métricas em Tempo Real (`GET /metrics`):** total de ordens por status, total de trades, taxa de ordens/s, latências (média, p50, p95, p99), conexões WebSocket ativas, investidores online, uso de CPU (%) e memória (MB) do processo.

---

## 9. Agentes Automatizados (IA) e Eventos Econômicos

### 9.1 Perfis de Agentes Baseados em Regras
O serviço `agents/` executa quatro perfis autônomos de negociação com contas e carteiras reais:

| Agente | Perfil de Risco | Estratégia | Reação a Eventos Econômicos |
| :--- | :---: | :--- | :--- |
| **Agente Conservador** | Baixo | Envia ordens espaçadas com pequenas quantidades (1–5 ações), preços próximos ao valor atual (±1% a ±2%) e realiza lucro gradual. | Em notícias negativas reduz compras e oferta venda cautelosa; em notícias positivas compra pequenas parcelas. |
| **Agente Moderado** | Médio | Acompanha a variação percentual recente (*mean reversion* / equilíbrio de carteira), comprando em quedas moderadas e vendendo em altas. | Ajusta o preço-alvo proporcionalmente à intensidade do evento (entre 2% e 5%). |
| **Agente Agressivo** | Alto | Alta frequência, cruza o *spread* (compra no *ask* / vende no *bid*) para impulsionar liquidez e formação de preço (*momentum*). | Reage rapidamente comprando forte em notícias positivas e vendendo em notícias negativas. |
| **Agente Market Maker** | Neutro / Liquidez | Mantém continuamente ofertas de compra e venda ao redor do preço atual em todos os ativos (`ORAT`, `BAC`, `LISB`), garantindo *spread* reduzido e cancelando ofertas defasadas. | Alarga o *spread* temporariamente após eventos de alta volatilidade para gerenciar risco. |

### 9.2 Eventos Econômicos
Eventos econômicos (ex.: *Lucro trimestral acima do esperado na Orama Tecnologia*, *Aumento na taxa básica de juros*, *Novo contrato internacional da Lisboa Systems*) podem ser gerados automaticamente pelo serviço de simulação ou disparados manualmente pelo Home Broker (`POST /eventos-economicos`). Ao ser registrado:
1. O backend persiste o evento na tabela `eventos_economicos`;
2. Propaga em tempo real via WebSocket (`ECONOMIC_EVENT`) para todos os Home Brokers conectados;
3. O serviço de agentes lê os eventos ativos e ajusta o viés direcional (compra/venda e deslocamento de preço) nas decisões subsequentes, alterando organicamente a oferta, demanda e cotação dos ativos.

---

## 10. Estratégia de Testes e Demonstração de Falha Controlada

### 10.1 Suíte de Testes Automatizados
- **Testes Funcionais (`tests/test_functional.py`):** validam cadastro, login, expiração/revogação de sessão, autorização entre investidores, preço-tempo no Matching Engine, execução parcial, melhoria de preço com estorno de reserva, cancelamento, *self-trade prevention*, eventos econômicos e trilha de auditoria.
- **Testes de Concorrência (`tests/test_concurrency.py`):** disparam requisições paralelas contra o mesmo saldo e mesma posição para validar ausência de *double spending*, *lost updates* e saldos negativos, além de testar idempotência (`client_order_id`) e preservação da soma global de ativos e capital.
- **Testes de Carga e Escalabilidade (`tests/load_test.py`):** executam os 4 cenários exigidos (**5, 20, 50 e 100 usuários simultâneos**), coletando latência (média, p50, p95, p99), throughput (ordens/s), trades executados, taxa de erro e uso de CPU/memória via `/metrics`.
- **Roteiro Automatizado de Falha Controlada (`tests/fault_tolerance_demo.py`):** valida detecção de falha, preservação de estado no PostgreSQL e recuperação automática.

### 10.2 Roteiro para Demonstração Obrigatória de Falha (Apresentação Final)
Durante a apresentação, recomenda-se demonstrar **dois cenários complementares**:

1. **Falha do Serviço de Agentes (`docker compose stop agents`):**
   - *Impacto esperado:* cessa a geração de ordens automáticas, mas investidores humanos continuam autenticando, enviando ordens, casando negócios e recebendo atualizações WebSocket normalmente.
   - *Recuperação:* `docker compose start agents` — os agentes reautenticam-se automaticamente e voltam a prover liquidez sem perda de estado.
2. **Falha Temporária do Backend (`docker compose stop backend` -> aguardar 5s -> `docker compose start backend`):**
   - *Detecção:* o Home Broker detecta a queda do WebSocket imediatamente, exibe alerta visual *"Desconectado — reconectando com backoff..."* e impede envio inconsistente.
   - *Estado preservado:* todas as ordens confirmadas, reservas, carteiras e negociações permanecem íntegras no volume `postgres_data` do PostgreSQL.
   - *Recuperação:* assim que o backend retorna, o Home Broker reconecta automaticamente ao WebSocket, executa reconciliação HTTP completa e restaura livro de ofertas, saldo, carteira e histórico exatamente no estado confirmado.

### 10.3 Resultados Medidos dos Testes de Validação e Carga

Todos os testes foram executados sobre a pilha real containerizada em Docker Compose (`db` PostgreSQL 15 + `backend` FastAPI + `agents` IA + `frontend` Nginx/React):

- **Testes Funcionais e de Concorrência (`pytest tests/test_functional.py tests/test_concurrency.py -v`):** **9/9 aprovados** (`100%`), validando cadastro, revogação de sessão no logout, precisão decimal, autorização entre investidores (`403`), casamento Preço-Tempo com execução parcial e estorno de melhoria de preço, prevenção de *self-trade* (`409`), WebSocket sequenciado, ausência de *double spending* sob 10 threads simultâneas, idempotência sob 8 requisições concorrentes com o mesmo `client_order_id` e conservação de capital sem *deadlocks* em 24 ordens paralelas.
- **Demonstração de Tolerância a Falhas (`python3 tests/fault_tolerance_demo.py`):** **aprovada**, comprovando operação contínua do mercado durante a parada de `agents` e preservação integral de sessão, ordem aberta e reserva financeira no PostgreSQL após reinício completo de `backend`.
- **Testes de Carga e Escalabilidade (`python3 tests/load_test.py` — 4 ordens por usuário):**

| Cenário (Usuários) | Total Ordens | Taxa de Sucesso | Trades | Duração (s) | Throughput (ord/s) | Latência Média (ms) | p50 (ms) | p95 (ms) | p99 (ms) | CPU API (%) | Memória API (MB) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **5** | 20 | 100,0% | 3 | 0,71 | 28,29 | 165,29 | 170,90 | 249,73 | 250,16 | 85,5% | 84,43 |
| **20** | 80 | 100,0% | 19 | 2,94 | 27,20 | 668,09 | 661,87 | 936,50 | 1.050,42 | 85,8% | 85,82 |
| **50** | 200 | 100,0% | 17 | 7,50 | 26,67 | 1.656,53 | 1.738,23 | 2.768,02 | 3.646,66 | 87,2% | 89,02 |
| **100** | 400 | 100,0% | 17 | 16,81 | 23,80 | 3.241,70 | 2.751,99 | 7.993,39 | 11.686,84 | 85,7% | 77,96 |

**Análise de Sistemas Distribuídos sobre os Resultados:**
1. **Integridade sob sobrecarga:** mesmo com 100 usuários simultâneos (400 ordens concorrentes + atividade contínua dos agentes IA), a taxa de sucesso manteve-se em **100,0%** com **zero erros 500** e **zero deadlocks**, comprovando a eficácia da hierarquia canônica de locks (`Ativo -> Carteira -> Posição`).
2. **Trade-off Consistência vs. Latência:** o *throughput* manteve-se estável entre `23,8` e `28,3 ordens/s`, enquanto a latência cresceu aproximadamente de forma linear com o número de clientes simultâneos. Esse comportamento reflete a serialização intencional por ativo (`SELECT ... FOR UPDATE` sobre apenas 3 ativos quentes — `ORAT`, `BAC` e `LISB`) necessária para garantir consistência forte (linearizabilidade por ativo) em uma única instância Uvicorn.
3. **Caminho natural de escalabilidade futura:** aumentar o número de ativos ou particionar (*sharding*) o Matching Engine por símbolo/ativo — combinado com múltiplas réplicas stateless de API atrás de um balanceador e pub/sub Redis para WebSocket — reduziria diretamente a contenção de fila sob cargas de centenas/milhares de usuários.

Detalhes completos também estão registrados em [RELATORIO_TESTES.md](RELATORIO_TESTES.md).

---

## 11. Referências

- VASCONCELOS, Rafael Oliveira. *Projeto de Sistemas Distribuídos — Simulador de Bolsa de Valores Multiplayer*. Enunciado da disciplina COMP0470, Universidade Federal de Sergipe (UFS), 2026.
- VAN STEEN, Maarten; TANENBAUM, Andrew S. *Distributed Systems*. 4. ed., 2025. Capítulos 2 (Architectures), 4 (Communication), 5 (Coordination), 7 (Consistency and Replication) e 8 (Fault Tolerance).
