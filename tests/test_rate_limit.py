from app.ratelimit import LoginRateLimiter

PASSWORD = "senha-de-teste"


def _api_login(client, username="carla", password="errada"):
    return client.post("/api/auth/token", data={"username": username, "password": password})


def test_api_blocks_after_max_failures(client, app):
    limit = app.state.settings.login_max_attempts
    for _ in range(limit):
        assert _api_login(client).status_code == 401
    r = _api_login(client)
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) > 0


def test_blocked_even_with_correct_password(client, app):
    for _ in range(app.state.settings.login_max_attempts):
        _api_login(client)
    assert _api_login(client, password=PASSWORD).status_code == 429


def test_block_is_per_user(client, app):
    for _ in range(app.state.settings.login_max_attempts):
        _api_login(client, username="carla")
    assert _api_login(client, username="alice", password=PASSWORD).status_code == 200


def test_success_resets_counter(client, app):
    limit = app.state.settings.login_max_attempts
    for _ in range(limit - 1):
        _api_login(client)
    assert _api_login(client, password=PASSWORD).status_code == 200
    for _ in range(limit - 1):
        assert _api_login(client).status_code == 401


def test_username_case_does_not_bypass_limit(client, app):
    for _ in range(app.state.settings.login_max_attempts):
        _api_login(client, username="carla")
    assert _api_login(client, username="CARLA").status_code == 429


def test_web_login_blocked_shows_message(client, app, csrf):
    for _ in range(app.state.settings.login_max_attempts):
        r = client.post("/login", data={"username": "alice", "password": "errada", "csrf_token": csrf()})
        assert r.status_code == 401
    r = client.post("/login", data={"username": "alice", "password": PASSWORD, "csrf_token": csrf()},
                    follow_redirects=False)
    assert r.status_code == 429
    assert "Muitas tentativas" in r.text
    assert "access_token" not in client.cookies


def test_limiter_window_expires():
    now = [1000.0]
    limiter = LoginRateLimiter(max_attempts=2, window_seconds=60, clock=lambda: now[0])
    limiter.register_failure("1.2.3.4", "alice")
    limiter.register_failure("1.2.3.4", "alice")
    assert limiter.retry_after("1.2.3.4", "alice") == 60
    assert limiter.retry_after("5.6.7.8", "alice") == 0  # outro IP não é afetado
    now[0] += 30
    assert limiter.retry_after("1.2.3.4", "alice") == 30
    now[0] += 30
    assert limiter.retry_after("1.2.3.4", "alice") == 0
