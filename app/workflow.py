"""Máquina de estados do change request + regras de RBAC e segregação de funções."""
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.models import ChangeRequest, Role, Status, User, utcnow_iso


class WorkflowError(Exception):
    """Erro de regra de negócio; status_code indica o HTTP sugerido."""

    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class Transition:
    action: str
    source: Status
    target: Status
    roles: frozenset[Role]
    owner_only: bool = False          # só o solicitante dono do pedido
    forbid_owner: bool = False        # segregação de funções: dono não pode executar
    comment_required: bool = False
    label: str = ""


TRANSITIONS: dict[str, Transition] = {
    t.action: t
    for t in [
        Transition("submit", Status.DRAFT, Status.SUBMITTED,
                   frozenset({Role.REQUESTER, Role.ADMIN}), owner_only=True, label="Enviar para aprovação"),
        Transition("withdraw", Status.SUBMITTED, Status.DRAFT,
                   frozenset({Role.REQUESTER, Role.ADMIN}), owner_only=True, label="Retirar (voltar a rascunho)"),
        Transition("approve", Status.SUBMITTED, Status.APPROVED,
                   frozenset({Role.APPROVER, Role.ADMIN}), forbid_owner=True, label="Aprovar"),
        Transition("reject", Status.SUBMITTED, Status.REJECTED,
                   frozenset({Role.APPROVER, Role.ADMIN}), forbid_owner=True, comment_required=True, label="Rejeitar"),
        Transition("reopen", Status.REJECTED, Status.DRAFT,
                   frozenset({Role.REQUESTER, Role.ADMIN}), owner_only=True, label="Reabrir como rascunho"),
        Transition("implement", Status.APPROVED, Status.IMPLEMENTED,
                   frozenset({Role.ADMIN}), label="Marcar como implementado"),
    ]
}

CREATE_ROLES = frozenset({Role.REQUESTER, Role.ADMIN})
EDITABLE_FIELDS = ("title", "description", "system", "risk")


def can_view(user: User, cr: ChangeRequest) -> bool:
    if user.role == Role.ADMIN or cr.requester_id == user.id:
        return True
    return user.role == Role.APPROVER and cr.status != Status.DRAFT


def visible_requests(db: Session, user: User) -> list[ChangeRequest]:
    stmt = select(ChangeRequest).order_by(ChangeRequest.id.desc())
    if user.role == Role.REQUESTER:
        stmt = stmt.where(ChangeRequest.requester_id == user.id)
    elif user.role == Role.APPROVER:
        stmt = stmt.where((ChangeRequest.status != Status.DRAFT) | (ChangeRequest.requester_id == user.id))
    return list(db.scalars(stmt))


def get_visible(db: Session, user: User, request_id: int) -> ChangeRequest:
    cr = db.get(ChangeRequest, request_id)
    if cr is None or not can_view(user, cr):
        raise WorkflowError("Pedido não encontrado", 404)
    return cr


def check_transition(user: User, cr: ChangeRequest, action: str, comment: str = "") -> Transition:
    t = TRANSITIONS.get(action)
    if t is None:
        raise WorkflowError(f"Ação desconhecida: {action}", 400)
    if user.role not in t.roles:
        raise WorkflowError(f"Papel '{user.role}' não pode executar '{action}'", 403)
    if t.owner_only and cr.requester_id != user.id:
        raise WorkflowError("Apenas o solicitante do pedido pode executar esta ação", 403)
    if t.forbid_owner and cr.requester_id == user.id:
        raise WorkflowError("Segregação de funções: o solicitante não pode decidir o próprio pedido", 403)
    if cr.status != t.source:
        raise WorkflowError(f"Transição inválida: '{action}' exige status '{t.source}', atual é '{cr.status}'", 409)
    if t.comment_required and not comment.strip():
        raise WorkflowError(f"A ação '{action}' exige comentário", 422)
    return t


def available_actions(user: User, cr: ChangeRequest) -> list[Transition]:
    out = []
    for t in TRANSITIONS.values():
        try:
            check_transition(user, cr, t.action, comment="x")
            out.append(t)
        except WorkflowError:
            pass
    return out


def create_request(db: Session, user: User, *, title: str, description: str, system: str, risk: str) -> ChangeRequest:
    if user.role not in CREATE_ROLES:
        raise WorkflowError(f"Papel '{user.role}' não pode criar pedidos", 403)
    cr = ChangeRequest(title=title, description=description, system=system, risk=risk,
                       status=Status.DRAFT, requester_id=user.id)
    db.add(cr)
    db.flush()
    audit.record(db, request_id=cr.id, actor=user, action="create", from_status=None, to_status=Status.DRAFT)
    db.commit()
    return cr


def update_draft(db: Session, user: User, cr: ChangeRequest, changes: dict) -> ChangeRequest:
    if cr.requester_id != user.id:
        raise WorkflowError("Apenas o solicitante pode editar o pedido", 403)
    if cr.status != Status.DRAFT:
        raise WorkflowError("Só é possível editar pedidos em rascunho", 409)
    changed = {k: v for k, v in changes.items() if k in EDITABLE_FIELDS and v is not None and getattr(cr, k) != v}
    if not changed:
        return cr
    for k, v in changed.items():
        setattr(cr, k, v)
    cr.updated_at = utcnow_iso()
    audit.record(db, request_id=cr.id, actor=user, action="update", from_status=cr.status,
                 to_status=cr.status, comment="Campos alterados: " + ", ".join(sorted(changed)))
    db.commit()
    return cr


def apply_transition(db: Session, user: User, cr: ChangeRequest, action: str, comment: str = "") -> ChangeRequest:
    t = check_transition(user, cr, action, comment)
    previous = cr.status
    cr.status = t.target
    cr.updated_at = utcnow_iso()
    if action in ("approve", "reject"):
        cr.decided_by_id = user.id
    elif action in ("withdraw", "reopen"):
        cr.decided_by_id = None
    audit.record(db, request_id=cr.id, actor=user, action=action,
                 from_status=previous, to_status=t.target, comment=comment)
    db.commit()
    return cr
