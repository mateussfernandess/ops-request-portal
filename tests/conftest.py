import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.security import create_access_token
from scripts.seed import seed

PASSWORD = "senha-de-teste"
SECRET = "chave-somente-para-testes-nao-usar-em-producao"


@pytest.fixture
def app(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'test.db'}", secret_key=SECRET,
                        token_minutes=5, pbkdf2_iterations=1000)
    application = create_app(settings)
    seed(application.state.SessionLocal, PASSWORD, 1000, n_requests=0)
    return application


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def auth():
    roles = {"alice": "requester", "bruno": "requester", "carla": "approver", "diego": "approver", "erin": "admin"}

    def _headers(username: str) -> dict:
        return {"Authorization": f"Bearer {create_access_token(username, roles[username], SECRET, 5)}"}

    return _headers


@pytest.fixture
def new_request(client, auth):
    def _create(owner="alice", **overrides):
        body = {"title": "Rotacionar certificado", "system": "api-gateway-demo", "risk": "medium", **overrides}
        r = client.post("/api/requests", json=body, headers=auth(owner))
        assert r.status_code == 201, r.text
        return r.json()["id"]

    return _create


@pytest.fixture
def csrf(client):
    """Abre /login para receber o cookie CSRF e devolve o token a ser enviado nos formulários."""
    def _token() -> str:
        token = client.cookies.get("csrf_token")
        if not token:
            client.get("/login")
            token = client.cookies.get("csrf_token")
        return token

    return _token


@pytest.fixture
def web_login(client, csrf):
    def _login(username: str, **kwargs):
        return client.post("/login", data={"username": username, "password": PASSWORD, "csrf_token": csrf()},
                           **kwargs)

    return _login


def act(client, auth, user, rid, action, comment=""):
    return client.post(f"/api/requests/{rid}/transitions", json={"action": action, "comment": comment},
                       headers=auth(user))
