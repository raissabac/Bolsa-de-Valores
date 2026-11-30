import os
from uuid import uuid4

import httpx
import pytest

API_BASE_URL = os.getenv("TEST_API_URL", "http://localhost:8000").rstrip("/")


@pytest.fixture(scope="session")
def api_url() -> str:
    return API_BASE_URL


@pytest.fixture(scope="session")
def client(api_url: str):
    with httpx.Client(base_url=api_url, timeout=15.0) as c:
        try:
            resp = c.get("/health")
            if resp.status_code != 200:
                pytest.skip(f"Backend não saudável em {api_url} (status {resp.status_code})")
        except Exception as exc:
            pytest.skip(f"Backend inacessível em {api_url}: {exc}")
        yield c


def criar_investidor(client: httpx.Client, prefixo: str = "inv") -> dict:
    uid = uuid4().hex[:10]
    email = f"{prefixo}_{uid}@teste.local"
    resp = client.post(
        "/auth/register",
        json={"nome": f"Investidor {prefixo} {uid[:4]}", "email": email, "senha": "teste123"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return {
        "email": email,
        "senha": "teste123",
        "token": data["token_sessao"],
        "headers": {"Authorization": f"Bearer {data['token_sessao']}"},
        "investidor": data["investidor"],
    }


def login_conta(client: httpx.Client, email: str, senha: str) -> dict:
    resp = client.post("/auth/login", json={"email": email, "senha": senha})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    return {
        "email": email,
        "token": data["token_sessao"],
        "headers": {"Authorization": f"Bearer {data['token_sessao']}"},
        "investidor": data["investidor"],
    }
