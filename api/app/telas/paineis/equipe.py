"""COM-02 — Equipe comercial. REGRAS PROVISÓRIAS: confirmar com o negócio (ver TODO.md).

Fontes e mês: ver base.py. Mostra nomes de vendedores: a rota exige perfil que veja dado
nominal. Filtros: canal e supervisor (cadastro do vendedor).

- equipe: os vendedores com meta no mês (meta pelo código, en_vendedor), menos os códigos
  que são canal e não pessoa (o e-commerce, por exemplo), marcados no parâmetro do cliente
  `equipe.fora_da_equipe`: {"codigos": ["900"], "canais": ["E-COMMERCE"]} (código do
  vendedor ou canal do cadastro do vendedor, sem diferença de acento e maiúsculas). Eles
  saem de todos os cartões e números da tela, inclusive da meta e da projeção da equipe; o
  total da empresa e os Canais da Vendas continuam com eles;
- projeção de cada vendedor: o vendido dele no ritmo do mês (dias úteis); atingimento =
  projeção ÷ meta. Farol: farol.vendas_meta (como na Visão geral);
- histórico mensal por vendedor: as tabelas de vendas nos meses que elas têm e, antes, o
  resumo mensal (faturado_vendedor, gravado pela carga a partir do arquivo inteiro);
- rampa: o primeiro mês com venda de cada vendedor vem do resumo (sem ele, não há rampa
  nem "novo"). Novo: até o 6º mês de casa. Quem já vendia no primeiro mês do histórico não
  é novo nem entra na curva (o começo dele é desconhecido). Curva esperada: média do
  atingimento, mês a mês, nos 6 primeiros meses de casa dos 5 vendedores atuais com maior
  atingimento médio nos 6 meses fechados anteriores (só quem tem os 6 primeiros meses com
  meta);
- em queda: atingimento menor que o do mês anterior por 3 meses seguidos ou mais;
- clientes atendidos: clientes distintos. Clientes no fim do mês (farol contra a meta de
  clientes): como na Vendas, pela curva de clientes do mês anterior;
- vencido na carteira: títulos a receber (f_receitas_*) do vendedor (en_codigovendedor do
  título) em aberto e vencidos na data da posição, no modelo D+2 do Financeiro. Prazo de
  recebimento: dias da emissão ao pagamento, ponderados pelo valor, dos títulos pagos no
  mês e nos 2 anteriores. Sem farol nos dois, até o negócio definir as faixas.

Fora, por enquanto: Mix (meta e real), a chamada do mapa e "clientes em risco".
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, cast

from psycopg import sql

from app.core.db import Conexao
from app.farol.parametro import Farol, farol, parametros_do_cliente, vigente
from app.seguranca.acesso import ContextoConsolidado
from app.telas.calendario import feriados, ultimo_dia_do_mes
from app.telas.contrato import Status
from app.telas.moldura import UltimaCarga
from app.telas.padrao import ItemVgx
from app.telas.paineis.base import (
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
    mediana,
    mes_painel,
    meses_antes,
    opcoes,
    parametros,
    rotulo,
    selecao,
    slug,
    tem_papel,
    vendas_sql,
)
from app.telas.paineis.contrato import (
    Cartao,
    CartaoContraMeta,
    CartaoEqDestaques,
    CartaoEqIndicadores,
    CartaoGraficos,
    CartaoTabela,
    Celula,
    ColunaTabela,
    EixoDispersao,
    FiltroTabela,
    GraficoCartao,
    GraficoDispersao,
    GraficoLinhas,
    GrupoColunas,
    ItemContraMeta,
    ItemDestaqueMes,
    ItemLegenda,
    ItemValor,
    LinhaTabela,
    PontoDispersao,
    Quadrante,
    SerieLinha,
)
from app.telas.paineis.formato import (
    CEM,
    brl,
    contra_referencia,
    dias,
    lista,
    nome_mes,
    pct,
    pct_texto,
    pp,
    q,
    qtd,
)
from app.telas.paineis.vendas import clientes_no_fim, lado_a_lado, tendencia
from app.telas.paralelo import em_paralelo
from app.telas.visao_geral.contra_referencia import rotulos_meses
from app.telas.visao_geral.financeiro import (
    datas_do_titulo,
    titulo_valido,
    ultimo_vencimento_vencido,
)
from app.telas.visao_geral.texto import moeda, numero
from app.telas.visao_geral.vendas import filtro_empresa, mes_menos

MESES_HISTORICO = 12
MESES_RAMPA = 6
MELHORES_NA_CURVA = 5
MESES_CALOR = 6
# linhas (ou itens) que o front mostra antes do "Ver mais"; a API manda todas
LIMITE_LISTA = 10
MESES_EVOLUCAO = 3
QUEDA_MINIMA = 3
MESES_PRAZO = 3
MESES_TENDENCIA = 6
# grupos de colunas da tabela de indicadores (a chave em cima dela)
GRUPOS_REPORT = (
    ("vendas", "Vendas e projeção"),
    ("ritmo", "Ritmo diário"),
    ("clientes", "Clientes e mix"),
    ("margem", "Margem e carteira"),
)
ZERO = Decimal(0)
PARAMETRO_FORA = "equipe.fora_da_equipe"


def fora_da_equipe(valor: Any, vendedores: Mapping[str, Vendedor]) -> frozenset[str]:
    """Códigos de vendedor que são canal, não pessoa (`equipe.fora_da_equipe`).

    `valor`: {"codigos": [...], "canais": [...]}, os dois opcionais. Entra o código da
    lista e o vendedor cujo canal do cadastro está na lista (sem diferença de acento,
    maiúsculas e espaços). Parâmetro ausente ou fora do formato: ninguém sai.
    """
    if not isinstance(valor, dict):
        return frozenset()

    def textos(chave: str) -> set[str]:
        lista_ = valor.get(chave)
        if not isinstance(lista_, list):
            return set()
        return {str(x).strip() for x in lista_ if isinstance(x, str | int) and str(x).strip()}

    codigos = textos("codigos")
    canais = {slug(c) for c in textos("canais")}
    if canais:
        codigos |= {c for c, v in vendedores.items() if v.canal and slug(v.canal) in canais}
    return frozenset(codigos)


def _parametro(conn: Conexao, ctx: ContextoConsolidado, chave: str, data: date) -> Any:
    return vigente(parametros_do_cliente(conn, ctx.cliente_id), chave, data)


def nomes_fora(fora: Iterable[str], vendedores: Mapping[str, Vendedor]) -> str:
    """ "Ecommerce (código 900)": o canal do cadastro, ou só o código."""

    def nome(c: str) -> str:
        v = vendedores.get(c)
        return f"{rotulo(v.canal)} (código {c})" if v and v.canal else f"código {c}"

    return lista([nome(c) for c in sorted(fora, key=lambda c: (len(c), c))])


@dataclass(frozen=True)
class DoMes:
    valor: Decimal
    custo: Decimal
    clientes: int


@dataclass
class DadosEquipe:
    # (mês, vendedor) → vendido, das tabelas de vendas
    mensal: dict[tuple[date, str], Decimal] = field(default_factory=dict)
    # vendedor → números do mês da tela
    mes: dict[str, DoMes] = field(default_factory=dict)
    # a equipe do mês da tela, mês a mês (os últimos 6; clientes distintos na equipe)
    equipe_mensal: dict[date, DoMes] = field(default_factory=dict)
    novos_anterior: dict[date, int] = field(default_factory=dict)
    # o mês da tela, para `equipe`
    mes_tela: date | None = None

    @property
    def equipe(self) -> DoMes:
        """A equipe toda no mês da tela."""
        vazio = DoMes(ZERO, ZERO, 0)
        return vazio if self.mes_tela is None else self.equipe_mensal.get(self.mes_tela, vazio)


def ler_dados(
    conn: Conexao,
    ctx: ContextoConsolidado,
    f: Fontes,
    mes: date,
    vendedores: list[str] | None,
    equipe: list[str],
) -> DadosEquipe:
    rows = conn.execute(
        sql.SQL(
            """
            with v as materialized (
                select * from ({vendas}) t
                 where dia >= %(de)s and dia < %(ate)s and vendedor is not null
                   and (%(vendedores)s::text[] is null or vendedor = any(%(vendedores)s))
            )
            select 'mes' as parte, date_trunc('month', dia)::date as data, vendedor as chave,
                   sum(valor) as valor, sum(custo) as custo,
                   count(distinct cliente) filter (where dia >= %(mes)s) as clientes
              from v group by 2, 3
            union all
            select 'equipe', date_trunc('month', dia)::date, null, sum(valor), sum(custo),
                   count(distinct cliente)
              from v where dia >= %(tendencia)s and vendedor = any(%(equipe)s)
             group by 2
            union all
            select 'novos', primeiro, null, null, null, count(*)
              from (select cliente, min(dia) as primeiro
                      from v
                     where dia >= %(anterior)s and dia < %(mes)s and cliente is not null
                       and vendedor = any(%(equipe)s)
                     group by cliente) c
             group by primeiro
            """
        ).format(vendas=vendas_sql(ctx, f)),
        parametros(
            ctx,
            de=mes_menos(mes, MESES_HISTORICO),
            ate=ultimo_dia_do_mes(mes) + timedelta(days=1),
            mes=mes,
            tendencia=mes_menos(mes, MESES_TENDENCIA - 1),
            anterior=mes_menos(mes, 1),
            vendedores=vendedores,
            equipe=equipe,
        ),
    ).fetchall()
    d = DadosEquipe(mes_tela=mes)
    for r in rows:
        if r["parte"] == "mes":
            d.mensal[(r["data"], r["chave"])] = r["valor"] or ZERO
            if r["data"] == mes:
                d.mes[r["chave"]] = DoMes(r["valor"] or ZERO, r["custo"] or ZERO, r["clientes"])
        elif r["parte"] == "equipe":
            d.equipe_mensal[r["data"]] = DoMes(
                r["valor"] or ZERO, r["custo"] or ZERO, r["clientes"] or 0
            )
        else:
            d.novos_anterior[r["data"]] = r["clientes"]
    return d


@dataclass(frozen=True)
class Carteira:
    vencido: Decimal
    # prazo médio de recebimento, em dias; None sem pagamento no período
    prazo: Decimal | None
    # vencido no fim de cada mês da tendência (o último é `vencido`), pela data de pagamento
    # dos títulos de hoje (o título apagado do DW não entra)
    vencido_mensal: dict[date, Decimal] = field(default_factory=dict)


def ler_carteiras(
    conn: Conexao, ctx: ContextoConsolidado, f: Fontes, mp: MesPainel, posicao: date
) -> dict[str, Carteira]:
    """Vencido e prazo de recebimento por vendedor (títulos a receber); o vencido também no
    fim de cada um dos 5 meses antes do da tela (a tendência)."""
    if not f.receber or not tem_papel(f.receber, "vendedor"):
        return {}
    campos: Mapping[str, tuple[str, Tipo]] = {
        "vendedor": ("vendedor", "texto"),
        "emissao": ("emissao", "data"),
        "vencimento": ("vencimento", "data"),
        "pagamento": ("pagamento", "data"),
        "valor": ("valor", "numero"),
    }
    meses = [mes_menos(mp.mes, k) for k in range(MESES_TENDENCIA - 1, 0, -1)]
    posicoes = [*(ultimo_dia_do_mes(m) for m in meses), posicao]
    fer = feriados(conn, ctx.cliente_id, mes_menos(mp.mes, MESES_TENDENCIA), posicao)
    rows = conn.execute(
        sql.SQL(
            """
            with t as materialized (
                select vendedor, {datas}, valor
                  from ({titulos}) x
                 where {valido} and vendedor is not null
            )
            select 'prazo' as parte, vendedor, null::date as posicao, null::numeric as vencido,
                   sum(greatest(pagamento - emissao, 0) * valor)
                       filter (where pagamento >= %(de)s and pagamento <= %(hoje)s)
                       as dias_valor,
                   sum(valor) filter (where pagamento >= %(de)s and pagamento <= %(hoje)s)
                       as pago
              from t
             group by vendedor
            union all
            select 'vencido', t.vendedor, p.posicao, coalesce(sum(t.valor), 0), null, null
              from t
              join unnest(%(posicoes)s::date[], %(limites)s::date[]) as p(posicao, limite)
                on t.emissao <= p.posicao
               and (t.pagamento is null or t.pagamento > p.posicao)
               and t.vencimento <= p.limite
             group by t.vendedor, p.posicao
            """
        ).format(
            datas=datas_do_titulo(),
            valido=titulo_valido(),
            titulos=selecao(f.receber, campos, filtro_empresa(ctx)),
        ),
        parametros(
            ctx,
            hoje=posicao,
            posicoes=posicoes,
            limites=[ultimo_vencimento_vencido(d, fer) for d in posicoes],
            de=mes_menos(mp.mes, MESES_PRAZO - 1),
        ),
    ).fetchall()
    return carteiras_das_linhas(rows, posicao)


def carteiras_das_linhas(rows: Iterable[Mapping[str, Any]], posicao: date) -> dict[str, Carteira]:
    prazos: dict[str, Decimal | None] = {}
    vencidos: dict[str, dict[date, Decimal]] = {}
    for r in rows:
        if r["parte"] == "prazo":
            prazos[r["vendedor"]] = r["dias_valor"] / r["pago"] if r["pago"] else None
        else:
            vencidos.setdefault(r["vendedor"], {})[r["posicao"].replace(day=1)] = r["vencido"]
    saida: dict[str, Carteira] = {}
    for v in prazos.keys() | vencidos.keys():
        mensal = vencidos.get(v, {})
        saida[v] = Carteira(
            vencido=mensal.get(posicao.replace(day=1), ZERO),
            prazo=prazos.get(v),
            vencido_mensal=mensal,
        )
    return saida


# ---------- regras puras ----------


def historico(
    tabelas: Mapping[tuple[date, str], Decimal], resumo: Mapping[tuple[date, str], Decimal]
) -> dict[tuple[date, str], Decimal]:
    """Vendido por mês e vendedor: as tabelas nos meses que elas têm; antes, o resumo."""
    meses_tabela = {m for m, _ in tabelas}
    return {**{k: v for k, v in resumo.items() if k[0] not in meses_tabela}, **tabelas}


def meses_de_casa(primeiro: date, mes: date) -> int:
    """1 no mês da primeira venda."""
    return (mes.year - primeiro.year) * 12 + mes.month - primeiro.month + 1


def primeiros_meses(resumo: Mapping[tuple[date, str], Decimal]) -> dict[str, date]:
    """Primeiro mês com venda de cada vendedor."""
    primeiros: dict[str, date] = {}
    for (m, vendedor), valor in resumo.items():
        if valor > 0 and (vendedor not in primeiros or m < primeiros[vendedor]):
            primeiros[vendedor] = m
    return primeiros


def em_queda(serie: list[Decimal | None]) -> int:
    """Meses seguidos de queda até o último ponto (atingimento menor que o anterior)."""
    n = 0
    for i in range(len(serie) - 1, 0, -1):
        atual, antes = serie[i], serie[i - 1]
        if atual is None or antes is None or atual >= antes:
            break
        n += 1
    return n


def curva_de_rampa(
    atual: list[str],
    mes: date,
    primeiros: Mapping[str, date],
    inicio_dados: date,
    atingimento: Callable[[date, str], Decimal | None],
) -> list[Decimal] | None:
    """Atingimento esperado do 1º ao 6º mês de casa; None com menos de 2 vendedores na conta.

    Entram os vendedores de `atual` que começaram depois do início dos dados, já passaram
    dos 6 primeiros meses e têm atingimento em todos eles; ficam os 5 com maior
    atingimento médio nos 6 meses fechados antes de `mes`.
    """
    candidatos: list[tuple[Decimal, list[Decimal]]] = []
    for v in atual:
        primeiro = primeiros.get(v)
        if primeiro is None or primeiro <= inicio_dados:
            continue
        if meses_de_casa(primeiro, mes) <= MESES_RAMPA:
            continue
        rampa = [atingimento(mes_menos(primeiro, -k), v) for k in range(MESES_RAMPA)]
        recentes = [atingimento(m, v) for m in meses_antes(mes, MESES_RAMPA)]
        validos = [x for x in recentes if x is not None]
        if any(x is None for x in rampa) or not validos:
            continue
        media = sum(validos, ZERO) / len(validos)
        candidatos.append((media, cast(list[Decimal], rampa)))
    melhores = [r for _, r in sorted(candidatos, key=lambda x: -x[0])[:MELHORES_NA_CURVA]]
    if len(melhores) < 2:
        return None
    return [sum((r[k] for r in melhores), ZERO) / len(melhores) for k in range(MESES_RAMPA)]


# ---------- montagem ----------


@dataclass(frozen=True)
class Linha:
    """Um vendedor da equipe no mês."""

    v: Vendedor
    meta: Decimal
    vendido: Decimal
    custo: Decimal
    clientes: int
    projecao: Decimal
    atingimento: Decimal
    status: Status
    # meses de casa (None sem rampa)
    casa: int | None
    novo: bool
    nome: str

    @property
    def margem(self) -> Decimal | None:
        return (1 - self.custo / self.vendido) * CEM if self.vendido > 0 and self.custo else None


def montar(
    ctx: ContextoConsolidado,
    escolhido: date | None,
    carga: UltimaCarga,
    pedidos: Mapping[str, str | None],
    a_decidir: bool = False,
) -> Conteudo:
    conn = ctx.sessao.conn
    f = fontes(conn, ctx)
    inicio = ler_inicio(conn, ctx, f, escolhido, com_resumo=True)
    panorama, vendedores, metas = inicio.panorama, inicio.vendedores, inicio.metas
    resumo = inicio.resumo_vendedor

    com_vendedor = tem_papel(f.vendas, "vendedor")
    fora = fora_da_equipe(
        _parametro(conn, ctx, PARAMETRO_FORA, panorama.mes or carga.data_snapshot), vendedores
    )
    # os filtros só com as pessoas: um canal que é só o código de fora não vira opção
    pessoas = [v for c, v in vendedores.items() if c not in fora]
    canal_o: Opcoes | None = None
    supervisor_o: Opcoes | None = None
    if com_vendedor and any(v.canal for v in pessoas):
        canal_o = opcoes("canal", "Canal", (v.canal for v in pessoas))
    if com_vendedor and any(v.supervisor for v in pessoas):
        supervisor_o = opcoes("supervisor", "Supervisor", (v.supervisor for v in pessoas))
    filtros = [o.filtro for o in (canal_o, supervisor_o) if o is not None]
    canais = escolher(canal_o, pedidos.get("canal"))
    supervisores = escolher(supervisor_o, pedidos.get("supervisor"))
    escolhidos: list[str] | None = None
    if canais is not None or supervisores is not None:
        escolhidos = [
            c
            for c, v in vendedores.items()
            if (canais is None or v.canal in canais)
            and (supervisores is None or v.supervisor in supervisores)
        ]

    mes = panorama.mes
    if not com_vendedor or mes is None or panorama.ultimo_dia is None:
        return Conteudo(filtros=filtros)
    fechado = mes < carga.data_snapshot.replace(day=1)
    mp = mes_painel(conn, ctx, mes, panorama.ultimo_dia, fechado, panorama.dias_venda)
    permitidos = None if escolhidos is None else set(escolhidos)
    equipe = sorted(
        v
        for (m, v) in metas.valor
        if m == mes and v is not None and v not in fora and (permitidos is None or v in permitidos)
    )
    if not equipe:
        return Conteudo(filtros=filtros)

    posicao = ultimo_dia_do_mes(mes) if fechado else carga.data_snapshot
    dados_e_carteiras = em_paralelo(
        ctx,
        [
            lambda c: ler_dados(c.sessao.conn, c, f, mes, escolhidos, equipe),
            lambda c: ler_carteiras(c.sessao.conn, c, f, mp, posicao),
        ],
    )
    dados = cast(DadosEquipe, dados_e_carteiras[0])
    carteiras = cast(dict[str, Carteira], dados_e_carteiras[1])

    f_meta = farol(conn, ctx.cliente_id, "vendas_meta", mes)
    hist = historico(dados.mensal, resumo)

    def atingimento(m: date, v: str) -> Decimal | None:
        meta = metas.de(m, [v])
        if meta is None:
            return None
        vendido = hist.get((m, v), ZERO)
        if m == mes:
            vendido = mp.projetar(vendido)
        return vendido / meta * CEM

    def atingimento_no_resumo(m: date, v: str) -> Decimal | None:
        """Sem filtro: a curva é da empresa, não do canal ou do supervisor escolhido."""
        meta = metas.de(m, [v])
        return None if meta is None else resumo.get((m, v), ZERO) / meta * CEM

    # os códigos de fora que têm meta ou venda no mês (só eles vão para os textos)
    fora_no_mes = sorted(c for c in fora if metas.de(mes, [c]) is not None or c in dados.mes)

    # rampa: só com o resumo por vendedor (o histórico inteiro)
    primeiros = primeiros_meses(resumo)
    inicio_dados = min((m for m, _ in resumo), default=None)
    curva: list[Decimal] | None = None
    if inicio_dados is not None:
        todos = sorted(v for (m, v) in metas.valor if m == mes and v is not None and v not in fora)
        curva = curva_de_rampa(todos, mes, primeiros, inicio_dados, atingimento_no_resumo)

    linhas = _linhas(equipe, vendedores, metas, dados, mp, f_meta, primeiros, inicio_dados)
    if not linhas:
        return Conteudo(filtros=filtros)
    linhas.sort(key=lambda x: -x.atingimento)

    def equipe_de(m: date) -> list[str]:
        return sorted(
            v
            for (mm, v) in metas.valor
            if mm == m
            and v is not None
            and v not in fora
            and (permitidos is None or v in permitidos)
        )

    def vendido(m: date, v: str) -> Decimal:
        valor = hist.get((m, v), ZERO)
        return mp.projetar(valor) if m == mes else valor

    h = Historico(
        meses=[*meses_antes(mes, MESES_TENDENCIA - 1), mes],
        equipe=equipe_de,
        atingimento=atingimento,
        vendido=vendido,
        meta=lambda m, v: metas.de(m, [v]),
    )

    series = {
        x.v.codigo: [atingimento(m, x.v.codigo) for m in meses_antes(mes, MESES_CALOR - 1)]
        + [x.atingimento]
        for x in linhas
    }
    ranking = cartao_ranking(linhas, mp)
    rampa = cartao_rampa(linhas, curva, atingimento, primeiros, mes) if curva else None
    cartoes: list[Cartao | None] = [
        cartao_destaques_mes(linhas, series, carteiras, mp),
        *lado_a_lado(ranking, rampa),
        cartao_mapa(linhas, mp),
        cartao_calor(linhas, series, curva, primeiros, mes, mp),
        cartao_report(
            linhas,
            metas,
            carteiras,
            mp,
            dados,
            conn,
            ctx,
            escolhidos is None,
            vendedores,
            fora_no_mes,
            f_meta,
        ),
    ]
    sem_fora = nomes_fora(fora_no_mes, vendedores) if fora_no_mes else None
    return Conteudo(
        filtros=filtros,
        destaques=destaques(linhas, curva, mp, f_meta, h, primeiros, inicio_dados, sem_fora),
        apoios=apoios(linhas, dados, h, carteiras),
        cartoes=[c for c in cartoes if c is not None],
    )


def _linhas(
    equipe: list[str],
    vendedores: Mapping[str, Vendedor],
    metas: Metas,
    dados: DadosEquipe,
    mp: MesPainel,
    f_meta: Farol,
    primeiros: Mapping[str, date],
    inicio_dados: date | None,
) -> list[Linha]:
    cadastro = {c: vendedores.get(c, Vendedor(c, None, None, None)) for c in equipe}
    primeiros_nomes = [v.primeiro_nome for v in cadastro.values()]
    linhas: list[Linha] = []
    for codigo, v in cadastro.items():
        meta = metas.de(mp.mes, [codigo])
        if meta is None:
            continue
        do_mes = dados.mes.get(codigo, DoMes(ZERO, ZERO, 0))
        projecao = mp.projetar(do_mes.valor)
        atingimento = projecao / meta * CEM
        primeiro = primeiros.get(codigo)
        casa = meses_de_casa(primeiro, mp.mes) if primeiro is not None else None
        novo = (
            casa is not None
            and casa <= MESES_RAMPA
            and inicio_dados is not None
            and primeiro is not None
            and primeiro > inicio_dados
        )
        repetido = primeiros_nomes.count(v.primeiro_nome) > 1
        linhas.append(
            Linha(
                v=v,
                meta=meta,
                vendido=do_mes.valor,
                custo=do_mes.custo,
                clientes=do_mes.clientes or 0,
                projecao=projecao,
                atingimento=atingimento,
                status=f_meta.status(atingimento),
                casa=casa,
                novo=novo,
                nome=v.exibicao if repetido else v.primeiro_nome,
            )
        )
    return linhas


def _status_contagem(ok: int, total: int) -> Status:
    """Todos, saudável; algum, atenção; nenhum, crítico."""
    if ok == total:
        return "saudavel"
    return "atencao" if ok else "critico"


REGRA_CONTAGEM = (
    "Saudável com todos {quem}; atenção com pelo menos um; crítico com nenhum. Regra "
    "provisória: os limites vão ser ajustáveis por empresa."
)


def regra_meta(f: Farol) -> str:
    """O texto do farol de vendas contra a meta (o parâmetro do cliente)."""
    a, c = numero(f.faixa.atencao), numero(f.faixa.critico)
    return (
        f"Saudável com {a}% da meta ou mais; atenção de {c}% a {a}%; crítico abaixo de {c}%. "
        "Limites do parâmetro de vendas contra a meta."
    )


@dataclass(frozen=True)
class Historico:
    """O que o topo precisa mês a mês (os 6 meses até o da tela)."""

    meses: list[date]
    # vendedores com meta em cada mês (dentro do filtro)
    equipe: Callable[[date], list[str]]
    atingimento: Callable[[date, str], Decimal | None]
    vendido: Callable[[date, str], Decimal]
    meta: Callable[[date, str], Decimal | None]


def _pct_nomes(xs: Sequence[Linha], limite: int = 4) -> str:
    """ "Carla (109%) e Ana (106%)"; com mais de `limite`, só a contagem."""
    if len(xs) > limite:
        return f"{len(xs)} vendedores"
    return lista([f"{x.nome} ({pct_texto(x.atingimento, 0)})" for x in xs])


def destaques(
    linhas: list[Linha],
    curva: list[Decimal] | None,
    mp: MesPainel,
    f_meta: Farol,
    h: Historico,
    primeiros: Mapping[str, date],
    inicio_dados: date | None,
    sem_fora: str | None = None,
) -> list[ItemVgx]:
    """`sem_fora`: os códigos que são canal e ficam fora da equipe ("Ecommerce (código 900)"),
    ditos no texto da projeção."""
    no_ritmo = [x for x in linhas if x.atingimento >= CEM]
    abaixo = [x for x in linhas if x.atingimento < CEM]
    nomes = [x.nome for x in no_ritmo]
    verbo = "projeta" if mp.aberto else "bateu"
    plural = "projetam" if mp.aberto else "bateram"
    if not nomes:
        curto = "nenhum projeta a meta" if mp.aberto else "nenhum bateu a meta"
    elif len(nomes) <= 3:
        curto = f"{lista(nomes)} {verbo if len(nomes) == 1 else plural} 100% ou mais"
    else:
        curto = f"{len(nomes)} vendedores {plural} 100% ou mais"
    ritmo = (
        f"no ritmo de venda de 1º a {mp.ultimo_dia:%d/%m}"
        if mp.aberto
        else f"em {nome_mes(mp.mes)}"
    )
    explicacao = (
        f"Quantos vendedores {'projetam fechar o mês' if mp.aberto else 'fecharam o mês'} com "
        f"100% da meta ou mais, {ritmo}."
    )
    if no_ritmo:
        estao = "está" if len(no_ritmo) == 1 else "estão"
        explicacao += f" {_pct_nomes(no_ritmo)} {estao} {'no ritmo' if mp.aberto else 'na meta'}."
    if abaixo:
        explicacao += f" Abaixo de 100%: {_pct_nomes(abaixo)}."

    contagem: list[Decimal] = []
    tamanho: list[Decimal | None] = []
    projecoes: list[Decimal] = []
    for m in h.meses:
        equipe = h.equipe(m)
        ats = [a for v in equipe if (a := h.atingimento(m, v)) is not None]
        contagem.append(Decimal(sum(1 for a in ats if a >= CEM)))
        tamanho.append(Decimal(len(ats)) if ats else None)
        metas = [(v, mt) for v in equipe if (mt := h.meta(m, v)) is not None]
        total_meta = sum((mt for _, mt in metas), ZERO)
        total = sum((h.vendido(m, v) for v, _ in metas), ZERO)
        projecoes.append(total / total_meta * CEM if total_meta else ZERO)

    meta = sum((x.meta for x in linhas), ZERO)
    projecao = sum((x.projecao for x in linhas), ZERO)
    atingimento = projecao / meta * CEM
    nome_proj = "Projeção da equipe" if mp.aberto else "Atingimento da equipe"
    if mp.aberto:
        texto_proj = (
            f"A soma das projeções de cada vendedor contra a soma das metas ({moeda(meta)}). "
            f"No ritmo de 1º a {mp.ultimo_dia:%d/%m}, a equipe fecha {nome_mes(mp.mes)} em "
            f"{moeda(projecao)}, {pct_texto(atingimento)} da meta."
        )
    else:
        texto_proj = (
            f"O vendido pela equipe contra a soma das metas ({moeda(meta)}). Em "
            f"{nome_mes(mp.mes)}, a equipe vendeu {moeda(projecao)}, {pct_texto(atingimento)} "
            "da meta."
        )
    if sem_fora:
        texto_proj += (
            f" Não soma {sem_fora}: é canal, não vendedor. A meta e a venda dele ficam no "
            "total da empresa e nos Canais da tela Vendas."
        )
    itens = [
        ItemVgx(
            padrao="vgx",
            rotulo="No ritmo da meta" if mp.aberto else "Bateram a meta",
            valor=f"{len(no_ritmo)} de {len(linhas)}",
            curto=curto,
            status=_status_contagem(len(no_ritmo), len(linhas)),
            explicacao=explicacao,
            regra=REGRA_CONTAGEM.format(quem="os vendedores com 100% da meta ou mais"),
            tendencia=tendencia(
                h.meses,
                contagem,
                tamanho,
                "qtd",
                0,
                "Vendedores no ritmo" if mp.aberto else "Bateram a meta",
                "Vendedores com meta",
            ),
        ),
        ItemVgx(
            padrao="vgx",
            rotulo=nome_proj,
            valor=pct(atingimento),
            curto=f"da meta de {moeda(meta)}",
            status=f_meta.status(atingimento),
            explicacao=texto_proj,
            regra=regra_meta(f_meta),
            tendencia=tendencia(
                h.meses, projecoes, [CEM] * len(h.meses), "pct", 1, nome_proj, "Meta"
            ),
        ),
    ]
    novos = [x for x in linhas if x.novo and x.casa is not None]
    if curva and novos and inicio_dados is not None:
        acima = [x for x in novos if x.atingimento >= curva[cast(int, x.casa) - 1]]
        detalhes = lista(
            [
                f"{x.nome} ({x.casa}º mês, {pct_texto(x.atingimento, 0)} contra "
                f"{pct_texto(curva[cast(int, x.casa) - 1], 0)} da curva)"
                for x in novos
            ]
        )
        acima_m: list[Decimal] = []
        novos_m: list[Decimal | None] = []
        for m in h.meses:
            n = ok = 0
            for v in h.equipe(m):
                primeiro = primeiros.get(v)
                if primeiro is None or primeiro <= inicio_dados:
                    continue
                casa = meses_de_casa(primeiro, m)
                a = h.atingimento(m, v)
                if not 1 <= casa <= MESES_RAMPA or a is None:
                    continue
                n += 1
                ok += 1 if a >= curva[casa - 1] else 0
            acima_m.append(Decimal(ok))
            novos_m.append(Decimal(n))
        itens.append(
            ItemVgx(
                padrao="vgx",
                rotulo="Novos acima da rampa",
                valor=f"{len(acima)} de {len(novos)}",
                curto=lista([f"{x.nome} no {x.casa}º mês" for x in novos]),
                status=_status_contagem(len(acima), len(novos)),
                explicacao=(
                    f"Vendedores nos {MESES_RAMPA} primeiros meses de casa contra a curva "
                    f"esperada para o mês de casa deles: {detalhes}."
                ),
                regra=REGRA_CONTAGEM.format(quem="os novos na curva ou acima dela"),
                tendencia=tendencia(
                    h.meses, acima_m, novos_m, "qtd", 0, "Novos acima da curva", "Novos na equipe"
                ),
            )
        )
    return itens


def _serie(meses: Sequence[date], valores: Mapping[date, Decimal]) -> list[date]:
    """Os meses da tendência que têm valor."""
    return [m for m in meses if m in valores]


def apoios(
    linhas: list[Linha],
    dados: DadosEquipe,
    h: Historico,
    carteiras: Mapping[str, Carteira],
) -> list[ItemVgx]:
    itens: list[ItemVgx] = []
    e = dados.equipe
    mensal = dados.equipe_mensal
    if e.valor > 0 and e.custo:
        margens = {
            m: (1 - d.custo / d.valor) * CEM for m, d in mensal.items() if d.valor > 0 and d.custo
        }
        meses = _serie(h.meses, margens)
        itens.append(
            ItemVgx(
                padrao="vgx",
                rotulo="Margem média da equipe",
                valor=pct((1 - e.custo / e.valor) * CEM),
                explicacao=(
                    "Margem bruta média da equipe no período: (vendido − custo) ÷ vendido, dos "
                    "vendedores com meta no mês."
                ),
                tendencia=tendencia(
                    meses, [margens[m] for m in meses], None, "pct", 1, "Margem", None
                ),
            )
        )
    clientes = {m: Decimal(d.clientes) for m, d in mensal.items()}
    meses = _serie(h.meses, clientes)
    itens.append(
        ItemVgx(
            padrao="vgx",
            rotulo="Clientes atendidos",
            valor=qtd(Decimal(e.clientes)),
            explicacao=(
                "Clientes distintos que compraram no período dos vendedores com meta no mês."
            ),
            tendencia=tendencia(
                meses, [clientes[m] for m in meses], None, "qtd", 0, "Clientes atendidos", None
            ),
        )
    )
    # em queda em cada mês: a série de atingimento até ele (12 meses de histórico)
    longa = [*meses_antes(h.meses[-1], MESES_HISTORICO - 1), h.meses[-1]]
    queda_m: list[Decimal] = []
    for m in h.meses:
        ate = [x for x in longa if x <= m]
        queda_m.append(
            Decimal(
                sum(
                    1
                    for v in h.equipe(m)
                    if em_queda([h.atingimento(x, v) for x in ate]) >= QUEDA_MINIMA
                )
            )
        )
    queda = int(queda_m[-1])
    itens.append(
        ItemVgx(
            padrao="vgx",
            rotulo=f"Em queda há {QUEDA_MINIMA}+ meses",
            valor=qtd(Decimal(queda)),
            explicacao=(
                f"Vendedores com o atingimento da meta menor que o do mês anterior por "
                f"{QUEDA_MINIMA} meses seguidos ou mais."
            ),
            tendencia=tendencia(h.meses, queda_m, None, "qtd", 0, "Em queda", None),
        )
    )
    if carteiras:
        codigos = [x.v.codigo for x in linhas if x.v.codigo in carteiras]
        vencido = sum((carteiras[c].vencido for c in codigos), ZERO)
        por_mes = {
            m: sum((carteiras[c].vencido_mensal.get(m, ZERO) for c in codigos), ZERO)
            for m in h.meses[:-1]
        }
        por_mes[h.meses[-1]] = vencido
        itens.append(
            ItemVgx(
                padrao="vgx",
                rotulo="Vencido nas carteiras",
                valor=brl(vencido),
                explicacao=(
                    "Títulos a receber vencidos e em aberto nas carteiras dos vendedores da "
                    "tabela. Nos meses anteriores, a posição no último dia de cada mês."
                ),
                tendencia=tendencia(
                    h.meses, [por_mes[m] for m in h.meses], None, "brl", 0, "Vencido", None
                ),
            )
        )
    return itens


def cartao_destaques_mes(
    linhas: list[Linha],
    series: Mapping[str, list[Decimal | None]],
    carteiras: Mapping[str, Carteira],
    mp: MesPainel,
) -> CartaoEqDestaques | None:
    if len(linhas) < 2:
        return None
    proj = "projeção" if mp.aberto else "atingimento"
    itens: list[ItemDestaqueMes] = []

    mais = max(linhas, key=lambda x: x.vendido)
    if mais.vendido > 0:
        itens.append(
            ItemDestaqueMes(
                rotulo="Destaque · Mais vendas",
                titulo=mais.v.exibicao,
                texto=(
                    f"{moeda(mais.vendido)} vendidos; {proj} de "
                    f"{pct_texto(mais.atingimento, 0)} da meta"
                ),
                status="saudavel",
            )
        )

    com_margem = [x for x in linhas if x.margem is not None]
    if len(com_margem) >= 2:
        vendido = sum((x.vendido for x in com_margem), ZERO)
        custo = sum((x.custo for x in com_margem), ZERO)
        media = (1 - custo / vendido) * CEM
        melhor = max(com_margem, key=lambda x: cast(Decimal, x.margem))
        margem = cast(Decimal, melhor.margem)
        if margem > media:
            itens.append(
                ItemDestaqueMes(
                    rotulo="Destaque · Melhor margem",
                    titulo=melhor.v.exibicao,
                    texto=(
                        f"{pct_texto(margem)} de margem bruta, {numero(margem - media, 1)} "
                        "p.p. acima da média da equipe"
                    ),
                    status="saudavel",
                )
            )

    evolucoes: list[tuple[Decimal, Linha, Decimal, int]] = []
    for x in linhas:
        serie = series[x.v.codigo][-(MESES_EVOLUCAO + 1) :]
        inicio = next(((i, a) for i, a in enumerate(serie) if a is not None), None)
        if inicio is None or inicio[0] == len(serie) - 1:
            continue
        evolucoes.append((x.atingimento - inicio[1], x, inicio[1], len(serie) - 1 - inicio[0]))
    if evolucoes:
        ganho, x, de, meses = max(evolucoes, key=lambda e: e[0])
        if ganho > 0:
            casa = f", no {x.casa}º mês de casa" if x.novo else ""
            itens.append(
                ItemDestaqueMes(
                    rotulo="Destaque · Melhor evolução",
                    titulo=x.v.exibicao,
                    texto=(
                        f"de {pct_texto(de, 0)} para {pct_texto(x.atingimento, 0)} da meta em "
                        f"{meses} {'meses' if meses > 1 else 'mês'}{casa}"
                    ),
                    status="saudavel",
                )
            )

    pior = min(linhas, key=lambda x: x.atingimento)
    if pior.atingimento < CEM:
        partes = [f"{proj} de {pct_texto(pior.atingimento, 0)} da meta"]
        serie = series[pior.v.codigo]
        queda = em_queda(serie)
        if queda >= 2:
            antes = serie[-1 - queda]
            partes.append(
                f"{queda} meses de queda: de {pct_texto(cast(Decimal, antes), 0)} para "
                f"{pct_texto(pior.atingimento, 0)}"
            )
        carteira = carteiras.get(pior.v.codigo)
        if carteira is not None and carteira.vencido > 0:
            partes.append(f"{moeda(carteira.vencido)} vencidos na carteira")
        itens.append(
            ItemDestaqueMes(
                rotulo="Atenção! Precisa de apoio",
                titulo=pior.v.exibicao,
                texto="; ".join(partes),
                status=pior.status if pior.status != "saudavel" else "atencao",
            )
        )
    if not itens:
        return None
    return CartaoEqDestaques(
        id="destaques-mes", tipo="eq-destaques", largura=12, titulo="Destaques do mês", itens=itens
    )


def _detalhe(x: Linha) -> str | None:
    partes = [rotulo(x.v.canal)] if x.v.canal else []
    if x.novo:
        partes.append(f"novo, {x.casa}º mês")
    return " · ".join(partes) or None


def cartao_ranking(linhas: list[Linha], mp: MesPainel) -> CartaoContraMeta:
    return CartaoContraMeta(
        id="ranking",
        tipo="contra-meta",
        largura=8,
        titulo="Ranking por projeção" if mp.aberto else "Ranking por atingimento",
        subtitulo=(
            "Projeção de cada vendedor contra a própria meta. O traço é a meta dele."
            if mp.aberto
            else "Vendido por cada vendedor contra a própria meta. O traço é a meta dele."
        ),
        layout="ranking",
        rotulo_realizado="projeção" if mp.aberto else "vendido",
        rotulo_meta="meta",
        itens=[
            ItemContraMeta(
                nome=x.v.exibicao,
                detalhe=_detalhe(x),
                status=x.status,
                atingimento=pct(x.atingimento, 0),
                realizado=brl(x.projecao),
                meta=brl(x.meta),
            )
            for x in linhas
        ],
        limite=LIMITE_LISTA,
    )


def cartao_rampa(
    linhas: list[Linha],
    curva: list[Decimal],
    atingimento: Callable[[date, str], Decimal | None],
    primeiros: Mapping[str, date],
    mes: date,
) -> CartaoGraficos | None:
    novos = [x for x in linhas if x.novo]
    if not novos:
        return None
    series = [
        SerieLinha(
            nome="Curva esperada",
            valores=[q(c, 1) for c in curva],
            estilo="pontilhada",
            rotulo_fim="Curva",
        )
    ]
    for i, x in enumerate(novos):
        primeiro = primeiros[x.v.codigo]
        valores: list[Decimal | None] = []
        for k in range(MESES_RAMPA):
            m = mes_menos(primeiro, -k)
            a = atingimento(m, x.v.codigo) if m <= mes else None
            valores.append(None if a is None else q(a, 1))
        series.append(
            SerieLinha(
                nome=x.nome,
                valores=valores,
                estilo="principal" if i == 0 else "secundaria",
                rotulo_fim=x.nome,
            )
        )
    return CartaoGraficos(
        id="rampa",
        tipo="graficos",
        largura=4,
        explicacao=(
            "Compara cada vendedor novo, mês a mês de casa, com a curva esperada em vez da meta "
            f"cheia. A curva é a média dos {MELHORES_NA_CURVA} vendedores atuais com melhor "
            f"atingimento nos últimos {MESES_RAMPA} meses, nos {MESES_RAMPA} primeiros meses "
            "deles."
        ),
        titulo="Rampa dos vendedores novos",
        subtitulo="Atingimento da meta por mês de casa, contra a curva esperada",
        nota=(
            "A curva é calculada pelo histórico da própria empresa: a média dos "
            f"{MELHORES_NA_CURVA} vendedores atuais com melhor atingimento nos últimos "
            f"{MESES_RAMPA} meses, nos seus primeiros {MESES_RAMPA} meses. O início de cada "
            "vendedor é o primeiro mês com venda."
        ),
        graficos=[
            GraficoCartao(
                grafico=GraficoLinhas(
                    tipo="linhas",
                    unidade="pct",
                    casas=0,
                    piso=Decimal(0),
                    rotulos=["1º mês", *(f"{k}º" for k in range(2, MESES_RAMPA + 1))],
                    titulos=[f"{k}º mês de casa" for k in range(1, MESES_RAMPA + 1)],
                    series=series,
                )
            )
        ],
    )


def cartao_mapa(linhas: list[Linha], mp: MesPainel) -> CartaoGraficos | None:
    pontos = [x for x in linhas if x.clientes > 0 and x.vendido > 0]
    if len(pontos) < 2:
        return None
    proj = "Projeção" if mp.aberto else "Atingimento"
    return CartaoGraficos(
        id="mapa-produtividade",
        tipo="graficos",
        largura=12,
        explicacao=(
            "Cada bolha é um vendedor. Para a direita, mais clientes atendidos; para cima, mais "
            "venda por cliente. O tamanho é o vendido e a cor, o atingimento da meta. As linhas "
            "são as medianas da equipe."
        ),
        titulo="Mapa de produtividade",
        subtitulo=(
            "Como cada vendedor vende: quantos clientes atende e quanto vende para cada um. "
            "O tamanho é o vendido; a cor, o atingimento da meta."
        ),
        graficos=[
            GraficoCartao(
                grafico=GraficoDispersao(
                    tipo="dispersao",
                    eixo_x=EixoDispersao(rotulo="Clientes atendidos no mês", unidade="qtd"),
                    eixo_y=EixoDispersao(rotulo="Venda por cliente", unidade="brl"),
                    corte_x=mediana([Decimal(x.clientes) for x in pontos]),
                    corte_y=q(mediana([x.vendido / x.clientes for x in pontos])),
                    quadrantes=[
                        Quadrante(
                            posicao="superior-esquerdo", rotulo="Poucos clientes, compra alta"
                        ),
                        Quadrante(
                            posicao="superior-direito", rotulo="Muitos clientes, compra alta"
                        ),
                        Quadrante(
                            posicao="inferior-esquerdo", rotulo="Poucos clientes, compra baixa"
                        ),
                        Quadrante(
                            posicao="inferior-direito", rotulo="Muitos clientes, compra baixa"
                        ),
                    ],
                    pontos=[
                        PontoDispersao(
                            nome=x.nome,
                            x=Decimal(x.clientes),
                            y=q(x.vendido / x.clientes),
                            tamanho=q(x.vendido),
                            status=x.status,
                            rotular=True,
                            dica=[
                                ItemValor(rotulo="Vendedor", valor=x.v.exibicao),
                                ItemValor(
                                    rotulo="Clientes atendidos", valor=qtd(Decimal(x.clientes))
                                ),
                                ItemValor(
                                    rotulo="Venda por cliente",
                                    valor=brl(x.vendido / x.clientes, compacto=False),
                                ),
                                ItemValor(rotulo="Vendido", valor=brl(x.vendido)),
                                ItemValor(
                                    rotulo=proj,
                                    valor=f"{pct_texto(x.atingimento, 0)} da meta",
                                ),
                            ],
                        )
                        for x in pontos
                    ],
                )
            )
        ],
    )


def _fundo(valor: Decimal, referencia: Decimal) -> Status:
    """Calor: na referência ou acima, saudável; até 10 p.p. abaixo, atenção."""
    if valor >= referencia:
        return "saudavel"
    return "atencao" if valor >= referencia - 10 else "critico"


def cartao_calor(
    linhas: list[Linha],
    series: Mapping[str, list[Decimal | None]],
    curva: list[Decimal] | None,
    primeiros: Mapping[str, date],
    mes: date,
    mp: MesPainel,
) -> CartaoTabela:
    meses = [*meses_antes(mes, MESES_CALOR - 1), mes]
    rotulos = rotulos_meses(meses)
    if mp.aberto:
        rotulos[-1] += "*"
    tabela: list[LinhaTabela] = []
    for x in linhas:
        serie = series[x.v.codigo]
        celulas = [Celula(valor=x.v.exibicao, etiqueta="rampa" if x.novo and curva else None)]
        for m, a in zip(meses, serie, strict=True):
            if a is None:
                celulas.append(Celula(valor="–", tom="apagado"))
                continue
            referencia = Decimal(100)
            sub = None
            primeiro = primeiros.get(x.v.codigo)
            if x.novo and curva and primeiro is not None:
                k = meses_de_casa(primeiro, m) - 1
                if 0 <= k < MESES_RAMPA:
                    referencia = q(curva[k], 0)
                    sub = f"curva: {numero(referencia)}%"
            celulas.append(Celula(valor=pct(a, 0), fundo=_fundo(a, referencia), sub=sub))
        # "Em 3 meses": do 3º mês antes até o da tela; sem ele, desde o primeiro com número
        janela = serie[-(MESES_EVOLUCAO + 1) :]
        base = janela[0]
        desde_entrada = False
        if base is None:
            base = next((a for a in janela[1:-1] if a is not None), None)
            desde_entrada = True
        if base is None or serie[-1] is None:
            celulas.append(Celula(valor="–", tom="apagado"))
        else:
            d = serie[-1] - base
            celulas.append(
                Celula(
                    valor=pp(d, 0),
                    com_sinal=True,
                    seta=True,
                    negrito=True,
                    tom="saudavel" if d > 0 else "critico" if d < 0 else "apagado",
                    sub="desde a entrada" if desde_entrada else None,
                )
            )
        tabela.append(LinhaTabela(celulas=celulas))
    subtitulo = "Percentual da meta em cada mês."
    if mp.aberto:
        subtitulo += f" {nome_mes(mes).capitalize()} é projeção."
    if curva and any(x.novo for x in linhas):
        subtitulo += " Novos são comparados com a curva de rampa."
    return CartaoTabela(
        id="atingimento-6-meses",
        tipo="tabela",
        variante="calor",
        largura=12,
        titulo=f"Atingimento nos últimos {MESES_CALOR} meses",
        subtitulo=subtitulo,
        colunas=[
            ColunaTabela(rotulo="Vendedor", alinhar="esquerda"),
            *(ColunaTabela(rotulo=r, alinhar="centro") for r in rotulos),
            ColunaTabela(rotulo=f"Em {MESES_EVOLUCAO} meses", alinhar="centro"),
        ],
        linhas=tabela,
        limite=LIMITE_LISTA,
    )


def cartao_report(
    linhas: list[Linha],
    metas: Metas,
    carteiras: Mapping[str, Carteira],
    mp: MesPainel,
    dados: DadosEquipe,
    conn: Conexao,
    ctx: ContextoConsolidado,
    sem_filtro: bool,
    vendedores: Mapping[str, Vendedor],
    fora_no_mes: Sequence[str] = (),
    f_meta: Farol | None = None,
) -> CartaoEqIndicadores:
    metas_clientes = {x.v.codigo: metas.de(mp.mes, [x.v.codigo], clientes=True) for x in linhas}
    com_clientes = any(m is not None for m in metas_clientes.values())
    # clientes no fim do mês para cada cliente de hoje (curva do mês anterior)
    fator = clientes_no_fim(conn, ctx, mp, 1, dados.novos_anterior)
    sem = Celula(valor="–", tom="apagado")

    # (grupo, coluna), na ordem das células; o vendedor (None) entra em todos os grupos
    com_grupo: list[tuple[str | None, ColunaTabela]] = [
        (None, ColunaTabela(rotulo="Vendedor", alinhar="esquerda")),
        ("vendas", ColunaTabela(rotulo="Canal", alinhar="esquerda")),
        ("vendas", ColunaTabela(rotulo="Meta do mês")),
        ("vendas", ColunaTabela(rotulo="Vendido")),
        ("ritmo", ColunaTabela(rotulo="Média diária meta")),
        ("ritmo", ColunaTabela(rotulo="Média diária real")),
        ("vendas", ColunaTabela(rotulo="Projeção" if mp.aberto else "Fechamento")),
        ("vendas", ColunaTabela(rotulo="% da meta")),
    ]
    if mp.aberto:
        com_grupo.append(("ritmo", ColunaTabela(rotulo="Necessário por dia")))
    if com_clientes:
        com_grupo.append(("clientes", ColunaTabela(rotulo="Clientes meta")))
    com_grupo += [
        ("clientes", ColunaTabela(rotulo="Clientes atendidos")),
        ("margem", ColunaTabela(rotulo="Margem")),
    ]
    if carteiras:
        com_grupo += [
            ("margem", ColunaTabela(rotulo="Vencido na carteira")),
            ("margem", ColunaTabela(rotulo="Prazo de recebimento")),
        ]
    colunas = [c for _, c in com_grupo]
    grupos = [
        GrupoColunas(
            id=g,
            rotulo=rotulo_grupo,
            colunas=[0, *(i for i, (gg, _) in enumerate(com_grupo) if gg == g)],
        )
        for g, rotulo_grupo in GRUPOS_REPORT
    ]

    tabela: list[LinhaTabela] = []
    for x in linhas:
        media_meta = x.meta / mp.du_mes if mp.du_mes else None
        media_real = x.vendido / mp.du_passados if mp.du_passados else None
        celulas = [
            Celula(valor=x.v.exibicao),
            Celula(valor=rotulo(x.v.canal) if x.v.canal else "–", tom="apagado"),
            Celula(valor=brl(x.meta)),
            Celula(valor=brl(x.vendido)),
            sem if media_meta is None else Celula(valor=brl(media_meta)),
            sem
            if media_real is None or media_meta is None
            else Celula(valor=brl(media_real), fundo=contra_referencia(media_real, media_meta)),
            Celula(valor=brl(x.projecao)),
            Celula(valor=pct(x.atingimento, 0), fundo=x.status, negrito=True),
        ]
        if mp.aberto:
            necessario = (x.meta - x.vendido) / mp.du_restantes
            celulas.append(Celula(valor=brl(max(necessario, ZERO))))
        meta_cli = metas_clientes[x.v.codigo]
        if com_clientes:
            celulas.append(sem if meta_cli is None else Celula(valor=qtd(meta_cli)))
        fundo_cli: Status | None = None
        if meta_cli is not None and fator is not None:
            fundo_cli = contra_referencia(x.clientes * fator, meta_cli)
        celulas.append(Celula(valor=qtd(Decimal(x.clientes)), fundo=fundo_cli))
        celulas.append(sem if x.margem is None else Celula(valor=pct(x.margem)))
        if carteiras:
            carteira = carteiras.get(x.v.codigo)
            celulas.append(sem if carteira is None else Celula(valor=brl(carteira.vencido)))
            celulas.append(
                sem
                if carteira is None or carteira.prazo is None
                else Celula(valor=dias(carteira.prazo))
            )
        tabela.append(LinhaTabela(celulas=celulas))

    nota = None
    if sem_filtro:
        na_equipe = {x.v.codigo for x in linhas}
        fora = sorted(
            (
                c
                for c, d in dados.mes.items()
                if d.valor > 0 and c not in na_equipe and c not in fora_no_mes
            ),
            key=lambda c: (len(c), c),
        )
        sem_nome = sorted(
            (c for c in na_equipe if not (vendedores.get(c) and vendedores[c].nome)),
            key=lambda c: (len(c), c),
        )
        partes = []
        if fora_no_mes:
            partes.append(
                f"Fora da tabela e da meta da equipe, por ser canal e não vendedor: "
                f"{nomes_fora(fora_no_mes, vendedores)}. A venda e a meta entram no total da "
                "empresa e nos Canais da tela Vendas."
            )
        if fora:
            partes.append(
                "Ficam fora da tabela os códigos de vendedor com venda no mês e sem meta: "
                f"{lista(fora)}."
            )
        if sem_nome:
            partes.append(f"Sem nome no cadastro de vendedores: {lista(sem_nome)}.")
        nota = " ".join(partes) or None
    return CartaoEqIndicadores(
        id="report-equipe",
        tipo="eq-indicadores",
        variante="compacta",
        largura=12,
        titulo="Indicadores por vendedor",
        subtitulo="Metas, vendas, clientes e carteira no período selecionado.",
        explicacao=(
            "Os números de cada vendedor no mês, um grupo de colunas por vez. As colunas com "
            "meta ganham a cor do farol: azul no ritmo, amarelo perto, vermelho abaixo."
        ),
        nota=nota,
        legenda=legenda_farol(mp, f_meta),
        colunas=colunas,
        linhas=tabela,
        limite=LIMITE_LISTA,
        filtros=[FiltroTabela(coluna=1, rotulo="Canal", todos="Todos os canais")],
        rotulo_grupos="Indicadores",
        grupos=grupos,
        grupo_padrao="vendas",
    )


def legenda_farol(mp: MesPainel, f: Farol | None) -> list[ItemLegenda]:
    """As três cores das células com meta. Os números são os do "% da meta" (o parâmetro do
    cliente); sem o farol, só os nomes."""
    if f is None:
        faixas = ("", "", "")
    else:
        a, c = numero(f.faixa.atencao), numero(f.faixa.critico)
        faixas = (f" ({a}% ou mais)", f" ({c}% a {a}%)", f" (abaixo de {c}%)")
    return [
        ItemLegenda(
            nome=("No ritmo da meta" if mp.aberto else "Bateu a meta") + faixas[0],
            marca="quadrado-saudavel",
        ),
        ItemLegenda(nome="Perto da meta" + faixas[1], marca="quadrado-atencao"),
        ItemLegenda(nome="Abaixo da meta" + faixas[2], marca="quadrado-critico"),
    ]
