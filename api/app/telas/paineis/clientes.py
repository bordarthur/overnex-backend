"""COM-03 — Clientes e pedidos, no padrão visual M3.8 (mockup M3.7.0, cartões `cl-*`).
REGRAS PROVISÓRIAS: confirmar com o negócio (ver TODO.md); os limites estão em
app.telas.regras_m38.

Painel que não depende de saber quem é o cliente. Fontes e mês: ver base.py. Sem filtros
próprios.

- pedido: pedido distinto (no contrato e nas classes, o nome continua `atendimentos`);
  ticket: vendido ÷ pedidos; itens por pedido: pares pedido × produto distintos ÷ pedidos;
  valor por item: vendido ÷ itens;
- topo contra a média dos 12 meses fechados anteriores (não há orçado de pedidos nem de
  ticket), pela regra de 2% e 10% (regras_m38.status_contra). Pedidos do mês em aberto:
  a projeção no ritmo dos dias úteis; por dia útil: pedidos ÷ dias úteis passados (nos
  meses fechados, os dias úteis do mês, com os dias com venda que não são domingo);
- dia da semana: pedidos por dia de operação (as datas daquele dia da semana fora dos
  feriados) nos 3 meses fechados anteriores, contra os 3 antes deles: azul igual ou acima,
  amarelo abaixo, sem status o dia sem venda nos 3 de antes. Só os dias com venda;
- faixas de ticket nos 3 meses fechados anteriores: o ticket médio desses meses × ½, × 1 e
  × 2, arredondados a 2 algarismos (R$ 2.975 → 1.500, 3.000 e 6.000). O parâmetro
  `clientes.faixas_valor` ({"limites": [500, 2000, 5000, 10000]}), quando cadastrado, troca
  essas faixas pelas dele;
- curva ABC dos 12 meses fechados anteriores, pelo vendido de cada produto: A até 80% da
  receita acumulada, B até 95%, C o resto. Margem: vendido − custo (só os itens com custo);
- itens da curva: alerta na A com margem abaixo de 27%; na C, sem venda há mais de 90 dias
  (até o fim do último mês fechado). "vs 3 meses": vendido nos 3 meses fechados anteriores
  contra os 3 antes deles.

Sem fonte: o orçado de pedidos e de ticket (o topo e as séries comparam com a média) e a
curva de cada item 3 meses atrás (o mart guarda 13 meses de vendas): sem "mudou" nos itens e
nas curvas A e B, e sem o alerta da curva B ("caiu da A").
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from functools import cached_property
from itertools import pairwise
from typing import Any

from psycopg import sql

from app.core.db import Conexao
from app.farol.parametro import parametros_do_cliente, vigente
from app.seguranca.acesso import ContextoConsolidado
from app.telas.calendario import dias_uteis, feriados, ultimo_dia_do_mes
from app.telas.contrato import Status
from app.telas.moldura import UltimaCarga
from app.telas.padrao import ItemVgx
from app.telas.paineis.base import (
    Consulta,
    Conteudo,
    Fontes,
    MesPainel,
    Tipo,
    em_fileiras,
    escolher,
    fontes,
    ler_inicio,
    mes_painel,
    meses_antes,
    palpite_do_mes,
    parametros,
    rotulo,
    selecao,
    um_por_codigo,
    vendas_sql,
)
from app.telas.paineis.contrato import Cartao
from app.telas.paineis.contrato_clientes import (
    BarraFaixas,
    BarrasFaixas,
    BlocoAbc,
    BlocoAtendimentos,
    BlocosAbc,
    CartaoClAbc,
    CartaoClAtendTicket,
    CartaoClCesta,
    CartaoClDiaSemana,
    CartaoClFaixas,
    CartaoClItens,
    ClasseAbcCl,
    CurvaItens,
    DiaSemanaCl,
    FaixaTicket,
    ItemCurva,
    LegendaAtendTicket,
    LegendaCesta,
    LegendaDiaSemana,
    LinhaAbc,
    MarcaPareto,
    MediaAtendimentos,
    MesAtendimentosCl,
    Pareto,
    ReferenciaSerieCl,
    RotulosAbc,
    RotulosFaixas,
    SerieLinhaCl,
)
from app.telas.paineis.formato import CEM, SEMANA_NOME, brl, lista, nome_mes, plural, q, qtd
from app.telas.paineis.vendas import (
    com_sinal_pct,
    inteiros_que_somam_cem,
    item_contra,
    tendencia,
)
from app.telas.regras_m38 import (
    CL_DIAS_SEM_VENDA,
    CL_MARGEM_BAIXA,
    REGRA_CL_DIA_SEMANA,
    REGRA_CL_ITENS,
    REGRA_ORCADO,
    arredondado,
    status_dia_semana,
)
from app.telas.visao_geral.contra_referencia import rotulo_eixo
from app.telas.visao_geral.contrato import Trecho
from app.telas.visao_geral.texto import moeda, moeda_cheia, numero
from app.telas.visao_geral.vendas import filtro_empresa, mes_menos

MESES_HISTORICO = 12
MESES_SEMANA = 3
MESES_TENDENCIA = 6
# dias da semana em queda que a leitura cita, dos que mais perderam pedidos
QUEDAS_CITADAS = 2
# curva ABC: limites da receita acumulada
LIMITE_A = Decimal(80)
LIMITE_B = Decimal(95)
# linhas mostradas antes do "Ver todos" e o teto de linhas por curva na lista
PRIMEIRAS = 10
TETO_LINHAS = 300
# o ponto destacado na curva de itens ("10 primeiros: 52%"), com mais que o dobro de itens
DESTAQUE_PARETO = 10
SEMANA_CURTA = ("Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom")
ZERO = Decimal(0)


@dataclass(frozen=True)
class MesAtendimentos:
    valor: Decimal
    pedidos: int
    itens: int

    @property
    def ticket(self) -> Decimal | None:
        return self.valor / self.pedidos if self.pedidos else None

    @property
    def itens_por_pedido(self) -> Decimal | None:
        return Decimal(self.itens) / self.pedidos if self.pedidos else None

    @property
    def valor_item(self) -> Decimal | None:
        return self.valor / self.itens if self.itens else None


@dataclass(frozen=True)
class Produto:
    codigo: str
    nome: str
    linha: str | None
    valor: Decimal
    custo: Decimal
    # vendido nos 3 meses fechados anteriores e nos 3 antes deles
    recente: Decimal
    anterior: Decimal
    # vendido por mês (primeiro dia) e o último dia com venda, nos 12 meses fechados
    serie: Mapping[date, Decimal] = field(default_factory=dict)
    ultima: date | None = None

    @property
    def margem(self) -> Decimal | None:
        return (1 - self.custo / self.valor) * CEM if self.valor > 0 and self.custo else None


@dataclass
class DadosClientes:
    meses: dict[date, MesAtendimentos] = field(default_factory=dict)
    # dia → (vendido, atendimentos), nos 12 meses antes do mês da tela e nele
    dias: dict[date, tuple[Decimal, int]] = field(default_factory=dict)
    # índice da faixa → (atendimentos, vendido)
    faixas: dict[int, tuple[int, Decimal]] = field(default_factory=dict)
    # os limites das faixas usados na consulta (do parâmetro ou do ticket médio)
    limites: list[Decimal] = field(default_factory=list)
    produtos: list[Produto] = field(default_factory=list)


def _nomes_produtos(f: Fontes, ctx: ContextoConsolidado) -> sql.Composable:
    if not f.produtos:
        return sql.SQL("select null::text as codigo, null::text as nome where false")
    campos: Mapping[str, tuple[str, Tipo]] = {
        "codigo": ("codigo", "texto"),
        "nome": ("nome", "texto"),
    }
    return um_por_codigo(selecao(f.produtos, campos, filtro_empresa(ctx)), "nome")


def ler_dados(
    conn: Conexao, ctx: ContextoConsolidado, f: Fontes, mes: date, limites: list[Decimal] | None
) -> DadosClientes:
    """`consulta_dados` numa ida, já lida."""
    q_, p = consulta_dados(ctx, f, mes, limites)
    return dados_das_linhas(conn.execute(q_, p).fetchall())


# 2 algarismos significativos (1487,5 → 1500; 5950 → 6000)
_REDONDO = "round({x}, 1 - floor(log({x}))::int)"


def consulta_dados(
    ctx: ContextoConsolidado, f: Fontes, mes: date, limites: list[Decimal] | None
) -> Consulta:
    """Meses, dias, faixas de ticket e produtos numa consulta. `limites`: os do parâmetro
    `clientes.faixas_valor`; None, as faixas saem do ticket médio dos 3 meses."""
    faixas_do_ticket = ", ".join(_REDONDO.format(x=x) for x in ("(t / 2)", "t", "(t * 2)"))
    return (
        sql.SQL(
            """
            with v as materialized (
                select * from ({vendas}) t where dia >= %(de)s and dia < %(ate)s
            ),
            n as ({nomes}),
            p as (
                select pedido, sum(valor) as total
                  from v
                 where dia >= %(tres)s and dia < %(mes)s and pedido is not null
                 group by pedido
            ),
            l as (
                select coalesce(
                    %(limites)s::numeric[],
                    (select array[{faixas}] from (select avg(total) as t from p) a where t > 0)
                ) as limites
            ),
            pm as (
                select produto, date_trunc('month', dia)::date as mes, max(linha) as linha,
                       sum(valor) as valor, sum(custo) as custo, max(dia) as ultima
                  from v
                 where dia < %(mes)s and produto is not null
                 group by 1, 2
            )
            select 'mes' as parte, date_trunc('month', dia)::date as data, null::text as chave,
                   null::text as nome, null::text as linha,
                   sum(valor) as valor, null::numeric as custo,
                   count(distinct pedido) as pedidos,
                   count(distinct (pedido, produto)) as itens,
                   null::numeric as recente, null::numeric as anterior,
                   null::date[] as serie_meses, null::numeric[] as serie_valores
              from v group by 2
            union all
            select 'dia', dia, null, null, null, sum(valor), null, count(distinct pedido),
                   null, null, null, null, null
              from v group by dia
            union all
            select 'faixa', null, faixa::text, null, null, sum(total), null, count(*),
                   null, null, null, null, null
              from p
             cross join lateral (
                select count(*) as faixa from l, unnest(l.limites) lim(v) where p.total > lim.v
             ) x
             group by faixa
            union all
            select 'limite', null, i::text, null, null, lim, null, null, null, null, null,
                   null, null
              from l, unnest(l.limites) with ordinality u(lim, i)
            union all
            select 'produto', max(pm.ultima), pm.produto, max(n.nome), max(pm.linha),
                   sum(pm.valor), sum(pm.custo), null, null,
                   sum(pm.valor) filter (where pm.mes >= %(tres)s),
                   sum(pm.valor) filter (where pm.mes >= %(seis)s and pm.mes < %(tres)s),
                   array_agg(pm.mes order by pm.mes), array_agg(pm.valor order by pm.mes)
              from pm left join n on n.codigo = pm.produto
             group by pm.produto
            """
        ).format(
            vendas=vendas_sql(ctx, f),
            nomes=_nomes_produtos(f, ctx),
            faixas=sql.SQL(faixas_do_ticket),
        ),
        parametros(
            ctx,
            de=mes_menos(mes, MESES_HISTORICO),
            ate=ultimo_dia_do_mes(mes) + timedelta(days=1),
            mes=mes,
            tres=mes_menos(mes, MESES_SEMANA),
            seis=mes_menos(mes, 2 * MESES_SEMANA),
            limites=limites,
        ),
    )


def dados_das_linhas(rows: Iterable[Mapping[str, Any]]) -> DadosClientes:
    d = DadosClientes()
    limites: dict[int, Decimal] = {}
    for r in rows:
        valor = r["valor"] or ZERO
        if r["parte"] == "mes":
            d.meses[r["data"]] = MesAtendimentos(valor, r["pedidos"], r["itens"])
        elif r["parte"] == "dia":
            d.dias[r["data"]] = (valor, r["pedidos"])
        elif r["parte"] == "faixa":
            d.faixas[int(r["chave"])] = (r["pedidos"], valor)
        elif r["parte"] == "limite":
            limites[int(r["chave"])] = valor
        else:
            meses = r.get("serie_meses") or []
            valores = r.get("serie_valores") or []
            d.produtos.append(
                Produto(
                    codigo=r["chave"],
                    nome=rotulo(r["nome"]) if r["nome"] else r["chave"],
                    linha=rotulo(r["linha"]) if r["linha"] else None,
                    valor=valor,
                    custo=r["custo"] or ZERO,
                    recente=r["recente"] or ZERO,
                    anterior=r["anterior"] or ZERO,
                    serie={m: v or ZERO for m, v in zip(meses, valores, strict=False)},
                    ultima=r["data"],
                )
            )
    d.limites = [limites[i] for i in sorted(limites)]
    return d


def _parametro(conn: Conexao, ctx: ContextoConsolidado, chave: str, mes: date) -> Any:
    return vigente(parametros_do_cliente(conn, ctx.cliente_id), chave, mes)


def limites_faixas(valor: Any) -> list[Decimal] | None:
    """`clientes.faixas_valor`: {"limites": [500, 2000, ...]} em ordem crescente. None sem o
    parâmetro (ou com ele inválido): as faixas saem do ticket médio."""
    try:
        limites = [Decimal(str(x)) for x in valor["limites"]]
    except (TypeError, KeyError, ArithmeticError, ValueError):
        return None
    if not limites or limites != sorted(set(limites)) or limites[0] <= 0:
        return None
    return limites


def montar(
    ctx: ContextoConsolidado,
    escolhido: date | None,
    carga: UltimaCarga,
    pedidos: Mapping[str, str | None],
    a_decidir: bool = False,
) -> Conteudo:
    # nenhum filtro próprio: qualquer um é inválido
    for valor in pedidos.values():
        escolher(None, valor)
    conn = ctx.sessao.conn
    f = fontes(conn, ctx)
    if not f.vendas:
        return Conteudo()
    # a consulta principal vai na ida do panorama com o mês provável; só se relê se o
    # panorama disser outro mês
    palpite = palpite_do_mes(escolhido, carga.data_snapshot)
    limites_palpite = limites_faixas(_parametro(conn, ctx, "clientes.faixas_valor", palpite))
    inicio = ler_inicio(
        conn,
        ctx,
        f,
        escolhido,
        com_vendedores=False,
        junto={"dados": consulta_dados(ctx, f, palpite, limites_palpite)},
    )
    panorama = inicio.panorama
    mes = panorama.mes
    if mes is None or panorama.ultimo_dia is None:
        return Conteudo()
    fechado = mes < carga.data_snapshot.replace(day=1)
    mp = mes_painel(conn, ctx, mes, panorama.ultimo_dia, fechado, panorama.dias_venda)
    limites = limites_faixas(_parametro(conn, ctx, "clientes.faixas_valor", mes))
    if "dados" in inicio.junto and mes == palpite:
        dados = dados_das_linhas(inicio.junto["dados"])
    else:
        dados = ler_dados(conn, ctx, f, mes, limites)
    atual = dados.meses.get(mes)
    if atual is None or not atual.pedidos:
        return Conteudo()

    fer = feriados(conn, ctx.cliente_id, mes_menos(mes, MESES_HISTORICO), mes)
    c = Calculo(mp=mp, dados=dados, atual=atual, feriados=frozenset(fer | mp.feriados))
    curva = curva_abc(dados.produtos)
    cartoes: list[Cartao | None] = [cartao_atend_ticket(c)]
    if curva is not None:
        cartoes += [cartao_abc(c, curva), cartao_itens(c, curva)]
    cartoes += [
        cartao_dia_semana(c),
        cartao_faixas(c, do_cadastro=limites is not None),
        cartao_cesta(c),
    ]
    return Conteudo(
        destaques=destaques(c),
        cartoes=em_fileiras([x for x in cartoes if x is not None]),
    )


# ---------- cálculo ----------


@dataclass(frozen=True)
class DiaDaSemana:
    dia: int
    # atendimentos por dia de operação
    recente: Decimal
    anterior: Decimal | None
    ticket: Decimal | None


def _datas(de: date, ate: date, dia: int, fer: Iterable[date]) -> int:
    """Datas do dia da semana `dia` de `de` a `ate` (exclusive), fora dos feriados."""
    fora = set(fer)
    n, d = 0, de
    while d < ate:
        if d.weekday() == dia and d not in fora:
            n += 1
        d += timedelta(days=1)
    return n


def por_dia_da_semana(dados: DadosClientes, mes: date, fer: Iterable[date]) -> list[DiaDaSemana]:
    fora = set(fer)
    tres, seis = mes_menos(mes, MESES_SEMANA), mes_menos(mes, 2 * MESES_SEMANA)
    resultado: list[DiaDaSemana] = []
    for dia in range(7):
        recentes = [
            (v, p) for d, (v, p) in dados.dias.items() if tres <= d < mes and d.weekday() == dia
        ]
        antes = [p for d, (_, p) in dados.dias.items() if seis <= d < tres and d.weekday() == dia]
        pedidos = sum(p for _, p in recentes)
        n = _datas(tres, mes, dia, fora)
        if not pedidos or not n:
            continue
        n_antes = _datas(seis, tres, dia, fora)
        resultado.append(
            DiaDaSemana(
                dia=dia,
                recente=Decimal(pedidos) / n,
                anterior=Decimal(sum(antes)) / n_antes if antes and n_antes else None,
                ticket=sum((v for v, _ in recentes), ZERO) / pedidos,
            )
        )
    return resultado


def _media(valores: Iterable[Decimal]) -> Decimal | None:
    vs = list(valores)
    return sum(vs, ZERO) / len(vs) if vs else None


@dataclass
class Calculo:
    mp: MesPainel
    dados: DadosClientes
    atual: MesAtendimentos
    # do primeiro mês do histórico ao fim do mês da tela
    feriados: frozenset[date]

    @property
    def mes(self) -> date:
        return self.mp.mes

    @property
    def nome(self) -> str:
        """Outubro"""
        return nome_mes(self.mes).capitalize()

    @property
    def hoje(self) -> str:
        """12/10 (a última venda; no mês fechado, o último dia)"""
        return f"{self.mp.ultimo_dia:%d/%m}"

    @cached_property
    def historico(self) -> list[date]:
        """Os 12 meses antes do da tela com pedido."""
        return [
            m
            for m in meses_antes(self.mes, MESES_HISTORICO)
            if m in self.dados.meses and self.dados.meses[m].pedidos
        ]

    @property
    def n(self) -> int:
        return len(self.historico)

    @property
    def de_meses(self) -> str:
        """ "12 meses" (ou menos, com histórico curto)"""
        return plural(self.n, "mês", "meses")

    def mes_(self, m: date) -> MesAtendimentos:
        return self.dados.meses[m]

    @cached_property
    def projecao(self) -> Decimal:
        return self.mp.projetar(Decimal(self.atual.pedidos))

    @cached_property
    def com_venda(self) -> frozenset[date]:
        return frozenset(d for d, (_, p) in self.dados.dias.items() if p)

    def du(self, m: date) -> int:
        """Dias úteis do mês fechado; no da tela, os passados."""
        if m == self.mes:
            return self.mp.du_passados
        return dias_uteis(m, ultimo_dia_do_mes(m), self.feriados, self.com_venda)

    def por_du(self, m: date) -> Decimal | None:
        du = self.du(m)
        return Decimal(self.mes_(m).pedidos) / du if du else None

    @cached_property
    def media_atend(self) -> Decimal | None:
        return _media(Decimal(self.mes_(m).pedidos) for m in self.historico)

    @cached_property
    def media_ticket(self) -> Decimal | None:
        return _media(t for m in self.historico if (t := self.mes_(m).ticket) is not None)

    @cached_property
    def com_itens(self) -> list[date]:
        return [m for m in self.historico if self.mes_(m).itens]

    @cached_property
    def media_itens(self) -> Decimal | None:
        return _media(i for m in self.com_itens if (i := self.mes_(m).itens_por_pedido))

    @cached_property
    def media_por_du(self) -> Decimal | None:
        return _media(v for m in self.historico if (v := self.por_du(m)) is not None)

    @property
    def tendencia_meses(self) -> list[date]:
        return [*self.historico[-(MESES_TENDENCIA - 1) :], self.mes]

    @cached_property
    def semana(self) -> list[DiaDaSemana]:
        return por_dia_da_semana(self.dados, self.mes, self.feriados)

    @property
    def periodo_atual(self) -> str:
        """ "de 1º a 12/10" ou "no mês inteiro"."""
        return f"de 1º a {self.hoje}" if self.mp.aberto else "no mês inteiro"


def _sobre(valor: Decimal, referencia: Decimal) -> str:
    """Antes de "média": "2,1% acima da", "5,9% abaixo da", "igual à"."""
    d = arredondado((valor / referencia - 1) * CEM, 1)
    if d == 0:
        return "igual à"
    return f"{numero(abs(d), 1)}% {'acima' if d > 0 else 'abaixo'} da"


def _pct_int(v: Decimal) -> str:
    return numero(arredondado(v, 0)) + "%"


# ---------- topo ----------


def destaques(c: Calculo) -> list[ItemVgx]:
    mes, atual, n = c.mes, c.atual, c.n
    meses_t = c.tendencia_meses
    passados = meses_t[:-1]
    nome_media = f"Média de {c.de_meses}"
    itens: list[ItemVgx] = []

    ticket = atual.ticket
    if ticket is not None:
        media = c.media_ticket
        primeiro = c.mes_(c.historico[0]).ticket if c.historico else None
        explicacao = (
            "Quanto vale, em média, cada pedido (ou cupom, ou ordem de serviço): o "
            "faturado dividido pelo número de pedidos. Em "
            f"{nome_mes(mes)}, {c.periodo_atual}."
        )
        if media:
            explicacao += (
                f" Está {_sobre(ticket, media)} média dos últimos {c.de_meses} "
                f"({moeda_cheia(media)}): sem orçado de ticket, a referência é essa média."
            )
        if primeiro is not None and n > 1:
            dif = ticket - primeiro
            if arredondado(dif, 0):
                verbo = "subiu" if dif > 0 else "caiu"
                explicacao += f" Desde {rotulo_eixo(c.historico[0])}, {verbo} {moeda_cheia(dif)}."
        explicacao += " O gráfico mostra os últimos 6 meses contra a média (tracejado)."
        itens.append(
            item_contra(
                "Ticket médio",
                brl(ticket, compacto=False),
                ticket,
                media,
                f"média de {c.de_meses} {moeda_cheia(media)}" if media else "vendido ÷ pedidos",
                REGRA_ORCADO,
                explicacao,
                tendencia(
                    meses_t,
                    [c.mes_(m).ticket or ZERO for m in meses_t],
                    None if media is None else [media] * len(meses_t),
                    "brl",
                    0,
                    "Ticket médio",
                    nome_media,
                ),
            )
        )

    media = c.media_atend
    curto_mes = rotulo_eixo(mes).split("-")[0]
    if c.mp.aberto:
        rotulo_ = "Projeção de pedidos"
        explicacao = (
            f"Quantos pedidos {nome_mes(mes)} deve fechar se o ritmo dos "
            f"{c.mp.du_passados} primeiros dias úteis continuar ({numero(Decimal(atual.pedidos))} "
            f"até {c.hoje})."
        )
        nome_real = f"Pedidos ({curto_mes}: projeção)"
    else:
        rotulo_ = "Pedidos do mês"
        explicacao = f"Quantos pedidos houve em {nome_mes(mes)}."
        nome_real = "Pedidos"
    if media:
        explicacao += (
            f" Sem orçado de pedidos, compara com a média dos últimos {c.de_meses} "
            f"({numero(media)}). É a mesma conta dos pedidos em Vendas."
        )
    explicacao += " O gráfico mostra os últimos 6 meses" + (
        f"; {curto_mes} é a projeção." if c.mp.aberto else "."
    )
    itens.append(
        item_contra(
            rotulo_,
            qtd(c.projecao),
            arredondado(c.projecao, 0),
            media,
            f"média de {c.de_meses} {numero(media)}" if media else "pedidos no mês",
            REGRA_ORCADO,
            explicacao,
            tendencia(
                meses_t,
                [Decimal(c.mes_(m).pedidos) for m in passados] + [c.projecao],
                None if media is None else [media] * len(meses_t),
                "qtd",
                0,
                nome_real,
                nome_media,
            ),
            tela_destino="vendas",
        )
    )

    cesta = atual.itens_por_pedido
    if cesta is not None and atual.itens:
        media = c.media_itens
        explicacao = "Quantos itens diferentes entram, em média, em cada pedido."
        if media:
            explicacao += (
                f" Sem orçado, compara com a média dos últimos {c.de_meses} ({numero(media, 1)})."
            )
        explicacao += (
            " Veja Itens por pedido e valor por item, no fim da tela: se a cesta encolhe "
            "e o ticket não cai, cada item ficou mais caro."
        )
        com_itens = [m for m in meses_t if c.mes_(m).itens]
        itens.append(
            item_contra(
                "Itens por pedido",
                qtd(cesta, 1),
                arredondado(cesta, 1),
                None if media is None else arredondado(media, 1),
                f"média de {c.de_meses} {numero(media, 1)}" if media else "itens diferentes",
                REGRA_ORCADO,
                explicacao,
                tendencia(
                    com_itens,
                    [c.mes_(m).itens_por_pedido or ZERO for m in com_itens],
                    None if media is None else [media] * len(com_itens),
                    "qtd",
                    1,
                    "Itens por pedido",
                    nome_media,
                ),
            )
        )

    por_du = c.por_du(mes)
    if por_du is not None:
        media = c.media_por_du
        explicacao = (
            f"Pedidos {c.periodo_atual} divididos pelos {c.mp.du_passados} dias úteis do "
            f"período: {numero(por_du)} por dia"
        )
        explicacao += (
            f", contra {numero(media)} na média dos últimos {c.de_meses} (sem orçado)."
            if media
            else "."
        )
        fortes = sorted(c.semana, key=lambda s: -s.recente)[:2]
        if len(fortes) == 2:
            nomes = [SEMANA_NOME[s.dia] for s in sorted(fortes, key=lambda s: s.dia)]
            explicacao += (
                f" {lista(nomes)} costumam ser os dias mais fortes (veja Movimento por dia da "
                "semana)."
            )
        com_du = [m for m in meses_t if c.por_du(m) is not None]
        itens.append(
            item_contra(
                "Pedidos por dia útil",
                qtd(por_du),
                arredondado(por_du, 0),
                None if media is None else arredondado(media, 0),
                f"média de {c.de_meses} {numero(media)}" if media else "pedidos ÷ dias úteis",
                REGRA_ORCADO,
                explicacao,
                tendencia(
                    com_du,
                    [c.por_du(m) or ZERO for m in com_du],
                    None if media is None else [media] * len(com_du),
                    "qtd",
                    0,
                    "Pedidos por dia útil",
                    nome_media,
                ),
            )
        )
    return itens


# ---------- Pedidos e ticket médio ----------


def _serie_media(
    rotulos: list[str], media: Decimal | None, casas: int, rotulo_: str
) -> ReferenciaSerieCl | None:
    if media is None:
        return None
    return ReferenciaSerieCl(
        tipo="media", nome="Média", valores=[q(media, casas)] * len(rotulos), rotulo=rotulo_
    )


def _titulos(c: Calculo, meses: Sequence[date]) -> list[str]:
    titulos = [rotulo_eixo(m) for m in meses]
    if c.mp.aberto and meses and meses[-1] == c.mes:
        titulos[-1] += f" · até {c.hoje}"
    return titulos


def cartao_atend_ticket(c: Calculo) -> CartaoClAtendTicket | None:
    if not c.historico:
        return None
    mes, atual = c.mes, c.atual
    media = c.media_atend
    meses = [
        MesAtendimentosCl(rotulo=rotulo_eixo(m), valor=Decimal(c.mes_(m).pedidos))
        for m in c.historico
    ]
    meses.append(
        MesAtendimentosCl(
            rotulo=rotulo_eixo(mes),
            valor=q(c.projecao, 0),
            atual=True,
            ate=Decimal(atual.pedidos),
            titulo=f"{rotulo_eixo(mes)} · este mês" if c.mp.aberto else rotulo_eixo(mes),
        )
    )
    proj = arredondado(c.projecao, 0)
    leitura = [
        Trecho(
            texto=(
                f"{c.nome} deve fechar com {numero(proj)} pedidos"
                if c.mp.aberto
                else f"{c.nome} fechou com {numero(proj)} pedidos"
            ),
            destaque=True,
        )
    ]
    resto = ""
    if media:
        resto += f", {_sobre(proj, media)} média de {c.de_meses}"
    todos = [c.mes_(m).pedidos for m in c.historico] + [proj]
    if len(todos) > 2 and proj <= min(todos[:-1]):
        resto += f" e o menor número dos últimos {len(todos)} meses"
    elif len(todos) > 2 and proj >= max(todos[:-1]):
        resto += f" e o maior número dos últimos {len(todos)} meses"
    resto += "."
    if c.mp.aberto:
        resto += f" Até {c.hoje} foram {numero(Decimal(atual.pedidos))}."
    leitura.append(Trecho(texto=resto))

    meses_t = [*c.historico, mes]
    rotulos = [rotulo_eixo(m) for m in meses_t]
    tickets = [c.mes_(m).ticket or ZERO for m in meses_t]
    media_t = c.media_ticket
    ticket = tickets[-1]
    leitura_t: list[Trecho] = []
    if media_t:
        acima = arredondado(ticket, 0) >= arredondado(media_t, 0)
        leitura_t = [
            Trecho(
                texto=f"O ticket está {'acima' if acima else 'abaixo'} da média de {c.de_meses}",
                destaque=True,
            ),
            Trecho(
                texto=f": {moeda_cheia(ticket)} em {nome_mes(mes)}, contra {moeda_cheia(media_t)}."
            ),
        ]
        dif = ticket - tickets[0]
        if len(tickets) > 2 and arredondado(dif, 0):
            leitura_t.append(
                Trecho(
                    texto=f" Desde {rotulos[0]}, {'subiu' if dif > 0 else 'caiu'} "
                    f"{moeda_cheia(dif)}."
                )
            )
    explicacao = (
        "Pedidos (ou cupons, ou ordens de serviço) de cada mês e o ticket médio "
        f"(faturado ÷ pedidos). {c.nome}: "
        + (
            f"{numero(Decimal(atual.pedidos))} pedidos até {c.hoje} e a projeção de "
            f"{numero(proj)} no ritmo dos {c.mp.du_passados} primeiros dias úteis."
            if c.mp.aberto
            else f"{numero(proj)} pedidos no mês."
        )
        + " Os meses fechados ficam em cinza: o gráfico conta a história, e o julgamento está "
        "nos cartões de cima. Sem orçado de pedidos e de ticket, as referências são as "
        f"médias dos últimos {c.de_meses}."
    )
    return CartaoClAtendTicket(
        id="atend-ticket",
        tipo="cl-atend-ticket",
        largura=12,
        titulo="Pedidos e ticket médio",
        explicacao_simples=(
            "Pense no faturamento como pedidos vezes ticket. À esquerda, quantos "
            "pedidos houve em cada mês; o mês corrente tem o azul cheio do que já "
            "aconteceu e o listrado de onde ele deve chegar. O tracejado é a média. À direita, "
            "quanto vale cada pedido, contra a média (o tracejado)."
        ),
        explicacao=explicacao,
        regra=(
            "Sem status no gráfico: o status está nos cartões Ticket médio e Projeção de pedidos."
        ),
        atendimentos=BlocoAtendimentos(
            titulo="Pedidos por mês",
            apoio="pedidos",
            meses=meses,
            media=(
                None
                if media is None
                else MediaAtendimentos(valor=q(media, 1), nome="Média", rotulo=numero(media))
            ),
            leitura=leitura,
        ),
        ticket=SerieLinhaCl(
            titulo="Ticket médio por pedido",
            apoio="R$ por pedido",
            nome="Ticket médio",
            rotulos=rotulos,
            titulos=_titulos(c, meses_t),
            valores=[q(t, 0) for t in tickets],
            unidade="brl",
            casas=0,
            referencia=_serie_media(rotulos, media_t, 0, moeda_cheia(media_t) if media_t else ""),
            leitura=leitura_t,
        ),
        legenda=LegendaAtendTicket(
            ate=f"{c.nome} até hoje" if c.mp.aberto else c.nome,
            projecao="Projeção",
            media=f"Média de {c.de_meses}",
            orcado=None,
            atendimentos="Pedidos",
            ate_hoje=f"Até {c.hoje}",
        ),
    )


# ---------- Curva ABC ----------


@dataclass(frozen=True)
class ItemAbc:
    p: Produto
    classe: str
    # posição na fila da receita (1º é o que mais vende)
    rank: int
    # receita acumulada até este item, em % do total
    acumulado: Decimal


def curva_abc(produtos: list[Produto]) -> list[ItemAbc] | None:
    """Produtos com venda, do que mais vende para o que menos vende, com a classe."""
    validos = sorted((p for p in produtos if p.valor > 0), key=lambda p: (-p.valor, p.codigo))
    total = sum((p.valor for p in validos), ZERO)
    if len(validos) < 3 or total <= 0:
        return None
    itens: list[ItemAbc] = []
    antes = ZERO
    for k, p in enumerate(validos, start=1):
        # a classe é a do ponto em que o item começa: o que cruza 80% ainda é A
        classe = "A" if antes < LIMITE_A else "B" if antes < LIMITE_B else "C"
        antes += p.valor / total * CEM
        itens.append(ItemAbc(p=p, classe=classe, rank=k, acumulado=antes))
    return itens


_CLASSES = {
    "A": ("Proteger", "Nunca pode faltar. Acompanhe preço, custo e estoque toda semana."),
    "B": ("Desenvolver", "Podem subir para a A com exposição, oferta e venda casada."),
    "C": ("Enxugar", "Muitos itens e pouca receita: revise o catálogo ou o cardápio."),
}


def _tem_custo(p: Produto) -> bool:
    return p.custo > 0


def _margem_rs(itens: Iterable[ItemAbc]) -> Decimal:
    return sum((i.p.valor - i.p.custo for i in itens if _tem_custo(i.p)), ZERO)


def _sem_venda_ha(c: Calculo, p: Produto) -> int | None:
    """Dias sem venda até o fim do último mês fechado."""
    if p.ultima is None:
        return None
    return (c.mes - timedelta(days=1) - p.ultima).days


def _parado(c: Calculo, p: Produto) -> bool:
    dias = _sem_venda_ha(c, p)
    return dias is not None and dias > CL_DIAS_SEM_VENDA


@dataclass(frozen=True)
class Curvas:
    """As curvas presentes, na ordem, com os percentuais inteiros de cada linha."""

    letras: list[str]
    itens: dict[str, list[ItemAbc]]
    pct_itens: dict[str, int]
    pct_receita: dict[str, int]
    # None sem custo
    pct_margem: dict[str, int] | None


def curvas(curva: list[ItemAbc]) -> Curvas:
    letras = [x for x in _CLASSES if any(i.classe == x for i in curva)]
    por = {x: [i for i in curva if i.classe == x] for x in letras}

    def inteiros(valores: list[Decimal]) -> dict[str, int]:
        return dict(zip(letras, (int(v) for v in inteiros_que_somam_cem(valores)), strict=True))

    margens = [max(_margem_rs(por[x]), ZERO) for x in letras]
    com_custo = any(_tem_custo(i.p) for i in curva) and sum(margens, ZERO) > 0
    return Curvas(
        letras=letras,
        itens=por,
        pct_itens=inteiros([Decimal(len(por[x])) for x in letras]),
        pct_receita=inteiros([sum((i.p.valor for i in por[x]), ZERO) for x in letras]),
        pct_margem=inteiros(margens) if com_custo else None,
    )


def _janela(c: Calculo) -> str:
    """ "out-25 a set-26": os 12 meses fechados."""
    meses = meses_antes(c.mes, MESES_HISTORICO)
    return f"{rotulo_eixo(meses[0])} a {rotulo_eixo(meses[-1])}"


def cartao_abc(c: Calculo, curva: list[ItemAbc]) -> CartaoClAbc:
    cv = curvas(curva)
    n = len(curva)
    total = sum((i.p.valor for i in curva), ZERO)
    classes: list[ClasseAbcCl] = []
    for x in cv.letras:
        k = len(cv.itens[x])
        acao, texto = _CLASSES[x]
        parados = sum(1 for i in cv.itens[x] if _parado(c, i.p)) if x == "C" else 0
        classes.append(
            ClasseAbcCl(
                id=x,
                nome=f"Curva {x}",
                acao=acao,
                itens=k,
                rotulo_itens=plural(k, "item", "itens"),
                pct_itens=cv.pct_itens[x],
                pct_receita=cv.pct_receita[x],
                pct_margem=None if cv.pct_margem is None else cv.pct_margem[x],
                texto=texto,
                mudou=(
                    f"{numero(Decimal(parados))} sem venda há mais de {CL_DIAS_SEM_VENDA} dias"
                    if parados
                    else None
                ),
                zona=f"{x} · {plural(k, 'item', 'itens')}",
                link="Ver o item" if k == 1 else f"Ver os {numero(Decimal(k))} itens",
            )
        )
    linhas = [
        LinhaAbc(id="itens", rotulo="Itens", total=plural(n, "item", "itens")),
        LinhaAbc(id="receita", rotulo="Receita", total=moeda(total)),
    ]
    if cv.pct_margem is not None:
        linhas.append(LinhaAbc(id="margem", rotulo="Margem bruta", total=moeda(_margem_rs(curva))))

    primeira = cv.letras[0]
    leitura_peso = [
        Trecho(
            texto=f"{cv.pct_itens[primeira]}% dos itens fazem {cv.pct_receita[primeira]}% da "
            "receita",
            destaque=True,
        ),
        Trecho(
            texto=(
                f" e {cv.pct_margem[primeira]}% da margem." if cv.pct_margem is not None else "."
            )
        ),
    ]
    if "C" in cv.letras:
        leitura_peso.append(
            Trecho(
                texto=f" A curva C tem {cv.pct_itens['C']}% dos itens e faz "
                f"{cv.pct_receita['C']}% da receita."
            )
        )
    leitura_itens: list[Trecho] = []
    destaque: MarcaPareto | None = None
    if n > 2 * DESTAQUE_PARETO:
        topo = curva[DESTAQUE_PARETO - 1].acumulado
        destaque = MarcaPareto(
            apos=DESTAQUE_PARETO, rotulo=f"{DESTAQUE_PARETO} primeiros: {_pct_int(topo)}"
        )
        leitura_itens.append(
            Trecho(
                texto=f"Os {DESTAQUE_PARETO} primeiros itens fazem {_pct_int(topo)} da receita.",
                destaque=True,
            )
        )
    if "C" in cv.letras:
        itens_c = cv.itens["C"]
        receita_c = sum((i.p.valor for i in itens_c), ZERO)
        texto = (
            f" Os {numero(Decimal(len(itens_c)))} da curva C, somados, fazem {cv.pct_receita['C']}%"
        )
        primeiro = curva[0].p
        if receita_c < primeiro.valor:
            texto += f": menos que o 1º item sozinho ({primeiro.nome}, {moeda(primeiro.valor)})."
        else:
            texto += " da receita."
        leitura_itens.append(Trecho(texto=texto.lstrip() if not leitura_itens else texto))

    cortes: list[MarcaPareto] = []
    contados = 0
    for x in cv.letras[:-1]:
        contados += len(cv.itens[x])
        cortes.append(MarcaPareto(apos=contados, rotulo=_pct_int(curva[contados - 1].acumulado)))
    return CartaoClAbc(
        id="abc",
        tipo="cl-abc",
        largura=12,
        titulo="Curva ABC dos itens",
        explicacao_simples=(
            "Pense numa fila com todos os itens que a empresa vende, do que mais vende ao que "
            "menos vende. Os primeiros da fila (a curva A, em cinza escuro) são poucos e fazem "
            "quase toda a receita: esses nunca podem faltar. Os últimos (a curva C, em cinza "
            "claro) são muitos e quase não vendem. As faixas mostram como a fatia de cada curva "
            "muda quando se olha para a quantidade de itens, para a receita e para a margem."
        ),
        explicacao=(
            f"Os itens vendidos nos últimos {MESES_HISTORICO} meses ({_janela(c)}), ordenados "
            "pela receita. A curva A são os primeiros, até somarem 80% da receita; a B, os que "
            "levam de 80% a 95%; a C, o resto. "
            + (
                "A margem é a margem bruta de cada item (receita menos o custo da mercadoria). "
                if cv.pct_margem is not None
                else "Sem o custo dos itens na fonte, a margem não aparece. "
            )
            + "Vale para qualquer negócio: prato, peça, serviço ou produto."
        ),
        regra=(
            "Sem status: é a composição da receita. O alerta fica em cada item, na lista de baixo."
        ),
        classes=classes,
        linhas=linhas,
        blocos=BlocosAbc(
            peso=BlocoAbc(
                titulo="Quanto cada curva pesa",
                apoio=f"últimos {MESES_HISTORICO} meses",
                leitura=leitura_peso,
            ),
            itens=BlocoAbc(
                titulo="Cada item, do que mais vende ao que menos vende",
                apoio=f"{plural(n, 'item', 'itens')} · linha: receita acumulada",
                leitura=leitura_itens,
            ),
        ),
        pareto=Pareto(
            nomes=[i.p.nome for i in curva],
            receitas=[q(i.p.valor, 0) for i in curva],
            acumulado=[q(i.acumulado, 1) for i in curva],
            classes=[i.classe for i in curva],
            cortes=cortes,
            destaque=destaque,
        ),
        rotulos=RotulosAbc(
            itens="Itens",
            receita="Receita",
            margem="Margem",
            acumulado="Receita acumulada",
            receita_item=f"Receita {MESES_HISTORICO} meses",
        ),
    )


# ---------- Itens da curva ----------


def item_curva(c: Calculo, i: ItemAbc) -> ItemCurva:
    p = i.p
    meses = meses_antes(c.mes, MESES_HISTORICO)
    sem_venda = p.recente <= 0
    vs3 = q((p.recente / p.anterior - 1) * CEM, 1) if not sem_venda and p.anterior > 0 else None
    margem = p.margem
    status: Status | None = None
    motivo: str | None = None
    if i.classe == "A" and margem is not None and arredondado(margem, 1) < CL_MARGEM_BAIXA:
        status, motivo = "atencao", "margem baixa: rever preço ou custo"
    elif i.classe == "C" and _parado(c, p):
        status = "atencao"
        motivo = f"sem venda há mais de {CL_DIAS_SEM_VENDA} dias: avaliar tirar do catálogo"
    return ItemCurva(
        rank=i.rank,
        nome=p.nome,
        linha=p.linha or "",
        receita=q(p.valor, 0),
        acum=q(i.acumulado, 1),
        margem=None if margem is None else q(margem, 1),
        serie=[q(p.serie.get(m, ZERO), 0) for m in meses],
        vs3=vs3,
        sem_venda="sem venda" if sem_venda else None,
        status=status,
        motivo=motivo,
    )


def _leitura_curva(c: Calculo, x: str, itens: list[ItemAbc], cv: Curvas) -> list[Trecho]:
    k = len(itens)
    de_k = f"{numero(Decimal(k))}"
    if x == "A":
        baixas = [
            i
            for i in itens
            if (m := i.p.margem) is not None and arredondado(m, 1) < CL_MARGEM_BAIXA
        ]
        if baixas:
            b = baixas[0]
            return [
                Trecho(
                    texto=f"{len(baixas)} dos {de_k} itens da curva A deixam pouca margem",
                    destaque=True,
                ),
                Trecho(
                    texto=f" (abaixo de {numero(CL_MARGEM_BAIXA)}%): vendem muito e deixam pouco. "
                    f"O maior deles é {b.p.nome}, {b.rank}º item da empresa, com "
                    f"{numero(b.p.margem or ZERO, 1)}% de margem."
                ),
            ]
        if cv.pct_margem is not None:
            return [
                Trecho(
                    texto=f"Os {de_k} itens da curva A deixam margem de "
                    f"{numero(CL_MARGEM_BAIXA)}% ou mais",
                    destaque=True,
                ),
                Trecho(texto=f" e fazem {cv.pct_receita['A']}% da receita."),
            ]
    if x == "C":
        parados = sum(1 for i in itens if _parado(c, i.p))
        if parados:
            return [
                Trecho(
                    texto=f"{parados} dos {de_k} itens da curva C não vendem há mais de "
                    f"{CL_DIAS_SEM_VENDA} dias",
                    destaque=True,
                ),
                Trecho(
                    texto=": são os primeiros candidatos a sair do catálogo. A curva C inteira "
                    f"faz {cv.pct_receita['C']}% da receita."
                ),
            ]
    leitura = [
        Trecho(
            texto=f"Os {de_k} itens da curva {x} fazem {cv.pct_receita[x]}% da receita",
            destaque=True,
        ),
        Trecho(texto="."),
    ]
    cresceram = [
        ((i.p.recente / i.p.anterior - 1) * CEM, i)
        for i in itens
        if i.p.recente > 0 and i.p.anterior > 0 and i.p.recente > i.p.anterior
    ]
    if x == "B" and cresceram:
        v, i = max(cresceram, key=lambda t: t[0])
        leitura.append(
            Trecho(
                texto=f" O que mais cresceu contra os {MESES_SEMANA} meses anteriores foi "
                f"{i.p.nome} ({com_sinal_pct(v)})."
            )
        )
    return leitura


def cartao_itens(c: Calculo, curva: list[ItemAbc]) -> CartaoClItens:
    cv = curvas(curva)
    lista_curvas: list[CurvaItens] = []
    for x in cv.letras:
        itens = cv.itens[x]
        k = len(itens)
        if x == "C":
            # do que menos vende, com os sem venda primeiro
            ordem = sorted(itens, key=lambda i: (i.p.recente > 0, i.p.valor, -i.rank))
        else:
            ordem = itens
        linhas = [item_curva(c, i) for i in ordem[:TETO_LINHAS]]
        if len(linhas) <= PRIMEIRAS:
            ver_todos = None
        elif len(linhas) == k:
            ver_todos = f"Ver todos os {numero(Decimal(k))} itens"
        else:
            ver_todos = f"Ver os {numero(Decimal(len(linhas)))} primeiros"
        lista_curvas.append(
            CurvaItens(
                id=x,
                opcao=f"Curva {x} · {numero(Decimal(k))}",
                titulo=f"Itens da curva {x}",
                acao=_CLASSES[x][0],
                resumo=(
                    f"{plural(k, 'item', 'itens')}, do que "
                    + ("menos vende" if x == "C" else "mais vende")
                ),
                total=k,
                linhas=linhas,
                ver_todos=ver_todos,
                leitura=_leitura_curva(c, x, itens, cv),
            )
        )
    tres = meses_antes(c.mes, MESES_SEMANA)
    seis = meses_antes(tres[0], MESES_SEMANA)
    return CartaoClItens(
        id="itens-abc",
        tipo="cl-itens",
        largura=12,
        titulo="Itens da curva",
        explicacao_simples=(
            "A lista dos itens de cada curva, com a receita do ano, quanto ela soma desde o "
            "primeiro item (acumulado), a margem e o desenho dos últimos 12 meses. A linha com "
            "o losango laranja pede uma ação: o motivo está embaixo do nome. Use a chave para "
            "trocar de curva."
        ),
        explicacao=(
            f"Receita e margem bruta dos últimos {MESES_HISTORICO} meses ({_janela(c)}). "
            '"Acumulado" é a parte da receita total somada do 1º item até ele. "vs 3 meses" '
            f"compara a receita de {rotulo_eixo(tres[0])} a {rotulo_eixo(tres[-1])} com a de "
            f"{rotulo_eixo(seis[0])} a {rotulo_eixo(seis[-1])}. A curva C vem do que menos "
            "vende para o que mais vende, para começar pelo que pode sair do catálogo."
            + (
                f" A lista mostra até {TETO_LINHAS} itens por curva."
                if any(len(cv.itens[x]) > TETO_LINHAS for x in cv.letras)
                else ""
            )
        ),
        regra=REGRA_CL_ITENS,
        rotulo_chave="Escolher a curva",
        curvas=lista_curvas,
        colunas=[
            "#",
            "Item",
            f"Receita {MESES_HISTORICO} meses",
            "Acumulado",
            "Margem",
            f"{MESES_HISTORICO} meses",
            f"vs {MESES_SEMANA} meses",
        ],
        primeiras=PRIMEIRAS,
        ver_menos=f"Mostrar só os {PRIMEIRAS} primeiros",
        periodo=f"receita e margem dos últimos {MESES_HISTORICO} meses",
    )


# ---------- Movimento por dia da semana ----------


def _meses_texto(meses: Sequence[date]) -> str:
    """ "jul, ago e set"."""
    return lista([rotulo_eixo(m).split("-")[0] for m in meses])


def _nomes_dos_dias(dias: Iterable[int]) -> str:
    """ "Quinta e sexta": só o primeiro com maiúscula."""
    nomes = [SEMANA_NOME[d] for d in dias]
    return lista([*nomes[:1], *(n.lower() for n in nomes[1:])])


def _leitura_dia_semana(
    forte: DiaDaSemana, quedas: Sequence[tuple[DiaDaSemana, Decimal]], comparou: bool
) -> list[Trecho]:
    """`quedas`: os dias abaixo dos 3 meses anteriores, com os pedidos a menos por dia;
    `comparou`: algum dia tem os 3 meses anteriores."""
    if not quedas:
        texto = f", com {numero(forte.recente)} pedidos por dia em média."
        if comparou:
            texto += f" Nenhum dia ficou abaixo da média dos {MESES_SEMANA} meses anteriores."
        return [
            Trecho(texto=f"{SEMANA_NOME[forte.dia]} é o dia mais forte", destaque=True),
            Trecho(texto=texto),
        ]
    maiores = sorted(quedas, key=lambda x: -x[1])[:QUEDAS_CITADAS]
    nomes = _nomes_dos_dias(s.dia for s, _ in maiores)
    # abaixo de 1 pedido por dia, com uma casa: "0 pedidos a menos" não diria nada
    casas = 0 if all(v >= 1 for _, v in maiores) else 1
    menos = [numero(v, casas) for _, v in maiores]
    outros = len(quedas) - len(maiores)
    if len(maiores) == 1:
        frase = f"{nomes} teve queda"
    else:
        frase = f"{nomes} tiveram {'as maiores quedas' if outros else 'queda'}"
    texto = (
        f": {lista(menos)} {'pedido' if menos == ['1'] else 'pedidos'} a menos por dia do que "
        f"nos {MESES_SEMANA} meses anteriores."
    )
    if outros:
        texto += (
            " Outro dia também ficou abaixo."
            if outros == 1
            else f" Outros {outros} dias também ficaram abaixo."
        )
    texto += f" {SEMANA_NOME[forte.dia]} segue o dia mais forte."
    return [Trecho(texto=frase, destaque=True), Trecho(texto=texto)]


def cartao_dia_semana(c: Calculo) -> CartaoClDiaSemana | None:
    semana = c.semana
    if len(semana) < 2:
        return None
    dias: list[DiaSemanaCl] = []
    quedas: list[tuple[DiaDaSemana, Decimal]] = []
    for s in semana:
        # sem os 3 meses anteriores, não há o que comparar: sem status
        variacao, status = "–", None
        if s.anterior:
            d = arredondado((s.recente / s.anterior - 1) * CEM, 1)
            variacao, status = com_sinal_pct(d), status_dia_semana(d)
            if status == "atencao":
                quedas.append((s, s.anterior - s.recente))
        dias.append(
            DiaSemanaCl(
                rotulo=SEMANA_CURTA[s.dia],
                nome=SEMANA_NOME[s.dia],
                valor=q(s.recente, 1),
                antes=q(s.anterior if s.anterior is not None else s.recente, 1),
                ticket=q(s.ticket or ZERO, 0),
                variacao=variacao,
                status=status,
            )
        )
    tres = meses_antes(c.mes, MESES_SEMANA)
    seis = meses_antes(tres[0], MESES_SEMANA)
    fora = [d for d in range(7) if d not in {s.dia for s in semana}]
    explicacao = (
        f"Média de pedidos por dia de cada dia da semana em {_meses_texto(tres)} (barra) "
        f"contra {_meses_texto(seis)} (traço), e o ticket médio de cada dia (linha). Os feriados "
        "não entram na conta."
    )
    if fora:
        explicacao += (
            f" {_nomes_dos_dias(fora)} não aparece: não houve venda nesse dia."
            if len(fora) == 1
            else f" {_nomes_dos_dias(fora)} não aparecem: não houve venda nesses dias."
        )
    return CartaoClDiaSemana(
        id="dia-semana",
        tipo="cl-dia-semana",
        largura=6,
        titulo="Movimento por dia da semana",
        explicacao_simples=(
            "Cada barra é a média de pedidos de um dia da semana nos últimos 3 meses. O "
            "traço em cima é a média dos 3 meses anteriores: barra abaixo do traço é dia que "
            "perdeu movimento. A barra é azul quando fica igual ou acima do traço e amarela "
            "quando fica abaixo. A linha de cima é o ticket médio de cada dia."
        ),
        explicacao=explicacao,
        regra=REGRA_CL_DIA_SEMANA,
        dias=dias,
        legenda=LegendaDiaSemana(
            periodo=f"Últimos {MESES_SEMANA} meses",
            acima=f"Igual ou acima dos {MESES_SEMANA} meses antes",
            caiu=f"Abaixo dos {MESES_SEMANA} meses antes",
            antes=f"{MESES_SEMANA} meses antes",
            ticket="Ticket médio do dia",
            variacao="Variação",
            ticket_dica="Ticket médio",
            por_dia="por dia",
        ),
        leitura=_leitura_dia_semana(
            max(semana, key=lambda s: s.recente), quedas, any(s.anterior for s in semana)
        ),
    )


# ---------- Faturamento por faixa de ticket ----------


def rotulos_faixas(limites: list[Decimal]) -> list[str]:
    """[1500, 3000, 6000] → "Até R$ 1.500", "R$ 1.500 a 3 mil", "R$ 3 a 6 mil", "Acima de
    R$ 6 mil"; [500, 2000, ...] → "Até R$ 500", "R$ 500 a 2 mil", "R$ 2 a 5 mil", ..."""

    def mil(v: Decimal) -> bool:
        return v >= 1000 and v % 1000 == 0

    def curto(v: Decimal) -> str:
        return f"{numero(v / 1000)} mil" if mil(v) else numero(v)

    rotulos = [f"Até R$ {curto(limites[0])}"]
    for a, b in pairwise(limites):
        if mil(a) and mil(b):
            rotulos.append(f"R$ {numero(a / 1000)} a {curto(b)}")
        else:
            rotulos.append(f"R$ {curto(a)} a {curto(b)}")
    rotulos.append(f"Acima de R$ {curto(limites[-1])}")
    return rotulos


def _minuscula(texto: str) -> str:
    return texto[:1].lower() + texto[1:]


def cartao_faixas(c: Calculo, do_cadastro: bool) -> CartaoClFaixas | None:
    dados = c.dados
    pedidos = sum(n for n, _ in dados.faixas.values())
    valor = sum((v for _, v in dados.faixas.values()), ZERO)
    if not pedidos or valor <= 0 or not dados.limites:
        return None
    rotulos = rotulos_faixas(dados.limites)
    contas = [dados.faixas.get(i, (0, ZERO)) for i in range(len(rotulos))]
    pct_a = inteiros_que_somam_cem([Decimal(n) for n, _ in contas])
    pct_f = inteiros_que_somam_cem([max(v, ZERO) for _, v in contas])
    ticket = valor / pedidos
    faixas = [
        FaixaTicket(
            rotulo=r,
            atendimentos=int(a),
            faturamento=int(f_),
            qtd=n,
            valor=q(v, 0),
            ticket=q(v / n, 0) if n else ZERO,
        )
        for r, a, f_, (n, v) in zip(rotulos, pct_a, pct_f, contas, strict=True)
    ]
    tres = meses_antes(c.mes, MESES_SEMANA)
    if do_cadastro:
        periodo = f"Últimos {MESES_SEMANA} meses · faixas do cadastro"
        como = "As faixas vêm do cadastro da empresa."
    else:
        periodo = f"Últimos {MESES_SEMANA} meses · faixas pelo ticket médio ({moeda_cheia(ticket)})"
        como = (
            f"As faixas saem do ticket médio da própria empresa nesses meses "
            f"({moeda_cheia(ticket)}): metade dele, ele mesmo e o dobro, arredondados "
            f"({lista([moeda_cheia(x) for x in dados.limites])}). Assim o mesmo painel serve "
            "para um restaurante e para uma distribuidora."
        )
    ultima, primeira = faixas[-1], faixas[0]
    return CartaoClFaixas(
        id="faixas-ticket",
        tipo="cl-faixas",
        largura=6,
        titulo="Faturamento por faixa de ticket",
        explicacao_simples=(
            "Pense em 100 pedidos. A barra de cima divide esses 100 pelo valor de cada "
            "venda; a de baixo divide o faturamento do mesmo jeito. A faixa que liga as duas "
            "mostra quanto cada grupo pesa no dinheiro: quando ela se abre para baixo, poucos "
            "pedidos fazem muito faturamento."
        ),
        explicacao=(
            f"Pedidos e faturamento de {_meses_texto(tres)} divididos pelo valor de cada "
            f"pedido. {como} É a regra de Pareto: poucos pedidos grandes fazem boa "
            "parte do dinheiro."
        ),
        regra="Sem status: é a composição do faturamento.",
        periodo=periodo,
        faixas=faixas,
        barras=BarrasFaixas(
            atendimentos=BarraFaixas(rotulo="Pedidos", total=plural(pedidos, "pedido", "pedidos")),
            faturamento=BarraFaixas(rotulo="Faturamento", total=moeda(valor)),
        ),
        rotulos=RotulosFaixas(
            do_faturamento="do faturamento",
            dos_atendimentos="dos pedidos",
            ticket="Ticket médio da faixa",
        ),
        leitura=[
            Trecho(
                texto=f"{ultima.atendimentos}% dos pedidos, os {_minuscula(ultima.rotulo)}, "
                f"fazem {ultima.faturamento}% do faturamento.",
                destaque=True,
            ),
            Trecho(
                texto=f" Os {_minuscula(primeira.rotulo)} são {primeira.atendimentos}% do "
                f"movimento e {primeira.faturamento}% do dinheiro."
            ),
        ],
    )


# ---------- Itens por pedido e valor por item ----------


def cartao_cesta(c: Calculo) -> CartaoClCesta | None:
    meses = [*c.com_itens, *([c.mes] if c.atual.itens else [])]
    if len(meses) < 2:
        return None
    rotulos = [rotulo_eixo(m) for m in meses]
    titulos = _titulos(c, meses)
    cestas = [c.mes_(m).itens_por_pedido or ZERO for m in meses]
    valores = [c.mes_(m).valor_item or ZERO for m in meses]
    media = c.media_itens
    ultima, primeiro = cestas[-1], cestas[0]
    nome_ultimo = nome_mes(meses[-1])
    if media:
        d = arredondado((ultima / media - 1) * CEM, 1)
        estado = (
            "A cesta está encolhendo"
            if d < -2
            else "A cesta está crescendo"
            if d > 2
            else "A cesta está estável"
        )
        resto = (
            f": {numero(ultima, 1)} itens por pedido em {nome_ultimo}"
            + (f", o menor dos últimos {len(cestas)} meses" if ultima <= min(cestas[:-1]) else "")
            + f", contra {numero(media, 1)} na média."
        )
        leitura_itens = [Trecho(texto=estado, destaque=True), Trecho(texto=resto)]
    else:
        leitura_itens = [
            Trecho(texto=f"{numero(ultima, 1)} itens por pedido em {nome_ultimo}", destaque=True),
            Trecho(texto=f", contra {numero(primeiro, 1)} em {rotulos[0]}."),
        ]
    v0, v1 = valores[0], valores[-1]
    leitura_valor: list[Trecho] = []
    if v0 > 0:
        d = arredondado((v1 / v0 - 1) * CEM, 0)
        if d:
            leitura_valor = [
                Trecho(
                    texto=f"Cada item ficou {numero(abs(d))}% "
                    f"{'mais caro' if d > 0 else 'mais barato'} desde {rotulos[0]}",
                    destaque=True,
                ),
                Trecho(texto=f" ({moeda_cheia(v0)} para {moeda_cheia(v1)})."),
            ]
        else:
            leitura_valor = [
                Trecho(texto=f"O valor por item ficou em {moeda_cheia(v1)}", destaque=True),
                Trecho(texto=f", o mesmo de {rotulos[0]}."),
            ]
    return CartaoClCesta(
        id="cesta",
        tipo="cl-cesta",
        largura=12,
        titulo="Itens por pedido e valor por item",
        explicacao_simples=(
            "O ticket é a quantidade de itens vezes o valor de cada item. À esquerda, quantos "
            "itens entram em cada pedido; à direita, quanto vale cada item, em média. Se a "
            "cesta encolhe e o ticket não cai, é porque cada item ficou mais caro."
        ),
        explicacao=(
            "Itens diferentes por pedido (linhas do pedido ou do cupom) e o valor médio de "
            "cada item (ticket ÷ itens), mês a mês."
            + (
                f" {c.nome} vai até {c.hoje} (trecho tracejado)."
                if c.mp.aberto and meses[-1] == c.mes
                else ""
            )
            + (f" O tracejado cinza é a média de {c.de_meses}." if media else "")
        ),
        regra=("Sem status no gráfico: o status de itens por pedido está no cartão de cima."),
        itens=SerieLinhaCl(
            titulo="Itens por pedido",
            apoio="itens diferentes",
            nome="Itens por pedido",
            rotulos=rotulos,
            titulos=titulos,
            valores=[q(x, 2) for x in cestas],
            unidade="qtd",
            casas=1,
            referencia=_serie_media(rotulos, media, 2, numero(media, 1) if media else ""),
            leitura=leitura_itens,
        ),
        valor_item=SerieLinhaCl(
            titulo="Valor médio por item",
            apoio="R$ por item (ticket ÷ itens)",
            nome="Valor médio por item",
            rotulos=rotulos,
            titulos=titulos,
            valores=[q(x, 0) for x in valores],
            unidade="brl",
            casas=0,
            referencia=None,
            leitura=leitura_valor,
        ),
        legenda=LegendaCesta(
            fechado="Mês fechado",
            atual=f"{c.nome}, até {c.hoje}" if c.mp.aberto else c.nome,
            media=f"Média de {c.de_meses}" if media else None,
        ),
    )
