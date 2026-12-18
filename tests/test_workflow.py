from tests.conftest import act


def status_of(client, auth, rid):
    return client.get(f"/api/requests/{rid}", headers=auth("erin")).json()["status"]


def test_happy_path(client, auth, new_request):
    rid = new_request("alice")
    assert status_of(client, auth, rid) == "draft"
    assert act(client, auth, "alice", rid, "submit").json()["status"] == "submitted"
    r = act(client, auth, "carla", rid, "approve", "ok")
    assert r.json()["status"] == "approved" and r.json()["decided_by_id"] is not None
    assert act(client, auth, "erin", rid, "implement").json()["status"] == "implemented"


def test_reject_requires_comment_and_can_reopen(client, auth, new_request):
    rid = new_request("bruno")
    act(client, auth, "bruno", rid, "submit")
    assert act(client, auth, "diego", rid, "reject").status_code == 422
    assert act(client, auth, "diego", rid, "reject", "Falta rollback").json()["status"] == "rejected"
    assert act(client, auth, "bruno", rid, "reopen").json()["status"] == "draft"


def test_invalid_transitions(client, auth, new_request):
    rid = new_request("alice")
    assert act(client, auth, "carla", rid, "approve").status_code in (404, 409)  # rascunho invisível ao aprovador
    assert act(client, auth, "erin", rid, "approve").status_code == 409          # rascunho não pode ser aprovado
    assert act(client, auth, "erin", rid, "implement").status_code == 409
    assert act(client, auth, "alice", rid, "teleport").status_code == 400


def test_terminal_state_is_final(client, auth, new_request):
    rid = new_request("alice")
    act(client, auth, "alice", rid, "submit")
    act(client, auth, "carla", rid, "approve")
    act(client, auth, "erin", rid, "implement")
    for user, action in [("alice", "withdraw"), ("carla", "reject"), ("erin", "implement"), ("alice", "reopen")]:
        assert act(client, auth, user, rid, action).status_code in (403, 409)
    assert status_of(client, auth, rid) == "implemented"


def test_cannot_approve_twice(client, auth, new_request):
    rid = new_request("alice")
    act(client, auth, "alice", rid, "submit")
    assert act(client, auth, "carla", rid, "approve").status_code == 200
    assert act(client, auth, "diego", rid, "reject", "tarde demais").status_code == 409


def test_edit_only_in_draft(client, auth, new_request):
    rid = new_request("alice")
    r = client.patch(f"/api/requests/{rid}", json={"risk": "high"}, headers=auth("alice"))
    assert r.status_code == 200 and r.json()["risk"] == "high"
    act(client, auth, "alice", rid, "submit")
    r = client.patch(f"/api/requests/{rid}", json={"risk": "low"}, headers=auth("alice"))
    assert r.status_code == 409


def test_validation(client, auth):
    r = client.post("/api/requests", json={"title": "x", "system": "y", "risk": "extremo"}, headers=auth("alice"))
    assert r.status_code == 422


def test_web_flow_submit_via_form(client, web_login, csrf):
    web_login("alice")
    r = client.post("/requests/new", data={"title": "Pedido via web", "system": "portal-demo", "risk": "low",
                                           "csrf_token": csrf()}, follow_redirects=False)
    assert r.status_code == 303
    url = r.headers["location"]
    assert "Enviar para aprovação" in client.get(url).text
    client.post(f"{url}/transition", data={"action": "submit", "csrf_token": csrf()})
    assert "Enviado" in client.get(url).text


def test_web_form_enforces_api_length_limits(client, auth, web_login, csrf):
    """O maxlength do HTML pode ser ignorado; o servidor aplica os mesmos limites da API."""
    web_login("alice")
    base = {"title": "Pedido via web", "system": "portal-demo", "risk": "low"}
    for field, size in [("title", 201), ("system", 101), ("description", 5001)]:
        r = client.post("/requests/new", data={**base, field: "x" * size, "csrf_token": csrf()},
                        follow_redirects=False)
        assert r.status_code == 422, field
        assert "até 5000" in r.text
    assert client.get("/api/requests", headers=auth("alice")).json() == []

    r = client.post("/requests/new", data={**base, "title": "t" * 200, "system": "s" * 100,
                                           "description": "d" * 5000, "csrf_token": csrf()},
                    follow_redirects=False)
    assert r.status_code == 303


def test_web_transition_rejects_comment_over_api_limit(client, auth, web_login, csrf, new_request):
    rid = new_request("alice")
    web_login("alice")
    r = client.post(f"/requests/{rid}/transition", data={"action": "submit", "comment": "c" * 2001,
                                                         "csrf_token": csrf()})
    assert "Comentário muito longo" in r.text
    assert status_of(client, auth, rid) == "draft"
    events = client.get(f"/api/requests/{rid}/audit", headers=auth("alice")).json()
    assert [e["action"] for e in events] == ["create"]

    client.post(f"/requests/{rid}/transition", data={"action": "submit", "comment": "c" * 2000,
                                                     "csrf_token": csrf()})
    assert status_of(client, auth, rid) == "submitted"
