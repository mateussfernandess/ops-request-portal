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


def test_web_login_sets_httponly_cookie(client):
    r = client.post("/login", data={"username": "alice", "password": "senha-de-teste"}, follow_redirects=False)
    assert r.status_code == 303
    assert "httponly" in r.headers["set-cookie"].lower()
    page = client.get("/")
    assert page.status_code == 200 and "Alice Demo" in page.text
