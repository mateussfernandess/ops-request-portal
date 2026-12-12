"""Configuração via variáveis de ambiente (nenhum segredo fica no código)."""
import os
import secrets
import warnings
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()  # lê .env se existir (não versionado)


def _secret_key() -> str:
    key = os.getenv("OPS_SECRET_KEY")
    if key:
        return key
    warnings.warn(
        "OPS_SECRET_KEY não definida: usando chave aleatória efêmera "
        "(tokens expiram ao reiniciar). Defina-a no .env.",
        stacklevel=2,
    )
    return secrets.token_urlsafe(32)


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: os.getenv("OPS_DATABASE_URL", "sqlite:///./ops_portal.db"))
    secret_key: str = field(default_factory=_secret_key)
    token_minutes: int = field(default_factory=lambda: int(os.getenv("OPS_TOKEN_MINUTES", "60")))
    pbkdf2_iterations: int = field(default_factory=lambda: int(os.getenv("OPS_PBKDF2_ITERATIONS", "390000")))
    cookie_secure: bool = field(default_factory=lambda: os.getenv("OPS_COOKIE_SECURE", "false").lower() == "true")
    login_max_attempts: int = field(default_factory=lambda: int(os.getenv("OPS_LOGIN_MAX_ATTEMPTS", "5")))
    login_window_seconds: int = field(default_factory=lambda: int(os.getenv("OPS_LOGIN_WINDOW_SECONDS", "300")))
