"""COM-01 — Vendas, no padrão visual M3.8 (mockup M3.6.4, cartões `vd-*`). REGRAS
PROVISÓRIAS: confirmar com o negócio (ver TODO.md); os limites estão em app.telas.regras_m38.

Fontes e mês: ver base.py. Filtros: canal (do cadastro do vendedor; a venda entra pelo
vendedor dela) e linha (papel linha das vendas; PJ: it_grupo). Com filtro de linha não há
meta (a meta não é aberta por linha): saem os cartões contra a meta e os que comparam as
linhas entre si; o topo compara com a média dos últimos 12 meses.

- vendido: soma do valor; pedidos: pedidos distintos; clientes: clientes distintos;
  margem bruta: 1 − custo ÷ valor;
- dias úteis: segunda a sexta fora dos feriados e os dias com venda (menos domingo), como em
  base.MesPainel; projeção = vendido ÷ dias úteis passados × dias úteis do mês;
- meta do dia (manual 13.8): a meta do mês repartida pelos dias úteis com o peso de cada dia
  da semana (venda média do dia da semana ÷ venda média por dia útil, nos 3 meses antes do
  mês da tela), × 1,12 no dia seguinte a feriado e × 1,06 nos dois últimos dias úteis do mês.
  Nova meta do dia (dias que faltam): a meta do dia × (o que falta ÷ a meta dos dias que
  faltam), nunca abaixo da meta do dia. A projeção e o "para bater a meta" do acumulado
  andam com esses pesos;
- supermeta: sem fonte; a meta × 1,10 (regras_m38.SUPERMETA);
- fatores: faturamento = clientes × pedidos por cliente × ticket por pedido, na projeção,
  contra a meta. A meta de clientes é a NDeClientes; a de pedidos por cliente, sem fonte, é
  a média dos 12 meses fechados; a do ticket fecha a conta (meta ÷ clientes ÷ pedidos por
  cliente). Clientes no fim do mês: os de hoje × (clientes do mês anterior ÷ os que ele
  tinha no mesmo número de dias úteis);
- os outros meses no mesmo ponto: o 7º dia útil (dias úteis) ou o dia 12 (corridos) de cada
  um dos 12 meses anteriores com meta: vendido até o ponto contra a meta até a data, e o
  resto do mês contra o que precisava (meta − vendido até o ponto);
- linhas de produto: receita, participação e margem do mês contra os 3 meses anteriores;
- canais: projeção do canal (vendido pelos vendedores do canal, no ritmo do mês) contra a
  soma das metas desses vendedores;
- 12 meses: os 12 fechados e o da tela (na projeção), contra a meta e a de clientes;
- participação: as 6 maiores linhas dos 12 meses fechados e "Outros", em % inteiros que
  somam 100 (maior resto).

Sem fonte (o cartão ou a visão não sai): a meta de volume (a visão Volume do andamento) e a
meta de pedidos (Pedidos e Pedidos por cliente comparam com a média de 12 meses).
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from functools import cached_property
from typing import Any

from psycopg import sql

from app.core.db import Conexao
from app.seguranca.acesso import ContextoConsolidado
from app.telas.calendario import feriados, ultimo_dia_do_mes, util
from app.telas.contrato import Status
from app.telas.moldura import UltimaCarga
from app.telas.padrao import ItemVgx
from app.telas.paineis.base import (
    Consulta,
    Conteudo,
    Fontes,
    MesPainel,
    Metas,
    Opcoes,
    Tipo,
    Vendedor,
    escolher,
    fontes,
    ler_inicio,
    mes_painel,
    meses_antes,
    opcoes,
    palpite_do_mes,
    parametros,
    rotulo,
    selecao,
    slug,
    tem_papel,
    um_por_codigo,
    vendas_sql,
)
from app.telas.paineis.contrato import Cartao
from app.telas.paineis.contrato_vendas import (
    AcumuladoMes,
    BlocoClientesDoze,
    BlocoVendasDoze,
    CanalVenda,
    CartaoVdAndamento,
    CartaoVdCanais,
    CartaoVdDozeMeses,
    CartaoVdFatores,
    CartaoVdLinhas,
    CartaoVdOutrosMeses,
    CartaoVdParticipacao,
    CartaoVdRitmo,
    ColunasFatores,
    DiaCorrido,
    DiaUtil,
    FatorMeta,
    LegendaAndamentoVd,
    LegendaCanais,
    LegendaCurtaAndamento,
    LegendaDoze,
    LegendaOutrosMeses,
    LegendaRitmo,
    LinhaClientesDoze,
    LinhaProdutoVd,
    MarcaRegua,
    MediaRitmo,
    MesDoze,
    MesNoPonto,
    ModoOutrosMeses,
    ReguaMes,
    RotulosAcumuladoMes,
    RotulosRitmo,
    SerieParticipacao,
    TotalFatores,
    TrechoRegua,
    VisaoAndamento,
)
from app.telas.paineis.formato import CEM, SEMANA, SEMANA_NOME, brl, nome_mes, pct, q, qtd
from app.telas.regras_m38 import (
    DIAS_FIM_DO_MES,
    MESES_PESO,
    PESO_FIM_DO_MES,
    PESO_POS_FERIADO,
    REGRA_MARGEM,
    REGRA_META,
    REGRA_ORCADO,
    SUPERMETA,
    arredondado,
    desvio_pct,
    pos_feriado,
    status_contra,
    status_margem,
)
from app.telas.visao_geral.contra_referencia import rotulo_eixo
from app.telas.visao_geral.contrato import (
    DetalheDia,
    ItensDetalhe,
    NomesTendencia,
    NumeroDetalhe,
    ProgressoVgx,
    Tendencia,
    Trecho,
    TrechoProgresso,
    Valor,
)
from app.telas.visao_geral.contrato import MarcaProgresso as MarcaBarra
from app.telas.visao_geral.texto import moeda, moeda_cheia, numero
from app.telas.visao_geral.vendas import filtro_empresa, mes_menos

MESES_HISTORICO = 12
MESES_LINHAS = 3
MESES_TENDENCIA = 6
# séries do gráfico de participação, com "Outros"
LINHAS_NO_GRAFICO = 6
PRODUTOS_DO_DIA = 5
ZERO = Decimal(0)
UM = Decimal(1)
MENOS = "−"


# ---------- dados ----------


@dataclass(frozen=True)
class MesVendas:
    valor: Decimal
    custo: Decimal
    quantidade: Decimal
    pedidos: int
    clientes: int


@dataclass(frozen=True)
class DiaVendas:
    valor: Decimal
    custo: Decimal = ZERO
    quantidade: Decimal = ZERO
    # distintos no dia (somados no mês, contam o pedido de dois dias duas vezes: raro)
    pedidos: int = 0
    clientes: int = 0


@dataclass(frozen=True)
class ProdutoDoDia:
    nome: str
    quantidade: Decimal
    valor: Decimal


@dataclass
class DadosVendas:
    # dia → venda do dia, nos 13 meses (os 12 anteriores e o da tela)
    dias: dict[date, DiaVendas] = field(default_factory=dict)
    meses: dict[date, MesVendas] = field(default_factory=dict)
    # (mês, linha) → (valor, custo); sem o filtro de linha
    linhas: dict[tuple[date, str], tuple[Decimal, Decimal]] = field(default_factory=dict)
    # vendedor → vendido no mês da tela
    por_vendedor: dict[str | None, Decimal] = field(default_factory=dict)
    # dia → clientes que compraram pela primeira vez no mês anterior nesse dia
    novos_anterior: dict[date, int] = field(default_factory=dict)
    # dia do mês da tela → os produtos que mais venderam, do maior para o menor
    produtos: dict[date, list[ProdutoDoDia]] = field(default_factory=dict)

    def vendido(self, de: date, ate: date) -> Decimal:
        """Soma do valor de `de` a `ate` (inclusive)."""
        return sum((d.valor for dia, d in self.dias.items() if de <= dia <= ate), ZERO)

    def pedidos(self, de: date, ate: date) -> int:
        return sum(d.pedidos for dia, d in self.dias.items() if de <= dia <= ate)


def ler_dados(
    conn: Conexao,
    ctx: ContextoConsolidado,
    f: Fontes,
    mes: date,
    vendedores: list[str] | None,
    linhas: list[str] | None,
) -> DadosVendas:
    """`consulta_dados` numa ida, já lida."""
    q_, p = consulta_dados(ctx, f, mes, vendedores, linhas)
    return dados_das_linhas(conn.execute(q_, p).fetchall(), mes)


def _nomes_produtos(f: Fontes, ctx: ContextoConsolidado) -> sql.Composable:
    if not f.produtos:
        return sql.SQL("select null::text as codigo, null::text as nome where false")
    campos: Mapping[str, tuple[str, Tipo]] = {
        "codigo": ("codigo", "texto"),
        "nome": ("nome", "texto"),
    }
    return um_por_codigo(selecao(f.produtos, campos, filtro_empresa(ctx)), "nome")


def consulta_dados(
    ctx: ContextoConsolidado,
    f: Fontes,
    mes: date,
    vendedores: list[str] | None,
    linhas: list[str] | None,
) -> Consulta:
    """Uma consulta: as linhas de venda do período (13 meses) lidas uma vez (CTE
    materializada) e as seis agregações da tela."""
    return (
        sql.SQL(
            """
            with v as materialized (
                select * from ({vendas}) t
                 where dia >= %(de)s and dia < %(ate)s
                   and (%(vendedores)s::text[] is null or vendedor = any(%(vendedores)s))
            ),
            f as (select * from v where %(linhas)s::text[] is null or linha = any(%(linhas)s)),
            n as ({nomes})
            select 'dia' as parte, dia as data, null::text as chave,
                   sum(valor) as valor, sum(custo) as custo, sum(quantidade) as quantidade,
                   count(distinct pedido) as pedidos, count(distinct cliente) as clientes
              from f group by dia
            union all
            select 'mes', date_trunc('month', dia)::date, null,
                   sum(valor), sum(custo), sum(quantidade),
                   count(distinct pedido), count(distinct cliente)
              from f group by 2
            union all
            select 'linha', date_trunc('month', dia)::date, linha,
                   sum(valor), sum(custo), null, null, null
              from v where linha is not null group by 2, 3
            union all
            select 'vendedor', null, vendedor, sum(valor), null, null, null, null
              from f where dia >= %(mes)s group by 3
            union all
            select 'novos', primeiro, null, null, null, null, null, count(*)
              from (select cliente, min(dia) as primeiro
                      from f
                     where dia >= %(anterior)s and dia < %(mes)s and cliente is not null
                     group by cliente) c
             group by primeiro
            union all
            select 'produto', dia, nome, valor, null, quantidade, posicao, null
              from (select f.dia, coalesce(max(n.nome), f.produto) as nome,
                           sum(f.valor) as valor, sum(f.quantidade) as quantidade,
                           row_number() over (
                               partition by f.dia order by sum(f.valor) desc
                           ) as posicao
                      from f left join n on n.codigo = f.produto
                     where f.dia >= %(mes)s and f.produto is not null
                     group by f.dia, f.produto) p
             where posicao <= %(produtos)s
            """
        ).format(vendas=vendas_sql(ctx, f), nomes=_nomes_produtos(f, ctx)),
        parametros(
            ctx,
            de=mes_menos(mes, MESES_HISTORICO),
            ate=ultimo_dia_do_mes(mes) + timedelta(days=1),
            mes=mes,
            anterior=mes_menos(mes, 1),
            vendedores=vendedores,
            linhas=linhas,
            produtos=PRODUTOS_DO_DIA,
        ),
    )


def dados_das_linhas(rows: Iterable[Mapping[str, Any]], mes: date) -> DadosVendas:
    d = DadosVendas()
    produtos: dict[date, list[tuple[int, ProdutoDoDia]]] = {}
    for r in rows:
        valor = r["valor"] or ZERO
        parte = r["parte"]
        if parte == "dia":
            d.dias[r["data"]] = DiaVendas(
                valor,
                r["custo"] or ZERO,
                r["quantidade"] or ZERO,
                r["pedidos"] or 0,
                r["clientes"] or 0,
            )
        elif parte == "mes":
            d.meses[r["data"]] = MesVendas(
                valor, r["custo"] or ZERO, r["quantidade"] or ZERO, r["pedidos"], r["clientes"]
            )
        elif parte == "linha":
            d.linhas[(r["data"], r["chave"])] = (valor, r["custo"] or ZERO)
        elif parte == "vendedor":
            d.por_vendedor[r["chave"]] = valor
        elif parte == "novos":
            d.novos_anterior[r["data"]] = r["clientes"]
        else:
            produtos.setdefault(r["data"], []).append(
                (
                    r["pedidos"],
                    ProdutoDoDia(str(r["chave"]), r["quantidade"] or ZERO, valor),
                )
            )
    d.produtos = {
        dia: [p for _, p in sorted(ps, key=lambda x: x[0])] for dia, ps in produtos.items()
    }
    return d


# ---------- montagem ----------


def montar(
    ctx: ContextoConsolidado,
    escolhido: date | None,
    carga: UltimaCarga,
    pedidos: Mapping[str, str | None],
    a_decidir: bool = False,
) -> Conteudo:
    conn = ctx.sessao.conn
    f = fontes(conn, ctx)
    # sem filtro de canal nem de linha, a consulta principal só depende do mês: vai na ida do
    # panorama com o mês provável, e só se relê se o panorama disser outro
    palpite = palpite_do_mes(escolhido, carga.data_snapshot)
    sem_filtro = pedidos.get("canal") is None and pedidos.get("linha") is None
    junto = (
        {"dados": consulta_dados(ctx, f, palpite, None, None)} if f.vendas and sem_filtro else None
    )
    inicio = ler_inicio(conn, ctx, f, escolhido, junto=junto)
    panorama, vendedores, metas = inicio.panorama, inicio.vendedores, inicio.metas

    canal_o: Opcoes | None = None
    if tem_papel(f.vendas, "vendedor") and any(v.canal for v in vendedores.values()):
        canal_o = opcoes("canal", "Canal", (v.canal for v in vendedores.values()))
    linha_o = opcoes("linha", "Linha", panorama.linhas, todas=True) if panorama.linhas else None
    filtros = [o.filtro for o in (canal_o, linha_o) if o is not None]
    canais = escolher(canal_o, pedidos.get("canal"))
    linhas = escolher(linha_o, pedidos.get("linha"))
    escolhidos = None if canais is None else [c for c, v in vendedores.items() if v.canal in canais]

    mes = panorama.mes
    fechado = mes is not None and mes < carga.data_snapshot.replace(day=1)
    if mes is None or panorama.ultimo_dia is None:
        # sem venda no mês (ainda, ou fora da janela das tabelas de vendas)
        return Conteudo(filtros=filtros)
    mp = mes_painel(conn, ctx, mes, panorama.ultimo_dia, fechado, panorama.dias_venda)
    if "dados" in inicio.junto and mes == palpite and escolhidos is None and linhas is None:
        dados = dados_das_linhas(inicio.junto["dados"], mes)
    else:
        dados = ler_dados(conn, ctx, f, mes, escolhidos, None if linhas is None else list(linhas))
    atual = dados.meses.get(mes)
    if atual is None or not atual.valor:
        return Conteudo(filtros=filtros)

    # sem meta com filtro de linha
    com_meta = linhas is None
    fer = frozenset(feriados(conn, ctx.cliente_id, mes_menos(mes, MESES_HISTORICO), mes))
    c = Calculo(
        mp=mp,
        atual=atual,
        dados=dados,
        metas=metas if com_meta else Metas(),
        escolhidos=escolhidos,
        feriados_historico=fer | mp.feriados,
    )
    clientes_fim: Decimal | None = None
    if com_meta and c.meta is not None and mp.aberto and atual.clientes:
        clientes_fim = clientes_no_fim(conn, ctx, mp, atual.clientes, dados.novos_anterior)
    elif com_meta and c.meta is not None:
        clientes_fim = Decimal(atual.clientes) if atual.clientes else None

    cartoes: list[Cartao | None] = [cartao_andamento(c)]
    fatores = cartao_fatores(c, clientes_fim) if com_meta else None
    cartoes += lado_a_lado(fatores, cartao_ritmo(c))
    cartoes.append(cartao_outros_meses(c))
    tabela_linhas = cartao_linhas(dados, mes) if com_meta else None
    canais_c = (
        cartao_canais(c, c.metas, vendedores, escolhidos)
        if tem_papel(f.vendas, "vendedor")
        else None
    )
    cartoes += lado_a_lado(tabela_linhas, canais_c)
    cartoes.append(cartao_doze_meses(c, clientes_fim))
    if com_meta:
        cartoes.append(cartao_participacao(dados, mes))

    return Conteudo(
        filtros=filtros,
        destaques=destaques(c),
        apoios=apoios(c),
        cartoes=[x for x in cartoes if x is not None],
    )


def calculo_do_mes(ctx: ContextoConsolidado, mes: date, fechado: bool) -> "Calculo | None":
    """O cálculo do painel para o mês, sem filtros (a seção Vendas da Visão geral usa os
    mesmos números do painel: o topo e o andamento). Uma ida ao banco (o panorama, as metas
    e as vendas juntos); None sem venda no mês."""
    conn = ctx.sessao.conn
    f = fontes(conn, ctx)
    if not f.vendas:
        return None
    inicio = ler_inicio(conn, ctx, f, mes, junto={"dados": consulta_dados(ctx, f, mes, None, None)})
    panorama = inicio.panorama
    if panorama.mes != mes or panorama.ultimo_dia is None:
        return None
    mp = mes_painel(conn, ctx, mes, panorama.ultimo_dia, fechado, panorama.dias_venda)
    dados = dados_das_linhas(inicio.junto["dados"], mes)
    atual = dados.meses.get(mes)
    if atual is None or not atual.valor:
        return None
    fer = frozenset(feriados(conn, ctx.cliente_id, mes_menos(mes, MESES_HISTORICO), mes))
    return Calculo(
        mp=mp,
        atual=atual,
        dados=dados,
        metas=inicio.metas,
        escolhidos=None,
        feriados_historico=fer | mp.feriados,
    )


def lado_a_lado(a: Cartao | None, b: Cartao | None) -> list[Cartao | None]:
    """Dois cartões da mesma fileira; se um falta, o outro ocupa a linha inteira."""
    if a is None and b is None:
        return []
    if a is None or b is None:
        unico = a if a is not None else b
        return [unico.model_copy(update={"largura": 12})] if unico is not None else []
    return [a, b]


# ---------- calendário e meta do dia ----------


def uteis_do_mes(mes: date, e_util: Callable[[date], bool]) -> list[date]:
    fim = ultimo_dia_do_mes(mes)
    dias, d = [], mes
    while d <= fim:
        if e_util(d):
            dias.append(d)
        d += timedelta(days=1)
    return dias


def pesos_da_semana(
    dias: Mapping[date, DiaVendas], meses: Sequence[date], e_util: Callable[[date], bool]
) -> dict[int, Decimal]:
    """Peso de cada dia da semana (0 = segunda): venda média nos dias úteis daquele dia da
    semana ÷ venda média por dia útil, nos `meses`. Sem venda, 1."""
    if not meses:
        return {}
    de, ate = meses[0], ultimo_dia_do_mes(meses[-1])
    por_dia: dict[int, list[Decimal]] = {}
    d = de
    while d <= ate:
        if e_util(d):
            v = dias.get(d)
            por_dia.setdefault(d.weekday(), []).append(v.valor if v else ZERO)
        d += timedelta(days=1)
    todos = [v for vs in por_dia.values() for v in vs]
    media = sum(todos, ZERO) / len(todos) if todos else ZERO
    if media <= 0:
        return {}
    return {w: (sum(vs, ZERO) / len(vs)) / media for w, vs in por_dia.items() if vs}


def metas_do_dia(
    meta: Decimal,
    uteis: Sequence[date],
    pesos: Mapping[int, Decimal],
    fer: frozenset[date],
) -> dict[date, Decimal]:
    """A meta do mês repartida pelos dias úteis (manual 13.8, provisório)."""
    if not uteis:
        return {}
    brutos: dict[date, Decimal] = {}
    ultimos = set(uteis[-DIAS_FIM_DO_MES:])
    for d in uteis:
        p = pesos.get(d.weekday(), UM) or UM
        if pos_feriado(d, fer):
            p *= PESO_POS_FERIADO
        if d in ultimos:
            p *= PESO_FIM_DO_MES
        brutos[d] = p
    total = sum(brutos.values(), ZERO)
    return {d: meta * p / total for d, p in brutos.items()}


def marca_do_dia(d: date, uteis: Sequence[date], fer: frozenset[date]) -> str | None:
    if pos_feriado(d, fer):
        return "pós-feriado"
    if d in uteis[-DIAS_FIM_DO_MES:]:
        return "fim do mês"
    return None


def ordinal(n: int) -> str:
    return f"{n}º"


def com_sinal_pct(d: Decimal, casas: int = 1) -> str:
    """+2,1%, −5,2% (U+2212)."""
    v = arredondado(d, casas)
    return (MENOS if v < 0 else "+") + numero(abs(v), casas) + "%"


def com_sinal_moeda(v: Decimal) -> str:
    return (MENOS if v < 0 else "+") + moeda(v)


def com_sinal_pp(d: Decimal) -> str:
    v = arredondado(d, 1)
    return (MENOS if v < 0 else "+") + numero(abs(v), 1) + " p.p."


def pct_inteiro(v: Decimal) -> str:
    return numero(arredondado(v, 0)) + "%"


def bateu(pct_meta: Decimal) -> Status:
    """Barras contra a meta: azul (bateu) ou laranja (abaixo), decidido sobre o percentual
    inteiro que aparece."""
    return "saudavel" if arredondado(pct_meta, 0) >= CEM else "atencao"


@dataclass(frozen=True)
class NoPonto:
    """Um mês no mesmo ponto do mês da tela."""

    mes: date
    ponto: date
    ate: Decimal
    meta_ate: Decimal | None
    total: Decimal
    meta: Decimal | None
    dias_resto: int
    pedidos_ate: int
    du_mes: int


@dataclass
class Calculo:
    mp: MesPainel
    atual: MesVendas
    dados: DadosVendas
    metas: Metas
    escolhidos: list[str] | None
    # feriados dos 13 meses
    feriados_historico: frozenset[date] = frozenset()

    # ----- o mês da tela -----

    @property
    def mes(self) -> date:
        return self.mp.mes

    @property
    def vendido(self) -> Decimal:
        return self.atual.valor

    @cached_property
    def meta(self) -> Decimal | None:
        return self.metas.de(self.mes, self.escolhidos)

    @cached_property
    def meta_clientes(self) -> Decimal | None:
        return self.metas.de(self.mes, self.escolhidos, clientes=True)

    @property
    def supermeta(self) -> Decimal | None:
        return None if self.meta is None else self.meta * SUPERMETA

    @property
    def projecao(self) -> Decimal:
        return self.mp.projetar(self.vendido)

    @property
    def ritmo(self) -> Decimal | None:
        return self.vendido / self.mp.du_passados if self.mp.du_passados else None

    @cached_property
    def dias_venda_historico(self) -> frozenset[date]:
        return (
            frozenset(d for d, v in self.dados.dias.items() if v.valor > 0 and d.weekday() != 6)
            | self.mp.dias_venda
        )

    def util(self, d: date) -> bool:
        if d >= mes_menos(self.mes, 1):
            return self.mp.util(d)
        return util(d, self.feriados_historico, self.dias_venda_historico)

    @cached_property
    def uteis(self) -> list[date]:
        return uteis_do_mes(self.mes, self.util)

    @cached_property
    def pesos(self) -> dict[int, Decimal]:
        return pesos_da_semana(self.dados.dias, meses_antes(self.mes, MESES_PESO), self.util)

    def metas_do_dia_de(self, mes: date, meta: Decimal) -> dict[date, Decimal]:
        return metas_do_dia(meta, uteis_do_mes(mes, self.util), self.pesos, self.feriados_historico)

    @cached_property
    def meta_dia(self) -> dict[date, Decimal]:
        return {} if self.meta is None else self.metas_do_dia_de(self.mes, self.meta)

    @cached_property
    def meta_ate_hoje(self) -> Decimal | None:
        if self.meta is None:
            return None
        return sum((m for d, m in self.meta_dia.items() if d <= self.mp.ultimo_dia), ZERO)

    @property
    def falta(self) -> Decimal:
        """O que falta vender para a meta (zero se já bateu)."""
        return max((self.meta or ZERO) - self.vendido, ZERO)

    @cached_property
    def fator_nova_meta(self) -> Decimal:
        """Quanto a meta dos dias que faltam sobe para dar conta do que falta (1: não
        baixa)."""
        restante = sum((m for d, m in self.meta_dia.items() if d > self.mp.ultimo_dia), ZERO)
        if restante <= 0:
            return UM
        return max(UM, self.falta / restante)

    @property
    def subiu(self) -> bool:
        return arredondado(self.fator_nova_meta, 4) > UM

    def nova_meta(self, d: date) -> Decimal:
        return self.meta_dia.get(d, ZERO) * self.fator_nova_meta

    @property
    def necessario(self) -> Decimal | None:
        """Nova meta média por dia útil que falta; None sem meta ou sem dia pela frente."""
        if self.meta is None or not self.mp.aberto:
            return None
        futuros = [d for d in self.uteis if d > self.mp.ultimo_dia]
        if not futuros:
            return None
        return sum((self.nova_meta(d) for d in futuros), ZERO) / len(futuros)

    # ----- os outros meses -----

    def no_ponto(self, mes: date, corridos: bool) -> NoPonto | None:
        """O mês `mes` cortado no mesmo ponto do mês da tela (o N-ésimo dia útil, ou o mesmo
        dia do mês)."""
        uteis = uteis_do_mes(mes, self.util)
        fim = ultimo_dia_do_mes(mes)
        if corridos:
            # o dia 29 a 31 cai no último dia do mês mais curto (antes, o replace dava erro)
            ponto = mes.replace(day=min(self.mp.ultimo_dia.day, fim.day))
        else:
            n = self.mp.du_passados
            if not n or len(uteis) < n:
                return None
            ponto = uteis[n - 1]
        meta = self.metas.de(mes, self.escolhidos)
        meta_ate = None
        if meta is not None:
            md = self.metas_do_dia_de(mes, meta)
            meta_ate = sum((v for d, v in md.items() if d <= ponto), ZERO)
        return NoPonto(
            mes=mes,
            ponto=ponto,
            ate=self.dados.vendido(mes, ponto),
            meta_ate=meta_ate,
            total=self.dados.vendido(mes, fim),
            meta=meta,
            dias_resto=sum(1 for d in uteis if d > ponto),
            pedidos_ate=self.dados.pedidos(mes, ponto),
            du_mes=len(uteis),
        )

    @cached_property
    def historico(self) -> list[date]:
        """Os 12 meses antes do da tela com venda."""
        return [
            m
            for m in meses_antes(self.mes, MESES_HISTORICO)
            if m in self.dados.meses and self.dados.meses[m].valor > 0
        ]

    def media(self, valores: Iterable[Decimal]) -> Decimal | None:
        vs = list(valores)
        return sum(vs, ZERO) / len(vs) if vs else None


# ---------- textos comuns ----------


def tendencia(
    meses: Sequence[date],
    real: Sequence[Decimal],
    referencia: Sequence[Decimal | None] | None,
    unidade: Any,
    casas: int,
    nome_real: str,
    nome_referencia: str | None,
) -> Tendencia:
    ref = None if referencia is None else [None if r is None else q(r, casas) for r in referencia]
    return Tendencia(
        rotulos=[rotulo_eixo(m) for m in meses],
        real=[q(v, casas) for v in real],
        referencia=ref if ref is None or any(r is not None for r in ref) else [],
        unidade=unidade,
        casas=casas,
        nomes=NomesTendencia(
            real=nome_real, referencia=nome_referencia if ref is not None else None
        ),
    )


def delta_texto(d: Decimal, casas: int = 1) -> str:
    """O desvio pronto; zero no arredondamento: "na meta"."""
    return "na meta" if arredondado(d, casas) == 0 else com_sinal_pct(d, casas)


def item_contra(
    rotulo_: str,
    valor: Valor,
    atual: Decimal,
    referencia: Decimal | None,
    curto: str,
    regra: str,
    explicacao: str,
    tend: Tendencia | None,
    maior_melhor: bool = True,
    tela_destino: str | None = None,
) -> ItemVgx:
    """Cartão pequeno contra uma referência (meta, orçado ou média): desvio em %, status pela
    regra de 2% e 10%."""
    if referencia is None or referencia <= 0:
        return ItemVgx(
            padrao="vgx",
            rotulo=rotulo_,
            valor=valor,
            curto=curto,
            explicacao=explicacao,
            tendencia=tend,
            tela_destino=tela_destino,
        )
    d = desvio_pct(atual, referencia)
    ruim = d < 0 if maior_melhor else d > 0
    return ItemVgx(
        padrao="vgx",
        rotulo=rotulo_,
        valor=valor,
        curto=curto,
        delta=delta_texto(d),
        delta_ruim=ruim if arredondado(d, 1) != 0 else False,
        status=status_contra(atual, referencia, maior_melhor),
        explicacao=explicacao,
        regra=regra,
        tendencia=tend,
        tela_destino=tela_destino,
    )


# ---------- topo ----------


def destaques(c: Calculo) -> list[ItemVgx]:
    mp, mes = c.mp, c.mes
    nome = nome_mes(mes)
    hoje = f"{mp.ultimo_dia:%d/%m}"
    n = mp.du_passados
    itens: list[ItemVgx] = []

    # vendido até hoje, contra a meta até hoje (ou a média dos meses no mesmo ponto)
    passados = c.historico[-(MESES_TENDENCIA - 1) :]
    pontos = {m: c.no_ponto(m, False) for m in c.historico} if mp.aberto else {}
    if mp.aberto:
        hist = [p for p in pontos.values() if p is not None]
        media_ate = c.media(p.ate for p in hist)
        ref, nome_ref = (
            (c.meta_ate_hoje, "meta até hoje") if c.meta_ate_hoje else (media_ate, "média")
        )
        anterior = pontos.get(mes_menos(mes, 1))
        frase_ant = (
            f" Em {nome_mes(anterior.mes)}, no mesmo ponto, eram {moeda(anterior.ate)}."
            if anterior is not None
            else ""
        )
        meses_t = [m for m in passados if pontos.get(m) is not None]
        tend = tendencia(
            [*meses_t, mes],
            [*(p.ate for p in (pontos[m] for m in meses_t) if p is not None), c.vendido],
            [*(p.meta_ate for p in (pontos[m] for m in meses_t) if p is not None), c.meta_ate_hoje],
            "brl",
            2,
            f"Vendido até o {ordinal(n)} dia útil",
            "Meta até a data" if c.meta is not None else None,
        )
        itens.append(
            item_contra(
                f"Vendido até {hoje}",
                brl(c.vendido, compacto=False),
                c.vendido,
                ref,
                f"{nome_ref} {moeda(ref)}" if ref else f"{n} de {mp.du_mes} dias úteis",
                REGRA_ORCADO,
                f"Quanto a empresa vendeu de 1º a {hoje}: {n} dos {mp.du_mes} dias úteis do "
                f"mês. O gráfico compara com o vendido até o {ordinal(n)} dia útil de cada mês "
                "anterior"
                + ("; o tracejado é a meta até essa data." if c.meta is not None else ".")
                + frase_ant,
                tend,
            )
        )
    else:
        meses_t = [*passados, mes]
        media_mes = c.media(c.dados.meses[m].valor for m in c.historico)
        ref = c.meta if c.meta is not None else media_mes
        itens.append(
            item_contra(
                f"Vendido em {nome}",
                brl(c.vendido, compacto=False),
                c.vendido,
                ref,
                f"{'meta' if c.meta is not None else 'média de 12 meses'} {moeda(ref)}"
                if ref
                else f"{mp.du_mes} dias úteis",
                REGRA_ORCADO,
                f"Quanto a empresa vendeu em {nome}, nos {mp.du_mes} dias úteis do mês. O "
                "gráfico mostra o vendido em cada mês"
                + (" contra a meta (tracejado)." if c.meta is not None else "."),
                tendencia(
                    meses_t,
                    [c.dados.meses[m].valor for m in meses_t],
                    [c.metas.de(m, c.escolhidos) for m in meses_t],
                    "brl",
                    2,
                    "Vendido no mês",
                    "Meta do mês",
                ),
            )
        )

    # a meta do mês e quanto já foi feito
    if c.meta is not None and c.supermeta is not None:
        feito = c.vendido / c.meta * CEM
        trechos = [
            TrechoProgresso(
                estilo="real", de=ZERO, ate=q(c.vendido), rotulo=f"Vendido {moeda(c.vendido)}"
            )
        ]
        if mp.aberto:
            trechos.append(
                TrechoProgresso(
                    estilo="proj",
                    de=q(c.vendido),
                    ate=q(c.projecao),
                    rotulo=f"Projeção {moeda(c.projecao)}",
                )
            )
        meses_meta = [m for m in [*passados, mes] if c.metas.de(m, c.escolhidos) is not None]
        itens.append(
            ItemVgx(
                padrao="vgx",
                rotulo="Meta do mês",
                valor=brl(c.meta, compacto=False),
                curto=f"{numero(feito, 1)}% feito · "
                + (f"faltam {moeda(c.falta)}" if c.falta > 0 else "meta batida"),
                explicacao=(
                    f"A meta de vendas de {nome} e quanto dela já foi feito. O azul cheio é o "
                    f"vendido até {hoje} ({numero(feito, 1)}%)"
                    + (
                        f"; o listrado vai até a projeção no ritmo atual ({moeda(c.projecao)}, "
                        f"{numero(c.projecao / c.meta * CEM, 1)}%)"
                        if mp.aberto
                        else ""
                    )
                    + f". O traço é a meta ({moeda(c.meta)}); a barra termina na supermeta "
                    f"({moeda(c.supermeta)}, a meta + 10% enquanto não há supermeta "
                    "cadastrada)."
                ),
                tendencia=tendencia(
                    meses_meta,
                    [c.metas.de(m, c.escolhidos) or ZERO for m in meses_meta],
                    None,
                    "brl",
                    2,
                    "Meta do mês",
                    None,
                ),
                progresso=ProgressoVgx(
                    max=q(max(c.supermeta, c.projecao, c.vendido)),
                    aria=(
                        f"Vendido {moeda(c.vendido)}"
                        + (f"; projeção {moeda(c.projecao)}" if mp.aberto else "")
                        + f"; meta {moeda(c.meta)}; a barra vai até a supermeta, "
                        f"{moeda(c.supermeta)}"
                    ),
                    trechos=trechos,
                    marcas=[MarcaBarra(valor=q(c.meta), rotulo="Meta")],
                ),
            )
        )

    if mp.aberto and c.ritmo is not None:
        # a projeção do mês, contra a meta (ou a média de fechamento de 12 meses)
        fechamentos = [c.dados.meses[m].valor for m in c.historico]
        ref = c.meta if c.meta is not None else c.media(fechamentos)
        itens.append(
            item_contra(
                "Projeção do mês",
                brl(c.projecao, compacto=False),
                c.projecao,
                ref,
                f"{'meta' if c.meta is not None else 'média de 12 meses'} {moeda(ref)}"
                if ref
                else f"ritmo de {moeda(c.ritmo)} por dia",
                REGRA_ORCADO,
                f"Onde o mês termina se a empresa continuar vendendo no ritmo dos {n} "
                f"primeiros dias úteis ({moeda(c.ritmo)} por dia, em média). O gráfico mostra o "
                "fechamento de cada mês"
                + (" contra a meta (tracejado)" if c.meta is not None else "")
                + f"; {nome} é a projeção.",
                tendencia(
                    [*passados, mes],
                    [*(c.dados.meses[m].valor for m in passados), c.projecao],
                    [c.metas.de(m, c.escolhidos) for m in [*passados, mes]],
                    "brl",
                    2,
                    f"Fechamento ({rotulo_eixo(mes)[:3]}: projeção)",
                    "Meta do mês",
                ),
            )
        )

    necessario = c.necessario
    if necessario is not None and c.ritmo is not None and c.meta is not None:
        restantes = mp.du_restantes
        a_mais = necessario - c.ritmo
        media_dia = [
            (c.dados.meses[m].valor / len(u), c.metas.de(m, c.escolhidos))
            for m in passados
            if (u := uteis_do_mes(m, c.util))
        ]
        meses_d = [m for m in passados if uteis_do_mes(m, c.util)]
        meta_por_dia = [
            None if meta_m is None else meta_m / len(uteis_do_mes(m, c.util))
            for m, (_, meta_m) in zip(meses_d, media_dia, strict=True)
        ]
        itens.append(
            ItemVgx(
                padrao="vgx",
                rotulo="Nova meta diária",
                valor=brl(necessario, compacto=False),
                curto=f"hoje vende {moeda(c.ritmo)} por dia",
                status=status_contra(c.ritmo, necessario),
                explicacao=(
                    (
                        f"Quanto a empresa precisa vender, em média, em cada um dos {restantes} "
                        f"dias úteis que faltam para bater a meta: o que falta "
                        f"({moeda(c.falta)}) dividido pelos dias, com o peso de cada dia. "
                        + (
                            f"São {moeda(a_mais)} por dia a mais do que o ritmo atual. "
                            if a_mais > 0
                            else "O ritmo atual já passa disso. "
                        )
                    )
                    if c.subiu
                    else (
                        "A venda está acima da meta: a meta dos dias que faltam não baixa e "
                        f"fica em {moeda(necessario)} por dia útil, em média. "
                    )
                )
                + "Cada dia tem a sua parte (veja o Ritmo por dia útil). O gráfico mostra a "
                "venda média por dia útil de cada mês contra a meta diária (tracejado).",
                regra=REGRA_ORCADO,
                tendencia=tendencia(
                    [*meses_d, mes],
                    [*(v for v, _ in media_dia), c.ritmo],
                    [*meta_por_dia, necessario],
                    "brl",
                    0,
                    "Venda média por dia útil",
                    "Meta diária",
                ),
            )
        )
    return itens


def apoios(c: Calculo) -> list[ItemVgx]:
    atual = c.atual
    if not atual.pedidos:
        return []
    mp, mes = c.mp, c.mes
    hoje = f"{mp.ultimo_dia:%d/%m}"
    historico = c.historico
    passados = historico[-(MESES_TENDENCIA - 1) :]
    itens: list[ItemVgx] = []

    # pedidos até o mesmo ponto, contra a média dos 12 meses (sem meta de pedidos)
    if mp.aberto:
        pontos = {m: c.no_ponto(m, False) for m in historico}
        hist = {m: p.pedidos_ate for m, p in pontos.items() if p is not None}
        nome_ref = f"Pedidos até o {ordinal(mp.du_passados)} dia útil"
        frase = f"Pedidos faturados de 1º a {hoje}"
    else:
        hist = {m: c.dados.meses[m].pedidos for m in historico}
        nome_ref = "Pedidos no mês"
        frase = f"Pedidos faturados em {nome_mes(mes)}"
    media_ped = c.media(Decimal(v) for v in hist.values())
    meses_p = [m for m in passados if m in hist]
    itens.append(
        item_contra(
            "Pedidos",
            qtd(Decimal(atual.pedidos)),
            Decimal(atual.pedidos),
            media_ped,
            f"média de 12 meses {numero(media_ped)}" if media_ped else "sem histórico",
            REGRA_META,
            f"{frase}, contra a média dos últimos 12 meses no mesmo ponto (sem meta de pedidos "
            "cadastrada).",
            tendencia(
                [*meses_p, mes],
                [*(Decimal(hist[m]) for m in meses_p), Decimal(atual.pedidos)],
                [media_ped] * (len(meses_p) + 1) if media_ped else None,
                "qtd",
                0,
                nome_ref,
                "Média de 12 meses",
            ),
        )
    )

    # ticket por pedido, contra a média dos 12 meses
    def ticket(m: date) -> Decimal | None:
        x = c.dados.meses.get(m)
        return x.valor / x.pedidos if x is not None and x.pedidos else None

    tickets = [t for m in historico if (t := ticket(m)) is not None]
    media_t = c.media(tickets)
    agora = atual.valor / atual.pedidos
    meses_tk = [m for m in passados if ticket(m) is not None]
    itens.append(
        item_contra(
            "Ticket por pedido",
            brl(agora, compacto=False),
            agora,
            media_t,
            f"média de 12 meses {moeda_cheia(media_t)}" if media_t else "sem histórico",
            REGRA_META,
            "Valor médio de cada pedido no mês, contra a média dos últimos 12 meses (sem meta "
            "de ticket cadastrada).",
            tendencia(
                [*meses_tk, mes],
                [*(ticket(m) or ZERO for m in meses_tk), agora],
                [media_t] * (len(meses_tk) + 1) if media_t else None,
                "brl",
                0,
                "Ticket por pedido",
                "Média de 12 meses",
            ),
        )
    )

    # margem bruta, contra a média dos 12 meses (sem orçado de margem)
    def margem(m: date) -> Decimal | None:
        x = c.dados.meses.get(m)
        return (UM - x.custo / x.valor) * CEM if x is not None and x.valor > 0 and x.custo else None

    m_agora = margem(mes)
    if m_agora is not None:
        margens = [v for m in historico if (v := margem(m)) is not None]
        media_m = c.media(margens)
        meses_m = [m for m in passados if margem(m) is not None]
        tend = tendencia(
            [*meses_m, mes],
            [*(margem(m) or ZERO for m in meses_m), m_agora],
            [media_m] * (len(meses_m) + 1) if media_m is not None else None,
            "pct",
            1,
            "Margem bruta",
            "Média de 12 meses",
        )
        if media_m is None:
            itens.append(
                ItemVgx(
                    padrao="vgx",
                    rotulo="Margem bruta",
                    valor=pct(m_agora),
                    curto="sem histórico",
                    tendencia=tend,
                    tela_destino="resultado",
                )
            )
        else:
            d = arredondado(m_agora, 1) - arredondado(media_m, 1)
            itens.append(
                ItemVgx(
                    padrao="vgx",
                    rotulo="Margem bruta",
                    valor=pct(m_agora),
                    curto=f"média de 12 meses {numero(media_m, 1)}%",
                    delta="na média" if d == 0 else com_sinal_pp(d),
                    delta_ruim=d < 0,
                    status=status_margem(m_agora, media_m),
                    explicacao=(
                        "Margem bruta das vendas: quanto sobra de cada R$ 100 vendidos depois "
                        "de pagar a mercadoria, contra a média dos últimos 12 meses (sem orçado "
                        "de margem cadastrado)."
                    ),
                    regra=REGRA_MARGEM,
                    tendencia=tend,
                    tela_destino="resultado",
                )
            )

    # pedidos por cliente: no mês aberto cresce até o fim, e o histórico só tem o mês inteiro
    # (sem clientes distintos até o ponto): sai sem comparar
    if atual.clientes:
        ppc = Decimal(atual.pedidos) / atual.clientes
        meses_c = [m for m in passados if c.dados.meses[m].clientes]
        itens.append(
            ItemVgx(
                padrao="vgx",
                rotulo="Pedidos por cliente",
                valor=qtd(ppc, 1),
                curto=f"até {hoje}" if mp.aberto else f"em {nome_mes(mes)}",
                explicacao=(
                    "Quantos pedidos cada cliente fez no mês, em média. Sem meta de pedidos "
                    "cadastrada, o cartão não tem status"
                    + (
                        ": no mês aberto o número cresce até o fim, e não dá para comparar com "
                        "o mês inteiro dos outros."
                        if mp.aberto
                        else "."
                    )
                ),
                tendencia=tendencia(
                    [*meses_c, mes],
                    [
                        *(
                            Decimal(c.dados.meses[m].pedidos) / c.dados.meses[m].clientes
                            for m in meses_c
                        ),
                        ppc,
                    ],
                    None,
                    "qtd",
                    1,
                    "Pedidos por cliente",
                    None,
                ),
            )
        )
    return itens


# ---------- Como o mês está andando ----------


@dataclass(frozen=True)
class Acumulado:
    """O acumulado do mês, um ponto por dia corrido (o cartão do painel e o `vgx-andamento`
    da Visão geral)."""

    dias: list[date]
    # o dia é útil (os outros, a faixa cinza)
    uteis: list[bool]
    realizado: list[Decimal | None]
    meta: list[Decimal]
    supermeta: list[Decimal]
    previsto: list[Decimal | None]
    # None em todos os pontos quando a projeção passa da meta (ou o mês fechou)
    necessario: list[Decimal | None]
    # a projeção passa da meta
    acima: bool


def acumulado(c: Calculo) -> Acumulado | None:
    """Vendido até hoje, meta e supermeta acumuladas pela meta do dia, projeção e "para
    bater a meta" a partir de hoje (com o peso de cada dia). Só com meta."""
    mp, mes = c.mp, c.mes
    if c.meta is None:
        return None
    meta = c.meta
    acima = c.projecao >= meta
    dias: list[date] = []
    uteis: list[bool] = []
    realizado: list[Decimal | None] = []
    meta_ac: list[Decimal] = []
    super_ac: list[Decimal] = []
    previsto: list[Decimal | None] = []
    necessario: list[Decimal | None] = []
    restante_meta = sum((m for d, m in c.meta_dia.items() if d > mp.ultimo_dia), ZERO)
    a_projetar = c.projecao - c.vendido
    acc_real = acc_meta = acc_prev = acc_nec = ZERO
    d, fim_mes = mes, ultimo_dia_do_mes(mes)
    while d <= fim_mes:
        dias.append(d)
        uteis.append(mp.util(d))
        acc_meta += c.meta_dia.get(d, ZERO)
        meta_ac.append(q(acc_meta, 0))
        super_ac.append(q(acc_meta * SUPERMETA, 0))
        if d <= mp.ultimo_dia:
            acc_real += c.dados.dias[d].valor if d in c.dados.dias else ZERO
            realizado.append(q(acc_real, 0))
            no_hoje = d == mp.ultimo_dia
            acc_prev = acc_nec = acc_real
            previsto.append(q(acc_real, 0) if no_hoje else None)
            necessario.append(q(acc_real, 0) if no_hoje else None)
        else:
            realizado.append(None)
            if restante_meta > 0:
                acc_prev += a_projetar * c.meta_dia.get(d, ZERO) / restante_meta
            acc_nec += c.nova_meta(d)
            previsto.append(q(acc_prev, 0))
            necessario.append(q(acc_nec, 0))
        d += timedelta(days=1)
    if mp.aberto:
        # o último ponto fecha exatamente na projeção e na meta (sem resto de arredondamento)
        previsto[-1] = q(c.projecao, 0)
        if not acima:
            necessario[-1] = q(meta, 0)
    if acima or not mp.aberto:
        necessario = [None] * len(dias)
    return Acumulado(dias, uteis, realizado, meta_ac, super_ac, previsto, necessario, acima)


def cartao_andamento(c: Calculo) -> CartaoVdAndamento | None:
    """Régua do mês e acumulado dia a dia contra a meta (só com meta: a meta, a supermeta e
    o "para bater a meta" são o desenho do cartão)."""
    mp, mes = c.mp, c.mes
    ac = acumulado(c)
    if c.meta is None or c.supermeta is None or ac is None:
        return None
    meta, supermeta, acima = c.meta, c.supermeta, ac.acima
    dias: list[DiaCorrido] = []
    for d, util_d in zip(ac.dias, ac.uteis, strict=True):
        titulo = f"{d:%d/%m} · {SEMANA[d.weekday()]}"
        if d in mp.feriados:
            titulo += " · feriado"
        elif not util_d:
            titulo += " · sem venda"
        dias.append(
            DiaCorrido(rotulo=f"{d:%d}", semana=SEMANA[d.weekday()], util=util_d, titulo=titulo)
        )

    trechos = [
        TrechoRegua(
            estilo="real",
            de=ZERO,
            ate=q(c.vendido),
            rotulo="Vendido até hoje" if mp.aberto else f"Vendido em {nome_mes(mes)}",
            valor=moeda(c.vendido),
        )
    ]
    marcas = [MarcaRegua(valor=q(meta), rotulo=f"Meta {moeda(meta)}", classe="meta", lado="cima")]
    if mp.aberto:
        trechos.append(
            TrechoRegua(
                estilo="proj",
                de=q(c.vendido),
                ate=q(c.projecao),
                rotulo="Projeção no ritmo atual",
                valor=com_sinal_moeda(c.projecao - c.vendido),
            )
        )
        marcas.append(
            MarcaRegua(
                valor=q(c.projecao),
                rotulo=f"Projeção {moeda(c.projecao)}",
                classe="proj",
                lado="baixo",
            )
        )
    if c.projecao < meta:
        trechos.append(
            TrechoRegua(
                estilo="falta",
                de=q(c.projecao),
                ate=q(meta),
                rotulo="Falta para a meta" if mp.aberto else "Abaixo da meta",
                valor=moeda(meta - c.projecao),
            )
        )

    feriados_uteis = sorted(x for x in mp.feriados if x.weekday() < 5)
    planos = "nos fins de semana" + (
        " e no feriado de " + ", ".join(f"{x:%d/%m}" for x in feriados_uteis)
        if feriados_uteis
        else ""
    )
    pct_ate = c.vendido / c.meta_ate_hoje * CEM if c.meta_ate_hoje else None
    explicacao = (
        "A barra é o mês inteiro, do zero à supermeta. O gráfico soma a venda dia a dia (dias "
        f"corridos): plana {planos}. A meta do mês é distribuída pelos dias úteis com o peso "
        "histórico de cada dia da semana (os dias que vendem mais pesam mais), mais o dia "
        "depois do feriado e os dois últimos dias do mês. "
    )
    if mp.aberto:
        explicacao += f"A projeção mantém o ritmo dos {mp.du_passados} primeiros dias úteis" + (
            f" ({numero(pct_ate, 1)}% da meta até hoje). " if pct_ate is not None else ". "
        )
        explicacao += (
            "A projeção passa da meta: não há o que falta."
            if acima
            else f"O tracejado vermelho é o que precisa vender para chegar a {moeda(meta)}."
        )
    return CartaoVdAndamento(
        id="andamento",
        tipo="vd-andamento",
        largura=12,
        titulo="Como o mês está andando",
        explicacao_simples=(
            "Pense numa corrida até a meta do mês. Na barra de cima, o azul cheio é o que já "
            "foi vendido; o listrado azul, onde o mês chega se o ritmo continuar; o listrado "
            "vermelho, o que ainda faltaria para a meta. A parte cinza vai até a supermeta. No "
            "gráfico, a linha azul é a venda somada dia a dia e a laranja é onde a empresa "
            "deveria estar. Nas faixas cinzas (fim de semana e feriado) ninguém vende."
        ),
        explicacao=explicacao,
        regra=(
            "Sem status próprio: o status do mês está nos cartões de cima (Projeção do mês e "
            "Nova meta diária)."
        ),
        visoes=[
            VisaoAndamento(
                id="valor",
                rotulo="Valor",
                unidade="brl",
                casas=2,
                regua=ReguaMes(
                    max=q(max(supermeta, c.projecao, c.vendido)),
                    trechos=trechos,
                    marcas=marcas,
                    fim=f"Supermeta {moeda(supermeta)}",
                ),
                acumulado=AcumuladoMes(
                    realizado=ac.realizado,
                    meta=ac.meta,
                    supermeta=ac.supermeta,
                    previsto=ac.previsto,
                    necessario=None if acima or not mp.aberto else ac.necessario,
                    hoje=mp.ultimo_dia.day - 1,
                    rotulos=RotulosAcumuladoMes(
                        hoje=moeda(c.vendido),
                        meta=moeda(meta),
                        supermeta=moeda(supermeta),
                        previsto=moeda(c.projecao),
                    ),
                ),
            )
        ],
        dias=dias,
        legenda=LegendaAndamentoVd(
            realizado="Vendido",
            meta="Meta",
            supermeta="Supermeta",
            previsto="Projeção",
            necessario="Para bater a meta",
        ),
        legenda_curta=LegendaCurtaAndamento(meta="Meta", supermeta="Super", previsto="Proj."),
    )


# ---------- Por que a meta escorrega ----------


def cartao_fatores(c: Calculo, clientes_fim: Decimal | None) -> CartaoVdFatores | None:
    """Faturamento = clientes × pedidos por cliente × ticket, na projeção contra a meta."""
    meta, meta_cli = c.meta, c.meta_clientes
    if meta is None or meta_cli is None or not clientes_fim or not c.atual.pedidos:
        return None
    # meta de pedidos por cliente: sem fonte, a média dos 12 meses fechados
    ppcs = [
        Decimal(x.pedidos) / x.clientes
        for m in c.historico
        if (x := c.dados.meses[m]).clientes and x.pedidos
    ]
    meta_ppc = c.media(ppcs)
    if meta_ppc is None or meta_ppc <= 0:
        return None
    meta_ticket = meta / meta_cli / meta_ppc
    pedidos_fim = c.mp.projetar(Decimal(c.atual.pedidos))
    ppc = pedidos_fim / clientes_fim
    ticket = c.projecao / pedidos_fim

    def fator(
        nome: str, real: Decimal, alvo: Decimal, texto: Callable[[Decimal], str], i: int
    ) -> tuple[Decimal, FatorMeta]:
        d = desvio_pct(real, alvo)
        neutro = d == 0
        return d, FatorMeta(
            nome=nome,
            status=status_contra(real, alvo),
            projecao=texto(real),
            meta=texto(alvo),
            diferenca=com_sinal_pct(d) if not neutro else "0,0%",
            neutro=neutro,
            ruim=None if neutro else d < 0,
            operador="×" if i else None,
        )

    linhas = [
        fator("Clientes que compram no mês", clientes_fim, meta_cli, lambda v: numero(v), 0),
        fator("Pedidos por cliente", ppc, meta_ppc, lambda v: numero(v, 1), 1),
        fator("Ticket por pedido", ticket, meta_ticket, moeda_cheia, 2),
    ]
    total = desvio_pct(c.projecao, meta)
    pior_i = min(range(3), key=lambda i: linhas[i][0])
    melhor_i = max(range(3), key=lambda i: linhas[i][0])
    nomes = ["positivação", "frequência", "ticket"]
    if total < 0 and linhas[pior_i][0] < 0:
        dif_cli = clientes_fim - meta_cli
        conclusao = [
            Trecho(texto="O que derruba a meta é "),
            Trecho(texto=nomes[pior_i], destaque=True),
            Trecho(
                texto=(
                    f": {numero(abs(dif_cli))} clientes a menos que o planejado."
                    if pior_i == 0
                    else f": {linhas[pior_i][1].diferenca} contra a meta."
                )
            ),
        ]
    elif linhas[melhor_i][0] > 0:
        conclusao = [
            Trecho(texto="O que puxa a venda é " + ("a " if melhor_i == 1 else "")),
            Trecho(texto=nomes[melhor_i], destaque=True),
            Trecho(texto=f": {linhas[melhor_i][1].diferenca} contra a meta."),
        ]
    else:
        conclusao = [Trecho(texto="Os três fatores estão no ponto da meta.")]
    return CartaoVdFatores(
        id="fatores",
        tipo="vd-fatores",
        largura=5,
        titulo="Por que a meta escorrega" if total < 0 else "O que puxa a venda",
        status=status_contra(c.projecao, meta),
        tela_destino="clientes",
        explicacao_simples=(
            "Pense na venda como uma conta de três números: quantos clientes compram, quantas "
            "vezes cada um compra e quanto gasta em cada pedido. Se o resultado fica longe da "
            "meta, um dos três está puxando. A cor mostra qual: âmbar é atenção, vermelho é "
            "crítico."
        ),
        explicacao=(
            "Faturamento = clientes que compram × pedidos por cliente × ticket por pedido. "
            "Cada fator está na projeção para o mês inteiro, contra a meta. A meta de clientes "
            "é a cadastrada; a de pedidos por cliente, sem meta cadastrada, é a média dos "
            "últimos 12 meses, e a do ticket fecha a conta da meta de faturamento. O que mais "
            "se afasta da meta é o que explica a diferença."
        ),
        regra=REGRA_META,
        total=TotalFatores(
            rotulo="Faturamento projetado" if c.mp.aberto else "Faturamento do mês",
            valor=brl(c.projecao, compacto=False),
            delta=delta_texto(total),
            delta_ruim=total < 0,
            curto=f"meta {moeda(meta)}",
        ),
        equacao="Faturamento = clientes × pedidos por cliente × ticket",
        colunas=ColunasFatores(
            projecao="Projeção" if c.mp.aberto else "Realizado", meta="Meta", diferenca="Diferença"
        ),
        fatores=[f for _, f in linhas],
        conclusao=conclusao,
    )


# ---------- Ritmo por dia útil ----------


def _detalhe(c: Calculo, d: date, meta_d: Decimal) -> DetalheDia | None:
    venda = c.dados.dias.get(d)
    if venda is None or venda.valor <= 0:
        return None
    dif = desvio_pct(venda.valor, meta_d, 0) if meta_d > 0 else ZERO
    status_d = bateu(venda.valor / meta_d * CEM) if meta_d > 0 else None
    produtos = c.dados.produtos.get(d, [])
    comparado = (
        f"{numero(abs(dif))}% {'abaixo' if dif < 0 else 'acima'} da meta do dia"
        if dif != 0
        else "na meta do dia"
    )
    numeros = [
        NumeroDetalhe(rotulo="Vendido", valor=moeda(venda.valor), status=status_d),
        NumeroDetalhe(rotulo="Meta do dia", valor=moeda(meta_d), status=None),
        NumeroDetalhe(rotulo="Pedidos", valor=numero(Decimal(venda.pedidos)), status=None),
        NumeroDetalhe(rotulo="Clientes", valor=numero(Decimal(venda.clientes)), status=None),
    ]
    if venda.pedidos:
        numeros.append(
            NumeroDetalhe(
                rotulo="Ticket por pedido",
                valor=moeda_cheia(venda.valor / venda.pedidos),
                status=None,
            )
        )
    return DetalheDia(
        titulo=f"{SEMANA_NOME[d.weekday()]}, {d:%d/%m}",
        texto=(
            f"Vendeu {moeda(venda.valor)}, {comparado} ({moeda(meta_d)})."
            + (f" Os {len(produtos)} produtos que mais venderam:" if produtos else "")
        ),
        numeros=numeros,
        itens=ItensDetalhe(
            colunas=["Produto", "Volume", "Vendido"],
            linhas=[[p.nome, numero(p.quantidade), moeda_cheia(p.valor)] for p in produtos],
        ),
    )


def dias_ritmo(c: Calculo) -> list[DiaUtil]:
    """Os dias úteis do mês: os que passaram contra a meta do dia, com o detalhe; os que
    faltam na nova meta do dia (o Ritmo do painel e o dia a dia do `vgx-andamento`)."""
    mp = c.mp
    dias: list[DiaUtil] = []
    for d in c.uteis:
        meta_d = c.meta_dia.get(d, ZERO)
        marca = marca_do_dia(d, c.uteis, mp.feriados)
        titulo = f"{d:%d/%m} · {SEMANA[d.weekday()]}" + (f" · {marca}" if marca else "")
        if d <= mp.ultimo_dia:
            valor = c.dados.dias[d].valor if d in c.dados.dias else ZERO
            dias.append(
                DiaUtil(
                    rotulo=f"{d:%d}",
                    semana=SEMANA[d.weekday()],
                    titulo=titulo,
                    valor=q(valor, 0),
                    meta=q(meta_d, 0),
                    status=bateu(valor / meta_d * CEM) if meta_d > 0 else None,
                    marca=marca,
                    detalhe=_detalhe(c, d, meta_d),
                )
            )
        else:
            dias.append(
                DiaUtil(
                    rotulo=f"{d:%d}",
                    semana=SEMANA[d.weekday()],
                    titulo=titulo + " · falta vender",
                    valor=q(c.nova_meta(d), 0),
                    meta=q(meta_d, 0),
                    futuro=True,
                    subiu=c.subiu,
                    marca=marca,
                )
            )
    return dias


def cartao_ritmo(c: Calculo) -> CartaoVdRitmo | None:
    mp = c.mp
    if c.meta is None or not c.meta_dia:
        return None
    dias = dias_ritmo(c)
    passados = [
        (d, c.dados.dias[d].valor if d in c.dados.dias else ZERO, c.meta_dia[d])
        for d in c.uteis
        if d <= mp.ultimo_dia
    ]
    if not passados:
        return None
    necessario = c.necessario
    bateram = sum(1 for _, v, m in passados if bateu(v / m * CEM) == "saudavel")
    pior = min(passados, key=lambda x: x[1] / x[2])
    leitura = [
        Trecho(
            texto=(
                f"{bateram} dos {len(passados)} dias bateram a meta do dia. "
                if bateram < len(passados)
                else f"Todos os {len(passados)} dias bateram a meta do dia. "
            )
        )
    ]
    if bateu(pior[1] / pior[2] * CEM) == "atencao":
        leitura += [
            Trecho(texto=f"{SEMANA_NOME[pior[0].weekday()]}, {pior[0]:%d/%m}", destaque=True),
            Trecho(
                texto=(
                    f", vendeu {moeda(pior[1])}: "
                    f"{numero(abs(desvio_pct(pior[1], pior[2], 0)))}% abaixo da meta do dia. "
                )
            ),
        ]
    ritmo = c.ritmo or ZERO
    if necessario is not None:
        if c.subiu:
            leitura.append(
                Trecho(
                    texto=(
                        f"Até hoje a média é {moeda(ritmo)} por dia; nos {mp.du_restantes} "
                        f"dias que faltam, a nova meta é {moeda(necessario)} por dia, em média"
                        + (
                            f" ({numero(desvio_pct(necessario, ritmo, 0))}% a mais)."
                            if ritmo > 0 and necessario > ritmo
                            else "."
                        )
                    )
                )
            )
        else:
            leitura.append(
                Trecho(
                    texto=(
                        "Como a venda está acima da meta, a meta dos dias que faltam não "
                        f"baixa. Até hoje a média é {moeda(ritmo)} por dia"
                        + (
                            f", acima da nova meta ({moeda(necessario)} por dia, em média)."
                            if ritmo >= necessario
                            else f"; a nova meta é {moeda(necessario)} por dia, em média."
                        )
                    )
                )
            )
    rot_nec = (
        (
            f"Nova meta: {moeda(necessario)} por dia, em média"
            if c.subiu
            else f"Nova meta: {moeda(necessario)} por dia (a meta não baixa)"
        )
        if necessario is not None
        else ""
    )
    return CartaoVdRitmo(
        id="ritmo",
        tipo="vd-ritmo",
        largura=7,
        titulo="Ritmo por dia útil",
        explicacao_simples=(
            "Cada barra é um dia de trabalho. O traço preto em cima é a meta daquele dia, que "
            "não é igual todo dia: os dias da semana que costumam vender mais pesam mais, e o "
            "dia depois do feriado e o fim do mês também. Azul: bateu a meta do dia. Laranja: "
            "ficou abaixo. As barras listradas são os dias que faltam, na altura da nova meta "
            "de cada um: vermelhas quando a meta subiu para dar conta do que falta."
        ),
        explicacao=(
            "Venda de cada dia útil contra a meta do dia. A meta do mês é repartida pelos dias "
            "úteis com o peso histórico de cada dia da semana (média dos últimos 3 meses), "
            "mais 12% no dia seguinte a feriado e 6% nos dois últimos dias do mês."
            + (
                f" Nos dias que faltam, a barra é a nova meta do dia: a meta do dia ajustada "
                f"para cobrir os {moeda(c.falta)} que faltam ({moeda(necessario)} por dia "
                "útil, em média)."
                if necessario is not None and c.subiu
                else ""
            )
            + " Clique num dia vendido para ver o que saiu."
        ),
        regra=(
            "Status por dia: azul se vendeu a meta do dia ou mais; laranja se vendeu menos. "
            "Nova meta do dia: o maior entre a meta do dia e o que precisa vender para bater a "
            "meta do mês (a meta não baixa quando a venda está acima)."
        ),
        dias=dias,
        media=MediaRitmo(valor=q(ritmo, 0), rotulo=f"Média {moeda(ritmo)}") if ritmo else None,
        subiu=c.subiu,
        rotulos=RotulosRitmo(necessario=rot_nec, hoje="hoje"),
        legenda=LegendaRitmo(
            bateu="Bateu a meta",
            abaixo="Abaixo da meta",
            nova_meta="Nova meta",
            meta_dia="Meta do dia",
            vendido="Vendido",
            nova_meta_dia="Nova meta do dia",
            meta_original="Meta original do dia",
            media="Média vendida por dia até hoje",
        ),
        leitura=leitura,
    )


# ---------- Os outros meses, no mesmo ponto ----------


def _mes_no_ponto(p: NoPonto) -> MesNoPonto | None:
    if p.meta is None or p.meta_ate is None or p.meta_ate <= 0:
        return None
    precisava = p.meta - p.ate
    resto = p.total - p.ate
    pct_ate = arredondado(p.ate / p.meta_ate * CEM, 1)
    pct_resto = arredondado(resto / precisava * CEM, 1) if precisava > 0 else CEM
    return MesNoPonto(
        rotulo=rotulo_eixo(p.mes),
        mes=nome_mes(p.mes),
        ponto=f"{p.ponto:%d/%m}",
        ate=q(p.ate, 0),
        meta_ate=q(p.meta_ate, 0),
        pct_ate=pct_ate,
        resto=q(resto, 0),
        precisava=q(max(precisava, ZERO), 0),
        pct_resto=pct_resto,
        dias_resto=p.dias_resto,
        fechou=arredondado(p.total / p.meta * CEM, 1),
        bateu=p.total >= p.meta,
        status_ate=bateu(pct_ate),
        status_resto=bateu(pct_resto),
    )


def cartao_outros_meses(c: Calculo) -> CartaoVdOutrosMeses | None:
    mp, mes = c.mp, c.mes
    if not mp.aberto or c.meta is None or c.meta_ate_hoje is None or not c.meta_ate_hoje:
        return None
    n = mp.du_passados
    nome = nome_mes(mes).capitalize()
    a_projetar = c.projecao - c.vendido
    pct_ate = arredondado(c.vendido / c.meta_ate_hoje * CEM, 1)
    pct_resto = arredondado(a_projetar / c.falta * CEM, 1) if c.falta > 0 else CEM
    atual = MesNoPonto(
        rotulo=rotulo_eixo(mes),
        mes=nome_mes(mes),
        atual=True,
        ponto=f"{mp.ultimo_dia:%d/%m}",
        ate=q(c.vendido, 0),
        meta_ate=q(c.meta_ate_hoje, 0),
        pct_ate=pct_ate,
        resto=q(a_projetar, 0),
        precisava=q(c.falta, 0),
        pct_resto=pct_resto,
        dias_resto=mp.du_restantes,
        status_ate=bateu(pct_ate),
        status_resto=bateu(pct_resto),
    )
    modos: list[ModoOutrosMeses] = []
    for corridos in (False, True):
        meses = [
            x
            for m in c.historico
            if (p := c.no_ponto(m, corridos)) is not None and (x := _mes_no_ponto(p)) is not None
        ]
        if not meses:
            continue
        dia = mp.ultimo_dia.day
        if corridos:
            titulo_ate, titulo_resto = f"Até o dia {dia}", f"Do dia {dia + 1} ao fim do mês"
            ponto = f"até o dia {dia}"
        else:
            titulo_ate = f"Até o {ordinal(n)} dia útil"
            titulo_resto = f"Do {ordinal(n + 1)} dia útil ao fim do mês"
            ponto = f"no {ordinal(n)} dia útil"
        media_ate = sum((x.pct_ate for x in meses), ZERO) / len(meses)
        fizeram = sum(1 for x in meses if x.status_resto == "saudavel")
        renderam = [x for x in meses if x.resto >= c.falta]
        leitura_ate = [
            Trecho(
                texto=(
                    f"{ponto[0].upper()}{ponto[1:]}, a empresa costuma estar a "
                    f"{pct_inteiro(media_ate)} da meta até a data (média dos {len(meses)} "
                    "meses). "
                )
            ),
            Trecho(texto=f"{nome} está em {pct_inteiro(pct_ate)}", destaque=True),
            Trecho(texto="."),
        ]
        leitura_resto = [
            Trecho(
                texto=(
                    f"{titulo_resto}, a empresa fez o que precisava em {fizeram} dos "
                    f"{len(meses)} meses. "
                )
            ),
            Trecho(
                texto=(
                    f"Em {len(renderam)} dos {len(meses)} meses o resto do mês vendeu "
                    f"{moeda(c.falta)} ou mais"
                    if renderam
                    else f"Nenhum mês vendeu {moeda(c.falta)} no resto do mês"
                ),
                destaque=True,
            ),
            Trecho(texto=f", o que {nome.lower()} precisa agora."),
        ]
        modos.append(
            ModoOutrosMeses(
                id="corridos" if corridos else "uteis",
                rotulo="Dias corridos" if corridos else "Dias úteis",
                titulo_ate=titulo_ate,
                apoio_ate="% da meta até a data",
                titulo_resto=titulo_resto,
                meses=meses,
                atual=atual,
                falta=q(c.falta, 0),
                rotulo_falta=f"Falta agora {moeda(c.falta)}",
                leitura_ate=leitura_ate,
                leitura_resto=leitura_resto,
            )
        )
    if not modos:
        return None
    return CartaoVdOutrosMeses(
        id="outros-meses",
        tipo="vd-outros-meses",
        largura=12,
        titulo="Os outros meses, no mesmo ponto",
        explicacao_simples=(
            "Pense numa corrida que a empresa já correu muitas vezes. À esquerda, onde ela "
            "estava neste mesmo ponto em cada uma. À direita, quanto correu desse ponto até a "
            "chegada. Azul: estava na meta; laranja: abaixo. A linha vermelha é o que falta "
            "correr agora: se poucas vezes a empresa correu isso no fim do mês, a meta está "
            "difícil."
        ),
        explicacao=(
            f"Compara {nome_mes(mes)} com os meses anteriores no mesmo ponto do mês. Em dias "
            f"úteis, o ponto é o {ordinal(n)} dia útil (hoje); em dias corridos, o dia "
            f"{mp.ultimo_dia.day}. À esquerda, o vendido até o ponto (barra) contra a meta até "
            "a data (traço). À direita, o que o resto do mês vendeu (barra) contra o que "
            "precisava para bater a meta (traço); a linha vermelha é o que "
            f"{nome_mes(mes)} precisa agora ({moeda(c.falta)})."
        ),
        regra=(
            "Sem status próprio no cartão: é uma leitura do histórico. Cor de cada barra: azul "
            "na meta ou acima; laranja abaixo da meta. A projeção é listrada, na cor de onde "
            f"vai chegar. {nome} é a última barra, com o mês em negrito."
        ),
        modos=modos,
        modo_padrao=modos[0].id,
        legenda=LegendaOutrosMeses(
            bateu="Bateu a meta",
            abaixo="Abaixo da meta",
            projecao="Projeção",
            meta="Meta",
            vendido_ate="Vendido até o ponto",
            meta_ate="Meta até a data",
            pct_ate="% da meta · até",
            vendido_resto="Vendido no resto do mês",
            precisava="Precisava para a meta",
            dias_resto="dias úteis",
        ),
    )


# ---------- Linhas de produto ----------


def _por_linha(
    dados: DadosVendas, meses: list[date]
) -> tuple[dict[str, tuple[Decimal, Decimal]], dict[str, str]]:
    """(valor, custo) por linha (slug) nos meses somados, e o rótulo de cada linha."""
    somas: dict[str, tuple[Decimal, Decimal]] = {}
    rotulos: dict[str, str] = {}
    escolhidos = set(meses)
    for (m, linha), (valor, custo) in dados.linhas.items():
        if m not in escolhidos:
            continue
        chave = slug(linha)
        rotulos.setdefault(chave, rotulo(linha))
        v, c = somas.get(chave, (ZERO, ZERO))
        somas[chave] = (v + valor, c + custo)
    return somas, rotulos


def _margem(valor: Decimal, custo: Decimal) -> Decimal | None:
    return (1 - custo / valor) * CEM if valor > 0 and custo > 0 else None


def _linha_produto(
    nome: str,
    valor: Decimal,
    custo: Decimal,
    total: Decimal,
    base: tuple[Decimal, Decimal] | None,
    total_base: Decimal,
    com_part: bool,
) -> LinhaProdutoVd:
    part = arredondado(valor / total * CEM, 0) if total > 0 else ZERO
    v3, c3 = base or (ZERO, ZERO)
    d_part = (
        arredondado(valor / total * CEM - v3 / total_base * CEM, 1)
        if com_part and total_base > 0
        else None
    )
    margem = _margem(valor, custo)
    margem3 = _margem(v3, c3)
    d_margem = (
        arredondado(margem, 1) - arredondado(margem3, 1)
        if margem is not None and margem3 is not None
        else None
    )
    return LinhaProdutoVd(
        nome=nome,
        receita=q(valor, 0),
        part=part,
        dif_part=d_part,
        margem=arredondado(margem, 1) if margem is not None else ZERO,
        dif_margem=d_margem,
        dif_margem_ruim=None if d_margem is None or d_margem == 0 else d_margem < 0,
    )


def cartao_linhas(dados: DadosVendas, mes: date) -> CartaoVdLinhas | None:
    atual, rotulos = _por_linha(dados, [mes])
    base, _ = _por_linha(dados, meses_antes(mes, MESES_LINHAS))
    total = sum((v for v, _ in atual.values()), ZERO)
    total_base = sum((v for v, _ in base.values()), ZERO)
    if total <= 0 or len(atual) < 2:
        return None
    linhas = [
        _linha_produto(rotulos[k], v, c_, total, base.get(k), total_base, True)
        for k, (v, c_) in sorted(atual.items(), key=lambda x: -x[1][0])
        if v > 0
    ]
    custo_total = sum((c_ for _, c_ in atual.values()), ZERO)
    custo_base = sum((c_ for _, c_ in base.values()), ZERO)
    tot = _linha_produto(
        "Total", total, custo_total, total, (total_base, custo_base), total_base, False
    )
    caiu = [x for x in linhas if x.dif_margem is not None and x.dif_margem < 0]
    if caiu:
        pior = min(caiu, key=lambda x: x.dif_margem or ZERO)
        menor = min(linhas, key=lambda x: x.margem)
        conclusao = [
            Trecho(texto=pior.nome, destaque=True),
            Trecho(
                texto=(
                    (", a linha de menor margem," if pior is menor else "")
                    + (
                        f" ganhou {com_sinal_pp(pior.dif_part).lstrip('+')} de participação e"
                        if pior.dif_part is not None and pior.dif_part > 0
                        else ""
                    )
                    + f" perdeu {numero(abs(pior.dif_margem or ZERO), 1)} p.p. de margem "
                    f"contra a média dos últimos {MESES_LINHAS} meses."
                )
            ),
        ]
    else:
        conclusao = [
            Trecho(
                texto=(
                    f"Nenhuma linha perdeu margem contra a média dos últimos {MESES_LINHAS} meses."
                )
            )
        ]
    return CartaoVdLinhas(
        id="linhas",
        tipo="vd-linhas",
        largura=8,
        titulo="Linhas de produto: receita e margem",
        tela_destino="resultado",
        explicacao_simples=(
            "Cada linha de produto vende uma parte do total e deixa uma margem diferente. "
            "Quando cresce a venda de uma linha de margem baixa, a margem da empresa cai, mesmo "
            f"vendendo mais. As setas comparam com a média dos últimos {MESES_LINHAS} meses."
        ),
        explicacao=(
            "Receita e participação de cada linha no mês e a margem bruta, contra a média dos "
            f"últimos {MESES_LINHAS} meses. A seta da participação é cinza: ganhar ou perder "
            "espaço não é bom nem ruim sozinho; a da margem é azul se subiu e vermelha se caiu."
        ),
        regra=(
            "Sem status por linha: a cor da diferença da margem conta a história (azul subiu, "
            "vermelho caiu)."
        ),
        colunas=[
            "Linha",
            "Receita",
            "Part.",
            f"vs {MESES_LINHAS} meses",
            "Margem",
            f"vs {MESES_LINHAS} meses",
        ],
        linhas=linhas,
        total=tot,
        conclusao=conclusao,
    )


# ---------- Canais ----------


def cartao_canais(
    c: Calculo,
    metas: Metas,
    vendedores: Mapping[str, Vendedor],
    escolhidos: list[str] | None,
) -> CartaoVdCanais | None:
    mes = c.mes
    permitidos = None if escolhidos is None else set(escolhidos)
    grupos: dict[str, list[Vendedor]] = {}
    for v in vendedores.values():
        if permitidos is None or v.codigo in permitidos:
            grupos.setdefault(rotulo(v.canal) if v.canal else "Sem canal", []).append(v)
    itens: list[tuple[Decimal, CanalVenda, Decimal]] = []
    for canal, vs in grupos.items():
        codigos = [v.codigo for v in vs]
        meta = metas.de(mes, codigos)
        if meta is None:
            continue
        com_meta = sum(1 for cod in codigos if metas.de(mes, [cod]) is not None)
        vendido = sum((c.dados.por_vendedor.get(cod, ZERO) for cod in codigos), ZERO)
        projecao = c.mp.projetar(vendido)
        dif = projecao - meta
        itens.append(
            (
                meta,
                CanalVenda(
                    nome=canal,
                    pct=pct_inteiro(projecao / meta * CEM),
                    vendido=q(vendido, 0),
                    projecao=q(projecao, 0),
                    meta=q(meta, 0),
                    diferenca=com_sinal_moeda(dif),
                    ruim=dif < 0,
                    vendedores=f"{com_meta} {'vendedores' if com_meta != 1 else 'vendedor'}",
                ),
                dif,
            )
        )
    if not itens:
        return None
    abaixo = [(i, d) for _, i, d in itens if d < 0]
    if abaixo:
        pior, dif = min(abaixo, key=lambda x: x[1])
        conclusao = [
            Trecho(texto=f"{pior.nome} responde por "),
            Trecho(texto=f"{moeda(dif)} abaixo da meta", destaque=True),
            Trecho(
                texto=(
                    "."
                    if len(abaixo) == 1
                    else f"; {len(abaixo)} canais estão abaixo da meta na projeção."
                )
            ),
        ]
    else:
        conclusao = [Trecho(texto="Todos os canais estão na meta ou acima, na projeção.")]
    return CartaoVdCanais(
        id="canais",
        tipo="vd-canais",
        largura=4,
        titulo="Canais",
        tela_destino="equipe-comercial",
        explicacao_simples=(
            "Cada barra é um canal, medido pela meta dele (o traço preto, no mesmo lugar para "
            "todos). O azul cheio é o que já vendeu; o listrado azul, até onde chega no ritmo "
            "atual; o listrado vermelho, o que falta para a meta."
        ),
        explicacao=(
            "Projeção de cada canal (vendido até hoje mais o ritmo atual até o fim do mês) "
            "contra a soma das metas dos vendedores do canal. O traço é 100% da meta."
            if c.mp.aberto
            else "Vendido de cada canal no mês contra a soma das metas dos vendedores do canal. "
            "O traço é 100% da meta."
        ),
        regra=(
            "Sem status por canal: a diferença em azul (acima da meta) ou vermelho (abaixo) e "
            "o trecho vermelho da barra mostram quem está atrás."
        ),
        itens=[i for _, i, _ in sorted(itens, key=lambda x: -x[0])],
        legenda=LegendaCanais(
            vendido="Vendido",
            projecao="Projeção",
            falta="Falta",
            meta="Meta",
            da_meta="da meta",
            vendido_ate_hoje="Vendido até hoje",
        ),
        conclusao=conclusao,
    )


# ---------- Vendas nos últimos 12 meses ----------


def cartao_doze_meses(c: Calculo, clientes_fim: Decimal | None) -> CartaoVdDozeMeses | None:
    mes = c.mes
    vendas: list[MesDoze] = []
    clientes: list[MesDoze] = []
    meses = [*c.historico, mes]
    for m in meses:
        d = c.dados.meses.get(m)
        if d is None:
            continue
        atual = m == mes
        projetado = atual and c.mp.aberto
        valor = c.projecao if atual else d.valor
        meta = c.metas.de(m, c.escolhidos)
        if meta is not None:
            p = valor / meta * CEM
            vendas.append(
                MesDoze(
                    rotulo=rotulo_eixo(m),
                    valor=q(valor, 0),
                    meta=q(meta, 0),
                    pct=arredondado(p, 0),
                    status=bateu(p),
                    projecao=True if projetado else None,
                )
            )
        meta_cli = c.metas.de(m, c.escolhidos, clientes=True)
        n_cli = clientes_fim if atual else Decimal(d.clientes)
        if meta_cli is not None and n_cli:
            p = n_cli / meta_cli * CEM
            clientes.append(
                MesDoze(
                    rotulo=rotulo_eixo(m),
                    valor=q(n_cli, 0),
                    meta=q(meta_cli, 0),
                    pct=arredondado(p, 0),
                    status=bateu(p),
                    projecao=True if projetado else None,
                    ticket=q(valor / n_cli, 0),
                )
            )
    if len(vendas) < 2:
        return None
    nome = nome_mes(mes)
    return CartaoVdDozeMeses(
        id="doze-meses",
        tipo="vd-doze-meses",
        largura=12,
        titulo=f"Vendas nos últimos {len(vendas) - 1} meses",
        tela_destino="clientes",
        explicacao_simples=(
            "Uma barra para cada mês do último ano, com o traço da meta em cima. Azul: bateu a "
            "meta. Laranja: ficou abaixo. A última, listrada, é onde o mês deve fechar, na cor "
            "de onde vai chegar. À direita, quantos clientes compraram em cada mês e, na linha "
            "de cima, quanto cada um gastou no mês."
        ),
        explicacao=(
            "Vendido em cada mês (barra) contra a meta (traço)"
            + (f", e {nome} na projeção" if c.mp.aberto else "")
            + ". À direita, clientes que compraram no mês contra a meta de positivação e, em "
            "cima, o ticket por cliente (faturamento ÷ clientes)."
        ),
        regra=(
            "Status por mês. Cor de cada barra: azul na meta ou acima; laranja abaixo da meta. "
            "A projeção é listrada, na cor de onde vai chegar."
        ),
        vendas=BlocoVendasDoze(titulo="Vendas por mês", apoio="R$ mi", meses=vendas),
        clientes=BlocoClientesDoze(
            titulo="Clientes que compraram e ticket por cliente",
            linha=LinhaClientesDoze(nome="Ticket por cliente"),
            meses=clientes,
        ),
        legenda=LegendaDoze(
            bateu="Bateu a meta",
            abaixo="Abaixo da meta",
            projecao="Projeção",
            meta="Meta",
            realizado="Realizado",
            pct_meta="% da meta",
        ),
    )


# ---------- Participação ----------


def inteiros_que_somam_cem(valores: Sequence[Decimal]) -> list[Decimal]:
    """Percentuais inteiros que somam 100 (maior resto): o empilhado não passa nem falta."""
    total = sum(valores, ZERO)
    if total <= 0:
        return [ZERO for _ in valores]
    exatos = [v / total * CEM for v in valores]
    baixos = [e.to_integral_value(rounding="ROUND_FLOOR") for e in exatos]
    sobra = int(CEM - sum(baixos, ZERO))
    ordem = sorted(range(len(exatos)), key=lambda i: -(exatos[i] - baixos[i]))
    for i in ordem[:sobra]:
        baixos[i] += 1
    return baixos


def cartao_participacao(dados: DadosVendas, mes: date) -> CartaoVdParticipacao | None:
    meses = [m for m in meses_antes(mes, MESES_HISTORICO) if _por_linha(dados, [m])[0]]
    if len(meses) < 2:
        return None
    periodo, rotulos = _por_linha(dados, meses)
    if len(periodo) < 2:
        return None
    ordem = [k for k, _ in sorted(periodo.items(), key=lambda x: -x[1][0])]
    principais = ordem[:LINHAS_NO_GRAFICO] if len(ordem) > LINHAS_NO_GRAFICO + 1 else ordem
    outras = [k for k in ordem if k not in principais]
    nomes = [rotulos[k] for k in principais] + (["Outros"] if outras else [])
    colunas: list[list[Decimal]] = []
    for m in meses:
        do_mes, _ = _por_linha(dados, [m])
        valores = [do_mes.get(k, (ZERO, ZERO))[0] for k in principais]
        if outras:
            valores.append(sum((do_mes.get(k, (ZERO, ZERO))[0] for k in outras), ZERO))
        colunas.append(inteiros_que_somam_cem(valores))
    primeira = nomes[0]
    p0, p1 = colunas[0][0], colunas[-1][0]
    return CartaoVdParticipacao(
        id="participacao",
        tipo="vd-participacao",
        largura=12,
        titulo="Participação de cada linha nas vendas, mês a mês",
        explicacao_simples=(
            "Cada barra é o total vendido no mês, dividido pelas linhas de produto. A parte "
            f"mais escura é {primeira}, a linha que mais vende."
        ),
        explicacao=(
            "Participação de cada linha de produto no faturamento de cada mês (soma 100%). "
            + (
                f"{primeira} foi de {numero(p0)}% para {numero(p1)}% das vendas em "
                f"{len(meses)} meses."
                if p0 != p1
                else f"{primeira} ficou em {numero(p1)}% das vendas nos {len(meses)} meses."
            )
        ),
        regra="Sem status: é a composição das vendas.",
        rotulos=[rotulo_eixo(m) for m in meses],
        series=[
            SerieParticipacao(nome=n, valores=[col[i] for col in colunas])
            for i, n in enumerate(nomes)
        ],
    )


# ---------- clientes no fim do mês (também do painel Equipe) ----------


def corte_anterior(conn: Conexao, ctx: ContextoConsolidado, mp: MesPainel) -> date:
    """Dia em que o mês anterior completou os mesmos dias úteis do mês da tela até hoje
    (sem tantos dias úteis, o último dia dele). O sábado ou feriado com venda no mês
    anterior também conta."""
    anterior = mes_menos(mp.mes, 1)
    fim = ultimo_dia_do_mes(anterior)
    fer = feriados(conn, ctx.cliente_id, anterior, fim)
    contados, dia = 0, anterior
    while dia <= fim:
        if util(dia, fer, mp.dias_venda):
            contados += 1
            if contados == mp.du_passados:
                return dia
        dia += timedelta(days=1)
    return fim


def clientes_no_fim(
    conn: Conexao,
    ctx: ContextoConsolidado,
    mp: MesPainel,
    clientes: int,
    novos_anterior: Mapping[date, int],
) -> Decimal | None:
    """Clientes que vão ter comprado até o fim do mês: os de hoje × (clientes do mês
    anterior ÷ os que ele tinha no mesmo número de dias úteis). None sem mês anterior.

    `novos_anterior`: dia → clientes que compraram pela primeira vez no mês anterior."""
    if not mp.aberto:
        return Decimal(clientes)
    corte = corte_anterior(conn, ctx, mp)
    total = sum(novos_anterior.values())
    ate_corte = sum(n for d, n in novos_anterior.items() if d <= corte)
    if not total or not ate_corte:
        return None
    return Decimal(clientes) * total / ate_corte
