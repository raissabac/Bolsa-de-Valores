from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
import signal
import sys
import time
from uuid import uuid4

import httpx

from economic_events import sortear_evento_economico
from strategies import (
    AgressivoStrategy,
    BaseStrategy,
    ConservadorStrategy,
    MarketMakerStrategy,
    ModeradoStrategy,
)

API_BASE_URL = os.getenv("API_BASE_URL", "http://backend:8000").rstrip("/")
AGENTS_ENABLED = os.getenv("AGENTS_ENABLED", "true").lower() not in ("false", "0", "no")
AGENT_TICK_SECONDS = max(0.5, float(os.getenv("AGENT_TICK_SECONDS", "3.0")))
ECONOMIC_EVENT_INTERVAL = max(15.0, float(os.getenv("ECONOMIC_EVENT_INTERVAL_SECONDS", "45.0")))
AGENT_PASSWORD = os.getenv("AGENT_PASSWORD", "agente123")
MAX_OPEN_ORDERS_PER_AGENT = int(os.getenv("MAX_OPEN_ORDERS_PER_AGENT", "6"))

_running = True


def _handle_stop(_signum, _frame):
    global _running
    _running = False


signal.signal(signal.SIGTERM, _handle_stop)
signal.signal(signal.SIGINT, _handle_stop)


def log(event: str, level: str = "INFO", **fields) -> None:
    print(
        json.dumps(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "service": "agents",
                "level": level,
                "event": event,
                **fields,
            },
            default=str,
            ensure_ascii=False,
        ),
        flush=True,
    )


@dataclass
class AgentSession:
    nome: str
    email: str
    strategy: BaseStrategy
    token: str | None = None


class AgentRunner:
    def __init__(self) -> None:
        self.client = httpx.Client(base_url=API_BASE_URL, timeout=10.0)
        self.agents: list[AgentSession] = [
            AgentSession("Agente Market Maker", "agente.marketmaker@bolsa.local", MarketMakerStrategy()),
            AgentSession("Agente Conservador", "agente.conservador@bolsa.local", ConservadorStrategy()),
            AgentSession("Agente Moderado", "agente.moderado@bolsa.local", ModeradoStrategy()),
            AgentSession("Agente Agressivo", "agente.agressivo@bolsa.local", AgressivoStrategy()),
        ]
        self.ultimo_evento_economico = time.monotonic()

    def aguardar_backend(self) -> None:
        while _running:
            try:
                resp = self.client.get("/health")
                if resp.status_code == 200:
                    log("BACKEND_READY", url=API_BASE_URL)
                    return
            except Exception as exc:
                log("WAITING_BACKEND", level="WARNING", error=type(exc).__name__)
            time.sleep(2.0)

    def autenticar(self, agente: AgentSession) -> bool:
        try:
            resp = self.client.post(
                "/auth/login",
                json={"email": agente.email, "senha": AGENT_PASSWORD},
            )
            if resp.status_code == 200:
                agente.token = resp.json()["token_sessao"]
                log("AGENT_AUTHENTICATED", agent=agente.nome, perfil=agente.strategy.perfil)
                return True
            log("AGENT_AUTH_FAILED", level="WARNING", agent=agente.nome, status=resp.status_code)
        except Exception as exc:
            log("AGENT_AUTH_ERROR", level="WARNING", agent=agente.nome, error=type(exc).__name__)
        return False

    def _headers(self, agente: AgentSession) -> dict[str, str]:
        return {"Authorization": f"Bearer {agente.token}"}

    def _limpar_ordens_antigas(self, agente: AgentSession) -> None:
        if not agente.token:
            return
        resp = self.client.get("/ordens/minhas?status=ABERTA", headers=self._headers(agente))
        if resp.status_code == 401:
            agente.token = None
            return
        if resp.status_code != 200:
            return
        abertas = resp.json()
        if len(abertas) > MAX_OPEN_ORDERS_PER_AGENT:
            # Cancela as mais antigas para manter o livro líquido e atualizado
            for antiga in abertas[MAX_OPEN_ORDERS_PER_AGENT:]:
                self.client.delete(f"/ordens/{antiga['ordem_id']}", headers=self._headers(agente))

    def _publicar_evento_economico_se_devido(self) -> None:
        agora = time.monotonic()
        if agora - self.ultimo_evento_economico < ECONOMIC_EVENT_INTERVAL:
            return
        agente = self.agents[0]
        if not agente.token and not self.autenticar(agente):
            return
        evento = sortear_evento_economico()
        try:
            resp = self.client.post("/eventos-economicos", json=evento, headers=self._headers(agente))
            if resp.status_code == 201:
                self.ultimo_evento_economico = agora
                log(
                    "ECONOMIC_EVENT_GENERATED",
                    titulo=evento["titulo"],
                    ativo=evento["ativo_codigo"] or "GLOBAL",
                    impacto=evento["impacto"],
                )
            elif resp.status_code == 401:
                agente.token = None
        except Exception as exc:
            log("ECONOMIC_EVENT_ERROR", level="WARNING", error=type(exc).__name__)

    def executar_ciclo(self) -> None:
        ativos_resp = self.client.get("/ativos")
        eventos_resp = self.client.get("/eventos-economicos?limit=10")
        if ativos_resp.status_code != 200:
            return
        ativos = ativos_resp.json()
        eventos = eventos_resp.json() if eventos_resp.status_code == 200 else []

        for agente in self.agents:
            if not _running:
                break
            if not agente.token and not self.autenticar(agente):
                continue

            self._limpar_ordens_antigas(agente)
            if not agente.token:
                continue

            carteira_resp = self.client.get("/carteira", headers=self._headers(agente))
            if carteira_resp.status_code == 401:
                agente.token = None
                continue
            if carteira_resp.status_code != 200:
                continue

            carteira = carteira_resp.json()
            intents = agente.strategy.decidir(ativos, carteira, eventos)
            for intent in intents:
                resp = self.client.post(
                    "/ordens",
                    headers=self._headers(agente),
                    json={
                        "ativo_codigo": intent.ativo_codigo,
                        "tipo_operacao": intent.tipo_operacao,
                        "quantidade": intent.quantidade,
                        "preco_limite": intent.preco_limite,
                        "client_order_id": f"ag-{uuid4().hex[:16]}",
                    },
                )
                if resp.status_code == 201:
                    data = resp.json()
                    log(
                        "AGENT_ORDER_SENT",
                        agent=agente.nome,
                        ativo=intent.ativo_codigo,
                        tipo=intent.tipo_operacao,
                        quantidade=intent.quantidade,
                        preco=intent.preco_limite,
                        status=data["status"],
                        trades=len(data.get("negociacoes", [])),
                    )
                elif resp.status_code == 401:
                    agente.token = None
                    break

        self._publicar_evento_economico_se_devido()

    def run(self) -> None:
        if not AGENTS_ENABLED:
            log("AGENTS_DISABLED", reason="AGENTS_ENABLED=false")
            while _running:
                time.sleep(5.0)
            return

        log(
            "AGENTS_SERVICE_STARTED",
            api_base_url=API_BASE_URL,
            tick_seconds=AGENT_TICK_SECONDS,
            economic_event_interval=ECONOMIC_EVENT_INTERVAL,
        )
        self.aguardar_backend()
        for agente in self.agents:
            self.autenticar(agente)

        while _running:
            try:
                self.executar_ciclo()
            except httpx.RequestError as exc:
                log("BACKEND_CONNECTION_LOST", level="WARNING", error=type(exc).__name__)
                time.sleep(3.0)
            except Exception as exc:
                log("AGENT_CYCLE_ERROR", level="ERROR", error=str(exc))
            time.sleep(AGENT_TICK_SECONDS)

        log("AGENTS_SERVICE_STOPPED")
        self.client.close()


if __name__ == "__main__":
    AgentRunner().run()
    sys.exit(0)
