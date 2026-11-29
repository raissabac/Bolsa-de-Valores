from datetime import timedelta
import hashlib
import secrets

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from config import SESSION_TTL_HOURS
from database import get_db
from models import Sessao, Usuario, utc_now

_SCHEME = "pbkdf2_sha256"
_ITERATIONS = 600_000
_SALT_BYTES = 16
_DIGEST_BYTES = 32
_MIN_ITERATIONS = 100_000
_MAX_ITERATIONS = 1_000_000

http_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    """Retorna um hash PBKDF2-SHA256 com salt único para armazenamento seguro."""
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        _ITERATIONS,
        dklen=_DIGEST_BYTES,
    )
    return f"{_SCHEME}${_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verifica a senha usando comparação em tempo constante."""
    try:
        scheme, iteration_text, salt_hex, digest_hex = stored_hash.split("$")
        iterations = int(iteration_text)
        salt = bytes.fromhex(salt_hex)
        expected_digest = bytes.fromhex(digest_hex)
    except (AttributeError, TypeError, ValueError):
        return False

    if (
        scheme != _SCHEME
        or not _MIN_ITERATIONS <= iterations <= _MAX_ITERATIONS
        or len(salt) != _SALT_BYTES
        or len(expected_digest) != _DIGEST_BYTES
    ):
        return False

    actual_digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations,
        dklen=_DIGEST_BYTES,
    )
    return secrets.compare_digest(actual_digest, expected_digest)


def generate_session_token() -> str:
    """Gera token Bearer criptograficamente seguro."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Deriva hash SHA-256 do token para evitar armazenamento em texto claro."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def criar_sessao(db: Session, usuario_id: int) -> tuple[str, Sessao]:
    token_plain = generate_session_token()
    agora = utc_now()
    sessao = Sessao(
        usuario_id=usuario_id,
        token_hash=hash_token(token_plain),
        expira_em=agora + timedelta(hours=SESSION_TTL_HOURS),
        revogada=False,
        data_criacao=agora,
        ultimo_acesso=agora,
    )
    db.add(sessao)
    db.commit()
    db.refresh(sessao)
    return token_plain, sessao


def validar_token_sessao(token: str, db: Session) -> Sessao | None:
    if not token or not token.strip():
        return None
    token_h = hash_token(token.strip())
    sessao = (
        db.query(Sessao)
        .filter(
            Sessao.token_hash == token_h,
            Sessao.revogada.is_(False),
        )
        .first()
    )
    if sessao is None:
        return None
    agora = utc_now()
    if sessao.expira_em <= agora:
        return None
    return sessao


def obter_sessao_por_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(http_bearer),
    db: Session = Depends(get_db),
) -> Sessao:
    """Valida o token Bearer via hash SHA-256, revogação e expiração."""
    if credentials is None or not credentials.credentials.strip():
        raise HTTPException(
            status_code=401,
            detail="Cabeçalho de autorização ausente ou malformatado",
        )

    sessao = validar_token_sessao(credentials.credentials, db)
    if sessao is None:
        raise HTTPException(
            status_code=401,
            detail="Token inválido, revogado ou sessão expirada",
        )
    return sessao


def obter_usuario_por_token(
    sessao: Sessao = Depends(obter_sessao_por_token),
) -> int:
    """Retorna o ID do usuário autenticado pela sessão."""
    return sessao.usuario_id


def obter_usuario_objeto(
    sessao: Sessao = Depends(obter_sessao_por_token),
    db: Session = Depends(get_db),
) -> Usuario:
    usuario = db.query(Usuario).filter(Usuario.id == sessao.usuario_id).first()
    if usuario is None:
        raise HTTPException(status_code=401, detail="Usuário da sessão não encontrado")
    return usuario
