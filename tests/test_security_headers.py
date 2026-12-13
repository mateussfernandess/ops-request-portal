import pytest

from app.main import SECURITY_HEADERS


@pytest.mark.parametrize("path", ["/login", "/health", "/static/style.css", "/api/requests", "/rota-inexistente"])
def test_cabecalhos_de_seguranca_em_todas_as_respostas(client, path):
    r = client.get(path, follow_redirects=False)
    for name, value in SECURITY_HEADERS.items():
        assert r.headers.get(name) == value, (path, name)


def test_pagina_nao_pode_ser_embutida_em_iframe(client):
    r = client.get("/login")
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]


def test_cabecalhos_presentes_em_redirecionamento_e_erro(client, web_login):
    r = web_login("alice", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["X-Frame-Options"] == "DENY"

    r = client.post("/login", data={"username": "alice", "password": "x"})  # sem token CSRF
    assert r.status_code == 403
    assert r.headers["X-Content-Type-Options"] == "nosniff"
