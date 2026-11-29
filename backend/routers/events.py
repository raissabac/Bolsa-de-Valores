from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session, joinedload

from database import get_db
from models import Ativo, EventoEconomico, utc_now
from observability import log_event, metrics
from schemas import EventoEconomicoCreateRequest, EventoEconomicoSchema
from security import obter_usuario_por_token
from websocket_manager import manager

router = APIRouter(prefix="/eventos-economicos", tags=["Eventos Econômicos"])


@router.get("", response_model=list[EventoEconomicoSchema])
def listar_eventos_economicos(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    eventos = (
        db.query(EventoEconomico)
        .options(joinedload(EventoEconomico.ativo))
        .order_by(EventoEconomico.id.desc())
        .limit(limit)
        .all()
    )
    return [
        EventoEconomicoSchema(
            id=ev.id,
            ativo_codigo=ev.ativo.codigo if ev.ativo else None,
            titulo=ev.titulo,
            descricao=ev.descricao,
            impacto=ev.impacto,
            intensidade=float(ev.intensidade),
            origem=ev.origem,
            data_criacao=ev.data_criacao.isoformat(),
        )
        for ev in eventos
    ]


@router.post("", response_model=EventoEconomicoSchema, status_code=201)
async def criar_evento_economico(
    payload: EventoEconomicoCreateRequest,
    request: Request,
    usuario_id: int = Depends(obter_usuario_por_token),
    db: Session = Depends(get_db),
):
    correlation_id = getattr(request.state, "correlation_id", None)
    ativo = None
    if payload.ativo_codigo:
        ativo = db.query(Ativo).filter(Ativo.codigo == payload.ativo_codigo).first()
        if ativo is None:
            raise HTTPException(status_code=404, detail="Ativo informado no evento não existe.")

    evento = EventoEconomico(
        ativo_id=ativo.id if ativo else None,
        titulo=payload.titulo.strip(),
        descricao=payload.descricao.strip(),
        impacto=payload.impacto,
        intensidade=payload.intensidade,
        origem=payload.origem.strip() or "MERCADO",
        data_criacao=utc_now(),
    )
    db.add(evento)
    db.commit()
    db.refresh(evento)
    metrics.inc_economic_event()

    resposta = EventoEconomicoSchema(
        id=evento.id,
        ativo_codigo=ativo.codigo if ativo else None,
        titulo=evento.titulo,
        descricao=evento.descricao,
        impacto=evento.impacto,
        intensidade=float(evento.intensidade),
        origem=evento.origem,
        data_criacao=evento.data_criacao.isoformat(),
    )

    await manager.broadcast("ECONOMIC_EVENT", resposta.model_dump())
    log_event(
        "ECONOMIC_EVENT_PUBLISHED",
        correlation_id=correlation_id,
        usuario_id=usuario_id,
        evento_id=evento.id,
        ativo=resposta.ativo_codigo or "GLOBAL",
        impacto=evento.impacto,
        intensidade=float(evento.intensidade),
    )
    return resposta
