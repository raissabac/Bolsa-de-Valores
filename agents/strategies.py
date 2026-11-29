from dataclasses import dataclass
from datetime import datetime, timezone
import random
from typing import Any


@dataclass
class OrderIntent:
    ativo_codigo: str
    tipo_operacao: str  # COMPRA | VENDA
    quantidade: int
    preco_limite: float


def _round2(value: float) -> float:
    return max(0.50, round(value, 2))


def calcular_vies_economico(ativo_codigo: str, eventos_recentes: list[dict[str, Any]]) -> float:
    """
    Calcula o viés direcional acumulado (-0.15 a +0.15) para um ativo a partir
    dos eventos econômicos ocorridos nos últimos 3 minutos.
    """
    agora = datetime.now(timezone.utc).replace(tzinfo=None)
    vies = 0.0
    for ev in eventos_recentes[:8]:
        alvo = ev.get("ativo_codigo")
        if alvo is not None and alvo != ativo_codigo:
            continue
        try:
            criado = datetime.fromisoformat(ev["data_criacao"])
            idade_s = (agora - criado).total_seconds()
            if idade_s > 180:
                continue
        except Exception:
            continue

        intensidade = float(ev.get("intensidade", 0.03))
        impacto = ev.get("impacto", "NEUTRO")
        if impacto == "POSITIVO":
            vies += intensidade
        elif impacto == "NEGATIVO":
            vies -= intensidade

    return max(-0.15, min(0.15, vies))


def _pos_disponivel(carteira: dict[str, Any], codigo: str) -> int:
    for pos in carteira.get("posicoes", []):
        if pos["ativo_codigo"] == codigo:
            return int(pos.get("quantidade_disponivel", 0))
    return 0


def _preco_medio(carteira: dict[str, Any], codigo: str) -> float:
    for pos in carteira.get("posicoes", []):
        if pos["ativo_codigo"] == codigo:
            return float(pos.get("preco_medio", 0.0))
    return 0.0


class BaseStrategy:
    perfil: str = "BASE"

    def decidir(
        self,
        ativos: list[dict[str, Any]],
        carteira: dict[str, Any],
        eventos: list[dict[str, Any]],
    ) -> list[OrderIntent]:
        raise NotImplementedError


class ConservadorStrategy(BaseStrategy):
    """
    Perfil Conservador: opera com menor frequência, quantidades pequenas (1-4),
    preços próximos à referência e proteção em eventos negativos.
    """

    perfil = "CONSERVADOR"

    def decidir(self, ativos, carteira, eventos) -> list[OrderIntent]:
        if not ativos or random.random() > 0.55:
            return []

        ativo = random.choice(ativos)
        codigo = ativo["codigo"]
        preco = float(ativo["preco_atual"])
        vies = calcular_vies_economico(codigo, eventos)
        disp_acoes = _pos_disponivel(carteira, codigo)
        saldo = float(carteira.get("saldo_disponivel", 0.0))

        # Prefere vender se o ativo subiu acima do preço médio ou há evento negativo
        pm = _preco_medio(carteira, codigo)
        quer_vender = (vies < -0.02 or (pm > 0 and preco > pm * 1.03)) and disp_acoes >= 2

        if quer_vender:
            qtd = min(disp_acoes, random.randint(1, 4))
            alvo = _round2(preco * (1.0 + random.uniform(0.005, 0.02) + vies * 0.3))
            return [OrderIntent(codigo, "VENDA", qtd, alvo)]

        qtd = random.randint(1, 4)
        alvo = _round2(preco * (1.0 - random.uniform(0.005, 0.02) + vies * 0.4))
        if saldo >= alvo * qtd:
            return [OrderIntent(codigo, "COMPRA", qtd, alvo)]
        return []


class ModeradoStrategy(BaseStrategy):
    """
    Perfil Moderado: estratégia de reversão à média + reação proporcional a notícias.
    """

    perfil = "MODERADO"

    def decidir(self, ativos, carteira, eventos) -> list[OrderIntent]:
        if not ativos or random.random() > 0.75:
            return []

        ativo = random.choice(ativos)
        codigo = ativo["codigo"]
        preco = float(ativo["preco_atual"])
        variacao = float(ativo.get("variacao_percentual", 0.0))
        vies = calcular_vies_economico(codigo, eventos)
        disp_acoes = _pos_disponivel(carteira, codigo)
        saldo = float(carteira.get("saldo_disponivel", 0.0))

        # Reversão à média combinada com o viés do evento econômico
        score_compra = (-variacao / 100.0) + vies + random.uniform(-0.02, 0.02)
        qtd = random.randint(2, 8)

        if score_compra >= 0:
            ask = ativo.get("melhor_venda")
            base = float(ask) if ask and random.random() < 0.45 else preco
            alvo = _round2(base * (1.0 + random.uniform(-0.01, 0.015) + vies * 0.5))
            if saldo >= alvo * qtd:
                return [OrderIntent(codigo, "COMPRA", qtd, alvo)]
        elif disp_acoes >= 2:
            qtd = min(disp_acoes, qtd)
            bid = ativo.get("melhor_compra")
            base = float(bid) if bid and random.random() < 0.45 else preco
            alvo = _round2(base * (1.0 + random.uniform(-0.015, 0.01) + vies * 0.5))
            return [OrderIntent(codigo, "VENDA", qtd, alvo)]
        return []


class AgressivoStrategy(BaseStrategy):
    """
    Perfil Agressivo (Momentum): alta frequência, cruza o spread para gerar
    negociações reais e reage intensamente a eventos econômicos.
    """

    perfil = "AGRESSIVO"

    def decidir(self, ativos, carteira, eventos) -> list[OrderIntent]:
        if not ativos:
            return []

        ativo = random.choice(ativos)
        codigo = ativo["codigo"]
        preco = float(ativo["preco_atual"])
        vies = calcular_vies_economico(codigo, eventos)
        disp_acoes = _pos_disponivel(carteira, codigo)
        saldo = float(carteira.get("saldo_disponivel", 0.0))

        prob_compra = max(0.15, min(0.85, 0.50 + vies * 4.0))
        qtd = random.randint(3, 12)

        if random.random() < prob_compra:
            ask = ativo.get("melhor_venda")
            # Cruza o ask para gerar execução imediata de trade no Matching Engine
            base = float(ask) if ask else preco
            alvo = _round2(base * (1.0 + random.uniform(0.0, 0.02) + max(0.0, vies)))
            if saldo >= alvo * qtd:
                return [OrderIntent(codigo, "COMPRA", qtd, alvo)]
        elif disp_acoes >= 2:
            qtd = min(disp_acoes, qtd)
            bid = ativo.get("melhor_compra")
            base = float(bid) if bid else preco
            alvo = _round2(base * (1.0 - random.uniform(0.0, 0.02) + min(0.0, vies)))
            return [OrderIntent(codigo, "VENDA", qtd, alvo)]
        return []


class MarketMakerStrategy(BaseStrategy):
    """
    Perfil Market Maker: provê liquidez bilateral (compra e venda) ao redor do
    preço atual em todos os ativos, ajustando o spread conforme a volatilidade.
    """

    perfil = "MARKET_MAKER"

    def decidir(self, ativos, carteira, eventos) -> list[OrderIntent]:
        if not ativos:
            return []

        ativo = random.choice(ativos)
        codigo = ativo["codigo"]
        preco = float(ativo["preco_atual"])
        vies = calcular_vies_economico(codigo, eventos)
        disp_acoes = _pos_disponivel(carteira, codigo)
        saldo = float(carteira.get("saldo_disponivel", 0.0))

        # Alarga o spread quando há notícia forte recente
        spread = 0.015 + abs(vies) * 0.5
        mid = preco * (1.0 + vies * 0.4)

        intents: list[OrderIntent] = []
        qtd_compra = random.randint(4, 10)
        preco_bid = _round2(mid * (1.0 - spread))
        if saldo >= preco_bid * qtd_compra:
            intents.append(OrderIntent(codigo, "COMPRA", qtd_compra, preco_bid))

        qtd_venda = min(disp_acoes, random.randint(4, 10))
        preco_ask = _round2(mid * (1.0 + spread))
        if qtd_venda >= 1 and preco_ask > preco_bid:
            intents.append(OrderIntent(codigo, "VENDA", qtd_venda, preco_ask))

        return intents
