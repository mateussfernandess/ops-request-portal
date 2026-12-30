"""O limitador não pode acumular para sempre combinações (IP, usuário) que nunca voltam."""
from app.ratelimit import LoginRateLimiter


def _limiter(now):
    return LoginRateLimiter(max_attempts=3, window_seconds=60, clock=lambda: now[0])


def test_expired_keys_are_swept():
    now = [1000.0]
    limiter = _limiter(now)
    for i in range(500):  # ex.: tentativas com usuários aleatórios, um por vez
        limiter.register_failure("1.2.3.4", f"usuario-{i}")
    assert len(limiter) == 500
    now[0] += 61
    limiter.register_failure("1.2.3.4", "outro")
    assert len(limiter) == 1


def test_keys_still_in_window_survive_sweep():
    now = [1000.0]
    limiter = _limiter(now)
    limiter.register_failure("1.2.3.4", "antigo")
    now[0] += 40
    for _ in range(3):  # alice fica bloqueada com falhas recentes
        limiter.register_failure("1.2.3.4", "alice")
    now[0] += 25  # 65 s desde o começo: passou uma janela, varredura roda
    limiter.register_failure("9.9.9.9", "bob")
    assert len(limiter) == 2  # alice e bob; "antigo" saiu
    assert limiter.retry_after("1.2.3.4", "alice") > 0
    assert limiter.retry_after("1.2.3.4", "antigo") == 0


def test_sweep_runs_at_most_once_per_window():
    now = [1000.0]
    limiter = _limiter(now)
    limiter.register_failure("1.2.3.4", "a")
    now[0] += 61
    limiter.register_failure("1.2.3.4", "b")  # varre: "a" sai
    assert len(limiter) == 1
    now[0] += 61
    limiter.register_failure("1.2.3.4", "c")  # varre de novo: "b" sai
    assert len(limiter) == 1
    now[0] += 30
    limiter.register_failure("1.2.3.4", "d")  # menos de uma janela desde a última varredura
    assert len(limiter) == 2
