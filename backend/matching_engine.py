from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
import threading
import time
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models import Ativo, Carteira, Negociacao, Ordem, Posicao, utc_now
from observability import log_event, metrics, registrar_auditoria

CENTAVOS = Decimal("0.01")
_sqlite_seq_lock = threading.Lock()
_sqlite_seq_counter = 0


def _q2(valor: Decimal) -> Decimal:
    return valor.quantize(CENTAVOS, rounding=ROUND_HALF_UP)


def _next_sqlite_seq(db: Session) -> int:
    global _sqlite_seq_counter
    with _sqlite_seq_lock:
        current_max = db.query(func.coalesce(func.max(Ordem.sequencia), 0)).scalar() or 0
        _sqlite_seq_counter = max(_sqlite_seq_counter, int(current_max)) + 1
        return _sqlite_seq_counter


def _is_sqlite(db: Session) -> bool:
    return db.bind is not None and db.bind.dialect.name == "sqlite"


def _for_update(query, db: Session):
    if _is_sqlite(db):
        return query
    return query.with_for_update()


@dataclass
class TradeExecution:
    negociacao_id: int
    ordem_compra_id: int
    ordem_venda_id: int
    ativo_codigo: str
    comprador_id: int
    vendedor_id: int
    quantidade: int
    preco_execucao: float
    valor_total: float
    data_execucao: str


@dataclass
class MatchingResult:
    ordem: Ordem
    ativo: Ativo
    trades: list[TradeExecution] = field(default_factory=list)
    affected_user_ids: set[int] = field(default_factory=set)
    idempotente: bool = False
    mensagem: str = "Ordem processada com sucesso"


def _carregar_trades_da_ordem(db: Session, ordem: Ordem, ativo_codigo: str) -> list[TradeExecution]:
    filtro = (
        Negociacao.ordem_compra_id == ordem.id
        if ordem.tipo_operacao == "COMPRA"
        else Negociacao.ordem_venda_id == ordem.id
    )
    rows = db.query(Negociacao).filter(filtro).order_by(Negociacao.id.asc()).all()
    return [
        TradeExecution(
            negociacao_id=row.id,
            ordem_compra_id=row.ordem_compra_id,
            ordem_venda_id=row.ordem_venda_id,
            ativo_codigo=ativo_codigo,
            comprador_id=row.comprador_id,
            vendedor_id=row.vendedor_id,
            quantidade=row.quantidade,
            preco_execucao=float(row.preco_execucao),
            valor_total=float(row.valor_total),
            data_execucao=row.data_execucao.isoformat(),
        )
        for row in rows
    ]


def processar_ordem(
    db: Session,
    *,
    usuario_id: int,
    ativo_codigo: str,
    tipo_operacao: str,
    quantidade: int,
    preco_limite: Decimal,
    client_order_id: str | None,
    correlation_id: str,
) -> MatchingResult:
    """
    Executa validação, reserva atômica, casamento Price-Time Priority e liquidação.

    Hierarquia estrita de locks (eliminação de deadlocks):
      1. Ativo (serialização por ativo)
      2. Ordens contrárias abertas do mesmo ativo
      3. Carteiras dos participantes ordenadas por usuario_id ASC
      4. Posições dos participantes ordenadas por carteira_id ASC
    """
    started = time.perf_counter()
    preco_limite = _q2(preco_limite)

    log_event(
        "ORDER_RECEIVED",
        correlation_id=correlation_id,
        usuario_id=usuario_id,
        ativo=ativo_codigo,
        tipo_operacao=tipo_operacao,
        quantidade=quantidade,
        preco_limite=str(preco_limite),
        client_order_id=client_order_id,
    )

    # 0. Checagem rápida de idempotência antes de abrir locks
    if client_order_id:
        existente = (
            db.query(Ordem)
            .filter(
                Ordem.usuario_id == usuario_id,
                Ordem.client_order_id == client_order_id,
            )
            .first()
        )
        if existente is not None:
            ativo_existente = db.query(Ativo).filter(Ativo.id == existente.ativo_id).first()
            latency_ms = (time.perf_counter() - started) * 1000.0
            metrics.record_order(latency_ms, accepted=True, trades_count=0, idempotent=True)
            log_event(
                "ORDER_IDEMPOTENT_REPLAY",
                correlation_id=correlation_id,
                usuario_id=usuario_id,
                ordem_id=existente.id,
                client_order_id=client_order_id,
            )
            return MatchingResult(
                ordem=existente,
                ativo=ativo_existente,
                trades=_carregar_trades_da_ordem(db, existente, ativo_existente.codigo),
                affected_user_ids=set(),
                idempotente=True,
                mensagem="Requisição idempotente: retornando resultado da ordem já processada",
            )

    try:
        # 1. Lock no Ativo (serializa o livro de ofertas para este ativo)
        ativo = _for_update(
            db.query(Ativo).filter(Ativo.codigo == ativo_codigo),
            db,
        ).first()
        if ativo is None:
            latency_ms = (time.perf_counter() - started) * 1000.0
            metrics.record_order(latency_ms, accepted=False)
            raise HTTPException(status_code=404, detail="Ativo não encontrado")

        # Re-checa idempotência dentro do lock do ativo para corridas simultâneas
        if client_order_id:
            existente = (
                db.query(Ordem)
                .filter(
                    Ordem.usuario_id == usuario_id,
                    Ordem.client_order_id == client_order_id,
                )
                .first()
            )
            if existente is not None:
                latency_ms = (time.perf_counter() - started) * 1000.0
                metrics.record_order(latency_ms, accepted=True, trades_count=0, idempotent=True)
                return MatchingResult(
                    ordem=existente,
                    ativo=ativo,
                    trades=_carregar_trades_da_ordem(db, existente, ativo.codigo),
                    affected_user_ids=set(),
                    idempotente=True,
                    mensagem="Requisição idempotente: retornando resultado da ordem já processada",
                )

        # 2. Busca e trava ordens contrárias compatíveis em prioridade Preço-Tempo
        if tipo_operacao == "COMPRA":
            cand_query = (
                db.query(Ordem)
                .filter(
                    Ordem.ativo_id == ativo.id,
                    Ordem.tipo_operacao == "VENDA",
                    Ordem.status.in_(("ABERTA", "PARCIALMENTE_EXECUTADA")),
                    Ordem.preco_limite <= preco_limite,
                )
                .order_by(Ordem.preco_limite.asc(), Ordem.sequencia.asc())
            )
        else:
            cand_query = (
                db.query(Ordem)
                .filter(
                    Ordem.ativo_id == ativo.id,
                    Ordem.tipo_operacao == "COMPRA",
                    Ordem.status.in_(("ABERTA", "PARCIALMENTE_EXECUTADA")),
                    Ordem.preco_limite >= preco_limite,
                )
                .order_by(Ordem.preco_limite.desc(), Ordem.sequencia.asc())
            )
        candidatas = _for_update(cand_query, db).all()

        # Self-Trade Prevention (STP): impede cruzar oferta aberta do próprio investidor
        if any(cand.usuario_id == usuario_id for cand in candidatas):
            db.rollback()
            latency_ms = (time.perf_counter() - started) * 1000.0
            metrics.record_order(latency_ms, accepted=False)
            log_event(
                "ORDER_REJECTED",
                level="WARNING",
                correlation_id=correlation_id,
                usuario_id=usuario_id,
                ativo=ativo_codigo,
                reason="SELF_TRADE_PREVENTED",
            )
            raise HTTPException(
                status_code=409,
                detail="Auto-negociação não permitida: a ordem cruza uma oferta aberta sua no livro.",
            )

        # 3. Trava TODAS as carteiras envolvidas em ordem crescente de usuario_id (anti-deadlock)
        user_ids_envolvidos = sorted({usuario_id} | {c.usuario_id for c in candidatas})
        carteiras_list = _for_update(
            db.query(Carteira)
            .filter(Carteira.usuario_id.in_(user_ids_envolvidos))
            .order_by(Carteira.usuario_id.asc()),
            db,
        ).all()
        carteiras_por_usuario: dict[int, Carteira] = {c.usuario_id: c for c in carteiras_list}

        carteira_autor = carteiras_por_usuario.get(usuario_id)
        if carteira_autor is None:
            db.rollback()
            latency_ms = (time.perf_counter() - started) * 1000.0
            metrics.record_order(latency_ms, accepted=False)
            raise HTTPException(status_code=404, detail="Carteira não encontrada")

        # 4. Trava TODAS as posições envolvidas para este ativo em ordem crescente de carteira_id
        carteira_ids = sorted(c.id for c in carteiras_list)
        posicoes_list = _for_update(
            db.query(Posicao)
            .filter(
                Posicao.carteira_id.in_(carteira_ids),
                Posicao.ativo_id == ativo.id,
            )
            .order_by(Posicao.carteira_id.asc()),
            db,
        ).all()
        posicoes_por_carteira: dict[int, Posicao] = {p.carteira_id: p for p in posicoes_list}

        # 5. Validação de saldo / quantidade disponível e reserva atômica
        valor_reserva_inicial = Decimal("0.00")
        if tipo_operacao == "COMPRA":
            valor_reserva_inicial = _q2(preco_limite * quantidade)
            if Decimal(carteira_autor.saldo_disponivel) < valor_reserva_inicial:
                db.rollback()
                latency_ms = (time.perf_counter() - started) * 1000.0
                metrics.record_order(latency_ms, accepted=False)
                log_event(
                    "ORDER_REJECTED",
                    level="WARNING",
                    correlation_id=correlation_id,
                    usuario_id=usuario_id,
                    ativo=ativo_codigo,
                    reason="INSUFFICIENT_BALANCE",
                )
                raise HTTPException(
                    status_code=400,
                    detail="Saldo disponível insuficiente para reservar esta ordem de compra.",
                )
            carteira_autor.saldo_disponivel = _q2(
                Decimal(carteira_autor.saldo_disponivel) - valor_reserva_inicial
            )
            carteira_autor.saldo_reservado = _q2(
                Decimal(carteira_autor.saldo_reservado) + valor_reserva_inicial
            )
        else:
            pos_autor = posicoes_por_carteira.get(carteira_autor.id)
            qtd_disponivel = (
                (pos_autor.quantidade - pos_autor.quantidade_reservada)
                if pos_autor is not None
                else 0
            )
            if qtd_disponivel < quantidade:
                db.rollback()
                latency_ms = (time.perf_counter() - started) * 1000.0
                metrics.record_order(latency_ms, accepted=False)
                log_event(
                    "ORDER_REJECTED",
                    level="WARNING",
                    correlation_id=correlation_id,
                    usuario_id=usuario_id,
                    ativo=ativo_codigo,
                    reason="INSUFFICIENT_SHARES",
                )
                raise HTTPException(
                    status_code=400,
                    detail="Quantidade de ações disponíveis insuficiente para venda.",
                )
            pos_autor.quantidade_reservada += quantidade

        # 6. Insere a ordem no livro de ofertas com sequência autoritativa
        agora = utc_now()
        ordem_kwargs: dict[str, Any] = dict(
            usuario_id=usuario_id,
            ativo_id=ativo.id,
            tipo_operacao=tipo_operacao,
            quantidade=quantidade,
            quantidade_executada=0,
            preco_limite=preco_limite,
            valor_reservado=valor_reserva_inicial,
            status="ABERTA",
            client_order_id=client_order_id,
            data_criacao=agora,
            atualizada_em=agora,
        )
        if _is_sqlite(db):
            ordem_kwargs["sequencia"] = _next_sqlite_seq(db)

        nova_ordem = Ordem(**ordem_kwargs)
        db.add(nova_ordem)
        db.flush()

        registrar_auditoria(
            db,
            correlation_id,
            "ORDER_RECEIVED",
            ordem_id=nova_ordem.id,
            usuario_id=usuario_id,
            detalhes={
                "ativo": ativo.codigo,
                "tipo": tipo_operacao,
                "quantidade": quantidade,
                "preco_limite": float(preco_limite),
            },
        )
        registrar_auditoria(
            db,
            correlation_id,
            "ORDER_VALIDATED",
            ordem_id=nova_ordem.id,
            usuario_id=usuario_id,
            detalhes={
                "valor_reservado": float(valor_reserva_inicial),
                "sequencia": int(nova_ordem.sequencia),
            },
        )
        registrar_auditoria(
            db,
            correlation_id,
            "ORDER_BOOK_INSERTED",
            ordem_id=nova_ordem.id,
            usuario_id=usuario_id,
            detalhes={"status": nova_ordem.status},
        )

        # 7. Loop de Casamento (Matching Engine — Price-Time Priority)
        trades_executados: list[TradeExecution] = []
        affected_users: set[int] = {usuario_id}

        for contraparte in candidatas:
            restante_nova = nova_ordem.quantidade - nova_ordem.quantidade_executada
            if restante_nova <= 0:
                break

            restante_contra = contraparte.quantidade - contraparte.quantidade_executada
            if restante_contra <= 0:
                continue

            qtd_trade = min(restante_nova, restante_contra)
            # Regra 6: preço da ordem passiva (maker) já presente no livro
            preco_execucao = _q2(Decimal(contraparte.preco_limite))
            valor_total = _q2(preco_execucao * qtd_trade)

            if nova_ordem.tipo_operacao == "COMPRA":
                ordem_compra, ordem_venda = nova_ordem, contraparte
            else:
                ordem_compra, ordem_venda = contraparte, nova_ordem

            comprador_id = ordem_compra.usuario_id
            vendedor_id = ordem_venda.usuario_id
            carteira_comprador = carteiras_por_usuario[comprador_id]
            carteira_vendedor = carteiras_por_usuario[vendedor_id]

            registrar_auditoria(
                db,
                correlation_id,
                "MATCH_FOUND",
                ordem_id=nova_ordem.id,
                usuario_id=usuario_id,
                detalhes={
                    "ordem_compra_id": ordem_compra.id,
                    "ordem_venda_id": ordem_venda.id,
                    "quantidade": qtd_trade,
                    "preco_execucao": float(preco_execucao),
                },
            )

            # Liquidação do Comprador: consome reserva e devolve melhoria de preço
            reserva_consumida = _q2(Decimal(ordem_compra.preco_limite) * qtd_trade)
            estorno_melhoria = _q2(reserva_consumida - valor_total)
            carteira_comprador.saldo_reservado = _q2(
                Decimal(carteira_comprador.saldo_reservado) - reserva_consumida
            )
            carteira_comprador.saldo_disponivel = _q2(
                Decimal(carteira_comprador.saldo_disponivel) + estorno_melhoria
            )
            ordem_compra.valor_reservado = _q2(
                Decimal(ordem_compra.valor_reservado) - reserva_consumida
            )

            pos_comprador = posicoes_por_carteira.get(carteira_comprador.id)
            if pos_comprador is None:
                pos_comprador = Posicao(
                    carteira_id=carteira_comprador.id,
                    ativo_id=ativo.id,
                    quantidade=qtd_trade,
                    quantidade_reservada=0,
                    preco_medio=preco_execucao,
                )
                db.add(pos_comprador)
                db.flush()
                posicoes_por_carteira[carteira_comprador.id] = pos_comprador
            else:
                nova_qtd = pos_comprador.quantidade + qtd_trade
                custo_anterior = Decimal(pos_comprador.quantidade) * Decimal(pos_comprador.preco_medio)
                novo_pm = _q2((custo_anterior + valor_total) / Decimal(nova_qtd))
                pos_comprador.quantidade = nova_qtd
                pos_comprador.preco_medio = novo_pm

            # Liquidação do Vendedor: recebe valor_total e baixa ações reservadas
            carteira_vendedor.saldo_disponivel = _q2(
                Decimal(carteira_vendedor.saldo_disponivel) + valor_total
            )
            pos_vendedor = posicoes_por_carteira[carteira_vendedor.id]
            pos_vendedor.quantidade -= qtd_trade
            pos_vendedor.quantidade_reservada -= qtd_trade
            if pos_vendedor.quantidade == 0:
                pos_vendedor.preco_medio = Decimal("0.00")

            # Atualiza status das duas ordens
            agora_trade = utc_now()
            ordem_compra.quantidade_executada += qtd_trade
            ordem_compra.status = (
                "EXECUTADA"
                if ordem_compra.quantidade_executada == ordem_compra.quantidade
                else "PARCIALMENTE_EXECUTADA"
            )
            ordem_compra.atualizada_em = agora_trade

            ordem_venda.quantidade_executada += qtd_trade
            ordem_venda.status = (
                "EXECUTADA"
                if ordem_venda.quantidade_executada == ordem_venda.quantidade
                else "PARCIALMENTE_EXECUTADA"
            )
            ordem_venda.atualizada_em = agora_trade

            # Atualiza cotação e volume do ativo
            ativo.preco_atual = preco_execucao
            ativo.volume_negociado = int(ativo.volume_negociado) + qtd_trade
            ativo.ultima_atualizacao = agora_trade

            # Registra negociação persistida
            negociacao = Negociacao(
                ordem_compra_id=ordem_compra.id,
                ordem_venda_id=ordem_venda.id,
                comprador_id=comprador_id,
                vendedor_id=vendedor_id,
                ativo_id=ativo.id,
                quantidade=qtd_trade,
                preco_execucao=preco_execucao,
                valor_total=valor_total,
                data_execucao=agora_trade,
            )
            db.add(negociacao)
            db.flush()

            # Registra auditoria para ambas as ordens envolvidas
            for oid in {ordem_compra.id, ordem_venda.id}:
                registrar_auditoria(
                    db,
                    correlation_id,
                    "TRADE_EXECUTED",
                    ordem_id=oid,
                    negociacao_id=negociacao.id,
                    usuario_id=comprador_id if oid == ordem_compra.id else vendedor_id,
                    detalhes={
                        "ativo": ativo.codigo,
                        "quantidade": qtd_trade,
                        "preco_execucao": float(preco_execucao),
                        "valor_total": float(valor_total),
                    },
                )
                registrar_auditoria(
                    db,
                    correlation_id,
                    "PORTFOLIO_UPDATED",
                    ordem_id=oid,
                    negociacao_id=negociacao.id,
                    usuario_id=comprador_id if oid == ordem_compra.id else vendedor_id,
                    detalhes={
                        "comprador_id": comprador_id,
                        "vendedor_id": vendedor_id,
                        "estorno_melhoria_preco": float(estorno_melhoria),
                    },
                )

            affected_users.add(comprador_id)
            affected_users.add(vendedor_id)
            trades_executados.append(
                TradeExecution(
                    negociacao_id=negociacao.id,
                    ordem_compra_id=ordem_compra.id,
                    ordem_venda_id=ordem_venda.id,
                    ativo_codigo=ativo.codigo,
                    comprador_id=comprador_id,
                    vendedor_id=vendedor_id,
                    quantidade=qtd_trade,
                    preco_execucao=float(preco_execucao),
                    valor_total=float(valor_total),
                    data_execucao=agora_trade.isoformat(),
                )
            )

            log_event(
                "TRADE_EXECUTED",
                correlation_id=correlation_id,
                negociacao_id=negociacao.id,
                ativo=ativo.codigo,
                quantidade=qtd_trade,
                preco_execucao=float(preco_execucao),
                comprador_id=comprador_id,
                vendedor_id=vendedor_id,
            )

        db.commit()
        db.refresh(nova_ordem)
        db.refresh(ativo)

        latency_ms = (time.perf_counter() - started) * 1000.0
        metrics.record_order(
            latency_ms,
            accepted=True,
            trades_count=len(trades_executados),
            idempotent=False,
        )

        if nova_ordem.status == "EXECUTADA":
            mensagem = f"Ordem totalmente executada ({len(trades_executados)} negociação(ões))."
        elif nova_ordem.status == "PARCIALMENTE_EXECUTADA":
            mensagem = (
                f"Ordem parcialmente executada ({nova_ordem.quantidade_executada}/{nova_ordem.quantidade}); "
                "restante mantido no livro de ofertas."
            )
        else:
            mensagem = "Ordem aberta e inserida no livro de ofertas."

        log_event(
            "ORDER_PROCESSED",
            correlation_id=correlation_id,
            ordem_id=nova_ordem.id,
            status=nova_ordem.status,
            trades_count=len(trades_executados),
            latency_ms=round(latency_ms, 2),
        )

        return MatchingResult(
            ordem=nova_ordem,
            ativo=ativo,
            trades=trades_executados,
            affected_user_ids=affected_users,
            idempotente=False,
            mensagem=mensagem,
        )

    except IntegrityError:
        db.rollback()
        # Corrida exata de client_order_id duplicado: retorna ordem já confirmada
        if client_order_id:
            existente = (
                db.query(Ordem)
                .filter(
                    Ordem.usuario_id == usuario_id,
                    Ordem.client_order_id == client_order_id,
                )
                .first()
            )
            if existente is not None:
                ativo_existente = db.query(Ativo).filter(Ativo.id == existente.ativo_id).first()
                latency_ms = (time.perf_counter() - started) * 1000.0
                metrics.record_order(latency_ms, accepted=True, trades_count=0, idempotent=True)
                return MatchingResult(
                    ordem=existente,
                    ativo=ativo_existente,
                    trades=_carregar_trades_da_ordem(db, existente, ativo_existente.codigo),
                    affected_user_ids=set(),
                    idempotente=True,
                    mensagem="Requisição idempotente: retornando resultado da ordem já processada",
                )
        metrics.inc_db_error()
        raise HTTPException(status_code=409, detail="Conflito de integridade ao registrar ordem.")
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        metrics.inc_db_error()
        raise


def cancelar_ordem(
    db: Session,
    *,
    ordem_id: int,
    usuario_id: int,
    correlation_id: str,
) -> tuple[Ordem, Ativo]:
    """Cancela ordem aberta/parcial do usuário autenticado e estorna a reserva restante."""
    ordem_probe = db.query(Ordem).filter(Ordem.id == ordem_id).first()
    if ordem_probe is None:
        raise HTTPException(status_code=404, detail="Ordem não encontrada")
    if ordem_probe.usuario_id != usuario_id:
        raise HTTPException(
            status_code=403,
            detail="Acesso negado: você só pode cancelar suas próprias ordens.",
        )

    # Segue a mesma hierarquia de locks: Ativo -> Ordem -> Carteira -> Posição
    ativo = _for_update(db.query(Ativo).filter(Ativo.id == ordem_probe.ativo_id), db).first()
    ordem = _for_update(db.query(Ordem).filter(Ordem.id == ordem_id), db).first()
    if ordem.status not in ("ABERTA", "PARCIALMENTE_EXECUTADA"):
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Ordem com estado {ordem.status} não pode ser cancelada.",
        )

    carteira = _for_update(
        db.query(Carteira).filter(Carteira.usuario_id == usuario_id),
        db,
    ).first()

    if ordem.tipo_operacao == "COMPRA":
        estorno = _q2(Decimal(ordem.valor_reservado))
        carteira.saldo_reservado = _q2(Decimal(carteira.saldo_reservado) - estorno)
        carteira.saldo_disponivel = _q2(Decimal(carteira.saldo_disponivel) + estorno)
        ordem.valor_reservado = Decimal("0.00")
    else:
        qtd_restante = ordem.quantidade - ordem.quantidade_executada
        posicao = _for_update(
            db.query(Posicao).filter(
                Posicao.carteira_id == carteira.id,
                Posicao.ativo_id == ativo.id,
            ),
            db,
        ).first()
        if posicao is not None:
            posicao.quantidade_reservada = max(0, posicao.quantidade_reservada - qtd_restante)

    ordem.status = "CANCELADA"
    ordem.atualizada_em = utc_now()

    registrar_auditoria(
        db,
        correlation_id,
        "ORDER_CANCELLED",
        ordem_id=ordem.id,
        usuario_id=usuario_id,
        detalhes={"ativo": ativo.codigo, "quantidade_executada": ordem.quantidade_executada},
    )
    registrar_auditoria(
        db,
        correlation_id,
        "PORTFOLIO_UPDATED",
        ordem_id=ordem.id,
        usuario_id=usuario_id,
        detalhes={"motivo": "CANCELAMENTO_ORDEM"},
    )

    db.commit()
    db.refresh(ordem)
    metrics.inc_order_cancelled()
    log_event(
        "ORDER_CANCELLED",
        correlation_id=correlation_id,
        ordem_id=ordem.id,
        usuario_id=usuario_id,
        ativo=ativo.codigo,
    )
    return ordem, ativo
