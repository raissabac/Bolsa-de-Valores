from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Sequence,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import relationship

from database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


ordens_sequencia_seq = Sequence("ordens_sequencia_seq", start=1)


class Usuario(Base):
    __tablename__ = "usuarios"

    id = Column(Integer, primary_key=True)
    nome = Column(String(100), nullable=False)
    email = Column(String(100), nullable=False, unique=True)
    senha_hash = Column(String(255), nullable=False)
    eh_agente = Column(Boolean, nullable=False, default=False, server_default=text("FALSE"))
    data_criacao = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    sessoes = relationship("Sessao", back_populates="usuario", cascade="all, delete-orphan")
    carteira = relationship(
        "Carteira",
        back_populates="usuario",
        uselist=False,
        cascade="all, delete-orphan",
    )
    ordens = relationship("Ordem", back_populates="usuario", cascade="all, delete-orphan")


class Sessao(Base):
    __tablename__ = "sessoes"

    id = Column(Integer, primary_key=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False)
    token_hash = Column(String(64), nullable=False, unique=True)
    expira_em = Column(DateTime, nullable=False)
    revogada = Column(Boolean, nullable=False, default=False, server_default=text("FALSE"))
    data_criacao = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    ultimo_acesso = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    usuario = relationship("Usuario", back_populates="sessoes")


class Ativo(Base):
    __tablename__ = "ativos"
    __table_args__ = (
        CheckConstraint("preco_inicial > 0", name="ck_ativos_preco_inicial_pos"),
        CheckConstraint("preco_atual > 0", name="ck_ativos_preco_atual_pos"),
        CheckConstraint("volume_negociado >= 0", name="ck_ativos_volume_nonneg"),
    )

    id = Column(Integer, primary_key=True)
    codigo = Column(String(10), nullable=False, unique=True)
    nome_empresa = Column(String(100), nullable=False)
    preco_inicial = Column(Numeric(10, 2), nullable=False)
    preco_atual = Column(Numeric(10, 2), nullable=False)
    volume_negociado = Column(BigInteger, nullable=False, default=0, server_default=text("0"))
    ultima_atualizacao = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    posicoes = relationship("Posicao", back_populates="ativo")
    ordens = relationship("Ordem", back_populates="ativo")
    negociacoes = relationship("Negociacao", back_populates="ativo")


class Carteira(Base):
    __tablename__ = "carteiras"
    __table_args__ = (
        UniqueConstraint("usuario_id", name="uq_carteiras_usuario_id"),
        CheckConstraint("saldo_disponivel >= 0", name="ck_carteiras_saldo_disp_nonneg"),
        CheckConstraint("saldo_reservado >= 0", name="ck_carteiras_saldo_res_nonneg"),
    )

    id = Column(Integer, primary_key=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False, unique=True)
    saldo_disponivel = Column(
        Numeric(14, 2),
        nullable=False,
        default=10000.00,
        server_default=text("10000.00"),
    )
    saldo_reservado = Column(
        Numeric(14, 2),
        nullable=False,
        default=0.00,
        server_default=text("0.00"),
    )

    usuario = relationship("Usuario", back_populates="carteira")
    posicoes = relationship("Posicao", back_populates="carteira", cascade="all, delete-orphan")


class Posicao(Base):
    __tablename__ = "posicoes"
    __table_args__ = (
        UniqueConstraint("carteira_id", "ativo_id", name="uq_posicoes_carteira_ativo"),
        CheckConstraint("quantidade >= 0", name="ck_posicoes_qtd_nonneg"),
        CheckConstraint(
            "quantidade_reservada >= 0 AND quantidade_reservada <= quantidade",
            name="ck_posicoes_qtd_res_valid",
        ),
        CheckConstraint("preco_medio >= 0", name="ck_posicoes_pm_nonneg"),
    )

    id = Column(Integer, primary_key=True)
    carteira_id = Column(Integer, ForeignKey("carteiras.id", ondelete="CASCADE"), nullable=False)
    ativo_id = Column(Integer, ForeignKey("ativos.id"), nullable=False)
    quantidade = Column(Integer, nullable=False, default=0, server_default=text("0"))
    quantidade_reservada = Column(Integer, nullable=False, default=0, server_default=text("0"))
    preco_medio = Column(Numeric(10, 2), nullable=False, default=0.00, server_default=text("0.00"))

    carteira = relationship("Carteira", back_populates="posicoes")
    ativo = relationship("Ativo", back_populates="posicoes")


class Ordem(Base):
    __tablename__ = "ordens"
    __table_args__ = (
        CheckConstraint("tipo_operacao IN ('COMPRA', 'VENDA')", name="ck_ordens_tipo"),
        CheckConstraint("quantidade > 0", name="ck_ordens_qtd_pos"),
        CheckConstraint(
            "quantidade_executada >= 0 AND quantidade_executada <= quantidade",
            name="ck_ordens_qtd_exec_valid",
        ),
        CheckConstraint("preco_limite > 0", name="ck_ordens_preco_pos"),
        CheckConstraint("valor_reservado >= 0", name="ck_ordens_val_res_nonneg"),
        CheckConstraint(
            "status IN ('ABERTA', 'PARCIALMENTE_EXECUTADA', 'EXECUTADA', 'CANCELADA', 'REJEITADA')",
            name="ck_ordens_status",
        ),
        Index(
            "idx_ordens_book_match",
            "ativo_id",
            "tipo_operacao",
            "status",
            "preco_limite",
            "sequencia",
        ),
    )

    id = Column(Integer, primary_key=True)
    sequencia = Column(
        BigInteger,
        ordens_sequencia_seq,
        nullable=False,
        unique=True,
        server_default=ordens_sequencia_seq.next_value(),
    )
    usuario_id = Column(Integer, ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False)
    ativo_id = Column(Integer, ForeignKey("ativos.id"), nullable=False)
    tipo_operacao = Column(String(10), nullable=False)
    quantidade = Column(Integer, nullable=False)
    quantidade_executada = Column(Integer, nullable=False, default=0, server_default=text("0"))
    preco_limite = Column(Numeric(10, 2), nullable=False)
    valor_reservado = Column(Numeric(14, 2), nullable=False, default=0.00, server_default=text("0.00"))
    status = Column(String(30), nullable=False, default="ABERTA", server_default=text("'ABERTA'"))
    client_order_id = Column(String(64), nullable=True)
    motivo_rejeicao = Column(String(255), nullable=True)
    data_criacao = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    atualizada_em = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    usuario = relationship("Usuario", back_populates="ordens")
    ativo = relationship("Ativo", back_populates="ordens")

    @property
    def quantidade_restante(self) -> int:
        return self.quantidade - self.quantidade_executada


class Negociacao(Base):
    __tablename__ = "negociacoes"
    __table_args__ = (
        CheckConstraint("quantidade > 0", name="ck_negociacoes_qtd_pos"),
        CheckConstraint("preco_execucao > 0", name="ck_negociacoes_preco_pos"),
        CheckConstraint("valor_total > 0", name="ck_negociacoes_total_pos"),
    )

    id = Column(Integer, primary_key=True)
    ordem_compra_id = Column(Integer, ForeignKey("ordens.id"), nullable=False)
    ordem_venda_id = Column(Integer, ForeignKey("ordens.id"), nullable=False)
    comprador_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    vendedor_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    ativo_id = Column(Integer, ForeignKey("ativos.id"), nullable=False)
    quantidade = Column(Integer, nullable=False)
    preco_execucao = Column(Numeric(10, 2), nullable=False)
    valor_total = Column(Numeric(14, 2), nullable=False)
    data_execucao = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    ativo = relationship("Ativo", back_populates="negociacoes")
    comprador = relationship("Usuario", foreign_keys=[comprador_id])
    vendedor = relationship("Usuario", foreign_keys=[vendedor_id])


class EventoAuditoria(Base):
    __tablename__ = "eventos_auditoria"

    id = Column(Integer, primary_key=True)
    correlation_id = Column(String(64), nullable=False)
    ordem_id = Column(Integer, ForeignKey("ordens.id", ondelete="SET NULL"), nullable=True)
    negociacao_id = Column(Integer, ForeignKey("negociacoes.id", ondelete="SET NULL"), nullable=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    tipo_evento = Column(String(50), nullable=False)
    detalhes = Column(Text, nullable=True)
    data_criacao = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )


class EventoEconomico(Base):
    __tablename__ = "eventos_economicos"
    __table_args__ = (
        CheckConstraint("impacto IN ('POSITIVO', 'NEGATIVO', 'NEUTRO')", name="ck_ev_eco_impacto"),
        CheckConstraint("intensidade >= 0 AND intensidade <= 0.50", name="ck_ev_eco_intensidade"),
    )

    id = Column(Integer, primary_key=True)
    ativo_id = Column(Integer, ForeignKey("ativos.id", ondelete="SET NULL"), nullable=True)
    titulo = Column(String(140), nullable=False)
    descricao = Column(Text, nullable=False)
    impacto = Column(String(20), nullable=False)
    intensidade = Column(Numeric(4, 2), nullable=False, default=0.03, server_default=text("0.03"))
    origem = Column(String(40), nullable=False, default="SIMULADOR", server_default=text("'SIMULADOR'"))
    data_criacao = Column(
        DateTime,
        nullable=False,
        default=utc_now,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    ativo = relationship("Ativo")
