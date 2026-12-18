"""Interface web server-side (Jinja2). Autenticação por cookie HttpOnly com JWT."""
import hmac
import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, workflow
from app.api import LoginBlocked, authenticate_limited, too_many_attempts_message
from app.db import get_db
from app.deps import COOKIE_NAME, get_optional_user
from app.models import AuditEvent, Risk, Role, Status, User
from app.schemas import RequestCreate, TransitionIn
from app.security import create_access_token

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")

CSRF_COOKIE = "csrf_token"
CSRF_FIELD = "csrf_token"


def verify_csrf(request: Request, csrf_token: str = Form("")) -> None:
    """Double-submit cookie: o campo oculto do formulário precisa bater com o cookie ``csrf_token``.

    Um site de terceiros consegue fazer o navegador enviar o cookie, mas não consegue lê-lo
    para preencher o campo do formulário.
    """
    cookie = request.cookies.get(CSRF_COOKIE, "")
    if not cookie or not csrf_token or not hmac.compare_digest(cookie, csrf_token):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Token CSRF inválido ou ausente.")


router = APIRouter(include_in_schema=False)
CSRF = [Depends(verify_csrf)]

STATUS_LABELS = {
    Status.DRAFT: "Rascunho", Status.SUBMITTED: "Enviado", Status.APPROVED: "Aprovado",
    Status.REJECTED: "Rejeitado", Status.IMPLEMENTED: "Implementado",
}
ROLE_LABELS = {Role.REQUESTER: "Solicitante", Role.APPROVER: "Aprovador", Role.ADMIN: "Admin"}
RISK_LABELS = {Risk.LOW: "Baixo", Risk.MEDIUM: "Médio", Risk.HIGH: "Alto"}
templates.env.globals.update(STATUS_LABELS=STATUS_LABELS, ROLE_LABELS=ROLE_LABELS, RISK_LABELS=RISK_LABELS)


def _redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def _render(request: Request, name: str, user: User | None, status_code: int = 200, **ctx) -> HTMLResponse:
    token = request.cookies.get(CSRF_COOKIE)
    new_token = token is None
    if new_token:
        token = secrets.token_urlsafe(32)
    resp = templates.TemplateResponse(request, name, {"user": user, "csrf_token": token, **ctx},
                                      status_code=status_code)
    if new_token:
        resp.set_cookie(CSRF_COOKIE, token, httponly=True, samesite="strict",
                        secure=request.app.state.settings.cookie_secure)
    return resp


@router.get("/login")
def login_page(request: Request, user: User | None = Depends(get_optional_user)):
    if user:
        return _redirect("/")
    return _render(request, "login.html", None)


@router.post("/login", dependencies=CSRF)
def login_submit(request: Request, username: str = Form(...), password: str = Form(...),
                 db: Session = Depends(get_db)):
    try:
        user = authenticate_limited(request, db, username, password)
    except LoginBlocked as e:
        resp = _render(request, "login.html", None, 429, error=too_many_attempts_message(e.retry_after))
        resp.headers["Retry-After"] = str(e.retry_after)
        return resp
    if not user:
        return _render(request, "login.html", None, 401, error="Usuário ou senha inválidos")
    s = request.app.state.settings
    resp = _redirect("/")
    resp.set_cookie(COOKIE_NAME, create_access_token(user.username, user.role, s.secret_key, s.token_minutes),
                    httponly=True, samesite="strict", secure=s.cookie_secure, max_age=s.token_minutes * 60)
    return resp


@router.post("/logout", dependencies=CSRF)
def logout():
    resp = _redirect("/login")
    resp.delete_cookie(COOKIE_NAME)
    return resp


@router.get("/")
def dashboard(request: Request, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    if not user:
        return _redirect("/login")
    return _render(request, "list.html", user, requests=workflow.visible_requests(db, user),
                   can_create=user.role in workflow.CREATE_ROLES)


@router.get("/requests/new")
def new_form(request: Request, user: User | None = Depends(get_optional_user)):
    if not user:
        return _redirect("/login")
    if user.role not in workflow.CREATE_ROLES:
        return _render(request, "error.html", user, 403, message="Seu papel não pode criar pedidos.")
    return _render(request, "new.html", user)


@router.post("/requests/new", dependencies=CSRF)
def new_submit(request: Request, title: str = Form(...), system: str = Form(...), risk: str = Form("low"),
               description: str = Form(""), user: User | None = Depends(get_optional_user),
               db: Session = Depends(get_db)):
    if not user:
        return _redirect("/login")
    # Mesmas regras da API (RequestCreate): o maxlength do HTML é só conveniência e pode ser ignorado.
    try:
        body = RequestCreate(title=title.strip(), description=description.strip(), system=system.strip(), risk=risk)
    except ValidationError:
        return _render(request, "new.html", user, 422,
                       error="Preencha título (3 a 200 caracteres), sistema (2 a 100), "
                             "descrição (até 5000) e risco válido.")
    try:
        cr = workflow.create_request(db, user, title=body.title, description=body.description,
                                     system=body.system, risk=body.risk.value)
    except workflow.WorkflowError as e:
        return _render(request, "error.html", user, e.status_code, message=e.message)
    return _redirect(f"/requests/{cr.id}")


@router.get("/requests/{request_id}")
def detail(request: Request, request_id: int, user: User | None = Depends(get_optional_user),
           db: Session = Depends(get_db), error: str | None = None):
    if not user:
        return _redirect("/login")
    try:
        cr = workflow.get_visible(db, user, request_id)
    except workflow.WorkflowError as e:
        return _render(request, "error.html", user, e.status_code, message=e.message)
    events = list(db.scalars(select(AuditEvent).where(AuditEvent.request_id == cr.id).order_by(AuditEvent.id)))
    return _render(request, "detail.html", user, cr=cr, events=events, error=error,
                   actions=workflow.available_actions(user, cr))


@router.post("/requests/{request_id}/transition", dependencies=CSRF)
def do_transition(request: Request, request_id: int, action: str = Form(...), comment: str = Form(""),
                  user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    if not user:
        return _redirect("/login")
    try:
        body = TransitionIn(action=action, comment=comment.strip())
    except ValidationError:
        return detail(request, request_id, user, db, error="Comentário muito longo (máximo de 2000 caracteres).")
    try:
        cr = workflow.get_visible(db, user, request_id)
        workflow.apply_transition(db, user, cr, body.action, body.comment)
    except workflow.WorkflowError as e:
        return detail(request, request_id, user, db, error=e.message)
    return _redirect(f"/requests/{request_id}")


@router.get("/audit")
def audit_page(request: Request, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    if not user:
        return _redirect("/login")
    if user.role != Role.ADMIN:
        return _render(request, "error.html", user, 403, message="Apenas administradores acessam a auditoria global.")
    events = list(db.scalars(select(AuditEvent).order_by(AuditEvent.id.desc())))
    return _render(request, "audit.html", user, events=events, chain=audit.verify_chain(db))
