from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx

from conftest import criar_investidor


def test_prevencao_gasto_duplo_saldo_concorrente(client, api_url):
    """
    Dispara 10 ordens simultâneas de compra de R$ 6.000,00 cada para um investidor
    com R$ 10.000,00. Apenas 1 pode ser aceita; 9 devem ser rejeitadas com 400.
    Invariante: saldo_disponivel >= 0 e saldo_disponivel + saldo_reservado == 10000.00.
    """
    user = criar_investidor(client, "double_spend")

    def enviar(_idx: int) -> int:
        with httpx.Client(base_url=api_url, timeout=15.0) as c:
            resp = c.post(
                "/ordens",
                headers=user["headers"],
                json={
                    "ativo_codigo": "LISB",
                    "tipo_operacao": "COMPRA",
                    "quantidade": 6000,
                    "preco_limite": 1.00,
                },
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        statuses = list(pool.map(enviar, range(10)))

    assert statuses.count(201) == 1, f"Esperava exatamente 1 aceita, obteve {statuses}"
    assert statuses.count(400) == 9, f"Esperava exatamente 9 rejeitadas, obteve {statuses}"

    cart = client.get("/carteira", headers=user["headers"]).json()
    assert cart["saldo_disponivel"] == 4000.0
    assert cart["saldo_reservado"] == 6000.0

    # Limpa a ordem aberta para não poluir o livro
    ordens = client.get("/ordens/minhas?status=ABERTA", headers=user["headers"]).json()
    for o in ordens:
        client.delete(f"/ordens/{o['ordem_id']}", headers=user["headers"])


def test_idempotencia_sob_rajada_concorrente(client, api_url):
    """
    Envia 8 requisições simultâneas com o MESMO client_order_id.
    Deve criar exatamente 1 ordem e reservar saldo apenas 1 vez.
    """
    user = criar_investidor(client, "idemp_race")
    shared_key = f"race-{uuid4().hex[:16]}"

    def enviar(_idx: int):
        with httpx.Client(base_url=api_url, timeout=15.0) as c:
            return c.post(
                "/ordens",
                headers=user["headers"],
                json={
                    "ativo_codigo": "ORAT",
                    "tipo_operacao": "COMPRA",
                    "quantidade": 100,
                    "preco_limite": 1.00,
                    "client_order_id": shared_key,
                },
            )

    with ThreadPoolExecutor(max_workers=8) as pool:
        respostas = list(pool.map(enviar, range(8)))

    assert all(r.status_code == 201 for r in respostas), [r.status_code for r in respostas]
    ids = {r.json()["ordem_id"] for r in respostas}
    assert len(ids) == 1, f"Idempotência violada: criou múltiplos IDs {ids}"

    cart = client.get("/carteira", headers=user["headers"]).json()
    assert cart["saldo_disponivel"] == 9900.0
    assert cart["saldo_reservado"] == 100.0

    client.delete(f"/ordens/{next(iter(ids))}", headers=user["headers"])


def test_multiplas_ordens_simultaneas_sem_deadlock_e_conservacao_capital(client, api_url):
    """
    Múltiplos investidores enviam ordens concorrentes em diferentes ativos
    simultaneamente para validar ausência de deadlocks e preservação de invariantes.
    """
    usuarios = [criar_investidor(client, f"conc_{i}") for i in range(6)]
    ativos = ["ORAT", "BAC", "LISB"]

    def tarefa(idx: int) -> int:
        user = usuarios[idx % len(usuarios)]
        ativo = ativos[idx % len(ativos)]
        with httpx.Client(base_url=api_url, timeout=20.0) as c:
            resp = c.post(
                "/ordens",
                headers=user["headers"],
                json={
                    "ativo_codigo": ativo,
                    "tipo_operacao": "COMPRA",
                    "quantidade": 2,
                    "preco_limite": 1.50,
                },
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=12) as pool:
        statuses = list(pool.map(tarefa, range(24)))

    assert all(code == 201 for code in statuses), f"Falhas inesperadas: {statuses}"

    # Verifica conservação de saldo em todas as carteiras e limpa as ordens abertas
    for user in usuarios:
        cart = client.get("/carteira", headers=user["headers"]).json()
        assert cart["saldo_disponivel"] >= 0
        assert cart["saldo_reservado"] >= 0
        assert abs((cart["saldo_disponivel"] + cart["saldo_reservado"]) - 10000.0) < 0.01
        abertas = client.get("/ordens/minhas?status=ABERTA", headers=user["headers"]).json()
        for o in abertas:
            client.delete(f"/ordens/{o['ordem_id']}", headers=user["headers"])
