"""Hash de senha (PBKDF2-SHA256, stdlib) e tokens JWT (HS256)."""
import base64
import functools
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

import jwt

ALGORITHM = "HS256"


def hash_password(password: str, iterations: int) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return f"pbkdf2_sha256${iterations}${b64(salt)}${b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt_b64, digest_b64 = stored.split("$")
    except ValueError:
        return False
    if algo != "pbkdf2_sha256":
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt_b64), int(iterations))
    return hmac.compare_digest(digest, base64.b64decode(digest_b64))


@functools.lru_cache(maxsize=4)
def _dummy_hash(iterations: int) -> str:
    return hash_password(secrets.token_urlsafe(16), iterations)


def burn_password_check(password: str, iterations: int) -> None:
    """Gasta o mesmo PBKDF2 de uma verificação real, para usuário inexistente.

    Sem isso, o login de um usuário que não existe responde bem mais rápido, e o tempo
    de resposta revela quais nomes de usuário são válidos.
    """
    verify_password(password, _dummy_hash(iterations))


def create_access_token(username: str, role: str, secret: str, minutes: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": username, "role": role, "iat": now, "exp": now + timedelta(minutes=minutes)}
    return jwt.encode(payload, secret, algorithm=ALGORITHM)


def decode_token(token: str, secret: str) -> dict | None:
    try:
        return jwt.decode(token, secret, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None
