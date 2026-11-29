import os


def _parse_origins(raw: str) -> list[str]:
    origins = [item.strip() for item in raw.split(",") if item.strip()]
    # Nunca permite origem curinga por padrão de segurança (Seção 8.2).
    return [origin for origin in origins if origin != "*"] or [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ]


DATABASE_URL: str = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:postgrespassword@db:5432/bolsa_db",
)

if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)
elif DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg2://", 1)

CORS_ORIGINS: list[str] = _parse_origins(
    os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://localhost:8080",
    )
)

SESSION_TTL_HOURS: int = int(os.getenv("SESSION_TTL_HOURS", "24"))
LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO").upper()
DB_POOL_SIZE: int = int(os.getenv("DB_POOL_SIZE", "20"))
DB_MAX_OVERFLOW: int = int(os.getenv("DB_MAX_OVERFLOW", "30"))
INITIAL_CAPITAL_BRL: str = os.getenv("INITIAL_CAPITAL_BRL", "10000.00")
