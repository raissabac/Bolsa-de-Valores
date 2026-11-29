from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RegisterRequest(BaseModel):
    nome: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=100)
    senha: str = Field(min_length=4, max_length=128)

    @field_validator("nome")
    @classmethod
    def validar_nome(cls, value: str) -> str:
        clean = value.strip()
        if len(clean) < 2:
            raise ValueError("Informe um nome válido com ao menos 2 caracteres.")
        return clean

    @field_validator("email")
    @classmethod
    def validar_email(cls, value: str) -> str:
        clean = value.strip().lower()
        if "@" not in clean or "." not in clean.split("@")[-1]:
            raise ValueError("Informe um endereço de e-mail válido.")
        return clean


class LoginRequest(BaseModel):
    email: str
    senha: str

    @field_validator("email")
    @classmethod
    def normalizar_email(cls, value: str) -> str:
        return value.strip().lower()


class InvestidorSchema(BaseModel):
    id: int
    nome: str
    email: str
    eh_agente: bool = False

    model_config = ConfigDict(from_attributes=True)


class LoginResponse(BaseModel):
    sucesso: bool
    token_sessao: str
    expira_em: str
    investidor: InvestidorSchema


class AtivoSchema(BaseModel):
    id: int
    codigo: str
    nome_empresa: str
    preco_inicial: float
    preco_atual: float
    variacao_percentual: float
    volume_negociado: int
    melhor_compra: float | None = None
    melhor_venda: float | None = None


class PosicaoSchema(BaseModel):
    ativo_codigo: str
    ativo_nome: str
    quantidade: int
    quantidade_reservada: int
    quantidade_disponivel: int
    preco_medio: float
    preco_atual: float
    valor_atual: float
    lucro_prejuizo: float
    variacao_percentual: float


class CarteiraResponse(BaseModel):
    investidor_id: int
    saldo_disponivel: float
    saldo_reservado: float
    patrimonio_total: float
    custo_total_posicoes: float
    lucro_prejuizo_total: float
    rentabilidade_percentual: float
    posicoes: list[PosicaoSchema]


class OrdemRequest(BaseModel):
    ativo_codigo: str = Field(min_length=1, max_length=10)
    tipo_operacao: Literal["COMPRA", "VENDA"]
    quantidade: int = Field(gt=0, le=1_000_000)
    preco_limite: Decimal = Field(gt=Decimal("0"), le=Decimal("1000000.00"))
    client_order_id: str | None = Field(default=None, max_length=64)

    @field_validator("ativo_codigo")
    @classmethod
    def normalizar_codigo(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("preco_limite")
    @classmethod
    def validar_precisao_preco(cls, value: Decimal) -> Decimal:
        normalized = value.normalize()
        exponent = normalized.as_tuple().exponent
        if isinstance(exponent, int) and exponent < -2:
            raise ValueError("O preço limite deve ter no máximo duas casas decimais.")
        return value.quantize(Decimal("0.01"))

    @field_validator("client_order_id")
    @classmethod
    def limpar_client_order_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = value.strip()
        return clean or None


class NegociacaoResumoSchema(BaseModel):
    negociacao_id: int
    ativo_codigo: str
    quantidade: int
    preco_execucao: float
    valor_total: float
    comprador_id: int
    vendedor_id: int
    data_execucao: str


class OrdemResponse(BaseModel):
    ordem_id: int
    sequencia: int
    ativo_codigo: str
    tipo_operacao: str
    quantidade: int
    quantidade_executada: int
    quantidade_restante: int
    preco_limite: float
    status: str
    mensagem: str
    data_registro: str
    client_order_id: str | None = None
    idempotente: bool = False
    correlation_id: str | None = None
    negociacoes: list[NegociacaoResumoSchema] = Field(default_factory=list)


class OrdemAbertaSchema(BaseModel):
    ordem_id: int
    sequencia: int
    ativo_codigo: str
    tipo_operacao: str
    quantidade: int
    quantidade_executada: int
    quantidade_restante: int
    preco_limite: float
    status: str
    data_registro: str
    client_order_id: str | None = None


class LivroOfertasItemSchema(BaseModel):
    ordem_id: int
    sequencia: int
    quantidade_restante: int
    preco_limite: float
    data_registro: str


class LivroOfertasAtivoSchema(BaseModel):
    ativo_codigo: str
    nome_empresa: str
    preco_atual: float
    melhor_compra: float | None
    melhor_venda: float | None
    compras: list[LivroOfertasItemSchema]
    vendas: list[LivroOfertasItemSchema]


class NegociacaoSchema(BaseModel):
    negociacao_id: int
    ordem_compra_id: int
    ordem_venda_id: int
    ativo_codigo: str
    comprador_nome: str
    vendedor_nome: str
    quantidade: int
    preco_execucao: float
    valor_total: float
    data_execucao: str


class RankingItemSchema(BaseModel):
    posicao: int
    investidor_id: int
    nome: str
    eh_agente: bool
    saldo_disponivel: float
    saldo_reservado: float
    valor_em_acoes: float
    patrimonio_total: float
    rentabilidade_percentual: float


class EventoEconomicoCreateRequest(BaseModel):
    ativo_codigo: str | None = Field(default=None, max_length=10)
    titulo: str = Field(min_length=4, max_length=140)
    descricao: str = Field(min_length=6, max_length=500)
    impacto: Literal["POSITIVO", "NEGATIVO", "NEUTRO"]
    intensidade: Decimal = Field(default=Decimal("0.04"), ge=Decimal("0.00"), le=Decimal("0.50"))
    origem: str = Field(default="MERCADO", max_length=40)

    @field_validator("ativo_codigo")
    @classmethod
    def normalizar_ativo(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return value.strip().upper()


class EventoEconomicoSchema(BaseModel):
    id: int
    ativo_codigo: str | None
    titulo: str
    descricao: str
    impacto: str
    intensidade: float
    origem: str
    data_criacao: str


class EventoAuditoriaSchema(BaseModel):
    id: int
    correlation_id: str
    ordem_id: int | None
    negociacao_id: int | None
    usuario_id: int | None
    tipo_evento: str
    detalhes: str | None
    data_criacao: str


class RastreamentoOrdemResponse(BaseModel):
    ordem_id: int
    status_atual: str
    eventos: list[EventoAuditoriaSchema]


class OnlineInvestorSchema(BaseModel):
    usuario_id: int
    nome: str
    eh_agente: bool


class OnlineUsersResponse(BaseModel):
    conexoes_ativas: int
    investidores_online: int
    usuarios: list[OnlineInvestorSchema]
