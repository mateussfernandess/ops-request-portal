def test_login_returns_jwt_and_me(client):
    r = client.post("/api/auth/token", data={"username": "carla", "password": "senha-de-teste"})
    assert r.status_code == 200
    token = r.json()["access_token"]
    me = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert me.json()["role"] == "approver"


def test_login_wrong_password(client):
    r = client.post("/api/auth/token", data={"username": "carla", "password": "errada"})
    assert r.status_code == 401


def test_requires_authentication(client):
    assert client.get("/api/requests").status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer token-invalido"}).status_code == 401


def test_password_is_hashed(app):
    from sqlalchemy import select

    from app.models import User
    with app.state.SessionLocal() as db:
        u = db.scalar(select(User).where(User.username == "alice"))
    assert u.password_hash.startswith("pbkdf2_sha256$")
    assert "senha-de-teste" not in u.password_hash


def test_web_login_sets_httponly_cookie(client, web_login):
    r = web_login("alice", follow_redirects=False)
    assert r.status_code == 303
    assert "httponly" in r.headers["set-cookie"].lower()
    page = client.get("/")
    assert page.status_code == 200 and "Alice Demo" in page.text


def test_login_page_sets_csrf_cookie_and_hidden_field(client):
    page = client.get("/login")
    token = client.cookies.get("csrf_token")
    assert token
    assert f'name="csrf_token" value="{token}"' in page.text


def test_web_login_without_csrf_token_is_rejected(client):
    client.get("/login")
    r = client.post("/login", data={"username": "alice", "password": "senha-de-teste"}, follow_redirects=False)
    assert r.status_code == 403
    assert "access_token" not in client.cookies


def test_web_login_with_wrong_csrf_token_is_rejected(client):
    client.get("/login")
    r = client.post("/login", data={"username": "alice", "password": "senha-de-teste", "csrf_token": "forjado"},
                    follow_redirects=False)
    assert r.status_code == 403


def test_web_forms_require_csrf_after_login(client, web_login, csrf):
    web_login("alice")
    r = client.post("/requests/new", data={"title": "Sem token", "system": "portal-demo", "risk": "low"},
                    follow_redirects=False)
    assert r.status_code == 403
    assert client.post("/logout", follow_redirects=False).status_code == 403
    assert client.post("/logout", data={"csrf_token": csrf()}, follow_redirects=False).status_code == 303


def test_csrf_token_rotates_on_login_and_logout(client, web_login, csrf):
    antes = csrf()
    assert web_login("alice", follow_redirects=False).status_code == 303
    depois = client.cookies.get("csrf_token")
    assert depois and depois != antes
    # o token de antes do login não vale mais para a sessão autenticada
    r = client.post("/requests/new", data={"title": "Token antigo", "system": "portal-demo", "risk": "low",
                                           "csrf_token": antes}, follow_redirects=False)
    assert r.status_code == 403
    # o token novo funciona e aparece nos formulários
    assert f'value="{depois}"' in client.get("/requests/new").text
    assert client.post("/logout", data={"csrf_token": depois}, follow_redirects=False).status_code == 303
    assert "csrf_token" not in client.cookies
    client.get("/login")
    assert client.cookies.get("csrf_token") not in (None, antes, depois)


def test_failed_login_keeps_csrf_token(client, csrf):
    antes = csrf()
    r = client.post("/login", data={"username": "alice", "password": "errada", "csrf_token": antes})
    assert r.status_code == 401 and client.cookies.get("csrf_token") == antes


def test_api_is_not_affected_by_csrf(client):
    r = client.post("/api/auth/token", data={"username": "carla", "password": "senha-de-teste"})
    assert r.status_code == 200
