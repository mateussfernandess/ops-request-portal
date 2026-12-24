"""A mensagem de erro da página de detalhe só pode vir do servidor, nunca da URL."""
from tests.conftest import act

FORJADA = "Sua sessão expirou. Ligue para 0800-000-0000 e informe sua senha."


def test_error_query_param_is_not_rendered(client, web_login, new_request):
    rid = new_request("alice")
    assert web_login("alice", follow_redirects=False).status_code == 303
    r = client.get(f"/requests/{rid}", params={"error": FORJADA})
    assert r.status_code == 200
    assert FORJADA not in r.text
    assert 'class="alert"' not in r.text


def test_failed_transition_still_shows_server_error(client, auth, web_login, csrf, new_request):
    rid = new_request("alice")
    assert act(client, auth, "alice", rid, "submit").status_code == 200
    assert web_login("carla", follow_redirects=False).status_code == 303
    # Rejeitar sem comentário é recusado pelo workflow; a mensagem vem do servidor.
    r = client.post(f"/requests/{rid}/transition", data={"action": "reject", "comment": "", "csrf_token": csrf()},
                    follow_redirects=False)
    assert r.status_code == 200
    assert 'class="alert"' in r.text
