import random
from typing import Any

CATALOGO_EVENTOS: list[dict[str, Any]] = [
    {
        "ativo_codigo": "ORAT",
        "titulo": "Orama Tecnologia anuncia plataforma de nuvem distribuída",
        "descricao": "Lançamento corporativo supera expectativas de analistas e eleva a projeção de receita da ORAT.",
        "impacto": "POSITIVO",
        "intensidade": 0.05,
    },
    {
        "ativo_codigo": "ORAT",
        "titulo": "Atraso na entrega de datacenter da Orama Tecnologia",
        "descricao": "Problemas logísticos adiam expansão trimestral da ORAT e geram cautela entre investidores.",
        "impacto": "NEGATIVO",
        "intensidade": 0.04,
    },
    {
        "ativo_codigo": "BAC",
        "titulo": "Bacar Business divulga lucro líquido recorde no trimestre",
        "descricao": "Crescimento de margens operacionais reforça demanda compradora pelas ações da BAC.",
        "impacto": "POSITIVO",
        "intensidade": 0.05,
    },
    {
        "ativo_codigo": "BAC",
        "titulo": "Revisão regulatória pressiona setor da Bacar Business",
        "descricao": "Novas diretrizes de conformidade aumentam custos previstos para a BAC no curto prazo.",
        "impacto": "NEGATIVO",
        "intensidade": 0.04,
    },
    {
        "ativo_codigo": "LISB",
        "titulo": "Lisboa Systems fecha contrato internacional de longa duração",
        "descricao": "Parceria estratégica amplia base de clientes recorrentes da LISB em 25%.",
        "impacto": "POSITIVO",
        "intensidade": 0.06,
    },
    {
        "ativo_codigo": "LISB",
        "titulo": "Interrupção temporária em serviço da Lisboa Systems",
        "descricao": "Incidente operacional já mitigado provoca realização de lucros no papel LISB.",
        "impacto": "NEGATIVO",
        "intensidade": 0.05,
    },
    {
        "ativo_codigo": None,
        "titulo": "Banco Central sinaliza redução gradual na taxa de juros",
        "descricao": "Cenário macroeconômico favorável estimula apetite por renda variável em todo o mercado.",
        "impacto": "POSITIVO",
        "intensidade": 0.04,
    },
    {
        "ativo_codigo": None,
        "titulo": "Indicador de inflação vem acima do consenso de mercado",
        "descricao": "Aumento da aversão a risco gera pressão vendedora generalizada sobre os ativos.",
        "impacto": "NEGATIVO",
        "intensidade": 0.04,
    },
    {
        "ativo_codigo": None,
        "titulo": "Relatório trimestral aponta estabilidade nos índices do setor",
        "descricao": "Mercado mantém equilíbrio entre oferta e demanda sem viés direcional forte.",
        "impacto": "NEUTRO",
        "intensidade": 0.01,
    },
]


def sortear_evento_economico() -> dict[str, Any]:
    evento = dict(random.choice(CATALOGO_EVENTOS))
    evento["origem"] = "AGENTE_ECONOMICO"
    return evento
