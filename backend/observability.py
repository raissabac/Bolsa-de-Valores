from collections import deque
from datetime import datetime, timezone
import json
import logging
import os
import threading
import time
from typing import Any

from sqlalchemy.orm import Session

from config import LOG_LEVEL
from models import EventoAuditoria

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None


_SENSITIVE_KEYS = ("token", "senha", "password", "authorization", "secret")


def _sanitize(data: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, value in data.items():
        if any(word in key.lower() for word in _SENSITIVE_KEYS):
            clean[key] = "[REDACTED]"
        else:
            clean[key] = value
    return clean


logger = logging.getLogger("bolsa_valores")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))
logger.propagate = False


def log_event(
    event: str,
    level: str = "INFO",
    correlation_id: str | None = None,
    **fields: Any,
) -> None:
    payload = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": level.upper(),
        "event": event,
        "correlation_id": correlation_id,
        **_sanitize(fields),
    }
    line = json.dumps(payload, default=str, ensure_ascii=False)
    log_fn = getattr(logger, level.lower(), logger.info)
    log_fn(line)


def registrar_auditoria(
    db: Session,
    correlation_id: str,
    tipo_evento: str,
    *,
    ordem_id: int | None = None,
    negociacao_id: int | None = None,
    usuario_id: int | None = None,
    detalhes: dict[str, Any] | str | None = None,
) -> EventoAuditoria:
    detalhes_texto: str | None
    if isinstance(detalhes, dict):
        detalhes_texto = json.dumps(_sanitize(detalhes), default=str, ensure_ascii=False)
    else:
        detalhes_texto = detalhes

    evento = EventoAuditoria(
        correlation_id=correlation_id,
        ordem_id=ordem_id,
        negociacao_id=negociacao_id,
        usuario_id=usuario_id,
        tipo_evento=tipo_evento,
        detalhes=detalhes_texto,
    )
    db.add(evento)
    return evento


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    idx = int(round((pct / 100.0) * (len(sorted_values) - 1)))
    idx = max(0, min(idx, len(sorted_values) - 1))
    return round(sorted_values[idx], 2)


class MetricsCollector:
    """Coletor thread-safe de métricas de desempenho e saúde do serviço."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.started_at = time.time()
        self.http_requests_total = 0
        self.http_errors_total = 0
        self.db_errors_total = 0
        self.orders_received = 0
        self.orders_accepted = 0
        self.orders_rejected = 0
        self.orders_cancelled = 0
        self.orders_idempotent_hits = 0
        self.trades_executed = 0
        self.economic_events_created = 0
        self.ws_messages_sent = 0
        self._order_latencies_ms: deque[float] = deque(maxlen=2000)
        self._trade_latencies_ms: deque[float] = deque(maxlen=2000)
        self._order_timestamps: deque[float] = deque(maxlen=10000)
        self._trade_timestamps: deque[float] = deque(maxlen=10000)
        self._process = psutil.Process(os.getpid()) if psutil else None
        if self._process is not None:
            self._process.cpu_percent(interval=None)

    def inc_http(self, is_error: bool = False) -> None:
        with self._lock:
            self.http_requests_total += 1
            if is_error:
                self.http_errors_total += 1

    def inc_db_error(self) -> None:
        with self._lock:
            self.db_errors_total += 1

    def record_order(
        self,
        latency_ms: float,
        *,
        accepted: bool,
        trades_count: int = 0,
        idempotent: bool = False,
    ) -> None:
        now = time.time()
        with self._lock:
            self.orders_received += 1
            self._order_latencies_ms.append(latency_ms)
            self._order_timestamps.append(now)
            if idempotent:
                self.orders_idempotent_hits += 1
            if accepted:
                self.orders_accepted += 1
            else:
                self.orders_rejected += 1
            if trades_count > 0:
                self.trades_executed += trades_count
                for _ in range(trades_count):
                    self._trade_timestamps.append(now)
                    self._trade_latencies_ms.append(latency_ms)

    def inc_order_cancelled(self) -> None:
        with self._lock:
            self.orders_cancelled += 1

    def inc_economic_event(self) -> None:
        with self._lock:
            self.economic_events_created += 1

    def inc_ws_sent(self, count: int = 1) -> None:
        with self._lock:
            self.ws_messages_sent += count

    def _window_rate(self, timestamps: deque[float], window_seconds: float = 60.0) -> float:
        now = time.time()
        cutoff = now - window_seconds
        recent = sum(1 for ts in timestamps if ts >= cutoff)
        elapsed = min(window_seconds, max(1.0, now - self.started_at))
        return round(recent / elapsed, 2)

    def snapshot(self, ws_connections: int = 0, online_users: int = 0) -> dict[str, Any]:
        with self._lock:
            order_lats = sorted(self._order_latencies_ms)
            trade_lats = sorted(self._trade_latencies_ms)
            uptime_s = round(time.time() - self.started_at, 2)

            cpu_percent = 0.0
            memory_mb = 0.0
            if self._process is not None:
                try:
                    cpu_percent = round(self._process.cpu_percent(interval=None), 2)
                    memory_mb = round(self._process.memory_info().rss / (1024 * 1024), 2)
                except Exception:
                    pass

            return {
                "uptime_seconds": uptime_s,
                "http_requests_total": self.http_requests_total,
                "http_errors_total": self.http_errors_total,
                "db_errors_total": self.db_errors_total,
                "orders": {
                    "received": self.orders_received,
                    "accepted": self.orders_accepted,
                    "rejected": self.orders_rejected,
                    "cancelled": self.orders_cancelled,
                    "idempotent_hits": self.orders_idempotent_hits,
                    "orders_per_second_60s": self._window_rate(self._order_timestamps),
                    "latency_ms": {
                        "avg": round(sum(order_lats) / len(order_lats), 2) if order_lats else 0.0,
                        "p50": _percentile(order_lats, 50),
                        "p95": _percentile(order_lats, 95),
                        "p99": _percentile(order_lats, 99),
                    },
                },
                "trades": {
                    "executed": self.trades_executed,
                    "trades_per_second_60s": self._window_rate(self._trade_timestamps),
                    "avg_execution_ms": round(sum(trade_lats) / len(trade_lats), 2) if trade_lats else 0.0,
                },
                "economic_events_created": self.economic_events_created,
                "websocket": {
                    "active_connections": ws_connections,
                    "online_users": online_users,
                    "messages_sent": self.ws_messages_sent,
                },
                "system": {
                    "cpu_percent": cpu_percent,
                    "memory_mb": memory_mb,
                },
            }


metrics = MetricsCollector()
