from tests.conftest import act


def test_approver_cannot_create(client, auth):
    r = client.post("/api/requests", json={"title": "Algo", "system": "x-demo"}, headers=auth("carla"))
    assert r.status_code == 403


def test_requester_sees_only_own(client, auth, new_request):
    a = new_request("alice")
    b = new_request("bruno")
    ids = {r["id"] for r in client.get("/api/requests", headers=auth("alice")).json()}
    assert a in ids and b not in ids
    assert client.get(f"/api/requests/{b}", headers=auth("alice")).status_code == 404


def test_approver_does_not_see_drafts(client, auth, new_request):
    rid = new_request("alice")
    assert client.get(f"/api/requests/{rid}", headers=auth("carla")).status_code == 404
    act(client, auth, "alice", rid, "submit")
    assert client.get(f"/api/requests/{rid}", headers=auth("carla")).status_code == 200


def test_admin_sees_everything(client, auth, new_request):
    rid = new_request("alice")
    assert client.get(f"/api/requests/{rid}", headers=auth("erin")).status_code == 200


def test_requester_cannot_approve(client, auth, new_request):
    rid = new_request("alice")
    act(client, auth, "alice", rid, "submit")
    assert act(client, auth, "alice", rid, "approve").status_code == 403


def test_segregation_of_duties_admin_cannot_approve_own(client, auth, new_request):
    rid = new_request("erin")  # admin pode criar, mas não decidir o próprio pedido
    act(client, auth, "erin", rid, "submit")
    r = act(client, auth, "erin", rid, "approve")
    assert r.status_code == 403
    assert "Segregação" in r.json()["detail"]
    assert act(client, auth, "carla", rid, "approve").status_code == 200


def test_only_owner_can_submit_or_edit(client, auth, new_request):
    rid = new_request("alice")
    assert act(client, auth, "erin", rid, "submit").status_code == 403
    r = client.patch(f"/api/requests/{rid}", json={"title": "Outro título"}, headers=auth("erin"))
    assert r.status_code == 403


def test_only_admin_implements(client, auth, new_request):
    rid = new_request("alice")
    act(client, auth, "alice", rid, "submit")
    act(client, auth, "carla", rid, "approve")
    assert act(client, auth, "alice", rid, "implement").status_code == 403
    assert act(client, auth, "carla", rid, "implement").status_code == 403
    assert act(client, auth, "erin", rid, "implement").status_code == 200


def test_admin_only_endpoints(client, auth):
    for path in ("/api/users", "/api/audit", "/api/audit/verify"):
        assert client.get(path, headers=auth("alice")).status_code == 403
        assert client.get(path, headers=auth("carla")).status_code == 403
        assert client.get(path, headers=auth("erin")).status_code == 200


def test_web_audit_page_admin_only(client):
    client.post("/login", data={"username": "carla", "password": "senha-de-teste"})
    assert client.get("/audit").status_code == 403
