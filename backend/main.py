import time
from uuid import uuid4

from fastapi import FastAPI, Query, Request, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError

from config import CORS_ORIGINS
from database import SessionLocal
from models import Usuario
from observability import log_event, metrics
from routers import auth, events, market, observability, orders, portfolio
from security import validar_token_sessao
from websocket_manager import manager

app = FastAPI(
    title="Simulador de Bolsa de Valores Multiplayer",
    version="2.0.0",
    description=(
        "API distribuída do Simulador de Bolsa de Valores (COMP0470 — UFS): "
        "Matching Engine com prioridade Preço-Tempo, consistência ACID, "
        "WebSocket sequenciado, eventos econômicos e observabilidade."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Correlation-ID"],
)


@app.middleware("http")
async def observability_middleware(request: Request, call_next):
    correlation_id = request.headers.get("X-Correlation-ID") or str(uuid4())
    request.state.correlation_id = correlation_id
    started = time.perf_counter()

    try:
        response = await call_next(request)
    except Exception as exc:
        metrics.inc_http(is_error=True)
        log_event(
            "HTTP_UNHANDLED_ERROR",
            level="ERROR",
            correlation_id=correlation_id,
            method=request.method,
            path=request.url.path,
            error=type(exc).__name__,
        )
        raise

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    is_error = response.status_code >= 500
    metrics.inc_http(is_error=is_error)
    response.headers["X-Correlation-ID"] = correlation_id

    if request.url.path not in ("/health", "/metrics"):
        log_event(
            "HTTP_REQUEST",
            correlation_id=correlation_id,
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            latency_ms=elapsed_ms,
        )
    return response


@app.exception_handler(OperationalError)
async def database_unavailable_handler(request: Request, exc: OperationalError):
    metrics.inc_db_error()
    correlation_id = getattr(request.state, "correlation_id", None)
    log_event(
        "DATABASE_UNAVAILABLE",
        level="ERROR",
        correlation_id=correlation_id,
        path=request.url.path,
        error=type(exc).__name__,
    )
    return JSONResponse(
        status_code=503,
        content={
            "detail": "Serviço temporariamente indisponível devido a falha de conexão com o banco de dados. Tente novamente em instantes.",
            "correlation_id": correlation_id,
        },
    )


app.include_router(observability.router)
app.include_router(auth.router)
app.include_router(market.router)
app.include_router(portfolio.router)
app.include_router(orders.router)
app.include_router(events.router)


@app.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    token: str | None = Query(default=None),
):
    usuario_id: int | None = None
    nome: str | None = None
    eh_agente = False

    if token:
        db = SessionLocal()
        try:
            sessao = validar_token_sessao(token, db)
            if sessao is not None:
                usuario = db.query(Usuario).filter(Usuario.id == sessao.usuario_id).first()
                if usuario is not None:
                    usuario_id = usuario.id
                    nome = usuario.nome
                    eh_agente = usuario.eh_agente
        finally:
            db.close()

    conn = await manager.connect(
        websocket,
        usuario_id=usuario_id,
        nome=nome,
        eh_agente=eh_agente,
    )
    await manager.broadcast("ONLINE_USERS_UPDATED", manager.get_online_summary())

    try:
        while True:
            mensagem = await websocket.receive_text()
            if mensagem.strip().lower() == "ping":
                await websocket.send_json({"evento": "PONG"})
    except Exception:
        pass
    finally:
        manager.disconnect(conn)
        await manager.broadcast("ONLINE_USERS_UPDATED", manager.get_online_summary())
