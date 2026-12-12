import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import AppendOnlyError, AuditEvent
from tests.conftest import act


def full_cycle(client, auth, new_request):
    rid = new_request("alice")
    client.patch(f"/api/requests/{rid}", json={"title": "Título revisado"}, headers=auth("alice"))
    act(client, auth, "alice", rid, "submit")
    act(client, auth, "carla", rid, "approve", "Janela ok")
    act(client, auth, "erin", rid, "implement", "Feito")
    return rid


def test_every_change_is_audited(client, auth, new_request):
    rid = full_cycle(client, auth, new_request)
    events = client.get(f"/api/requests/{rid}/audit", headers=auth("alice")).json()
    assert [e["action"] for e in events] == ["create", "update", "submit", "approve", "implement"]
    approve = events[3]
    assert (approve["from_status"], approve["to_status"], approve["comment"]) == ("submitted", "approved", "Janela ok")
    assert approve["actor_id"] != events[0]["actor_id"]
    assert all(e["created_at"] for e in events)


def test_failed_transition_is_not_audited(client, auth, new_request):
    rid = new_request("alice")
    act(client, auth, "alice", rid, "approve")
    events = client.get(f"/api/requests/{rid}/audit", headers=auth("alice")).json()
    assert [e["action"] for e in events] == ["create"]


def test_hash_chain_links_and_verifies(client, auth, new_request):
    full_cycle(client, auth, new_request)
    events = client.get("/api/audit", headers=auth("erin")).json()
    assert events[0]["prev_hash"] == "0" * 64
    for prev, cur in zip(events, events[1:]):
        assert cur["prev_hash"] == prev["hash"]
    assert client.get("/api/audit/verify", headers=auth("erin")).json()["valid"] is True


def test_orm_blocks_update_and_delete(app, client, auth, new_request):
    full_cycle(client, auth, new_request)
    with app.state.SessionLocal() as db:
        ev = db.scalar(select(AuditEvent).limit(1))
        ev.comment = "adulterado"
        with pytest.raises(AppendOnlyError):
            db.commit()
        db.rollback()
        db.delete(db.scalar(select(AuditEvent).limit(1)))
        with pytest.raises(AppendOnlyError):
            db.commit()


def test_database_triggers_block_raw_sql(app, client, auth, new_request):
    full_cycle(client, auth, new_request)
    with app.state.SessionLocal() as db:
        for stmt in ("UPDATE audit_events SET comment = 'x'", "DELETE FROM audit_events"):
            with pytest.raises(IntegrityError, match="append-only"):
                db.execute(text(stmt))
            db.rollback()


def test_tampering_is_detected(app, client, auth, new_request):
    full_cycle(client, auth, new_request)
    with app.state.SessionLocal() as db:
        # Simula um atacante com acesso ao arquivo do banco que remove o trigger e adultera um evento.
        db.execute(text("DROP TRIGGER audit_events_no_update"))
        db.execute(text("UPDATE audit_events SET comment = 'adulterado' WHERE id = 3"))
        db.commit()
    result = client.get("/api/audit/verify", headers=auth("erin")).json()
    assert result == {"valid": False, "events_checked": 2, "broken_at_event_id": 3}
