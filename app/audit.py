"""Escrita e verificação da trilha de auditoria com hash encadeado."""
import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent, User, utcnow_iso

GENESIS_HASH = "0" * 64


def _compute_hash(prev_hash: str, fields: dict) -> str:
    canonical = json.dumps(fields, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256((prev_hash + canonical).encode()).hexdigest()


def _fields(ev: AuditEvent) -> dict:
    return {
        "request_id": ev.request_id,
        "actor_id": ev.actor_id,
        "action": ev.action,
        "from_status": ev.from_status,
        "to_status": ev.to_status,
        "comment": ev.comment,
        "created_at": ev.created_at,
    }


def record(
    db: Session,
    *,
    request_id: int,
    actor: User,
    action: str,
    from_status: str | None,
    to_status: str | None,
    comment: str = "",
) -> AuditEvent:
    """Anexa um evento ao final da cadeia (não faz commit)."""
    last = db.scalar(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(1))
    prev_hash = last.hash if last else GENESIS_HASH
    ev = AuditEvent(
        request_id=request_id,
        actor_id=actor.id,
        action=action,
        from_status=from_status,
        to_status=to_status,
        comment=comment or "",
        created_at=utcnow_iso(),
        prev_hash=prev_hash,
    )
    ev.hash = _compute_hash(prev_hash, _fields(ev))
    db.add(ev)
    db.flush()
    return ev


def verify_chain(db: Session) -> dict:
    """Recalcula toda a cadeia; retorna o primeiro evento quebrado, se houver."""
    prev_hash = GENESIS_HASH
    count = 0
    for ev in db.scalars(select(AuditEvent).order_by(AuditEvent.id)):
        if ev.prev_hash != prev_hash or ev.hash != _compute_hash(prev_hash, _fields(ev)):
            return {"valid": False, "events_checked": count, "broken_at_event_id": ev.id}
        prev_hash = ev.hash
        count += 1
    return {"valid": True, "events_checked": count, "broken_at_event_id": None}
