# 🛠️ Ops Request Portal — o "pode subir" sai do chat e vira trilha de auditoria

> [!WARNING]
> **Demo de portfólio.** Usuários, sistemas e pedidos são **fictícios**, gerados por `scripts/seed.py`. As credenciais de seed (usuários `alice`, `bruno`, `carla`, `diego`, `erin`, com a senha padrão `demo123` de `OPS_SEED_PASSWORD`) e os valores do `.env.example` servem **só para rodar localmente**. Não use este projeto como está em produção.

Mudança em produção costuma ser aprovada no lugar errado: uma mensagem no chat, um "ok" perdido numa thread de e-mail, uma planilha que alguém atualiza quando lembra. Funciona até o dia em que um número muda no painel, um job deixa de rodar ou uma auditoria pergunta **quem aprovou aquilo**. Aí a resposta está espalhada em três ferramentas, se ainda estiver em alguma. Para quem cuida de dados e de operação comercial, é o problema de sempre: o número mudou, mas ninguém sabe quando, por quê nem com autorização de quem.

Este portal dá um caminho único para a mudança: alguém **pede**, outra pessoa **decide**, alguém **implementa**. Cada passo vira um evento numa trilha que não dá para editar sem deixar rastro.

![Lista de pedidos de mudança vista pela admin: título, sistema, risco, status e solicitante (dados fictícios)](docs/interface-lista.png)

![Detalhe de um pedido implementado: Bruno pediu, Carla aprovou, Erin implementou, e cada evento tem seu hash na trilha de auditoria](docs/interface-detalhe.png)

<sub>Telas da interface rodando localmente com o seed fictício, logada como a admin de demonstração. A página **Auditoria** mostra a trilha global com o selo "Cadeia íntegra".</sub>

### 🧭 Decisões de arquitetura

- **A regra mora num lugar só.** Toda transição passa por `workflow.py`. Interface web, API e o próprio seed usam o mesmo caminho, então não existe "atalho pela API" que pule uma aprovação.
- **Segregação de funções no código, não na boa vontade.** Quem pediu não aprova nem rejeita o próprio pedido, nem mesmo o admin.
- **Uma auditoria que acusa adulteração.** Os eventos são append-only em três camadas (ORM, trigger no banco e hash SHA-256 encadeado), e `GET /api/audit/verify` aponta o primeiro evento alterado. O limite é conhecido: apagar só os últimos eventos não quebra a cadeia, e a correção está nos próximos passos.
- **SQLite e Jinja de propósito.** A demo sobe com um comando, sem Docker nem build de frontend. O custo dessa escolha, triggers específicos do SQLite, está assumido nos próximos passos (Alembic + PostgreSQL).
- **Não revelar o que não é seu.** Pedido fora da visibilidade de quem consulta responde `404`, não `403`.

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
- 🧪 **48 testes** pytest cobrindo autenticação, permissões, transições, auditoria, CSRF, limite de tentativas de login e cabeçalhos de segurança.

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
| `tests/test_auth.py` | login JWT, senha errada, token inválido, hash de senha, cookie `HttpOnly`, token CSRF (ausente, forjado, válido) |
| `tests/test_permissions.py` | visibilidade por papel, criação, segregação de funções, endpoints só-admin |
| `tests/test_workflow.py` | caminho feliz, rejeição com comentário, transições inválidas, estado terminal, edição só em rascunho, fluxo web |
| `tests/test_audit.py` | evento por mudança, falhas não auditadas, encadeamento de hash, bloqueio ORM e via trigger, detecção de adulteração |
| `tests/test_rate_limit.py` | bloqueio após N falhas (API e web), bloqueio por usuário, reset após sucesso, janela de tempo |
| `tests/test_security_headers.py` | cabeçalhos anti-clickjacking e `nosniff` em páginas, API, estáticos, redirecionamentos e erros |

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
├── docs/                # screenshots da interface usadas no README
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
- **Cabeçalhos de segurança** em todas as respostas (`app/main.py`): `X-Frame-Options: DENY` e `Content-Security-Policy: frame-ancestors 'none'` impedem que outro site carregue o portal num iframe e induza cliques em "Aprovar" (clickjacking); `X-Content-Type-Options: nosniff` e `Referrer-Policy: same-origin` completam. Não há CSP completa porque o Swagger UI em `/docs` carrega scripts de CDN.

---

## 🧭 Próximos passos

- [ ] Migrações com Alembic e suporte a PostgreSQL (triggers equivalentes em PL/pgSQL).
- [ ] Janela de mudança (início/fim), categorias (padrão/normal/emergencial) e aprovação múltipla para risco alto.
- [ ] Ancoragem periódica do último hash da auditoria em armazenamento externo (WORM) para detectar truncamento da cauda.
- [ ] Notificações (e-mail/webhook) a cada transição.
- [ ] Interface com HTMX para ações sem recarregar a página, filtros e paginação.
- [ ] Dockerfile e pipeline de CI (lint + testes).

---

## 📄 Licença

[MIT](LICENSE) © 2026 Mateus Fernandes
