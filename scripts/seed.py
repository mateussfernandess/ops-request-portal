"""Popula o banco com dados 100% sintéticos (usuários e pedidos fictícios).

Uso:  python -m scripts.seed [--reset] [--requests N]
A senha dos usuários demo vem de OPS_SEED_PASSWORD (padrão: "demo123", apenas para uso local).
"""
import argparse
import os
import random

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session, sessionmaker

from app import workflow
from app.config import Settings
from app.db import make_sessionmaker
from app.models import AuditEvent, ChangeRequest, Role, Status, User
from app.security import hash_password

DEMO_USERS = [
    ("alice", "Alice Demo", Role.REQUESTER),
    ("bruno", "Bruno Demo", Role.REQUESTER),
    ("carla", "Carla Demo", Role.APPROVER),
    ("diego", "Diego Demo", Role.APPROVER),
    ("erin", "Erin Demo", Role.ADMIN),
]

SYSTEMS = ["api-gateway-demo", "fila-eventos-demo", "portal-clientes-demo", "banco-relatorios-demo",
           "cluster-k8s-homolog", "servico-autenticacao-demo"]
CHANGES = [
    "Atualizar versão do runtime", "Aumentar réplicas do deployment", "Rotacionar certificado TLS",
    "Ajustar limite de conexões", "Aplicar patch de segurança do SO", "Migrar job agendado para novo horário",
    "Habilitar compressão de respostas", "Criar índice em tabela de logs", "Reduzir TTL do cache",
    "Atualizar regra de firewall interna",
]
# Caminhos de workflow a partir de rascunho; cada tupla = sequência de ações
PATHS = [(), ("submit",), ("submit", "approve"), ("submit", "reject"),
         ("submit", "approve", "implement"), ("submit", "withdraw"), ("submit", "reject", "reopen")]


def seed(SessionLocal: sessionmaker[Session], password: str, iterations: int,
         n_requests: int = 12, rng_seed: int = 42) -> dict[str, User]:
    rng = random.Random(rng_seed)
    with SessionLocal() as db:
        users = {}
        for username, name, role in DEMO_USERS:
            u = db.scalar(select(User).where(User.username == username))
            if u is None:
                u = User(username=username, full_name=name, role=role,
                         password_hash=hash_password(password, iterations))
                db.add(u)
            users[username] = u
        db.commit()

        requesters = [users["alice"], users["bruno"]]
        approvers = [users["carla"], users["diego"]]
        for _ in range(n_requests):
            owner = rng.choice(requesters)
            cr = workflow.create_request(
                db, owner, title=f"{rng.choice(CHANGES)} ({rng.randint(100, 999)})",
                system=rng.choice(SYSTEMS), risk=rng.choice(["low", "medium", "high"]),
                description="Pedido sintético gerado pelo seed.\nRollback: reverter para a versão anterior.",
            )
            for action in rng.choice(PATHS):
                actor = {"approve": rng.choice(approvers), "reject": rng.choice(approvers),
                         "implement": users["erin"]}.get(action, owner)
                comment = {"reject": "Falta plano de rollback detalhado.",
                           "approve": "Janela de manutenção ok."}.get(action, "")
                workflow.apply_transition(db, actor, cr, action, comment)
        return users


def reset(SessionLocal: sessionmaker[Session]) -> None:
    with SessionLocal() as db:
        # Os triggers append-only bloqueiam DELETE; no reset de demo, eles são recriados após a limpeza.
        db.execute(text("DROP TRIGGER IF EXISTS audit_events_no_delete"))
        db.execute(delete(AuditEvent))
        db.execute(delete(ChangeRequest))
        db.execute(delete(User))
        db.execute(text("CREATE TRIGGER IF NOT EXISTS audit_events_no_delete BEFORE DELETE ON audit_events "
                        "BEGIN SELECT RAISE(ABORT, 'audit_events is append-only'); END;"))
        db.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reset", action="store_true", help="apaga TODOS os dados antes (somente demo)")
    parser.add_argument("--requests", type=int, default=12)
    args = parser.parse_args()
    settings = Settings()
    SessionLocal = make_sessionmaker(settings.database_url)
    if args.reset:
        reset(SessionLocal)
    seed(SessionLocal, os.getenv("OPS_SEED_PASSWORD", "demo123"), settings.pbkdf2_iterations, args.requests)
    with SessionLocal() as db:
        total = db.query(ChangeRequest).count()
        by_status = {s.value: db.query(ChangeRequest).filter_by(status=s.value).count() for s in Status}
    print(f"Seed concluído: {len(DEMO_USERS)} usuários, {total} pedidos -> {by_status}")
    print("Usuários: " + ", ".join(f"{u} ({r.value})" for u, _, r in DEMO_USERS))


if __name__ == "__main__":
    main()
