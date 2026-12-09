# Registro de mudanças — Overnex backend

Uma entrada por mudança enviada ao repositório, da mais nova para a mais antiga. Cada commit (ou, no mínimo, cada push) traz a sua entrada: quando o Claude Code faz o commit ou o push, um hook ([.claude/hooks/exigir_mudancas.py](../.claude/hooks/exigir_mudancas.py)) recusa o comando sem ela. Se a mudança altera algo que a [documentação técnica](DOCUMENTACAO.md) descreve, ela é atualizada no mesmo commit.

Formato de cada entrada:

```markdown
## dd/mm/aaaa — Título curto

- **O que mudou:** arquivos ou áreas e o efeito para quem usa (API, banco, jobs, front).
- **Por quê:** o pedido ou o problema.
- **Produção:** o que precisa ser feito para valer lá (migration, script, variável, ordem), ou "nada".
- **Testado / não testado:** o que rodou e o que ficou de fora.
```

## 09/12/2026 — Carga do DW com as empresas de todos os clientes

- **O que mudou:** migration 41 ([dw_compartilhado](../supabase/migrations/20261209000041_dw_compartilhado.sql)): `cfg.fonte_carga.arquivo_compartilhado` (padrão `false`, exige `coluna_empresa`) e `cfg.fonte_carga.de_para_colunas` (coluna do mart → coluna do arquivo; null = fica vazia). Na carga do tipo `tabela` ([tabela.py](../jobs/carga/carga/tabela.py)): as colunas passam aos nomes do mart logo depois da leitura; a fonte compartilhada guarda só as linhas das empresas do `cfg.mapa_empresa` do cliente, antes do resumo mensal e da janela, com aviso dos valores sem cliente nenhum no mapa, e falha se nenhuma linha for do cliente. [main.py](../jobs/carga/carga/main.py): arquivo de mais de uma fonte desce uma vez por execução. Script novo [pj_cortes_dw_compartilhado.sql](../supabase/producao/pj_cortes_dw_compartilhado.sql): 15 fontes da PJ nos arquivos novos, com o de-para das colunas renomeadas (despesas, receitas, agrupados, d_cliente) e das que saíram (fluxo, d_bitem), e as 3 tabelas que saíram do snapshot desligadas e apagadas do mart (a venda do sistema antigo veio para `dbo_f_vendas`). Tabelas do mart, API e front não mudam.
- **Por quê:** as tabelas do DW no Azure passaram a juntar as empresas de todos os clientes (`dbo.f_Vendas`, `dbo.d_Cliente`…, com a coluna `EMPRESA`), com alguns nomes de coluna novos; a carga levava o arquivo inteiro a um cliente e falharia nas empresas dos outros e nas colunas renomeadas.
- **Produção, nesta ordem:** (1) migration 41 (`supabase db push`); (2) carga nova na `main` (o `diario.yml` roda a versão da `main`; sem a migration, a carga para logo no começo); (3) `supabase/producao/pj_cortes_dw_compartilhado.sql` no SQL Editor; (4) Run workflow e conferir `mart.carga_fonte`. Até o passo 3, a PJ fica com os dados de 09/12/2026. Efeito no painel: o fluxo e a DRE da PJ passam a ter unidade; a linha sem empresa dos agrupados e as 4.036 linhas sem `EMPRESA` de `dbo_f_vendas` ficam de fora; sem `CodConta`, o rodapé do Fluxo de caixa diz "sem conta no ERP".
- **Testado / não testado:** ruff, mypy e os 99 testes sem banco da carga (6 novos: separação, de-para e download único). A migration e o script passaram no parser do Postgres (pglast); nenhum rodou contra um banco. Os 3 testes `integracao` novos em [test_tabela.py](../jobs/carga/tests/test_tabela.py) (dois clientes no mesmo arquivo, cliente sem linha, de-para) não rodaram: precisam do Supabase local com Docker. Os arquivos novos não passaram pela carga.

## 09/12/2026 — Rótulos de meta e projeção sem o nome no gráfico mensal da Visão geral

- **O que mudou:** no cartão `vgx-andamento` da seção de vendas de `GET /api/telas/visao-geral`, `mensal.rotuloProjecao` e `mensal.rotuloMeta` passam a trazer só o valor ("R$ 23,26 mi"), sem "Projeção " e "Meta " na frente ([padrao.py](../api/app/telas/visao_geral/padrao.py)). Os nomes continuam em `mensal.legenda`. Formato do contrato igual (sem mudança no `openapi.json`); o demo já vinha só com o valor.
- **Por quê:** o front escreve o nome da legenda na linha de cima e usa esses campos como o valor (também na dica e no `aria-label`), e o fim do gráfico mostrava "Projeção Projeção R$ 23,26 mi" e "Meta Meta R$ 23,08 mi".
- **Produção:** só publicar a API. Sem migration.
- **Testado / não testado:** ruff, mypy e os 1.167 testes sem banco (o teste do andamento em `test_visao_geral_padrao.py` passou a conferir os dois rótulos e a legenda). Não rodou com o front nem contra produção.

## 09/12/2026 — Seção Compras na Visão geral

- **O que mudou:** `GET /api/telas/visao-geral` ganha a seção `compras` (módulo Distribuidora, logo depois do Estoque), montada por [visao_geral/compras.py](../api/app/telas/visao_geral/compras.py) com as funções do painel Compras (`ler_dados`, `serie_mensal`, `sugestoes`, `efeito_caixa`), no horizonte padrão e sem simulação: kpis "Comprado até dd/mm" (ou "Comprado em <mês>"), "Sugestão de compra", "Prazo de pagamento" e, com o papel recebimento, "Em trânsito"; o `vgx-par` com as compras em 6 meses contra a mediana mensal (a régua enquanto não há orçamento) e os 4 produtos mais urgentes da sugestão. Só vem com unidade da Distribuidora somada, fonte de compras e mediana; com outras unidades, `escopo` "Conta só a Distribuidora". Campo novo opcional `diasMinimo` na linha do bloco `sugestao`. É um quinto ramo em paralelo, com conexão própria (as idas do Compras: compras, estoque e o caixa do Fluxo de caixa). Demo e `api/openapi.json` regenerados.
- **Por quê:** pedido do front, com a decisão do usuário de usar a mediana no lugar do orçamento de compras.
- **Produção:** publicar a API (o front já conhece a seção). Sem migration. Nenhum cliente manda `f_compras_*` ainda.
- **Testado / não testado:** ruff, mypy, os 1.167 testes sem banco e os 148 `db` num Postgres local. A seção não rodou contra um banco com compras (o seed não tem `f_compras_*`), nem em produção, nem com o front.

## 09/12/2026 — Clientes e atendimentos e Fluxo de caixa no padrão visual M3.8

- **O que mudou:** `GET /api/telas/clientes` passa a mandar 4 destaques `ItemVgx` (ticket, projeção de atendimentos, itens por atendimento e atendimentos por dia útil, contra a média de 12 meses), `kpis` vazio, sem `aviso`, e os cartões `cl-atend-ticket`, `cl-abc`, `cl-itens`, `cl-dia-semana`, `cl-faixas` e `cl-cesta` ([contrato_clientes.py](../api/app/telas/paineis/contrato_clientes.py)); a consulta de [clientes.py](../api/app/telas/paineis/clientes.py) ganhou, na mesma ida, a receita de cada item por mês, a última venda, os dias de 12 meses e as faixas de ticket pelo ticket médio de 3 meses (o parâmetro `clientes.faixas_valor` ainda troca as faixas). `GET /api/telas/fluxo-caixa`: destaques (com o "Saldo inicial" novo) e apoios em `ItemVgx`, todos os cartões com `cabecalho: "vgx"`, as provisões logo depois do saldo projetado, origem e semana a semana 6 + 6, a linha do saldo projetado com `estilo: "projecao"` (sem área), `dica` nas partes da barra da origem, `para-onde-vai` no tipo novo `fc-destinos` (total, proporção e dica) e `saldo-cascata` no `fc-ponte`. Regras provisórias em [regras_m38.py](../api/app/telas/regras_m38.py). Demos e `api/openapi.json` regenerados; o demo do Fluxo de caixa ganhou a variante "Lançados + provisões" (`demo/fluxo-caixa-projecao-provisoes.json`, cópia da fixture do front). Rotas, filtros e erros iguais.
- **Por quê:** pedido do front (mockups Clientes M3.7.0 e Fluxo de caixa M3.9.2).
- **Produção:** publicar a API junto com o front novo (o front de hoje não desenha `cl-*`, `fc-destinos` e `fc-ponte`). Sem migration.
- **Testado / não testado:** ruff, mypy, os 1.158 testes sem banco e os 148 `db` num Postgres local (pgserver), que rodaram a consulta nova de Clientes. Não rodou contra produção nem com o front.

## 09/12/2026 — Logout pelo cookie e respostas da API sem cache

- **O que mudou:** `POST /api/auth/sair` passa a encerrar a sessão no Supabase também sem access token válido: se ele não veio ou foi recusado (vencido), troca o refresh token do cookie por uma sessão e a encerra ([router.py](../api/app/auth/router.py), `_encerrar_pelo_refresh`). Middleware novo [cabecalhos.py](../api/app/core/cabecalhos.py): toda resposta de `/api/*` sai com `Cache-Control: no-store` (a rota que define o próprio fica com ele) e `X-Content-Type-Options: nosniff`, inclusive erros e o 403 do segredo do proxy. Contrato igual (rotas, corpos e status), sem mudança no `openapi.json`.
- **Por quê:** relatório de segurança externo de 05/12/2026. Antes, sair com o access token vencido apagava o cookie só no navegador, e o refresh token seguia valendo no Supabase por até 7 dias; e só os painéis por cartões e o login marcavam as respostas sem cache (Visão geral, sessão, Gestão e as outras podiam ficar no cache em disco do navegador). Os outros achados (HSTS, HTTP sem redirecionamento, `token_hash` na URL) são do front e do Cloudflare.
- **Produção:** só publicar a API. Sem migration nem variável nova.
- **Testado / não testado:** ruff, mypy e os 1.156 testes sem banco (novos: 6 de `sair` em `test_auth_rotas.py` e 4 em `test_cabecalhos.py`, com o GoTrue simulado). Não rodou contra o Supabase de verdade (o logout pelo refresh token conta com o `/token` e o `/logout?scope=local` do GoTrue, como a renovação e a saída já usam), nem com o front.

## 09/12/2026 — Equipe comercial, Pessoas e Resultado no padrão visual M3.8

- **O que mudou:** `GET /api/telas/equipe-comercial`, `/pessoas` e `/resultado` passam a mandar o topo em `ItemVgx` (com `curto`, `explicacao`, `regra` e a tendência de 6 meses onde há série) e os cartões novos `eq-destaques`, `eq-indicadores` (a tabela com os grupos de colunas), `pes-mudancas` e `pes-composicao`; os outros cartões ganham `cabecalho: "vgx"` e a explicação. No Resultado saíram dos apoios o "Maior ofensor" e o "Maior favorável", a DRE veio para logo depois do mês a mês, o mês a mês ganhou a legenda e a chave de cores (`paletas`), e o ponto de equilíbrio, as `dica` das partes. No Pessoas, `kpis` vem vazio. A leitura da Equipe ganhou a equipe mês a mês e o vencido no fim de cada mês (sem ida a mais). Demos e `api/openapi.json` regenerados; rotas, filtros e erros iguais.
- **Por quê:** pedido do front (mockups M3.11.4, M3.9.5 e M3.10.3).
- **Produção:** publicar a API junto com o front novo (o front de hoje não desenha `eq-*` e `pes-*`). Sem migration.
- **Testado / não testado:** ruff, mypy, os 1.146 testes sem banco e os 148 `db` num Postgres local (pgserver). Não rodou contra produção nem com o front.

## 09/12/2026 — Mediana paga, saldo do fluxo de caixa e seção Estoque na Visão geral

- **O que mudou:** o Financeiro da Visão geral passa a usar a mediana paga (não a média) no Contas a pagar lançadas, no kpi do a pagar e na cascata, como o Receber e pagar. A cascata das duas telas parte do saldo do fluxo de caixa (`app/telas/paineis/fluxo_caixa.saldo_ate`) e do caixa mínimo do parâmetro; a Visão geral volta a mostrar "Saldo em conta hoje". Seção nova Estoque na Visão geral ([estoque.py](../api/app/telas/visao_geral/estoque.py)), só com unidade da Distribuidora: kpis e o `vgx-par` (real × ideal por seção e saúde). `ContextoConsolidado.setor_das_empresas` no lugar de `setores_somados` (que virou propriedade).
- **Por quê:** pedido de unificar a referência do a pagar na mediana, fazer a seção Estoque e usar o saldo calculado pelo fluxo de caixa.
- **Produção:** nada além da publicação da entrada anterior (sem migration). O saldo só aparece para o cliente com `cfg.saldo_inicial` cadastrado.
- **Testado / não testado:** ruff, mypy, 1.145 testes sem banco e os 148 `db` num Postgres local. A seção Estoque e o saldo não rodaram contra banco (só com dados fictícios); nada em produção nem no front.

## 09/12/2026 — Visão geral, Vendas e Receber e pagar no padrão visual M3.8

- **O que mudou:** contratos novos ([padrao.py](../api/app/telas/padrao.py), [contrato_vendas.py](../api/app/telas/paineis/contrato_vendas.py), [contrato_receber_pagar.py](../api/app/telas/paineis/contrato_receber_pagar.py) e o da Visão geral), espelho dos tipos do front; `GET /api/telas/vendas` passa a mandar os cartões `vd-*` e o topo `ItemVgx`; `GET /api/telas/receber-pagar`, os `rp-*` (o módulo Distribuidora só com unidade do setor somada; o filtro de atraso só com ele) e o topo em `destaques` (`kpis` vazio); `GET /api/telas/visao-geral`, kpis `KpiVg`, `vgx-andamento` na Vendas, `vgx-janelas` no Financeiro, sem `cobertura` nem `nota`. Regras provisórias em [regras_m38.py](../api/app/telas/regras_m38.py). Demos e `api/openapi.json` regenerados. As rotas, os filtros e os erros (401, 403, 422) não mudaram.
- **Por quê:** pedido do front (mockups M3.5.7, M3.6.4 e M3.8.3; manual M3.8.2).
- **Produção:** publicar a API junto com o front novo (o front de hoje não desenha os cartões `vd-*` e `rp-*`). Sem migration.
- **Testado / não testado:** ruff, mypy, os 1.142 testes sem banco e os 148 `db` num Postgres local (pgserver). Não rodou o pgTAP (nada mudou no banco), nem contra produção, nem com o front.

## 09/12/2026 — Inadimplência da PJ calculada na view do Azure

- **O que mudou:** [jobs/snapshot/azure/f_lancamentos_agrupados_pj.sql](../jobs/snapshot/azure/f_lancamentos_agrupados_pj.sql) passa a ter a versão atual da view (datas nos formatos 23, 103 e 112, coluna `Fonte`) e um CTE `Inadimplencia`: −0,004 × a soma do grupo 100 (receita bruta) por empresa e mês, na conta 110.01.02, no 1º dia do mês (mês com receita bruta ≤ 0 fica sem provisão). Os 10 blocos que leem o `d_De_Para_PJ_Cortes` pegam só as linhas com `[Entra ou Sai] = 'E'` (código com S, ou sem linha no de-para, sai da view). [supabase/producao/pj_cortes_dre.sql](../supabase/producao/pj_cortes_dre.sql) deixa de cadastrar o `dre.inadimplencia` e o apaga da PJ; fica só o `dre.contas_fora`. O código da API que lê o parâmetro continua, parado sem ele.
- **Por quê:** pedido de tirar a taxa de 0,004 do Supabase e deixá-la na view, e de pegar do de-para só os códigos que entram (E).
- **Produção:** rodar a view no Azure SQL e o `pj_cortes_dre.sql` no SQL Editor no mesmo dia, antes da carga seguinte (só a view, com o parâmetro ainda cadastrado, conta a provisão duas vezes; só o script, fica sem provisão até a view nova).
- **Testado / não testado:** o script do Supabase passou no parser do Postgres (pglast). A view não foi rodada no Azure SQL (T-SQL, sem banco à mão); nada contra banco.

## 08/12/2026 — Documentação técnica, guias corrigidos e registro de mudanças

- **O que mudou:** novo [docs/DOCUMENTACAO.md](DOCUMENTACAO.md), com a documentação técnica consolidada (API, telas, banco, jobs, workflows e deploy). Correções nos guias: CLAUDE.md (banco em São Paulo), api/README.md (porta 8001 no proxy do Vite; o `docker build` não está no CI), README do snapshot (`diario.yml`), supabase/README.md (14 fontes da demo), aviso de histórico no `MIGRACAO_SAO_PAULO.md` e README da raiz (demo, workflows e documentação). Novo este registro e o hook do Claude Code que exige uma entrada aqui a cada commit ou push feito por ele ([.claude/settings.json](../.claude/settings.json)).
- **Por quê:** pedido de documentar o código e de manter cada mudança registrada.
- **Produção:** nada.
- **Testado / não testado:** links relativos conferidos; o hook foi testado com entradas simuladas (commit e push com e sem o registro). Nada da API, do banco ou dos jobs foi rodado (só documentação).
