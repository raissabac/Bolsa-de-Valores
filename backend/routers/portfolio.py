from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from database import get_db
from models import Carteira, Negociacao, Posicao
from schemas import CarteiraResponse, NegociacaoSchema, PosicaoSchema
from security import obter_usuario_por_token

router = APIRouter(tags=["Carteira"])


@router.get("/carteira", response_model=CarteiraResponse)
def consultar_carteira(
    usuario_id: int = Depends(obter_usuario_por_token),
    db: Session = Depends(get_db),
):
    carteira = (
        db.query(Carteira)
        .options(joinedload(Carteira.posicoes).joinedload(Posicao.ativo))
        .filter(Carteira.usuario_id == usuario_id)
        .first()
    )
    if carteira is None:
        raise HTTPException(status_code=404, detail="Carteira não encontrada")

    posicoes_schema: list[PosicaoSchema] = []
    valor_total_posicoes = Decimal("0.00")
    custo_total_posicoes = Decimal("0.00")

    for posicao in sorted(carteira.posicoes, key=lambda p: p.ativo.codigo):
        if posicao.quantidade <= 0:
            continue
        preco_medio = Decimal(posicao.preco_medio)
        preco_atual = Decimal(posicao.ativo.preco_atual)
        custo = Decimal(posicao.quantidade) * preco_medio
        valor_atual = Decimal(posicao.quantidade) * preco_atual
        lucro = valor_atual - custo
        variacao = (
            round(float(((preco_atual - preco_medio) / preco_medio) * Decimal("100")), 2)
            if preco_medio > 0
            else 0.0
        )

        valor_total_posicoes += valor_atual
        custo_total_posicoes += custo

        posicoes_schema.append(
            PosicaoSchema(
                ativo_codigo=posicao.ativo.codigo,
                ativo_nome=posicao.ativo.nome_empresa,
                quantidade=posicao.quantidade,
                quantidade_reservada=posicao.quantidade_reservada,
                quantidade_disponivel=posicao.quantidade - posicao.quantidade_reservada,
                preco_medio=float(preco_medio),
                preco_atual=float(preco_atual),
                valor_atual=round(float(valor_atual), 2),
                lucro_prejuizo=round(float(lucro), 2),
                variacao_percentual=variacao,
            )
        )

    saldo_disp = Decimal(carteira.saldo_disponivel)
    saldo_res = Decimal(carteira.saldo_reservado)
    patrimonio_total = saldo_disp + saldo_res + valor_total_posicoes
    lucro_total = valor_total_posicoes - custo_total_posicoes
    rentabilidade = (
        round(float((lucro_total / custo_total_posicoes) * Decimal("100")), 2)
        if custo_total_posicoes > 0
        else 0.0
    )

    return CarteiraResponse(
        investidor_id=usuario_id,
        saldo_disponivel=round(float(saldo_disp), 2),
        saldo_reservado=round(float(saldo_res), 2),
        patrimonio_total=round(float(patrimonio_total), 2),
        custo_total_posicoes=round(float(custo_total_posicoes), 2),
        lucro_prejuizo_total=round(float(lucro_total), 2),
        rentabilidade_percentual=rentabilidade,
        posicoes=posicoes_schema,
    )


@router.get("/negociacoes/minhas", response_model=list[NegociacaoSchema])
def listar_minhas_negociacoes(
    limit: int = Query(default=50, ge=1, le=200),
    usuario_id: int = Depends(obter_usuario_por_token),
    db: Session = Depends(get_db),
):
    negociacoes = (
        db.query(Negociacao)
        .options(
            joinedload(Negociacao.ativo),
            joinedload(Negociacao.comprador),
            joinedload(Negociacao.vendedor),
        )
        .filter(
            or_(
                Negociacao.comprador_id == usuario_id,
                Negociacao.vendedor_id == usuario_id,
            )
        )
        .order_by(Negociacao.id.desc())
        .limit(limit)
        .all()
    )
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
