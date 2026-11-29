from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session, joinedload

from database import get_db
from matching_engine import cancelar_ordem, processar_ordem
from models import EventoAuditoria, Ordem
from observability import log_event, registrar_auditoria
from schemas import (
    EventoAuditoriaSchema,
    NegociacaoResumoSchema,
    OrdemAbertaSchema,
    OrdemRequest,
    OrdemResponse,
    RastreamentoOrdemResponse,
)
from security import obter_usuario_por_token
from websocket_manager import manager

router = APIRouter(prefix="/ordens", tags=["Ordens"])


def _to_ordem_aberta(ordem: Ordem) -> OrdemAbertaSchema:
    return OrdemAbertaSchema(
        ordem_id=ordem.id,
        sequencia=int(ordem.sequencia),
        ativo_codigo=ordem.ativo.codigo,
        tipo_operacao=ordem.tipo_operacao,
        quantidade=ordem.quantidade,
        quantidade_executada=ordem.quantidade_executada,
        quantidade_restante=ordem.quantidade - ordem.quantidade_executada,
        preco_limite=float(ordem.preco_limite),
        status=ordem.status,
        data_registro=ordem.data_criacao.isoformat(),
        client_order_id=ordem.client_order_id,
    )


@router.post("", response_model=OrdemResponse, status_code=201)
async def criar_ordem(
    payload: OrdemRequest,
    request: Request,
    usuario_id: int = Depends(obter_usuario_por_token),
    db: Session = Depends(get_db),
):
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))

    resultado = processar_ordem(
        db,
        usuario_id=usuario_id,
        ativo_codigo=payload.ativo_codigo,
        tipo_operacao=payload.tipo_operacao,
        quantidade=payload.quantidade,
        preco_limite=payload.preco_limite,
        client_order_id=payload.client_order_id,
        correlation_id=correlation_id,
    )

    ordem = resultado.ordem
    ativo = resultado.ativo
    data_registro = ordem.data_criacao.isoformat()

    # Só dispara notificações se não for replay idempotente
    if not resultado.idempotente:
        dados_ordem = {
            "ordem_id": ordem.id,
            "sequencia": int(ordem.sequencia),
            "ativo_codigo": ativo.codigo,
            "tipo_operacao": ordem.tipo_operacao,
            "quantidade": ordem.quantidade,
            "quantidade_executada": ordem.quantidade_executada,
            "quantidade_restante": ordem.quantidade - ordem.quantidade_executada,
            "preco_limite": float(ordem.preco_limite),
            "status": ordem.status,
            "data_registro": data_registro,
        }
        await manager.broadcast("NOVA_ORDEM", dados_ordem)

        for trade in resultado.trades:
            await manager.broadcast(
                "TRADE_EXECUTED",
                {
                    "negociacao_id": trade.negociacao_id,
                    "ordem_compra_id": trade.ordem_compra_id,
                    "ordem_venda_id": trade.ordem_venda_id,
                    "ativo_codigo": trade.ativo_codigo,
                    "quantidade": trade.quantidade,
                    "preco_execucao": trade.preco_execucao,
                    "valor_total": trade.valor_total,
                    "data_execucao": trade.data_execucao,
                },
            )

        await manager.broadcast(
            "ORDER_BOOK_UPDATED",
            {
                "ativo_codigo": ativo.codigo,
                "preco_atual": float(ativo.preco_atual),
                "volume_negociado": int(ativo.volume_negociado),
            },
        )

        if resultado.trades:
            inicial = float(ativo.preco_inicial)
            atual = float(ativo.preco_atual)
            variacao = round(((atual - inicial) / inicial) * 100.0, 2) if inicial > 0 else 0.0
            await manager.broadcast(
                "MARKET_UPDATED",
                {
                    "ativo_codigo": ativo.codigo,
                    "preco_atual": atual,
                    "variacao_percentual": variacao,
                    "volume_negociado": int(ativo.volume_negociado),
                },
            )

        for uid in resultado.affected_user_ids:
            await manager.send_to_user(
                uid,
                "PORTFOLIO_UPDATED",
                {"usuario_id": uid, "ativo_codigo": ativo.codigo, "ordem_id": ordem.id},
            )

        try:
            registrar_auditoria(
                db,
                correlation_id,
                "CLIENTS_NOTIFIED",
                ordem_id=ordem.id,
                usuario_id=usuario_id,
                detalhes={
                    "trades_notificados": len(resultado.trades),
                    "usuarios_notificados": sorted(resultado.affected_user_ids),
                },
            )
            db.commit()
        except Exception as exc:
            db.rollback()
            log_event(
                "AUDIT_NOTIFY_WARN",
                level="WARNING",
                correlation_id=correlation_id,
                error=str(exc),
            )

    return OrdemResponse(
        ordem_id=ordem.id,
        sequencia=int(ordem.sequencia),
        ativo_codigo=ativo.codigo,
        tipo_operacao=ordem.tipo_operacao,
        quantidade=ordem.quantidade,
        quantidade_executada=ordem.quantidade_executada,
        quantidade_restante=ordem.quantidade - ordem.quantidade_executada,
        preco_limite=float(ordem.preco_limite),
        status=ordem.status,
        mensagem=resultado.mensagem,
        data_registro=data_registro,
        client_order_id=ordem.client_order_id,
        idempotente=resultado.idempotente,
        correlation_id=correlation_id,
        negociacoes=[
            NegociacaoResumoSchema(
                negociacao_id=t.negociacao_id,
                ativo_codigo=t.ativo_codigo,
                quantidade=t.quantidade,
                preco_execucao=t.preco_execucao,
                valor_total=t.valor_total,
                comprador_id=t.comprador_id,
                vendedor_id=t.vendedor_id,
                data_execucao=t.data_execucao,
            )
            for t in resultado.trades
        ],
    )


@router.get("/abertas", response_model=list[OrdemAbertaSchema])
def listar_ordens_abertas(
    ativo_codigo: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """Retorna ordens abertas e parcialmente executadas no livro público."""
    query = (
        db.query(Ordem)
        .options(joinedload(Ordem.ativo))
        .filter(Ordem.status.in_(("ABERTA", "PARCIALMENTE_EXECUTADA")))
        .order_by(Ordem.sequencia.desc())
    )
    if ativo_codigo:
        query = query.join(Ordem.ativo).filter(Ordem.ativo.has(codigo=ativo_codigo.strip().upper()))

    ordens = query.limit(limit).all()
    return [_to_ordem_aberta(o) for o in ordens]


@router.get("/minhas", response_model=list[OrdemAbertaSchema])
def listar_minhas_ordens(
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=300),
    usuario_id: int = Depends(obter_usuario_por_token),
    db: Session = Depends(get_db),
):
    query = (
        db.query(Ordem)
        .options(joinedload(Ordem.ativo))
        .filter(Ordem.usuario_id == usuario_id)
        .order_by(Ordem.sequencia.desc())
    )
    if status:
        query = query.filter(Ordem.status == status.strip().upper())

    ordens = query.limit(limit).all()
    return [_to_ordem_aberta(o) for o in ordens]


@router.get("/{ordem_id}", response_model=OrdemAbertaSchema)
def consultar_ordem(
    ordem_id: int,
    usuario_id: int = Depends(obter_usuario_por_token),
    db: Session = Depends(get_db),
):
    ordem = (
        db.query(Ordem)
        .options(joinedload(Ordem.ativo))
        .filter(Ordem.id == ordem_id)
        .first()
    )
    if ordem is None:
        raise HTTPException(status_code=404, detail="Ordem não encontrada")
    if ordem.usuario_id != usuario_id:
        raise HTTPException(status_code=403, detail="Acesso negado a ordem de outro investidor.")
    return _to_ordem_aberta(ordem)


@router.delete("/{ordem_id}", response_model=OrdemResponse)
async def deletar_ordem(
    ordem_id: int,
    request: Request,
    usuario_id: int = Depends(obter_usuario_por_token),
    db: Session = Depends(get_db),
):
    correlation_id = getattr(request.state, "correlation_id", str(uuid4()))
    ordem, ativo = cancelar_ordem(
        db,
        ordem_id=ordem_id,
        usuario_id=usuario_id,
        correlation_id=correlation_id,
    )

    await manager.broadcast(
        "ORDEM_CANCELADA",
        {
            "ordem_id": ordem.id,
            "ativo_codigo": ativo.codigo,
            "tipo_operacao": ordem.tipo_operacao,
            "status": ordem.status,
        },
    )
    await manager.broadcast(
        "ORDER_BOOK_UPDATED",
        {
            "ativo_codigo": ativo.codigo,
            "preco_atual": float(ativo.preco_atual),
            "volume_negociado": int(ativo.volume_negociado),
        },
    )
    await manager.send_to_user(
        usuario_id,
        "PORTFOLIO_UPDATED",
        {"usuario_id": usuario_id, "ativo_codigo": ativo.codigo, "ordem_id": ordem.id},
    )

    return OrdemResponse(
        ordem_id=ordem.id,
        sequencia=int(ordem.sequencia),
        ativo_codigo=ativo.codigo,
        tipo_operacao=ordem.tipo_operacao,
        quantidade=ordem.quantidade,
        quantidade_executada=ordem.quantidade_executada,
        quantidade_restante=0,
        preco_limite=float(ordem.preco_limite),
        status=ordem.status,
        mensagem="Ordem cancelada e reserva restante devolvida à carteira.",
        data_registro=ordem.data_criacao.isoformat(),
        client_order_id=ordem.client_order_id,
        correlation_id=correlation_id,
    )


@router.get("/{ordem_id}/rastreamento", response_model=RastreamentoOrdemResponse)
def rastrear_ordem(
    ordem_id: int,
    usuario_id: int = Depends(obter_usuario_por_token),
    db: Session = Depends(get_db),
):
    """Retorna a trilha auditável da ordem: ORDER_RECEIVED -> ... -> CLIENTS_NOTIFIED."""
    ordem = db.query(Ordem).filter(Ordem.id == ordem_id).first()
    if ordem is None:
        raise HTTPException(status_code=404, detail="Ordem não encontrada")
    if ordem.usuario_id != usuario_id:
        raise HTTPException(status_code=403, detail="Acesso negado ao rastreamento de ordem de terceiro.")

    eventos = (
        db.query(EventoAuditoria)
        .filter(EventoAuditoria.ordem_id == ordem_id)
        .order_by(EventoAuditoria.id.asc())
        .all()
    )
    return RastreamentoOrdemResponse(
        ordem_id=ordem.id,
        status_atual=ordem.status,
        eventos=[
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
        ],
    )
