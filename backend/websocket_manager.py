import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket

from observability import log_event, metrics


@dataclass(eq=False)
class ClientConnection:
    websocket: WebSocket
    usuario_id: int | None = None
    nome: str | None = None
    eh_agente: bool = False


class ConnectionManager:
    """Gerencia conexões WebSocket autenticadas e públicas com numeração monotônica."""

    def __init__(self) -> None:
        self._connections: list[ClientConnection] = []
        self._seq: int = 0
        self._lock = asyncio.Lock()

    async def _next_seq(self) -> int:
        async with self._lock:
            self._seq += 1
            return self._seq

    async def connect(
        self,
        websocket: WebSocket,
        *,
        usuario_id: int | None = None,
        nome: str | None = None,
        eh_agente: bool = False,
    ) -> ClientConnection:
        await websocket.accept()
        conn = ClientConnection(
            websocket=websocket,
            usuario_id=usuario_id,
            nome=nome,
            eh_agente=eh_agente,
        )
        self._connections.append(conn)
        log_event(
            "WS_CONNECTED",
            usuario_id=usuario_id,
            active_connections=len(self._connections),
        )
        return conn

    def disconnect(self, conn: ClientConnection) -> None:
        if conn in self._connections:
            self._connections.remove(conn)
            log_event(
                "WS_DISCONNECTED",
                usuario_id=conn.usuario_id,
                active_connections=len(self._connections),
            )

    def get_online_summary(self) -> dict[str, Any]:
        unique: dict[int, dict[str, Any]] = {}
        for conn in list(self._connections):
            if conn.usuario_id is not None:
                unique[conn.usuario_id] = {
                    "usuario_id": conn.usuario_id,
                    "nome": conn.nome or f"Investidor #{conn.usuario_id}",
                    "eh_agente": conn.eh_agente,
                }
        return {
            "conexoes_ativas": len(self._connections),
            "investidores_online": len(unique),
            "usuarios": list(unique.values()),
        }

    async def _send_many(self, targets: list[ClientConnection], payload: dict[str, Any]) -> int:
        if not targets:
            return 0
        results = await asyncio.gather(
            *(conn.websocket.send_json(payload) for conn in targets),
            return_exceptions=True,
        )
        sent = 0
        for conn, result in zip(targets, results):
            if isinstance(result, Exception):
                self.disconnect(conn)
            else:
                sent += 1
        if sent:
            metrics.inc_ws_sent(sent)
        return sent

    async def broadcast(self, evento: str, dados: dict[str, Any]) -> int:
        seq = await self._next_seq()
        payload = {
            "evento": evento,
            "sequencia_evento": seq,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "dados": dados,
        }
        return await self._send_many(list(self._connections), payload)

    async def send_to_user(self, usuario_id: int, evento: str, dados: dict[str, Any]) -> int:
        targets = [c for c in list(self._connections) if c.usuario_id == usuario_id]
        if not targets:
            return 0
        seq = await self._next_seq()
        payload = {
            "evento": evento,
            "sequencia_evento": seq,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "dados": dados,
        }
        return await self._send_many(targets, payload)


manager = ConnectionManager()
