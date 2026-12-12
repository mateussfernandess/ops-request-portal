# 🛠️ ops-request-portal

Portal de **change requests** (pedidos de mudança em operações de TI) com **controle de acesso por papel (RBAC)**, **fluxo de aprovação** com máquina de estados validada, **segregação de funções** e **trilha de auditoria imutável** com hash encadeado.

> Projeto de portfólio. Todos os usuários, sistemas e pedidos são **fictícios**, gerados por script.

---

## ✨ Funcionalidades

- 🔐 **Autenticação** com senha em hash (PBKDF2-SHA256, 390 mil iterações) e **JWT** (HS256) — via header `Bearer` na API ou cookie `HttpOnly`/`SameSite=Strict` na interface web.
- 👥 **RBAC** com três papéis aplicados em cada endpoint:

  | Papel | Cria pedidos | Vê | Aprova/Rejeita | Implementa | Auditoria global |
  |---|:-:|---|:-:|:-:|:-:|
  | `requester` (solicitante) | ✅ | só os próprios | ❌ | ❌ | ❌ |
  | `approver` (aprovador) | ❌ | todos, exceto rascunhos alheios | ✅ | ❌ | ❌ |
  | `admin` | ✅ | todos | ✅ | ✅ | ✅ |

- 🔁 **Máquina de estados** com transições explícitas — qualquer transição fora da tabela retorna `409`.
- ⚖️ **Segregação de funções**: quem pediu **não** aprova nem rejeita o próprio pedido — nem mesmo o admin.
- 📜 **Auditoria append-only**: cada criação, edição e transição gera um evento (quem, quando, de → para, comentário). Defesa em três camadas:
  1. listeners do SQLAlchemy bloqueiam `UPDATE`/`DELETE` via ORM;
  2. **triggers SQLite** bloqueiam `UPDATE`/`DELETE` mesmo com SQL cru;
  3. **hash encadeado SHA-256** (`hash = sha256(prev_hash + evento)`) — `GET /api/audit/verify` recalcula a cadeia e aponta o primeiro evento adulterado.
- 🖥️ **Interface web** leve (Jinja2 + CSS, sem build de frontend) e **API REST** documentada em `/docs` (OpenAPI).
- 🧪 **29 testes** pytest cobrindo autenticação, permissões, transições e auditoria.

---

## 🏗️ Arquitetura

```mermaid
flowchart LR
    B[🌐 Navegador] -- "HTML forms + cookie JWT" --> W[web.py<br/>rotas Jinja2]
    C[🤖 Cliente API] -- "JSON + Bearer JWT" --> A[api.py<br/>rotas REST]
    W --> D[deps.py<br/>autenticação / RBAC]
    A --> D
    W --> WF[workflow.py<br/>máquina de estados<br/>+ segregação de funções]
    A --> WF
    WF --> AU[audit.py<br/>eventos com hash encadeado]
    WF --> M[(SQLite<br/>SQLAlchemy 2)]
    AU --> M
    M -. "triggers<br/>append-only" .- AU
    S[scripts/seed.py<br/>dados sintéticos] --> WF
```

Toda regra de negócio vive em `workflow.py`; as camadas web e API são finas e só traduzem erros (`WorkflowError`) para HTTP. Isso garante que interface e API apliquem exatamente as mesmas regras — e que o seed passe pelo mesmo caminho, gerando auditoria consistente.

### 🔄 Diagrama de estados

```mermaid
stateDiagram-v2
    [*] --> draft: create (solicitante/admin)
    draft --> submitted: submit (dono)
    submitted --> draft: withdraw (dono)
    submitted --> approved: approve (aprovador/admin ≠ dono)
    submitted --> rejected: reject + comentário (aprovador/admin ≠ dono)
    rejected --> draft: reopen (dono)
    approved --> implemented: implement (admin)
    implemented --> [*]
```

Edição de campos (`PATCH`) só é permitida pelo dono e apenas em `draft`.

### 🗃️ Modelo de dados

```mermaid
erDiagram
    USERS ||--o{ CHANGE_REQUESTS : solicita
    USERS ||--o{ AUDIT_EVENTS : executa
    CHANGE_REQUESTS ||--o{ AUDIT_EVENTS : registra
    USERS { int id string username string full_name string role string password_hash }
    CHANGE_REQUESTS { int id string title string system string risk string status int requester_id int decided_by_id }
    AUDIT_EVENTS { int id int request_id int actor_id string action string from_status string to_status string comment string created_at string prev_hash string hash }
```

---

## 🚀 Como rodar

Pré-requisitos: **Python 3.12+** (testado no 3.14).

```bash
# 1. Clonar e entrar na pasta
git clone https://github.com/mateussfernandess/ops-request-portal.git
cd ops-request-portal

# 2. Criar e ativar o ambiente virtual
python -m venv .venv
# Windows (PowerShell):  .venv\Scripts\Activate.ps1
# Linux/macOS:           source .venv/bin/activate

# 3. Instalar dependências (inclui as de teste)
pip install -r requirements-dev.txt

# 4. Configurar variáveis de ambiente
cp .env.example .env     # no PowerShell: Copy-Item .env.example .env
# edite OPS_SECRET_KEY no .env, por exemplo com:
python -c "import secrets; print(secrets.token_urlsafe(48))"

# 5. Gerar dados fictícios (5 usuários + 12 pedidos em estados variados)
python -m scripts.seed --reset

# 6. Subir o servidor
uvicorn app.main:create_app --factory --reload
```

Acesse **http://127.0.0.1:8000** (interface) ou **http://127.0.0.1:8000/docs** (API interativa).

### 👤 Usuários de demonstração

Senha de todos: valor de `OPS_SEED_PASSWORD` (padrão `demo123` — apenas para uso local).

| Usuário | Papel |
|---|---|
| `alice`, `bruno` | solicitante |
| `carla`, `diego` | aprovador |
| `erin` | admin |

Roteiro sugerido: entre como `alice`, crie e envie um pedido → entre como `carla` e aprove → entre como `erin`, marque como implementado e abra **Auditoria** para ver a cadeia íntegra.

### 🔌 Exemplo de uso da API

```bash
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/auth/token \
  -d "username=alice&password=demo123" | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")

curl -s -X POST http://127.0.0.1:8000/api/requests -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title":"Rotacionar certificado TLS","system":"api-gateway-demo","risk":"medium"}'

curl -s -X POST http://127.0.0.1:8000/api/requests/1/transitions -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"action":"submit"}'
```

| Método | Rota | Quem |
|---|---|---|
| `POST` | `/api/auth/token` | público |
| `GET` | `/api/me` | autenticado |
| `GET`/`POST` | `/api/requests` | autenticado (criação: solicitante/admin) |
| `GET`/`PATCH` | `/api/requests/{id}` | quem pode ver / dono em rascunho |
| `POST` | `/api/requests/{id}/transitions` | conforme a tabela de transições |
| `GET` | `/api/requests/{id}/audit` | quem pode ver o pedido |
| `GET` | `/api/audit`, `/api/audit/verify`, `/api/users` | admin |

---

## 🧪 Testes

```bash
pytest -q
```

| Arquivo | O que cobre |
|---|---|
| `tests/test_auth.py` | login JWT, senha errada, token inválido, hash de senha, cookie `HttpOnly` |
| `tests/test_permissions.py` | visibilidade por papel, criação, segregação de funções, endpoints só-admin |
| `tests/test_workflow.py` | caminho feliz, rejeição com comentário, transições inválidas, estado terminal, edição só em rascunho, fluxo web |
| `tests/test_audit.py` | evento por mudança, falhas não auditadas, encadeamento de hash, bloqueio ORM e via trigger, detecção de adulteração |

Cada teste usa um banco SQLite isolado em diretório temporário.

---

## 📁 Estrutura de pastas

```
ops-request-portal/
├── app/
│   ├── main.py          # factory da aplicação FastAPI
│   ├── config.py        # Settings lidas de variáveis de ambiente / .env
│   ├── db.py            # engine, sessão e Base do SQLAlchemy
│   ├── models.py        # User, ChangeRequest, AuditEvent + proteções append-only
│   ├── security.py      # PBKDF2 e JWT
│   ├── deps.py          # usuário atual e require_roles()
│   ├── workflow.py      # máquina de estados, RBAC e segregação de funções
│   ├── audit.py         # gravação e verificação da cadeia de hashes
│   ├── schemas.py       # modelos Pydantic da API
│   ├── api.py           # rotas REST /api/*
│   ├── web.py           # rotas HTML
│   ├── templates/       # Jinja2
│   └── static/style.css
├── scripts/seed.py      # gerador de dados sintéticos
├── tests/               # pytest + TestClient
├── .env.example
├── requirements.txt / requirements-dev.txt
└── LICENSE
```

---

## 🔒 Decisões de segurança

- Nenhum segredo no código: `OPS_SECRET_KEY` vem do ambiente (sem ela, uma chave aleatória efêmera é gerada com aviso).
- **Limite de tentativas de login** (web e `POST /api/auth/token`): depois de `OPS_LOGIN_MAX_ATTEMPTS` falhas (padrão 5) em `OPS_LOGIN_WINDOW_SECONDS` (padrão 300 s) para o mesmo IP + usuário, o login responde `429` com `Retry-After` — inclusive com a senha correta. Login bem-sucedido zera o contador. O contador fica em memória (uma instância); com vários workers, precisaria de um armazenamento compartilhado como Redis.
- Erros de visibilidade retornam `404` (não `403`) para não revelar a existência de pedidos alheios.
- Transições que falham não geram evento de auditoria; transições válidas gravam estado + evento na mesma transação.
- Cookie de sessão `HttpOnly` + `SameSite=Strict`; `Secure` configurável via `OPS_COOKIE_SECURE`.
- **Token CSRF** (double-submit cookie) em todos os formulários web (`/login`, `/logout`, criação e transições): cada página define o cookie `csrf_token` e repete o valor num campo oculto; `POST` sem o campo ou com valor diferente do cookie retorna `403`. A API JSON não usa cookie (só `Bearer`), por isso não precisa do token.

---

## 🧭 Próximos passos

- [ ] Migrações com Alembic e suporte a PostgreSQL (triggers equivalentes em PL/pgSQL).
- [ ] Token CSRF explícito nos formulários e rate limiting no login.
- [ ] Janela de mudança (início/fim), categorias (padrão/normal/emergencial) e aprovação múltipla para risco alto.
- [ ] Ancoragem periódica do último hash da auditoria em armazenamento externo (WORM) para detectar truncamento da cauda.
- [ ] Notificações (e-mail/webhook) a cada transição.
- [ ] Interface com HTMX para ações sem recarregar a página, filtros e paginação.
- [ ] Dockerfile e pipeline de CI (lint + testes).

---

## 📄 Licença

[MIT](LICENSE) © 2026 Mateus Fernandes
