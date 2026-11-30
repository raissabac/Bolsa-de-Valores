from uuid import uuid4

from conftest import criar_investidor, login_conta


def test_health_e_metricas(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"

    metrics_resp = client.get("/metrics")
    assert metrics_resp.status_code == 200
    m = metrics_resp.json()
    assert "orders" in m and "trades" in m and "system" in m


def test_cadastro_login_logout_e_revogacao(client):
    user = criar_investidor(client, "auth")

    # E-mail duplicado deve falhar com 409
    dup = client.post(
        "/auth/register",
        json={"nome": "Duplicado", "email": user["email"], "senha": "teste123"},
    )
    assert dup.status_code == 409

    # /auth/me com token válido
    me = client.get("/auth/me", headers=user["headers"])
    assert me.status_code == 200
    assert me.json()["email"] == user["email"]

    # Carteira inicial deve ter R$ 10.000,00
    cart = client.get("/carteira", headers=user["headers"]).json()
    assert cart["saldo_disponivel"] == 10000.0
    assert cart["saldo_reservado"] == 0.0

    # Logout revoga a sessão
    out = client.post("/auth/logout", headers=user["headers"])
    assert out.status_code == 204

    me_apos = client.get("/auth/me", headers=user["headers"])
    assert me_apos.status_code == 401

    # Login com senha errada falha com 401
    bad = client.post("/auth/login", json={"email": user["email"], "senha": "errada"})
    assert bad.status_code == 401


def test_validacao_precisao_decimal_e_autorizacao(client):
    user_a = criar_investidor(client, "seca")
    user_b = criar_investidor(client, "secb")

    # Mais de duas casas decimais deve retornar 422
    bad_dec = client.post(
        "/ordens",
        headers=user_a["headers"],
        json={
            "ativo_codigo": "ORAT",
            "tipo_operacao": "COMPRA",
            "quantidade": 1,
            "preco_limite": 10.123,
        },
    )
    assert bad_dec.status_code == 422

    # Compra em preço baixo (fica ABERTA sem casar)
    ordem_a = client.post(
        "/ordens",
        headers=user_a["headers"],
        json={
            "ativo_codigo": "ORAT",
            "tipo_operacao": "COMPRA",
            "quantidade": 2,
            "preco_limite": 1.00,
        },
    )
    assert ordem_a.status_code == 201
    oid = ordem_a.json()["ordem_id"]

    # Usuário B não pode ver, rastrear nem cancelar ordem do Usuário A
    assert client.get(f"/ordens/{oid}", headers=user_b["headers"]).status_code == 403
    assert client.get(f"/ordens/{oid}/rastreamento", headers=user_b["headers"]).status_code == 403
    assert client.delete(f"/ordens/{oid}", headers=user_b["headers"]).status_code == 403

    # Usuário A cancela a própria ordem e recupera reserva integral
    cancel = client.delete(f"/ordens/{oid}", headers=user_a["headers"])
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "CANCELADA"

    cart_a = client.get("/carteira", headers=user_a["headers"]).json()
    assert cart_a["saldo_disponivel"] == 10000.0
    assert cart_a["saldo_reservado"] == 0.0


def test_matching_execucao_parcial_estorno_melhoria_preco_e_auditoria(client):
    """
    Reproduz o cenário da Seção 2.3 da Documentação Técnica:
    - Vendedor coloca oferta de venda de 10 ações a preço isolado (ex: R$ 500,00)
      ou utiliza preço fora do livro atual para isolar o casamento determinístico.
    """
    vendedor = login_conta(client, "ana@email.com", "ana123")
    comprador = criar_investidor(client, "bruno_sim")

    # Preço alto isolado para não colidir com ordens de agentes, se ativos
    # Primeiro verifica se há alguma venda menor no livro de LISB; usa preço abaixo de qualquer ask existente
    # Para garantir determinismo mesmo com agentes desligados ou ligados:
    # Vamos garantir que o vendedor tenha ações comprando de si? Não, Ana já tem ORAT e BAC!
    cart_vendedor_antes = client.get("/carteira", headers=vendedor["headers"]).json()
    pos_bac = next((p for p in cart_vendedor_antes["posicoes"] if p["ativo_codigo"] == "BAC"), None)
    assert pos_bac is not None and pos_bac["quantidade_disponivel"] >= 5

    # Consulta melhor venda atual de BAC para posicionar nossa venda estritamente abaixo (prioridade 1!)
    book = client.get("/livro-ofertas?ativo_codigo=BAC").json()[0]
    melhor_compra = book["melhor_compra"] or 0.0
    melhor_venda = book["melhor_venda"] or 25.00
    # Escolhe preço de venda acima do melhor bid (para não casar imediatamente) e abaixo do melhor ask
    if melhor_venda - melhor_compra >= 0.04:
        preco_venda = round(melhor_compra + 0.02, 2)
    else:
        # Se o spread estiver colado, usa preço bem abaixo do ask após limpar ou testa via novo ativo/preço
        preco_venda = round(max(1.00, melhor_compra + 0.02), 2)

    preco_compra_limite = round(preco_venda + 2.00, 2)

    # 1. Vendedor envia venda de 5 BAC a preco_venda
    resp_v = client.post(
        "/ordens",
        headers=vendedor["headers"],
        json={
            "ativo_codigo": "BAC",
            "tipo_operacao": "VENDA",
            "quantidade": 5,
            "preco_limite": preco_venda,
            "client_order_id": f"v-{uuid4().hex[:12]}",
        },
    )
    assert resp_v.status_code == 201, resp_v.text
    ordem_v = resp_v.json()
    assert ordem_v["status"] == "ABERTA"

    # Self-Trade Prevention: vendedor não pode comprar cruzando sua própria oferta aberta
    stp = client.post(
        "/ordens",
        headers=vendedor["headers"],
        json={
            "ativo_codigo": "BAC",
            "tipo_operacao": "COMPRA",
            "quantidade": 1,
            "preco_limite": preco_compra_limite,
        },
    )
    assert stp.status_code == 409

    # 2. Comprador envia compra de 3 BAC com preço limite +R$ 2,00 acima da venda
    cid_compra = f"c-{uuid4().hex[:12]}"
    resp_c = client.post(
        "/ordens",
        headers=comprador["headers"],
        json={
            "ativo_codigo": "BAC",
            "tipo_operacao": "COMPRA",
            "quantidade": 3,
            "preco_limite": preco_compra_limite,
            "client_order_id": cid_compra,
        },
    )
    assert resp_c.status_code == 201, resp_c.text
    ordem_c = resp_c.json()
    assert ordem_c["status"] == "EXECUTADA"
    assert ordem_c["quantidade_executada"] == 3
    assert len(ordem_c["negociacoes"]) == 1
    # Regra 6: executa ao preço da ordem passiva (preco_venda), não ao limite maior!
    assert ordem_c["negociacoes"][0]["preco_execucao"] == preco_venda

    # Comprador pagou 3 * preco_venda e recebeu de volta o estorno da diferença de R$ 2,00/ação
    cart_c = client.get("/carteira", headers=comprador["headers"]).json()
    esperado_saldo = round(10000.00 - (3 * preco_venda), 2)
    assert abs(cart_c["saldo_disponivel"] - esperado_saldo) < 0.01
    assert cart_c["saldo_reservado"] == 0.0
    pos_c = next(p for p in cart_c["posicoes"] if p["ativo_codigo"] == "BAC")
    assert pos_c["quantidade"] == 3
    assert abs(pos_c["preco_medio"] - preco_venda) < 0.01

    # Ordem do vendedor ficou PARCIALMENTE_EXECUTADA (3/5)
    ordem_v_atual = client.get(f"/ordens/{ordem_v['ordem_id']}", headers=vendedor["headers"]).json()
    assert ordem_v_atual["status"] == "PARCIALMENTE_EXECUTADA"
    assert ordem_v_atual["quantidade_executada"] == 3
    assert ordem_v_atual["quantidade_restante"] == 2

    # Replay idempotente retorna o mesmo ordem_id sem cobrar novamente
    replay = client.post(
        "/ordens",
        headers=comprador["headers"],
        json={
            "ativo_codigo": "BAC",
            "tipo_operacao": "COMPRA",
            "quantidade": 3,
            "preco_limite": preco_compra_limite,
            "client_order_id": cid_compra,
        },
    )
    assert replay.status_code == 201
    assert replay.json()["ordem_id"] == ordem_c["ordem_id"]
    assert replay.json()["idempotente"] is True

    # Trilha completa de observabilidade exigida na Seção 7.8
    trace = client.get(
        f"/ordens/{ordem_c['ordem_id']}/rastreamento",
        headers=comprador["headers"],
    ).json()
    tipos = [ev["tipo_evento"] for ev in trace["eventos"]]
    for etapa in (
        "ORDER_RECEIVED",
        "ORDER_VALIDATED",
        "ORDER_BOOK_INSERTED",
        "MATCH_FOUND",
        "TRADE_EXECUTED",
        "PORTFOLIO_UPDATED",
        "CLIENTS_NOTIFIED",
    ):
        assert etapa in tipos, f"Etapa ausente na auditoria: {etapa}"

    # Cancela as 2 ações restantes da venda do vendedor para deixar o livro limpo
    canc = client.delete(f"/ordens/{ordem_v['ordem_id']}", headers=vendedor["headers"])
    assert canc.status_code == 200
    assert canc.json()["status"] == "CANCELADA"


def test_eventos_economicos_e_ranking(client):
    user = criar_investidor(client, "eco")
    resp = client.post(
        "/eventos-economicos",
        headers=user["headers"],
        json={
            "ativo_codigo": "ORAT",
            "titulo": "Teste automatizado de evento econômico",
            "descricao": "Valida persistência e propagação de eventos econômicos.",
            "impacto": "POSITIVO",
            "intensidade": 0.04,
            "origem": "TESTE_FUNCIONAL",
        },
    )
    assert resp.status_code == 201
    ev_id = resp.json()["id"]

    lista = client.get("/eventos-economicos").json()
    assert any(ev["id"] == ev_id for ev in lista)

    ranking = client.get("/ranking").json()
    assert len(ranking) >= 1
    assert ranking[0]["posicao"] == 1


def test_websocket_sequenciado_e_investidores_online(client, api_url):
    import asyncio
    import json
    import websockets

    user = criar_investidor(client, "ws_user")
    ws_url = api_url.replace("http://", "ws://").replace("https://", "wss://") + f"/ws?token={user['token']}"

    async def run_ws():
        async with websockets.connect(ws_url) as ws:
            # Primeiro broadcast esperado: ONLINE_USERS_UPDATED
            first = json.loads(await asyncio.wait_for(ws.recv(), timeout=5.0))
            assert "sequencia_evento" in first

            # Dispara uma ordem via HTTP enquanto escuta o WebSocket
            resp = client.post(
                "/ordens",
                headers=user["headers"],
                json={
                    "ativo_codigo": "ORAT",
                    "tipo_operacao": "COMPRA",
                    "quantidade": 1,
                    "preco_limite": 1.00,
                },
            )
            assert resp.status_code == 201
            oid = resp.json()["ordem_id"]

            recebidos = [first]
            for _ in range(4):
                try:
                    msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2.0))
                    recebidos.append(msg)
                    if msg.get("evento") == "NOVA_ORDEM" and msg["dados"]["ordem_id"] == oid:
                        break
                except asyncio.TimeoutError:
                    break

            seqs = [m["sequencia_evento"] for m in recebidos if "sequencia_evento" in m]
            assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
            assert any(m.get("evento") == "NOVA_ORDEM" for m in recebidos)

            client.delete(f"/ordens/{oid}", headers=user["headers"])

    asyncio.run(run_ws())

