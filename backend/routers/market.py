from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from database import get_db
from models import Ativo, Carteira, Negociacao, Ordem, Posicao, Usuario
from schemas import (
    AtivoSchema,
    LivroOfertasAtivoSchema,
    LivroOfertasItemSchema,
    NegociacaoSchema,
    OnlineUsersResponse,
    RankingItemSchema,
)
from websocket_manager import manager

router = APIRouter(tags=["Mercado"])


@router.get("/ativos", response_model=list[AtivoSchema])
def listar_ativos(db: Session = Depends(get_db)):
    ativos = db.query(Ativo).order_by(Ativo.id.asc()).all()

    melhores_compras = dict(
        db.query(Ordem.ativo_id, func.max(Ordem.preco_limite))
        .filter(
            Ordem.tipo_operacao == "COMPRA",
            Ordem.status.in_(("ABERTA", "PARCIALMENTE_EXECUTADA")),
        )
        .group_by(Ordem.ativo_id)
        .all()
    )
    melhores_vendas = dict(
        db.query(Ordem.ativo_id, func.min(Ordem.preco_limite))
        .filter(
            Ordem.tipo_operacao == "VENDA",
            Ordem.status.in_(("ABERTA", "PARCIALMENTE_EXECUTADA")),
        )
        .group_by(Ordem.ativo_id)
        .all()
    )

    resultado: list[AtivoSchema] = []
    for ativo in ativos:
        inicial = float(ativo.preco_inicial)
        atual = float(ativo.preco_atual)
        variacao = round(((atual - inicial) / inicial) * 100.0, 2) if inicial > 0 else 0.0
        bid = melhores_compras.get(ativo.id)
        ask = melhores_vendas.get(ativo.id)
        resultado.append(
            AtivoSchema(
                id=ativo.id,
                codigo=ativo.codigo,
                nome_empresa=ativo.nome_empresa,
                preco_inicial=inicial,
                preco_atual=atual,
                variacao_percentual=variacao,
                volume_negociado=int(ativo.volume_negociado),
                melhor_compra=float(bid) if bid is not None else None,
                melhor_venda=float(ask) if ask is not None else None,
            )
        )
    return resultado


@router.get("/livro-ofertas", response_model=list[LivroOfertasAtivoSchema])
def consultar_livro_ofertas(
    ativo_codigo: str | None = Query(default=None),
    limit_per_side: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Retorna o livro de ofertas ordenado por prioridade Preço-Tempo (Bids desc, Asks asc)."""
    ativos_query = db.query(Ativo).order_by(Ativo.id.asc())
    if ativo_codigo:
        ativos_query = ativos_query.filter(Ativo.codigo == ativo_codigo.strip().upper())
    ativos = ativos_query.all()

    livros: list[LivroOfertasAtivoSchema] = []
    for ativo in ativos:
        compras = (
            db.query(Ordem)
            .filter(
                Ordem.ativo_id == ativo.id,
                Ordem.tipo_operacao == "COMPRA",
                Ordem.status.in_(("ABERTA", "PARCIALMENTE_EXECUTADA")),
            )
            .order_by(Ordem.preco_limite.desc(), Ordem.sequencia.asc())
            .limit(limit_per_side)
            .all()
        )
        vendas = (
            db.query(Ordem)
            .filter(
                Ordem.ativo_id == ativo.id,
                Ordem.tipo_operacao == "VENDA",
                Ordem.status.in_(("ABERTA", "PARCIALMENTE_EXECUTADA")),
            )
            .order_by(Ordem.preco_limite.asc(), Ordem.sequencia.asc())
            .limit(limit_per_side)
            .all()
        )
        livros.append(
            LivroOfertasAtivoSchema(
                ativo_codigo=ativo.codigo,
                nome_empresa=ativo.nome_empresa,
                preco_atual=float(ativo.preco_atual),
                melhor_compra=float(compras[0].preco_limite) if compras else None,
                melhor_venda=float(vendas[0].preco_limite) if vendas else None,
                compras=[
                    LivroOfertasItemSchema(
                        ordem_id=o.id,
                        sequencia=int(o.sequencia),
                        quantidade_restante=o.quantidade - o.quantidade_executada,
                        preco_limite=float(o.preco_limite),
                        data_registro=o.data_criacao.isoformat(),
                    )
                    for o in compras
                ],
                vendas=[
                    LivroOfertasItemSchema(
                        ordem_id=o.id,
                        sequencia=int(o.sequencia),
                        quantidade_restante=o.quantidade - o.quantidade_executada,
                        preco_limite=float(o.preco_limite),
                        data_registro=o.data_criacao.isoformat(),
                    )
                    for o in vendas
                ],
            )
        )
    return livros


@router.get("/negociacoes", response_model=list[NegociacaoSchema])
def listar_negociacoes(
    ativo_codigo: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = (
        db.query(Negociacao)
        .options(
            joinedload(Negociacao.ativo),
            joinedload(Negociacao.comprador),
            joinedload(Negociacao.vendedor),
        )
        .order_by(Negociacao.id.desc())
    )
    if ativo_codigo:
        query = query.join(Ativo).filter(Ativo.codigo == ativo_codigo.strip().upper())

    negociacoes = query.limit(limit).all()
    return [
        NegociacaoSchema(
            negociacao_id=n.id,
            ordem_compra_id=n.ordem_compra_id,
            ordem_venda_id=n.ordem_venda_id,
            ativo_codigo=n.ativo.codigo,
            comprador_nome=n.comprador.nome,
            vendedor_nome=n.vendedor.nome,
            quantidade=n.quantidade,
            preco_execucao=float(n.preco_execucao),
            valor_total=float(n.valor_total),
            data_execucao=n.data_execucao.isoformat(),
        )
        for n in negociacoes
    ]


@router.get("/ranking", response_model=list[RankingItemSchema])
def ranking_investidores(
    incluir_agentes: bool = Query(default=True),
    db: Session = Depends(get_db),
):
    """Retorna o ranking de investidores ordenado por patrimônio total."""
    query = db.query(Carteira).options(
        joinedload(Carteira.usuario),
        joinedload(Carteira.posicoes).joinedload(Posicao.ativo),
    )
    if not incluir_agentes:
        query = query.join(Usuario).filter(Usuario.eh_agente.is_(False))

    carteiras = query.all()
    itens = []
    for carteira in carteiras:
        saldo_disp = Decimal(carteira.saldo_disponivel)
        saldo_res = Decimal(carteira.saldo_reservado)
        valor_acoes = sum(
            (Decimal(p.quantidade) * Decimal(p.ativo.preco_atual) for p in carteira.posicoes if p.quantidade > 0),
            Decimal("0.00"),
        )
        patrimonio = saldo_disp + saldo_res + valor_acoes
        base_inicial = Decimal("25000.00") if carteira.usuario.eh_agente else Decimal("10000.00")
        rentabilidade = round(float(((patrimonio - base_inicial) / base_inicial) * Decimal("100")), 2)
        itens.append(
            {
                "investidor_id": carteira.usuario_id,
                "nome": carteira.usuario.nome,
                "eh_agente": carteira.usuario.eh_agente,
                "saldo_disponivel": float(saldo_disp),
                "saldo_reservado": float(saldo_res),
                "valor_em_acoes": round(float(valor_acoes), 2),
                "patrimonio_total": round(float(patrimonio), 2),
                "rentabilidade_percentual": rentabilidade,
            }
        )

    itens.sort(key=lambda item: item["patrimonio_total"], reverse=True)
    return [
        RankingItemSchema(posicao=idx, **item)
        for idx, item in enumerate(itens, start=1)
    ]


@router.get("/mercado/online", response_model=OnlineUsersResponse)
def investidores_online():
    """Retorna quantidade e lista de investidores conectados via WebSocket."""
    return OnlineUsersResponse(**manager.get_online_summary())
