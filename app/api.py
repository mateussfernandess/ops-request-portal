"""API REST (JSON) protegida por JWT Bearer."""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, workflow
from app.db import get_db
from app.deps import get_current_user, require_roles
from app.models import AuditEvent, Role, User
from app.schemas import AuditOut, RequestCreate, RequestOut, RequestUpdate, Token, TransitionIn, UserOut
from app.security import burn_password_check, create_access_token, verify_password

router = APIRouter(prefix="/api")


def _raise(e: workflow.WorkflowError):
    raise HTTPException(e.status_code, e.message)


def authenticate(db: Session, username: str, password: str, iterations: int = 390000) -> User | None:
    """``iterations`` é o custo do PBKDF2 gasto quando o usuário não existe (tempo constante)."""
    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        burn_password_check(password, iterations)
        return None
    return user if verify_password(password, user.password_hash) else None


class LoginBlocked(Exception):
    def __init__(self, retry_after: int):
        self.retry_after = retry_after


def authenticate_limited(request: Request, db: Session, username: str, password: str) -> User | None:
    """``authenticate`` com limite de tentativas por IP + usuário (levanta ``LoginBlocked``).

    Enquanto bloqueado, nem a senha correta é aceita, e o hash PBKDF2 não é calculado.
    """
    limiter = request.app.state.login_limiter
    ip = request.client.host if request.client else "desconhecido"
    wait = limiter.retry_after(ip, username)
    if wait:
        raise LoginBlocked(wait)
    user = authenticate(db, username, password, request.app.state.settings.pbkdf2_iterations)
    if user:
        limiter.reset(ip, username)
    else:
        limiter.register_failure(ip, username)
    return user


def too_many_attempts_message(retry_after: int) -> str:
    return f"Muitas tentativas de login. Tente novamente em {retry_after} segundos."


@router.post("/auth/token", response_model=Token)
def login(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    try:
        user = authenticate_limited(request, db, form.username, form.password)
    except LoginBlocked as e:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, too_many_attempts_message(e.retry_after),
                            headers={"Retry-After": str(e.retry_after)})
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuário ou senha inválidos")
    s = request.app.state.settings
    return Token(access_token=create_access_token(user.username, user.role, s.secret_key, s.token_minutes))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.get("/users", response_model=list[UserOut])
def list_users(_: User = Depends(require_roles(Role.ADMIN)), db: Session = Depends(get_db)):
    return list(db.scalars(select(User).order_by(User.id)))


@router.get("/requests", response_model=list[RequestOut])
def list_requests(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return workflow.visible_requests(db, user)


@router.post("/requests", response_model=RequestOut, status_code=201)
def create_request(body: RequestCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return workflow.create_request(db, user, title=body.title, description=body.description,
                                       system=body.system, risk=body.risk.value)
    except workflow.WorkflowError as e:
        _raise(e)


@router.get("/requests/{request_id}", response_model=RequestOut)
def get_request(request_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return workflow.get_visible(db, user, request_id)
    except workflow.WorkflowError as e:
        _raise(e)


@router.patch("/requests/{request_id}", response_model=RequestOut)
def update_request(request_id: int, body: RequestUpdate, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    try:
        cr = workflow.get_visible(db, user, request_id)
        changes = body.model_dump(exclude_unset=True)
        if changes.get("risk") is not None:
            changes["risk"] = changes["risk"].value
        return workflow.update_draft(db, user, cr, changes)
    except workflow.WorkflowError as e:
        _raise(e)


@router.post("/requests/{request_id}/transitions", response_model=RequestOut)
def transition(request_id: int, body: TransitionIn, user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    try:
        cr = workflow.get_visible(db, user, request_id)
        return workflow.apply_transition(db, user, cr, body.action, body.comment)
    except workflow.WorkflowError as e:
        _raise(e)


@router.get("/requests/{request_id}/audit", response_model=list[AuditOut])
def request_audit(request_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        workflow.get_visible(db, user, request_id)
    except workflow.WorkflowError as e:
        _raise(e)
    return list(db.scalars(select(AuditEvent).where(AuditEvent.request_id == request_id).order_by(AuditEvent.id)))


@router.get("/audit", response_model=list[AuditOut])
def all_audit(_: User = Depends(require_roles(Role.ADMIN)), db: Session = Depends(get_db)):
    return list(db.scalars(select(AuditEvent).order_by(AuditEvent.id)))


@router.get("/audit/verify")
def verify(_: User = Depends(require_roles(Role.ADMIN)), db: Session = Depends(get_db)):
    return audit.verify_chain(db)
