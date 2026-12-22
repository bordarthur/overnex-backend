# Lógica dos cálculos dos painéis — Overnex

Última atualização: 16/12/2026.

Este documento junta as regras de cálculo de cada tela da API: de onde vem o número, qual é a conta e como o status (saudável, atenção ou crítico) é decidido. Ele foi montado a partir do código ([api/app/telas/](../api/app/telas/) e [api/app/farol/](../api/app/farol/)): os docstrings dos módulos, as constantes e as funções de cálculo. Para a arquitetura (rotas, cache, contratos, acesso), veja a [documentação técnica](DOCUMENTACAO.md). Para o que ainda está em discussão, o [TODO.md](../TODO.md), seções "A fazer" e "A decidir".

> **Regras provisórias.** Quase todo módulo abre com "REGRAS PROVISÓRIAS: confirmar com o negócio". Só a **projeção de caixa e as provisões do Fluxo de caixa (FIN-04)** estão aprovadas (09/11/2026), e o **Estoque** segue o Power BI da PJ desde 15/12/2026. Antes de mudar um número, confira o TODO. Quando mudar uma regra no código, atualize esta página.

## Sumário

1. [Regras comuns a todas as telas](#1-regras-comuns-a-todas-as-telas)
2. [Farol: faixas padrão dos indicadores](#2-farol-faixas-padrão-dos-indicadores)
3. [Regras do padrão visual M3.8](#3-regras-do-padrão-visual-m38)
4. [VG-01 Visão geral](#4-vg-01-visão-geral)
5. [COM-01 Vendas](#5-com-01-vendas)
6. [COM-02 Equipe comercial](#6-com-02-equipe-comercial)
7. [COM-03 Clientes e pedidos](#7-com-03-clientes-e-pedidos)
8. [COM-04 Carteira de clientes](#8-com-04-carteira-de-clientes)
9. [FIN-02 Resultado (DRE)](#9-fin-02-resultado-dre)
10. [FIN-03 Receber e pagar](#10-fin-03-receber-e-pagar)
11. [FIN-04 Fluxo de caixa e projeção de 60 dias](#11-fin-04-fluxo-de-caixa-e-projeção-de-60-dias)
12. [PES-01 Pessoas](#12-pes-01-pessoas)
13. [EST-01 Estoque](#13-est-01-estoque)
14. [CMP-01 Compras](#14-cmp-01-compras)
15. [CMP-02 Compra × preço](#15-cmp-02-compra--preço)
16. [LOG-01 Logística](#16-log-01-logística)
17. [Parâmetros do cliente que mudam as contas](#17-parâmetros-do-cliente-que-mudam-as-contas)

---

## 1. Regras comuns a todas as telas

### 1.1 Fontes de dados

As tabelas não são fixas: cada cliente tem as suas em `cfg.fonte_carga`, e a API lê pelo prefixo (`f_vendas_*`, `f_metas_*`, `f_receitas_*`, `f_despesas_*`, `f_lancamentos_*`, `f_lancamentos_agrupados_*`, `f_orcamento_*`, `f_devolucao_*`, `f_fluxo_*`, `f_folha_*`, `f_estoque_*`, `f_compras_*`, `d_vendedor_*`, `d_bitem_*`, `d_cliente_*`, `d_fornecedor_*`, mais `f_entregas`, `d_rotas`, `d_veiculos` e `d_motorista` na Logística).

- Cada **papel** (data, valor, custo, cliente, pedido…) tem uma coluna padrão (as da PJ Cortes ou do DW padrão), que `cfg.fonte_carga.colunas_modelo` pode trocar.
- **Papel sem coluna** fica de fora, e o cartão, filtro ou visão que depende dele **não sai**. Cartão sem dado também não sai.
- Mais de uma tabela do mesmo prefixo: as linhas se somam (`union all`); os períodos não podem se sobrepor.
- Data em texto vira `date` (os 10 primeiros caracteres; formato desconhecido vira nulo). Código vira texto sem espaços nas pontas (vazio = nulo).
- **Unidades:** com todas as unidades liberadas, as linhas sem unidade também entram. Com unidades escolhidas, só as linhas delas.
- **Histórico mensal agregado:** `mart.resumo_mensal`, gravado pela carga a partir do arquivo inteiro (faturado, custo, pedidos, clientes, faturado por vendedor, por ramo…). Ele cobre os meses antes da janela das tabelas de vendas.
- Filtros com valores que só mudam em acento, caixa ou espaços viram uma opção só.

### 1.2 Calendário e dias úteis

([calendario.py](../api/app/telas/calendario.py))

- **Dia útil:** segunda a sexta, fora dos feriados.
- **Feriados:** nacionais (biblioteca `holidays`, BR) mais os do cliente em `cfg.feriado` (estaduais, municipais, ponto facultativo).
- **Nas contas de venda** (ritmo, projeção, meta do dia), também conta como dia útil **o sábado ou feriado em que houve venda** (nunca o domingo). Os dias com venda só existem até hoje: a projeção não conta sábados que ainda vão ter venda.

### 1.3 Mês da tela, mês fechado e projeção de vendas

([visao_geral/projecao.py](../api/app/telas/visao_geral/projecao.py), [paineis/base.py](../api/app/telas/paineis/base.py))

- **Mês da tela:** o escolhido em `?mes=` ou, sem ele, o mais recente com venda.
- **Mês fechado:** anterior ao mês da última carga. Nele os números são do mês inteiro, sem projeção.

| Grandeza | Fórmula |
|---|---|
| `du_mes` | dias úteis do mês (com os sábados/feriados com venda) |
| `du_passados` | dias úteis do dia 1 até o último dia com venda |
| `du_restantes` | `du_mes − du_passados` (0 = mês fechado) |
| Ritmo | `vendido ÷ du_passados` |
| Projeção | `ritmo × du_mes` (mês fechado: o próprio vendido) |
| Diferença | `projeção − meta` |
| A realizar por dia útil | `(meta − vendido) ÷ du_restantes` (mês fechado: não há) |
| Meta até a data | `meta × du_passados ÷ du_mes` |

### 1.4 Títulos a receber e a pagar (modelo D+2)

([visao_geral/financeiro.py](../api/app/telas/visao_geral/financeiro.py)), usado pela Visão geral, Receber e pagar, Equipe comercial, Fluxo de caixa (projeção) e Compras.

- **Hoje:** a data da última carga.
- **Título em aberto numa data:** emitido até ela e sem pagamento até ela.
  - Pagamento antes de 1901 (data vazia gravada como 1899/1900) = sem pagamento.
  - Pagamento anterior à emissão (adiantamento) = pago (conta 0 dia no prazo).
  - Sem vencimento, vale a emissão.
  - O valor em aberto é o do **título inteiro** (a baixa parcial fica de fora).
- **Modelo D+2** (como no Power BI da PJ): o pagamento feito no vencimento pode levar 2 dias úteis para compensar.
  - **A vencer:** vencimento a partir da data.
  - **Vencido:** vencimento + 2 dias úteis até a data.
  - **Em compensação:** entre os dois (fora dos dois cartões, dentro da carteira).
- **Faixas de atraso:** dias corridos desde o vencimento.
- **Mediana paga por mês:** a mediana dos até 6 meses fechados anteriores com pagamento (pela data de pagamento). É a referência do a pagar desde 09/12/2026 (um mês atípico não puxa a referência).
- **Média recebida por mês:** a média dos até 6 meses fechados anteriores com recebimento.
- **Inadimplência:** vencido ÷ carteira em aberto.
- **Prazo médio** (de recebimento ou de pagamento): dias da emissão ao pagamento, ponderados pelo valor.

### 1.5 Plano de contas gerencial da LANN

([plano.py](../api/app/telas/plano.py), `cfg.plano_conta`)

- **Id_Descritivo** em 3 níveis: `140` (grupo, nível 1), `140.01` (nível 2), `140.01.01` (nível 3). Normalização: `"110.03;14"` → `110.03.14`; sem separador, 3 + 2 + resto (`"1400101"` → `140.01.01`).
- **Em que demonstrativo entra:** DRE = competência **CO** ou **CO/CA**; fluxo de caixa = **CA** ou **CO/CA**. Conta fora do plano não entra.
- **Fator:** +1 soma no resultado, −1 subtrai (as redutoras de custo têm +1). O realizado já vem com o sinal do lançamento; o fator dá o sinal do **orçado**, que o DW grava sem sinal.
- Sem plano cadastrado: toda conta dos grupos da DRE entra, com o sinal do grupo.

Grupos da DRE (nível 1):

| Grupo | Nome | Grupo | Nome |
|---|---|---|---|
| 100 | Receita bruta | 160 | Receitas financeiras |
| 110 | Deduções da receita | 170 | Despesas financeiras |
| 120 | Custos (120.01 = CMV) | 180 | Despesas não operacionais |
| 130 | Despesas variáveis | 190 | Receitas não operacionais |
| 140 | Despesas fixas (140.01 = folha) | 200 | Impostos sobre o resultado |
| 150 | Depreciação e amortização | 210 | Participações dos sócios |

Subtotais (cada grupo somado em valor absoluto na Visão geral; com o sinal no painel Resultado):

```
Receita líquida          = 100 − 110
Lucro bruto              = Receita líquida − 120
Margem de contribuição   = Lucro bruto − 130
EBITDA                   = Margem de contribuição − 140
Resultado antes do IR    = EBITDA − 150 + 160 − 170 − 180 + 190
Lucro líquido            = Resultado antes do IR − 200
Lucro líquido final      = Lucro líquido − 210
Ponto de equilíbrio      = Despesas fixas ÷ (Margem de contribuição ÷ Receita líquida)
Margem de segurança      = (Receita líquida − Ponto de equilíbrio) ÷ Receita líquida
```

Sem margem de contribuição positiva, não há ponto de equilíbrio: o cartão traz o aviso ("A margem de contribuição de … foi negativa: não há ponto de equilíbrio.") em vez de sumir.

### 1.6 Arredondamento e textos

- O status é decidido **sobre o número que aparece** (arredondado meio para cima, ROUND_HALF_UP), para a cor nunca discordar do número.
- Percentuais que precisam somar 100 (participação, saúde do estoque, faixas de prazo) usam o método dos **maiores restos**.
- O valor principal vai como número com unidade (`brl`, `pct`, `pp`, `dias`, `vezes`, `qtd`); só os números no meio de frases saem formatados em pt-BR.

---

## 2. Farol: faixas padrão dos indicadores

([farol/parametro.py](../api/app/farol/parametro.py), [farol/status.py](../api/app/farol/status.py))

Cada indicador tem faixas padrão no código, que o cliente pode trocar em `cfg.parametro_cliente` com a chave `farol.<indicador>` (`atencao`, `critico`, `maior_melhor`, `min`, `max`, `meta`, `referencia`, `atencao_alem`). Vale o parâmetro vigente na data de referência; parâmetro inválido vai para o log e usa o padrão.

**Classificação** (`maior_melhor = true`): valor ≥ atenção → saudável; crítico ≤ valor < atenção → atenção; valor < crítico → crítico. Com `maior_melhor = false`, espelhado. **O valor exatamente no limite fica na faixa melhor.**

**Farol relativo** (`deslocado()`): os limites ficam em p.p. ou dias de distância da referência (orçado ou média), e são levados para a base. Ex.: CMV com base 84% → atenção a partir de 84,3, crítico a partir de 85,5.

| Indicador | Unidade | Atenção | Crítico | Maior é melhor | Escala | Onde |
|---|---|---|---|---|---|---|
| `vendas_meta` | % da meta | < 100 | < 90 | sim | 80 a 110 | Vendas, Equipe, VG |
| `clientes_compraram` | % da referência | < 100 | < 90 | sim | 80 a 110 | VG Vendas |
| `ticket_pedido` | % da referência | < 100 | < 95 | sim | 85 a 115 | VG Vendas |
| `produtos_cliente` | % da referência | < 100 | < 90 | sim | 70 a 110 | VG Vendas |
| `cmv_ebitda` | % do EBITDA médio (relativo) | > 0 | > 10 | não | −30 a +30 | VG Custos |
| `cmv` | p.p. (relativo) | > +0,3 | > +1,5 | não | −4 a +6 | VG Custos (sem EBITDA) |
| `margem_ebitda` | p.p. (relativo) | < −0,5 | < −2,5 | sim | −5 a +2 | VG Resultado |
| `despesas_variaveis` | p.p. (relativo) | > 0 | > +0,6 | não | −2,4 a +2,6 | VG Resultado |
| `despesas_fixas` | p.p. (relativo) | > 0 | > +0,6 | não | −2,4 a +2,6 | sem uso desde 15/12/2026 |
| `folha_receita` | p.p. (relativo) | > +0,3 | > +1,1 | não | −1,9 a +2,1 | VG Resultado |
| `margem_seguranca` | % da receita líquida | < 10 | < 0 | sim | −20 a 50 (meta 20) | Resultado |
| `inadimplencia` | p.p. acima da média (relativo) | > 0 | > 2 | não | −6 a +4 | VG Financeiro, Receber e pagar |
| `prazo_recebimento` | dias (relativo) | > 0 | > 5 | não | −13 a +17 | Receber e pagar |
| `prazo_pagamento` | dias (relativo) | < 0 | < −6 | sim | −16 a +14 | Receber e pagar |
| `turnover` | % em 12 meses | > 15 | > 30 | não | 0 a 60 (meta 10) | Pessoas |
| `pagar_lancado` | % da mediana paga | < 80 | < 50 | sim | 0 a 120 | VG Financeiro, FIN-04 |

**Velocímetro** (desde 15/12/2026): 4 faixas, simétricas em torno da meta: crítico › atenção › saudável › atenção pequena na ponta (espelhadas quando menor é melhor). Do lado bom **nunca é crítico**: longe demais da meta do lado bom vira atenção. O limite do lado bom (`limite_alem`) é a ponta do arco menos meia largura da faixa de atenção do lado ruim; se cair antes do espelho do limite de atenção, vale o limite antigo. `atencao_alem` no parâmetro passa por cima. Ex.: vendas contra a meta (atenção 100, crítico 90, escala 80 a 110): arco de 80 a 120, atenção acima de 115.

**Indicadores contra referência** ([contra_referencia.py](../api/app/telas/visao_geral/contra_referencia.py)): a referência é a meta cadastrada (`referencia` em `farol.<chave>`) ou, sem ela, a **média dos até 6 meses anteriores com dado**. O valor de um conjunto de meses é razão de totais (soma ÷ soma, nunca média de médias); sem denominador, a média mensal do numerador.

**Indicadores relativos** ([relativo.py](../api/app/telas/visao_geral/relativo.py)): com orçado no mês, a referência é o orçado (no acumulado do ano, a razão dos totais orçados dos meses com orçado); sem orçado, a média dos até 6 meses anteriores com dado.

---

## 3. Regras do padrão visual M3.8

([regras_m38.py](../api/app/telas/regras_m38.py)) Limites provisórios do mockup, comuns a vários painéis. Os textos "Como o status é dado:" ficam no mesmo lugar.

| Regra | Conta | Saudável | Atenção | Crítico |
|---|---|---|---|---|
| **Contra a meta / orçado / média** (`status_contra`) | desvio % = (valor ÷ ref − 1) × 100, no lado ruim | melhor ou até 2% pior | 2% a 10% pior | mais de 10% pior |
| **Margem** (`status_margem`) | p.p. contra o orçado | até 0,3 p.p. pior | 0,3 a 1,5 p.p. | mais de 1,5 p.p. |
| **A pagar lançado** | lançado 30 dias ÷ mediana paga | ≥ 90% | 50% a 90% | < 50% |
| **Inadimplência** | p.p. acima da média de 12 meses | até 0,5 p.p. | 0,5 a 2 p.p. | mais de 2 p.p. |
| **Prazo médio** | dias contra a média de 12 meses | melhor ou até 1 dia pior | 2 a 5 dias pior | mais de 5 dias pior |
| **Safra (inadimplência por mês de vencimento)** | célula contra a média na mesma idade | até a média | até 15% acima | mais de 15% acima |
| **Real × ideal** (estoque) | desvio % contra o ideal | de 10% abaixo a 15% acima | fora disso, ou zerado | — (sem vermelho) |
| **Variação de caixa / FCO** | sinal | igual ou sobe / gera | — | cai / consome |

Outras constantes: **supermeta = meta × 1,10**; **barras e colunas contra referência nunca ficam vermelhas** (o crítico vira laranja, `sem_vermelho`).

**Listas compridas** (16/12/2026): as tabelas e os gráficos com um item por cliente, produto, vendedor, rota, veículo, cargo, setor ou motivo vêm com todos os itens, do maior (ou mais urgente) para o menor, e o front mostra os 10 primeiros, com o botão para ver o resto. O status, as notas e as leituras seguem a regra de cada tela, nas seções abaixo. As faixas fixas ("Tempo sem comprar", "Tempo de casa") ficam sem o corte.

---

## 4. VG-01 Visão geral

([visao_geral/](../api/app/telas/visao_geral/)) Cinco seções montadas em paralelo, cada uma com o seu mês:

| Seção | Mês sem `?mes` | Com `?mes` |
|---|---|---|
| Vendas e Custos | o da última venda | o escolhido (fora da janela das tabelas de vendas, sai do resumo mensal e o dia a dia vira o total do mês) |
| Resultado | o último mês **fechado** com receita | o escolhido, se fechado; senão o último fechado |
| Financeiro | a posição na data do snapshot | o último dia do mês (no mês do snapshot, a data dele) |
| Estoque e Compras | hoje (sem mês) | hoje (sem mês) |

### 4.1 Vendas

- **Faturado:** soma do valor das vendas. **Meta:** soma de `f_metas` na competência do mês.
- **Clientes:** códigos distintos. **Pedidos:** documentos distintos. **Ticket:** faturado ÷ pedidos. **Produtos por cliente:** pares cliente × produto distintos ÷ clientes.
- O topo e o cartão `vgx-andamento` usam **o mesmo cálculo do painel Vendas** (`calculo_do_mes`, ver [seção 5](#5-com-01-vendas)). Fora da janela das tabelas, ficam os KPIs da seção, convertidos.
- **KPIs:** sem meta, só o faturado. O status do faturado compara com a meta proporcional aos dias úteis passados; o do "A realizar", o ritmo atual com o ritmo necessário. Meta batida: "A realizar" = 0 com "meta atingida". Mês fechado: sem "A realizar" e a projeção é o faturado.
- **Velocímetro "Vendas contra a meta":** faturado ÷ meta em %, no mês (com a projeção, se o mês está aberto) e no acumulado do ano (meses com faturado e meta, realizado). Farol `vendas_meta`. Não sai sem meta no mês ou com menos de 2 meses de histórico.
- **"Clientes que compraram", "Ticket por pedido" e "Produtos por cliente":** contra a meta cadastrada ou a média dos 6 meses anteriores ([seção 2](#2-farol-faixas-padrão-dos-indicadores)).

### 4.2 Custos

- **Custo** = custo total da linha de venda (não o unitário); **CMV** = custo ÷ faturado, em %.
- **Abertura** pelo papel "abertura": no DW padrão, o ramo do cliente; na PJ, o grupo do produto. O nome nos textos vem de `custos.abertura`.
- **Referência:** o CMV dos até 6 meses anteriores (soma do custo ÷ soma do faturado). Não há orçado por ramo.
- **Farol (desde 15/12/2026):** a variação do CMV contra a referência é convertida em variação do **EBITDA médio dos 12 meses antes do mês** (EBITDA da DRE em % do faturado, soma ÷ soma). 1 p.p. de CMV pesa `100 ÷ margem EBITDA %` do EBITDA (EBITDA de 5,5% → ~18%). Limites em `farol.cmv_ebitda`: atenção acima da referência, crítico acima de 10% do EBITDA (na PJ, crítico a partir de +0,55 p.p. de CMV). **Sem EBITDA médio positivo**, a regra antiga em p.p. (`farol.cmv`: +0,3 atenção, +1,5 crítico).
- **Velocímetros:** as N linhas de maior custo no mês, mais "Outros (K linhas)" com o resto (inclusive o ramo vazio). N vem do seletor "Linhas de custo" (salvo por cliente): 1 a 7 ou **automático = o menor número de linhas que soma 80% do custo do mês, no máximo 7**.
- **Cartões:** CMV do mês, margem bruta, lucro bruto e **efeito no lucro** = diferença de CMV contra a referência × faturado projetado em dias úteis.

### 4.3 Resultado

- **Realizado:**
  - **Com lançamentos agrupados** (`f_lancamentos_agrupados_*`, a view da DRE do cliente): só deles. Se na janela não houver linha, ou só linhas zeradas (a carga deles falhou ou não rodou), vale a regra abaixo; a mesma condição (`sem_agrupados`) no painel Resultado (FIN-02), desde 16/12/2026 (auditoria, OV-12).
  - **Sem eles:** lançamentos (`f_lancamentos_*`: Tipo E soma, S subtrai) + vendas (faturado em 100.01 e custo em 120.01, do resumo mensal) + devoluções (`f_devolucao_*`, na emissão, em 110.02) + despesas do contas a pagar (`f_despesas_*`, na emissão, grupo pelo de-para `cfg.conta_dre`; valor da DRE = −valor, como no Power BI: estorno abate o grupo).
- Só contas com competência CO ou CO/CA no plano; contas em `dre.contas_fora` saem (realizado e orçado; código de nível 1 ou 2 tira tudo dentro dele).
- **Inadimplência provisionada:** com `dre.inadimplencia` (`{"taxa": 0.4}`), cada mês ganha `taxa × receita bruta` na conta 110.01.02 (PDD).
- **Orçado:** `f_orcamento_*` (menos o comercial e o de ticket). Cada conta pelo valor absoluto da soma do mês, na direção do fator do plano. **Cenário:** `orcamento.cenario` (opcional) ou o primeiro na ordem Base, Orçado, Meta e os outros em ordem alfabética.
- **Referência dos velocímetros:** o orçado do mês ou, sem ele, a média dos 6 meses anteriores (relativo).
- **Velocímetros:** margem EBITDA, despesas variáveis (grupo 130, desde 15/12/2026 no lugar das fixas) e folha (140.01), em % da receita líquida.
- **Cartões:** EBITDA e lucro líquido do mês, ponto de equilíbrio e margem de segurança ([1.5](#15-plano-de-contas-gerencial-da-lann)).
- Não sai sem tabela de lançamentos (só com vendas, o EBITDA seria o faturado).

### 4.4 Financeiro

Regras de títulos da [seção 1.4](#14-títulos-a-receber-e-a-pagar-modelo-d2).

- **KPIs:** saldo em conta hoje (pelo fluxo de caixa: saldo cadastrado + caixa até o último dia com caixa), a receber 30 dias (vencimento de hoje a hoje + 30), a pagar 30 dias (com quanto isso é da mediana paga) e a pagar vencido.
- **Caixa nos próximos 7, 15 e 30 dias** (cascata `vgx-janelas`, a mesma de Receber e pagar):
  - Só o lançado: `fim = saldo + a receber − a pagar`.
  - Com a projeção: `vendas novas = máx(0, média recebida × N/30 − a receber da janela)`; `falta lançar = máx(0, mediana paga × N/30 − a pagar da janela)`; `fim = saldo + a receber + novas − a pagar − falta`.
  - Status com saldo: fim < 0 crítico; abaixo do caixa mínimo atenção; senão saudável. Sem saldo, o fim é a sobra/falta da janela: ≥ 0 saudável, < 0 atenção. O status de cada modo é o pior das janelas.
- **Contas a pagar lançadas:** lançado 30 dias ÷ mediana paga por mês, em % (`farol.pagar_lancado`: < 50 crítico, 50 a 80 atenção, ≥ 80 saudável), no total e por grupo de pagamento (`cfg.conta_dre.grupo_pagamento`: Fornecedores, Custos fixos/despesas/impostos, Dívida, Capex; capex sem status). Conta sem grupo fica fora do cartão (por isso o % pode diferir do KPI, que soma tudo).
- **Cobertura de caixa:** `saldo ÷ (mediana paga ÷ 30)`, em dias, contra a média dos últimos 12 meses. A partir da média saudável; a partir de 75% dela atenção; abaixo crítico. Saiu da tela no padrão M3.8.
- **Inadimplência:** vencido ÷ carteira hoje, por faixa de atraso, contra a média do fim dos 12 meses fechados (`farol.inadimplencia`, em p.p.).

### 4.5 Estoque (só com unidade da Distribuidora)

Os números do painel Estoque ([seção 13](#13-est-01-estoque)): os 4 destaques; real × ideal por seção (as 5 com mais estoque e "Outros"); saúde em dois grupos do Power BI (em excesso = excesso + parado; abaixo do ideal = inclui o zerado), em valor e produtos, com % que somam 100.

### 4.6 Compras (só com unidade da Distribuidora)

Resumo do painel Compras ([seção 14](#14-cmp-01-compras)), horizonte padrão e sem simulação.

- Régua das compras do mês: a **mediana mensal dos meses fechados (até 12)**, enquanto não há orçamento de compras.
- **Projeção do mês corrente:** comprado até a data + mediana × (dias corridos que faltam ÷ dias do mês).
- **Produtos mais urgentes:** zerados primeiro, depois os de menos dias de venda; crítico o zerado ou abaixo de metade do mínimo, atenção o abaixo do mínimo.

---

## 5. COM-01 Vendas

([paineis/vendas.py](../api/app/telas/paineis/vendas.py)) Filtros: `canal` (do cadastro do vendedor) e `linha` (grupo do produto).

- **Vendido:** soma do valor. **Pedidos:** distintos. **Clientes:** distintos. **Margem bruta:** `1 − custo ÷ valor`.
- **Projeção:** vendido ÷ dias úteis passados × dias úteis do mês ([1.3](#13-mês-da-tela-mês-fechado-e-projeção-de-vendas)).
- **Meta:** sem filtro, a soma de todas as linhas de `f_metas`; com filtro de canal, a dos vendedores do canal. **Com filtro de linha não há meta** (a meta não é aberta por linha): saem os cartões contra a meta e os que comparam linhas, e o topo compara com a média dos últimos 12 meses.

### Meta do dia (manual 13.8)

1. **Peso de cada dia da semana** = venda média nos dias úteis daquele dia da semana ÷ venda média por dia útil, nos **3 meses antes** do mês da tela (sem venda, peso 1).
2. Multiplicadores: **× 1,12 no dia seguinte a feriado** e **× 1,06 nos 2 últimos dias úteis do mês**.
3. A meta do mês é repartida pelos dias úteis proporcionalmente a esses pesos.
4. **Nova meta do dia** (dias que faltam) = meta do dia × (o que falta ÷ meta dos dias que faltam), nunca abaixo da meta do dia.
5. A projeção e o "para bater a meta" do acumulado andam com esses pesos. **Supermeta** = meta × 1,10.

### Cartões

| Cartão | Regra |
|---|---|
| `vd-andamento` | Acumulado dia a dia contra a meta e a supermeta acumuladas pela meta do dia; projeção e "para bater a meta" a partir de hoje |
| `vd-ritmo` | Dias que passaram contra a meta do dia; os que faltam na nova meta do dia |
| `vd-fatores` | Faturamento = clientes × pedidos por cliente × ticket por pedido, na projeção, contra a meta. Meta de clientes = `NDeClientes` da meta; meta de pedidos por cliente (sem fonte) = média dos 12 meses fechados; meta do ticket fecha a conta (meta ÷ clientes ÷ pedidos por cliente) |
| Clientes no fim do mês | clientes de hoje × (clientes do mês anterior ÷ os que ele tinha no mesmo número de dias úteis). O "mesmo ponto" do mês anterior conta sábados/feriados com venda |
| `vd-outros-meses` | Nos 12 meses anteriores com meta, no mesmo ponto (7º dia útil ou dia 12 corrido): vendido até o ponto contra a meta até a data, e o resto do mês contra o que precisava (meta − vendido até o ponto) |
| `vd-linhas` | Receita, participação e margem de cada linha no mês contra os 3 meses anteriores |
| `vd-canais` | Projeção do canal (vendido pelos vendedores dele, no ritmo do mês) contra a soma das metas desses vendedores |
| `vd-doze-meses` | Os 12 meses fechados e o da tela (na projeção), contra a meta e a meta de clientes |
| `vd-participacao` | As 6 maiores linhas dos 12 meses fechados e "Outros", em % inteiros que somam 100 (maiores restos) |

Status do topo: `status_contra` (2% / 10%) contra a meta ou, sem ela, a média de 12 meses. Sem fonte: meta de volume e meta de pedidos (Pedidos e Pedidos por cliente comparam com a média de 12 meses).

---

## 6. COM-02 Equipe comercial

([paineis/equipe.py](../api/app/telas/paineis/equipe.py)) Filtros: `canal` e `supervisor`. Mostra nomes (exige dado nominal).

- **Equipe:** vendedores com meta no mês, **menos os códigos que são canal** (`equipe.fora_da_equipe`: `{"codigos": [...], "canais": [...]}`, sem diferença de acento e caixa). Eles saem de toda a tela, inclusive da meta e da projeção da equipe; continuam no total da empresa e nos Canais da Vendas.
- **Projeção do vendedor:** o vendido dele no ritmo do mês. **Atingimento** = projeção ÷ meta. Farol `vendas_meta`.
- **Histórico mensal:** as tabelas de vendas nos meses que elas têm e, antes, o resumo mensal (`faturado_vendedor`).
- **Rampa:**
  - Primeiro mês com venda de cada vendedor vem do resumo (sem ele, não há rampa nem "novo").
  - **Novo:** até o 6º mês de casa. Quem já vendia no primeiro mês do histórico não é novo nem entra na curva.
  - **Curva esperada:** média do atingimento, mês a mês, nos 6 primeiros meses de casa dos **5 vendedores atuais com maior atingimento médio nos 6 meses fechados anteriores** (só quem tem os 6 primeiros meses com meta; mínimo de 2 na conta).
  - No mapa de calor, o novo é comparado com a curva no mês de casa dele (em vez de 100%).
- **Em queda:** atingimento menor que o do mês anterior por **3 meses seguidos** ou mais.
- **Clientes atendidos:** distintos; clientes no fim do mês como na Vendas.
- **Vencido na carteira:** títulos a receber do vendedor em aberto e vencidos na posição (D+2). **Prazo de recebimento:** emissão → pagamento, ponderado pelo valor, nos títulos pagos no mês e nos 2 anteriores. Sem farol nos dois.
- **Indicadores por vendedor:** média diária da meta (meta ÷ dias úteis do mês) contra a real (vendido ÷ dias úteis passados), com `contra_referencia` (≥ 100% saudável; 90% a 100% atenção; < 90% crítico).
- Mapa de calor: 6 meses. Tendência do topo: 6 meses.

Fora, por enquanto: Mix (meta e real) e "clientes em risco".

---

## 7. COM-03 Clientes e pedidos

([paineis/clientes.py](../api/app/telas/paineis/clientes.py)) Não depende de saber quem é o cliente; sem filtros.

- **Pedido** = pedido distinto (cupom ou ordem de serviço, conforme a fonte; no contrato da API o campo continua `atendimentos`). **Ticket** = vendido ÷ pedidos. **Itens por pedido** = pares pedido × produto distintos ÷ pedidos. **Valor por item** = vendido ÷ itens.
- **Topo:** contra a **média dos 12 meses fechados anteriores** (não há orçado de pedidos nem de ticket), com `status_contra` (2% / 10%). Pedidos do mês aberto: projeção no ritmo dos dias úteis. Por dia útil: pedidos ÷ dias úteis passados.
- **Dia da semana:** pedidos por dia de operação (datas daquele dia da semana fora dos feriados) nos **3 meses fechados anteriores** contra a média dos 3 antes deles: **igual ou acima** saudável (azul); **abaixo** atenção (amarelo), sem folga. A cor segue a variação arredondada a 1 casa, a que aparece. Dia sem venda nos 3 meses de antes: sem variação nem status. A leitura cita os 2 dias que mais perderam pedidos por dia e conta os outros em queda.
- **Faixas de ticket** (3 meses fechados): ticket médio × ½, × 1 e × 2, arredondados a 2 algarismos (R$ 2.975 → 1.500, 3.000 e 6.000). O parâmetro `clientes.faixas_valor` (`{"limites": [500, 2000, 5000, 10000]}`) troca essas faixas.
- **Curva ABC de produtos** (12 meses fechados): **A até 80%** da receita acumulada, **B até 95%**, C o resto. Margem = vendido − custo (só itens com custo).
- **Alertas nos itens:** na A, margem abaixo de **27%**; na C, sem venda há mais de **90 dias**. "vs 3 meses": 3 meses fechados contra os 3 antes.

Sem fonte: orçado de pedidos e ticket; a curva de cada item 3 meses atrás (sem "mudou" e sem o alerta "caiu da A").

---

## 8. COM-04 Carteira de clientes

([paineis/carteira.py](../api/app/telas/paineis/carteira.py)) Só Distribuidora, nominal. Filtro: `retencao` (safra ou ativos). Só contam as vendas com código do cliente.

- **Referência:** a data da carga; com `mes` fechado, o último dia dele. "12 meses" = (um ano antes, referência]; "3 meses" = (três meses antes, referência].
- **Clientes da análise:** os que compraram nos 12 meses.
- **Ativo:** comprou nos últimos **90 dias**. **Saiu:** completou 90 dias sem comprar (no dia da última compra + 90). **Entrou:** comprou sem ter comprado nos 90 dias antes (o mart só tem 13 meses: "entrou" é novo ou voltou). Só contam os meses fechados que começam 90 dias depois da primeira venda lida.

### Matriz RFV

- **Notas de 1 a 5** em recência (dias desde a última compra), frequência (pedidos distintos em 12 meses; sem pedido, dias com compra) e valor (12 meses), **pela posição**: `nota = 1 + 5 × (quantos estão pior) ÷ total`, no máximo 5 (os 20% melhores levam 5; empate leva a mesma nota).
- **Frequência e valor** juntam pela média das duas notas (o meio arredonda para cima).
- **Segmento** pela grade (linha = nota F+V, de 5 em cima a 1 embaixo; coluna = recência, de 1 à esquerda a 5 à direita):

| F+V \ R | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| **5** | Não posso perdê-los | Não posso perdê-los | Leais | Campeões | Campeões |
| **4** | Em risco | Em risco | Leais | Leais | Campeões |
| **3** | Em risco | Precisam de atenção | Precisam de atenção | Potenciais | Potenciais |
| **2** | Hibernando | Hibernando | Precisam de atenção | Potenciais | Novos |
| **1** | Perdidos | Hibernando | Hibernando | Novos | Novos |

### Demais cálculos

| Item | Regra |
|---|---|
| Ciclo | média dos intervalos entre os dias de compra em 12 meses = (última − primeira) ÷ (dias de compra − 1), só com **3 dias de compra ou mais** |
| Compra média por mês | comprado em 12 meses ÷ meses entre a primeira e a última compra (1 a 12) |
| Clientes sem comprar | com ciclo, sem comprar há **2× o ciclo** ou mais e ainda ativos; "Ligar hoje" a partir de **3×**. Ordem: ligar hoje, depois maior compra média |
| Vendedor | o do cadastro do cliente; vazio, o da última venda |
| Inatividade | clientes por dias sem comprar (31–60, 61–90, 91–180, mais de 180) e a soma das compras médias deles |
| Retenção (safra) | safra = mês em que o cliente entrou (as 8 últimas); Mk = comprou no k-ésimo mês depois. Contra a média das safras na mesma idade: na média ou acima azul; até **4 pontos** abaixo âmbar; mais, vermelho |
| Retenção (ativos) | % das safras ativas no fim do k-ésimo mês (M3 a M8): metade mais antiga das safras contra a mais recente |
| Presença por cidade | participação de cada cidade nas vendas dos últimos 3 meses contra os 3 anteriores; todas, da maior venda recente para a menor |
| Curva ABC de clientes | **A até 70%** da venda de 12 meses (com o que passa dos 70%), **B até 90%**, C o resto. "A cada N dias" = mediana dos ciclos da curva |
| Devoluções | 3 meses, por cliente: devolvido ÷ compras do cliente nos mesmos 3 meses (âmbar a partir de **2%**, vermelho a partir de **5%**) |

**Topo:** ativos hoje contra o fim do mês anterior (menos = atenção); valiosos em risco (Em risco + Não posso perdê-los; crítico com algum); Campeões; Hibernando ou perdidos (neutros). **Sinais dos cartões:** sem comprar (crítico com alguém para ligar hoje); entraram e saíram (saldo negativo no último mês atenção; 3 meses seguidos crítico); retenção em Ativos (safras recentes abaixo das antigas no 3º mês, atenção).

---

## 9. FIN-02 Resultado (DRE)

([paineis/resultado.py](../api/app/telas/paineis/resultado.py)) Filtros: `visao` (mes, ano, projecao), `cenario`, `comparar` (orcado ou mes-anterior).

A DRE é a da seção Resultado da Visão geral ([4.3](#43-resultado)), aberta pelo plano em 3 níveis. Diferença: aqui **o grupo entra com o sinal** (um estorno maior que a despesa deixa o grupo do outro lado); na VG, em valor absoluto.

### Período

- **mes:** o último mês fechado com receita.
- **ano:** de janeiro até esse mês.
- **projecao:** só no mês da última carga, com o mês aberto no fim:
  - grupos **100 a 130** (receita, deduções, custos, variáveis): no ritmo dos dias úteis até a véspera da carga (`× dias úteis do mês ÷ dias úteis passados`);
  - os outros: **o maior entre o lançado e a média dos 3 meses fechados anteriores** (despesa fixa é lançada aos poucos).

### Comparação

- **orcado** (padrão): o orçado do período; sem orçado em algum mês, o do mês anterior, com aviso.
- **mes-anterior:** o mês antes; no acumulado, o mesmo período do ano anterior.

### Farol das linhas

| Linha | Conta | Saudável | Atenção |
|---|---|---|---|
| Receitas (100, 160, 190) e Receita líquida | realizado ÷ comparação | ≥ 100% | ≥ 97% |
| Custos e despesas | peso na receita líquida contra o da comparação | até 1% acima | até 5% acima |
| Outros subtotais | margem sobre a receita líquida contra a da comparação | até −0,2 p.p. | até −1,2 p.p. |

Conta com valor e sem comparação: atenção. **Análise vertical** sobre a receita bruta; o CMV (120.01) sobre receita bruta − devoluções (110.02). Diferença com |dif. %| ≥ 3 ganha fundo; diferença em R$ ganha cor a partir de R$ 500.

### Cartões

- **Destaques:** receita líquida, EBITDA e lucro líquido (antes do grupo 210).
- **Apoios:** margem bruta e de contribuição (sobre a receita líquida), ponto de equilíbrio, margem de segurança (`farol.margem_seguranca`: < 10% atenção, < 0 crítico) e as contas de nível 2 com maior desvio.
- **Resultado 12 meses:** receita bruta, custos, margem de contribuição, despesas fixas, EBITDA e lucro líquido contra o orçado; barra vermelha no mês **2% pior** que o orçado.
- **Tendência de 6 meses:** grupos 110, 120, 130 e o EBITDA em % da receita bruta de cada mês; as outras linhas em reais.
- **Tabela financeira** (12 meses): fundo contra a média do indicador com **3% de tolerância**.
- A DRE gerencial abre até o nível 3 e começa no nível 2.

---

## 10. FIN-03 Receber e pagar

([paineis/receber_pagar.py](../api/app/telas/paineis/receber_pagar.py)) Nominal. Regras de títulos da [seção 1.4](#14-títulos-a-receber-e-a-pagar-modelo-d2). Filtros: `vendedor` (só se os títulos a receber têm vendedor; muda todo o lado a receber, e o a pagar não muda) e `atraso` (só com unidade da Distribuidora somada; muda só "Quem cobrar": até 30, 31 a 90, mais de 90 dias, pelo título vencido mais antigo do cliente).

- **Posição:** data da última carga; com `mes` fechado, o último dia dele.
- **KPIs:** a receber e a pagar em 30 dias; **inadimplência** contra a média do fim dos 12 meses fechados (`farol.inadimplencia`); a pagar em % da mediana paga dos 6 meses fechados (`farol.pagar_lancado`).
- **Cascata** (`rp-cascata`): a mesma da VG; o a pagar completa até a mediana paga e o a receber até a média recebida. Não sai com filtro de vendedor.
- **Janelas 7, 15 e 30 dias:** a receber, a pagar e a sobra; alerta "Dado incompleto" com o a pagar de 30 dias fora do saudável de `pagar_lancado`.
- **Carteira por idade:** 5 faixas (1–15, 16–30, 31–60, 61–90, mais de 90); no a receber, o que está em compensação tem faixa própria; os 6 maiores saldos.
- **Prazo médio** de recebimento e de pagamento (da emissão à liquidação, pesado pelo valor) do mês aberto, contra a média de 12 meses (`farol.prazo_recebimento` / `prazo_pagamento`, em dias). Sem título liquidado no mês aberto, vale o do último mês fechado. Zero dia (liquidação à vista) é prazo, não falta de dado: não troca pelo mês anterior (auditoria de 16/12/2026, OV-02).
- **Módulo Distribuidora** (só com unidade da Distribuidora somada): os cartões `rp-modulo`, `rp-cobrar` (Quem cobrar) e `rp-limite` (limite de crédito).
- **Quem cobrar:** todos os clientes com vencido (na faixa do filtro `atraso`), do maior vencido para o menor; o front mostra os 10 primeiros, e a leitura soma esses 10.
  - **Chance de receber** = parte do valor dos títulos com vencimento entre 12 meses e 30 dias atrás paga até 30 dias depois do vencimento: **Alta ≥ 90%**, **Média ≥ 70%**, Baixa abaixo; sem título no período, "sem histórico".
  - **Parou de comprar:** nenhum título emitido nos últimos 60 dias.
  - Fundo do atraso: até 30 dias saudável, até 60 atenção, acima crítico.
- **A pagar por semana:** as 4 semanas a partir de hoje (só o lançado) contra a média paga por semana (`média mensal × 12 ÷ 52`): acima, atenção; acima de **130%**, crítico.
- **Inadimplência por safra** (mês de vencimento, 6 meses fechados): % ainda em aberto 15, 30, 60 e 90 dias depois do vencimento, só quando o prazo já passou. Fundo pela média da coluna: acima atenção; **15% acima** crítico.
- **Série de 12 meses:** idade dos vencidos e inadimplência no fim de cada mês fechado (D+2 no fim do mês), e os prazos médios.
- **Limite de crédito:** só com limite > 0 no cadastro; clientes com o total em aberto (todos os vendedores) acima do limite, todos, do maior excesso para o menor (o front mostra os 10 primeiros).
- **Ciclo de caixa** (`rp-ciclo`): dinheiro preso em dias = estoque + prazo de recebimento − prazo de pagamento, com os prazos da regra acima (ex.: sem estoque, 0 dia para receber e 24 para pagar dão −24). O trecho do estoque (a cobertura média do Estoque, a de hoje para todos os meses, porque o DW não guarda o estoque de antes) só entra com unidade da Distribuidora. Sem fonte de trânsito.

Fora: saldo bancário próprio, PDD.

---

## 11. FIN-04 Fluxo de caixa e projeção de 60 dias

### 11.1 Realizado (DFC)

([paineis/fluxo_caixa.py](../api/app/telas/paineis/fluxo_caixa.py)) Fonte `f_fluxo_*` (PJ: a 645 do Winthor + borderô aberto por título): data de compensação, valor com o sinal do caixa, Id_Descritivo e conta do ERP.

- **Classificação pelo plano:** conta com classe FCO, FCF ou FCI entra na seção dela, como entrada (fator +1) ou saída (−1), aberta pelos níveis do plano. Sem Id_Descritivo, fora do plano ou sem classe: **"Sem classificação"**, que entra na variação e no saldo (o saldo bate com o banco) e é citada no rodapé.
- `FILTRO_COMPETENCIA` **desligado** desde 06/11/2026: a competência não conta (ligado, as contas só CO ficariam fora do fluxo).
- **Saldo:** o saldo no início do dia D = o saldo cadastrado mais recente até D (`cfg.saldo_inicial`; sem nenhum antes, o primeiro depois, para trás) + o caixa entre os dois. Mês sem caixa fica sem saldo. Sem saldo cadastrado, só o movimento, com aviso.
- **Variação do caixa** = FCO + FCF + FCI (+ sem classificação).
- **Período (`visao`):** mes (tabela e gráfico com 6 meses); ano (de janeiro até ele, com coluna do acumulado); historico ("Desde …", só quando o caixa começa antes de janeiro do ano; gráfico com 12 meses).
- **Comparação:** o mês anterior; no acumulado, o mesmo período do ano anterior (se houver caixa em todos os meses dele).
- **Status:** saldo final crítico se negativo; geração operacional (FCO) crítica se negativa; variação crítica se negativa, saudável se não.

### 11.2 Projeção de 60 dias (regras aprovadas em 09/11/2026)

([paineis/projecao.py](../api/app/telas/paineis/projecao.py), [paineis/provisoes.py](../api/app/telas/paineis/provisoes.py))

- **Partida:** saldo final da DFC no último dia com caixa (**D0**). Horizonte de D0+1 a D0+60. `mes` e `visao` não mudam a projeção. Títulos carregados mais de 3 dias úteis depois de D0: nota.
- **Lançado** (títulos em aberto em D0):
  - **a receber:** no vencimento + 2 dias úteis; o que está em compensação em D0+1; o vencido além do D+2 fica fora;
  - **a pagar:** no vencimento, levado ao próximo dia útil; o vencido em D0+1. Grupo de provisão pela conta do ERP no de-para.
- **Grupos de provisão** (pelo Id_Descritivo):

| Grupo | Contas |
|---|---|
| recebimentos | entradas de FCO (fator +1); títulos a receber, todos |
| fornecedores | 120 |
| folha | 140.01 |
| impostos | 110.03 e 200 |
| despesas-fixas | 140 (menos 140.01) |
| despesas-variaveis | 130 |
| emprestimos | 170 e 400 |
| investimentos | saídas de FCI (420); **começa desligado** |

  Sem grupo (sem provisão): 110.01, 110.02, 150, 160, 180, 190, 210, 410 e "Sem classificação".
- **Média do grupo:** média mensal dos N meses fechados com caixa antes do mês de D0+1 (`ultimo-mes`, `3-meses`, **`6-meses` (padrão)**, `12-meses`), pelo realizado da DFC. O valor do mês é o lado do grupo (mês em que o grupo mais recebeu do que pagou conta zero).
- **Janelas:** J1 = D0+1 a D0+30; J2 = D0+31 a D0+60. Em cada uma: `provisão = máx(0, média − lançado do grupo na janela)`.
- **Valor personalizado V:** `J1 = V`; `J2 = máx(0, V + lançado J1 − lançado J2)`.
- **Distribuição nos dias:** pelo perfil do dia do mês do grupo nos meses da média (29, 30 e 31 caem no último dia do mês que não os tem), levado ao próximo dia útil; com menos de 3 meses de histórico, por igual nos dias úteis da janela.
- **Saldo do dia:** anterior + entradas − saídas do lançado (e, na visão "provisões", as provisões).
- **Caixa mínimo:** `financeiro.caixa_minimo`; sem ele, sem linha de referência, e as cores só olham o zero.
- **Cor do saldo** (cada ponto da linha, em `statusPontos`, e o "Menor saldo" da semana): **zero ou menos** crítico; abaixo do caixa mínimo atenção; no mínimo ou acima saudável. Sem saldo inicial, a linha parte de zero e vai sem cor.
- **Pago contra lançado:** o pago dos títulos a pagar nos até 6 meses fechados contra o lançado de J1 e J2 (`farol.pagar_lancado`).
- **Escolhas salvas** valem para todos os usuários do cliente, por escopo de unidades (`todas`, o id da unidade, ou `u<resumo dos ids>`).

---

## 12. PES-01 Pessoas

([paineis/pessoas.py](../api/app/telas/paineis/pessoas.py)) Folha `f_folha_*`: uma linha por pessoa, mês e lançamento. A pessoa é o md5 do nome normalizado (o nome nem sai do banco, exceto na rota de nomes de "Cargos e salários").

- **Colaborador:** nome distinto (sem acento, caixa e espaços) com lançamento no mês. Setor e cargo são os do mês.
- **Folha com encargos:** todos os lançamentos do mês. **Salário:** SALÁRIO. **Ajuda de custo:** ALIMENTAÇÃO e TRANSPORTE. O resto (FGTS, INSS, 13º, férias, plano, premiação) só no total.
- **Mês da tela:** o escolhido ou, sem folha nele, o último com folha antes. Janela de 12 meses.
- **Admissão:** primeiro mês do nome na folha. **Desligamento:** primeiro mês com folha depois do último mês do nome (quem some e volta não sai). O primeiro mês da folha fica fora dessas contas.
- **Turnover do mês** = desligamentos ÷ colaboradores do mês. **Do período** = desligamentos ÷ média de colaboradores (`farol.turnover`: até 15% em 12 meses saudável, até 30% atenção; proporcional com menos de 12 meses). Setor com média de menos de 3 pessoas fica fora do turnover por setor.
- **Tempo de casa:** meses do primeiro mês na folha até o mês da tela; quem já estava no começo da folha cai em "Mais de …". Com menos de 1 ano: até **20%** saudável, até **35%** atenção.
- **Faturamento por colaborador** = faturado (resumo mensal) ÷ colaboradores, contra o primeiro mês da janela: alta saudável; queda até 5% atenção; mais, crítico.
- **Produtividade por setor:** só o Comercial, faturado ÷ pessoas do setor, contra a média dos 6 meses anteriores (mesmo farol).

Fora: orçado da folha, entregas, toneladas, títulos processados, despesa administrativa sobre a receita.

---

## 13. EST-01 Estoque

([paineis/estoque.py](../api/app/telas/paineis/estoque.py)) Só Distribuidora; retrato do dia (sem mês). **Regras do Power BI da PJ** desde 15/12/2026. Filtros: `secao`, `classe` (BCG) e `lista` (tudo, excesso ou parados).

| Grandeza | Regra |
|---|---|
| Estoque a custo | quantidade de hoje (somada entre filiais; negativo = 0) × custo unitário do cadastro (ou o `custo_unitario` da fonte de estoque) |
| Venda por dia | custo vendido nos **últimos 60 dias** ÷ dias de **segunda a sábado** desses 60 dias (sem descontar feriado, como o Calendário do BI) |
| Ideal | venda por dia × **dias ideais (padrão 10)**; parâmetro `estoque.dias_ideais` (`{"padrao": 10, "secoes": {"<seção>": 8}}`) |
| Cobertura | estoque ÷ venda por dia |
| Cobertura média | Σ estoque ÷ Σ venda por dia |

- **Faixas da saúde** (prioridade): **parado** (com estoque e sem venda há 90 dias ou mais), **zerado**, **abaixo do ideal** (crítico), **excesso** (no ideal ou acima). Sem estoque e sem venda em 60 dias: fora da saúde.
- **Matriz BCG** (por família, todas as famílias vendidas em 12 meses):
  - x = quantidade vendida por mês (12 meses ÷ 12); y = margem unitária = (valor − custo) ÷ quantidade.
  - Cortes: quantidade média por família (Σ quantidade ÷ 12 ÷ famílias) e margem unitária geral (Σ margem ÷ Σ quantidade). Na média ou acima vai para cima/direita.
  - Estrela (alto volume, alta margem): repor. Vaca leiteira (alto volume, margem baixa): proteger a margem. Interrogação (pouco volume, margem alta): testar ou sair. Abacaxi (pouco volume, margem baixa): liquidar. O produto herda o quadrante da família; família sem venda em 12 meses = Abacaxi.
- **Principais produtos:** curva A do faturamento de 12 meses (até 80%, com o que passa), no máximo 40 (para as listas e o real × ideal).
- **Real × ideal:** saudável de 10% abaixo a 15% acima do ideal; fora disso, zerado ou sem venda, atenção (sem vermelho).
- **Topo:**
  - valor em estoque (neutro);
  - **acima do ideal** = Σ (real − ideal) dos produtos em excesso + parados inteiros: crítico acima de **20%** do estoque, atenção acima de **10%**;
  - abaixo do ideal (zerados e abaixo): atenção com algum;
  - cobertura média: saudável de 10% abaixo a 15% acima do ideal ponderado.
- **Críticos:** os principais zerados ou abaixo do ideal; zerados primeiro, depois a menor cobertura.
- **Dinheiro preso:** principais em excesso (real − ideal) e parados (o estoque inteiro), do maior para o menor.
- **O que fazer:** alerta com Abacaxi acima de 20% do estoque, ou Estrela com algum produto abaixo do ideal.
- **Quilos:** só quando o cadastro diz que o produto é vendido a peso (`en_unidade` = KG).

Em trânsito: sem fonte no DW ("—").

---

## 14. CMP-01 Compras

([paineis/compras.py](../api/app/telas/paineis/compras.py)) Só Distribuidora; retrato do dia da carga. Filtros: `horizonte` (7, **15**, 30 dias) e `simular` (−10%, Atual, +10%, +20%).

- **Valor da linha de compra:** o papel `valor` ou quantidade × custo unitário.
- **Sugestão** (produtos vendidos nos 3 meses):

  ```
  venda por dia (3 meses) = custo vendido nos 3 meses ÷ dias da janela
  sugestão = máx(0, venda por dia × fator da simulação × (entrega + horizonte) − estoque − em trânsito)
  ```

  Entrega: `compras.dias_entrega` (`{"padrao": 2, "fornecedores": {"<código>": 3}}`; padrão **2 dias**).
- **Mínimo:** o ideal do Estoque (venda por dia de 60 dias × 10). **Dias de venda** = estoque ÷ essa venda por dia (sem venda em 60 dias, pela de 3 meses). Abaixo do mínimo: estoque < mínimo.
- **Em trânsito:** linhas de compra sem recebimento, emitidas nos últimos **60 dias** (sem o papel recebimento, sem trânsito).
- **Fornecedor principal:** o de maior compra do produto em 12 meses. **Prazo do fornecedor:** vencimento − emissão, ponderado pelo valor, em 12 meses (produto sem compra: o prazo médio de todas).
- **Vencimento do pedido:** dia do pedido (o dia seguinte à carga) + prazo, levado ao próximo dia útil, e entra no saldo projetado (o do Fluxo de caixa, visão "lançados + provisões").
- **Aviso de caixa:** o menor saldo dos 60 dias com os pagamentos contra o caixa mínimo (`financeiro.caixa_minimo`; sem ele, zero): abaixo crítico; até **20% acima** atenção; mais saudável. "No aperto": vencimento num dia com saldo abaixo da régua + 20%.
- **Compras mês a mês:** pedidos emitidos no mês, a custo, contra a **mediana dos meses fechados (até 12; mínimo 3)**. Coluna acima da mediana em laranja. No topo "Comprado": atenção acima da mediana, crítico **mais de 10%** acima.
- **Prazo de pagamento** (topo): contra o prazo dos clientes: pagar no mesmo prazo ou depois, saudável; antes, atenção.
- **Concentração:** compras de 12 meses por fornecedor; corte onde o acumulado chega a **80%**.
- **Onde negociar prazo:** todos os fornecedores (do maior para o menor) contra o prazo de recebimento dos clientes (títulos pagos em 3 meses, ponderado pelo valor). "+10 dias liberam" = compras por mês ÷ 30 × 10.

---

## 15. CMP-02 Compra × preço

([paineis/compra_preco.py](../api/app/telas/paineis/compra_preco.py)) Só Distribuidora; retrato até a carga. Filtro: `recorte` (todas, uma seção ou um item).

- **Meses:** do mês de um ano antes ao mês da carga (13 pontos). "Em 12 meses" = mês da carga contra o mesmo mês de um ano antes; "3 meses" = contra o terceiro mês antes. Sem item comparável no mês da carga (começo do mês), tudo recua para o mês anterior.
- **Preço e custo médios** de um item: valor ÷ quantidade e custo ÷ quantidade. **Toda quantidade conta como kg** (pendente: o cadastro ainda não diz a unidade).
- **Mesma cesta** (seção ou empresa): **Laspeyres** com as quantidades do primeiro mês, só com os itens vendidos no primeiro mês e no mês do ponto.

  ```
  alta do preço (%) = (Σ qtd_primeiro_mês × preço_mês ÷ Σ venda_primeiro_mês − 1) × 100
  alta do custo (%) = (Σ qtd_primeiro_mês × custo_unitário_mês ÷ Σ custo_primeiro_mês − 1) × 100
  ```

  A margem da faixa de baixo é a margem bruta de todos os itens do recorte no mês.
- **Item da lista:** vendido no primeiro mês e no mês da carga. **Efeito na margem** = (margem de hoje − margem de um ano antes) × venda média por mês dos 3 meses fechados. Até 50 linhas, do que mais perdeu.
- **Seletor:** todas as seções e todo item com preço de venda em algum dos 13 meses, com a seção e a família (`en_grupo`) ao lado. Item sem preço no primeiro mês ou no mês da carga: a série que existe, sem variação nem status, e o texto de que falta base para os 12 meses.
- **Curva A:** itens que fazem 80% da venda de 12 meses. A chave do seletor conta as opções dele.
- **Fornecedores:** alta do custo de compra = custo unitário médio dos 2 primeiros meses contra o dos 2 últimos, item a item, ponderada pelo valor recente. **Repasse** = alta do preço de venda dos mesmos itens ÷ alta do custo: < **55%** vermelho; até **90%** âmbar; mais azul.
- **Margem-alvo:** a margem média dos 12 meses fechados da seção. **Preço para o alvo** = custo ÷ (1 − alvo); custo para o alvo = o caminho inverso com o preço de hoje.
- **Topo:** margem do mês contra a média de 12 meses (até 2 p.p. abaixo atenção; mais, crítico); altas do custo (neutra) e do preço na mesma cesta (o repasse pinta o preço); itens que perderam margem (crítico com algum).
- **Devoluções:** 3 meses, por produto (com o motivo de maior valor), contra a venda do produto nos mesmos 3 meses (âmbar a partir de 2%, vermelho a partir de 5%). Todos os produtos, do maior valor para o menor; o status e o rodapé da tabela de produtos olham só os 10 primeiros, os que o front mostra antes do "Ver mais".

---

## 16. LOG-01 Logística

([paineis/logistica.py](../api/app/telas/paineis/logistica.py)) Só Distribuidora, nominal. Regras provisórias L-01 a L-05. Filtros: `rota`, `veiculo`, `motorista`, `cidade` (recortam as entregas; custo e cascata são sempre da empresa inteira) e `devolucao`.

- **Janela:** entregas que chegaram nos **últimos 30 dias** até a carga; "média 3 meses" = média das 3 janelas de 30 dias antes. Entrega = pedido; viagem = carga.
- **Sem entrega nesses 30 dias:** a janela, as 3 anteriores e os 12 meses do prazo terminam na **última chegada até a carga**, e a tela diz o período com o ano ("as últimas entregas disponíveis"). Vale para as unidades pedidas; os filtros da tela não mudam a janela. Os custos continuam pela data da carga.
- **Prazo:** dias úteis do pedido até a chegada (feriados nacionais e do cliente). **No prazo: até D+1.** Faixas: mesmo dia, D+1, D+2, D+3 ou mais. Separação = pedido → saída; estrada = saída → chegada.
- **Ocupação** de uma viagem = peso da carga ÷ capacidade do caminhão; do caminhão, da rota e da frota, a média das viagens. 80 a 100% bom uso; abaixo, espaço sobrando; acima de 100%, sobrecarga.
- **Farol:** prazo saudável a partir de **90%** no prazo, crítico abaixo de **80%**; ocupação saudável de **80% a 100%**, crítica abaixo de **60%** ou acima de 100%. A rota fica com o pior. Em barras e células, o crítico vira laranja.
- **Custo logístico do mês:** contas **130.03** da DRE (combustível, diária de motorista, manutenção, frete, pneus, seguro, pedágio…) + folha dos setores de logística (nome do setor com "logistic", "entrega", "expedic", "transport", "frota" ou "motorist"), sobre a receita bruta da DRE. Mês: o último fechado com receita bruta. Referência: média de 12 meses; acima, atenção. Grupos: pessoal (130.03.02, .11, .12), fretes (.04), seguro (.08), veículos (o resto) e a folha.
- **Margem da carga:** faturado − custo das vendas dos pedidos que chegaram no mês do custo; a cascata tira dela cada grupo do custo logístico (da empresa inteira). Ela e o custo por entrega só saem se as entregas cobrem o mês do custo inteiro (com a janela ancorada antes do fim dele, não saem).

Sem os cartões de devolução (a fonte não diz o motivo nem liga a devolução à entrega).

---

## 17. Parâmetros do cliente que mudam as contas

Todos em `cfg.parametro_cliente`, com vigência (`vigente_de`): vale o mais recente até a data de referência.

| Chave | Exemplo | Efeito |
|---|---|---|
| `farol.<indicador>` | `{"atencao": 100, "critico": 90, "referencia": 1120}` | Troca as faixas do farol e/ou a meta fixa ([seção 2](#2-farol-faixas-padrão-dos-indicadores)) |
| `orcamento.cenario` | `{"cenario": "Meta"}` | Cenário do orçado (VG e padrão do Resultado) |
| `dre.inadimplencia` | `{"taxa": 0.4}` | Provisão de inadimplência (% da receita bruta) em 110.01.02 |
| `dre.contas_fora` | `{"contas": ["120.03.22"]}` | Contas tiradas da DRE (realizado e orçado) |
| `custos.abertura` | — | Nome da abertura do CMV nos textos |
| `equipe.fora_da_equipe` | `{"codigos": ["900"], "canais": ["E-COMMERCE"]}` | Vendedores que são canal saem da Equipe |
| `clientes.faixas_valor` | `{"limites": [500, 2000, 5000, 10000]}` | Faixas de ticket fixas no COM-03 |
| `estoque.dias_ideais` | `{"padrao": 10, "secoes": {"X": 8}}` | Dias do estoque ideal (e do mínimo do Compras) |
| `compras.dias_entrega` | `{"padrao": 2, "fornecedores": {"123": 3}}` | Dias de entrega na sugestão de compra |
| `financeiro.caixa_minimo` | número | Caixa mínimo (Financeiro da VG, projeção, aviso de caixa do Compras) |
| `preferencia.linhas-custo` | `"auto"` ou `"1"`–`"7"` | Velocímetros de custo na VG (gravado pela tela) |
| `preferencia.provisao.<escopo>.*` | — | Período e grupos das provisões do FIN-04 (gravado pela tela) |
