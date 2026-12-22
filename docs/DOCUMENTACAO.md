# Documentação técnica — Overnex backend

Última atualização: 08/12/2026 (estado da branch `dev`, commit `695c1c7`).

Este documento junta, num lugar só, como o backend do Overnex funciona: a API, as telas, o banco, os jobs de dados e a automação do repositório. Ele foi escrito a partir do código, não só dos READMEs. Para o dia a dia, os guias curtos continuam valendo: [CLAUDE.md](../CLAUDE.md), [api/README.md](../api/README.md), [supabase/README.md](../supabase/README.md), os READMEs de [jobs/](../jobs/) e o [CONTRIBUTING.md](../CONTRIBUTING.md). As regras de negócio provisórias e o que falta fazer ficam no [TODO.md](../TODO.md). As contas de cada painel, uma a uma, estão em [LOGICA_DOS_CALCULOS.md](LOGICA_DOS_CALCULOS.md).

## Sumário

1. [Visão geral](#visão-geral)
2. [Como rodar localmente](#como-rodar-localmente)
3. [API — núcleo](#api--núcleo)
4. [API — telas e painéis](#api--telas-e-painéis)
5. [Banco de dados (Supabase)](#banco-de-dados-supabase)
6. [Jobs, automações e deploy](#jobs-automações-e-deploy)
7. [Glossário](#glossário)
8. [Divergências encontradas na documentação](#divergências-encontradas-na-documentação)

## Visão geral

O Overnex é o painel financeiro e comercial dos clientes da LANN. Este repositório tem três peças:

- o **banco** (Postgres do Supabase), com cadastros, segurança e os dados prontos para as telas;
- a **API** (FastAPI), a única peça que o front usa. Ela faz o login, confere o acesso e devolve o JSON pronto de cada tela;
- os **jobs diários**, que trazem os dados do DW dos clientes (Azure SQL) para o banco.

O front fica em outro repositório (`overnex-frontend`, React + Vite) e fala só com esta API, em `/api/*` no mesmo domínio, sem CORS. **O front só desenha:** números, status, rótulos e textos saem prontos da API.

```mermaid
flowchart LR
    DW["Azure SQL<br/>(DW dos clientes)"] -->|snapshot 9h| ST["Supabase Storage<br/>(Parquet)"]
    DEMO["gerador da demo"] --> ST
    ST -->|carga| MART["Postgres: mart"]
    CFG["Postgres: cfg + seg<br/>(cadastro e segurança)"] --- API
    MART --> API["API FastAPI<br/>(Azure App Service)"]
    API <-->|/api/*| CF["Worker Cloudflare<br/>(serve o front)"]
    CF <--> U["Navegador"]
    API -->|login| AUTH["Supabase Auth (GoTrue)"]
```

### Mapa do repositório

| Pasta | O que é |
|---|---|
| [api/](../api/) | FastAPI: login, checagem de acesso, Gestão e o JSON de cada tela |
| [supabase/](../supabase/) | migrations, seed (base fictícia "Padrão LANN"), testes pgTAP, scripts de produção |
| [jobs/snapshot/](../jobs/snapshot/) | Azure SQL → Parquet no Supabase Storage, às 9h de Fortaleza |
| [jobs/carga/](../jobs/carga/) | Parquet do Storage → schema `mart` |
| [jobs/demo/](../jobs/demo/) | dados fictícios da Distribuidora Overnex (empresa de demonstração) → Storage |
| [.github/workflows/](../.github/workflows/) | CI, fluxo diário, convites, deploy da API e merge automático de PR |
| [docs/](./) | este documento e os estudos de opções (login e RLS, mart multicliente, convite pela Gestão) |

### Conceitos centrais

- **Cliente** (`cfg.cliente`): a "empresa" que a pessoa escolhe no front (ex.: PJ Cortes). Vai na URL como `?cliente=<slug>`.
- **Unidade** (`cfg.empresa`): uma filial ou loja do cliente, com setor, segmento, grupo e endereço. As telas somam as unidades pedidas em `?unidades=`.
- **Perfil** (`seg.usuario.perfil`): um de quatro fixos. `admin` (Admin BORD, vê tudo e abre a Gestão), `consultor` (carteira de clientes, Gestão só para ler), `cliente_principal` e `cliente_usuario`.
- **Painel / tela**: identificado por código (`VG-01`, `COM-01`…). Ligado por cliente em `cfg.cliente_tela`. Quem vê cada um é decidido por `seg.telas_da_pessoa`.
- **Setor**: alguns painéis só existem para unidades de um setor (hoje, a Distribuidora).
- **Isolamento**: o RLS do banco só mostra o cliente escolhido. O cliente e as unidades da requisição são só uma escolha entre o que o banco libera à pessoa, nunca uma permissão.

### Pilha

Python 3.12 com `uv`; mypy em modo strict; ruff com linha de 100. FastAPI síncrono, psycopg 3 com pool, pydantic-settings, PyJWT. Postgres 17 (Supabase), pgTAP. pyarrow nos jobs. GitHub Actions para CI, jobs e deploy; Azure App Service para a API.

## Como rodar localmente

```bash
# 1. Banco (precisa de Docker), na raiz
supabase start && supabase db reset && supabase test db
#    Sem Docker: powershell -ExecutionPolicy Bypass -File supabase\banco_local.ps1
#    (Postgres 17 do Windows; não roda pgTAP nem carrega o plano de contas)

# 2. API, em api/
uv sync
uv run fastapi dev --port 8001          # http://127.0.0.1:8001/docs  (AMBIENTE=dev)
#    Com AUTH_FAKE=1, use "Authorization: Bearer fake:<id_autenticacao>" (ids do seed em api/README.md)

# 3. Checagens do CI
cd api        && uv run ruff format --check . && uv run ruff check . && uv run mypy app && uv run pytest -m "not db"
cd jobs/carga && uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run pytest -m "not integracao"
cd jobs/demo  && uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run pytest

# 4. Outros
uv run python -m scripts.export_openapi            # (api/) regenera api/openapi.json para o front
uv run python -m demo --saida saida                 # (jobs/demo/) gera os Parquet da demo sem enviar
```

> **Registro de mudanças:** cada commit traz uma entrada em [MUDANCAS.md](MUDANCAS.md). Nos commits e pushes feitos pelo Claude Code, o hook [.claude/hooks/exigir_mudancas.py](../.claude/hooks/exigir_mudancas.py) recusa o comando sem ela.

> **Cuidado:** o `api/.env` local pode apontar para o banco de produção. Confira antes de qualquer coisa que escreva no banco. Nunca rode o CLI do Supabase contra o projeto remoto (`--linked`, `db push`) sem combinar antes.

## API — núcleo

Esta seção cobre tudo em `api/` exceto `api/app/telas/`, que tem seção própria. A API é um app FastAPI síncrono. As rotas são `def`, e o Starlette as roda num pool de threads. A API fala com o Postgres do Supabase pelo psycopg 3, com pool, como o role `api_site`. As decisões de acesso são tomadas em Python, e o RLS do banco garante o isolamento por cliente. Uma regra de desempenho explica muitas escolhas abaixo: cada ida ao banco custa caro (os comentários do código falam em ~120 ms), então **contar idas ao banco importa mais que otimizar uma consulta**.

### Ciclo de uma requisição

O que acontece, em ordem, num `GET /api/telas/...` ou `/api/admin/...` autenticado:

0. **Middleware `CabecalhosDaApi`** ([cabecalhos.py](../api/app/core/cabecalhos.py)), o mais de fora, ASGI puro. Em toda resposta de `/api/*`, inclusive no 403 do segredo do proxy e nos erros, acrescenta `Cache-Control: no-store` (se a rota não definiu outro) e `X-Content-Type-Options: nosniff`.
1. **Middleware `SegredoDoProxy`** ([proxy.py](../api/app/core/proxy.py)). É ASGI puro, sem `BaseHTTPMiddleware`, e só é instalado se `PROXY_SEGREDO` tiver valor. O pedido precisa trazer exatamente um cabeçalho `X-Proxy-Segredo`, comparado com `hmac.compare_digest`. Sem ele, a resposta é `403 {"detail":"Acesso negado."}` com `Cache-Control: no-store`. `/health` fica de fora (`CAMINHOS_LIVRES`). Como só o Worker da Cloudflare tem o segredo, o uvicorn pode confiar no `X-Forwarded-For` de qualquer origem (`--forwarded-allow-ips="*"`).
2. **`get_usuario`** ([seguranca/auth.py](../api/app/seguranca/auth.py)). Lê o `Authorization: Bearer`.
   - Com `AUTH_FAKE=1` e `AMBIENTE=dev`, aceita `fake:<id_autenticacao>`.
   - Senão, valida o JWT do Supabase: JWKS do projeto, só ES256, `aud=authenticated`, `iss={SUPABASE_URL}/auth/v1`, `exp/iat/sub` obrigatórios, `role=authenticated`, não anônimo, folga de 60 s.
   - Devolve `UsuarioToken(id_autenticacao, email, sessao_id)`.
   - Falhas: token ruim dá 401 `"Não autenticado."`; JWKS fora do ar dá 503 `"Autenticação indisponível."`.
3. **`get_sessao`** ([core/db.py](../api/app/core/db.py)). Pega uma conexão do pool e cria `Sessao(conn, usuario, pool, registrar_uso=True)`. É **uma transação por requisição**. A conexão está em autocommit, e o `begin` só é mandado junto com a primeira consulta (ver `em_uma_ida`).
4. **Checagem de acesso** pela dependência da rota: `exigir_tela_consolidada`, `exigir_admin`, `exigir_gestao`, `exigir_tabela` etc., todas em [acesso.py](../api/app/seguranca/acesso.py).
   - `_Checagem` chama `ler_fatos`, que manda numa ida só (pipeline): `begin`, `select * from seg.contexto_acesso(id_autenticacao, codigo_tela, slug)` e, opcionalmente, consultas `junto` da própria rota.
   - A função SQL resolve o usuário, escolhe o cliente e faz `set_config('app.usuario_id', …, true)` e `set_config('app.cliente_id', …, true)`. A partir dali o RLS só mostra o cliente escolhido.
   - As linhas de `junto` ficam em `sessao.adiantadas`.
   - As 6 etapas são decididas em Python. Cada decisão, permitida ou negada, vira uma tupla em `sessao.logs`, ainda não gravada.
5. **Handler** da rota. Usa `ctx.sessao.conn`, já com o RLS. As telas abrem conexões extras com `conexao_paralela(pool, usuario_id, cliente_id)`, que repete o `set_config` e sempre faz rollback no fim.
6. **Fim da requisição**, de volta em `get_sessao`:
   - sucesso: `_gravar_logs_e_confirmar` manda numa ida só o `insert` em `seg.log_acesso`, `seg.usar_sessao(sessao_id, id_autenticacao)` e o `commit`;
   - `AcessoNegado`: o mesmo (o log da negação fica gravado; nada além dele foi escrito) e o erro segue para o handler;
   - qualquer outra exceção, inclusive `HTTPException`: `rollback`, e o log daquela requisição se perde.
7. **Gravações que o front relê logo em seguida** chamam `confirmar_agora(sessao)` antes de responder. Segundo o comentário em `db.py`, o FastAPI roda o fim das dependências com `yield` só depois de mandar a resposta. Depois do `confirmar_agora`, o resto da requisição corre em outra transação, sem `app.usuario_id`.
8. **Handlers de erro** ([main.py](../api/app/main.py)):

| Exceção | Resposta |
|---|---|
| `AcessoNegado` | 403 `{"detail": exc.resposta}`, por padrão `"Acesso negado."`, sem dizer a etapa |
| `ErroAuth` | status próprio, `Cache-Control: no-store`, `Retry-After` se houver, apaga o cookie se pedido |
| `GoTrueIndisponivel` | 503 `"Autenticação indisponível."` |
| `RequestValidationError` | 422 só com `loc` e `msg`, **sem ecoar o valor recebido** |
| `Exception` | 500 `"Erro interno."`, com o stack trace no log |

**Uso da sessão de login.** `seg.usar_sessao` só atualiza `seg.sessao_uso.ultimo_uso` se a sessão ainda está dentro do limite da pessoa, e no máximo uma vez por minuto (migration 40). Isso **não nega** o pedido corrente. Quem derruba a sessão parada é o `POST /api/auth/renovar`.

**Montagem do app** (`create_app`):
- `Settings` inválido levanta exceção e o app não sobe.
- O `lifespan` cria o pool e o abre com `wait=False`: a API sobe mesmo com o banco fora, e `/health` acusa.
- O cliente `GoTrue` só é criado com `AUTH_PROVEDOR=supabase`, e só então o router `/api/auth` é incluído.
- `/docs` e `/openapi.json` só existem em `AMBIENTE=dev`.
- Não há CORS: front e API ficam no mesmo domínio.

### Módulos

#### `core/` — configuração, banco, cache, erros, proxy

- **[config.py](../api/app/core/config.py)**
  - `Settings` (pydantic-settings, lê `.env`, `hide_input_in_errors=True` para nunca ecoar segredos).
  - O `_validar` recusa: `AUTH_FAKE`, `VISAO_GERAL_DEMO`, `PAINEIS_A_DECIDIR` ou `COOKIE_SEGURO=false` fora de dev; `AMBIENTE=prod` sem `PROXY_SEGREDO`; segredo com menos de 32 caracteres; Supabase sem `SUPABASE_URL`, `SUPABASE_ANON_KEY` e `FRONT_URL`; formatos inválidos de `GITHUB_CONVITES_*`.
  - **Sem `AMBIENTE`, o padrão é `prod`.**
  - `ConfigCadastro` e `ConfigConvites` ficam fora de `Settings` de propósito: a chave secreta do Supabase e as conexões `postgres` e `carga` nunca entram no ambiente da API publicada.
  - `email_de_admin()` confere o domínio contra `ADMIN_DOMINIOS`. `get_settings()` tem `lru_cache`.
- **[db.py](../api/app/core/db.py)**
  - `criar_pool`: `ConnectionPool` com `prepare_threshold=None` (o pooler do Supabase em modo transação não aceita prepared statements), `row_factory=dict_row` e `autocommit=True`.
  - `checar_se_parada(segundos)`: só testa a conexão emprestada se ela ficou parada mais que `DB_TESTE_PARADA_SEGUNDOS`. O teste custa uma ida, e o pooler ou o Azure fecham conexão parada. A hora da devolução fica num `WeakKeyDictionary`.
  - `em_uma_ida(conn, {nome: (sql, params)})`: várias consultas num pipeline, com o `begin` na frente se ainda não há transação. Os `fetchall` só rodam depois de sair do pipeline; um fetch lá dentro custaria outra ida (medido em 11/11/2026).
  - `sem_transacao(conn)`: diz se o `begin` ainda precisa ir junto.
  - `Sessao` (dataclass) e `get_sessao`, `confirmar_agora`, `conexao_paralela`, descritos acima.
- **[cache.py](../api/app/core/cache.py)**, três caches:
  - `memo(chave, calcular)`: por requisição, só dentro de `with por_requisicao()`, via `ContextVar`. Guarda fontes, parâmetros e feriados lidos por várias seções.
  - `existe(conn, "esquema.tabela")` e `existe_coluna(...)`: guardam só o "existe". Uma migration nova vale sem reiniciar a API, e o código tolera banco sem migrations recentes.
  - `CacheComPrazo`: LRU com prazo e thread-safe. `obter_ou_montar` faz quem pede uma chave já em montagem esperar o `Future` de quem está montando (a pré-montagem da sessão e o clique do usuário montam uma vez só). `apagar_se` é usado pela Gestão para invalidar as telas de um cliente.
- **[erros.py](../api/app/core/erros.py)**: `AcessoNegado(etapa, motivo, resposta="Acesso negado.")`. Etapa e motivo vão só para o log.
- **[proxy.py](../api/app/core/proxy.py)**: `SegredoDoProxy`, descrito acima. Websocket sem segredo é fechado com o código 1008.

#### `seguranca/` — autenticação, acesso em 6 etapas, perfis, setores

- **[auth.py](../api/app/seguranca/auth.py)**
  - `get_usuario`, `validar_token_supabase` e `validar_token_entra`. O Entra usa RS256, os dois formatos de issuer (v1 e v2) e confere `tid`; está desligado por `AUTH_PROVEDOR`.
  - O `PyJWKClient` fica em `lru_cache`, com as chaves em cache por 1 h.
  - O token fake é checado duas vezes (pelo `Settings` e em `get_usuario`), de propósito.
- **[acesso.py](../api/app/seguranca/acesso.py)**, o centro da autorização.
  - **Etapas:**
    1. usuário ativo;
    2. cliente escolhido: `?cliente=<slug>` dentro do alcance da pessoa, ou o único vínculo; o admin escolhe qualquer cliente ativo;
    3. papel do vínculo (`leitor`, `gestor`, `admin`);
    4. tela ligada no cliente, liberada à pessoa (`seg.telas_da_pessoa`, migration 38) e válida no setor; para tabela, registrada em `cfg.fonte_carga` e liberada em `cfg.perfil_tabela`;
    5. unidades pedidas dentro do vínculo;
    6. dado nominal.
  - **Dados:** `FatosAcesso` é o retorno de `seg.contexto_acesso` (vínculos, `perfis_tela`, empresas, perfil, `cliente_id`, setores, setor de cada unidade). Faltando colunas das migrations 34 e 35, o código cai em "sem setor" em vez de quebrar.
  - **Funções de verificação:**

| Função | Etapas | Devolve |
|---|---|---|
| `verificar_sessao` | 1 a 3 | `ContextoSessao`; aceita "sem cliente" (admin, mais de um vínculo ou nenhum) |
| `verificar_acesso_consolidado` | todas | `ContextoConsolidado`, com `unidades`, `empresas` e `escopo` |
| `verificar_acesso` | todas, com uma `?empresa=` | `ContextoAcesso` (hoje só a FIN-01) |
| `verificar_acesso_tabela` | todas, para tabela | `ContextoTabela` |
| `verificar_admin` | admin | `ContextoAdmin` |
| `verificar_gestao` | admin ou consultor | `ContextoAdmin(consultor=True)` para o consultor |

  - **Dependências FastAPI:** `exigir_tela`, `exigir_tela_consolidada`, `exigir_tabela`, `exigir_admin(recurso)`, `exigir_admin_no_cliente(recurso)`, `exigir_gestao(recurso)` e `exigir_gestao_no_cliente(recurso)`.
  - **Decisões não óbvias:**
    - O slug e as unidades da query são **só uma escolha** dentro do que o banco libera; fora disso, 403.
    - `ler_unidades` valida `?unidades=`: UUIDs com hífen, no máximo 500 (`MAX_UNIDADES`). Lista vazia ou id inválido dá 422 `"Filtro inválido."`.
    - Pedir todas as unidades liberadas equivale a não pedir (`None`), e aí as linhas sem unidade também entram. A tupla de unidades sai na ordem das liberadas, para estabilizar a chave de cache.
    - Painel de setor: `_no_escopo` recorta as unidades às do setor, e o resultado pode ficar vazio (a tela responde só com o aviso).
    - O log tem uma coluna de empresa: com mais de uma unidade pedida, a contagem vai no `motivo`.
    - Na Gestão, slug inexistente dá **404 para o admin** (sem log, porque a `HTTPException` faz rollback) e **403 para o consultor**, que não fica sabendo se a empresa existe.
    - `verificar_acesso_tabela` faz duas consultas fora do pipeline (`cfg.fonte_carga` e `seg.usuario_perfil` × `cfg.perfil_tabela`) e usa o modelo antigo de perfis por cliente.
- **[perfis.py](../api/app/seguranca/perfis.py)**
  - Os 4 perfis fixos: `admin`, `consultor`, `cliente_principal`, `cliente_usuario`. `DO_CLIENTE` são todos menos o admin.
  - `SESSOES = (30, 60, 240, 480, 720, 1440)` minutos. Acima de 720 (`SESSAO_MAXIMA_COMUM`), só o Admin BORD.
  - O padrão de sessão de cada perfil e o papel do vínculo ficam no banco (`seg.sessao_padrao`, `seg.papel_do_perfil`).
- **[setores.py](../api/app/seguranca/setores.py)**
  - `SETORES_DA_TELA`: COM-04, EST-01, CMP-01, CMP-02 e LOG-01 são só da Distribuidora.
  - `tela_vale` e `vale_no_setor` decidem se o painel vale. Os geradores de texto pronto (`nota_fora_do_setor`, `msg_ligar_fora_do_setor`, `rotulo_escopo`, `aviso_fora_do_escopo`) usam `Genero` (artigo e pronome do setor).
  - Mudar o setor de uma unidade não apaga a configuração: o painel só deixa de valer.

#### `auth/` — login por e-mail e senha (Supabase Auth)

O front nunca fala com o Supabase. As rotas `POST /api/auth/*` repassam ao GoTrue.

- **Cookie e contrato.** O refresh token fica no cookie `ovx_refresh`: `HttpOnly`, `SameSite=Strict`, `Path=/api/auth`, `Secure` conforme `COOKIE_SEGURO` e `Max-Age=AUTH_REFRESH_SEGUNDOS`. O access token vai no corpo e fica só na memória do front.
- **`Content-Type` obrigatório.** Todas as rotas exigem `application/json` (dependência `exigir_json`, senão 415). Junto com o `SameSite=Strict`, isso fecha a porta para formulário de outro site.
- **[router.py](../api/app/auth/router.py)**
  - `entrar`: limites e depois `gotrue.entrar`. E-mail inexistente, senha errada e e-mail não confirmado dão o mesmo 401.
  - `renovar`: o 429 do Supabase vira 503 sem derrubar o cookie, porque a cota é do IP da API e não do usuário. Sessão parada dá 401 `MSG_INATIVIDADE`, encerra a sessão no GoTrue e apaga o cookie.
  - `sair`: sempre 204. Faz logout `scope=local` no GoTrue com o access token (se não for fake). Se ele não veio ou o GoTrue o recusou, troca o refresh token do cookie por uma sessão (`gotrue.renovar`) e a encerra (`_encerrar_pelo_refresh`): o refresh token não segue valendo depois da saída. Com o GoTrue fora do ar, não tenta de novo.
  - `esqueci_senha`: sempre 204, para não revelar quem tem conta.
  - `definir_senha`: confere a política (`problemas_da_senha`: 8 caracteres, uma maiúscula `[A-ZÀ-Ý]`, um número, até 72 bytes por causa do bcrypt) **antes** do `/verify`, que gasta o link. Link vencido ou usado dá 410; depois grava a senha e já entra.
  - `_concluir`: confere o cadastro. Se a pessoa tem login no Supabase mas não está ativa no Overnex, encerra a sessão recém-criada e responde 403.
  - `RespostaAuth`: `accessToken`, `expiraEm`, `usuario{nome,email}` e `inatividadeSegundos`, que o front usa para contar a inatividade.
- **[gotrue.py](../api/app/auth/gotrue.py)**
  - Cliente `httpx` com timeout de 10 s (5 s para conectar). 5xx e falha de rede viram `GoTrueIndisponivel`; 4xx vira `GoTrueErro(status, codigo, corpo)`.
  - Chave em formato JWT (legada) também vai no `Authorization`; as novas `sb_*` só no `apikey`.
  - `_sessao` lê o `session_id` do access token sem verificar a assinatura, porque o token acabou de chegar do próprio GoTrue por HTTPS.
  - `convidar` e `apagar_usuario` exigem a chave secreta e só são usados pelos CLIs.
- **[limite.py](../api/app/auth/limite.py)**
  - `LimiteTentativas`: janela deslizante em memória, thread-safe, com varredura a cada 1000 registros.
  - Limites: senha errada por e-mail+IP, 5 em 15 min (só conta o 401, e acertar zera); entrar por IP, 50 em 5 min (também protege a cota de 150 chamadas a `/token` a cada 5 min que o Supabase dá ao IP da API); esqueci-senha, 3 por e-mail+IP e 10 por IP em 15 min.
  - Tentativa recusada não conta, então o `Retry-After` não cresce a cada clique.
  - **Vale por processo**: com mais de uma instância, cada uma conta as suas.
- **[cadastro.py](../api/app/auth/cadastro.py)**
  - `get_verificar_cadastro` devolve `verificar(id_autenticacao, recurso, sessao=("iniciar"|"renovar", session_id))`. Tudo vai num pipeline em conexão própria (as rotas de auth não usam `get_sessao`), nesta ordem: `begin`; `seg.renovar_sessao` (só na renovação, resultado em `app.renovou`); `seg.resolver_usuario`, que define `app.usuario_id`; a leitura do cadastro ativo com o limite de inatividade; o `insert` em `seg.log_acesso` (recurso `auth:<rota>`; negado = etapa 1); `seg.iniciar_sessao` (no login e no definir-senha, só se ativo; marca o primeiro acesso); `commit`.
  - Renovação recusada levanta `SessaoParada` e não grava log.

#### `sessao/` — `GET /api/sessao`

[sessao/router.py](../api/app/sessao/router.py) devolve a moldura do front.

- **Conteúdo do `SessaoPayload`:** usuário (nome e e-mail do cadastro, não do token); perfil e rótulo; `gestao` (admin ou consultor); `clientes` que a pessoa pode abrir (o RLS de `cfg.cliente` recorta); do cliente escolhido: `cliente`, `papel`, `empresas` (unidades na ordem da árvore), `negocios` (árvore setor › grupo › unidade), `telas` e `periodos` (meses com faturado em `mart.resumo_mensal` mais o mês do último snapshot, do mais recente para o mais antigo; cada um com `id`, `rotulo`, `dadosAte`, `ano` e `rotuloCurto`, os dois últimos para o calendário de meses do filtro "Período"); e um `aviso` pronto para quem não tem empresa.
- **Uma ida ao banco.** `exigir_sessao_com_moldura` passa `consultas_da_sessao` como `junto` da checagem. As consultas do cliente usam `(select seg.cliente_atual())` no lugar de parâmetro, porque o cliente já foi escolhido pela função de acesso.
- **Telas de outro setor** ficam fora de `telas`, mesmo ligadas.
- **Pré-montagem.** No fim, `preparo.agendar(...)` ([telas/preparo.py](../api/app/telas/preparo.py)) pré-monta em segundo plano as telas liberadas, no cache.

#### `negocios/` — bandeja "Negócios"

- **[arvore.py](../api/app/negocios/arvore.py)**: `Unidade`, `ordenar` (ordem de `cfg.setor`, com "sem setor" no fim; grupo, com "sem grupo" no fim; nome em ordem natural, sem acento nem caixa) e `setores_negocio`. `negocios()` devolve `None` só sem unidade; desde 04/12/2026 vem mesmo com um negócio só. `telas_por_setor`, `totais` (soma unidade → grupo → setor) e `rotulo_valores` ("Valores: faturado de 1º a 12/10" ou "… em setembro de 2026").
- **[router.py](../api/app/negocios/router.py)**: `GET /api/negocios?cliente=&mes=` devolve o faturado do mês (`mart.resumo_mensal`, medida `faturado`, tabelas `f_vendas_*`) do setor, do grupo e da unidade. Uma ida só, via `junto`. `mes` fora da lista dá 422; sem dados, 200 com os mapas vazios.
- **[contrato.py](../api/app/negocios/contrato.py)**: `NegociosSessao` e `NegociosValores`. Os ids de grupo seguem `"<setor>/<grupo>"`.

#### `admin/` — Gestão

- **[router.py](../api/app/admin/router.py)**: as rotas da tabela adiante.
  - Padrão das gravações: dependência `exigir_admin*`, chamada a `clientes.*`, `usuarios.*` ou `convites.*` (que **não** confirmam a transação) e depois `_gravado(ctx)`, que faz `confirmar_agora` e responde 204.
  - Com `telas_do_cliente=True`, `_gravado` também invalida as respostas em cache da Visão geral e dos painéis daquele cliente (nome da empresa, unidade, preferência, feriado).
  - `NaoEncontrado` vira 404 e `RegraInvalida` vira 422, sempre com o texto pronto em `detail`.
- **[clientes.py](../api/app/admin/clientes.py)**, empresas (`cfg.cliente`).
  - `gestao()`: barra lateral com o estado das camadas, numa ida.
  - `cliente()`: todas as abas numa ida de 12 consultas. Para o consultor, `_cliente_consultor` devolve a versão reduzida (abas Implantação, Unidades e Prontidão; `permissoes` de só leitura).
  - Gravações: `criar` (slug derivado do nome por `slug_do_nome` se não vier), `mudar` (só o nome), `mudar_unidade`, `ligar_painel`, `mudar_matriz`, `mudar_nomes`, `mudar_matriz_pessoa`, `mudar_nomes_pessoa`, `gravar_preferencia`, `gravar_feriado` e `apagar_feriado`.
  - **Regras de `ligar_painel`:** painel sem dado não liga (422); painel de setor que o cliente não tem não liga (422); na primeira vez que é ligado, os perfis fixos recebem a matriz padrão do catálogo, menos o Cliente usuário, que é marcado pessoa a pessoa (migration 38).
  - A matriz por perfil recusa o admin (vê tudo) e o Cliente usuário (por pessoa).
  - `GravacaoBarrada`: o `UPDATE` não alcançou a linha. Em geral é migration ou grant faltando; vira 500, com o motivo no log.
- **[catalogo.py](../api/app/admin/catalogo.py)**, catálogo fechado dos painéis.
  - `NIVEIS`: Universal Básico, Universal Completo e Módulo Distribuidora.
  - `CAMADAS`: as seções do menu (Comercial, Financeiro, Pessoas, mais Estoque, Compras e Logística, só na Distribuidora).
  - `PAINEIS`: 13 painéis, na ordem do menu.
  - `tem_dado()`: alguma fonte ativa com carga `ok` cuja tabela começa com um prefixo de `exige`. É **regra provisória**.
  - `usada_por()` alimenta a aba Prontidão dos dados. O catálogo importa `CODIGOS`, `NOMES` e `NOMINAL` de `telas/paineis/router.py`.
- **[usuarios.py](../api/app/admin/usuarios.py)**, pessoas.
  - `situacao()` escolhe a situação que mais pede ação (desativado, convite na fila, não enviado, vencido, sem empresa, convite enviado, ativo); `acao_convite()`; `ao_entrar()`; `filtros()`.
  - Gravações: `mudar`, `mudar_sessao`, `mudar_acesso` (desativar também chama `seg.encerrar_sessoes`) e `apagar` (só desativado; o login no Supabase vai para a fila `seg.login_a_apagar`). `registrar()` grava `seg.log_alteracao` com o antes e o depois.
  - **Regras:** Admin BORD só com e-mail de `ADMIN_DOMINIOS`, e sem vínculos; o último admin ativo não perde o perfil nem o acesso; ninguém tira o próprio perfil de admin nem desativa ou apaga a si mesmo; sessão igual ao padrão do perfil é gravada como `null`, para acompanhar o padrão.
- **[convites.py](../api/app/admin/convites.py)**, convite por fila.
  - `pedir()`: valida e chama `seg.pedir_convite`, que cria `seg.usuario` sem login, os vínculos e a fila.
  - `repedir()`: só para quem está ativo, ainda não entrou e não tem pedido na fila.
  - `acionar_envio()`: roda em `BackgroundTasks` e faz `POST` em `api.github.com/.../actions/workflows/{workflow}/dispatches`. Nunca levanta erro; sem o token, o pedido espera a rodada de hora em hora do job.
  - `mensagem()` diz se o convite "sai em instantes" ou "em até uma hora".
- **[contrato.py](../api/app/admin/contrato.py)**: payloads (`GestaoPayload`, `ClientePayload`, `UsuariosPayload`…) e corpos (`Mudanca*`, `NovaEmpresa`, `NovoUsuario`). Como `ModeloCamel` tem `extra="forbid"`, um campo a mais dá 422.
- **[textos.py](../api/app/admin/textos.py)**: datas em texto pronto no horário de Fortaleza, UTC−3 fixo, sem depender do `tzdata` (`quando()` dá "hoje, 9h14"; `hora()` dá "9h00").

**Acoplamento a notar.** O núcleo importa de `telas/`: `ModeloCamel` vem de `telas/moldura.py` (usado também em auth e sessão), a invalidação de cache vem de `telas/visao_geral` e `telas/paineis`, e o catálogo usa constantes dos painéis.

#### `dados/` — `GET /api/dados/{tabela}`

[dados/router.py](../api/app/dados/router.py) devolve as linhas cruas de uma tabela `mart.*`.

- **Entrada segura:** o nome da tabela passa por regex (`^[a-z][a-z0-9_]{0,62}$`) e pela etapa 4 (registrada em `cfg.fonte_carga`). As colunas vêm de `information_schema`, sem `_cliente_id`. O SQL é montado com `psycopg.sql.Identifier`: a requisição nunca manda SQL nem nome de coluna.
- **Paginação** por `_linha` (`apos`, `limite` de 1 a 5000, padrão 1000). Busca uma linha a mais para preencher `proximo`.
- **Células:** `Decimal` vira `float`, datas viram ISO e bytes viram base64. **`atualizadoEm`:** o `data_snapshot` da última carga `ok` da tabela. Tabela registrada mas ainda não criada: 404.

#### `farol/` — classificação saudável / atenção / crítico

- [status.py](../api/app/farol/status.py): `Faixa(atencao, critico, maior_melhor)` e `status(valor, faixa)`, função pura. O valor exatamente no limite fica na faixa melhor; `None` ou NaN dão `None`.
- [parametro.py](../api/app/farol/parametro.py): lê as faixas de `cfg.parametro_cliente` (chave `farol.<indicador>`, JSON com `atencao`, `critico`, `maior_melhor`, `min`, `max`, `meta`, `referencia` e `atencao_alem`; um `critico_alem` gravado é ignorado, com aviso no log), vigente na data, com padrão no código. Parâmetro inválido vai para o log e usa o padrão. `Farol` dá `arco()`, `ponteiro()`, `faixas()`, `faixa_saudavel()` e `status_no_arco()` para o velocímetro, e `deslocado()` aplica limites relativos. Desde 15/12/2026 o velocímetro tem 4 faixas num arco simétrico em torno da meta: crítico › atenção › saudável › atenção quando maior é melhor, e atenção › saudável › atenção › crítico quando menor é melhor. Do lado "bom" da meta, é saudável até quase a ponta do arco e atenção numa faixa pequena no fim, nunca crítico. O raio do arco cobre a escala pedida e deixa a faixa crítica do lado ruim com pelo menos metade da largura da atenção vizinha. O limite de atenção do lado bom é `limite_alem()`: o `atencao_alem` do parâmetro ou, sem ele (todos os `PADROES`), a ponta do arco menos meia largura da atenção do lado ruim; se isso cair antes do espelho do limite de atenção, a largura da atenção do lado ruim depois da meta (ou o espelho, se maior). O fundo do minigráfico (`faixa_saudavel()`) vai do limite de atenção até esse limite antigo, para não achatar a linha (a decidir). Na Visão geral, `padrao.frase_alem` acrescenta à `regra` de cada velocímetro "Longe demais do outro lado pede atenção: no velocímetro, atenção acima de Z." (ou "abaixo de"), com Z lido das faixas do gauge. O status dos velocímetros (`status_no_arco`) segue a faixa do ponteiro; `status()`, de um lado só, continua nos usos sem arco (tabelas, kpis e cartões da Equipe, Pessoas, Projeção, Financeiro e ponto de equilíbrio).

#### `pdf/`

[pdf/router.py](../api/app/pdf/router.py) é só o `APIRouter(prefix="/api/pdf")`, **sem rotas**, com um TODO de gerar o PDF a partir do mesmo payload das telas.

#### `cli/` — comandos fora da API publicada

- **[convidar_usuario.py](../api/app/cli/convidar_usuario.py)**: `uv run python -m app.cli.convidar_usuario --email … --nome … --perfil … --cliente <slug> [--sessao N]`, ou `--reenviar`. Confere os clientes e o e-mail no banco, convida no Supabase Auth (link `{FRONT_URL}/definir-senha`) e grava `seg.usuario` e os vínculos numa transação. Se a gravação falhar, apaga o login recém-criado. Usa `ConfigCadastro`: `SUPABASE_SERVICE_ROLE_KEY` e `DATABASE_URL_ADMIN` (`postgres`, ignora o RLS).
- **[enviar_convites.py](../api/app/cli/enviar_convites.py)**: o job do workflow `convites.yml`. Primeiro apaga os logins de `seg.logins_a_apagar()`, para liberar o e-mail de quem foi apagado e convidado de novo. Depois manda os pendentes (`processar`) e grava o resultado com `seg.concluir_convite`. `motivo_da_recusa` traduz o erro do GoTrue em texto para a Gestão. Usa o role `carga`, que em `seg` só executa as funções das filas. A saída mostra só o número do pedido, sem e-mail nem nome. Se falhar ao gravar o resultado, marca o pedido como falho para não reenviar o mesmo e-mail.

#### `scripts/`, Dockerfile, pyproject

- **[export_openapi.py](../api/scripts/export_openapi.py)**: `uv run python -m scripts.export_openapi [destino]` grava `api/openapi.json`, de onde o front gera os tipos. Define variáveis falsas só para montar o app; o pool não abre porque o lifespan não roda.
- **[Dockerfile](../api/Dockerfile)**: ver [Deploy da API](#deploy-da-api). O `.dockerignore` exclui `.env*` (menos `.env.example`), `tests` e `scripts`.
- **[pyproject.toml](../api/pyproject.toml)**: Python 3.12; dependências `fastapi[standard]`, `pydantic-settings`, `psycopg[binary]`, `psycopg-pool`, `pyjwt[crypto]`, `holidays` e `httpx`. ruff com linha de 100 (ignora RUF001–003, por causa dos acentos, e N818); mypy strict com o plugin do pydantic; pytest com `--strict-markers` e o marcador `db`.

### Rotas HTTP do núcleo

Todas devolvem JSON. "Autenticado" quer dizer `Authorization: Bearer <access token>`; sem token, ou com token inválido, a resposta é 401. Com `PROXY_SEGREDO` ligado, tudo menos `/health` exige o `X-Proxy-Segredo`. As rotas de `/api/telas/*` estão na [seção de telas](#rotas-http-de-telas).

| Método | Caminho | Quem pode | Devolve |
|---|---|---|---|
| GET | `/health` | qualquer um (livre do proxy) | 200 `{"status":"ok"}` se `select 1` responde em 3 s; senão 503 |
| GET | `/docs`, `/openapi.json` | só existem em `AMBIENTE=dev` | Swagger e esquema |
| POST | `/api/auth/entrar` | público (JSON) | `RespostaAuth` + cookie; 401 credenciais, 403 inativo, 429 com `Retry-After`, 503 |
| POST | `/api/auth/renovar` | quem tem o cookie `ovx_refresh` | `RespostaAuth` + cookie novo; 401 (sessão ou inatividade, apaga o cookie), 403, 503 |
| POST | `/api/auth/sair` | qualquer um | 204; apaga o cookie e encerra a sessão no GoTrue, pelo access token ou, sem ele válido, pelo refresh token do cookie |
| POST | `/api/auth/esqueci-senha` | público | 204 sempre (429 no limite) |
| POST | `/api/auth/definir-senha` | quem tem o link (`tokenHash`, `tipo` convite/recuperacao) | `RespostaAuth` + cookie; 400 política, 410 link, 429, 403 |
| GET | `/api/sessao?cliente=` | autenticado e ativo | `SessaoPayload`; 403 para slug fora do alcance |
| GET | `/api/negocios?cliente=&mes=` | autenticado e ativo | `NegociosValores`; 422 para mês sem dados |
| GET | `/api/dados/{tabela}?empresa=&cliente=&apos=&limite=` | etapas 1–6 de tabela | `DadosPayload`; 403, 404 |
| GET | `/api/admin/gestao` | admin; consultor (reduzida) | `GestaoPayload` |
| POST | `/api/admin/clientes` | admin | 201 `EmpresaCriada` (`slug`, `nome`, `mensagem`); 422 |
| GET | `/api/admin/clientes/{slug}` | admin (404 se não existe); consultor da carteira (senão 403) | `ClientePayload` |
| PUT | `/api/admin/clientes/{slug}` | admin | 204 (nome) |
| PUT | `/api/admin/clientes/{slug}/unidades/{id}` | admin | 204; 404 unidade, 422 |
| PUT | `/api/admin/clientes/{slug}/paineis/{codigo}` | admin | 204 (`{ligado}`); 422 sem dado ou fora do setor |
| PUT | `/api/admin/clientes/{slug}/perfis/{perfil}/paineis/{codigo}` | admin | 204 (`{ve}`) |
| PUT | `/api/admin/clientes/{slug}/perfis/{perfil}/paineis/{codigo}/nomes` | admin | 204 (`{veNomes}`) |
| PUT | `/api/admin/clientes/{slug}/pessoas/{id}/paineis/{codigo}` | admin | 204 (`{ve}`, só Cliente usuário) |
| PUT | `/api/admin/clientes/{slug}/pessoas/{id}/paineis/{codigo}/nomes` | admin | 204 (`{veNomes}`) |
| PUT | `/api/admin/clientes/{slug}/preferencias/{id}` | admin | 204 (`{valor}`) |
| PUT | `/api/admin/clientes/{slug}/feriados/{data}` | admin | 204 (`{nome}`) |
| DELETE | `/api/admin/clientes/{slug}/feriados/{data}` | admin | 204; 404 |
| GET | `/api/admin/usuarios` | admin | `UsuariosPayload` (pessoas, filtros, nota do convite) |
| POST | `/api/admin/usuarios` | admin | 202 `ConvitePedido` (`id`, `mensagem`) e aciona o job |
| POST | `/api/admin/usuarios/{id}/convite` | admin | 202 `ConvitePedido` (reenvio) |
| PUT | `/api/admin/usuarios/{id}` | admin | 204 (nome, perfil, clientes, `sessaoMinutos`) |
| PUT | `/api/admin/usuarios/{id}/sessao` | admin | 204 (`{minutos}`) |
| PUT | `/api/admin/usuarios/{id}/acesso` | admin | 204 (`{ativo}`; desativar encerra as sessões) |
| DELETE | `/api/admin/usuarios/{id}` | admin | 204 (só desativado) e aciona o job para apagar o login |

Observações: `{codigo}` segue `^[A-Z]{2,5}-[0-9]{2}$` e `{slug}` segue `^[a-z0-9]+(-[a-z0-9]+)*$`. Todo 403 de `/api/admin` é o genérico, registrado como `admin:<recurso>` em `seg.log_acesso`; as gravações também vão para `seg.log_alteracao`. `/api/pdf` não tem rota.

### Configuração

Lida por `Settings` ([config.py](../api/app/core/config.py)); modelo em [.env.example](../api/.env.example).

| Variável | Para quê | Padrão |
|---|---|---|
| `DATABASE_URL` | conexão do role `api_site`; em produção, o pooler em modo transação (porta 6543) | obrigatória |
| `AMBIENTE` | `dev`, `homolog` ou `prod` | `prod` |
| `AUTH_PROVEDOR` | `supabase` (e-mail e senha) ou `entra` | `supabase` |
| `SUPABASE_URL` | projeto; JWKS e base do GoTrue | `""` (obrigatória com supabase) |
| `SUPABASE_ANON_KEY` | chave publishable no `apikey` do GoTrue | `""` (obrigatória com supabase) |
| `FRONT_URL` | base dos links de e-mail (`/definir-senha`) | `""` (obrigatória com supabase) |
| `COOKIE_SEGURO` | `Secure` no cookie; `false` só em dev | `true` |
| `AUTH_REFRESH_SEGUNDOS` | `Max-Age` do cookie do refresh | `604800` (7 dias) |
| `ADMIN_DOMINIOS` | domínios de e-mail que podem ter o perfil admin (lista por vírgula) | `bordgestao.com.br` |
| `AUTH_CONVITE_HORAS` | validade do convite, para a Gestão dizer "vencido"; igual à do Supabase Auth | `24` |
| `GITHUB_CONVITES_TOKEN` | token fine-grained ("Actions: read and write") para acionar o job na hora | `""` |
| `GITHUB_CONVITES_REPO` | `dono/repositorio` | `""` |
| `GITHUB_CONVITES_WORKFLOW` | arquivo do workflow | `convites.yml` |
| `GITHUB_CONVITES_REF` | branch onde o workflow existe | `main` |
| `PROXY_SEGREDO` | segredo do `X-Proxy-Segredo`; ≥ 32 caracteres; vazio desliga | `""` (obrigatório em prod) |
| `AUTH_FAKE` | aceita `fake:<id>`; só em dev | `false` |
| `VISAO_GERAL_DEMO` | seções e painéis fictícios; só em dev | `false` |
| `PAINEIS_A_DECIDIR` | cartões "A decidir"; só em dev | `false` |
| `VISAO_GERAL_CACHE_SEGUNDOS` | prazo do cache das telas e da pré-montagem; `0` desliga | `3600` |
| `DB_POOL_MIN` / `DB_POOL_MAX` | conexões do pool (abrir uma nova custa cerca de 0,4 s) | `8` / `20` |
| `DB_TESTE_PARADA_SEGUNDOS` | só testa a conexão parada há mais que isso; `0` testa sempre | `60` |
| `ENTRA_TENANT_ID`, `ENTRA_AUDIENCE` | só com `AUTH_PROVEDOR=entra` | `""` |

**Só nos CLIs, nunca na API publicada:** `ConfigCadastro` (`convidar_usuario`: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `FRONT_URL`, `DATABASE_URL_ADMIN`, `ADMIN_DOMINIOS`) e `ConfigConvites` (`enviar_convites`: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `FRONT_URL`, `DATABASE_URL_CARGA`).

**Fora do `Settings`:** `FORWARDED_ALLOW_IPS` é do uvicorn e define em quem o `--proxy-headers` confia. Sem ele, o limite por IP vê só o IP do proxy.

### Testes do núcleo

```bash
# em api/
uv run ruff format --check . && uv run ruff check . && uv run mypy app && uv run pytest -m "not db"   # o mesmo do CI
uv run pytest            # tudo; os `db` precisam do banco local com migrations e seed
```

- O [conftest.py](../api/tests/conftest.py) força `AMBIENTE=dev`, `AUTH_FAKE=1`, valores falsos do Supabase e `VISAO_GERAL_CACHE_SEGUNDOS=0`, e **desliga a leitura do `api/.env`** (`env_file=None`), para os testes nunca pegarem o banco de produção nem as chaves de quem roda.
- Tem os ids do seed "Padrão LANN": Ana (cliente principal, Alfa), Bruno (cliente usuário, Beta), Caio (consultor, Alfa e Beta), Dora (admin), mais um usuário desconhecido. Fixtures: `client` (`TestClient`) e `admin_conn` (conexão `postgres` para conferir efeitos, como o log). Helper: `auth(oid)` monta o cabeçalho fake.
- **Marcador `db`** (o único declarado): conecta como `api_site` em `127.0.0.1:54322` (dá para trocar com `DATABASE_URL`) e usa `DATABASE_URL_ADMIN`. Os testes sem banco usam uma sessão falsa que só responde a `seg.contexto_acesso`, ou `httpx.MockTransport` para o GoTrue e o GitHub.

| Arquivo | `db` | Cobre |
|---|---|---|
| [test_seguranca.py](../api/tests/test_seguranca.py) | não | validação de JWT (Supabase e Entra), token fake e as regras do `Settings` |
| [test_proxy.py](../api/tests/test_proxy.py) | não | `SegredoDoProxy`: cabeçalho certo, ausente, repetido; `/health` livre |
| [test_acesso_fatos.py](../api/tests/test_acesso_fatos.py) | não | as 6 etapas sobre `FatosAcesso` falsos |
| [test_auth_rotas.py](../api/tests/test_auth_rotas.py) | não | `/api/auth/*` com o GoTrue simulado: cookie, limites, política de senha, 401/403/410/429/503 |
| [test_auth_cadastro.py](../api/tests/test_auth_cadastro.py) | todo | conferência do cadastro e log depois do login |
| [test_auth_uso.py](../api/tests/test_auth_uso.py) | parte | registro do uso da sessão no commit e `seg.sessao_uso` |
| [test_cache.py](../api/tests/test_cache.py) | não | `memo`, `CacheComPrazo` e o parâmetro vigente |
| [test_desempenho.py](../api/tests/test_desempenho.py) | não | cache que espera quem monta, `em_uma_ida`, pré-montagem, idas de uma tela em cache |
| [test_sessao_rota.py](../api/tests/test_sessao_rota.py) | não | `GET /api/sessao` por perfil e cliente escolhido |
| [test_negocios.py](../api/tests/test_negocios.py) / [test_negocios_db.py](../api/tests/test_negocios_db.py) | não / todo | árvore, ordem natural, valores da bandeja; o mesmo contra o seed |
| [test_admin_rotas.py](../api/tests/test_admin_rotas.py) | não | todas as rotas `/api/admin/*`: 403/404/422, consultor reduzido, `confirmar_agora` |
| [test_admin_regras.py](../api/tests/test_admin_regras.py) | não | situação das pessoas, camadas, ligar painel, matriz, último admin |
| [test_admin_convites.py](../api/tests/test_admin_convites.py) | não | pedido e reenvio de convite e o acionamento do workflow |
| [test_admin_db.py](../api/tests/test_admin_db.py) | todo | admin, consultor e cliente escolhido de ponta a ponta com o RLS |
| [test_convidar_usuario.py](../api/tests/test_convidar_usuario.py) | parte | CLI de cadastro |
| [test_enviar_convites.py](../api/tests/test_enviar_convites.py) | parte | job de convites: envio simulado, fila pelo role `carga` |
| [test_dados.py](../api/tests/test_dados.py) | todo | `GET /api/dados/{tabela}`: paginação, isolamento, tabela não registrada |
| [test_farol.py](../api/tests/test_farol.py) | não | `status()` e os limites da `Faixa` |
| [test_api.py](../api/tests/test_api.py) | todo | `/health`, 401, isolamento entre clientes (403), usuário desconhecido, FIN-01 |

## API — telas e painéis

Esta seção cobre [api/app/telas/](../api/app/telas/): a Visão geral (VG-01), os painéis por cartões (COM, FIN, EST, CMP, LOG, PES), a tela antiga FIN-01 e os utilitários que todas usam. A regra do projeto vale aqui em tudo: **o front só desenha**. Número, status, rótulo, média, projeção e texto saem prontos da API. O valor principal de cada cartão vai como número com `unidade`, e o front só o formata. Os números que aparecem no meio de uma frase já saem formatados em pt-BR.

### Mapa dos arquivos

| Arquivo | Papel |
|---|---|
| [calendario.py](../api/app/telas/calendario.py) | Dias úteis (seg–sex fora de feriados; com `com_venda`, o sábado ou feriado com venda também conta), feriados nacionais (biblioteca `holidays`) + `cfg.feriado` do cliente, `menos_meses`, `um_ano_antes`, `mais_dias_uteis` |
| [contrato.py](../api/app/telas/contrato.py) | Contrato antigo `ScreenPayload` (Hero/Apoio/Visual/Alerta), usado só pela FIN-01; também define `Status` (`saudavel`/`atencao`/`critico`) e `Valor` (Decimal no Python, float no JSON) |
| [fin_01.py](../api/app/telas/fin_01.py) | `GET /api/telas/fin-01`: tela de exemplo, sem regra de negócio (soma direta de `mart.lancamento`) |
| [moldura.py](../api/app/telas/moldura.py) | `ModeloCamel` (base camelCase de todos os contratos), `Cliente`, `UltimaCarga`, `meses_disponiveis` (até 24 meses), `rotulo_mes`, SQLs da moldura |
| [paralelo.py](../api/app/telas/paralelo.py) | `em_paralelo`: ramos de uma tela em threads, cada um com a sua conexão |
| [plano.py](../api/app/telas/plano.py) | Plano de contas da LANN (`cfg.plano_conta`): `Plano.na_dre`, `no_caixa`, `fator`, níveis 1/2/3; `normalizar` do Id_Descritivo; plano guardado no processo por assinatura md5 |
| [preleitura.py](../api/app/telas/preleitura.py) | O começo de toda tela numa ida ao banco só (`Inicio`), a versão do cadastro e a dependência `exigir_tela_com_inicio` |
| [preparo.py](../api/app/telas/preparo.py) | Pré-montagem, em segundo plano, das telas liberadas depois de `GET /api/sessao` |
| [saldo.py](../api/app/telas/saldo.py) | Saldo inicial de caixa (`cfg.saldo_inicial`) |
| [visao_geral/](../api/app/telas/visao_geral/) | VG-01: `router.py`, seções `vendas.py`, `custos.py`, `resultado.py`, `financeiro.py`, `estoque.py`, `compras.py`; `contrato.py`, `preferencias.py`, `cheios.py`, `contra_referencia.py`, `relativo.py`, `projecao.py`, `texto.py`, `demo.json` |
| [paineis/](../api/app/telas/paineis/) | Painéis por cartões: `router.py`, `base.py`, `contrato.py`, `formato.py`, `explicacoes.py`, `projecao.py` + `provisoes.py` (do FIN-04), um módulo por painel e `demo/` (fixtures do front) |

### Como uma tela é montada, de ponta a ponta

#### 1. Rota e checagem de acesso (com a pré-leitura na mesma ida)

Todas as rotas GET de tela (VG-01 e painéis) dependem de `exigir_tela_com_inicio(codigo, exige_dado_nominal=...)`, em [preleitura.py](../api/app/telas/preleitura.py). Ela lê `?unidades=` e `?cliente=<slug>` e chama `verificar_acesso_consolidado`, que roda as 6 etapas da checagem.

- Etapa 4: a tela está ligada no cliente e liberada ao perfil. Painel de setor fora dos setores das unidades liberadas também é negado aqui.
- Etapa 5: as unidades pedidas estão no vínculo. Num painel de setor, `_no_escopo` deixa só as unidades do setor. Pode não sobrar nenhuma.
- Etapa 6: dado nominal, quando a rota exige.

O resultado é um `ContextoConsolidado` com `cliente_id`, `unidades` (None = todas as liberadas; nesse caso as linhas sem unidade também entram), `empresas`, `papel`, `ve_dado_nominal` e `escopo` (os setores do painel, ou None).

**Desempenho:** o parâmetro `junto=consultas_adiantadas(...)` manda as consultas da pré-leitura **na mesma ida ao banco da checagem**: última carga, cliente, fontes (`cfg.fonte_carga` + colunas do mart via `pg_attribute`), feriados, parâmetros, assinatura do plano, assinatura do de-para da DRE (`cfg.conta_dre`), saldo inicial e, se veio `?mes=`, os meses com dados. Essas consultas usam `(select seg.cliente_atual())`, que `seg.contexto_acesso` define antes delas na mesma transação. As linhas ficam em `Sessao.adiantadas`.

#### 2. Pré-leitura e chave do cache

`responder(...)` (um em [visao_geral/router.py](../api/app/telas/visao_geral/router.py), outro em [paineis/router.py](../api/app/telas/paineis/router.py)) abre `por_requisicao()` (o cache `memo` da requisição) e chama `preler`. `preler` monta o `Inicio` com as linhas adiantadas, sem nova ida ao banco, e semeia o `memo` com fontes, feriados, parâmetros, saldos e plano.

`Inicio.versao` é um hash blake2b do cadastro lido (cliente, fontes, feriados, parâmetros, assinatura do plano, de-para da DRE e saldo inicial). Ele entra na chave do cache, então cadastro mudado vale na hora.

A resposta pronta fica em `CacheComPrazo` por `VISAO_GERAL_CACHE_SEGUNDOS` (padrão 3600 s; 0 desliga). `obter_ou_montar` faz **single-flight**: duas requisições da mesma chave, por exemplo a pré-montagem e o clique, montam uma vez só. A segunda espera a primeira e, se der erro, recebe o mesmo erro.

#### 3. Leitura no `mart`

As tabelas de dados não são fixas. Cada cliente tem as suas em `cfg.fonte_carga`, e a leitura vai pelo prefixo: `f_vendas_*`, `f_metas_*`, `d_vendedor_*`, `d_bitem_*`, `f_receitas_*`, `f_despesas_*`, `f_lancamentos_*`, `f_lancamentos_agrupados_*`, `f_orcamento_*`, `f_devolucao_*`, `f_fluxo_*`, `f_folha_*`, `f_estoque_*`, `f_compras_*`, `d_cliente_*`, `d_fornecedor_*`.

- `tabelas_do_cliente(conn, cliente_id, prefixo, padrao)` ([visao_geral/vendas.py](../api/app/telas/visao_geral/vendas.py)) devolve `TabelaDoCliente` com o mapa **papel → coluna**. O padrão são as colunas da PJ Cortes ou do DW padrão, e `cfg.fonte_carga.colunas_modelo` pode trocá-las. Papel cuja coluna não existe no mart fica de fora, e o cartão ou filtro que depende dele não sai.
- `base.selecao(tabelas, campos, filtro)` monta um `select ... union all` sobre todas as tabelas do prefixo. Papel sem coluna vira `null::tipo`, data em texto vira `date` e código vira texto aparado.
- `filtro_empresa(ctx)` filtra pela coluna `_empresa_id`. Com todas as unidades, as linhas sem unidade também entram.
- O RLS garante que só o cliente escolhido aparece; o `_cliente_id = %(cliente)s` explícito é redundância.
- Histórico mensal agregado: `mart.resumo_mensal`, gravado pela carga (medidas `faturado`, `custo`, `faturado_vendedor`, `faturado_ramo`…).

#### 4. Cálculo e contrato

Cada painel devolve um `Conteudo` ([base.py](../api/app/telas/paineis/base.py)) com `filtros`, `destaques`, `kpis`, `apoios`, `cartoes`, `aviso` e `frescor`. O router o embrulha no `PainelPayload` ([paineis/contrato.py](../api/app/telas/paineis/contrato.py), espelho de `src/contracts/painel.ts` do front), que leva `tela`, `versaoContrato: "1.0"`, `cliente`, `dadosAte` (a `data_snapshot` da última carga ok), `atualizadoEm` (o `fim` dessa carga), `frescor` e `escopo` (`{setores, rotulo}` nos painéis de setor).

- Todos os modelos herdam `ModeloCamel`: snake_case no Python, camelCase no JSON, `extra="forbid"` e `frozen`.
- As rotas usam `response_model_exclude_defaults=True`. Campo opcional sem valor some do JSON, como o `campo?:` do TypeScript. Campo obrigatório que aceita None sai `null`. Booleano que precisa sair como `false` tem padrão None.
- `Cartao` é uma união discriminada por `tipo`, com 30 tipos (`tabela`, `graficos`, `lista`, `dre`, `arvore-mensal`, `janelas`, `dois-lados`, `provisoes`, `origem-projecao`, `bcg`, `rfv`, `pareto`, `etapas`, `ocupacao` etc.). Todos herdam `CartaoBase`: `id`, `largura` (4, 5, 6, 7, 8 ou 12, numa grade de 12), `titulo`, `subtitulo`, `status`, `legenda`, `chamada`, `nota` e `explicacao`.
- `Valor` tem `valor` e `unidade` (`brl`, `pct`, `pp`, `dias`, `vezes`, `qtd`), mais `casas`, `compacto`, `casasMil` e `sufixo`.

Depois de `MONTADORES[tela](...)`, o router aplica `com_explicacao` (o texto do botão "i") e `com_nomes` (a chave "Mostrar nomes"). Mudou um contrato? Regenere `api/openapi.json` e avise o front.

#### 5. Caminhos especiais em `paineis/router.py::montar`

1. **Painel de setor sem nenhuma unidade pedida do setor:** 200 só com `aviso` (por exemplo "Estoque é um painel da Distribuidora. Volta quando ela estiver marcada em Negócios."), sem cartões nem KPIs.
2. **`VISAO_GERAL_DEMO=1`** (só dev): `conteudo_demo` devolve a fixture `demo/<tela>.json`. Os filtros pedidos são conferidos contra os da fixture (422 fora dela). Existindo `demo/<tela>-<filtro>-<valor>.json`, os cartões da variante trocam os do painel (hoje só `logistica-devolucao-motoristas.json`). Sem `PAINEIS_A_DECIDIR`, os cartões `A_DECIDIR` são tirados.
3. **Antes da primeira carga** (`carga is None`): `Conteudo()` vazio. Qualquer filtro próprio da tela dá 422. `comparar` (em `GLOBAIS`) vale sempre.
4. **Caso normal:** chama o montador do painel.

#### Padrão comum dos painéis por cartões (`paineis/base.py`)

- **Fontes comerciais:** `fontes(conn, ctx)` lê `vendas`, `metas`, `vendedores`, `produtos` e `receber` com os mapas `COLUNAS_*_PAINEL`. `coluna`/`tem_papel` dizem se um papel existe.
- **Começo comum numa ida:** `ler_inicio(conn, ctx, f, mes, com_vendedores, com_resumo, junto)` traz numa ida só o panorama (mês da tela, última venda, linhas de produto, dias com venda), o cadastro de vendedores, as metas por mês e vendedor e, com `com_resumo`, o faturado por vendedor. `palpite_do_mes(escolhido, carga)` permite mandar a consulta principal do painel na mesma ida (`junto=`); se o panorama disser outro mês, ela é relida.
- **Mês:** `mes_painel(...)` dá um `MesPainel` com dias úteis do mês e passados, `fechado`, `aberto` e `projetar(valor)` (valor ÷ dias úteis passados × dias úteis do mês; num mês fechado, o próprio valor).
- **Filtros:** `opcoes(id, rotulo, valores, todas=)` cria o filtro com a opção padrão `todos`/`todas` e junta valores do DW que só mudam em acento, caixa ou espaço. `escolher(opcoes, valor)` devolve os valores do DW, ou None para "sem filtro", e dá **422 "Filtro inválido."** para opção desconhecida.
- **Cache dos dados lidos:** `lidos(nome, ler, *detalhe)` guarda a leitura sem os filtros que não mudam consulta nenhuma (visão do Fluxo de caixa, horizonte do Compras, seção e classe do Estoque, visão e cenário do Resultado): trocar um desses filtros só remonta a tela, sem ir ao banco. Leituras com o mesmo nome são **compartilhadas entre telas** (o Compras reaproveita `lidos("fluxo")` e `lidos("estoque")`). O valor é compartilhado entre requisições, então quem monta não pode alterá-lo. Até 64 entradas.
- **Listas compridas:** tabela, lista ou gráfico com um item por cliente, produto, vendedor, rota, veículo, cargo, setor ou motivo vem com todos os itens, do maior (ou mais urgente) para o menor, e o campo que diz quantos o front mostra antes do "Ver mais" (`LIMITE_LISTA = 10` em cada painel): `limite` em `tabela`, `lista`, `contra-meta`, `faixas`, `barras-horizontais` e `ocupacao`; `mostrarPrimeiros` em `etapas` (o `limite` dele é a linha do prazo); `primeiras` (e `botoes`) em `rp-cobrar` e `rp-limite`. Sem o campo, o front mostra tudo. As faixas fixas ("Tempo sem comprar", "Tempo de casa") ficam sem.
- **Layout:** `em_fileiras(cartoes)`. Dois cartões seguidos que somam 12 dividem a fileira; o que ficou sem par ocupa a linha inteira.
- **Outros:** `mediana`, `meses_antes`, `slug` e `rotulo` ("CARNES BOVINAS" → "Carnes bovinas").

Os painéis mais novos (Carteira, Estoque, Compras, Compra × preço) separam `ler_dados` (I/O) de `montar_conteudo` (função pura, testável sem banco). Os demais misturam as duas coisas dentro de `montar`.

#### Como criar um painel novo

1. **Contrato:** acrescente o id da tela (kebab-case) em `TelaPainel` ([paineis/contrato.py](../api/app/telas/paineis/contrato.py)). Cartão de tipo novo vira uma classe `CartaoBase` com `tipo: Literal[...]` e entra na união `Cartao`; o front precisa do mesmo tipo em `painel.ts`.
2. **Módulo** `paineis/<tela>.py`, com docstring no topo listando as regras (e "REGRAS PROVISÓRIAS" quando for o caso) e a função com a assinatura do `Montador`: `montar(ctx, escolhido: date | None, carga: UltimaCarga, pedidos: Mapping[str, str | None], a_decidir: bool) -> Conteudo`. Leia as fontes com `tabelas_do_cliente`/`selecao`, junte as consultas com `em_uma_ida` ou `ler_inicio(junto=...)`, ponha a leitura que não depende de filtro em `lidos(...)`, confira cada filtro com `escolher` (sem fonte, qualquer valor tem de dar 422), não emita cartão sem dado e termine com `em_fileiras`.
3. **Router** ([paineis/router.py](../api/app/telas/paineis/router.py)): registre o código em `CODIGOS` e o montador em `MONTADORES`; use `NOMINAL` se a tela mostra nomes de pessoas, `NOME_DO_PAINEL` se for de setor e `A_DECIDIR` para cartões em revisão; escreva a rota `@router.get("/<tela>", response_model_exclude_defaults=True, responses=RESPOSTAS)` com `Depends(exigir_tela_com_inicio(...))`, `mes: Mes = None` (se a tela tem mês) e um parâmetro `_filtro(...)` por filtro, terminando em `responder(ctx, settings, "<tela>", mes, {...})`.
4. **Setor:** se o painel só vale num setor, adicione o código em `SETORES_DA_TELA` ([setores.py](../api/app/seguranca/setores.py)).
5. **Gestão:** registre o painel em `PAINEIS` de [admin/catalogo.py](../api/app/admin/catalogo.py), com camada, nível, `exige` (prefixos de tabela que dizem se há dado) e o padrão da matriz. O código precisa casar com `^[A-Z]{2,5}-[0-9]{2}$`. Não há tabela de telas no banco: ligar o painel é uma linha em `cfg.cliente_tela` gravada pela Gestão.
6. **Textos do "i":** em `EXPLICACOES` ([explicacoes.py](../api/app/telas/paineis/explicacoes.py)). Só entra texto que bate com a regra do back; um teste confere contra as fixtures do front.
7. **Demo:** copie a fixture do front para `paineis/demo/<tela>.json` (validada por `PainelPayload.model_validate`).
8. **Pré-montagem:** nada a fazer; `preparo.TELAS` é derivado de `CODIGOS` e `NOMINAL`.
9. **Testes** (regras sem banco e rota com `TestClient`, ver `test_paineis_rotas.py`), `openapi.json` regenerado, `api/README.md` e `TODO.md` atualizados.

### Visão Geral (VG-01)

Rota `GET /api/telas/visao-geral` em [visao_geral/router.py](../api/app/telas/visao_geral/router.py). O contrato é o `VisaoGeralPayload` ([visao_geral/contrato.py](../api/app/telas/visao_geral/contrato.py), espelho de `visaoGeral.ts`), com `tela`, `cliente`, `dadosAte`, `atualizadoEm`, `periodos` (Mês e Acumulado), `nota` e `secoes`. Cada `Secao` tem `id`, `titulo`, `modulo`, `resumo`, `kpis`, `seletor`, `cartoes`, `indicadores` (velocímetros com faixas e `periodos.mes`/`periodos.ano`) e `escopo`. Os dois períodos vêm na mesma resposta, e o front alterna sem nova requisição.

#### Seções

| Seção | Módulo | Fonte | Mês sem `?mes` |
|---|---|---|---|
| Vendas | [vendas.py](../api/app/telas/visao_geral/vendas.py) | `f_vendas_*`, `f_metas_*`, `mart.resumo_mensal` | O da última venda |
| Custos | [custos.py](../api/app/telas/visao_geral/custos.py) | A base da Vendas + `resumo_mensal` com dimensão (ramo ou grupo) + a DRE dos 12 meses antes do mês (as leituras da seção Resultado, sem o orçado, na mesma ida), para o farol do CMV em % do EBITDA médio | O mesmo da Vendas |
| Resultado | [resultado.py](../api/app/telas/visao_geral/resultado.py) | `f_lancamentos_*` (ou `f_lancamentos_agrupados_*`), `f_orcamento_*`, `f_despesas_*` via `cfg.conta_dre`, `f_devolucao_*`, resumo de vendas | O último mês **fechado** com receita; orçado no cenário de `orcamento.cenario` (opcional) ou, sem ele, no primeiro do orçamento na ordem Base, Orçado, Meta e os outros (o painel Resultado lista todos no filtro `cenario`) |
| Financeiro | [financeiro.py](../api/app/telas/visao_geral/financeiro.py) | `f_receitas_*`, `f_despesas_*`, saldo do fluxo de caixa (`f_fluxo_*` + `cfg.saldo_inicial`) | A posição na data do snapshot |
| Estoque | [estoque.py](../api/app/telas/visao_geral/estoque.py) | a leitura do painel Estoque (`f_vendas_*`, `f_estoque_*`, `d_bitem_*`), só unidades da Distribuidora | Hoje (sem mês) |

O `Recorte` define `mes`, `posicao` e `fechado`. Com `?mes=`: Vendas e Custos usam o mês escolhido (fora da janela das tabelas de vendas, os números saem do resumo mensal); o Resultado usa o mês escolhido se ele estiver fechado, senão o último fechado; o Financeiro usa o último dia do mês ou, no mês do snapshot, a data dele.

**Padrão visual M3.8** (desde 09/12/2026, [visao_geral/padrao.py](../api/app/telas/visao_geral/padrao.py)): depois de montadas, as seções passam para o formato novo sem mudar as contas. Os kpis viram `KpiVg` (cartão pequeno: `curto`, `delta`, `explicacao`, `regra`, `tendencia`, `telaDestino`); os indicadores ganham `curto` por período e `regra`. A Vendas usa o cálculo do painel de Vendas (`paineis.vendas.calculo_do_mes`, mais uma ida ao banco no ramo de Vendas): o topo é o mesmo do painel e o cartão `vgx-andamento` (acumulado, dia a dia e 13 meses) substitui o velocímetro "Vendas contra a meta"; fora da janela das tabelas, ficam os kpis da seção, convertidos. Custos: `estiloIndicadores: "acelerador"`, 4 por linha, 4 abertos. Resultado: `graficoAlto`; velocímetros margem EBITDA, despesas variáveis (grupo 130, `despesas-variaveis`, farol `despesas_variaveis`; desde 15/12/2026, no lugar das fixas, que continuam no painel e no ponto de equilíbrio) e folha; sem margem de contribuição positiva, "Ponto de equilíbrio" e "Margem de segurança" vêm com "Não há" e o aviso, em vez de sumir. Financeiro: `vgx-janelas` (a cascata comum, `financeiro.cascata`) no lugar de `proximos-dias`, sem `cobertura`; a referência do a pagar é a mediana paga, e o saldo da cascata e do kpi "Saldo em conta hoje" é o do fluxo de caixa (`paineis.fluxo_caixa.saldo_ate`). A `nota` do topo saiu. Estoque ([visao_geral/estoque.py](../api/app/telas/visao_geral/estoque.py), quarto ramo em paralelo): só com unidade da Distribuidora somada, com a leitura do painel Estoque; kpis e `vgx-par` (real × ideal por seção e saúde). Compras ([visao_geral/compras.py](../api/app/telas/visao_geral/compras.py), quinto ramo, logo depois do Estoque): o resumo do painel Compras (`paineis.compras.ler_dados`, as mesmas regras, horizonte padrão e sem simulação), só com unidade da Distribuidora somada, com a fonte de compras e com a mediana mensal; a régua é a mediana enquanto não há orçamento de compras. Kpis (comprado no mês, sugestão, prazo de pagamento e, com o papel recebimento, em trânsito) e `vgx-par` (compras em 6 meses e os 4 produtos mais urgentes da sugestão).

Depois de montadas, as seções passam por `secoes_cheias` ([cheios.py](../api/app/telas/visao_geral/cheios.py)): KPIs e números grandes em reais saem sem abreviar (`compacto: false`). Os valores dentro de frases e os gráficos continuam abreviados.

#### Paralelismo

`_secoes` roda **três ramos independentes** por `em_paralelo` ([paralelo.py](../api/app/telas/paralelo.py)): (1) Vendas e Custos (as consultas de Custos vão na mesma ida do histórico de Vendas); (2) Resultado; (3) Financeiro. O primeiro ramo usa a conexão da requisição; cada um dos outros abre uma conexão própria com `conexao_paralela`, com o mesmo RLS, só leitura e rollback no fim.

- O executor tem 8 threads. O contexto (`contextvars`) é copiado para cada thread, então o `memo` da requisição é compartilhado.
- Sem pool (testes) ou com menos de 2 ramos, roda em sequência.
- O tempo da tela passa a ser o do ramo mais lento. `em_paralelo` espera todos os ramos mesmo quando um falha, e `result()` relança o erro.
- A Equipe comercial também usa `em_paralelo`, com dois ramos.

#### Cache

A chave é `(cliente_id, unidades, empresas, mes, carga, hoje, VISAO_GERAL_DEMO, versao)`, a duração é `VISAO_GERAL_CACHE_SEGUNDOS` (padrão 1 h) e o cache guarda até 256 respostas. Carga nova, cadastro mudado ou dia novo trocam a chave na hora; só uma correção feita à mão no `mart`, sem carga nova, espera o prazo. O cliente é o primeiro elemento da chave, para `apagar_respostas_do_cliente` limpar tudo dele. O acesso é conferido e registrado a cada requisição, mesmo com a resposta em cache.

#### Preferências

`PUT /api/telas/visao-geral/preferencias/{id}`, corpo `{"valor": "..."}` ([preferencias.py](../api/app/telas/visao_geral/preferencias.py)). Hoje existe só `linhas-custo` (seletor "Linhas de custo" da seção Custos): `auto` (as linhas que somam 80% do custo, no máximo 7) ou de `1` a `7`.

- Vale para o cliente inteiro e fica em `cfg.parametro_cliente` com chave `preferencia.<id>` e `vigente_de` = hoje. A troca vai para `seg.log_alteracao`, tudo numa ida.
- Respostas: 404 "Preferência não encontrada."; 403 "Você não pode mudar esta escolha." para papel fora de `{gestor, admin}` (**provisório**); 422 "Opção inválida."; 204 depois do `confirmar_agora` e da limpeza do cache do cliente.

#### Modo demo

Com `VISAO_GERAL_DEMO=1` (só dev), `secoes_demo()` devolve as seções de [demo.json](../api/app/telas/visao_geral/demo.json), uma cópia da fixture do front. Cliente, `dadosAte` e `atualizadoEm` continuam reais.

### Tabela dos painéis

Todos ficam em [paineis/](../api/app/telas/paineis/). Nos dados reais, um cartão sem fonte ou sem dado não sai. "Distribuidora" quer dizer que o painel está em `SETORES_DA_TELA`; "nominal", que a tela exige `ve_dado_nominal`.

| Código | Rota | Arquivo | Setor / nominal | Cartões (ids) | Filtros | Fontes no `mart` | Regras notáveis |
|---|---|---|---|---|---|---|---|
| COM-01 Vendas | `/vendas` | [vendas.py](../api/app/telas/paineis/vendas.py) | — | padrão M3.8 ([contrato_vendas.py](../api/app/telas/paineis/contrato_vendas.py)): `vd-andamento`, `vd-fatores`, `vd-ritmo`, `vd-outros-meses`, `vd-linhas`, `vd-canais`, `vd-doze-meses`, `vd-participacao`; topo em `ItemVgx` | `canal`, `linha` | `f_vendas_*`, `f_metas_*`, `d_vendedor_*`, `d_bitem_*` | Meta do dia com peso por dia da semana. Supermeta = meta × 1,10. Com filtro de linha não há meta (só o topo, contra a média de 12 meses) |
| COM-02 Equipe comercial | `/equipe-comercial` | [equipe.py](../api/app/telas/paineis/equipe.py) | nominal | padrão M3.8: `destaques-mes` (`eq-destaques`), `ranking`, `rampa`, `atingimento-6-meses`, `report-equipe` (`eq-indicadores`, com os grupos de colunas); topo em `ItemVgx` com tendência de 6 meses | `canal`, `supervisor` | `f_vendas_*`, `f_metas_*`, `d_vendedor_*`, `resumo_mensal`, `f_receitas_*` | Equipe = vendedores com meta no mês, menos os códigos que são canal (`equipe.fora_da_equipe`: `codigos` e/ou `canais`; saem de toda a tela e da meta da equipe, ficam no total da empresa). "Em queda" = 3 meses seguidos. `report-equipe` com a `legenda` do farol |
| COM-03 Clientes e pedidos | `/clientes` | [clientes.py](../api/app/telas/paineis/clientes.py) | — | padrão M3.8 ([contrato_clientes.py](../api/app/telas/paineis/contrato_clientes.py)): `cl-atend-ticket`, `cl-abc`, `cl-itens`, `cl-dia-semana` + `cl-faixas` (6 + 6), `cl-cesta`; topo em `ItemVgx` | nenhum | `f_vendas_*`, `d_bitem_*` | Topo contra a média de 12 meses (sem orçado), regra de 2%/10%. Faixas pelo ticket médio de 3 meses. Limites provisórios em [regras_m38.py](../api/app/telas/regras_m38.py) |
| COM-04 Carteira de clientes | `/carteira` | [carteira.py](../api/app/telas/paineis/carteira.py) | Distribuidora, nominal | `matriz-rfv`, `clientes-segmento`, `sem-comprar`, `entraram-sairam`, `inatividade`, `retencao`, `presenca-cidade`, `curva-abc-clientes`, `devolucoes-cliente` | `retencao` | `f_vendas_*`, `d_cliente_*`, `d_vendedor_*`, `f_devolucao_*` | RFV pela posição (1–5). Ativo = comprou em 90 dias. `clientes-segmento` com todos os clientes, 50 por página (`paginada`); as outras listas, até 200 linhas. `curva-abc-clientes` no padrão `cl-abc` (A até 70%, B até 90%), com o "mudou" contra a curva de 3 meses antes |
| FIN-02 Resultado | `/resultado` | [resultado.py](../api/app/telas/paineis/resultado.py) | — | padrão M3.8 (todos com `cabecalho: "vgx"`): `resultado-12-meses` (com a chave de cores), `dre-gerencial`, `dre-cascata`, `ponto-equilibrio`, `tabela-financeira` (+ `ponte-ebitda`, `maiores-desvios` com `PAINEIS_A_DECIDIR`, antes da tabela); topo em `ItemVgx`, 4 apoios neutros | `visao`, `cenario`, `comparar` | `f_lancamentos_*`/`f_lancamentos_agrupados_*`, `f_orcamento_*`, `f_despesas_*` + `cfg.conta_dre`, `f_devolucao_*`, `resumo_mensal`, `cfg.plano_conta` | DRE pelo plano em 3 níveis; só competência CO ou CO/CA. Projeção do mês aberto: grupos 100–130 no ritmo, os outros pelo maior entre o lançado e a média de 3 meses. Filtro `cenario` só com mais de um cenário, na ordem Base, Orçado, Meta (os outros depois, em ordem alfabética), rótulo com acento; o padrão é `orcamento.cenario` (acento e maiúsculas não contam) ou "Base". Sem margem de contribuição positiva, o `ponto-equilibrio` e os apoios vêm com o aviso em texto ("A margem de contribuição de … foi negativa: não há ponto de equilíbrio.") |
| FIN-03 Receber e pagar | `/receber-pagar` | [receber_pagar.py](../api/app/telas/paineis/receber_pagar.py) | nominal | padrão M3.8 ([contrato_receber_pagar.py](../api/app/telas/paineis/contrato_receber_pagar.py)): `rp-cascata`, `rp-lados`, `rp-prazos`, `rp-safra`, `rp-inad12`, `rp-idade`, `rp-ciclo` e, com unidade da Distribuidora somada, `rp-modulo`, `rp-cobrar`, `rp-limite`; topo em `ItemVgx` | `vendedor`, `atraso` (só com o módulo) | `f_receitas_*`, `f_despesas_*`, `d_cliente_*`, `d_fornecedor_*`, `d_vendedor_*`, estoque (ciclo) | Regras do Financeiro da VG (D+2). A pagar lançado contra a mediana paga. Limites provisórios em [regras_m38.py](../api/app/telas/regras_m38.py) |
| FIN-04 Fluxo de caixa | `/fluxo-caixa` | [fluxo_caixa.py](../api/app/telas/paineis/fluxo_caixa.py) + [projecao.py](../api/app/telas/paineis/projecao.py) + [provisoes.py](../api/app/telas/paineis/provisoes.py) | — | padrão M3.8 (todos com `cabecalho: "vgx"`). Projeção: `saldo-projetado`, `provisoes`, `origem-projecao`, `semana-a-semana`, `pago-lancado`, `para-onde-vai` (`fc-destinos`). Realizado: `saldo-cascata` (`fc-ponte`), `geracao-caixa`, `fluxo-realizado`; topo e apoios em `ItemVgx` | `visao`, `projecao` | `f_fluxo_*`, `cfg.saldo_inicial`, `cfg.plano_conta`, `f_receitas_*`, `f_despesas_*` | DFC pelo plano (FCO/FCF/FCI). **Projeção de 60 dias** (abaixo) |
| PES-01 Pessoas | `/pessoas` | [pessoas.py](../api/app/telas/paineis/pessoas.py) | nomes só na rota própria | padrão M3.8: `mudou-na-equipe` (`pes-mudancas`), `faturamento-por-colaborador`, `colaboradores-por-setor` (`pes-composicao`), `setor-mes-a-mes`, `cargos-salarios`, `folha-por-setor`, `admissoes-turnover`, `turnover-por-setor`, `tempo-de-casa`, `produtividade-por-setor`, os outros com `cabecalho: "vgx"`; topo em `ItemVgx` (`kpis` vazio) | nenhum | `f_folha_*`, `resumo_mensal` | A pessoa é o md5 do nome normalizado: o nome nem sai do banco |
| EST-01 Estoque | `/estoque` | [estoque.py](../api/app/telas/paineis/estoque.py) | Distribuidora | `matriz-bcg`, `acoes-bcg`, `real-ideal`, `saude-estoque`, `criticos`, `excesso-parados` | `secao`, `classe`, `lista` | `f_vendas_*`, `f_estoque_*`, `d_bitem_*` | Retrato do dia, **sem `mes`**. Regra do Power BI da PJ (15/12/2026): venda por dia = custo dos 60 dias ÷ dias de segunda a sábado; ideal = venda por dia × `estoque.dias_ideais` (padrão 10, o estoque mínimo do BI); saúde em crítico e excesso; BCG por família, volume por mês contra margem por unidade, cortes nas médias |
| CMP-01 Compras | `/compras` | [compras.py](../api/app/telas/paineis/compras.py) | Distribuidora | `sugestao`, `compras-mes`, `concentracao`, `volume-prazo`, `negociar-prazo` | `horizonte`, `simular` | `f_compras_*`, `d_fornecedor_*`, `f_receitas_*`, `f_vendas_*` | Sugestão = venda/dia de 3 meses × simulação × (entrega + horizonte) − estoque − trânsito. Mínimo = o ideal do Estoque. Aviso de caixa contra `financeiro.caixa_minimo` |
| CMP-02 Compra × preço | `/compra-preco` | [compra_preco.py](../api/app/telas/paineis/compra_preco.py) | Distribuidora | `preco-custo`, `itens`, `fornecedores`, `margem-alvo`, `devolucoes-produto` | `recorte` (seções e todo item vendido nos 13 meses) | `f_vendas_*`, `d_bitem_*`, `f_compras_*`, `d_fornecedor_*`, `f_devolucao_*` | 13 meses até a carga. Mesma cesta por Laspeyres. Toda quantidade conta como kg (pendente) |
| LOG-01 Logística | `/logistica` | [logistica.py](../api/app/telas/paineis/logistica.py) | Distribuidora, nominal | 4 destaques, 4 apoios e 9 cartões (sem os 2 de devolução, que esperam o dado); sem fonte de entregas, só o `aviso`; sem entrega nos 30 dias até a carga, a janela termina na última entrega. Demo: 11 cartões | `rota`, `veiculo`, `motorista`, `cidade`, `devolucao` | `f_entregas`, `d_rotas`, `d_veiculos`, `d_motorista`, `d_cliente`, `f_vendas` (custo por pedido), DRE (contas 130.03) e `f_folha` (setores de logística) | Provisórias (L-01 a L-05): prazo até D+1 útil, ocupação 80–100%, custo contra a média de 12 meses |

Estoque, Compras, Compra × preço e Logística **não declaram `mes`** na rota.

Carteira, Estoque, Compras e Compra × preço (e o demo da Logística) estão no padrão visual M3.8 desde 11/12/2026: topo em `ItemVgx` (`kpis` vazio) e cartões com `cabecalho: "vgx"` e a explicação de cada um (fora de [explicacoes.py](../api/app/telas/paineis/explicacoes.py)). Os limites de texto do manual (rótulo do topo, linha curta, títulos, legendas) são conferidos nos demos por [test_textos_enquadramento.py](../api/tests/test_textos_enquadramento.py).

#### Projeção de 60 dias e provisões (FIN-04)

Regras aprovadas em 09/11/2026 ([projecao.py](../api/app/telas/paineis/projecao.py)).

- **Partida:** o saldo da DFC no fim de D0, o último dia com caixa. O horizonte vai de D0+1 a D0+60. `mes` e `visao` não mudam a projeção.
- **Lançado:** a receber no vencimento + 2 dias úteis (o que está em compensação entra em D0+1; o vencido além do D+2 fica fora); a pagar no vencimento levado ao próximo dia útil (o vencido em D0+1).
- **Provisões** ([provisoes.py](../api/app/telas/paineis/provisoes.py)): grupos `recebimentos`, `fornecedores` (120), `folha` (140.01), `impostos` (110.03 e 200), `despesas-fixas` (140), `despesas-variaveis` (130), `investimentos` (FCI 420, começa desligado) e `emprestimos` (170 e 400). Cada grupo usa a média mensal dos N meses fechados (`ultimo-mes`, `3-meses`, `6-meses` (padrão), `12-meses`). Em cada janela J1 (D0+1 a D0+30) e J2 (D0+31 a D0+60), a provisão é `max(0, média − lançado)`. Com um valor personalizado V: J1 = V e J2 = `max(0, V + lançado J1 − lançado J2)`. A distribuição nos dias segue o perfil do dia do mês do grupo; com menos de 3 meses de histórico, divide por igual nos dias úteis.
- **Caixa mínimo:** o parâmetro `financeiro.caixa_minimo`.
- **Cor do saldo:** `statusPontos` na série do `saldo-projetado`, um status por ponto (zero ou menos crítico, abaixo do caixa mínimo atenção, senão saudável), a mesma regra do "Menor saldo" da semana. Sem saldo inicial, o campo não vem.
- **Escolhas salvas:** em `cfg.parametro_cliente`, com as chaves `preferencia.provisao.<escopo>.periodo` e `preferencia.provisao.<escopo>.grupo.<id>`. O `<escopo>` é `todas`, o id da unidade quando é uma só, ou `u<resumo dos ids>` para várias. Valem para todos os usuários do cliente e vão para `seg.log_alteracao`.

#### Nomes em "Cargos e salários" (PES-01)

O cartão traz `nomes: {"rotulo": "Mostrar nomes"}` só para quem tem `ve_dado_nominal` (por isso ele entra na chave do cache). Ligada a chave, o front chama a rota de nomes, que confere o acesso de novo com `exige_dado_nominal=True`, registra `PES-01:cargos-salarios:nomes` no log e responde com `Cache-Control: no-store`, sem nada em cache no back.

### Rotas HTTP de telas

Toda rota aceita `cliente=<slug>`, obrigatório para o admin e para quem tem mais de um vínculo. Erros comuns: 401 sem login; 403 `{"detail": "Acesso negado."}`; 422 com `mes` fora de `AAAA-MM` ou da lista de `/api/sessao` ("Mês sem dados."), filtro inválido ("Filtro inválido.") ou `unidades` inválido.

| Método | Caminho | Query (além de `cliente`) | Devolve |
|---|---|---|---|
| GET | `/api/telas/visao-geral` | `mes`, `unidades` | `VisaoGeralPayload` |
| PUT | `/api/telas/visao-geral/preferencias/{id}` | `unidades` | corpo `{"valor"}`; 204, 404, 403, 422 |
| GET | `/api/telas/vendas` | `mes`, `unidades`, `canal`, `linha` | `PainelPayload` |
| GET | `/api/telas/equipe-comercial` | `mes`, `unidades`, `canal`, `supervisor` | `PainelPayload` (nominal) |
| GET | `/api/telas/clientes` | `mes`, `unidades` | `PainelPayload` |
| GET | `/api/telas/carteira` | `mes`, `unidades`, `retencao` | `PainelPayload` (Distribuidora, nominal) |
| GET | `/api/telas/resultado` | `mes`, `unidades`, `visao`, `cenario`, `comparar` | `PainelPayload` |
| GET | `/api/telas/receber-pagar` | `mes`, `unidades`, `vendedor`, `atraso` | `PainelPayload` (nominal) |
| GET | `/api/telas/fluxo-caixa` | `mes`, `unidades`, `visao`, `projecao` | `PainelPayload` |
| GET | `/api/telas/pessoas` | `mes`, `unidades` | `PainelPayload` |
| GET | `/api/telas/estoque` | `unidades`, `secao`, `classe`, `lista` | `PainelPayload` (Distribuidora) |
| GET | `/api/telas/compras` | `unidades`, `horizonte`, `simular` | `PainelPayload` (Distribuidora) |
| GET | `/api/telas/compra-preco` | `unidades`, `recorte` | `PainelPayload` (Distribuidora) |
| GET | `/api/telas/logistica` | `unidades`, `rota`, `veiculo`, `motorista`, `cidade`, `devolucao` | `PainelPayload` (Distribuidora, nominal) |
| GET | `/api/telas/{tela}/cartoes/{cartao}/nomes` | `mes`, `unidades` | `TabelaNomes`; hoje só `pessoas/cargos-salarios` |
| GET | `/api/telas/{tela}/cartoes/{cartao}/linhas` | `mes`, `unidades`, `pagina`, `busca`, `ordem`, `direcao`, `filtro` (`id:valor`, repetível) | `PaginaLista` (`linhas`, `total`, `pagina`, `porPagina`); só listas com `paginada`, hoje `carteira/clientes-segmento`; mesma checagem da tela, `no-store` |
| PUT | `/api/telas/{tela}/cartoes/{cartao}/periodo` | `unidades` | corpo `{"periodo"}`; 204; hoje só `fluxo-caixa/provisoes` |
| PUT | `/api/telas/{tela}/cartoes/{cartao}/grupos/{grupo}` | `unidades` | corpo `{"ligado", "valor"}` (reais ≥ 0 ou `null`, que volta ao sugerido); 204 |
| GET | `/api/telas/fin-01` | `empresa` (UUID, obrigatório), `mes` | `ScreenPayload` (tela de exemplo; o front não a usa) |

Os PUTs de provisão confirmam a transação antes do 204 e apagam as respostas e os dados lidos de **todas** as telas do cliente.

### Pré-montagem depois de `/api/sessao`

[preparo.py](../api/app/telas/preparo.py): `agendar` põe numa fila de 2 threads a montagem das telas liberadas no cliente escolhido, sem filtro e no mês padrão, VG-01 primeiro. Usa a mesma checagem e a mesma chave de cache da rota, mas **não grava** `seg.log_acesso` (faz rollback). Roda no máximo uma vez por usuário e cliente a cada metade do prazo do cache, com teto de 450 s. Tela negada é pulada; erro vai para o log. Pelo docstring: sem cache, uma tela leva de 1 a 3 s; com a resposta pronta, ~0,25 s.

### Utilitários compartilhados

- **Formato** ([paineis/formato.py](../api/app/telas/paineis/formato.py)): construtores de `Valor` (`brl`, `pct`, `pp`, `qtd`, `dias`; `q` arredonda com ROUND_HALF_UP); textos (`plural`, `dia_mes`, `mes_ano`, `nome_mes`, `pct_texto`, `mais`, `moeda_mil`, `lista` "Ana, Bruno e Carla"); `contra_referencia` (farol "maior é melhor" contra meta ou média).
- **Texto** ([visao_geral/texto.py](../api/app/telas/visao_geral/texto.py)): `moeda` compacta como o front (R$ 6,54 mi, R$ 360 mil), `moeda_sinal`, `moeda_cheia`, `numero`.
- **Calendário e períodos:** feriados do cliente lidos uma vez por requisição; `meses_disponiveis` monta a lista de meses de `/api/sessao`; `mes_escolhido` valida `?mes=` contra ela.
- **Projeção de vendas:** [visao_geral/projecao.py](../api/app/telas/visao_geral/projecao.py) (`projetar`, `projetar_faturado`) e `base.MesPainel` nos painéis.
- **Farol:** `farol(conn, cliente_id, indicador, data)` lê `farol.<indicador>` com padrão no código (`vendas_meta`, `clientes_compraram`, `ticket_pedido`, `cmv_ebitda` (o CMV em % do EBITDA médio de 12 meses, desde 15/12/2026; convertido em p.p. de CMV por `escalado()` com o EBITDA em % do faturado: atenção acima da referência, crítico acima de 10% do EBITDA), `cmv` (o CMV em p.p., só sem EBITDA médio positivo), `produtos_cliente`, `margem_ebitda`, `despesas_fixas` (sem uso desde 15/12/2026), `despesas_variaveis`, `folha_receita`, `margem_seguranca`, `inadimplencia`, `prazo_recebimento`, `prazo_pagamento`, `turnover`, `pagar_lancado`). [relativo.py](../api/app/telas/visao_geral/relativo.py) usa o farol relativo; [contra_referencia.py](../api/app/telas/visao_geral/contra_referencia.py) faz os velocímetros contra a meta ou a média de 6 meses.
- **Explicações** ([explicacoes.py](../api/app/telas/paineis/explicacoes.py)): `EXPLICACOES[tela][cartao]`, aplicado só nos dados reais. O docstring lista os cartões que ficaram sem texto porque a regra do back difere do mockup.

### Decisões de desempenho

1. **Checagem + pré-leitura numa ida.** Com a resposta em cache, essa é a única ida da tela.
2. **`em_uma_ida`:** várias consultas num pipeline do psycopg, com o `begin` na frente e os `fetchall` só depois do pipeline.
3. **`ler_inicio(junto=...)` + `palpite_do_mes`:** a consulta principal do painel vai na ida do panorama.
4. **Ramos paralelos** com uma conexão cada (VG-01 e Equipe).
5. **Caches:** respostas (1 h, single-flight), dados lidos por tela e entre telas (`lidos`), `memo` por requisição, esquema (`existe`/`existe_coluna`).
6. **Plano de contas guardado no processo** por assinatura md5: só a assinatura viaja a cada requisição.
7. **`SQL_FONTES` com `pg_attribute`**, não `information_schema.columns` (~7× mais caro, medido em 04/12/2026).
8. **Pré-montagem** depois de `/api/sessao`.

### Regras provisórias

Quase todo módulo de seção e de painel abre o docstring com "REGRAS PROVISÓRIAS: confirmar com o negócio (ver TODO.md)". A projeção e as provisões do FIN-04 estão **aprovadas**; a Logística está "a fazer". Os pontos mais sensíveis (detalhes em "A decidir" no [TODO.md](../TODO.md)):

- **Estoque:** segue o Power BI da PJ desde 15/12/2026 (menos o em trânsito); ficam do Overnex o estoque a custo pelo cadastro, a venda por dia em reais, a BCG em 12 meses, a faixa parado, as cores do real contra ideal e as listas com os principais (curva A, até 40).
- **Compras:** entrega padrão de 2 dias (`compras.dias_entrega`), mediana no lugar do orçamento de compras.
- **Compra × preço:** quantidade conta como kg, Laspeyres, margem-alvo = média de 12 meses da seção.
- **Carteira:** "entrou" = 90 dias sem comprar (o mart só tem 13 meses), RFV pela posição.
- **Fluxo de caixa:** `FILTRO_COMPETENCIA` desligado desde 06/11/2026.
- **Resultado e VG:** falta a folha gerencial no realizado sem agrupados, e a data de competência das despesas a partir de 2026.
- **Preferências da VG:** só `gestor` e `admin` mudam.
- **FIN-01 e `/api/dados/*`:** candidatos a sair, porque o front não usa.

### Testes das telas

| Arquivo | Cobertura |
|---|---|
| `test_paineis_rotas.py` | Rotas sem banco: moldura, filtros e `mes`, 422/403, dado nominal, unidades, vazio antes da carga, demo e variantes, chave do cache, OpenAPI, explicações contra as fixtures, rota de nomes |
| `test_paineis.py` (`db`) | Painéis comerciais e financeiros contra o banco local |
| `test_paineis_regras.py`, `test_paineis_contrato.py` | Regras e contrato dos painéis comerciais |
| `test_paineis_resultado.py`, `test_paineis_receber_pagar.py`, `test_paineis_fluxo_caixa.py`, `test_paineis_projecao.py`, `test_paineis_provisoes.py` | FIN-02/03/04 sem banco |
| `test_paineis_pessoas.py` | PES-01 |
| `test_paineis_estoque*.py` (+ `estoque_demo.py`) | EST-01 |
| `test_paineis_compras*.py`, `test_paineis_compra_preco*.py`, `test_paineis_carteira*.py` | Regras sem banco + 1 teste `db` cada |
| `test_paineis_logistica.py` | Acesso, filtros e demo |
| `test_visao_geral*.py` | VG-01 (o principal é `db`) e `/api/sessao` |
| `test_resultado.py`, `test_custos.py`, `test_financeiro.py`, `test_vendas_indicador.py`, `test_projecao.py`, `test_plano.py`, `test_periodos.py` | Seções da VG e utilitários |

## Banco de dados (Supabase)

O banco é um Postgres 17 do Supabase. A pasta [supabase/](../supabase/) guarda a estrutura (migrations), a base fictícia de desenvolvimento (seed), os testes pgTAP e os scripts de cadastro de produção, rodados à mão. Esta seção descreve o **estado final** depois das 40 migrations: o que uma migration posterior tirou ou trocou aparece aqui já tirado ou trocado. O resumo oficial de cada migration fica no [supabase/README.md](../supabase/README.md).

| Arquivo ou pasta | O que é |
|---|---|
| [migrations/](../supabase/migrations/) | 40 migrations numeradas (`AAAAMMDD0000NN_nome.sql`), aplicadas em ordem |
| [seed.sql](../supabase/seed.sql) | base fictícia "Padrão LANN" (só local e testes) |
| [config.toml](../supabase/config.toml) | configuração do Supabase local (portas, seed, bucket, Auth local) |
| [templates/](../supabase/templates/) | HTML dos e-mails de convite e de recuperação de senha |
| [tests/database/](../supabase/tests/database/) | 28 arquivos pgTAP |
| [producao/](../supabase/producao/) | scripts por cliente para o SQL Editor de produção (não são migrations) |
| [banco_local.ps1](../supabase/banco_local.ps1) | recria o banco local sem Docker, num Postgres 17 do Windows |
| [MIGRACAO_SAO_PAULO.md](../supabase/MIGRACAO_SAO_PAULO.md) | roteiro da troca do projeto de us-east-1 para sa-east-1 |

### Visão geral do banco

#### Schemas

| Schema | Conteúdo |
|---|---|
| `cfg` | cadastros e configuração: clientes, unidades, setores, perfis, painéis ligados, fontes da carga, de-para de contas, plano de contas, parâmetros, feriados, saldo inicial |
| `seg` | pessoas, vínculos, acesso por pessoa, sessões, filas (convites e logins a apagar), logs |
| `mart` | dados para as telas: tabelas de dados (uma por Parquet), `resumo_mensal`, `lancamento` (formato antigo) e o controle da carga (`carga`, `carga_fonte`) |
| `stg` | reservado e vazio, porque a carga usa tabela temporária |

O schema `public` não tem nada, e os schemas acima não ficam expostos pelo PostgREST (`[api] schemas` lista só `public` e `graphql_public`). As migrations tiram de `anon`, `authenticated` e `service_role` todo acesso a `stg`, `cfg`, `seg` e `mart`. Nada no projeto usa views nem materialized views.

#### Roles e grants

Os dois roles nascem **sem LOGIN e sem senha**, com `nocreatedb nocreaterole noinherit nobypassrls`. A [migration 2](../supabase/migrations/20261013000002_roles_e_grants.sql) confere que nenhum dos dois tem SUPERUSER, BYPASSRLS ou REPLICATION. Em produção, a senha se define uma vez, à mão; no local, o seed define `api_site_local` e `carga_local`. As funções SECURITY DEFINER pertencem ao `postgres`, que no Supabase tem BYPASSRLS (a [migration 3](../supabase/migrations/20261013000003_rls.sql) falha se ele não tiver).

**`api_site` (a API), no estado final:**

| Objeto | Privilégio |
|---|---|
| `cfg.*` das migrations 1 e 2 (`painel`, `perfil_acesso`, `perfil_tela`, `parametro`, `regra_lancamento`, `fonte_carga`, `mapa_empresa`) | select, insert, update, delete. Fora o select, só tem efeito onde há política: insert e delete em `perfil_tela` (admin) |
| `cfg.cliente` | select, insert, `update (nome)`, sem delete |
| `cfg.empresa` | select e `update (nome, setor, segmento, grupo, uf, cidade, bairro, endereco)`, sem insert nem delete |
| `cfg.cliente_tela` | select, insert, `update (ligada)` |
| `cfg.feriado` | select, insert, `update (nome)`, delete |
| `cfg.parametro_cliente` | select, insert, `update (valor)`; a política só deixa gravar chaves `preferencia.*` |
| `cfg.perfil_tabela` | select, insert, update, delete (sem política de escrita, então o RLS nega) |
| `cfg.conta_dre`, `cfg.plano_conta`, `cfg.saldo_inicial`, `cfg.setor` | só select |
| `seg.usuario` | select e `update (nome, perfil, ativo, sessao_minutos, desativado_em)`; sem insert nem delete |
| `seg.usuario_cliente`, `seg.usuario_perfil`, `seg.usuario_empresa` | select, insert, update, delete (políticas só do admin para gravar) |
| `seg.usuario_tela` | select, insert, delete |
| `seg.convite_fila` | select e `insert (usuario_id, pedido_por)` |
| `seg.log_acesso`, `seg.log_alteracao` | só insert, sem leitura |
| `seg.sessao_uso`, `seg.login_a_apagar` | nada: só por funções |
| `mart.lancamento`, `mart.carga_fonte`, `mart.resumo_mensal` e as tabelas de dados | só select |
| `mart.carga` | nada |

**`carga` (os jobs):** usage em `cfg` e `mart`. Lê `cfg.fonte_carga`, `cfg.mapa_empresa` e `cfg.empresa`. Tem select, insert, update e delete em `mart.lancamento`, `mart.carga`, `mart.carga_fonte`, `mart.resumo_mensal` e em todas as tabelas de dados, mais usage nas sequences de `mart` e `TEMPORARY` no banco. Em `seg`, só usage do schema e execute em quatro funções: `seg.convites_na_fila`, `seg.concluir_convite`, `seg.logins_a_apagar` e `seg.login_apagado`.

> O `grant … on all tables in schema cfg` da migration 2 e o laço de `enable/force row level security` da migration 3 só alcançaram as tabelas que já existiam. **Toda tabela criada depois liga o próprio RLS e faz os próprios `revoke`/`grant`.**

#### Como o RLS funciona

O RLS está ligado e **forçado** em todas as tabelas de `cfg`, `seg` e `mart`. A API abre uma transação por requisição e, nela, chama `seg.contexto_acesso(id_autenticacao, codigo_tela, slug)`, que define duas variáveis locais da transação:

- `app.usuario_id`: o `seg.usuario.id` correspondente ao `sub` do token. Fica vazio se a pessoa não existe ou está inativa. `seg.usuario_atual()` o lê.
- `app.cliente_id`: o **cliente escolhido**, lido por `seg.cliente_atual()`. Vale o slug pedido, se a pessoa pode abri-lo; sem slug, o único vínculo de quem tem um só; nos outros casos fica vazio.

Sem `app.usuario_id`, nenhuma política devolve linha. As políticas se apoiam nestas funções (todas `STABLE`, `search_path = ''`, as de `seg` como SECURITY DEFINER para evitar recursão entre políticas):

- `seg.clientes_vinculados()`: os clientes **ativos** que a pessoa pode abrir (admin: todos). Usada pela leitura de `cfg.cliente` (o seletor de empresa) e pelas políticas do consultor.
- `seg.clientes_do_usuario()`: **só o cliente escolhido**. É ela que filtra todo dado de negócio, inclusive as linhas sem empresa. Por isso uma consulta nunca mistura clientes.
- `seg.empresas_do_usuario()`: as unidades liberadas no cliente escolhido (admin: todas do cliente).
- `seg.eh_admin()` e `seg.eh_consultor()`: usadas como `(select seg.eh_admin())`, para o Postgres avaliar uma vez por consulta e não uma vez por linha.
- `seg.empresas_da_carteira()`: as unidades dos vínculos do consultor em todos os clientes ativos dele (só sem cliente escolhido).

| Perfil | O que o banco libera |
|---|---|
| `admin` (Admin BORD) | Não tem vínculo. Escolhe qualquer cliente ativo. Lê o cadastro e o controle da carga de **todos** os clientes e grava o que a Gestão muda. O **dado de negócio** continua restrito ao cliente escolhido |
| `consultor` | Vínculos com vários clientes; precisa escolher um para ler dado. Sem escolha, lê `cfg.cliente_tela`, `cfg.fonte_carga`, `mart.carga_fonte` e `cfg.empresa` da carteira (Gestão só de leitura). Não grava nada |
| `cliente_principal`, `cliente_usuario` | Só os clientes dos vínculos e, neles, só as unidades de `seg.usuario_empresa` |

Em `seg`, a pessoa lê só os próprios registros. Os logs aceitam apenas insert com `usuario_id` nulo ou igual ao próprio. Nas tabelas de dados, a política padrão (criada por `mart.preparar_tabela_dados`) é `_cliente_id in clientes_do_usuario() and (_empresa_id is null or _empresa_id in empresas_do_usuario())`.

A **decisão** de acesso (as 6 etapas, o 403) é tomada na API. O banco devolve os fatos e garante que, mesmo com erro na API, ninguém lê fora do que ele libera.

### Dicionário de dados

#### `cfg`

| Tabela | Propósito | Colunas-chave e relações |
|---|---|---|
| `cliente` | o cliente (a "empresa" escolhida no front) | `id`, `nome`, `slug` (único, vai na URL e não muda pela API), `logo_url`, `cor_destaque`, `ativo`. O gatilho `cliente_perfis_fixos` cria os 3 perfis fixos |
| `empresa` | a **unidade**, que é o que as telas filtram | `id`, `cliente_id` → `cliente`, `nome` (único no cliente), `setor` → `cfg.setor`, `segmento`, `grupo`, `uf`, `cidade`, `bairro`, `endereco`. `unique (id, cliente_id)` é o alvo das FKs compostas. O gatilho `empresa_nos_vinculos` põe a unidade nova em todos os vínculos do cliente |
| `setor` | lista fechada de setores | `id` (`distribuidora`, `industria`, `varejo`, `servicos`), `rotulo`, `ordem` |
| `perfil_acesso` | perfis de acesso por cliente | `id`, `cliente_id`, `nome`, `perfil` (`consultor`, `cliente_principal`, `cliente_usuario`; null = perfil livre antigo). Um perfil fixo de cada tipo por cliente |
| `perfil_tela` | matriz perfil × painel | `perfil_id`, `codigo_tela`, `ve_dado_nominal`. As linhas do perfil fixo `cliente_usuario` existem mas **não valem** desde a migration 38 |
| `perfil_tabela` | tabelas de dados (`/api/dados`) que cada perfil lê | `perfil_id`, `tabela`, `ve_dado_nominal` |
| `cliente_tela` | painel ligado no cliente | `cliente_id`, `codigo_tela`, `ligada`. Sem a linha, ou com `ligada = false`, a tela não abre para ninguém, nem para o admin |
| `painel` | versão de painel por cliente | `(cliente_id, versao)`, `config_json`. Hoje nenhum código lê a tabela |
| `parametro` | parâmetro por unidade, com vigência | `(empresa_id, chave, vigente_de)`, `valor jsonb`. Só o seed usa |
| `parametro_cliente` | parâmetros do cliente inteiro, com vigência (a mais recente vale) | `(cliente_id, chave, vigente_de)`, `valor jsonb`. Chaves em uso: `farol.<indicador>`, `dre.inadimplencia`, `dre.contas_fora`, `custos.*`, `financeiro.caixa_minimo`, `estoque.dias_ideais`, `equipe.fora_da_equipe` (cadastradas pela LANN) e `preferencia.*` (gravadas pela API) |
| `regra_lancamento` | reclassificar ou excluir lançamentos na carga | a carga ainda não aplica as regras. A FK `alterado_por` → `seg.usuario` impede apagar o autor de uma regra |
| `fonte_carga` | arquivos do bucket que a carga lê | `cliente_id`, `tipo` (`lancamento` ou `tabela`), `caminho_bucket`, `ativo`, `tabela_destino`, `coluna_empresa` (null = dado do cliente inteiro), `arquivo_compartilhado` (o arquivo traz vários clientes: só entram as empresas mapeadas do cliente), `de_para_colunas` (coluna do mart → coluna do arquivo; null = vazia), `contem_dado_nominal`, janela (`coluna_data` + `meses_retidos`, `meses_fechados`), `colunas_modelo jsonb` (papel → coluna) |
| `mapa_empresa` | valor da coluna de empresa no DW → unidade | `(cliente_id, empresa_origem)`, `empresa_id` (FK composta) |
| `feriado` | feriados do cliente (os nacionais vêm da biblioteca `holidays` na API) | `(cliente_id, data)`, `nome` |
| `conta_dre` | de-para da conta do ERP para o plano gerencial | `(cliente_id, conta)`, `id_descritivo`, `descricao`, `fora_da_dre`, `grupo_pagamento` (`fornecedores`, `custos`, `divida`, `capex` ou null) |
| `plano_conta` | plano de contas gerencial padrão da LANN, **global** | `id_descritivo` (PK), `descritivo`, níveis 1 e 2, `fator` (±1), `caixa` (FCO, FCI, FCF), `competencia` (`CO`, `CA`, `CO/CA`) |
| `saldo_inicial` | saldo de caixa de onde parte o fluxo de caixa | `(cliente_id, data)`, `saldo`, `origem`. Vale a linha mais recente com data até o dia pedido |

#### `seg`

| Tabela | Propósito | Colunas-chave e relações |
|---|---|---|
| `usuario` | a pessoa | `id`, `id_autenticacao` (o `sub` do Supabase Auth, único, sem FK; null = convidada e ainda sem login), `email` (único em minúsculas), `nome`, `tipo` (não dá acesso a nada), `ativo`, `perfil`, `sessao_minutos` (null = padrão do perfil), `convidado_em`, `primeiro_acesso_em`, `desativado_em`. O gatilho `usuario_perfil_trocado` apaga as marcas de `usuario_tela` quando o perfil muda |
| `usuario_cliente` | vínculo pessoa × cliente | `(usuario_id, cliente_id)`, `papel` (`leitor`, `gestor`, `admin`). Apagar o vínculo leva em cascata perfis, unidades e marcas |
| `usuario_perfil` | perfil (fixo) da pessoa no cliente | `(usuario_id, perfil_id)`, `cliente_id` |
| `usuario_empresa` | unidades liberadas à pessoa no cliente | `(usuario_id, empresa_id)`, `cliente_id` |
| `usuario_tela` | acesso **por pessoa** do Cliente usuário (migration 38) | `(usuario_id, cliente_id, codigo_tela)`, `ve_dado_nominal`. Sair da empresa apaga as marcas; desativar não |
| `log_acesso` | toda decisão de acesso (também `auth:*`) | `em`, `usuario_id`, `id_autenticacao`, `cliente_id`, `empresa_id`, `codigo_tela`, `resultado`, `etapa_negada` (1 a 6), `motivo`. Sem FK |
| `log_alteracao` | o que a API gravou | `usuario_id`, `tabela`, `registro_id`, `operacao`, `antes`, `depois`. Sem FK |
| `sessao_uso` | último uso de cada sessão de login | `sessao_id`, `id_autenticacao`, `ultimo_uso` |
| `convite_fila` | pedidos de convite da Gestão | `id`, `usuario_id`, `pedido_por`, `pedido_em`, `estado` (`fila`, `enviado`, `falhou`), `motivo`, `processado_em`. Um pedido pendente por pessoa |
| `login_a_apagar` | logins do Supabase Auth que o job ainda precisa apagar | `id_autenticacao`, `pedido_em` |

#### `mart`

- **Controle da carga:** `mart.carga` guarda uma execução (`inicio`, `fim`, `status` `rodando`/`ok`/`erro`, `mensagem`). `mart.carga_fonte` guarda uma linha por fonte em cada execução (`data_snapshot`, `status`, linhas lidas e gravadas, `mensagem` e, desde a migration 45, `pendencia`: o que numa fonte `ok` pede ação, em contagens, mostrado na aba Prontidão dos dados da Gestão); o índice parcial `carga_fonte_ultima_ok` serve à "última carga" da API.
- **`mart.resumo_mensal`:** totais por mês das tabelas de movimento, calculados pela carga sobre o **arquivo inteiro**, antes da janela de datas. Colunas: `cliente_id`, `empresa_id` (null = cliente inteiro), `tabela`, `medida`, `dimensao` (`''` = sem abertura), `mes`, `valor`, `data_snapshot`.
- **`mart.lancamento`:** formato antigo do tipo de fonte `lancamento`. Hoje só a FIN-01 e o seed o usam.
- **Tabelas de dados** (tipo `tabela`): uma por Parquet, com as colunas do arquivo, mais `_linha` (PK com `_cliente_id`), `_cliente_id` e `_empresa_id`. Toda tabela nova passa por `mart.preparar_tabela_dados()`. São 46 no estado final:
  - **Nilo Maia (21, migration 5):** `f_*_nilo_maia`. As migrations ainda as criam; em produção, `producao/nilo_maia_remover_tabelas.sql` as tirou.
  - **DW compartilhado (15, sem sufixo desde a migration 43):** dimensões `d_bitem`, `d_cliente`, `d_fornecedor`, `d_vendedor`; fatos `f_compras`, `f_despesas`, `f_devolucao`, `f_estoque`, `f_folha`, `f_metas_comercial`, `f_orcamento`, `f_receitas`, `f_vendas`, `f_lancamentos_agrupados` (DRE) e `f_fluxo` (fluxo de caixa realizado). O nome é o do arquivo do DW (`dbo_f_vendas` → `f_vendas`). A PJ Cortes e a Distribuidora Overnex (demo) gravam nelas, e os próximos clientes também; o RLS separa os clientes por `_cliente_id`. As telas acham as tabelas pela família do prefixo (`f_vendas_` pega `f_vendas` e `f_vendas_<cliente>`; [app/core/tabelas.py](../api/app/core/tabelas.py)).
  - **Logística (4, migration 44):** `f_entregas` (um pedido entregue por linha, com a carga), `d_rotas`, `d_veiculos` e `d_motorista`, no padrão do DW compartilhado, com os códigos em texto e `EMPRESA` também nas dimensões (o DW ainda não a tem). O gerador da demo grava as 4; a PJ tem `f_entregas`, `d_rotas` e `d_veiculos` pela planilha de 11/12/2026, até o DW ter dado. O painel LOG-01 lê as 4.
  - **Só da PJ Cortes (7, de arquivos só dela):** `d_banco_pj`, `d_custo_pj`, `f_pagas_pj`, `f_recebidas_pj`, `f_meta_compras_pj_cortes`, `f_orcamento_comercial_pj_cortes` e `f_orcamento_ticket_pj_cortes`.
  - Histórico: As tabelas do sistema antigo (`f_vendas_agile_pj_cortes`, `f_devolucao_pj_agile`, `f_lancamentos_pj_cortes`) saíram na migration 42: as vendas dele vêm em `dbo_f_vendas` desde 09/12/2026. As colunas novas do DW de 11/12/2026 (`Descritivo` no fluxo, `en_datarecebimento` e `en_situacaopedido` nas compras, `en_UND` e `en_peso` nos produtos) entraram na mesma migration; a demo as recebe vazias (null no `de_para_colunas`).

#### Funções

| Assinatura | Quem chama | O que faz |
|---|---|---|
| `seg.usuario_atual()` / `seg.cliente_atual()` → uuid | políticas, api_site | leem `app.usuario_id` e `app.cliente_id` |
| `seg.eh_admin()` / `seg.eh_consultor()` → boolean | políticas, api_site | a pessoa está ativa e tem o perfil |
| `seg.clientes_vinculados()`, `seg.clientes_do_usuario()`, `seg.empresas_do_usuario()`, `seg.empresas_da_carteira()` → setof uuid | políticas | descritas acima |
| `seg.resolver_usuario(p_id_autenticacao)` → `(id, ativo)` | api_site | traduz o `sub` do token no id interno |
| `seg.contexto_acesso(p_id_autenticacao, p_codigo_tela = null, p_cliente = null)` → `(usuario_id, ativo, vinculos, perfis_tela, empresas, perfil, cliente_id, setores)` | api_site (**invoker**, volatile) | numa ida, define `app.usuario_id` e `app.cliente_id` e devolve os fatos da checagem |
| `seg.telas_da_pessoa(p_usuario_id, p_cliente_id)` → `(codigo_tela, ve_dado_nominal)` | `contexto_acesso`, `/api/sessao` | **única regra** de quem vê qual tela, entre as ligadas no cliente. Admin: todas. Cliente usuário: as marcas de `seg.usuario_tela`. Os outros: os `perfil_tela` dos perfis do vínculo |
| `seg.sessao_padrao(text)` / `seg.papel_do_perfil(text)` | api_site | minutos de sessão do perfil (admin 1440, consultor 480, os demais 240) e papel do vínculo |
| `seg.limite_sessao(p_id_autenticacao)` → interval | api_site | `sessao_minutos` da pessoa ou o padrão do perfil |
| `seg.iniciar_sessao(p_sessao_id, p_id_autenticacao)` | login | registra a sessão, grava `primeiro_acesso_em`, apaga sessões paradas há mais de 24 h |
| `seg.usar_sessao(p_sessao_id, p_id_autenticacao)` | commit de cada pedido | atualiza `ultimo_uso` só dentro do limite e no máximo 1 vez por minuto |
| `seg.renovar_sessao(p_sessao_id, p_id_autenticacao)` → boolean | `POST /api/auth/renovar` | true se está dentro do limite; senão apaga a linha e devolve false |
| `seg.definir_vinculos(p_usuario_id, p_clientes uuid[])` | API e CLI | troca os clientes da pessoa: vínculo, perfil fixo e todas as unidades |
| `seg.encerrar_sessoes(p_usuario_id)` | Gestão (só admin) | apaga as sessões abertas da pessoa |
| `seg.resumo_acessos()` → `(usuario_id, entradas_30d, ultimo_acesso)` | Gestão (só admin) | logins dos últimos 30 dias sem dar leitura do log |
| `seg.pedir_convite(p_email, p_nome, p_perfil, p_sessao, p_clientes)` → uuid | Gestão (só admin) | cria a pessoa sem login, os vínculos e o pedido na fila |
| `seg.convites_na_fila()` / `seg.concluir_convite(p_convite_id, p_id_autenticacao, p_motivo)` | carga (job de convites) | fila de convites e o resultado do envio |
| `seg.apagar_usuario(p_usuario_id)` | Gestão (só admin) | só pessoa desativada e nunca a si mesmo; põe o login em `login_a_apagar` |
| `seg.logins_a_apagar()` / `seg.login_apagado(uuid)` | carga | fila de logins a apagar no Supabase Auth |
| `mart.preparar_tabela_dados(p_tabela)` | só migrations | RLS + force, índice `(_empresa_id, _linha)`, grants e as políticas padrão |
| gatilhos `cfg.criar_perfis_fixos()`, `cfg.empresa_nos_vinculos()`, `seg.perfil_trocado()` | inserts e updates | perfis fixos no cliente novo; unidade nova nos vínculos; apagar as marcas de quem troca de perfil |

A janela de datas e os resumos mensais não são funções SQL: são colunas de `cfg.fonte_carga` e a tabela `mart.resumo_mensal`, aplicadas e calculadas pelo [job de carga](#job-carga-parquet-do-storage--mart).

### Linha do tempo das migrations

| Nº | Nome | O que mudou |
|---|---|---|
| 1 | schemas_e_tabelas | schemas `stg`, `cfg`, `seg`, `mart` e as tabelas base, com FKs compostas "do mesmo cliente" |
| 2 | roles_e_grants | roles `api_site` e `carga` sem login nem BYPASSRLS; revoga tudo de `public` e dos roles do PostgREST |
| 3 | rls | RLS ligado e forçado em tudo, funções e políticas iniciais |
| 4 | carga_fonte_data_opcional | `carga_fonte.data_snapshot` aceita null (linha `ok` continua exigindo) |
| 5 | tabelas_de_dados | tipo `tabela` em `fonte_carga`, `cfg.perfil_tabela`, `mart.preparar_tabela_dados` e as 21 tabelas da Nilo Maia |
| 6 | janela_de_datas | `coluna_data` e `meses_retidos` em `fonte_carga` |
| 7 | janela_meses_fechados | `meses_fechados` |
| 8 | resumo_mensal | `mart.resumo_mensal` e `cfg.parametro_cliente` |
| 9 | feriado | `cfg.feriado` |
| 10 | resumo_dimensao | `dimensao` no resumo mensal |
| 11 | colunas_modelo | `fonte_carga.colunas_modelo` (papel → coluna do DW) |
| 12 | tabelas_pj_cortes | as 25 tabelas de dados da PJ Cortes |
| 13 | datas_pj_cortes | 24 colunas de data da PJ passam de texto a `date` (exigiu carga e API novas **antes**) |
| 14 | conta_dre | `cfg.conta_dre` |
| 15 | usuario_id_autenticacao | login pelo Supabase Auth: `object_id_entra` vira `id_autenticacao`, entra `seg.usuario.nome` |
| 16 | contexto_acesso | `seg.contexto_acesso` (checagem numa ida ao banco) |
| 17 | plano_conta | `cfg.plano_conta` global |
| 18 | lancamentos_agrupados_pj | `mart.f_lancamentos_agrupados_pj` (DRE da PJ, view do Azure) |
| 19 | preferencia_cliente | api_site grava `preferencia.*` em `parametro_cliente` |
| 20 | grupo_pagamento | `conta_dre.grupo_pagamento` |
| 21 | sessao_uso | `seg.sessao_uso` e as funções de sessão de 3 argumentos (removidas na 39) |
| 22 | saldo_inicial | `cfg.saldo_inicial` |
| 23 | fluxo_pj | `mart.f_fluxo_pj` |
| 24 | remover_645_bordero_pj | apaga `f_645_pj`, `f_bordero_pj`, as fontes e o histórico |
| 25 | perfis_fixos | 4 perfis em `seg.usuario.perfil`, sessão e convite, 3 perfis fixos por cliente, `cfg.cliente_tela` |
| 26 | cliente_escolhido | `app.cliente_id`, `cliente_atual`, `eh_admin`, `clientes_vinculados`; RLS só do cliente escolhido |
| 27 | gestao_admin | políticas `eh_admin()` da Gestão; `definir_vinculos`, `encerrar_sessoes`, `resumo_acessos` |
| 28 | sessao_por_pessoa | `limite_sessao` e as funções de sessão de 2 argumentos |
| 29 | convite_fila | `id_autenticacao` aceita null; `seg.convite_fila` e funções; `carga` ganha usage em `seg` |
| 30 | empresa_pela_gestao | admin cria `cfg.cliente`; gatilho `empresa_nos_vinculos` |
| 31 | empresa_nome_e_setor | admin edita o cliente; api_site perde o delete em `cfg.cliente` |
| 32 | apagar_usuario | `apagar_usuario`, `seg.login_a_apagar` e funções |
| 33 | gestao_consultor | `eh_consultor` e a leitura da carteira |
| 34 | setor_da_empresa | `cfg.setor` (4 setores), `setores` no retorno de `contexto_acesso` |
| 35 | unidades | `cfg.empresa` ganha setor, segmento, grupo e endereço; o setor sai do cliente |
| 36 | editar_unidade | admin edita a unidade (update por coluna) |
| 37 | tirar_ramo_da_empresa | sai `cfg.cliente.segmento` (exigiu a API nova **antes**) |
| 38 | acesso_por_pessoa | `seg.usuario_tela`, `seg.telas_da_pessoa`, gatilho de troca de perfil |
| 39 | remover_sessao_antiga | remove as funções de sessão de 3 argumentos |
| 40 | uso_da_sessao_por_minuto | `usar_sessao` grava no máximo uma vez por minuto |

### Seed: base fictícia "Padrão LANN"

O [seed.sql](../supabase/seed.sql) só vale para o desenvolvimento local e os testes; o `config.toml` também roda [producao/plano_contas_padrao.sql](../supabase/producao/plano_contas_padrao.sql) como seed. Os IDs são fixos (listados no topo do arquivo). O seed cria:

- **Senhas locais** dos roles: `api_site_local` e `carga_local`.
- **Clientes:** Padrão LANN Alfa (`padrao-lann-alfa`) e Padrão LANN Beta (`padrao-lann-beta`).
- **Unidades:** Alfa Indústria e Alfa Comércio (Distribuidora, CE/Fortaleza) e Beta Serviços (sem setor).
- **Perfis livres** "Financeiro" com VG-01, FIN-01, COM-01, COM-02 (nominal), COM-03, FIN-02 e FIN-03 (nominal). **Painéis ligados** nos dois clientes: VG-01, FIN-01, COM-01 a 03, FIN-02 a 04 e PES-01.
- **Pessoas:** Ana (Cliente principal da Alfa), Bruno (Cliente usuário da Beta), Dora (admin) e Caio (consultor dos dois clientes). Os `id_autenticacao` servem ao token `fake:<id>`.
- `mart.lancamento` com 12 meses × 4 descritivos × 3 unidades; uma `mart.carga` `ok`; uma fonte tipo `tabela` inativa para `mart.f_estoque_nilo_maia` com 4 linhas.

### Testes pgTAP

Cada arquivo abre uma transação (`begin … rollback`), assume o papel da API com `set local role api_site` (ou `carga`) e simula a requisição com `set local app.usuario_id` ou chamando `seg.contexto_acesso`.

| Arquivo | O que garante |
|---|---|
| `01_isolamento_api_site` | Ana (cliente A) não lê nada de B; não lê `mart.carga` nem os logs; escrita sem política é negada |
| `02_sem_usuario` | sem `app.usuario_id`, nenhuma linha |
| `03_role_carga` | `carga` não lê `seg`, lê só três tabelas de `cfg`, escreve no `mart` e cria tabela temporária |
| `04_integridade` | FKs compostas recusam unidade ou perfil de outro cliente |
| `05_tabelas_de_dados` | as 46 tabelas têm o preparo padrão; isolamento por cliente e por unidade |
| `06_resumo_mensal` | isolamento de `resumo_mensal` e `parametro_cliente` |
| `07_feriado` | cada cliente lê só os próprios feriados; quem não é admin não cadastra |
| `08_resumo_dimensao` | um total por medida, mês e dimensão |
| `09_conta_dre` | de-para isolado; conta sem Id_Descritivo precisa do motivo |
| `10_usuario_id_autenticacao` | `id_autenticacao` único, sem FK e anulável |
| `11_contexto_acesso` | `contexto_acesso` define as variáveis e devolve os fatos |
| `12_plano_conta` | plano global legível por todos; ninguém da API altera |
| `13_preferencia_cliente` | `api_site` grava só `preferencia.*` do próprio cliente |
| `14_grupo_pagamento` | só os 4 grupos (ou vazio) |
| `16_saldo_inicial` | saldo isolado; `api_site` não grava |
| `17_cliente_escolhido` | consultor e admin não leem nada sem escolher; painel desligado não abre nem para o admin |
| `18_gestao_admin` | só o admin grava o cadastro da Gestão; mais de 12 h de sessão só para o admin |
| `19_sessao_por_pessoa` | limite de sessão do cadastro; renovação dentro e fora do limite |
| `20_convite_fila` | só o admin pede convite; `carga` só alcança `seg` pelas funções do job |
| `21_empresa_pela_gestao` | só o admin cria e renomeia cliente; unidade nova entra nos vínculos |
| `22_apagar_usuario` | só o admin apaga, só pessoa desativada e nunca a si mesmo |
| `23_gestao_consultor` | o consultor lê a carteira sem escolher, e nada fora dela |
| `24_setor_da_empresa` | todos leem os 4 setores; a API não os muda |
| `25_unidades` | colunas válidas da unidade; leitura da carteira pelo consultor |
| `26_editar_unidade` | só o admin edita, só nas colunas da tela |
| `27_tirar_ramo_da_empresa` | `cfg.cliente.segmento` não existe |
| `28_acesso_por_pessoa` | o Cliente usuário vê as marcas dele; trocar de perfil ou sair da empresa apaga as marcas |
| `29_uso_da_sessao_por_minuto` | último uso gravado no máximo 1 vez por minuto |

O `15_sessao_uso` saiu com a migration 39; a numeração tem esse buraco.

**Como rodar:** com Docker, `supabase start && supabase db reset && supabase test db`. Sem Docker, [banco_local.ps1](../supabase/banco_local.ps1) recria o banco num Postgres 17 do Windows em `127.0.0.1:54322`, com as migrations e o `seed.sql`. Ele serve à API e ao `pytest`, mas **não roda pgTAP** e **não carrega** o plano de contas (rode `producao/plano_contas_padrao.sql` à parte, se precisar).

### Scripts de produção (`producao/`)

Scripts para o **SQL Editor** de produção, rodados por uma pessoa. Não são migrations e não entram no `db reset` (exceto o plano de contas, no seed local). O cabeçalho de cada um diz de que migration depende e em que ordem rodar.

| Script | O que faz e quando usar |
|---|---|
| `plano_contas_padrao.sql` | as 636 contas do plano padrão da LANN; rode de novo quando a planilha mudar |
| `admin_bord.sql` | cadastra um Admin BORD ligado ao usuário do Auth pelo e-mail |
| `usuario_dev_supabase_auth.sql` | troca o `id_autenticacao` provisório do usuário de desenvolvimento pelo real |
| `modelo_unidades.sql` | modelo para carregar as unidades de um cliente e o mapa do DW |
| `distribuidora_overnex_cadastro.sql` | empresa de demonstração: unidades, mapa, 18 fontes, parâmetros, de-para e saldo inicial (o cliente é criado antes pela Gestão) |
| `pj_cortes_cadastro.sql` | PJ Cortes: cliente, unidade, mapa, fontes, janelas |
| `pj_cortes_contas_dre.sql`, `pj_cortes_grupos_pagamento.sql`, `pj_cortes_dre.sql` | de-para das contas, grupos de pagamento e parâmetros da DRE |
| `pj_cortes_lancamentos_agrupados.sql`, `pj_cortes_fluxo_caixa.sql` | fontes da DRE e do fluxo (o segundo grava o saldo inicial) |
| `pj_cortes_unidades.sql` | setor, segmento e grupo da unidade da PJ |
| `pj_cortes_titulos_sem_janela.sql`, `pj_cortes_vendas_13_meses.sql` | correções pontuais de janela |
| `pj_cortes_logistica_planilha_1.sql`, `pj_cortes_logistica_planilha_2.sql`, `pj_cortes_logistica_datas_originais.sql` | entregas da PJ pela planilha: cadastra as fontes; depois da carga, confere e desliga; e tira o ano que as datas tinham a mais (uma vez; religar as fontes desfaz) |
| `pj_cortes_tela_*.sql`, `pj_cortes_telas_*.sql`, `pj_cortes_usuario_dev.sql` | da época do perfil "Desenvolvimento"; desde a migration 25, painel se liga pela Gestão |
| `nilo_maia_*.sql` | histórico da Nilo Maia; o `_remover_tabelas` tira as tabelas de produção |

### Outros arquivos do banco

- **[config.toml](../supabase/config.toml):** Postgres local na 54322, API na 54321, Studio na 54323; bucket privado `overnex-bucket` (50 MiB). O Auth local tem `enable_signup = true` e senha mínima de 6, diferente de produção (cadastro desligado, mínimo 8).
- **[templates/](../supabase/templates/):** `convite.html` e `recuperacao.html`, que apontam para `{{ .SiteURL }}/definir-senha?token_hash=…&type=invite|recovery`. São colados à mão no painel de produção.
- **[MIGRACAO_SAO_PAULO.md](../supabase/MIGRACAO_SAO_PAULO.md):** roteiro de 26/10/2026 da migração para sa-east-1, já feita (é histórico; os números são daquela data).

### Regras de trabalho no banco

- **Migration nova:** o próximo número da sequência (a próxima é a 41). Comente no topo o **porquê** e a **ordem em produção** (se a API nova depende dela, ela vai antes; se a API antiga quebraria com ela, a API vai antes). Liste no [supabase/README.md](../supabase/README.md) e atualize o [TODO.md](../TODO.md).
- **Nunca edite uma migration já aplicada.** Para mudar o retorno de uma função, `drop` + `create` e refaça os grants.
- **Tabela nova:** ligue e force o RLS, `revoke all … from public`, grants explícitos e políticas na mesma migration. Tabela de dados no `mart`: colunas `_linha`, `_cliente_id`, `_empresa_id` e `select mart.preparar_tabela_dados('<tabela>')`.
- **Escrita pela API:** grant por coluna mais uma política `(select seg.eh_admin())`. Grant sem política vira negação silenciosa: o update não acha a linha e a API responde 500.
- **Teste:** um pgTAP por migration. Sem banco à mão, confira o SQL com o parser do Postgres (`uv run --no-project --with pglast python …`) e avise que não rodou contra um banco.
- **Quem aplica em produção é uma pessoa,** com `supabase db push`. Não rode o CLI contra o projeto remoto sem combinar antes.

## Jobs, automações e deploy

Esta seção cobre o que roda fora da API: os três jobs de dados ([jobs/snapshot/](../jobs/snapshot/), [jobs/carga/](../jobs/carga/) e [jobs/demo/](../jobs/demo/)), os workflows do GitHub Actions ([.github/](../.github/)) e a publicação da API no Azure.

### Fluxo de dados diário, ponta a ponta

Um único workflow, [diario.yml](../.github/workflows/diario.yml) (nome `snapshot-dataflow` na aba Actions), dispara às **12:00 UTC = 09:00 em Fortaleza**, chamado pelo `pg_cron` do Supabase.

**Quem dispara.** Desde 14/11/2026 o agendador do GitHub (`schedule`) atrasa as rodadas em até 17 h e descarta algumas. Por isso o disparo vem de fora: o job `overnex-diario` do `pg_cron` no banco de produção ([agendar_diario.sql](../supabase/producao/agendar_diario.sql), rodado à mão) chama às 12:00 UTC, pelo `pg_net`, a API do GitHub (`workflow_dispatch` na `main`, com o input `origem=agendado`, que faz a carga tratar a rodada como agendada). O token do GitHub (fine-grained, só este repositório, *Actions: Read and write*) fica no Vault, como `github_actions_token`. A chamada é assíncrona: o cron dá `succeeded` quando o pedido entra na fila, e a resposta do GitHub (204 = aceito) fica em `net._http_response` por ~6 h. O `schedule` do GitHub continua no workflow como **reserva**, às 14:17 UTC (11:17 em Fortaleza). O primeiro job, `verificar` ([diario_ja_rodou.py](../.github/scripts/diario_ja_rodou.py), com `actions: read`), só age nessa rodada da reserva: se alguma rodada criada hoje (desde a meia-noite de Fortaleza; até 16/12/2026, nas últimas 20 h) teve o job `carga` em sucesso, os outros jobs ficam `skipped`, com um aviso "Rodada pulada" no resumo. Se o GitHub não responder, ele segue: carga em dobro é melhor que nenhuma. O disparo do `pg_cron` e o manual sempre seguem.

```mermaid
flowchart LR
    subgraph Azure["Azure SQL Database (DW dos clientes)"]
        T["tabelas e views<br/>(TABELAS)"]
    end
    subgraph GH["GitHub Actions: diario.yml, 09:00 Fortaleza (pg_cron)"]
        V["job verificar<br/>trava da reserva"]
        S["job snapshot<br/>timeout 60 min"]
        D["job demo<br/>timeout 15 min"]
        C["job carga<br/>timeout 30 min"]
    end
    subgraph SB["Supabase"]
        ST["Storage overnex-bucket<br/>dataflow/&lt;tabela&gt;/&lt;tabela&gt;.parquet<br/>demo/distribuidora-overnex/&lt;tabela&gt;.parquet"]
        M["Postgres: mart.*<br/>mart.carga / carga_fonte<br/>mart.resumo_mensal"]
    end
    T -->|SELECT * + _data_snapshot| S --> ST
    D -->|dados fictícios + _data_snapshot| ST
    V -. seguir .-> S
    V -. seguir .-> D
    S -. needs: success .-> C
    D -. needs: qualquer resultado .-> C
    ST -->|GET + validação| C -->|role carga, pooler modo sessão| M
    M --> API["API (FastAPI)"]
```

0. **`verificar`** decide se a rodada segue (só pula a rodada do `schedule` quando a carga já deu certo hoje, no dia de Fortaleza).
1. **`snapshot` e `demo` rodam em paralelo.** O snapshot copia cada tabela de `TABELAS` do Azure SQL para um Parquet no Storage. A demo gera as 14 tabelas fictícias da Distribuidora Overnex e as envia ao mesmo bucket.
2. **`carga`** espera os dois e só roda com `!cancelled() && needs.snapshot.result == 'success'`. Ela lê as fontes ativas de `cfg.fonte_carga`, baixa cada Parquet e troca os dados do cliente no `mart`.
3. A API lê o `mart`. O "dados atualizados em" vem da `data_snapshot` da última `mart.carga_fonte` `ok` do cliente, e o cache das telas usa a última carga na chave. Desde 16/12/2026 (auditoria, OV-03), a mesma consulta (`SQL_ULTIMA_CARGA` em [moldura.py](../api/app/telas/moldura.py)) traz as fontes ativas cuja última carga `ok` ficou para trás desse corte (`UltimaCarga.atrasadas`: carga parcial, fonte com erro ou carga ainda rodando); a tela que lê uma delas (famílias de tabela em [fontes_da_tela.py](../api/app/telas/fontes_da_tela.py)) manda `avisoDados` pronto ("Contas a pagar até 15/12/2026; o resto até 16/12/2026. A próxima carga completa atualiza."), e a que não lê avança sozinha. As atrasadas entram na chave do cache.

`concurrency` com `cancel-in-progress: false`: uma execução nova espera a atual terminar.

#### O que acontece quando um passo falha

| Falha | Efeito |
|---|---|
| Uma tabela do snapshot falha | O script segue com as outras e termina com erro. O job `snapshot` falha, **a `carga` inteira não roda** e nenhum cliente é atualizado no dia. Rode o workflow de novo à mão |
| Azure SQL serverless pausado | 5 tentativas de conexão, 30 s entre elas. Esgotadas, o snapshot falha |
| 5xx ou queda de rede no envio ao Storage | Duas novas tentativas (10 s e 30 s). 4xx falha na hora |
| A `demo` falha | A `carga` roda assim mesmo. Na rodada agendada, as fontes da demo terminam `erro` ("snapshot não foi renovado") e o mart da demo fica como estava |
| Uma fonte da carga falha | Só a transação dela é desfeita; as outras seguem. `mart.carga` termina `erro` e o processo sai com código 1 (job vermelho, e-mail do GitHub) |
| Banco sem disco ou só leitura | A carga inteira para (código 2) |
| Configuração inválida ou banco inacessível | A carga sai com código 2 e não grava nada |
| O `pg_cron` não dispara (token vencido ou errado, extensão desligada, banco fora) | Nenhuma rodada às 09:00. A reserva do GitHub roda quando o agendador dele quiser (11:17 ou horas depois) e, sem carga `ok` no dia, segue. Veja `cron.job_run_details` e `net._http_response` (consultas no fim do `agendar_diario.sql`) |
| Job morto por timeout | As linhas de controle em andamento ficam `rodando`; os dados não mudam |

**Rodada manual** (Actions → snapshot-dataflow → Run workflow): roda os três jobs com `EXIGIR_SNAPSHOT_NOVO=false`. O input opcional `data_esperada` vira `DATA_ESPERADA` na carga e `DATA_SNAPSHOT` na demo. O snapshot **não** recebe esse input e sempre grava a data de hoje; com uma `data_esperada` diferente de hoje, as fontes do snapshot falham na carga.

### Job `snapshot` (Azure SQL → Parquet no Storage)

**Responsabilidade.** Copiar todo dia, inteiras, as tabelas e views listadas em `TABELAS` para o Supabase Storage, em Parquet (zstd), mantendo os tipos do banco. Não guarda histórico: cada execução sobrescreve o arquivo (`x-upsert: true`).

**Entrada → saída.** `SELECT * FROM [schema].[tabela]` → `<SUPABASE_BUCKET>/<PREFIXO>/<slug>/<slug>.parquet` (padrão `dataflow/dbo_vendas/dbo_vendas.parquet`), com a coluna extra `_data_snapshot` (`date32`, igual em todas as linhas).

**Arquivos**

- [snapshot_dataflow.py](../jobs/snapshot/snapshot_dataflow.py): o script inteiro. Um arquivo só, **sem testes, sem tipagem e fora do CI**.
- [requirements.txt](../jobs/snapshot/requirements.txt): `pyarrow`, `pyodbc`, `requests` (único job com `pip` em vez de `uv`).
- [azure/f_lancamentos_agrupados_pj.sql](../jobs/snapshot/azure/f_lancamentos_agrupados_pj.sql): a view `dbo.f_Lancamentos_Agrupados_PJ`, criada **à mão no Azure SQL**. Reproduz a DRE da PJ Cortes do Power BI (um `UNION ALL` agrupado em `Empresa, Data, Id_Descritivo, SUM(Valor)`). O cabeçalho lista dois pontos "A CONFERIR" (contas 301001 e 301002).

**Funções centrais**

- `conectar()`: string ODBC com `Encrypt=yes`; usuário SQL se `SQL_USER` vier, senão service principal. Registra o conversor de `datetimeoffset` (devolve UTC).
- `ler_tabela()`: `fetchmany(50_000)`; cada lote vira uma `pa.Table` tipada por `tipo_arrow()` (decimal com a mesma precisão, inteiros → `int64`, `datetime` → `timestamp("us")`).
- `enviar_supabase()`: POST em `/storage/v1/object/<bucket>/<caminho>` com novas tentativas.
- `slug()`: tira acentos e passa para minúsculas **a partir do texto como está em `TABELAS`**: `Vendas` e `dbo.Vendas` vão para pastas diferentes.

**Configuração:** `SQL_SERVER`, `SQL_DATABASE`, `TABELAS`, `SQL_USER` + `SQL_PASSWORD` **ou** `AZURE_CLIENT_ID` + `AZURE_CLIENT_SECRET`, `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `SUPABASE_BUCKET`, `PREFIXO` (padrão `dataflow`), `FUSO` (padrão `America/Fortaleza`), `DATA_SNAPSHOT`, `SQL_DRIVER`. Variável vazia vale como não definida. Detalhes no [README do snapshot](../jobs/snapshot/README.md).

**Rodar local.** Precisa do driver ODBC 18 e do IP liberado no firewall do Azure SQL: `pip install -r requirements.txt`, `set -a; source .env; set +a` e `python snapshot_dataflow.py` (o script não lê o `.env` sozinho).

**Decisões não óbvias:** "Permitir serviços do Azure" não inclui o GitHub Actions (README §9 lista as opções); a tabela inteira fica em memória antes do envio, e o Storage limita o tamanho por arquivo; sempre `SELECT *`, sem incremental (a janela é aplicada na carga); runner fixo em `ubuntu-24.04` por causa do pacote do driver ODBC.

### Job `carga` (Parquet do Storage → `mart`)

**Responsabilidade.** Para cada fonte ativa em `cfg.fonte_carga`, baixar o Parquet, validar e substituir **todos** os dados daquele cliente no destino, numa transação por fonte. Registra cada execução em `mart.carga` e `mart.carga_fonte`.

**Módulos** ([jobs/carga/carga/](../jobs/carga/carga/))

| Arquivo | O que faz |
|---|---|
| [`main.py`](../jobs/carga/carga/main.py) | `main()`, `executar()` e `_rodar_fonte()`: abre a carga, passa pelas fontes, grava o status e define o código de saída |
| [`config.py`](../jobs/carga/carga/config.py) | `ConfigStorage` e `Settings` (pydantic-settings, `hide_input_in_errors`) |
| [`db.py`](../jobs/carga/carga/db.py) | `conectar()` (autocommit, recusa a porta 6543) e `copiar()` (COPY em CSV pelo pyarrow, em lotes de 50 mil) |
| [`storage.py`](../jobs/carga/carga/storage.py) | `baixar()`: GET no Storage com erro claro para 404 e 401/403 |
| [`fontes.py`](../jobs/carga/carga/fontes.py) | `Fonte`, `listar_fontes_ativas()`, `fontes_em_conflito()` |
| [`arquivo.py`](../jobs/carga/carga/arquivo.py) | `baixar_e_validar_data()`, `Progresso` |
| [`validacao.py`](../jobs/carga/carga/validacao.py) | regras puras: data única, `DATA_ESPERADA`, snapshot novo, colunas |
| [`tabela.py`](../jobs/carga/carga/tabela.py) | tipo `tabela`: confere as colunas, aplica a janela, converte as datas e grava |
| [`lancamento.py`](../jobs/carga/carga/lancamento.py) | tipo `lancamento`: confere os tipos e agrega por mês |
| [`janela.py`](../jobs/carga/carga/janela.py) | janela de datas e conversão de datas em texto |
| [`resumo.py`](../jobs/carga/carga/resumo.py) | totais mensais para `mart.resumo_mensal` |
| [`esquema.py`](../jobs/carga/carga/esquema.py) | tipos Parquet → Postgres e o `create table` sugerido |
| [`inspecionar.py`](../jobs/carga/carga/inspecionar.py) | inventário do bucket (`python -m carga.inspecionar`) |
| [`erros.py`](../jobs/carga/carga/erros.py) | `ErroCarga` (falha de uma fonte) e `BancoSemEspaco` (interrompe tudo) |

**Fluxo de `executar()`** (uma conexão, `autocommit=True`): confere se o banco está só leitura; insere `mart.carga` como `rodando`; para cada fonte, na ordem de `id`, insere `mart.carga_fonte`, roda o tipo da fonte e grava `status`, `data_snapshot`, linhas lidas e gravadas, `mensagem` (todos os avisos), `pendencia` (só os que pedem ação: unidade sem cadastro, linhas sem unidade, resumo mensal não calculado) e `fim`; `mart.carga` termina `ok` só se todas as fontes deram certo. Códigos de saída: `0` tudo ok, `1` alguma fonte falhou, `2` a carga não rodou.

**Validações antes de tocar no mart:** `_data_snapshot` existe, é `date` e é **igual em todas as linhas** (arquivo vazio é falha); `DATA_ESPERADA`, se veio, precisa ser igual; `EXIGIR_SNAPSHOT_NOVO=true` exige `_data_snapshot` maior que o da última carga `ok` da fonte; duas fontes ativas do mesmo cliente com o mesmo destino: **nenhuma das duas roda**.

**Tipo `tabela`:**
- A tabela do mart **já precisa existir**, criada por migration.
- Coluna do mart que falta no arquivo faz a fonte falhar. Coluna nova no arquivo é ignorada, com aviso.
- Coluna `date` no mart que vem em texto é convertida (`AAAA-MM-DD`, `DD/MM/AAAA`, `AAAA/MM/DD`; um formato só por coluna).
- Coluna com outro nome no arquivo, ou que saiu dele: `de_para_colunas` (migration 41) diz de onde vem cada coluna do mart (null = vazia); depois da leitura, tudo usa os nomes do mart.
- Arquivo de vários clientes (`arquivo_compartilhado`, migration 41): antes de tudo, ficam só as linhas cujo valor da `coluna_empresa` está no `cfg.mapa_empresa` do cliente; valor sem cliente nenhum vira aviso; nenhuma linha do cliente faz a fonte falhar. O arquivo desce uma vez por execução.
- Transação única: tabela temporária, `COPY`, tradução da `coluna_empresa` por `cfg.mapa_empresa` (valor sem mapeamento faz a fonte falhar), `delete` de **todas** as linhas do cliente e `insert`.

**Janela de datas** (`coluna_data` + `meses_retidos` [+ `meses_fechados`]): a referência é o `_data_snapshot`, **nunca "hoje"**; linhas com data vazia entram. Não use a janela em tabelas de posição (títulos em aberto, estoque, saldos).

**Resumo mensal:** só tabelas `f_vendas_*`, por enquanto. Medidas: faturado, pedidos, clientes, pares cliente×produto, custo, faturado e custo por abertura e, com o papel `vendedor`, faturado por vendedor. Os totais saem do **arquivo inteiro, antes da janela**. O resumo é trocado na mesma transação da tabela; se ele falhar, vira aviso e o anterior fica. Valores via `Decimal(str(x))` com duas casas.

**Tipo `lancamento`:** colunas `Empresa`, `Data`, `Id_Descritivo`, `Valor`, sem nulos. A soma nunca é feita em float. `cfg.regra_lancamento` ainda **não** é aplicada (TODO no código).

**Idempotência:** rodar de novo com o mesmo arquivo deixa o mart igual. **Conexão:** o role `carga` entra pelo **pooler em modo sessão** (a conexão direta é só IPv6, e o runner não tem IPv6; o modo transação quebra o COPY).

**Configuração:** `DATABASE_URL_CARGA`, `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `SUPABASE_BUCKET` (padrão `overnex-bucket`), `EXIGIR_SNAPSHOT_NOVO` (o workflow passa `true` na rodada agendada: o disparo do `pg_cron`, que manda o input `origem=agendado`, e o `schedule` de reserva), `DATA_ESPERADA`.

**Rodar local:** `supabase start && supabase db reset` na raiz; em `jobs/carga`, `cp .env.example .env`, `uv sync` e `uv run python -m carga`. O bucket local começa vazio. Inventário: `uv run python -m carga.inspecionar [prefixo] [saída.md]` (o `inventario_bucket.md` fica fora do git porque traz nomes de empresas).

**Testes** ([jobs/carga/tests/](../jobs/carga/tests/)): sem banco (rodam no CI) `test_validacao.py`, `test_janela.py`, `test_esquema.py`, `test_resumo.py`, `test_db_copia.py`, `test_inspecionar.py` e `test_unidades.py` (aqui "unidades" quer dizer **testes unitários**). Com o marcador `integracao` (precisam do Supabase local, **não rodam no CI**): `test_carga.py` e `test_tabela.py`, que cobrem caminho feliz, idempotência, snapshot novo/esperado, colunas, empresa sem mapa, 404, chave errada, banco só leitura, disco cheio e janela. A fixture `mart_restaurado` devolve o mart ao estado do seed depois de cada teste.

### Job `demo` (gerador da Distribuidora Overnex)

**Responsabilidade.** Gerar todo dia, sem nenhum dado real, os Parquet da empresa de demonstração (slug `distribuidora-overnex`): um atacadista com matriz em Fortaleza e filial em Recife, faturando perto de R$ 9 a 11 milhões por mês. A **mesma carga** dos clientes os leva ao mart.

**Saída.** 18 Parquet em `<SUPABASE_BUCKET>/demo/distribuidora-overnex/<tabela>.parquet`, nas **mesmas tabelas da PJ Cortes**, as do DW compartilhado (`d_bitem`, `d_cliente`, `d_fornecedor`, `d_vendedor`, `f_compras`, `f_despesas`, `f_estoque`, `f_folha`, `f_fluxo`, `f_lancamentos_agrupados`, `f_metas_comercial`, `f_orcamento`, `f_receitas`, `f_vendas`), e as 4 da logística (`f_entregas`, `d_rotas`, `d_veiculos`, `d_motorista`, [logistica.py](../jobs/demo/demo/logistica.py)); o arquivo tem o nome da tabela (até a migration 43, com o sufixo `_pj`). O cadastro de produção é [distribuidora_overnex_cadastro.sql](../supabase/producao/distribuidora_overnex_cadastro.sql).

**Módulos** ([jobs/demo/demo/](../jobs/demo/demo/))

| Arquivo | O que faz |
|---|---|
| [`__main__.py`](../jobs/demo/demo/__main__.py) | CLI: `--saida pasta` (grava sem enviar), `--data AAAA-MM-DD` |
| [`config.py`](../jobs/demo/demo/config.py) | `Config`; `hoje()` = `DATA_SNAPSHOT` ou a data atual no `FUSO` |
| [`gerar.py`](../jobs/demo/demo/gerar.py) | `gerar_dados()` encadeia os geradores; recusa datas fora de `INICIO < hoje < HORIZONTE` |
| [`tabelas.py`](../jobs/demo/demo/tabelas.py) | `ESQUEMAS` (colunas e tipos do mart) |
| [`sorteio.py`](../jobs/demo/demo/sorteio.py) | `rng(*chaves)` determinístico, `poisson`, `lognormal` |
| [`calendario.py`](../jobs/demo/demo/calendario.py) | dias úteis (feriados fixos e móveis pela Páscoa) |
| [`modelo.py`](../jobs/demo/demo/modelo.py) | o negócio: filiais, 12 linhas de produto, contas, curvas de receita, margem; `INICIO=2024-09-01`, `HORIZONTE=2040-01-01` |
| [`cadastros.py`](../jobs/demo/demo/cadastros.py) | produtos, fornecedores, clientes, postos e pessoas |
| [`vendas.py`](../jobs/demo/demo/vendas.py) | pedidos por dia útil e filial; metas |
| [`titulos.py`](../jobs/demo/demo/titulos.py) | a receber (pontual, tardio, ruim, calote) e a pagar |
| [`fluxo.py`](../jobs/demo/demo/fluxo.py) | caixa diário; retirada dos sócios acima de `SALDO_ALVO` |
| [`folha.py`](../jobs/demo/demo/folha.py) | folha por pessoa e mês (meses fechados) |
| [`resultado.py`](../jobs/demo/demo/resultado.py) | DRE realizada pelo plano da LANN e orçamento |
| [`compras.py`](../jobs/demo/demo/compras.py) | compras por produto; os últimos dias ficam "em trânsito" |
| [`estoque.py`](../jobs/demo/demo/estoque.py) | posição do dia por cobertura sorteada (normal, ruptura, excesso, parado) |
| [`storage.py`](../jobs/demo/demo/storage.py) | `para_parquet()` e `enviar()` |

**Configuração:** `SUPABASE_URL`, `SUPABASE_SECRET_KEY` (só para enviar), `SUPABASE_BUCKET`, `PREFIXO_DEMO` (precisa bater com `cfg.fonte_carga.caminho_bucket`), `FUSO`, `DATA_SNAPSHOT`.

**Decisões não óbvias**
- **Sorteio determinístico:** `rng()` semeia um `random.Random` com o SHA-256 de `"distribuidora-overnex-v1|<chaves>"`; cada dia, cliente, pessoa e mês tem o próprio gerador. A carga de amanhã repete todo o passado e acrescenta o dia novo. Trocar a semente ou uma regra reescreve a história inteira. A exceção é o estoque, que é a posição do dia.
- **Até a véspera:** vendas até ontem, folha só dos meses fechados, títulos emitidos antes da data da carga.
- **Contrato com o mart e com o cadastro** conferido por testes.

**Testes** (sem banco, todos no CI): [`test_gerador.py`](../jobs/demo/tests/test_gerador.py) (passado estável entre gerações, vendas só em dia útil, DRE bate com vendas e folha, faixas plausíveis de margem, inadimplência e caixa), [`test_esquema.py`](../jobs/demo/tests/test_esquema.py) (colunas contra as migrations), [`test_cadastro_sql.py`](../jobs/demo/tests/test_cadastro_sql.py), [`test_calendario.py`](../jobs/demo/tests/test_calendario.py) e [`test_config.py`](../jobs/demo/tests/test_config.py).

### Workflows do GitHub Actions

| Workflow | Gatilho | Jobs | Segredos (S) e variáveis (V) | O que faz |
|---|---|---|---|---|
| [ci.yml](../.github/workflows/ci.yml) | push em `main`/`dev`; qualquer PR | `api`, `carga`, `demo`, `banco` | nenhum | `ruff format --check`, `ruff check`, `mypy` e `pytest` (sem `db`/`integracao`). `banco` (desde 16/12/2026, auditoria OV-13): Supabase local no runner (`supabase start`, com migrations e seed), `supabase test db` (pgTAP), `pytest -m db` na API e `pytest -m integracao` na carga. `api` e `carga` são checks obrigatórios; `demo` e `banco` ainda não |
| [diario.yml](../.github/workflows/diario.yml) | `workflow_dispatch` do `pg_cron` do Supabase às 12:00 UTC; reserva no cron 14:17 UTC (pulada se a carga já deu certo no dia de Fortaleza); manual com `data_esperada` | `verificar`, `snapshot`, `demo`, `carga` | V: `SQL_SERVER`, `SQL_DATABASE`, `TABELAS`, `SUPABASE_URL`, `SUPABASE_BUCKET`, `PREFIXO`, `FUSO`. S: `SUPABASE_SECRET_KEY`, `SQL_USER`, `SQL_PASSWORD`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET`, `DATABASE_URL_CARGA` | o fluxo diário |
| [convites.yml](../.github/workflows/convites.yml) | cron `17 11-21 * * 1-5` (8h17 a 18h17 em Fortaleza, dias úteis); `workflow_dispatch` acionado pela API | `enviar` | S: `DATABASE_URL_CARGA`, `SUPABASE_SECRET_KEY`. V: `SUPABASE_URL`, `FRONT_URL` | `python -m app.cli.enviar_convites`: apaga os logins da fila e manda os convites, com link para `{FRONT_URL}/definir-senha`. Um envio por vez. Só vale com o arquivo na `main` |
| [deploy-api.yml](../.github/workflows/deploy-api.yml) | push em `main` que mexa em `api/**`; manual (só da `main`) | `publicar` (environment `producao`) | S: `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`. V: `AZURE_WEBAPP_NAME`, `AZURE_RESOURCE_GROUP` | publica a API no Azure App Service |
| [pr-automacao.yml](../.github/workflows/pr-automacao.yml) | `pull_request_review` `submitted` | `processar-pr` (só aprovações, nunca de fork) | V: `APP_ID`. S: `APP_PRIVATE_KEY` | merge automático, tag, release e `main` → `dev` |

**Atenção ao nome `AZURE_CLIENT_ID`:** no `diario.yml` é o service principal que **lê o Azure SQL** (Secret do repositório); no `deploy-api.yml` é o app do **OIDC de publicação** (Secret do environment `producao`, que sobrepõe o do repositório só nesse job).

[CODEOWNERS](../.github/CODEOWNERS) dá `/.github/` ao dono do repositório: mudança na automação exige a aprovação dele, porque o workflow de PR roda com o token do App, que passa por cima dos rulesets. [actionlint.yaml](../.github/actionlint.yaml) ignora o `SC2046` só no `diario.yml`.

#### Branches, PRs e merge automático

| Branch | Sai de | PR para |
|---|---|---|
| `feature/<nome>` ou `feat/<nome>` | `dev` | `dev` |
| `release/X.Y.Z` | `dev` | `main` |
| `hotfix/X.Y.Z` | `main` | `main` |

Ninguém faz push direto em `main` nem em `dev`. Os rulesets exigem PR com 1 aprovação e a do CODEOWNERS, os checks `api` e `carga`, e bloqueiam force push e exclusão. **Não faça merge à mão.**

A cada aprovação, o `pr-automacao.yml`:

1. Gera o token do GitHub App (o `GITHUB_TOKEN` só lê).
2. **Valida:** prefixo da branch e destino; PR aberta; tag `vX.Y.Z` ainda inexistente; head igual ao commit aprovado; `reviewDecision = APPROVED`; branch contém o destino (senão, "desatualizada"); e **espera os checks obrigatórios**.
3. **Merge** com `gh pr merge --merge --match-head-commit <sha>`.
4. Em release/hotfix: cria a tag anotada `vX.Y.Z`, a release (`--generate-notes`) e **sincroniza a `main` na `dev`** (com conflito, abre uma PR `chore/sync-main-vX.Y.Z`).
5. Apaga a branch da PR.

Cada passo pula o que já foi feito, então "Re-run jobs" termina uma release que falhou depois do merge.

### Deploy da API

**Destino:** **Azure App Service** (Linux, Python 3.12, Brazil South), por *deploy de código*, sem imagem. Na frente fica um **Worker da Cloudflare** que serve o front e repassa `/api/*` ao App Service com o cabeçalho `X-Proxy-Segredo` e o `X-Forwarded-For` trocado pelo `CF-Connecting-IP`. Passo a passo em [api/README.md → "Publicar no Azure App Service"](../api/README.md#publicar-no-azure-app-service).

**Como o [deploy-api.yml](../.github/workflows/deploy-api.yml) publica:**

1. Só roda na `main`; um deploy por vez.
2. `uv export --no-dev --no-hashes --frozen -o requirements.txt` (o `requirements.txt` sai do `uv.lock` e não fica no repositório).
3. Monta o pacote só com `api/app/` e o `requirements.txt`.
4. `azure/login@v2` por **OIDC** (federated credential com subject `repo:<repo>:environment:producao`; nenhuma senha guardada).
5. `azure/webapps-deploy@v3` com o comando de inicialização versionado no workflow (mudança feita no portal dura só até a próxima publicação):
   ```
   python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips="*" --no-server-header
   ```
   Quem instala as dependências é o próprio App Service (Oryx, `SCM_DO_BUILD_DURING_DEPLOYMENT=true`).
6. Confere o `GET /health` com `curl --retry 20 --retry-delay 15` (uns 5 min).

**Ordem de uma publicação:** se a API nova depende de uma migration, uma pessoa a aplica antes (`supabase db push`) e só então o código chega à `main` (PR `release/X.Y.Z`). As variáveis do app (`AMBIENTE`, `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `FRONT_URL`, `PROXY_SEGREDO`, `GITHUB_CONVITES_*`…) ficam no portal. **Nunca** ponha lá a chave secreta do Supabase nem a `DATABASE_URL_ADMIN`.

**[api/Dockerfile](../api/Dockerfile):** dois estágios (`python:3.12-slim` com `uv sync --locked --no-dev`; runtime com usuário não root uid 10001, `HEALTHCHECK` em `/health`). **Não é usado na publicação atual** e nenhum workflow constrói a imagem; trate-o como sem verificação automática.

## Glossário

| Termo | Significado |
|---|---|
| Cliente | a "empresa" escolhida no front (`cfg.cliente`), ex.: PJ Cortes |
| Unidade | filial ou loja do cliente (`cfg.empresa`); o que as telas somam |
| Setor | `distribuidora`, `industria`, `varejo`, `servicos`; decide os painéis que só existem num setor |
| Negócios | a bandeja do front com a árvore cliente › setor › grupo › unidade |
| Admin BORD | perfil `admin`: vê todos os clientes e abre a Gestão |
| Gestão | a área administrativa (`/api/admin/*`) |
| Vínculo | `seg.usuario_cliente`: a pessoa pode abrir aquele cliente |
| Dado nominal | dado que mostra nomes de pessoas (vendedores, clientes, colaboradores); exige a chave "vê nomes" |
| Fonte | um arquivo do bucket que a carga leva a uma tabela do `mart` (`cfg.fonte_carga`) |
| Snapshot | a cópia diária do DW; `_data_snapshot` é a data dela |
| Janela de datas | só os últimos N meses de uma tabela ficam no `mart` |
| D0 | último dia com caixa, ponto de partida da projeção de 60 dias |
| Id_Descritivo | conta do plano gerencial da LANN (`cfg.plano_conta`) |
| VG-01, COM-xx, FIN-xx… | códigos dos painéis (Visão geral, Comercial, Financeiro, Estoque, Compras, Logística, Pessoas) |
| Ida ao banco | um ida e volta de rede ao Postgres; a unidade de custo que o código tenta minimizar |

## Divergências encontradas na documentação

A leitura do código achou estas divergências nos guias. Em 08/12/2026, foram corrigidas:

- **Região do banco:** o [CLAUDE.md](../CLAUDE.md) dizia us-east-1, a ~120 ms. Agora diz São Paulo (sa-east-1), com a API no Azure Brazil South, e explica de onde vem o "~120 ms" que os comentários do código ainda citam (por exemplo em [paralelo.py](../api/app/telas/paralelo.py)).
- **Porta do proxy do front:** "Ligar o front local", no [api/README.md](../api/README.md), passou de 8000 para 8001, como o resto da documentação.
- **Nome do workflow diário:** a seção 5 do [README do snapshot](../jobs/snapshot/README.md) aponta para o `diario.yml`, cujo nome na aba Actions é `snapshot-dataflow`.
- **Dockerfile e CI:** o [api/README.md](../api/README.md) não diz mais que o CI cobre o `docker build`.
- **Fontes da demo:** o [supabase/README.md](../supabase/README.md) passou de 13 para 14 fontes (inclui a `f_compras_pj`).
- **[MIGRACAO_SAO_PAULO.md](../supabase/MIGRACAO_SAO_PAULO.md):** ganhou um aviso de que a migração já foi feita e de que os números são de 26/10/2026.
- **README da raiz:** passou a listar `jobs/demo/`, todos os workflows e esta documentação.

Ainda em aberto: o [TODO.md](../TODO.md) registra execuções dos testes pgTAP num Postgres local com `pgserver`, mas o procedimento não está documentado nem automatizado no repositório.

Pontos de código que também chamaram atenção:

- O limite de tentativas de login ([limite.py](../api/app/auth/limite.py)) fica em memória e não é compartilhado entre instâncias da API.
- `verificar_acesso_tabela` (rota `/api/dados/*`) ainda usa o modelo antigo de perfis por cliente (`cfg.perfil_tabela`), e o front não usa a rota.
- O job `snapshot` não tem testes, tipagem nem checagem no CI, e o `requirements.txt` dele usa `>=` sem versão fixa.
- `cfg.painel`, `cfg.parametro`, `cfg.regra_lancamento` e o schema `stg` existem, mas nenhum código os usa (ver "A decidir" no TODO).
