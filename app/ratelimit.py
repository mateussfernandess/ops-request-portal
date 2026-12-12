"""Limite de tentativas de login (janela deslizante em memória, por IP + usuário)."""
import time
from collections import defaultdict, deque
from collections.abc import Callable
from threading import Lock


class LoginRateLimiter:
    """Bloqueia a combinação (IP, usuário) depois de ``max_attempts`` falhas em ``window_seconds``.

    O estado fica em memória do processo: suficiente para uma instância única. Com várias
    instâncias/workers, o contador precisaria ir para um armazenamento compartilhado (ex.: Redis).
    """

    def __init__(self, max_attempts: int, window_seconds: int, clock: Callable[[], float] = time.monotonic):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._clock = clock
        self._failures: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = Lock()

    @staticmethod
    def _key(ip: str, username: str) -> tuple[str, str]:
        return ip, username.strip().lower()

    def _prune(self, key: tuple[str, str], now: float) -> deque[float]:
        attempts = self._failures[key]
        while attempts and now - attempts[0] >= self.window_seconds:
            attempts.popleft()
        if not attempts:
            del self._failures[key]
        return attempts

    def retry_after(self, ip: str, username: str) -> int:
        """Segundos até poder tentar de novo; 0 se não está bloqueado."""
        key = self._key(ip, username)
        with self._lock:
            now = self._clock()
            attempts = self._prune(key, now)
            if len(attempts) < self.max_attempts:
                return 0
            return max(1, int(attempts[0] + self.window_seconds - now + 0.999))

    def register_failure(self, ip: str, username: str) -> None:
        key = self._key(ip, username)
        with self._lock:
            self._prune(key, self._clock())
            self._failures[key].append(self._clock())

    def reset(self, ip: str, username: str) -> None:
        with self._lock:
            self._failures.pop(self._key(ip, username), None)
