# CLAUDE.md — Overnex backend

Painel financeiro e comercial dos clientes da LANN. Este repositório tem o banco (Supabase), a API que serve o front e os jobs diários que trazem os dados. O front fica em outro repositório (`overnex-frontend`, React + Vite) e só fala com esta API, em `/api/*` no mesmo domínio (sem CORS).

## Regras de trabalho

- **Tudo em português:** código, comentários, mensagens de erro, docs, commits e respostas.
- **Atualize o [TODO.md](TODO.md) no mesmo trabalho**, no formato dele: "Última atualização: dd/mm/aaaa" e as seções "A fazer", "A decidir" e "Concluído" (cada item concluído com data dd/mm/aaaa).
- **Registre cada mudança em [docs/MUDANCAS.md](docs/MUDANCAS.md)** no mesmo commit, no formato do arquivo (entrada nova no topo). Se ela altera o que o [docs/DOCUMENTACAO.md](docs/DOCUMENTACAO.md) descreve, atualize-o também. Um hook do projeto ([.claude/hooks/exigir_mudancas.py](.claude/hooks/exigir_mudancas.py), ligado em [.claude/settings.json](.claude/settings.json)) recusa `git commit` sem o arquivo no commit e `git push` cujos commits não o alteram.
- **Não faça commit nem push** sem pedido. O fluxo de branches e PRs está em [CONTRIBUTING.md](CONTRIBUTING.md): `feat/*` → PR para `dev`; `release/X.Y.Z` → PR para `main`.
- **Diga o que foi e o que não foi testado.** Os testes com banco (`db` na API, `integracao` na carga) e o pgTAP precisam do Supabase local (Docker), que nem toda máquina tem. Escreva-os assim mesmo. SQL novo sem banco à mão: confira com o parser do Postgres (`uv run --no-project --with pglast python …`) e avise que não rodou contra um banco.
- **Textos que o front mostra saem prontos da API.** O front não calcula número, status nem mensagem.

## Mapa

| Pasta | O que é | Detalhes |
|---|---|---|
| [api/](api/) | FastAPI: login, checagem de acesso e o JSON de cada tela | [api/README.md](api/README.md) |
| [supabase/](supabase/) | migrations, seed (base fictícia "Padrão LANN"), testes pgTAP, scripts de produção | [supabase/README.md](supabase/README.md) |
| [jobs/snapshot/](jobs/snapshot/) | Azure SQL → Parquet no Supabase Storage (9h de Fortaleza) | [jobs/snapshot/README.md](jobs/snapshot/README.md) |
| [jobs/carga/](jobs/carga/) | Parquet do Storage → `mart` | [jobs/carga/README.md](jobs/carga/README.md) |
| [jobs/demo/](jobs/demo/) | dados fictícios da Distribuidora Overnex (empresa de demonstração) → Storage, todo dia | [jobs/demo/README.md](jobs/demo/README.md) |
| [.github/workflows/](.github/workflows/) | `ci.yml` (checks `api`, `carga`, `demo` e `banco`, este com o Supabase local: pgTAP e os testes `db` e `integracao`), `diario.yml` (snapshot e demo + carga), `convites.yml` (manda os convites da fila da Gestão), `pr-automacao.yml` (merge automático depois da aprovação) | |

## Comandos

```bash
# api/ — as mesmas checagens do CI
uv run ruff format --check . && uv run ruff check . && uv run mypy app && uv run pytest -m "not db"
uv run fastapi dev --port 8001                       # http://127.0.0.1:8001/docs (AMBIENTE=dev; o proxy do front aponta para a 8001)
uv run python -m scripts.export_openapi              # regenera api/openapi.json (o front gera os tipos dele)
uv run python -m app.cli.convidar_usuario --help     # cadastro de usuário pela LANN

# jobs/carga/
uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run pytest -m "not integracao"

# jobs/demo/ (sem banco)
uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run pytest
uv run python -m demo --saida saida                  # gera os Parquet da demo numa pasta, sem enviar

# raiz (precisa de Docker)
supabase start && supabase db reset && supabase test db
```

Python 3.12 com `uv`; mypy em modo strict, ruff com linha de 100.

## Como a API funciona

- **Login:** e-mail e senha no Supabase Auth, pelas rotas `POST /api/auth/*` (`app/auth/`). A API repassa ao GoTrue; o refresh token fica no cookie httpOnly `ovx_refresh` e o access token só na memória do front. Só a LANN cadastra usuários (pela Gestão ou pelo CLI acima; depois de criada, a pessoa é editada pela Gestão). Sessão parada não renova: o limite é de cada pessoa (`seg.usuario.sessao_minutos` ou o padrão do perfil: admin 24 h, consultor 8 h, clientes 4 h), e o último uso (pedido autenticado ou renovação) fica em `seg.sessao_uso` (`app/auth/cadastro.py`, na mesma ida da conferência do cadastro). O Entra ID existe no código (`validar_token_entra`), desligado por `AUTH_PROVEDOR`. Contrato das rotas e configuração do painel do Supabase: [api/README.md](api/README.md#login-com-e-mail-e-senha-apiauth).
- **Perfis:** cada pessoa tem um dos 4 perfis fixos (`seg.usuario.perfil`, em `app/seguranca/perfis.py`): `admin` (Admin BORD: vê todos os clientes, sem vínculo, e abre a Gestão), `consultor` (abre a Gestão só para ler, com as empresas da carteira), `cliente_principal` e `cliente_usuario` (só os clientes dos vínculos). `seg.usuario.tipo` não dá acesso a nada. Por cliente, `cfg.cliente_tela` diz quais painéis estão ligados; quem vê cada um é o perfil fixo de `cfg.perfil_acesso` (Consultor e Cliente principal) ou, no Cliente usuário, cada pessoa (`seg.usuario_tela`, migration 38); `seg.telas_da_pessoa` junta as duas regras.
- **Acesso em 6 etapas** (`app/seguranca/acesso.py`): usuário ativo → cliente escolhido → papel → tela ligada no cliente e liberada ao perfil → unidades no vínculo → dado nominal. Os fatos vêm de `seg.contexto_acesso` numa ida ao banco, e as decisões são tomadas na API. Toda decisão vai para `seg.log_acesso`; a negação é sempre `403 {"detail": "Acesso negado."}`, sem dizer a etapa.
- **Cliente escolhido:** `?cliente=<slug>` em `/api/sessao`, `/api/negocios`, `/api/telas/*` e `/api/dados/*`. Opcional para quem tem um cliente só; o admin e quem tem mais de um vínculo precisam mandar.
- **Unidades** (migration 35): o cliente (`cfg.cliente`) é a "empresa" que se escolhe no front; a unidade é o `cfg.empresa` (Lupo 1), com setor (`cfg.setor`), segmento, grupo e endereço, cadastrada por SQL (`supabase/producao/modelo_unidades.sql`). As telas somam as unidades de `?unidades=<id>,<id>` (sem ele, todas as liberadas; `?empresa=` saiu das telas, continua em `/api/dados/*` e na FIN-01). A árvore cliente › setor › grupo › unidade da bandeja "Negócios" vem em `negocios` de `/api/sessao` e os valores dela em `GET /api/negocios` (`app/negocios/`). Painel de um setor (`app/seguranca/setores.py`, hoje o COM-04, o EST-01, o CMP-01, o CMP-02 e o LOG-01) vale se alguma unidade liberada for do setor e soma só as unidades pedidas do setor (`escopo`).
- **Uma transação por requisição** (`app/core/db.py`) com `app.usuario_id` e `app.cliente_id` definidos nela. O RLS do banco só mostra o cliente escolhido: **o cliente e as unidades da requisição são só uma escolha entre o que o banco libera à pessoa, nunca uma permissão.**
- **Gestão** (`app/admin/`, `/api/admin/*`, só o admin): empresas com as camadas (e a criação de empresa nova, com nome e slug, e a edição do nome; setor e segmento são só das unidades; unidades e fontes continuam por script; os setores das unidades decidem os painéis que só existem num setor, em `app/seguranca/setores.py`), a aba Unidades (só leitura), painéis ligados por cliente, matriz perfil × painel (o Cliente usuário com uma coluna por pessoa), pessoas (perfil, empresas, sessão, desativar e, depois de desativada, apagar), preferências, feriados e últimas cargas. Convite e reenvio por fila: a API grava o pedido em `seg.convite_fila` e aciona o job `convites.yml`, que manda o e-mail com a chave secreta (`app/admin/convites.py` e `app/cli/enviar_convites.py`); a API não cria login. Catálogo dos painéis e a regra de "tem dado" em `app/admin/catalogo.py` (provisória). O consultor lê só `GET /api/admin/gestao` e `GET /api/admin/clientes/{slug}` das empresas da carteira, em versão reduzida (abas Implantação, Unidades e Prontidão dos dados; `abas` e `permissoes` na resposta dizem ao front o que mostrar), pelas dependências `exigir_gestao*` e pelo RLS das migrations 33 e 35.
- **Telas:** `GET /api/sessao` (moldura do front: perfil, clientes que a pessoa pode abrir e, do cliente escolhido, unidades, a árvore `negocios`, telas e períodos), `GET /api/telas/visao-geral` (VG-01, seções em paralelo, cada uma com a sua conexão; resposta em cache por 1 h, com a última carga e a versão do cadastro do cliente na chave; as escolhas salvas do cliente, como as linhas de custo, gravadas por `PUT /api/telas/visao-geral/preferencias/{id}`) e os painéis por cartões `GET /api/telas/vendas|equipe-comercial|clientes|carteira` (COM-01 a 04; a Carteira de clientes só na Distribuidora) `resultado|receber-pagar|fluxo-caixa` (FIN-02 a 04; o fluxo de caixa com a projeção de 60 dias e as provisões que quem vê a tela grava por `PUT /api/telas/fluxo-caixa/cartoes/provisoes/periodo|grupos/{grupo}`) `compras|compra-preco` (CMP-01 e CMP-02, só na Distribuidora: a sugestão de compra com o aviso de caixa; preço e custo na mesma cesta, com o seletor de seção ou item), `logistica` (LOG-01, só na Distribuidora e, até o DW ter as entregas, com dado só no demo) e `pessoas` (PES-01, folha sem nomes, para os perfis marcados na matriz; os nomes de "Cargos e salários" só para o perfil com a chave "vê nomes" da matriz, em `GET /api/telas/pessoas/cartoes/cargos-salarios/nomes`), em `app/telas/paineis/`, mesmo padrão, com filtros próprios. Cartões "A decidir" do mockup só com `PAINEIS_A_DECIDIR=1` (dev). Contratos em Pydantic camelCase (`ModeloCamel`). Muitas regras de indicador são provisórias: veja o TODO antes de mudar números.
- **Latência:** o banco de produção fica em São Paulo (sa-east-1) e a API publicada no Azure Brazil South, perto dele. O código foi escrito quando o banco estava em us-east-1, a ~120 ms por ida e volta (os comentários ainda citam esse número), e a regra continua valendo: contar idas ao banco importa mais que otimizar uma consulta. Da máquina de quem desenvolve, cada ida ao banco remoto ainda pesa.

## Banco

- Schemas `cfg` (cadastros), `seg` (usuários, vínculos, logs), `mart` (dados), sem nada em `public`. RLS ligado e forçado em tudo.
- Roles: `api_site` (API; lê o cliente escolhido e insere nos logs; com um usuário admin, lê o cadastro de todos os clientes e grava o que a Gestão muda, pelas políticas `seg.eh_admin()`) e `carga` (jobs; em `seg`, só as funções das filas de convites e de logins a apagar). Nenhum dos dois tem BYPASSRLS.
- **Migrations:** numeradas (`AAAAMMDD0000NN_nome.sql`), nunca edite uma que já foi aplicada; crie outra. Comente no topo o porquê. Liste a nova em [supabase/README.md](supabase/README.md). Quem aplica em produção é uma pessoa, com `supabase db push`; se a API nova depende da migration, diga que ela vai antes.
- **`supabase/producao/`:** scripts por cliente para o SQL Editor, rodados à mão. Não são migrations nem rodam no `db reset`.

## Cuidados

- **Segredos:** nunca exiba valores de `.env` (`api/.env`, `jobs/carga/.env`). Para conferir, mostre só o nome da variável, o prefixo da chave ou um hash. A chave secreta do Supabase (`sb_secret_…`) é só do CLI de cadastro e dos jobs (snapshot, carga e convites), nunca do ambiente da API publicada; a API usa a publishable.
- **O `api/.env` local pode apontar para o banco de produção.** Antes de qualquer coisa que escreva no banco a partir da API local, confira para onde ele aponta.
- **Pergunte antes de rodar o CLI do Supabase contra o projeto remoto** (`--linked`, `db push`, `db reset --linked`).
- **Nunca registre senha nem token em log.** Erro de configuração não ecoa valores (`hide_input_in_errors`).
- `AUTH_FAKE=1` (token `fake:<id_autenticacao>`) e `VISAO_GERAL_DEMO=1` só valem com `AMBIENTE=dev`; a API se recusa a subir com eles em outro ambiente.
- **Mudou um contrato que o front usa?** Regenere o `openapi.json` e entregue um resumo (ou um prompt pronto) para quem mexe no front.
