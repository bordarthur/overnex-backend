"""FIN-03 — Receber e pagar. REGRAS PROVISÓRIAS: confirmar com o negócio (ver TODO.md).

Lê os títulos a receber (f_receitas_*) e a pagar (f_despesas_*) com as regras da seção
Financeiro da Visão geral (app/telas/visao_geral/financeiro.py): título em aberto numa data
= emitido até ela e sem pagamento até ela (pagamento antes de 1901 = sem pagamento), valor
inteiro do título (baixa parcial fora), modelo D+2 (vencido = vencimento + 2 dias úteis até
a data; antes disso, em compensação). Colunas por papel (padrão: as da PJ Cortes, trocadas
por cfg.fonte_carga.colunas_modelo): os do Financeiro e mais cliente e vendedor no a
receber, fornecedor no a pagar. Nomes e limite de crédito vêm de d_cliente_*,
d_fornecedor_* e d_vendedor_*.

- posição ("hoje"): a data da última carga; com `mes` fechado, o último dia do mês;
- filtro vendedor (só se os títulos a receber têm vendedor): muda todo o lado a receber
  (KPIs, janelas, carteira, cobrança, inadimplência e prazo de recebimento); o a pagar não
  muda, e as janelas mostram só o a receber, sem a sobra;
- filtro atraso: só a lista "Quem cobrar" (atraso do título vencido mais antigo do
  cliente);
- KPIs: a receber e a pagar nos próximos 30 dias (vencimento de hoje até hoje + 30, como na
  Visão geral) e a inadimplência (vencido ÷ carteira) contra a média do fim dos 12 meses
  fechados (farol.inadimplencia, em p.p.). O a pagar sai em % da média paga por mês nos 6
  meses fechados (farol.pagar_lancado). Sem saldo bancário, ficam fora "Saldo em caixa
  hoje", "Saldo em 30 dias" e o "Saldo no fim" das janelas;
- janelas de 7, 15 e 30 dias, com as datas no título ("Próximos 30 dias (16/11 a 16/12)",
  também no contexto dos KPIs): o que vence a receber e a pagar e a sobra; alerta "Dado
  incompleto" com o a pagar de 30 dias fora do saudável de farol.pagar_lancado;
- carteira: idade em 5 faixas; no a receber, o que está em compensação sai do a vencer e
  ganha faixa e quadro próprios (no a pagar, continua dentro do a vencer); os 6 maiores
  saldos (etiqueta "vencido" com algum título vencido), prazo médio do último mês fechado
  contra a média de 12 meses (farol.prazo_recebimento e farol.prazo_pagamento, em dias).
  Sem PDD: falta a regra;
- quem cobrar: os 20 clientes com mais vencido. Chance de receber: a parte do valor dos
  títulos do cliente com vencimento entre 12 meses e 30 dias atrás que foi paga até 30 dias
  depois do vencimento (Alta a partir de 90%, Média a partir de 70%, Baixa abaixo; sem
  título nesse período, "sem histórico"). "Parou de comprar": nenhum título emitido nos
  últimos 60 dias. Fundo do atraso: até 30 dias saudável, até 60 atenção, acima crítico;
- a pagar por semana: as 4 semanas a partir de hoje, só o lançado, contra a média paga
  por semana (média por mês × 12 ÷ 52): acima dela, atenção; acima de 130%, crítico;
- inadimplência por mês de vencimento (6 meses fechados): % do valor ainda em aberto 15,
  30, 60 e 90 dias depois do vencimento, só quando o fim do mês mais esse prazo já passou
  ("ainda não"). Fundo pela média da coluna: acima, atenção; 15% acima, crítico;
- idade dos vencidos e inadimplência no fim de cada um dos 12 meses fechados (D+2 no fim do
  mês), e os prazos médios de recebimento e de pagamento nesses meses;
- limite de crédito: só se d_cliente_* tem limite cadastrado (> 0) para algum cliente;
  clientes com o total em aberto (todos os vendedores) acima do limite.

Fora, por falta de fonte ou de regra: saldo bancário, PDD e ciclo de caixa (precisa do
prazo de estoque).
"""

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from psycopg import sql

from app.core.db import Conexao, em_uma_ida
from app.seguranca.acesso import ContextoConsolidado
from app.seguranca.setores import DISTRIBUIDORA
from app.telas.calendario import feriados, ultimo_dia_do_mes
from app.telas.contrato import Status
from app.telas.moldura import UltimaCarga
from app.telas.padrao import ItemVgx
from app.telas.paineis.base import (
    Consulta,
    Conteudo,
    Opcoes,
    Tipo,
    Vendedor,
    escolher,
    mediana,
    parametros,
    selecao,
    slug,
    tem_papel,
    um_por_codigo,
)
from app.telas.paineis.contrato import Cartao, FiltroPainel, OpcaoFiltro
from app.telas.paineis.contrato_receber_pagar import (
    AlertaLado,
    BotoesCobrar,
    CartaoRpCascata,
    CartaoRpCiclo,
    CartaoRpCobrar,
    CartaoRpIdade,
    CartaoRpInad12,
    CartaoRpLados,
    CartaoRpLimite,
    CartaoRpModulo,
    CartaoRpPrazos,
    CartaoRpSafra,
    CelulaSafra,
    EtapaCiclo,
    FaixaIdadeRp,
    GrupoPrazos,
    HojeCiclo,
    ItemLegendaStatus,
    LadoContas,
    LegendaChance,
    LegendaMaiores,
    LegendaMensal,
    LinhaCiclo,
    LinhaCobrar,
    LinhaLimite,
    LinhaMaior,
    LinhaSafra,
    MaioresSaldos,
    MarcoSerie,
    MediaSafra,
    MediaSerie,
    MensalCiclo,
    SerieIdade,
    SerieMensal,
    TomIdade,
    TomVencido,
    VencidoLado,
)
from app.telas.paineis.estoque import cobertura_media
from app.telas.paineis.formato import CEM, brl, nome_mes, pct, plural, q
from app.telas.regras_m38 import (
    REGRA_INADIMPLENCIA,
    REGRA_PAGAR_LANCADO,
    REGRA_PRAZO,
    REGRA_SAFRA,
    arredondado,
    status_inadimplencia,
    status_pagar_lancado,
    status_prazo,
    status_safra,
)
from app.telas.visao_geral.contra_referencia import Mensal, rotulo_eixo
from app.telas.visao_geral.contrato import NomesTendencia, Tendencia, Trecho, Unidade, Valor
from app.telas.visao_geral.financeiro import (
    COLUNAS_PAGAR,
    COLUNAS_RECEBER,
    cartao_proximos_dias,
    cascata,
    datas_do_titulo,
    media_paga,
    meses_pagos,
    titulo_valido,
    ultimo_vencimento_vencido,
)
from app.telas.visao_geral.router import recorte
from app.telas.visao_geral.texto import moeda, numero
from app.telas.visao_geral.vendas import (
    TabelaDoCliente,
    filtro_empresa,
    mes_menos,
    tabelas_do_cliente,
)

# papel → coluna (as da PJ Cortes)
COLUNAS_RECEBER_PAINEL: Mapping[str, str] = {
    **COLUNAS_RECEBER,
    "cliente": "en_codigocliente",
    "vendedor": "en_codigovendedor",
}
COLUNAS_PAGAR_PAINEL: Mapping[str, str] = {**COLUNAS_PAGAR, "fornecedor": "en_codigofornecedor"}
COLUNAS_CLIENTE: Mapping[str, str] = {
    "codigo": "en_codigocliente",
    "nome": "en_fantasia",
    "razao": "en_razaosocial",
    "limite": "en_limitecredito",
}
COLUNAS_FORNECEDOR: Mapping[str, str] = {
    "codigo": "en_codigofornecedor",
    "nome": "en_fantasia",
    "razao": "en_razaosocial",
}
COLUNAS_VENDEDOR: Mapping[str, str] = {"codigo": "en_codigovendedor", "nome": "en_nome"}

MESES_SERIE = 12
MESES_SAFRA = 6
# a média de cada idade da safra: os 12 meses de vencimento antes do mês de hoje
MESES_SAFRA_MEDIA = 12
# o minigráfico de 6 meses do topo e dos prazos
MESES_TENDENCIA = 6
DIAS_SAFRA = (15, 30, 60, 90)
JANELAS = (7, 15, 30)
SEMANAS = 4
# linhas do "Quem cobrar hoje" e do "Clientes acima do limite" antes do "Ver todos"; a API
# manda todas (o Quem cobrar mandava só 20, pedido da demonstração de 16/11/2026)
PRIMEIRAS = 10
MAIORES = 6
# chance de receber: pago até este número de dias depois do vencimento
DIAS_CHANCE = 30
CHANCE_ALTA = Decimal(90)
CHANCE_MEDIA = Decimal(70)
DIAS_SEM_COMPRA = 60
# safra: acima da média da coluna, atenção; acima de 115% dela, crítico
TOLERANCIA_SAFRA = Decimal("1.15")
# a pagar na semana contra a média paga por semana
SEMANA_CRITICA = Decimal("1.3")
FAIXAS_SERIE = ("1 a 15 dias", "16 a 30", "31 a 60", "61 a 90", "Mais de 90")
# atraso do filtro: id → (de, até) em dias
ATRASOS: Mapping[str, tuple[int, int]] = {
    "ate-30": (1, 30),
    "31-90": (31, 90),
    "mais-90": (91, 1_000_000),
}
TODOS_OS_ATRASOS = (1, 1_000_000)
ATRASO = Opcoes(
    filtro=FiltroPainel(
        id="atraso",
        rotulo="Atraso",
        opcoes=[
            OpcaoFiltro(id="todos", rotulo="Todos"),
            OpcaoFiltro(id="ate-30", rotulo="Até 30 dias"),
            OpcaoFiltro(id="31-90", rotulo="31 a 90 dias"),
            OpcaoFiltro(id="mais-90", rotulo="Mais de 90 dias"),
        ],
        padrao="todos",
    ),
    valores={k: (k,) for k in ATRASOS},
)
ZERO = Decimal(0)


# ---------- fontes ----------


@dataclass(frozen=True)
class Fontes:
    receber: list[TabelaDoCliente]
    pagar: list[TabelaDoCliente]
    clientes: list[TabelaDoCliente]
    fornecedores: list[TabelaDoCliente]
    vendedores: list[TabelaDoCliente]


def fontes(conn: Conexao, ctx: ContextoConsolidado) -> Fontes:
    c = ctx.cliente_id
    return Fontes(
        receber=tabelas_do_cliente(conn, c, "f_receitas_", COLUNAS_RECEBER_PAINEL),
        pagar=tabelas_do_cliente(conn, c, "f_despesas_", COLUNAS_PAGAR_PAINEL),
        clientes=tabelas_do_cliente(conn, c, "d_cliente_", COLUNAS_CLIENTE),
        fornecedores=tabelas_do_cliente(conn, c, "d_fornecedor_", COLUNAS_FORNECEDOR),
        vendedores=tabelas_do_cliente(conn, c, "d_vendedor_", COLUNAS_VENDEDOR),
    )


# ---------- posição ----------


@dataclass(frozen=True)
class Posicao:
    hoje: date
    # vencimento mais recente já vencido em `hoje` (D+2)
    limite: date
    # fim de cada um dos 12 meses fechados antes do mês de `hoje`, e o limite do D+2 nele
    fins: tuple[date, ...]
    limites: tuple[date, ...]

    @property
    def aberto(self) -> date:
        return self.hoje.replace(day=1)

    @property
    def meses(self) -> list[date]:
        return [d.replace(day=1) for d in self.fins]

    @property
    def inicios(self) -> list[date]:
        """O primeiro dia dos meses fechados do minigráfico (o de hoje é a carteira)."""
        return self.meses[-(MESES_TENDENCIA - 1) :]


def posicao(conn: Conexao, ctx: ContextoConsolidado, hoje: date) -> Posicao:
    aberto = hoje.replace(day=1)
    fins = tuple(ultimo_dia_do_mes(mes_menos(aberto, n)) for n in range(MESES_SERIE, 0, -1))
    # um mês antes do primeiro fim: o D+2 de um vencimento volta alguns dias
    fer = feriados(conn, ctx.cliente_id, mes_menos(aberto, MESES_SERIE + 1), hoje)
    return Posicao(
        hoje=hoje,
        limite=ultimo_vencimento_vencido(hoje, fer),
        fins=fins,
        limites=tuple(ultimo_vencimento_vencido(d, fer) for d in fins),
    )


# ---------- leitura ----------


def _titulos(
    ctx: ContextoConsolidado, tabelas: list[TabelaDoCliente], papel_pessoa: str
) -> sql.Composable:
    """Títulos limpos (vencimento vazio = emissão; pagamento antes de 1901 = sem
    pagamento), com `do_vendedor` = entra no filtro de vendedor."""
    campos: Mapping[str, tuple[str, Tipo]] = {
        "emissao": ("emissao", "data"),
        "vencimento": ("vencimento", "data"),
        "pagamento": ("pagamento", "data"),
        "valor": ("valor", "numero"),
        "pessoa": (papel_pessoa, "texto"),
        "vendedor": ("vendedor", "texto"),
    }
    return sql.SQL(
        """
        select {datas},
               valor, pessoa, vendedor,
               (%(vendedores)s::text[] is null or vendedor = any(%(vendedores)s)) as do_vendedor
          from ({linhas}) x
         where {valido}
        """
    ).format(
        datas=datas_do_titulo(),
        valido=titulo_valido(),
        linhas=selecao(tabelas, campos, filtro_empresa(ctx)),
    )


# nomes das posições do array `v` de cada parte da consulta_lado
CARTEIRA = (
    "a_vencer",
    "compensando",
    "ate_30",
    "ate_60",
    "ate_90",
    "mais_90",
    *(f"prox_{d}" for d in JANELAS),
    "pessoas_atraso",
    "pessoas",
    *(f"semana_{i}" for i in range(1, SEMANAS + 1)),
    # Σ dias de atraso × valor dos vencidos (prazo médio vencido)
    "dias_vencido",
)
SERIE = ("ate_15", "ate_30", "ate_60", "ate_90", "mais_90", "aberto", "dias_vencido")
INICIOS = ("prox_30",)
PAGOS = ("valor", "dias_valor")
SAFRA = ("total", *(f"d{d}" for d in DIAS_SAFRA))


PARTES_LADO = ("carteira", "serie", "pagos", "safra", "inicios")


def consulta_lado(
    ctx: ContextoConsolidado,
    tabelas: list[TabelaDoCliente],
    papel_pessoa: str,
    pos: Posicao,
    vendedores: Sequence[str] | None,
    partes: Collection[str] | None = None,
) -> Consulta:
    """Uma leitura dos títulos (CTE materializada) e quatro partes (`partes`: só estas, de
    PARTES_LADO; None, todas), cada uma com os valores num array (nomes em CARTEIRA, SERIE,
    PAGOS e SAFRA):
    - carteira: em aberto hoje por faixa, a vencer nas janelas e nas semanas, pessoas;
    - serie: no fim de cada mês da série, vencido por faixa de atraso e em aberto;
    - pagos: por mês de pagamento, valor e dias até o pagamento × valor (prazo médio;
      pagamento antes da emissão conta 0 dias);
    - safra: por mês de vencimento, o valor e o que ainda estava em aberto 15, 30, 60 e 90
      dias depois do vencimento."""
    janelas = sql.SQL(", ").join(
        sql.SQL("coalesce(sum(valor) filter (where atraso between {} and 0), 0)").format(
            sql.Literal(-d)
        )
        for d in JANELAS
    )
    semanas = sql.SQL(", ").join(
        sql.SQL("coalesce(sum(valor) filter (where atraso between {} and {}), 0)").format(
            sql.Literal(-(7 * i + 6)), sql.Literal(-7 * i)
        )
        for i in range(SEMANAS)
    )
    safra = sql.SQL(", ").join(
        sql.SQL(
            "coalesce(sum(valor) filter ("
            "where pagamento is null or pagamento > vencimento + {}), 0)"
        ).format(sql.Literal(d))
        for d in DIAS_SAFRA
    )
    trechos = {
        "carteira": sql.SQL(
            """
        select 'carteira' as parte, null::date as dia, array[
                   coalesce(sum(valor) filter (where atraso <= 0), 0),
                   coalesce(sum(valor) filter (where atraso > 0 and not vencido), 0),
                   coalesce(sum(valor) filter (where vencido and atraso <= 30), 0),
                   coalesce(sum(valor) filter (where vencido and atraso between 31 and 60), 0),
                   coalesce(sum(valor) filter (where vencido and atraso between 61 and 90), 0),
                   coalesce(sum(valor) filter (where vencido and atraso > 90), 0),
                   {janelas},
                   count(distinct pessoa) filter (where vencido),
                   count(distinct pessoa),
                   {semanas},
                   coalesce(sum(atraso * valor) filter (where vencido), 0)
               ]::numeric[] as v
          from a
            """
        ).format(janelas=janelas, semanas=semanas),
        "serie": sql.SQL(
            """
        select 'serie' as parte, fim.dia as dia, array[
                   coalesce(sum(t.valor) filter (
                       where t.vencimento <= fim.limite and fim.dia - t.vencimento <= 15), 0),
                   coalesce(sum(t.valor) filter (
                       where t.vencimento <= fim.limite
                         and fim.dia - t.vencimento between 16 and 30), 0),
                   coalesce(sum(t.valor) filter (
                       where t.vencimento <= fim.limite
                         and fim.dia - t.vencimento between 31 and 60), 0),
                   coalesce(sum(t.valor) filter (
                       where t.vencimento <= fim.limite
                         and fim.dia - t.vencimento between 61 and 90), 0),
                   coalesce(sum(t.valor) filter (
                       where t.vencimento <= fim.limite and fim.dia - t.vencimento > 90), 0),
                   coalesce(sum(t.valor), 0),
                   coalesce(sum((fim.dia - t.vencimento) * t.valor) filter (
                       where t.vencimento <= fim.limite), 0)
               ]::numeric[] as v
          from fim
          left join t
            on t.emissao <= fim.dia and (t.pagamento is null or t.pagamento > fim.dia)
         group by fim.dia
            """
        ),
        "pagos": sql.SQL(
            """
        select 'pagos' as parte, date_trunc('month', pagamento)::date as dia,
               array[sum(valor), sum(greatest(pagamento - emissao, 0) * valor)]::numeric[] as v
          from t
         where pagamento >= %(de)s and pagamento <= %(hoje)s
         group by 2
            """
        ),
        "safra": sql.SQL(
            """
        select 'safra' as parte, date_trunc('month', vencimento)::date as dia,
               array[sum(valor), {safra}]::numeric[] as v
          from t
         where vencimento >= %(safra_de)s and vencimento < %(safra_ate)s
         group by 2
            """
        ).format(safra=safra),
        "inicios": sql.SQL(
            """
        select 'inicios' as parte, ini.dia as dia, array[
                   coalesce(sum(t.valor) filter (
                       where t.vencimento between ini.dia and ini.dia + 30), 0)
               ]::numeric[] as v
          from unnest(%(inicios)s::date[]) as ini (dia)
          left join t
            on t.emissao <= ini.dia and (t.pagamento is null or t.pagamento > ini.dia)
         group by ini.dia
            """
        ),
    }
    escolhidas = [trechos[p] for p in PARTES_LADO if partes is None or p in partes]
    return sql.SQL(
        """
        with t as materialized (select * from ({titulos}) x where do_vendedor),
        a as (
            select %(hoje)s::date - vencimento as atraso,
                   vencimento <= %(limite)s as vencido,
                   valor, pessoa
              from t
             where emissao <= %(hoje)s and (pagamento is null or pagamento > %(hoje)s)
        ),
        fim as (select * from unnest(%(fins)s::date[], %(limites)s::date[]) as f (dia, limite))
        {partes}
        """
    ).format(
        titulos=_titulos(ctx, tabelas, papel_pessoa),
        partes=sql.SQL("union all").join(escolhidas),
    ), parametros(
        ctx,
        vendedores=None if vendedores is None else list(vendedores),
        hoje=pos.hoje,
        limite=pos.limite,
        fins=list(pos.fins),
        limites=list(pos.limites),
        de=pos.meses[0],
        safra_de=mes_menos(pos.aberto, MESES_SAFRA_MEDIA),
        safra_ate=pos.aberto,
        inicios=list(pos.inicios),
    )


@dataclass(frozen=True)
class Carteira:
    """Títulos em aberto hoje."""

    # nomes em CARTEIRA
    valores: Mapping[str, Decimal]

    @property
    def a_vencer(self) -> Decimal:
        """Vencimento a partir de hoje, mais o que está em compensação (D+2)."""
        return self.valores["a_vencer"] + self.valores["compensando"]

    @property
    def faixas_vencidas(self) -> list[Decimal]:
        """1 a 30, 31 a 60, 61 a 90 e mais de 90 dias."""
        return [self.valores[k] for k in ("ate_30", "ate_60", "ate_90", "mais_90")]

    @property
    def vencido(self) -> Decimal:
        return sum(self.faixas_vencidas, ZERO)

    @property
    def total(self) -> Decimal:
        return self.a_vencer + self.vencido

    def proximos(self, dias: int) -> Decimal:
        return self.valores[f"prox_{dias}"]

    @property
    def semanas(self) -> list[Decimal]:
        return [self.valores[f"semana_{i}"] for i in range(1, SEMANAS + 1)]


@dataclass(frozen=True)
class PontoMes:
    # último dia do mês
    dia: date
    # vencido por faixa (FAIXAS_SERIE)
    faixas: tuple[Decimal, ...]
    aberto: Decimal
    # Σ dias de atraso × valor dos vencidos no fim do mês
    dias_vencido: Decimal = ZERO

    @property
    def vencido(self) -> Decimal:
        return sum(self.faixas, ZERO)

    @property
    def prazo_vencido(self) -> Decimal | None:
        return self.dias_vencido / self.vencido if self.vencido else None


@dataclass(frozen=True)
class Safra:
    mes: date
    total: Decimal
    # dias depois do vencimento → valor ainda em aberto
    em_aberto: Mapping[int, Decimal]


@dataclass(frozen=True)
class Lado:
    carteira: Carteira
    serie: list[PontoMes]
    # por mês de pagamento: valor e dias_valor
    pagos: Mensal
    safras: list[Safra]
    # primeiro dia de cada mês do minigráfico → a vencer nos 30 dias seguintes, em aberto nele
    inicios: Mapping[date, Decimal] = field(default_factory=dict)

    def prazo(self, mes: date) -> Decimal | None:
        p = self.pagos.get(mes)
        return p["dias_valor"] / p["valor"] if p and p["valor"] else None


def lado_das_linhas(linhas: Iterable[Mapping[str, Any]]) -> Lado:
    carteira: dict[str, Decimal] = dict.fromkeys(CARTEIRA, ZERO)
    serie: list[PontoMes] = []
    pagos: Mensal = {}
    safras: list[Safra] = []
    inicios: dict[date, Decimal] = {}
    for r in linhas:
        v = [x if x is not None else ZERO for x in r["v"]]
        if r["parte"] == "carteira":
            carteira = dict(zip(CARTEIRA, v, strict=True))
        elif r["parte"] == "inicios":
            inicios[r["dia"]] = v[0]
        elif r["parte"] == "serie":
            serie.append(
                PontoMes(dia=r["dia"], faixas=tuple(v[:5]), aberto=v[5], dias_vencido=v[6])
            )
        elif r["parte"] == "pagos":
            pagos[r["dia"]] = dict(zip(PAGOS, v, strict=True))
        else:
            safras.append(
                Safra(mes=r["dia"], total=v[0], em_aberto=dict(zip(DIAS_SAFRA, v[1:], strict=True)))
            )
    return Lado(
        carteira=Carteira(carteira),
        serie=sorted(serie, key=lambda p: p.dia),
        pagos=pagos,
        safras=sorted(safras, key=lambda s: s.mes),
        inicios=inicios,
    )


def _cadastro(
    ctx: ContextoConsolidado, tabelas: list[TabelaDoCliente], com_limite: bool
) -> sql.Composable:
    """Uma linha por código (codigo, nome, limite); sem cadastro, nenhuma."""
    if not tabelas:
        return sql.SQL("select null::text as codigo, null::text as nome, null::numeric as limite")
    campos: dict[str, tuple[str, Tipo]] = {
        "codigo": ("codigo", "texto"),
        "nome": ("nome", "texto"),
        "razao": ("razao", "texto"),
    }
    if com_limite:
        campos["limite"] = ("limite", "numero")
    limite = sql.SQL("limite") if com_limite else sql.SQL("null::numeric")
    return um_por_codigo(
        selecao(tabelas, campos, filtro_empresa(ctx)),
        sql.SQL("coalesce(nome, razao) as nome, {limite} as limite").format(limite=limite),
        ("coalesce(nome, razao)",),
    )


def consulta_pessoas(
    ctx: ContextoConsolidado,
    tabelas: list[TabelaDoCliente],
    papel_pessoa: str,
    cadastro: list[TabelaDoCliente],
    pos: Posicao,
    vendedores: Sequence[str] | None,
    atraso: tuple[int, int],
    com_limite: bool,
) -> Consulta:
    """Clientes (ou fornecedores) que algum cartão mostra: todos com vencido na faixa de
    `atraso`, os MAIORES saldos e todos acima do limite de crédito.

    `aberto`, `vencido` e `atraso` respeitam o filtro de vendedor; `aberto_total` e
    `vencido_total`, não (o limite é do cliente)."""
    return sql.SQL(
        """
        with t as materialized (select * from ({titulos}) x where pessoa is not null),
        a as (
            select pessoa, vendedor, valor, vencimento, do_vendedor,
                   vencimento <= %(limite)s as vencido
              from t
             where emissao <= %(hoje)s and (pagamento is null or pagamento > %(hoje)s)
        ),
        c as (
            select pessoa,
                   coalesce(sum(valor) filter (where do_vendedor), 0) as aberto,
                   coalesce(sum(valor) filter (where do_vendedor and vencido), 0) as vencido,
                   max(%(hoje)s::date - vencimento) filter (where do_vendedor and vencido)
                       as atraso,
                   sum(valor) as aberto_total,
                   bool_or(vencido) as vencido_total
              from a
             group by pessoa
        ),
        v as (
            select distinct on (pessoa) pessoa, vendedor
              from (select pessoa, vendedor, sum(valor) as s
                      from a
                     where vencido and do_vendedor and vendedor is not null
                     group by 1, 2) x
             order by pessoa, s desc, vendedor
        ),
        h as (
            select pessoa, sum(valor) as historico,
                   coalesce(sum(valor) filter (
                       where pagamento <= vencimento + %(dias_chance)s), 0) as historico_pago
              from t
             where do_vendedor
               and vencimento > %(hoje)s::date - 365
               and vencimento <= %(hoje)s::date - %(dias_chance)s
             group by pessoa
        ),
        e as (select pessoa, max(emissao) as ultima from t where emissao <= %(hoje)s group by 1),
        n as ({cadastro}),
        r as (
            select c.*, v.vendedor, h.historico, h.historico_pago, e.ultima, n.nome, n.limite,
                   case when c.vencido > 0 and c.atraso between %(atraso_de)s and %(atraso_ate)s
                        then row_number() over (
                            partition by c.vencido > 0
                                     and c.atraso between %(atraso_de)s and %(atraso_ate)s
                            order by c.vencido desc, c.pessoa) end as ordem_cobrar,
                   case when c.aberto > 0
                        then row_number() over (
                            partition by c.aberto > 0 order by c.aberto desc, c.pessoa)
                   end as ordem_aberto,
                   case when n.limite > 0 and c.aberto_total > n.limite and c.aberto > 0
                        then row_number() over (
                            partition by n.limite > 0 and c.aberto_total > n.limite
                                     and c.aberto > 0
                            order by c.aberto_total - n.limite desc, c.pessoa) end
                       as ordem_limite,
                   (select coalesce(bool_or(limite > 0), false) from n) as tem_limite
              from c
              left join v using (pessoa)
              left join h using (pessoa)
              left join e using (pessoa)
              left join n on n.codigo = c.pessoa
        )
        select * from r
         where ordem_cobrar is not null or ordem_aberto <= %(maiores)s
            or ordem_limite is not null
        """
    ).format(
        titulos=_titulos(ctx, tabelas, papel_pessoa),
        cadastro=_cadastro(ctx, cadastro, com_limite),
    ), parametros(
        ctx,
        vendedores=None if vendedores is None else list(vendedores),
        hoje=pos.hoje,
        limite=pos.limite,
        dias_chance=DIAS_CHANCE,
        atraso_de=atraso[0],
        atraso_ate=atraso[1],
        maiores=MAIORES,
    )


@dataclass(frozen=True)
class Pessoa:
    codigo: str
    nome: str | None
    aberto: Decimal
    vencido: Decimal
    # dias do título vencido mais antigo
    atraso: int | None
    aberto_total: Decimal
    vencido_total: bool
    # vendedor com mais vencido do cliente
    vendedor: str | None
    # valor dos títulos do período do histórico e o que deles foi pago no prazo da chance
    historico: Decimal | None
    historico_pago: Decimal | None
    ultima: date | None
    limite: Decimal | None
    ordem_cobrar: int | None
    ordem_aberto: int | None
    ordem_limite: int | None

    def exibicao(self, tipo: str) -> str:
        if self.nome:
            limpo = " ".join(self.nome.split())
            return limpo.title() if limpo.isupper() else limpo
        return f"{tipo} {self.codigo}"


def pessoas_das_linhas(linhas: Iterable[Mapping[str, Any]]) -> tuple[list[Pessoa], bool]:
    """As pessoas e se o cadastro tem limite de crédito para alguém."""
    pessoas: list[Pessoa] = []
    tem_limite = False
    for r in linhas:
        tem_limite = tem_limite or bool(r["tem_limite"])
        pessoas.append(
            Pessoa(
                codigo=r["pessoa"],
                nome=r["nome"],
                aberto=r["aberto"],
                vencido=r["vencido"],
                atraso=r["atraso"],
                aberto_total=r["aberto_total"],
                vencido_total=bool(r["vencido_total"]),
                vendedor=r["vendedor"],
                historico=r["historico"],
                historico_pago=r["historico_pago"],
                ultima=r["ultima"],
                limite=r["limite"],
                ordem_cobrar=r["ordem_cobrar"],
                ordem_aberto=r["ordem_aberto"],
                ordem_limite=r["ordem_limite"],
            )
        )
    return pessoas, tem_limite


def _consulta_vendedores(ctx: ContextoConsolidado, f: Fontes) -> dict[str, Consulta]:
    """Os códigos de vendedor dos títulos a receber e o cadastro dos vendedores."""
    consultas: dict[str, Consulta] = {
        "codigos": (
            sql.SQL("select distinct vendedor from ({linhas}) x where vendedor is not null").format(
                linhas=selecao(f.receber, {"vendedor": ("vendedor", "texto")}, filtro_empresa(ctx))
            ),
            parametros(ctx),
        )
    }
    if f.vendedores:
        campos: Mapping[str, tuple[str, Tipo]] = {
            "codigo": ("codigo", "texto"),
            "nome": ("nome", "texto"),
        }
        consultas["cadastro"] = (
            um_por_codigo(selecao(f.vendedores, campos, filtro_empresa(ctx)), "nome"),
            parametros(ctx),
        )
    return consultas


def opcoes_vendedor(codigos: Iterable[str], nomes: Mapping[str, str | None]) -> Opcoes | None:
    """Filtro de vendedor: uma opção por código dos títulos, com o nome do cadastro."""
    itens: list[tuple[str, str, str]] = []
    usados: set[str] = {"todos"}
    for codigo in sorted(set(codigos)):
        exibicao = Vendedor(codigo, nomes.get(codigo), None, None).exibicao
        id_ = slug(exibicao) or slug(codigo)
        if id_ in usados:
            id_ = f"{id_}-{slug(codigo)}"
        usados.add(id_)
        itens.append((exibicao, id_, codigo))
    if not itens:
        return None
    itens.sort()
    return Opcoes(
        filtro=FiltroPainel(
            id="vendedor",
            rotulo="Vendedor",
            opcoes=[
                OpcaoFiltro(id="todos", rotulo="Todos"),
                *(OpcaoFiltro(id=i, rotulo=r) for r, i, _ in itens),
            ],
            padrao="todos",
        ),
        valores={i: (c,) for _, i, c in itens},
    )


# ---------- montagem ----------


@dataclass
class Leitura:
    receber: Lado | None = None
    pagar: Lado | None = None
    clientes: list[Pessoa] = field(default_factory=list)
    fornecedores: list[Pessoa] = field(default_factory=list)
    tem_limite: bool = False


def ler(
    conn: Conexao,
    ctx: ContextoConsolidado,
    f: Fontes,
    pos: Posicao,
    vendedores: Sequence[str] | None,
    atraso: tuple[int, int],
) -> Leitura:
    """Os dois lados e as pessoas, numa ida ao banco."""
    return leitura_das_linhas(
        em_uma_ida(conn, consultas_da_leitura(ctx, f, pos, vendedores, atraso)), f
    )


def _com_limite(f: Fontes) -> bool:
    return any("limite" in t.colunas and t.colunas["limite"] in t.existentes for t in f.clientes)


def consultas_da_leitura(
    ctx: ContextoConsolidado,
    f: Fontes,
    pos: Posicao,
    vendedores: Sequence[str] | None,
    atraso: tuple[int, int],
) -> dict[str, Consulta]:
    consultas: dict[str, Consulta] = {}
    if f.receber:
        consultas["receber"] = consulta_lado(ctx, f.receber, "cliente", pos, vendedores)
        consultas["clientes"] = consulta_pessoas(
            ctx, f.receber, "cliente", f.clientes, pos, vendedores, atraso, _com_limite(f)
        )
    if f.pagar:
        consultas["pagar"] = consulta_lado(ctx, f.pagar, "fornecedor", pos, None)
        consultas["fornecedores"] = consulta_pessoas(
            ctx, f.pagar, "fornecedor", f.fornecedores, pos, None, TODOS_OS_ATRASOS, False
        )
    return consultas


def leitura_das_linhas(linhas: Mapping[str, list[Any]], f: Fontes) -> Leitura:
    """As linhas de `consultas_da_leitura`."""
    com_limite = _com_limite(f)
    leitura = Leitura()
    if f.receber:
        leitura.receber = lado_das_linhas(linhas["receber"])
        leitura.clientes, leitura.tem_limite = pessoas_das_linhas(linhas["clientes"])
        leitura.tem_limite = leitura.tem_limite and com_limite
    if f.pagar:
        leitura.pagar = lado_das_linhas(linhas["pagar"])
        leitura.fornecedores, _ = pessoas_das_linhas(linhas["fornecedores"])
    return leitura


def montar(
    ctx: ContextoConsolidado,
    escolhido: date | None,
    carga: UltimaCarga,
    pedidos: Mapping[str, str | None],
    a_decidir: bool = False,
) -> Conteudo:
    conn = ctx.sessao.conn
    f = fontes(conn, ctx)
    if not f.receber and not f.pagar:
        for valor in pedidos.values():
            escolher(None, valor)
        return Conteudo()

    # módulo Distribuidora: alguma unidade somada é do setor (sem `?unidades=`, todas as
    # liberadas). Sem ele, saem o separador, o Quem cobrar e o limite (e o filtro de atraso,
    # que só vale no Quem cobrar)
    distribuidora = DISTRIBUIDORA in ctx.setores_somados
    atraso_o = ATRASO if f.receber and distribuidora else None
    faixa = escolher(atraso_o, pedidos.get("atraso"))
    atraso = ATRASOS[faixa[0]] if faixa else TODOS_OS_ATRASOS
    hoje = recorte(escolhido, carga.data_snapshot).posicao
    pos = posicao(conn, ctx, hoje)

    vendedor_o: Opcoes | None = None
    nomes_vendedores: dict[str, str | None] = {}
    leitura: Leitura | None = None
    if f.receber and tem_papel(f.receber, "vendedor"):
        if pedidos.get("vendedor") is None:
            # sem vendedor escolhido, a leitura não depende da lista: as duas numa ida
            consultas = {
                **_consulta_vendedores(ctx, f),
                **consultas_da_leitura(ctx, f, pos, None, atraso),
            }
            inicio = em_uma_ida(conn, consultas)
            leitura = leitura_das_linhas(inicio, f)
        else:
            inicio = em_uma_ida(conn, _consulta_vendedores(ctx, f))
        nomes_vendedores = {r["codigo"]: r["nome"] for r in inicio.get("cadastro", [])}
        vendedor_o = opcoes_vendedor((r["vendedor"] for r in inicio["codigos"]), nomes_vendedores)
    filtros = [o.filtro for o in (vendedor_o, atraso_o) if o is not None]
    vendedores = escolher(vendedor_o, pedidos.get("vendedor"))
    if leitura is None:
        leitura = ler(conn, ctx, f, pos, vendedores, atraso)
    # o saldo em conta da cascata é o do fluxo de caixa (importado aqui: o fluxo de caixa
    # importa este módulo, pelo Resultado)
    from app.telas.paineis.fluxo_caixa import saldo_ate

    caixa = saldo_ate(ctx, hoje) if vendedores is None else None
    calc = Calculo(
        pos=pos,
        leitura=leitura,
        por_vendedor=vendedores is not None,
        saldo=caixa.valor if caixa else None,
        minimo=caixa.minimo if caixa else None,
    )

    def nome_vendedor(codigo: str | None) -> str | None:
        if codigo is None:
            return None
        return Vendedor(codigo, nomes_vendedores.get(codigo), None, None).primeiro_nome

    dias_estoque = cobertura_media(ctx, carga.data_snapshot) if distribuidora else None
    cartoes: list[Cartao | None] = [
        cartao_cascata(calc),
        cartao_lados(calc),
        cartao_prazos(calc),
        *lado_a_lado(cartao_safra(calc), cartao_inad12(calc)),
        cartao_idade(calc),
        cartao_ciclo(calc, dias_estoque),
    ]
    if distribuidora:
        modulo = lado_a_lado(
            cartao_cobrar(calc, nome_vendedor if vendedor_o is not None else None),
            cartao_limite(calc),
        )
        if modulo:
            cartoes += [cartao_modulo(), *modulo]
    return Conteudo(
        filtros=filtros,
        destaques=destaques(calc),
        cartoes=[c for c in cartoes if c is not None],
    )


def lado_a_lado(a: Cartao | None, b: Cartao | None) -> list[Cartao | None]:
    """Dois cartões da mesma fileira; se um falta, o outro ocupa a linha inteira."""
    if a is None or b is None:
        unico = a if a is not None else b
        return [unico.model_copy(update={"largura": 12})] if unico is not None else []
    return [a, b]


@dataclass(frozen=True)
class Calculo:
    pos: Posicao
    leitura: Leitura
    # filtro de vendedor escolhido: o a receber é só dele
    por_vendedor: bool
    # saldo em conta e caixa mínimo, do fluxo de caixa (None sem saldo cadastrado)
    saldo: Decimal | None = None
    minimo: Decimal | None = None

    @property
    def receber(self) -> Lado | None:
        r = self.leitura.receber
        return r if r is not None and (r.carteira.total or r.pagos or r.serie) else None

    @property
    def pagar(self) -> Lado | None:
        p = self.leitura.pagar
        return p if p is not None and (p.carteira.total or p.pagos) else None

    @property
    def fechados(self) -> list[date]:
        """Os meses fechados do minigráfico (o de hoje é o último ponto)."""
        return self.pos.meses[-(MESES_TENDENCIA - 1) :]

    @property
    def mediana_paga(self) -> Decimal | None:
        """Mediana paga por mês nos até 6 meses fechados (manual 13: a pagar lançado)."""
        if self.pagar is None:
            return None
        meses = meses_pagos(self.pagar.pagos, self.pos.hoje)
        if not meses:
            return None
        m = mediana([self.pagar.pagos[x]["valor"] for x in meses])
        return m if m > 0 else None

    @property
    def media_recebida(self) -> Decimal | None:
        return media_paga(self.receber.pagos, self.pos.hoje) if self.receber else None

    @property
    def lancado(self) -> Decimal | None:
        """A pagar lançado nos próximos 30 dias, em % da mediana paga por mês."""
        m = self.mediana_paga
        if self.pagar is None or m is None:
            return None
        return self.pagar.carteira.proximos(30) / m * CEM

    def serie_inadimplencia(self) -> list[tuple[date, Decimal]]:
        """Vencido ÷ carteira no fim de cada mês fechado."""
        r = self.receber
        if r is None:
            return []
        return [(p.dia.replace(day=1), p.vencido / p.aberto * CEM) for p in r.serie if p.aberto]

    def inadimplencia(self) -> tuple[Decimal, Decimal, int] | None:
        """(% vencido hoje, média dos meses fechados, quantos); None sem carteira ou com
        menos de 2 meses de série."""
        r = self.receber
        if r is None or not r.carteira.total:
            return None
        pontos = [v for _, v in self.serie_inadimplencia()]
        if len(pontos) < 2:
            return None
        atual = r.carteira.vencido / r.carteira.total * CEM
        return atual, sum(pontos, ZERO) / len(pontos), len(pontos)


# ---------- textos ----------


def _periodo(hoje: date, dias: int) -> str:
    """As datas de uma janela de vencimento, de hoje até hoje + `dias`: "16/11 a 16/12"."""
    return f"{hoje:%d/%m} a {hoje + timedelta(days=dias):%d/%m}"


def _pct_texto(v: Decimal, casas: int = 1) -> str:
    return numero(arredondado(v, casas), casas) + "%"


def _sinal_pp(d: Decimal) -> str:
    v = arredondado(d, 1)
    return "na média" if v == 0 else ("−" if v < 0 else "+") + numero(abs(v), 1) + " p.p."


def _sinal_dias(d: Decimal) -> str:
    v = arredondado(d, 0)
    if v == 0:
        return "na média"
    n = numero(abs(v))
    return ("−" if v < 0 else "+") + f"{n} {'dia' if abs(v) == 1 else 'dias'}"


def _tendencia(
    meses: Sequence[date],
    real: Sequence[Decimal],
    referencia: Sequence[Decimal | None] | None,
    unidade: Unidade,
    casas: int,
    nome_real: str,
    nome_referencia: str | None = None,
) -> Tendencia:
    return Tendencia(
        rotulos=[rotulo_eixo(m) for m in meses],
        real=[q(v, casas + 1) for v in real],
        referencia=(
            []
            if referencia is None
            else [None if r is None else q(r, casas + 1) for r in referencia]
        ),
        unidade=unidade,
        casas=casas,
        nomes=NomesTendencia(real=nome_real, referencia=nome_referencia),
    )


def _mes_hoje(c: Calculo) -> str:
    return f"{nome_mes(c.pos.aberto).capitalize()}, até {c.pos.hoje:%d/%m}"


# ---------- topo ----------


def destaques(c: Calculo) -> list[ItemVgx]:
    hoje = c.pos.hoje
    periodo = _periodo(hoje, 30)
    meses = [*c.fechados, c.pos.aberto]
    itens: list[ItemVgx] = []
    r = c.receber
    if r is not None:
        cart = r.carteira
        compensando = cart.valores["compensando"]
        itens.append(
            ItemVgx(
                padrao="vgx",
                rotulo="A receber em 30 dias",
                valor=brl(cart.proximos(30), compacto=False),
                curto=f"carteira {moeda(cart.total)}",
                explicacao=(
                    ("Títulos do vendedor" if c.por_vendedor else "Títulos")
                    + f" que vencem de {periodo}. Na carteira toda: "
                    f"{moeda(cart.a_vencer - compensando)} a vencer"
                    + (f", {moeda(compensando)} em compensação" if compensando else "")
                    + f" e {moeda(cart.vencido)} vencidos, {moeda(cart.total)} ao todo. O "
                    "gráfico mostra o que vencia em 30 dias no começo de cada mês."
                ),
                regra=(
                    "Sem regra de status: é um número de planejamento do caixa, não um julgamento."
                ),
                tendencia=_tendencia(
                    meses,
                    [*(r.inicios.get(m, ZERO) for m in c.fechados), cart.proximos(30)],
                    None,
                    "brl",
                    2,
                    "A receber em 30 dias",
                ),
                tela_destino="fluxo-caixa",
            )
        )
    p = c.pagar
    if p is not None:
        lancado = p.carteira.proximos(30)
        mediana_ = c.mediana_paga
        pct_ = c.lancado
        tend = _tendencia(
            meses,
            [*(p.inicios.get(m, ZERO) for m in c.fechados), lancado],
            None,
            "brl",
            2,
            "Lançado para 30 dias",
        )
        if pct_ is None or mediana_ is None:
            itens.append(
                ItemVgx(
                    padrao="vgx",
                    rotulo="A pagar em 30 dias",
                    valor=brl(lancado, compacto=False),
                    curto="sem pagamentos nos meses fechados",
                    explicacao=(
                        f"Só o que já está lançado no sistema para vencer de {periodo}. Sem "
                        "pagamentos nos meses fechados, não há mediana para comparar."
                    ),
                    tendencia=tend,
                    tela_destino="fluxo-caixa",
                )
            )
        else:
            falta = max(mediana_ - lancado, ZERO)
            itens.append(
                ItemVgx(
                    padrao="vgx",
                    rotulo="A pagar em 30 dias",
                    valor=brl(lancado, compacto=False),
                    curto=f"{_pct_texto(pct_, 0)} da mediana paga",
                    status=status_pagar_lancado(pct_),
                    explicacao=(
                        f"Só o que já está lançado no sistema para vencer de {periodo}: "
                        f"{_pct_texto(pct_, 0)} do que a empresa paga num mês típico (a "
                        "mediana dos últimos 6 meses)."
                        + (
                            f' Faltam lançar {moeda(falta)}, que entram no "Com a projeção" '
                            "do Caixa nos próximos dias."
                            if falta > 0
                            else ""
                        )
                    ),
                    regra=REGRA_PAGAR_LANCADO,
                    tendencia=tend,
                    tela_destino="fluxo-caixa",
                )
            )
    inad = c.inadimplencia()
    if inad is not None and r is not None:
        atual, media, n = inad
        serie = dict(c.serie_inadimplencia())
        fechados = [m for m in c.fechados if m in serie]
        d = arredondado(atual, 1) - arredondado(media, 1)
        itens.append(
            ItemVgx(
                padrao="vgx",
                rotulo="Inadimplência",
                valor=pct(atual),
                curto=f"média de {n} meses {_pct_texto(media)}",
                delta=_sinal_pp(d),
                delta_ruim=d > 0,
                status=status_inadimplencia(atual, media),
                explicacao=(
                    f"Vencido sobre a carteira a receber: {moeda(r.carteira.vencido)} de "
                    f"{moeda(r.carteira.total)}. De cada R$ 100 a receber, R$ "
                    f"{numero(atual, 2)} já venceram. A média dos últimos {n} meses é "
                    f"{_pct_texto(media)}."
                ),
                regra=REGRA_INADIMPLENCIA,
                tendencia=_tendencia(
                    [*fechados, c.pos.aberto],
                    [*(serie[m] for m in fechados), atual],
                    [media] * (len(fechados) + 1),
                    "pct",
                    1,
                    f"Vencido sobre a carteira ({rotulo_eixo(c.pos.aberto)[:3]}: hoje)",
                    f"Média de {n} meses",
                ),
            )
        )
    return itens


# ---------- Caixa nos próximos dias ----------


def cartao_cascata(c: Calculo) -> CartaoRpCascata | None:
    """A cascata da Visão geral com os dados desta tela: o a pagar completa até a mediana
    paga, e o a receber, até a média recebida. Com filtro de vendedor, não sai (o a pagar é
    da empresa, o a receber só do vendedor)."""
    r, p = c.receber, c.pagar
    if c.por_vendedor or r is None or p is None:
        return None
    if not r.carteira.total and not p.carteira.total:
        return None
    proximos = cartao_proximos_dias(
        c.pos.hoje,
        {d: r.carteira.proximos(d) for d in JANELAS},
        {d: p.carteira.proximos(d) for d in JANELAS},
        c.mediana_paga,
        c.media_recebida,
        c.saldo,
        c.minimo,
        pela="mediana paga",
    )
    return CartaoRpCascata(
        tipo="rp-cascata", largura=12, **cascata(proximos, "caixa", "fluxo-caixa")
    )


# ---------- Contas a receber e a pagar ----------

# faixa → (rótulo, tom, vencido)
FAIXAS_LADO: tuple[tuple[str, str, TomIdade, bool], ...] = (
    ("mais_90", "Mais de 90", "c3", True),
    ("ate_90", "61 a 90", "c2", True),
    ("ate_60", "31 a 60", "c1", True),
    ("ate_30", "1 a 30", "warn", True),
    ("compensando", "Em compensação", "ok", False),
    ("a_vencer", "A vencer", "av", False),
)


def _faixas_lado(cart: Carteira, compensacao: bool, base: str) -> list[FaixaIdadeRp]:
    """Na ordem da barra, do mais velho ao a vencer. Sem `compensacao` (o a pagar), o que
    está em compensação fica dentro do a vencer. Faixa zerada fica (o quadro apaga)."""
    total = cart.total
    faixas: list[FaixaIdadeRp] = []
    for id_, rotulo_, tom, vencido in FAIXAS_LADO:
        if id_ == "compensando" and not compensacao:
            continue
        valor = cart.valores[id_]
        if id_ == "a_vencer" and not compensacao:
            valor += cart.valores["compensando"]
        p = valor / total * CEM if total else ZERO
        if 0 < p < Decimal("0.05"):
            texto, curto = f"menos de 0,1% {base}", "<0,1%"
        else:
            texto, curto = f"{_pct_texto(p)} {base}", _pct_texto(p)
        faixas.append(
            FaixaIdadeRp(
                id=id_,
                rotulo=rotulo_,
                valor=q(valor, 0),
                pct=q(p, 2),
                tom=tom,
                pct_texto=texto,
                pct_curto=curto,
                quadro=id_ != "a_vencer",
                vencido=vencido,
            )
        )
    return faixas


def _maiores_saldos(pessoas: list[Pessoa], total: Decimal, tipo: str, titulo: str) -> MaioresSaldos:
    escolhidas = sorted(
        (p for p in pessoas if p.ordem_aberto is not None and p.ordem_aberto <= MAIORES),
        key=lambda p: p.ordem_aberto or 0,
    )
    return MaioresSaldos(
        titulo=titulo,
        colunas=[tipo, "Vencido", "A vencer", "Total", "%"],
        legenda=LegendaMaiores(unidade="em R$", vencido="tem vencido"),
        linhas=[
            LinhaMaior(
                nome=p.exibicao(tipo),
                vencido=q(p.vencido, 0) if p.vencido > 0 else None,
                a_vencer=q(p.aberto - p.vencido, 0),
                total=q(p.aberto, 0),
                pct=q(p.aberto / total * CEM, 1) if total else ZERO,
            )
            for p in escolhidas
        ],
        vazio="—",
    )


def _leitura_lado(cart: Carteira, quem: str) -> list[Trecho]:
    vencido = cart.vencido
    if not vencido:
        return [Trecho(texto=f"Nada vencido: todo o em aberto {quem} ainda vai vencer.")]
    mais_90 = cart.valores["mais_90"]
    p90 = mais_90 / vencido * CEM
    return [
        Trecho(texto=f"Dos {moeda(vencido)} vencidos, "),
        Trecho(texto=f"{_pct_texto(p90, 0)} têm mais de 90 dias", destaque=True),
        Trecho(
            texto=(
                ", a parte mais difícil de receber."
                if quem == "a receber"
                else ", contas que já passaram muito do prazo."
            )
        ),
    ]


def cartao_lados(c: Calculo) -> CartaoRpLados | None:
    lados: list[LadoContas] = []
    r = c.receber
    if r is not None and r.carteira.total:
        cart = r.carteira
        clientes = int(cart.valores["pessoas_atraso"])
        lados.append(
            LadoContas(
                id="receber",
                titulo="Contas a receber do vendedor" if c.por_vendedor else "Contas a receber",
                total=f"em aberto {moeda(cart.total)}",
                faixas=_faixas_lado(cart, True, "da carteira"),
                vencido=VencidoLado(
                    rotulo="Vencido total",
                    valor=brl(cart.vencido, compacto=False),
                    texto=(
                        f"{_pct_texto(cart.vencido / cart.total * CEM)} da carteira · "
                        f"{plural(clientes, 'cliente', 'clientes')}"
                    ),
                ),
                leitura=_leitura_lado(cart, "a receber"),
                maiores=_maiores_saldos(
                    c.leitura.clientes, cart.total, "Cliente", "Maiores saldos a receber"
                ),
            )
        )
    p = c.pagar
    if p is not None and p.carteira.total:
        cart = p.carteira
        pct_ = c.lancado
        status = status_pagar_lancado(pct_) if pct_ is not None else None
        fornecedores = int(cart.valores["pessoas_atraso"])
        lados.append(
            LadoContas(
                id="pagar",
                titulo="Contas a pagar",
                total=f"em aberto {moeda(cart.total)}",
                alerta=(
                    AlertaLado(
                        status=status,
                        texto=f"só {_pct_texto(pct_, 0)} lançado",
                        dica=(
                            "O lançado para os próximos 30 dias é "
                            f"{_pct_texto(pct_, 0)} da mediana paga por mês "
                            f"({moeda(c.mediana_paga or ZERO)}): faltam contas no sistema."
                        ),
                    )
                    if status is not None and status != "saudavel" and pct_ is not None
                    else None
                ),
                faixas=_faixas_lado(cart, False, "do total"),
                vencido=VencidoLado(
                    rotulo="Vencido total",
                    valor=brl(cart.vencido, compacto=False),
                    texto=(
                        f"{_pct_texto(cart.vencido / cart.total * CEM)} do total · "
                        f"{plural(fornecedores, 'fornecedor', 'fornecedores')}"
                    ),
                ),
                leitura=_leitura_lado(cart, "a pagar"),
                maiores=_maiores_saldos(
                    c.leitura.fornecedores, cart.total, "Fornecedor", "Maiores saldos a pagar"
                ),
            )
        )
    if not lados:
        return None
    return CartaoRpLados(
        id="contas",
        tipo="rp-lados",
        largura=12,
        titulo="Contas a receber e a pagar",
        explicacao_simples=(
            "Tudo o que a empresa tem para receber e para pagar, separado pela idade. As cores "
            "mais escuras são o que venceu há mais tempo; o cinza claro é o que ainda vai "
            "vencer. Embaixo, os maiores clientes e fornecedores em aberto."
        ),
        explicacao=(
            "A barra divide o em aberto pela idade: mais de 90 dias, 61 a 90, 31 a 60 e 1 a "
            "30 dias vencidos, em compensação (pago pelo cliente e ainda não liberado pelo "
            "banco: o título vence de fato 2 dias úteis depois do vencimento) e a vencer. O "
            "vencido total soma as faixas vencidas. Nos maiores saldos, a linha em vermelho "
            "claro tem título vencido."
        ),
        regra=(
            'Sem status no cartão. No a pagar, o aviso "só N% lançado" sai quando o lançado '
            "para 30 dias fica abaixo de 90% da mediana paga."
        ),
        lados=lados,
    )


# ---------- Prazos médios ----------


def _item_prazo(
    rotulo_: str,
    atual: Decimal | None,
    historico: Sequence[tuple[date, Decimal | None]],
    hoje_mes: date,
    maior_pior: bool,
    explicacao: str,
) -> ItemVgx | None:
    if atual is None:
        return None
    valores = [v for _, v in historico if v is not None]
    media = sum(valores, ZERO) / len(valores) if valores else None
    fechados = [(m, v) for m, v in historico[-(MESES_TENDENCIA - 1) :] if v is not None]
    tend = _tendencia(
        [*(m for m, _ in fechados), hoje_mes],
        [*(v for _, v in fechados), atual],
        None if media is None else [media] * (len(fechados) + 1),
        "dias",
        0,
        rotulo_,
        None if media is None else f"Média de {len(valores)} meses",
    )
    if media is None:
        return ItemVgx(
            padrao="vgx",
            rotulo=rotulo_,
            valor=Valor(valor=q(atual, 1), unidade="dias", casas=0),
            curto="sem histórico",
            explicacao=explicacao,
            tendencia=tend,
        )
    d = arredondado(atual, 0) - arredondado(media, 0)
    return ItemVgx(
        padrao="vgx",
        rotulo=rotulo_,
        valor=Valor(valor=q(atual, 1), unidade="dias", casas=0),
        curto=f"média de {len(valores)} meses {numero(media)}",
        delta=_sinal_dias(d),
        delta_ruim=(d > 0) if maior_pior else (d < 0),
        status=status_prazo(atual, media, maior_pior),
        explicacao=explicacao,
        regra=REGRA_PRAZO
        + (" Aqui, mais dias é pior." if maior_pior else " Aqui, menos dias é pior."),
        tendencia=tend,
    )


def prazo_atual(lado: Lado, c: Calculo) -> Decimal | None:
    """Prazo de liquidação do mês aberto; sem título liquidado nele, o do último mês fechado.
    Zero é prazo (venda ou pagamento à vista), não falta de dado: só None recorre ao mês
    anterior (auditoria de 16/12/2026, OV-02)."""
    atual = lado.prazo(c.pos.aberto)
    if atual is not None or not c.pos.meses:
        return atual
    return lado.prazo(c.pos.meses[-1])


def _prazos_do_lado(c: Calculo, lado: Lado, receber: bool) -> list[ItemVgx]:
    cart = lado.carteira
    vencido_hoje = cart.valores["dias_vencido"] / cart.vencido if cart.vencido else None
    serie = [(p.dia.replace(day=1), p.prazo_vencido) for p in lado.serie]
    pagos = [(m, lado.prazo(m)) for m in c.pos.meses]
    atual_pago = prazo_atual(lado, c)
    nome = "recebimento" if receber else "pagamento"
    itens = [
        _item_prazo(
            "Prazo médio vencido" if receber else "Prazo médio vencido a pagar",
            vencido_hoje,
            serie,
            c.pos.aberto,
            True,
            "Há quantos dias, em média, estão vencidos os títulos "
            + ("a receber" if receber else "a pagar")
            + " em aberto hoje, pesando pelo valor de cada um.",
        ),
        _item_prazo(
            f"Prazo médio de {nome}",
            atual_pago,
            pagos,
            c.pos.aberto,
            receber,
            f"Da emissão ao {nome}, em dias, dos títulos "
            + ("recebidos" if receber else "pagos")
            + " no mês, pesando pelo valor. "
            + (
                "Mais dias é dinheiro que demora a entrar."
                if receber
                else "Menos dias é dinheiro que sai mais cedo."
            ),
        ),
    ]
    return [i for i in itens if i is not None]


def cartao_prazos(c: Calculo) -> CartaoRpPrazos | None:
    grupos: list[GrupoPrazos] = []
    if c.receber is not None and (itens := _prazos_do_lado(c, c.receber, True)):
        grupos.append(GrupoPrazos(rotulo="A receber", itens=itens))
    if c.pagar is not None and (itens := _prazos_do_lado(c, c.pagar, False)):
        grupos.append(GrupoPrazos(rotulo="A pagar", itens=itens))
    if not grupos:
        return None
    return CartaoRpPrazos(
        tipo="rp-prazos", id="prazos", largura=12, rotulo="Prazos médios", grupos=grupos
    )


# ---------- Inadimplência por mês de vencimento ----------


def cartao_safra(c: Calculo) -> CartaoRpSafra | None:
    r = c.receber
    if r is None:
        return None
    hoje = c.pos.hoje
    # (mês, dias) → % ainda em aberto, só quando a idade já passou para o mês inteiro
    valores: dict[tuple[date, int], Decimal] = {}
    for s in r.safras:
        if s.total <= 0:
            continue
        for dias in DIAS_SAFRA:
            if ultimo_dia_do_mes(s.mes) + timedelta(days=dias) <= hoje:
                valores[(s.mes, dias)] = s.em_aberto[dias] / s.total * CEM
    medias = {
        dias: sum(vs, ZERO) / len(vs)
        for dias in DIAS_SAFRA
        if (vs := [v for (_, d), v in valores.items() if d == dias])
    }
    mostrados = [
        s for s in r.safras if s.total > 0 and s.mes >= mes_menos(c.pos.aberto, MESES_SAFRA)
    ]
    if not mostrados:
        return None
    linhas = []
    for s in mostrados:
        celulas = []
        for dias in DIAS_SAFRA:
            v = valores.get((s.mes, dias))
            celulas.append(
                CelulaSafra(
                    valor=None if v is None else arredondado(v, 1),
                    status=(
                        None if v is None or dias not in medias else status_safra(v, medias[dias])
                    ),
                )
            )
        linhas.append(LinhaSafra(mes=rotulo_eixo(s.mes), celulas=celulas))
    # a leitura: o mês mais recente que já fez 30 dias
    leitura: list[Trecho] = []
    com_30 = [s for s in mostrados if (s.mes, 30) in valores]
    if com_30 and 30 in medias:
        s = com_30[-1]
        v = valores[(s.mes, 30)]
        leitura = [
            Trecho(texto=f"Do que venceu em {nome_mes(s.mes)}, "),
            Trecho(texto=f"{_pct_texto(v)} ainda estava em aberto 30 dias depois", destaque=True),
            Trecho(
                texto=(
                    f", contra a média de {_pct_texto(medias[30])} na mesma idade."
                    if arredondado(v, 1) != arredondado(medias[30], 1)
                    else ", igual à média na mesma idade."
                )
            ),
        ]
    return CartaoRpSafra(
        id="safra",
        tipo="rp-safra",
        largura=7,
        titulo="Inadimplência por mês de vencimento",
        explicacao_simples=(
            "Cada linha é um mês de vencimento. As colunas mostram quanto daquele mês ainda "
            "não tinha sido pago 15, 30, 60 e 90 dias depois de vencer. Quanto menor, melhor; "
            "a cor compara com o que costuma acontecer na mesma idade."
        ),
        explicacao=(
            "Para cada um dos últimos 6 meses de vencimento, a parte do valor que venceu no "
            "mês e ainda estava em aberto 15, 30, 60 e 90 dias depois do vencimento. O traço "
            "é o mês que ainda não chegou nessa idade. A última linha é a média dos últimos "
            "12 meses na mesma idade."
        ),
        regra=REGRA_SAFRA,
        colunas=["Mês de vencimento", "15 dias depois", "30 dias", "60 dias", "90 dias"],
        linhas=linhas,
        media=MediaSafra(
            rotulo="Média de 12 meses",
            valores=[arredondado(medias.get(d, ZERO), 1) for d in DIAS_SAFRA],
        ),
        vazio="—",
        vazio_dica="Ainda não chegou nessa idade",
        legenda=[
            ItemLegendaStatus(status="saudavel", rotulo="Até a média"),
            ItemLegendaStatus(status="atencao", rotulo="Até 15% acima"),
            ItemLegendaStatus(status="critico", rotulo="Mais de 15% acima"),
        ],
        leitura=leitura,
    )


# ---------- Inadimplência em 12 meses ----------


def _marcos(valores: Sequence[Decimal], rotulo_: Callable[[Decimal], str]) -> list[MarcoSerie]:
    """O começo da série e o menor mês (sem repetir o começo nem o último ponto)."""
    if not valores:
        return []
    marcos = [MarcoSerie(i=0, rotulo=rotulo_(valores[0]), embaixo=True)]
    menor = min(range(len(valores) - 1), key=lambda i: valores[i], default=0)
    if menor not in (0, len(valores) - 1):
        marcos.append(MarcoSerie(i=menor, rotulo=rotulo_(valores[menor]), embaixo=True))
    return marcos


def cartao_inad12(c: Calculo) -> CartaoRpInad12 | None:
    inad = c.inadimplencia()
    if inad is None:
        return None
    atual, media, n = inad
    serie = c.serie_inadimplencia()
    meses = [m for m, _ in serie]
    valores = [v for _, v in serie] + [atual]
    hoje = c.pos.hoje
    rotulos = [rotulo_eixo(m) for m in [*meses, c.pos.aberto]]
    d = arredondado(atual, 1) - arredondado(media, 1)
    return CartaoRpInad12(
        id="inad12",
        tipo="rp-inad12",
        largura=5,
        titulo=f"Inadimplência em {n} meses",
        status=status_inadimplencia(atual, media),
        explicacao_simples=(
            "Quanto da carteira a receber estava vencido no fim de cada mês. A linha "
            "tracejada é a média; o último ponto é hoje."
        ),
        explicacao=(
            "Vencido sobre a carteira a receber no último dia de cada mês fechado e, no mês "
            f"corrente, em {hoje:%d/%m}. A média é a dos {n} meses fechados."
        ),
        regra=REGRA_INADIMPLENCIA,
        serie=SerieMensal(
            rotulos=rotulos,
            titulos=[
                *(f"{x} · fim do mês" for x in rotulos[:-1]),
                f"{rotulos[-1]} · até {hoje:%d/%m}",
            ],
            valores=[q(v, 2) for v in valores],
            unidade="pct",
            casas=1,
            nome="Vencido sobre a carteira",
            media=MediaSerie(
                valor=q(media, 3),
                nome="Média",
                rotulo=_pct_texto(media),
                nome_dica=f"Média de {n} meses",
            ),
            marcos=_marcos(valores, _pct_texto),
            piso=ZERO,
        ),
        legenda=LegendaMensal(fechado="Fim do mês", atual=_mes_hoje(c), media="Média"),
        leitura=[
            Trecho(texto="Hoje, "),
            Trecho(texto=f"{_pct_texto(atual)} da carteira está vencida", destaque=True),
            Trecho(
                texto=(
                    f", {numero(abs(d), 1)} p.p. {'acima' if d > 0 else 'abaixo'} da média de "
                    f"{n} meses ({_pct_texto(media)})."
                    if d != 0
                    else f", na média de {n} meses."
                )
            ),
        ],
    )


# ---------- Idade dos vencidos mês a mês ----------

# (id, nome, tom, faixas da série somadas: 1 a 15 e 16 a 30 viram 1 a 30)
SERIES_IDADE: tuple[tuple[str, str, TomVencido, tuple[int, ...]], ...] = (
    ("ate_30", "1 a 30 dias", "warn", (0, 1)),
    ("ate_60", "31 a 60 dias", "c1", (2,)),
    ("ate_90", "61 a 90 dias", "c2", (3,)),
    ("mais_90", "Mais de 90 dias", "c3", (4,)),
)


def cartao_idade(c: Calculo) -> CartaoRpIdade | None:
    r = c.receber
    if r is None:
        return None
    pontos = [p for p in r.serie if p.vencido > 0]
    if len(pontos) < 2:
        return None
    series = []
    for id_, nome, tom, idx in SERIES_IDADE:
        vals = [sum((p.faixas[i] for i in idx), ZERO) for p in pontos]
        series.append(
            SerieIdade(
                id=id_,
                nome=nome,
                tom=tom,
                valores=[q(v, 0) for v in vals],
                participacoes=[
                    arredondado(v / p.vencido * CEM, 1) for v, p in zip(vals, pontos, strict=True)
                ],
            )
        )
    primeiro, ultimo = series[-1].participacoes[0], series[-1].participacoes[-1]
    return CartaoRpIdade(
        id="idade",
        tipo="rp-idade",
        largura=12,
        titulo="Idade dos vencidos mês a mês",
        explicacao_simples=(
            "Cada coluna é o total vencido no fim de um mês, dividido pela idade. Quando a "
            "parte de cima (mais de 90 dias) cresce, a dívida está envelhecendo e fica mais "
            "difícil de receber."
        ),
        explicacao=(
            "O vencido a receber no último dia de cada mês fechado, por faixa de atraso. A "
            "dica mostra quanto cada faixa é do vencido do mês."
        ),
        regra="Sem status: é a composição do vencido.",
        rotulos=[rotulo_eixo(p.dia) for p in pontos],
        series=series,
        totais=[q(p.vencido, 0) for p in pontos],
        rotulo_total="Total vencido",
        leitura=[
            Trecho(texto="A parte com mais de 90 dias "),
            Trecho(
                texto=(
                    f"foi de {_pct_texto(primeiro)} para {_pct_texto(ultimo)} do vencido"
                    if primeiro != ultimo
                    else f"ficou em {_pct_texto(ultimo)} do vencido"
                ),
                destaque=True,
            ),
            Trecho(texto=f" de {rotulo_eixo(pontos[0].dia)} a {rotulo_eixo(pontos[-1].dia)}."),
        ],
    )


# ---------- Ciclo de caixa ----------


def _dias_txt(v: Decimal) -> str:
    return f"{numero(arredondado(v, 0))} d"


def cartao_ciclo(c: Calculo, dias_estoque: Decimal | None) -> CartaoRpCiclo | None:
    """Dinheiro preso = (trânsito +) estoque + recebimento − pagamento, em dias. Sem fonte
    de trânsito; o estoque só com o módulo Distribuidora (a cobertura média do Estoque),
    e vale o de hoje para todos os meses (o DW não guarda o estoque de antes)."""
    r, p = c.receber, c.pagar
    if r is None or p is None:
        return None
    pagos_r = [(m, r.prazo(m)) for m in c.pos.meses]
    pagos_p = [(m, p.prazo(m)) for m in c.pos.meses]
    receb = prazo_atual(r, c)
    pag = prazo_atual(p, c)
    if receb is None or pag is None:
        return None
    est = arredondado(dias_estoque, 0) if dias_estoque is not None else ZERO
    receb, pag = arredondado(receb, 0), arredondado(pag, 0)
    fim_receb = est + receb
    preso = fim_receb - pag

    etapas_venda = []
    if est:
        etapas_venda.append(
            EtapaCiclo(
                tom="estoque",
                de=ZERO,
                ate=est,
                rotulo=f"Estoque {_dias_txt(est)}",
                curto=_dias_txt(est),
            )
        )
    etapas_venda.append(
        EtapaCiclo(
            tom="recebimento",
            de=est,
            ate=fim_receb,
            rotulo=f"Recebimento {_dias_txt(receb)}",
            curto=_dias_txt(receb),
        )
    )
    linhas = [
        LinhaCiclo(
            rotulo="Estoque → recebimento" if est else "Venda → recebimento", etapas=etapas_venda
        ),
        LinhaCiclo(
            rotulo="Compra → paga",
            etapas=[
                EtapaCiclo(
                    tom="pagamento",
                    de=ZERO,
                    ate=pag,
                    rotulo=f"Pagamento {_dias_txt(pag)}",
                    curto=_dias_txt(pag),
                )
            ],
        ),
    ]
    if preso > 0:
        linhas.append(
            LinhaCiclo(
                rotulo="Dinheiro preso",
                etapas=[
                    EtapaCiclo(
                        tom="preso",
                        de=pag,
                        ate=fim_receb,
                        rotulo=f"Preso {_dias_txt(preso)}",
                        curto=_dias_txt(preso),
                    )
                ],
            )
        )
    conta = (
        f"({numero(est)} + {numero(receb)} − {numero(pag)})"
        if est
        else f"({numero(receb)} − {numero(pag)})"
    )
    leitura_hoje = [
        Trecho(
            texto=(
                "Hoje o dinheiro fica preso "
                if preso > 0
                else "Hoje a empresa paga os fornecedores depois de receber: "
            )
        ),
        Trecho(
            texto=f"{plural(int(abs(preso)), 'dia', 'dias')}"
            + (" " if preso > 0 else " de folga "),
            destaque=True,
        ),
        Trecho(texto=f"{conta}."),
    ]

    mensal_vals: list[Decimal] = []
    meses: list[date] = []
    for (m, vr), (_, vp) in zip(pagos_r, pagos_p, strict=True):
        if vr is not None and vp is not None:
            meses.append(m)
            mensal_vals.append(est + vr - vp)
    meses.append(c.pos.aberto)
    mensal_vals.append(preso)
    media_m = sum(mensal_vals[:-1], ZERO) / len(mensal_vals[:-1]) if len(mensal_vals) > 1 else None
    rotulos = [rotulo_eixo(m) for m in meses]
    return CartaoRpCiclo(
        id="ciclo",
        tipo="rp-ciclo",
        largura=12,
        titulo="Ciclo de caixa",
        explicacao_simples=(
            "Quantos dias o dinheiro fica parado entre pagar o fornecedor e receber do "
            "cliente. "
            + ("Ele passa pelo estoque e pelo prazo dado ao cliente; " if est else "")
            + "o prazo do fornecedor desconta. Quanto menos dias, menos a empresa precisa de "
            "caixa para girar."
        ),
        explicacao=(
            "Dinheiro preso = "
            + ("estoque + " if est else "")
            + "prazo médio de recebimento − prazo médio de pagamento, em dias. "
            + (
                "O estoque é a cobertura média do painel Estoque (a de hoje, também nos meses "
                "anteriores). "
                if est
                else "Sem o estoque (só com unidade da Distribuidora), o ciclo conta só os prazos. "
            )
            + "Os prazos são os do mês corrente (ou do último mês fechado, sem título pago no "
            "mês). Sem fonte de mercadoria em trânsito."
        ),
        regra="Sem status: é uma leitura do ciclo.",
        legenda=LegendaMensal(fechado="Mês fechado", atual=_mes_hoje(c)),
        hoje=HojeCiclo(
            titulo="Hoje, em dias",
            apoio=("estoque + receber − pagar" if est else "receber − pagar"),
            linhas=linhas,
            leitura=leitura_hoje,
        ),
        mensal=MensalCiclo(
            titulo="Dinheiro preso, mês a mês",
            apoio="dias",
            serie=SerieMensal(
                rotulos=rotulos,
                titulos=[*rotulos[:-1], f"{rotulos[-1]} · até {c.pos.hoje:%d/%m}"],
                valores=[arredondado(v, 0) for v in mensal_vals],
                unidade="dias",
                casas=0,
                nome="Dinheiro preso",
                media=(
                    MediaSerie(
                        valor=q(media_m, 1),
                        nome="Média",
                        rotulo=_dias_txt(media_m),
                        nome_dica=f"Média de {len(mensal_vals) - 1} meses",
                    )
                    if media_m is not None
                    else None
                ),
                marcos=_marcos(
                    mensal_vals, lambda v: plural(int(arredondado(v, 0)), "dia", "dias")
                ),
            ),
            leitura=(
                [
                    Trecho(
                        texto=(
                            f"Eram {plural(int(arredondado(mensal_vals[0], 0)), 'dia', 'dias')} "
                            f"em {nome_mes(meses[0])}; "
                        )
                    ),
                    Trecho(texto=f"hoje são {plural(int(preso), 'dia', 'dias')}", destaque=True),
                    Trecho(texto="."),
                ]
                if len(mensal_vals) > 1
                else []
            ),
        ),
    )


# ---------- Módulo Distribuidora ----------


def cartao_modulo() -> CartaoRpModulo:
    return CartaoRpModulo(
        tipo="rp-modulo",
        id="modulo-distribuidora",
        largura=12,
        rotulo="Módulo Distribuidora",
        texto="Cobrança e crédito dos clientes: quem cobrar hoje e quem passou do limite.",
    )


def _chance(p: Pessoa) -> tuple[str, Status | None]:
    """Chance de receber pelo histórico do cliente: a parte do valor dos títulos com
    vencimento de 12 meses a 30 dias atrás paga até 30 dias depois do vencimento."""
    if not p.historico:
        return "sem histórico", None
    pago = (p.historico_pago or ZERO) / p.historico * CEM
    if pago >= CHANCE_ALTA:
        return "Alta", "saudavel"
    if pago >= CHANCE_MEDIA:
        return "Média", "atencao"
    return "Baixa", "critico"


def cartao_cobrar(
    c: Calculo, nome_vendedor: Callable[[str | None], str | None] | None
) -> CartaoRpCobrar | None:
    """`nome_vendedor`: código → primeiro nome; None quando os títulos não têm vendedor."""
    if c.receber is None:
        return None
    hoje = c.pos.hoje
    pessoas = sorted(
        (p for p in c.leitura.clientes if p.ordem_cobrar is not None),
        key=lambda p: p.ordem_cobrar or 0,
    )
    if not pessoas:
        return None
    linhas = []
    for p in pessoas:
        parou = p.ultima is None or p.ultima < hoje - timedelta(days=DIAS_SEM_COMPRA)
        chance_, status = _chance(p)
        vendedor = (nome_vendedor(p.vendedor) if nome_vendedor is not None else None) or "—"
        linhas.append(
            LinhaCobrar(
                nome=p.exibicao("Cliente"),
                motivo="parou de comprar" if parou else None,
                vencido=q(p.vencido, 0),
                atraso=p.atraso or 0,
                chance=chance_,
                chance_status=status,
                vendedor=vendedor,
            )
        )
    primeiras = min(PRIMEIRAS, len(linhas))
    soma = sum((p.vencido for p in pessoas[:primeiras]), ZERO)
    vencido = c.receber.carteira.vencido
    colunas = ["Cliente", "Vencido", "Atraso", "Chance"]
    if nome_vendedor is not None:
        colunas.append("Vendedor")
    return CartaoRpCobrar(
        id="cobrar",
        tipo="rp-cobrar",
        largura=6,
        titulo="Quem cobrar hoje",
        explicacao_simples=(
            "Os clientes com mais dinheiro vencido, do maior para o menor. A chance de receber "
            "vem de como cada cliente pagou no último ano."
        ),
        explicacao=(
            f"Os {len(linhas)} clientes com mais vencido. Chance de receber: a parte do valor "
            "dos títulos do cliente com vencimento entre 12 meses e 30 dias atrás que foi "
            "paga até 30 dias depois do vencimento (Alta a partir de 90%, Média a partir de "
            '70%, Baixa abaixo). "Parou de comprar": nenhum título emitido nos últimos '
            f"{DIAS_SEM_COMPRA} dias."
        ),
        regra="Regra provisória da chance de receber: a fechar com o Abraão.",
        primeiras=primeiras,
        colunas=colunas,
        legenda=LegendaChance(
            rotulo="Chance de receber:",
            itens=[
                ItemLegendaStatus(status="saudavel", rotulo="Alta"),
                ItemLegendaStatus(status="atencao", rotulo="Média"),
                ItemLegendaStatus(status="critico", rotulo="Baixa"),
            ],
        ),
        linhas=linhas,
        botoes=BotoesCobrar(todos=f"Ver todos os {len(linhas)}", menos="Ver só os maiores"),
        leitura=[
            Trecho(texto=f"Os {primeiras} maiores somam "),
            Trecho(texto=moeda(soma), destaque=True),
            Trecho(
                texto=(
                    f", {_pct_texto(soma / vencido * CEM, 0)} do vencido a receber."
                    if vencido
                    else "."
                )
            ),
        ],
    )


def cartao_limite(c: Calculo) -> CartaoRpLimite | None:
    if c.receber is None or not c.leitura.tem_limite:
        return None
    pessoas = sorted(
        (p for p in c.leitura.clientes if p.ordem_limite is not None),
        key=lambda p: p.ordem_limite or 0,
    )
    linhas = [
        LinhaLimite(
            nome=p.exibicao("Cliente"),
            motivo="tem título vencido" if p.vencido_total else None,
            limite=q(p.limite or ZERO, 0),
            aberto=q(p.aberto_total, 0),
            excesso=q(p.aberto_total - (p.limite or ZERO), 0),
        )
        for p in pessoas
    ]
    excesso = sum((x.excesso for x in linhas), ZERO)
    return CartaoRpLimite(
        id="limite",
        tipo="rp-limite",
        largura=6,
        titulo="Clientes acima do limite",
        explicacao_simples=(
            "Clientes que devem mais do que o limite de crédito combinado. Antes de vender "
            "de novo a prazo, vale conversar com eles."
        ),
        explicacao=(
            "Em aberto de cada cliente (todos os títulos, de todos os vendedores) contra o "
            "limite de crédito do cadastro. O excesso é o que passa do limite."
        ),
        regra="Sem status: a lista já é de quem passou do limite.",
        colunas=["Cliente", "Limite", "Em aberto", "Excesso"],
        linhas=linhas,
        primeiras=min(PRIMEIRAS, len(linhas)),
        botoes=BotoesCobrar(todos=f"Ver todos os {len(linhas)}", menos="Ver só os maiores"),
        nota="Cliente sem limite cadastrado fica fora da lista.",
        leitura=(
            [
                Trecho(texto=f"{plural(len(linhas), 'cliente', 'clientes')} acima do limite, "),
                Trecho(texto=f"{moeda(excesso)} além do combinado", destaque=True),
                Trecho(texto="."),
            ]
            if linhas
            else [Trecho(texto="Nenhum cliente acima do limite de crédito.")]
        ),
    )


@dataclass(frozen=True)
class IndicadoresMensais:
    """Prazos e inadimplência de cada mês da série (mês → valor)."""

    recebimento: dict[date, Decimal]
    pagamento: dict[date, Decimal]
    inadimplencia: dict[date, Decimal]


def indicadores_mensais(
    conn: Conexao, ctx: ContextoConsolidado, ate: date
) -> IndicadoresMensais | None:
    """Os 12 meses até o mês de `ate` (inclusive), sem filtro; None sem títulos."""
    f = fontes(conn, ctx)
    if not f.receber and not f.pagar:
        return None
    pos = posicao(conn, ctx, ultimo_dia_do_mes(ate) + timedelta(days=1))
    # só o que a tabela usa: prazos (pagos) dos dois lados e inadimplência (série) do receber
    consultas: dict[str, Consulta] = {}
    if f.receber:
        consultas["receber"] = consulta_lado(
            ctx, f.receber, "cliente", pos, None, partes=("serie", "pagos")
        )
    if f.pagar:
        consultas["pagar"] = consulta_lado(ctx, f.pagar, "fornecedor", pos, None, partes=("pagos",))
    linhas = em_uma_ida(conn, consultas)
    receber = lado_das_linhas(linhas["receber"]) if f.receber else None
    pagar = lado_das_linhas(linhas["pagar"]) if f.pagar else None

    def prazos(lado: Lado | None) -> dict[date, Decimal]:
        if lado is None:
            return {}
        return {m: v for m in pos.meses if (v := lado.prazo(m)) is not None}

    return IndicadoresMensais(
        recebimento=prazos(receber),
        pagamento=prazos(pagar),
        inadimplencia=(
            {p.dia.replace(day=1): p.vencido / p.aberto * CEM for p in receber.serie if p.aberto}
            if receber
            else {}
        ),
    )
