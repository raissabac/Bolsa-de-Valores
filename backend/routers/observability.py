from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from database import engine, get_db
from models import EventoAuditoria
from observability import metrics
from schemas import EventoAuditoriaSchema
from websocket_manager import manager

router = APIRouter(tags=["Observabilidade"])


@router.get("/health")
def health_check():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:
        metrics.inc_db_error()
        raise HTTPException(
            status_code=503,
            detail=f"Banco de dados indisponível: {type(exc).__name__}",
        )
    online = manager.get_online_summary()
    return {
        "status": "ok",
        "database": "connected",
        "ws_connections": online["conexoes_ativas"],
        "online_users": online["investidores_online"],
    }


@router.get("/metrics")
def obter_metricas():
    online = manager.get_online_summary()
    db_status = "connected"
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        db_status = "disconnected"

    data = metrics.snapshot(
        ws_connections=online["conexoes_ativas"],
        online_users=online["investidores_online"],
    )
    data["database"] = db_status
    return data


@router.get("/auditoria/eventos", response_model=list[EventoAuditoriaSchema])
def listar_eventos_auditoria(
    limit: int = Query(default=40, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """Retorna os últimos eventos de auditoria do fluxo de ordens."""
    eventos = (
        db.query(EventoAuditoria)
        .order_by(EventoAuditoria.id.desc())
        .limit(limit)
        .all()
    )
    return [
        EventoAuditoriaSchema(
            id=ev.id,
            correlation_id=ev.correlation_id,
            ordem_id=ev.ordem_id,
            negociacao_id=ev.negociacao_id,
            usuario_id=ev.usuario_id,
            tipo_evento=ev.tipo_evento,
            detalhes=ev.detalhes,
            data_criacao=ev.data_criacao.isoformat(),
        )
        for ev in eventos
    ]
