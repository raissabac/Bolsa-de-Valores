"""
Script de Demonstração Controlada de Tolerância a Falhas (Seção 15 do Enunciado).

Executa e valida:
1. Estado antes da falha (cria usuário e registra ordem aberta persistida).
2. Falha isolada do serviço de agentes (`docker compose stop agents`) e comprovação
   de que o mercado segue funcional para investidores humanos.
3. Falha e reinício controlado do backend (`docker compose restart backend`) e
   comprovação de que o estado (sessão, ordem aberta, reserva de saldo) foi preservado
   integralmente no PostgreSQL.
4. Restauração do serviço de agentes (`docker compose start agents`).
"""

import os
import subprocess
import time
from uuid import uuid4

import httpx

API_BASE_URL = os.getenv("TEST_API_URL", "http://localhost:8000").rstrip("/")


def aguardar_health(timeout_s: float = 30.0) -> None:
    limite = time.time() + timeout_s
    while time.time() < limite:
        try:
            r = httpx.get(f"{API_BASE_URL}/health", timeout=3.0)
            if r.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(1.0)
    raise RuntimeError("Backend não recuperou dentro do tempo limite.")


def main():
    print("=== DEMONSTRAÇÃO DE FALHA CONTROLADA ===")
    aguardar_health()

    with httpx.Client(base_url=API_BASE_URL, timeout=15.0) as client:
        # 1. Cria investidor e registra uma ordem aberta
        email = f"falha_{uuid4().hex[:8]}@demo.local"
        reg = client.post(
            "/auth/register",
            json={"nome": "Investidor Demo Falha", "email": email, "senha": "demo123"},
        )
        reg.raise_for_status()
        token = reg.json()["token_sessao"]
        headers = {"Authorization": f"Bearer {token}"}

        ordem = client.post(
            "/ordens",
            headers=headers,
            json={
                "ativo_codigo": "ORAT",
                "tipo_operacao": "COMPRA",
                "quantidade": 10,
                "preco_limite": 2.00,
                "client_order_id": f"ft-{uuid4().hex[:10]}",
            },
        )
        ordem.raise_for_status()
        ordem_id = ordem.json()["ordem_id"]
        print(f"[1] Ordem #{ordem_id} persistida antes da falha (reserva R$ 20,00).")

        # 2. Falha isolada do serviço de agentes
        print("[2] Simulando falha do serviço 'agents' (docker compose stop agents)...")
        subprocess.run(["docker", "compose", "stop", "agents"], check=True)
        resp_ativos = client.get("/ativos")
        assert resp_ativos.status_code == 200
        print("    -> Mercado permaneceu 100% operacional para investidores humanos!")

        # 3. Falha controlada do serviço 'backend'
        print("[3] Simulando queda e recuperação do 'backend' (docker compose restart backend)...")
        subprocess.run(["docker", "compose", "restart", "backend"], check=True)
        aguardar_health()
        print("    -> Backend recuperado e saudável (/health = 200).")

        # 4. Verifica preservação integral de sessão, ordem e reserva de saldo
        ordem_pos = client.get(f"/ordens/{ordem_id}", headers=headers)
        assert ordem_pos.status_code == 200
        assert ordem_pos.json()["status"] == "ABERTA"

        cart_pos = client.get("/carteira", headers=headers).json()
        assert cart_pos["saldo_disponivel"] == 9980.0
        assert cart_pos["saldo_reservado"] == 20.0
        print("[4] Sessão, ordem aberta e reserva de R$ 20,00 preservadas integralmente!")

        # Limpa ordem de demonstração e religa agentes
        client.delete(f"/ordens/{ordem_id}", headers=headers)
        print("[5] Restaurando serviço 'agents' (docker compose start agents)...")
        subprocess.run(["docker", "compose", "start", "agents"], check=True)
        print("=== DEMONSTRAÇÃO CONCLUÍDA COM SUCESSO ===")


if __name__ == "__main__":
    main()
