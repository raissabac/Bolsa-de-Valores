from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from config import INITIAL_CAPITAL_BRL
from database import get_db
from models import Carteira, Sessao, Usuario
from observability import log_event
from schemas import InvestidorSchema, LoginRequest, LoginResponse, RegisterRequest
from security import (
    criar_sessao,
    hash_password,
    obter_sessao_por_token,
    obter_usuario_objeto,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["Autenticação"])


@router.post("/register", response_model=LoginResponse, status_code=201)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    correlation_id = getattr(request.state, "correlation_id", None)
    existente = db.query(Usuario).filter(Usuario.email == payload.email).first()
    if existente is not None:
        raise HTTPException(status_code=409, detail="Já existe um investidor cadastrado com este e-mail.")

    usuario = Usuario(
        nome=payload.nome,
        email=payload.email,
        senha_hash=hash_password(payload.senha),
        eh_agente=False,
    )
    db.add(usuario)
    db.flush()

    carteira = Carteira(
        usuario_id=usuario.id,
        saldo_disponivel=Decimal(INITIAL_CAPITAL_BRL),
        saldo_reservado=Decimal("0.00"),
    )
    db.add(carteira)
    db.commit()
    db.refresh(usuario)

    token_plain, sessao = criar_sessao(db, usuario.id)
    log_event(
        "USER_REGISTERED",
        correlation_id=correlation_id,
        usuario_id=usuario.id,
    )
    return LoginResponse(
        sucesso=True,
        token_sessao=token_plain,
        expira_em=sessao.expira_em.isoformat(),
        investidor=InvestidorSchema.model_validate(usuario),
    )


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    correlation_id = getattr(request.state, "correlation_id", None)
    usuario = db.query(Usuario).filter(Usuario.email == payload.email).first()
    if usuario is None or not verify_password(payload.senha, usuario.senha_hash):
        log_event(
            "LOGIN_FAILED",
            level="WARNING",
            correlation_id=correlation_id,
            email=payload.email,
        )
        raise HTTPException(status_code=401, detail="Credenciais inválidas")

    token_plain, sessao = criar_sessao(db, usuario.id)
    log_event(
        "LOGIN_SUCCESS",
        correlation_id=correlation_id,
        usuario_id=usuario.id,
        eh_agente=usuario.eh_agente,
    )
    return LoginResponse(
        sucesso=True,
        token_sessao=token_plain,
        expira_em=sessao.expira_em.isoformat(),
        investidor=InvestidorSchema.model_validate(usuario),
    )


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    sessao: Sessao = Depends(obter_sessao_por_token),
    db: Session = Depends(get_db),
):
    """Revoga a sessão usada para autenticar esta requisição."""
    correlation_id = getattr(request.state, "correlation_id", None)
    sessao.revogada = True
    db.commit()
    log_event(
        "LOGOUT_SUCCESS",
        correlation_id=correlation_id,
        usuario_id=sessao.usuario_id,
    )
    return Response(status_code=204)


@router.get("/me", response_model=InvestidorSchema)
def meu_perfil(usuario: Usuario = Depends(obter_usuario_objeto)):
    """Valida a sessão atual e retorna os dados do investidor autenticado."""
    return InvestidorSchema.model_validate(usuario)
