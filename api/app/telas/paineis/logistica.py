"""Painel Logística (LOG-01, só Distribuidora; mockup M3.2.0 05-logistica), no padrão visual
M3.8: 4 cartões pequenos no topo (`destaques`, `ItemVgx`), 4 números de apoio neutros e os
cartões grandes com o cabeçalho `vgx` e a `explicacao`. A montagem é a função pura
`montar_conteudo`, sobre os dados de `ler_dados`.

Sem `mes`: entregas, prazo e ocupação nos últimos 30 dias até a carga (ou até a última
entrega, se não houver nenhuma neles); custos no último mês fechado da contabilidade (o
`aviso` diz os dois). Ainda sem os cartões de devolução (a fonte não diz o motivo nem liga a
devolução à entrega): saem com dado.

REGRAS PROVISÓRIAS (regras L-01 a L-05 da ficha 6.4 do manual M3.1; confirmar com a LANN,
ver TODO.md):

- **Fontes:** entregas (f_entregas*: um pedido entregue por linha, com a carga em que saiu,
  as datas do pedido, da saída e da chegada, o caminhão e a capacidade dele, o motorista, a
  rota, o cliente, o valor e o peso do pedido e da carga), rotas (d_rotas*: as cidades),
  veículos (d_veiculos*: tipo e placa), motoristas (d_motorista*: nome), clientes
  (d_cliente*: nome, cidade e bairro), o custo das vendas por pedido (f_vendas*, para a
  margem da carga), a DRE (a mesma leitura do painel Resultado) e a folha (f_folha*).
- **Janela:** as entregas que chegaram nos últimos 30 dias até a carga; "média 3 meses" é
  a média das três janelas de 30 dias antes dela. Entrega = pedido; viagem = carga.
- **Janela ancorada:** sem nenhuma entrega nesses 30 dias, a janela, as comparações e os 12
  meses do prazo terminam na última chegada até a carga (`DadosLogistica.ref`), e o aviso e
  os textos dizem o período com o ano. Vale para as unidades pedidas, não por filtro da
  tela. Os custos continuam pela data da carga (`DadosLogistica.carga`); o custo por entrega
  e a cascata só saem se as entregas cobrem o mês do custo inteiro.
- **Prazo:** dias úteis do pedido até a chegada (feriados nacionais e do cliente). No prazo:
  até D+1 (PRAZO_DIAS). Separação: do pedido à saída; estrada: da saída à chegada.
- **Ocupação** de uma viagem: peso da carga ÷ capacidade do caminhão; do caminhão, da rota e
  da frota, a média das viagens. Faixas: 80 a 100% bom uso; abaixo, espaço sobrando; acima
  de 100%, sobrecarga.
- **Farol** (topo e rotas): prazo saudável a partir de 90%, crítico abaixo de 80%; ocupação
  saudável de 80% a 100%, crítica abaixo de 60% ou acima de 100%. A rota fica com o pior.
  Nas barras e células contra referência, sem vermelho (padrão M3.8): o crítico vira
  laranja.
- **Custo logístico** do mês: as contas 130.03 da DRE (Despesas com Transporte de Venda do
  plano da LANN: combustível, diária de motorista, manutenção, frete, pneus, seguro de
  carga, pedágio...) mais a folha dos setores de logística (SETORES_LOGISTICA, pelo nome do
  setor), sobre a receita bruta da DRE. Mês: o último fechado com receita bruta (como o
  Resultado). Referência: a média dos 12 meses (sem orçado: o orçamento não tem a folha por
  setor). Acima da média, atenção.
- **Margem da carga:** faturado − custo das vendas dos pedidos que chegaram no mês do custo
  (o custo do pedido vem das vendas, pelo número do pedido); a cascata tira dela cada grupo
  do custo logístico, que é da empresa inteira (não se divide por rota).
- **Filtros da tela:** rota, veículo, motorista e cidade do cliente (opções das entregas dos
  30 dias) recortam as entregas; o custo e a cascata são sempre da empresa inteira.

A tela mostra nomes de motoristas e de clientes: exige dado nominal, como a Carteira.
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from psycopg import sql

from app.core.db import em_uma_ida
from app.seguranca.acesso import ContextoConsolidado
from app.telas.calendario import feriados, mes_parcial, ultimo_dia_do_mes, util
from app.telas.contrato import Status
from app.telas.moldura import UltimaCarga
from app.telas.padrao import ItemVgx, NomesTendencia, TendenciaVgx
from app.telas.paineis import resultado as painel_resultado
from app.telas.paineis.base import (
    COLUNAS_VENDAS_PAINEL,
    Consulta,
    Conteudo,
    Opcoes,
    Tipo,
    coluna,
    em_fileiras,
    escolher,
    lidos,
    opcoes,
    parametros,
    rotulo,
    selecao,
    slug,
    um_por_codigo,
)
from app.telas.paineis.contrato import (
    AberturaLista,
    Aviso,
    Barra,
    BuscaLista,
    Cartao,
    CartaoDestaques,
    CartaoEtapas,
    CartaoGraficos,
    CartaoLista,
    CartaoOcupacao,
    Celula,
    ColunaLista,
    Escala,
    EscalaOcupacao,
    EtapaPrazo,
    FaixaOcupacao,
    FaixaPrazo,
    FiltroLista,
    FiltroPainel,
    GraficoBarras,
    GraficoCartao,
    GraficoCascata,
    GraficoEmpilhado,
    GraficoLinhas,
    GraficoPrazo,
    GrupoBarras,
    ItemDestaque,
    ItemEtapas,
    ItemLegenda,
    ItemOcupacao,
    LimiteEtapas,
    LinhaLista,
    LinhaPrazo,
    Marcador,
    OpcaoFiltro,
    OrdenacaoLista,
    PassoCascata,
    PontoPrazo,
    ReferenciaLinha,
    SerieEmpilhada,
    SerieLinha,
    VisaoGraficos,
)
from app.telas.paineis.formato import CEM, brl, cru, dia_mes, lista, mes_ano, nome_mes, pct, q, qtd
from app.telas.paineis.pessoas import tabelas_folha
from app.telas.plano import ler_plano
from app.telas.regras_m38 import arredondado, sem_vermelho
from app.telas.visao_geral import resultado as vg_resultado
from app.telas.visao_geral.contra_referencia import rotulo_eixo
from app.telas.visao_geral.contrato import Trecho, Valor
from app.telas.visao_geral.router import recorte
from app.telas.visao_geral.texto import moeda, numero
from app.telas.visao_geral.vendas import filtro_empresa, mes_menos, tabelas_do_cliente

ZERO = Decimal(0)
MIL = Decimal(1000)
MENOS = "−"
TELA = "logistica"

# ---------- regras (provisórias) ----------

DIAS_JANELA = 30
JANELAS_MEDIA = 3
MESES_PRAZO = 12
MESES_CUSTO = 12
MESES_TENDENCIA = 6
# no prazo: chegou até D+1 útil do pedido
PRAZO_DIAS = 1
PRAZO_SAUDAVEL = Decimal(90)
PRAZO_CRITICO = Decimal(80)
OCUPACAO_BOA = Decimal(80)
OCUPACAO_CRITICA = Decimal(60)
OCUPACAO_MAX = Decimal(100)
VIAGENS_NA_ROTA = 4
VIAGENS_NO_MOTORISTA = 3
# linhas (ou itens) que o front mostra antes do "Ver mais"; a API manda todas
LIMITE_LISTA = 10
# setores da folha que entram no custo logístico (pelo nome, sem acento e em minúsculas)
SETORES_LOGISTICA = ("logistic", "entrega", "expedic", "transport", "frota", "motorist")
# contas 130.03 do plano da LANN por grupo do custo; a que não está aqui vai para "veiculos"
GRUPO_DA_CONTA: Mapping[str, str] = {
    "130.03.02": "pessoal",  # diária de motoristas
    "130.03.11": "pessoal",  # despesas com viagem
    "130.03.12": "pessoal",  # descarrego
    "130.03.04": "fretes",
    "130.03.08": "seguro",
}
CONTAS_LOGISTICA = "130.03"
GRUPOS_CUSTO: tuple[tuple[str, str, str], ...] = (
    # id, nome no gráfico, nome na cascata
    ("veiculos", "Veículos e manutenção", "Veículos"),
    ("pessoal", "Pessoal de logística", "Pessoal"),
    ("fretes", "Fretes de terceiros", "Fretes de terceiros"),
    ("seguro", "Seguro de carga", "Seguro de carga"),
)
FAIXAS_FOLGA: tuple[tuple[Decimal | None, str, str], ...] = (
    # até (exclusive; None = sem teto), rótulo, título
    (Decimal(40), "<40", "até 40% da capacidade"),
    (Decimal(50), "40–50", "de 40 a 50%"),
    (Decimal(60), "50–60", "de 50 a 60%"),
    (Decimal(70), "60–70", "de 60 a 70%"),
    (Decimal(80), "70–80", "de 70 a 80%"),
    (Decimal(90), "80–90", "de 80 a 90%"),
    (Decimal("100.0001"), "90–100", "de 90 a 100%"),
    (None, ">100", "acima de 100%: sobrecarga"),
)
MSG_SEM_ENTREGAS = (
    "Ainda sem dado de entregas nesta empresa. A Logística aparece quando a carga trouxer as "
    "entregas, as rotas e os veículos."
)
REGRA_PRAZO = (
    "Saudável a partir de 90% das entregas até D+1; atenção de 80% a 90%; crítico abaixo de "
    "80%. Regra provisória, ajustável por empresa."
)
REGRA_OCUPACAO = (
    "Saudável de 80% a 100% da capacidade; atenção de 60% a 80%; crítico abaixo de 60% ou "
    "acima de 100% (sobrecarga). Regra provisória, ajustável por empresa."
)
REGRA_CUSTO = (
    "Compara com a média dos últimos 12 meses da própria empresa: saudável até a média, "
    "atenção acima dela. Regra provisória, ajustável por empresa."
)

# a chave do cartão "Onde mais volta": fica no contrato (o front a conhece), mas o cartão
# só sai com o dado de devolução
FILTRO_DEVOLUCAO = Opcoes(
    FiltroPainel(
        id="devolucao",
        rotulo="Ver",
        opcoes=[
            OpcaoFiltro(id="rotas", rotulo="Rotas"),
            OpcaoFiltro(id="motoristas", rotulo="Motoristas"),
        ],
        padrao="rotas",
        cartao="quem-devolve",
    ),
    {"rotas": ("rotas",), "motoristas": ("motoristas",)},
)
FILTROS_DOS_DADOS = ("rota", "veiculo", "motorista", "cidade")

# ---------- fontes ----------

COLUNAS_ENTREGAS: Mapping[str, str] = {
    "carga": "en_numcarga",
    "pedido": "en_numpedido",
    "pedido_em": "en_datapedido",
    "saida": "en_datasaida",
    "chegada": "en_datachegada",
    "capacidade": "en_capacidade",
    "veiculo": "en_codigoveiculo",
    "motorista": "en_codigomotorista",
    "rota": "en_nomerota",
    "cliente": "en_codigocliente",
    "valor_carga": "en_valorcarga",
    "peso_carga": "en_pesocarga",
    "valor": "en_valorpedido",
    "peso": "en_pesopedido",
}
OBRIGATORIAS = ("carga", "pedido", "pedido_em", "saida", "chegada", "valor", "peso")
CAMPOS_ENTREGAS: Mapping[str, tuple[str, Tipo]] = {
    "carga": ("carga", "texto"),
    "pedido": ("pedido", "texto"),
    "pedido_em": ("pedido_em", "data"),
    "saida": ("saida", "data"),
    "chegada": ("chegada", "data"),
    "capacidade": ("capacidade", "numero"),
    "veiculo": ("veiculo", "texto"),
    "motorista": ("motorista", "texto"),
    "rota": ("rota", "texto"),
    "cliente": ("cliente", "texto"),
    "valor_carga": ("valor_carga", "numero"),
    "peso_carga": ("peso_carga", "numero"),
    "valor": ("valor", "numero"),
    "peso": ("peso", "numero"),
}
# o que a entrega precisa ter para contar (além do valor e do peso)
DA_JANELA = ("carga", "pedido", "pedido_em", "saida", "chegada")
COLUNAS_ROTA: Mapping[str, str] = {"codigo": "en_nomerota", "cidades": "en_cidades"}
COLUNAS_VEICULO: Mapping[str, str] = {
    "codigo": "en_codigoveiculo",
    "tipo": "en_tipo",
    "placa": "en_placa",
}
COLUNAS_MOTORISTA: Mapping[str, str] = {"codigo": "en_codigomotorista", "nome": "en_nome"}
COLUNAS_CLIENTE: Mapping[str, str] = {
    "codigo": "en_codigocliente",
    "nome": "en_fantasia",
    "razao": "en_razaosocial",
    "cidade": "en_cidade",
    "bairro": "en_bairro",
}


# ---------- dados ----------


@dataclass(frozen=True)
class Entrega:
    carga: str
    pedido: str
    pedido_em: date
    saida: date
    chegada: date
    capacidade: Decimal | None
    veiculo: str | None
    motorista: str | None
    rota: str | None
    cliente: str | None
    valor_carga: Decimal | None
    peso_carga: Decimal | None
    valor: Decimal
    peso: Decimal
    # custo das vendas do pedido; None sem a venda
    custo: Decimal | None
    cidade: str | None
    # só nas entregas da janela de 30 dias
    cliente_nome: str | None = None
    bairro: str | None = None


@dataclass(frozen=True)
class Veiculo:
    codigo: str
    rotulo: str
    placa: str | None


@dataclass
class Custos:
    """O custo logístico por mês e grupo (em reais) e a receita bruta, dos meses fechados."""

    # o último mês fechado com receita bruta
    ref: date
    meses: list[date]
    grupos: dict[date, dict[str, Decimal]]
    receita: dict[date, Decimal]

    def total(self, m: date) -> Decimal:
        return sum(self.grupos.get(m, {}).values(), ZERO)

    def pct(self, m: date) -> Decimal | None:
        r = self.receita.get(m, ZERO)
        return self.total(m) / r * CEM if r > 0 else None


@dataclass
class DadosLogistica:
    # o fim da janela: a data da carga ou, sem entrega recente, a da última chegada
    ref: date
    # a data da carga (a dos custos)
    carga: date
    entregas: list[Entrega]
    feriados: frozenset[date]
    rotas: dict[str, str] = field(default_factory=dict)
    veiculos: dict[str, Veiculo] = field(default_factory=dict)
    motoristas: dict[str, str] = field(default_factory=dict)
    custos: Custos | None = None

    @property
    def inicio(self) -> date:
        """Primeiro dia da janela de 30 dias."""
        return inicio_janela(self.ref)

    @property
    def ancorada(self) -> bool:
        """A janela termina na última entrega, não na carga."""
        return self.ref != self.carga

    @property
    def trinta_dias(self) -> str:
        """ "últimos 30 dias" ou, com a janela ancorada, "30 dias até 29/05/2026"."""
        return f"30 dias até {dia_mes_ano(self.ref)}" if self.ancorada else "últimos 30 dias"

    @property
    def periodo(self) -> str:
        """ "de 13/09 a 12/10"; com a janela ancorada, com o ano."""
        dia = dia_mes_ano if self.ancorada else dia_mes
        return f"de {dia(self.inicio)} a {dia(self.ref)}"


# ---------- contas ----------


def inicio_janela(fim: date) -> date:
    """O primeiro dos 30 dias que terminam em `fim`."""
    return fim - timedelta(days=DIAS_JANELA - 1)


def inicio_historico(fim: date) -> date:
    """O primeiro dia dos 12 meses que terminam no mês de `fim`."""
    return mes_menos(fim.replace(day=1), MESES_PRAZO - 1)


def fim_da_janela(carga: date, chegadas: Iterable[date]) -> date:
    """A data da carga; sem chegada nos 30 dias até ela, a última chegada antes deles. A
    mesma regra do `corte` de `_consulta_entregas`."""
    ultima = max((c for c in chegadas if c <= carga), default=carga)
    return ultima if ultima < inicio_janela(carga) else carga


def dias_uteis_entre(de: date, ate: date, fer: frozenset[date]) -> int:
    """Dias úteis depois de `de` até `ate` (inclusive): D+0, D+1..."""
    n = 0
    d = de + timedelta(days=1)
    while d <= ate:
        if util(d, fer):
            n += 1
        d += timedelta(days=1)
    return n


class Prazos:
    """Dias úteis entre datas, guardados (as entregas repetem os mesmos pares)."""

    def __init__(self, fer: frozenset[date]) -> None:
        self._fer = fer
        self._guardados: dict[tuple[date, date], int] = {}

    def __call__(self, de: date, ate: date) -> int:
        chave = (de, ate)
        if chave not in self._guardados:
            self._guardados[chave] = dias_uteis_entre(de, ate, self._fer)
        return self._guardados[chave]


def na_janela(e: Entrega, inicio: date, fim: date) -> bool:
    return inicio <= e.chegada <= fim


def janelas_anteriores(d: DadosLogistica) -> list[tuple[date, date]]:
    """As 3 janelas de 30 dias antes da janela da tela."""
    saida = []
    fim = d.inicio - timedelta(days=1)
    for _ in range(JANELAS_MEDIA):
        inicio = fim - timedelta(days=DIAS_JANELA - 1)
        saida.append((inicio, fim))
        fim = inicio - timedelta(days=1)
    return saida


@dataclass(frozen=True)
class Viagem:
    carga: str
    saida: date
    veiculo: str | None
    motorista: str | None
    rota: str | None
    entregas: tuple[Entrega, ...]

    @property
    def peso(self) -> Decimal:
        """O peso da carga (o do DW; sem ele, a soma dos pedidos)."""
        pesos = [e.peso_carga for e in self.entregas if e.peso_carga is not None]
        return max(pesos) if pesos else sum((e.peso for e in self.entregas), ZERO)

    @property
    def valor(self) -> Decimal:
        valores = [e.valor_carga for e in self.entregas if e.valor_carga is not None]
        return max(valores) if valores else sum((e.valor for e in self.entregas), ZERO)

    @property
    def capacidade(self) -> Decimal | None:
        caps = [e.capacidade for e in self.entregas if e.capacidade]
        return max(caps) if caps else None

    @property
    def ocupacao(self) -> Decimal | None:
        cap = self.capacidade
        return self.peso / cap * CEM if cap else None


def viagens(entregas: Iterable[Entrega]) -> list[Viagem]:
    """As cargas das entregas, da saída mais recente para a mais antiga."""
    por_carga: dict[str, list[Entrega]] = defaultdict(list)
    for e in entregas:
        por_carga[e.carga].append(e)
    saida = [
        Viagem(
            carga=c,
            saida=min(e.saida for e in es),
            veiculo=es[0].veiculo,
            motorista=es[0].motorista,
            rota=es[0].rota,
            entregas=tuple(sorted(es, key=lambda e: (e.chegada, e.pedido))),
        )
        for c, es in por_carga.items()
    ]
    return sorted(saida, key=lambda v: (v.saida, v.carga), reverse=True)


def media(valores: Sequence[Decimal]) -> Decimal | None:
    return sum(valores, ZERO) / len(valores) if valores else None


def ocupacao_media(vs: Sequence[Viagem]) -> Decimal | None:
    return media([o for v in vs if (o := v.ocupacao) is not None])


@dataclass(frozen=True)
class Resumo:
    """Os números de um conjunto de entregas (a janela, uma rota, um motorista)."""

    entregas: int
    no_prazo: int
    valor: Decimal
    peso: Decimal
    viagens: list[Viagem]
    clientes: int
    separacao: Decimal | None
    estrada: Decimal | None
    margem: Decimal | None

    @property
    def pct_prazo(self) -> Decimal | None:
        return Decimal(self.no_prazo) / Decimal(self.entregas) * CEM if self.entregas else None

    @property
    def ocupacao(self) -> Decimal | None:
        return ocupacao_media(self.viagens)


def resumir(entregas: Sequence[Entrega], prazos: Prazos) -> Resumo:
    sep: list[Decimal] = []
    estr: list[Decimal] = []
    no_prazo = 0
    valor_custo = custo = ZERO
    for e in entregas:
        if prazos(e.pedido_em, e.chegada) <= PRAZO_DIAS:
            no_prazo += 1
        sep.append(Decimal(prazos(e.pedido_em, e.saida)))
        estr.append(Decimal(prazos(e.saida, e.chegada)))
        if e.custo is not None:
            valor_custo += e.valor
            custo += e.custo
    return Resumo(
        entregas=len(entregas),
        no_prazo=no_prazo,
        valor=sum((e.valor for e in entregas), ZERO),
        peso=sum((e.peso for e in entregas), ZERO),
        viagens=viagens(entregas),
        clientes=len({e.cliente for e in entregas if e.cliente}),
        separacao=media(sep),
        estrada=media(estr),
        margem=(valor_custo - custo) / valor_custo * CEM if valor_custo > 0 else None,
    )


def status_prazo(v: Decimal) -> Status:
    if v >= PRAZO_SAUDAVEL:
        return "saudavel"
    return "atencao" if v >= PRAZO_CRITICO else "critico"


def status_ocupacao(v: Decimal) -> Status:
    if OCUPACAO_BOA <= v <= OCUPACAO_MAX:
        return "saudavel"
    if v > OCUPACAO_MAX or v < OCUPACAO_CRITICA:
        return "critico"
    return "atencao"


def pior(*status: Status | None) -> Status:
    ordem: Mapping[Status, int] = {"critico": 0, "atencao": 1, "saudavel": 2}
    validos = [s for s in status if s is not None]
    return min(validos, key=lambda s: ordem[s]) if validos else "saudavel"


# ---------- leitura ----------


def _de_entregas(conn: Any, ctx: ContextoConsolidado) -> list[Any]:
    return [
        t
        for t in tabelas_do_cliente(conn, ctx.cliente_id, "f_entregas_", COLUNAS_ENTREGAS)
        if all(coluna(t, p) for p in OBRIGATORIAS)
    ]


def _consulta_entregas(ctx: ContextoConsolidado, entregas: list[Any], carga: date) -> Consulta:
    """As entregas dos 12 meses até o fim da janela, com o custo das vendas do pedido e a
    cidade do cliente (o nome e o bairro só nas da janela de 30 dias, as que a tela lista).

    O fim da janela sai do `corte`, na mesma ida: a carga ou, sem chegada nos 30 dias até
    ela, a última chegada (a regra de `fim_da_janela`)."""
    conn = ctx.sessao.conn
    c = ctx.cliente_id
    filtro = filtro_empresa(ctx)
    vendas = [
        t
        for t in tabelas_do_cliente(conn, c, "f_vendas_", COLUNAS_VENDAS_PAINEL)
        if coluna(t, "pedido") and coluna(t, "custo")
    ]
    clientes = [
        t for t in tabelas_do_cliente(conn, c, "d_cliente_", COLUNAS_CLIENTE) if coluna(t, "codigo")
    ]
    custo: sql.Composable = sql.SQL("null::numeric")
    juntar: sql.Composable = sql.SQL("")
    if vendas:
        custo = sql.SQL("v.custo")
        juntar += sql.SQL(
            """
            left join (select pedido, sum(custo) as custo
                         from ({vendas}) x
                        where pedido in (select pedido from e)
                        group by pedido) v on v.pedido = e.pedido
            """
        ).format(
            vendas=selecao(
                vendas, {"pedido": ("pedido", "texto"), "custo": ("custo", "numero")}, filtro
            )
        )
    cidade: sql.Composable = sql.SQL("null::text")
    nome: sql.Composable = sql.SQL("null::text")
    bairro: sql.Composable = sql.SQL("null::text")
    if clientes:
        cadastro = um_por_codigo(
            selecao(
                clientes,
                {
                    "codigo": ("codigo", "texto"),
                    "nome": ("nome", "texto"),
                    "razao": ("razao", "texto"),
                    "cidade": ("cidade", "texto"),
                    "bairro": ("bairro", "texto"),
                },
                filtro,
            ),
            "nome, razao, cidade, bairro",
            ("nome", "cidade"),
        )
        juntar += sql.SQL(" left join ({}) cl on cl.codigo = e.cliente").format(cadastro)
        cidade = sql.SQL("cl.cidade")
        nome = sql.SQL("coalesce(cl.nome, cl.razao)")
        bairro = sql.SQL("cl.bairro")
    return sql.SQL(
        """
        with ultima as (
            select max(chegada) as dia from ({chegadas}) t
             where chegada <= %(carga)s
               and pedido is not null and carga is not null
               and pedido_em is not null and saida is not null
        ),
        corte as (
            select case when dia < %(janela)s then dia else %(carga)s end as fim from ultima
        ),
        e as materialized (
            select t.* from ({entregas}) t cross join corte
             where t.chegada <= corte.fim
               and t.chegada >= (date_trunc('month', corte.fim::timestamp)
                                 - make_interval(months => %(meses)s))::date
               and t.pedido is not null and t.carga is not null
               and t.pedido_em is not null and t.saida is not null
        )
        select e.*, {custo} as custo, {cidade} as cidade,
               case when e.chegada > corte.fim - %(dias)s::int then {nome} end as cliente_nome,
               case when e.chegada > corte.fim - %(dias)s::int then {bairro} end as bairro
          from e cross join corte {juntar}
        """
    ).format(
        chegadas=selecao(entregas, {p: CAMPOS_ENTREGAS[p] for p in DA_JANELA}, filtro),
        entregas=selecao(entregas, CAMPOS_ENTREGAS, filtro),
        custo=custo,
        cidade=cidade,
        nome=nome,
        bairro=bairro,
        juntar=juntar,
    ), parametros(
        ctx, carga=carga, janela=inicio_janela(carga), dias=DIAS_JANELA, meses=MESES_PRAZO - 1
    )


def _consulta_cadastro(
    ctx: ContextoConsolidado, prefixo: str, colunas: Mapping[str, str], extras: Sequence[str]
) -> Consulta | None:
    """Um cadastro (rotas, veículos, motoristas): uma linha por código."""
    tabelas = [
        t
        for t in tabelas_do_cliente(ctx.sessao.conn, ctx.cliente_id, prefixo, colunas)
        if coluna(t, "codigo")
    ]
    if not tabelas:
        return None
    campos: dict[str, tuple[str, Tipo]] = {p: (p, "texto") for p in ("codigo", *extras)}
    return um_por_codigo(
        selecao(tabelas, campos, filtro_empresa(ctx)), ", ".join(extras), tuple(extras)
    ), parametros(ctx)


def _consulta_folha(ctx: ContextoConsolidado, de: date) -> Consulta | None:
    """A folha por mês e setor, para o pessoal de logística do custo."""
    folha = [t for t in tabelas_folha(ctx.sessao.conn, ctx) if coluna(t, "setor")]
    if not folha:
        return None
    campos: Mapping[str, tuple[str, Tipo]] = {
        "dia": ("data", "data"),
        "setor": ("setor", "texto"),
        "valor": ("valor", "numero"),
    }
    return sql.SQL(
        """
        select date_trunc('month', dia)::date as mes, setor, sum(valor) as valor
          from ({folha}) t
         where dia >= %(de)s and setor is not null
         group by 1, 2
        """
    ).format(folha=selecao(folha, campos, filtro_empresa(ctx))), parametros(ctx, de=de)


def da_logistica(setor: str) -> bool:
    """O setor da folha entra no custo logístico (SETORES_LOGISTICA, pelo nome)."""
    s = slug(setor)
    return any(p in s for p in SETORES_LOGISTICA)


def grupo_da_conta(conta: str) -> str | None:
    """O grupo do custo logístico de uma conta da DRE; None fora das contas 130.03."""
    if conta != CONTAS_LOGISTICA and not conta.startswith(CONTAS_LOGISTICA + "."):
        return None
    return GRUPO_DA_CONTA.get(conta, "veiculos")


def custos_das_linhas(
    real: Mapping[date, Mapping[str, Decimal]],
    receita: Callable[[Mapping[str, Decimal]], Decimal],
    folha: Iterable[Mapping[str, Any]],
    limite: date,
) -> Custos | None:
    """O custo logístico dos 12 meses até o último fechado com receita bruta (até `limite`).
    None sem esse mês ou sem custo nenhum."""
    fechados = sorted(m for m, contas in real.items() if m <= limite and receita(contas) > 0)
    if not fechados:
        return None
    ref = fechados[-1]
    meses = [mes_menos(ref, k) for k in range(MESES_CUSTO - 1, -1, -1)]
    grupos: dict[date, dict[str, Decimal]] = {m: {} for m in meses}
    receitas: dict[date, Decimal] = {}
    for m in meses:
        contas = real.get(m, {})
        receitas[m] = receita(contas) if contas else ZERO
        for conta, valor in contas.items():
            g = grupo_da_conta(conta)
            if g is not None and valor:
                grupos[m][g] = grupos[m].get(g, ZERO) + valor
    for r in folha:
        m = r["mes"]
        if m in grupos and r["valor"] and da_logistica(r["setor"]):
            grupos[m]["pessoal"] = grupos[m].get("pessoal", ZERO) + r["valor"]
    custos = Custos(ref=ref, meses=meses, grupos=grupos, receita=receitas)
    if all(custos.total(m) <= 0 for m in meses):
        return None
    return custos


def _rotulo_pessoa(nome: str | None, codigo: str) -> str:
    if not nome or not nome.strip():
        return f"Motorista {codigo}"
    limpo = " ".join(nome.split())
    return limpo.title() if limpo.isupper() else limpo


def _numero_do_codigo(codigo: str) -> tuple[int, str]:
    digitos = "".join(ch for ch in codigo if ch.isdigit())
    return (int(digitos) if digitos else 0, codigo)


def rotulos_veiculos(
    cadastro: Mapping[str, tuple[str | None, str | None]], usados: Iterable[str]
) -> dict[str, Veiculo]:
    """ "Toco 01", "Toco 02"...: o tipo do cadastro e a ordem do código dentro do tipo. Sem
    tipo, "Veículo <código>"."""
    codigos = set(cadastro) | set(usados)
    por_tipo: dict[str, list[str]] = defaultdict(list)
    saida: dict[str, Veiculo] = {}
    for c in codigos:
        tipo = (cadastro.get(c, (None, None))[0] or "").strip()
        if tipo:
            por_tipo[tipo].append(c)
        else:
            saida[c] = Veiculo(c, f"Veículo {c}", cadastro.get(c, (None, None))[1])
    for tipo, cs in por_tipo.items():
        # sigla curta fica como está ("VUC"); o resto, só a primeira maiúscula ("Toco")
        nome = tipo if tipo.isupper() and len(tipo) <= 4 else rotulo(tipo)
        for i, c in enumerate(sorted(cs, key=_numero_do_codigo), start=1):
            saida[c] = Veiculo(c, f"{nome} {i:02d}", cadastro[c][1])
    return saida


def dados_das_linhas(
    carga: date, linhas: Mapping[str, list[Any]], fer: frozenset[date] = frozenset()
) -> DadosLogistica:
    """`carga`: a data da carga; o fim da janela sai das chegadas."""
    entregas = [
        Entrega(
            carga=r["carga"],
            pedido=r["pedido"],
            pedido_em=r["pedido_em"],
            saida=r["saida"],
            chegada=r["chegada"],
            capacidade=r["capacidade"],
            veiculo=r["veiculo"],
            motorista=r["motorista"],
            rota=r["rota"],
            cliente=r["cliente"],
            valor_carga=r["valor_carga"],
            peso_carga=r["peso_carga"],
            valor=r["valor"] or ZERO,
            peso=r["peso"] or ZERO,
            custo=r["custo"],
            cidade=" ".join(r["cidade"].split()) if r["cidade"] else None,
            cliente_nome=r["cliente_nome"],
            bairro=r["bairro"],
        )
        for r in linhas["entregas"]
    ]
    ref = fim_da_janela(carga, (e.chegada for e in entregas))
    d = DadosLogistica(ref=ref, carga=carga, entregas=entregas, feriados=fer)
    d.rotas = {r["codigo"]: r["cidades"] for r in linhas.get("rotas", []) if r["cidades"]}
    d.veiculos = rotulos_veiculos(
        {r["codigo"]: (r["tipo"], r["placa"]) for r in linhas.get("veiculos", [])},
        {e.veiculo for e in entregas if e.veiculo},
    )
    d.motoristas = {
        r["codigo"]: _rotulo_pessoa(r["nome"], r["codigo"]) for r in linhas.get("motoristas", [])
    }
    return d


def ler_custos(
    ctx: ContextoConsolidado, ref: date, folha: Iterable[Mapping[str, Any]]
) -> Custos | None:
    """O custo logístico pela DRE: a mesma leitura (e o mesmo cache) do painel Resultado."""
    conn = ctx.sessao.conn
    if not vg_resultado.tabelas_lancamentos(conn, ctx) and not vg_resultado.tabelas_agrupados(
        conn, ctx
    ):
        return None
    limite, de, ate = janela_dre(ref)
    plano = ler_plano(conn)
    dados = lidos("resultado", lambda: painel_resultado.ler_dre(ctx, plano, de, ate), de, ate)
    return custos_das_linhas(
        dados.real, lambda c: painel_resultado.totais(dict(c)).receita_bruta, folha, limite
    )


def janela_dre(ref: date) -> tuple[date, date, date]:
    """O último mês fechado e o período lido, como no painel Resultado sem `mes` (assim a
    leitura é a mesma, em cache)."""
    limite = recorte(None, ref).ultimo_fechado
    de = min(
        date(limite.year - 1, 1, 1),
        mes_menos(limite, painel_resultado.MESES_GRAFICO + painel_resultado.MESES_TENDENCIA),
    )
    return limite, de, ref.replace(day=1)


def ler_dados(ctx: ContextoConsolidado, carga: UltimaCarga) -> DadosLogistica | None:
    """As entregas dos 12 meses, os cadastros e a folha numa ida; a DRE na leitura do
    Resultado. None sem fonte de entregas."""
    conn = ctx.sessao.conn
    entregas = _de_entregas(conn, ctx)
    if not entregas:
        return None
    ref = carga.data_snapshot
    limite, _, _ = janela_dre(ref)
    consultas: dict[str, Consulta] = {"entregas": _consulta_entregas(ctx, entregas, ref)}
    for nome, prefixo, colunas, extras in (
        ("rotas", "d_rotas_", COLUNAS_ROTA, ("cidades",)),
        ("veiculos", "d_veiculos_", COLUNAS_VEICULO, ("tipo", "placa")),
        ("motoristas", "d_motorista_", COLUNAS_MOTORISTA, ("nome",)),
    ):
        if (c := _consulta_cadastro(ctx, prefixo, colunas, extras)) is not None:
            consultas[nome] = c
    if (f := _consulta_folha(ctx, mes_menos(limite, MESES_CUSTO + 1))) is not None:
        consultas["folha"] = f
    linhas = em_uma_ida(conn, consultas)
    d = dados_das_linhas(ref, linhas)
    # os feriados do período das entregas (o da janela ancorada, se for o caso)
    semana = timedelta(days=7)
    d.feriados = frozenset(
        feriados(conn, ctx.cliente_id, inicio_historico(d.ref) - semana, d.ref + semana)
    )
    d.custos = ler_custos(ctx, ref, linhas.get("folha", []))
    return d


# ---------- textos ----------


def _maiuscula(texto: str) -> str:
    return texto[:1].upper() + texto[1:]


def _sinal(v: Decimal) -> str:
    return MENOS if v < 0 else "+"


def _variacao(atual: Decimal, antes: Decimal) -> str:
    """ "+3,9%", "−2,0%" (o sinal de menos é U+2212)."""
    v = (atual / antes - 1) * CEM
    return f"{_sinal(v)}{numero(abs(v), 1)}%"


def _pp(v: Decimal, casas: int = 0) -> str:
    """ "+0,4 p.p.", "−4 p.p."."""
    return f"{_sinal(v)}{numero(abs(v), casas)} p.p."


def _pct(v: Decimal, casas: int = 0) -> str:
    return f"{numero(v, casas)}%"


def _dias(v: Decimal) -> str:
    """ "1,2 dias", "1 dia"; perto de zero, "menos de 0,1 dia"."""
    a = arredondado(v, 1)
    if a == 0:
        return "menos de 0,1 dia"
    return f"{numero(a, 0 if a == a.to_integral_value() else 1)} dia" + ("" if a == 1 else "s")


def _t(v: Decimal) -> Valor:
    """Peso em toneladas (o DW manda em kg)."""
    t = v / MIL
    return qtd(t, 0 if t >= 100 else 1, sufixo="t")


def dia_mes_ano(d: date) -> str:
    """29/05/2026."""
    return f"{d:%d/%m/%Y}"


def _prazo_texto(n: int) -> str:
    return "Mesmo dia" if n == 0 else f"D+{n}"


def _ocupacao_celula(o: Decimal | None) -> Celula:
    if o is None:
        return Celula(valor="—", tom="apagado")
    s = status_ocupacao(o)
    return Celula(
        valor=pct(o, 0), tom=None if s == "saudavel" else sem_vermelho(s), ordem=cru(q(o, 1))
    )


def _prazo_celula(p: Decimal | None) -> Celula:
    if p is None:
        return Celula(valor="—", tom="apagado")
    s = status_prazo(p)
    return Celula(valor=pct(p, 0), tom=None if s == "saudavel" else s, ordem=cru(q(p, 1)))


# ---------- filtros da tela ----------


def _rotuladas(id: str, rotulo_filtro: str, rotulos: Mapping[str, str]) -> Opcoes:
    """Filtro com o rótulo pronto de cada código ("Toco 01 · OVX1A02"); o id é o slug dele."""
    grupos: dict[str, list[str]] = defaultdict(list)
    nomes: dict[str, str] = {}
    for codigo, r in rotulos.items():
        chave = slug(r) or slug(codigo)
        if not chave or chave == "todos":
            continue
        grupos[chave].append(codigo)
        nomes.setdefault(chave, r)
    itens = sorted(nomes.items(), key=lambda kv: kv[1])
    return Opcoes(
        filtro=FiltroPainel(
            id=id,
            rotulo=rotulo_filtro,
            opcoes=[
                OpcaoFiltro(id="todos", rotulo="Todos"),
                *(OpcaoFiltro(id=chave, rotulo=r) for chave, r in itens),
            ],
            padrao="todos",
        ),
        valores={chave: tuple(cs) for chave, cs in grupos.items()},
    )


def veiculo_rotulo(d: DadosLogistica, codigo: str | None) -> str:
    if not codigo:
        return "Sem veículo"
    v = d.veiculos.get(codigo)
    return v.rotulo if v else f"Veículo {codigo}"


def motorista_rotulo(d: DadosLogistica, codigo: str | None) -> str:
    if not codigo:
        return "Sem motorista"
    return d.motoristas.get(codigo) or f"Motorista {codigo}"


def filtros_da_tela(d: DadosLogistica, janela: Sequence[Entrega]) -> dict[str, Opcoes]:
    """As opções de cada filtro, das entregas dos 30 dias (sem filtro)."""
    veiculos = {}
    for e in janela:
        if e.veiculo:
            v = d.veiculos.get(e.veiculo)
            placa = f" · {v.placa}" if v and v.placa else ""
            veiculos[e.veiculo] = veiculo_rotulo(d, e.veiculo) + placa
    return {
        "rota": opcoes("rota", "Rota", (e.rota for e in janela), todas=True),
        "veiculo": _rotuladas("veiculo", "Veículo", veiculos),
        "motorista": _rotuladas(
            "motorista",
            "Motorista",
            {e.motorista: motorista_rotulo(d, e.motorista) for e in janela if e.motorista},
        ),
        "cidade": opcoes("cidade", "Cidade", (e.cidade for e in janela), todas=True),
    }


def _passa(e: Entrega, escolhas: Mapping[str, tuple[str, ...] | None]) -> bool:
    valores = {"rota": e.rota, "veiculo": e.veiculo, "motorista": e.motorista, "cidade": e.cidade}
    return all(v is None or valores[k] in v for k, v in escolhas.items())


# ---------- topo ----------


@dataclass(frozen=True)
class Contexto:
    """O que os cartões usam: os dados, as entregas filtradas e os resumos da janela."""

    d: DadosLogistica
    prazos: Prazos
    # as entregas filtradas, dos 12 meses
    entregas: list[Entrega]
    janela: list[Entrega]
    r: Resumo
    anteriores: list[Resumo]


def destaques(k: Contexto) -> list[ItemVgx]:
    d, r = k.d, k.r
    saida: list[ItemVgx] = []

    com_dado = [a for a in k.anteriores if a.entregas]
    media_entregas = (
        Decimal(sum(a.entregas for a in com_dado)) / len(com_dado) if com_dado else None
    )
    item = ItemVgx(
        padrao="vgx",
        rotulo="Entregas em 30 dias",
        valor=qtd(Decimal(r.entregas)),
        explicacao=(
            f"Quantos pedidos chegaram ao cliente nos {d.trinta_dias}, {d.periodo}. Cada pedido "
            "conta uma vez."
        ),
    )
    if media_entregas:
        variacao = _variacao(Decimal(r.entregas), media_entregas)
        item = item.model_copy(
            update={
                "delta": variacao,
                "delta_ruim": r.entregas < media_entregas,
                "curto": f"média 3 meses {numero(media_entregas)}",
                "explicacao": (item.explicacao or "")
                + f" Nos 3 meses anteriores, a média foi de {numero(media_entregas)} entregas "
                f"a cada 30 dias: agora são {variacao.lstrip('+').lstrip(MENOS)} "
                + ("a menos." if r.entregas < media_entregas else "a mais."),
            }
        )
    saida.append(item)

    p = r.pct_prazo
    if p is not None:
        entregues = sum(a.entregas for a in com_dado)
        antes = (
            Decimal(sum(a.no_prazo for a in com_dado)) / Decimal(entregues) * CEM
            if entregues
            else None
        )
        texto = (
            f"De cada 100 pedidos dos {d.trinta_dias}, {numero(p)} chegaram ao cliente no "
            f"mesmo dia ou no dia útil seguinte (D+{PRAZO_DIAS}, o prazo desta empresa)."
        )
        campos: dict[str, Any] = {}
        if antes is not None:
            texto += f" Nos 3 meses anteriores eram {numero(antes)}."
            campos = {
                "delta": _pp(arredondado(p, 0) - arredondado(antes, 0)),
                "delta_ruim": p < antes,
                "curto": f"média 3 meses {_pct(antes)}",
            }
        if r.separacao is not None and r.estrada is not None and r.separacao > r.estrada:
            texto += " O atraso começa no depósito, antes de o caminhão sair."
        saida.append(
            ItemVgx(
                padrao="vgx",
                rotulo="Entregues no prazo",
                valor=pct(p, 0),
                status=status_prazo(p),
                explicacao=texto,
                regra=REGRA_PRAZO,
                **campos,
            )
        )

    o = r.ocupacao
    if o is not None:
        antes_o = ocupacao_media([v for a in com_dado for v in a.viagens])
        por_veiculo = _ocupacao_por_veiculo(k.d, r.viagens)
        baixos = [x for x in por_veiculo if x[1] < OCUPACAO_BOA and x[2] >= 3]
        texto = (
            "Quanto da carroceria foi usado: o peso carregado sobre a capacidade de cada "
            f"veículo, na média das viagens dos {d.trinta_dias}. Com {_pct(o)}"
        )
        texto += (
            ", a frota sai acima da capacidade, em média."
            if o > OCUPACAO_MAX
            else f", {_pct(CEM - o)} do espaço sai vazio."
        )
        piores = sorted(baixos, key=lambda x: x[1])[:2]
        if piores:
            nomes = lista([x[0] for x in piores])
            texto += f" {nomes} {'puxam' if len(piores) > 1 else 'puxa'} a média para baixo."
        campos = {"curto": "saudável de 80% a 100%"}
        if antes_o is not None:
            delta = arredondado(o, 0) - arredondado(antes_o, 0)
            campos |= {
                "delta": _pp(delta),
                # perto da faixa boa é melhor: subir abaixo de 100% é bom, acima é ruim
                "delta_ruim": delta < 0 if o <= OCUPACAO_MAX else delta > 0,
            }
        saida.append(
            ItemVgx(
                padrao="vgx",
                rotulo="Ocupação da frota",
                valor=pct(o, 0),
                status=status_ocupacao(o),
                explicacao=texto,
                regra=REGRA_OCUPACAO,
                **campos,
            )
        )

    if d.custos is not None and (atual := d.custos.pct(d.custos.ref)) is not None:
        c = d.custos
        serie = [(m, v) for m in c.meses if (v := c.pct(m)) is not None]
        # o mês do custo tem receita: a série nunca vem vazia aqui
        media_12 = media([v for _, v in serie]) or atual
        mes = nome_mes(c.ref)
        maior = all(atual >= v for _, v in serie)
        texto = (
            f"Quanto da receita de {mes}, o último mês fechado na contabilidade, foi para "
            "levar a mercadoria ao cliente: veículos e manutenção, folha da logística, fretes "
            f"de terceiros e seguro de carga. Foram {_pct(atual, 1)}"
            + (", o maior em 12 meses" if maior and len(serie) > 1 else "")
            + f"; a média do período é {_pct(media_12, 1)}."
        )
        ultimos = serie[-MESES_TENDENCIA:]
        saida.append(
            ItemVgx(
                padrao="vgx",
                rotulo="Custo logístico",
                valor=pct(atual, 1),
                delta=_pp(arredondado(atual, 1) - arredondado(media_12, 1), 1),
                delta_ruim=atual > media_12,
                curto=f"média 12m {_pct(media_12, 1)}",
                status="atencao" if atual > media_12 else "saudavel",
                explicacao=texto,
                regra=REGRA_CUSTO,
                tendencia=TendenciaVgx(
                    rotulos=[rotulo_eixo(m) for m, _ in ultimos],
                    real=[q(v, 2) for _, v in ultimos],
                    referencia=[q(media_12, 2)] * len(ultimos),
                    unidade="pct",
                    casas=1,
                    nomes=NomesTendencia(real="Custo logístico", referencia="Média 12 meses"),
                    estilo="linha",
                ),
            )
        )
    return saida


def _entregas_do_mes(d: DadosLogistica, mes: date) -> list[Entrega]:
    """As entregas que chegaram no mês, da empresa inteira (sem os filtros da tela). Nenhuma
    se elas param antes do fim do mês (janela ancorada): dividir o custo do mês inteiro por
    parte das entregas daria um número errado."""
    if d.ref < ultimo_dia_do_mes(mes):
        return []
    return [e for e in d.entregas if e.chegada.replace(day=1) == mes]


def apoios(k: Contexto) -> list[ItemVgx]:
    r = k.r
    n_viagens = len(r.viagens)
    saida = [
        ItemVgx(
            padrao="vgx",
            rotulo="Viagens",
            valor=qtd(Decimal(n_viagens)),
            curto=k.d.trinta_dias,
            explicacao=(
                f"Quantas vezes um caminhão saiu carregado nos {k.d.trinta_dias}. Cada carga conta "
                "como uma viagem, com quantas entregas tiver."
            ),
        ),
        ItemVgx(
            padrao="vgx",
            rotulo="Peso entregue",
            valor=_t(r.peso),
            curto=k.d.trinta_dias,
            explicacao=f"A soma do peso das mercadorias entregues nos {k.d.trinta_dias}.",
        ),
    ]
    if n_viagens:
        saida.append(
            ItemVgx(
                padrao="vgx",
                rotulo="Entregas por viagem",
                valor=qtd(Decimal(r.entregas) / Decimal(n_viagens), 1),
                curto=f"{numero(Decimal(r.entregas))} entregas em {numero(Decimal(n_viagens))} "
                "viagens",
                explicacao=(
                    "Quantos clientes cada caminhão atende, em média, numa saída. Quanto mais "
                    "entregas por viagem, mais barata fica cada entrega."
                ),
            )
        )
    c = k.d.custos
    if c is not None:
        do_mes = _entregas_do_mes(k.d, c.ref)
        total = c.total(c.ref)
        if do_mes and total > 0:
            mes = nome_mes(c.ref)
            saida.append(
                ItemVgx(
                    padrao="vgx",
                    rotulo="Custo por entrega",
                    valor=brl(total / len(do_mes), compacto=False),
                    curto=mes,
                    explicacao=(
                        f"O custo logístico de {mes} dividido pelas entregas do mês. É uma "
                        "média da empresa inteira: o custo não é dividido por rota."
                    ),
                )
            )
    return saida


# ---------- cartões: prazo ----------

FAIXAS_PRAZO = [
    FaixaPrazo(id="mesmo-dia", nome="Mesmo dia", estilo="saudavel"),
    FaixaPrazo(id="d1", nome="D+1", estilo="saudavel-claro"),
    FaixaPrazo(id="d2", nome="D+2", estilo="atencao"),
    FaixaPrazo(id="d3", nome="D+3 ou mais", estilo="atencao"),
]


def _inteiros_100(partes: Sequence[int]) -> list[float]:
    """As partes em % inteiros que somam 100 (maiores restos)."""
    total = sum(partes)
    brutos = [Decimal(p) * CEM / total for p in partes]
    inteiros = [int(b) for b in brutos]
    falta = 100 - sum(inteiros)
    for i in sorted(range(len(partes)), key=lambda i: brutos[i] - inteiros[i], reverse=True)[
        :falta
    ]:
        inteiros[i] += 1
    return [float(v) for v in inteiros]


def cartao_prazo(k: Contexto) -> CartaoGraficos | None:
    ref = k.d.ref
    meses = [mes_menos(ref.replace(day=1), n) for n in range(MESES_PRAZO - 1, -1, -1)]
    por_mes: dict[date, list[int]] = {m: [0, 0, 0, 0] for m in meses}
    for e in k.entregas:
        m = e.chegada.replace(day=1)
        if m in por_mes:
            por_mes[m][min(k.prazos(e.pedido_em, e.chegada), 3)] += 1
    pontos: list[PontoPrazo] = []
    no_prazo: dict[date, Decimal] = {}
    parcial = mes_parcial(ref)
    for m in meses:
        partes = por_mes[m]
        n = sum(partes)
        if not n:
            continue
        no_prazo[m] = Decimal(partes[0] + partes[1]) * CEM / n
        aberto = parcial and m == ref.replace(day=1)
        pontos.append(
            PontoPrazo(
                rotulo=rotulo_eixo(m),
                titulo=f"{nome_mes(m)} de {m.year}" + (f", até {dia_mes(ref)}" if aberto else ""),
                valores=_inteiros_100(partes),
                linha=float(arredondado(no_prazo[m], 0)),
                entregas=n,
                parcial=True if aberto else None,
                marca=f"até {dia_mes(ref)}" if aberto else None,
            )
        )
    if not pontos:
        return None
    legenda = [
        ItemLegenda(nome="Mesmo dia", marca="quadrado-saudavel"),
        ItemLegenda(nome="D+1", marca="quadrado-saudavel-claro"),
        ItemLegenda(nome="Depois de D+1", marca="quadrado-atencao"),
        ItemLegenda(nome="No prazo", marca="linha"),
    ]
    if any(p.parcial for p in pontos):
        legenda.append(ItemLegenda(nome="Mês parcial", marca="hachura"))
    rodape: list[Trecho] = []
    fechados = [m for m in no_prazo if not (parcial and m == ref.replace(day=1))]
    if len(fechados) >= 2:
        a, b = fechados[0], fechados[-1]
        va, vb = no_prazo[a], no_prazo[b]
        verbo = "sobe" if vb > va else ("cai" if vb < va else "fica igual")
        rodape.append(
            Trecho(
                texto=f"O prazo {verbo} em 12 meses: {_pct(va)} no prazo em {nome_mes(a)} "
                f"de {a.year}, {_pct(vb)} em {nome_mes(b)}"
                + (f" de {b.year}." if k.d.ancorada else "."),
                destaque=True,
            )
        )
    p = k.r.pct_prazo
    if p is not None:
        rodape.append(
            Trecho(texto=f" Nos {k.d.trinta_dias}, {_pct(CEM - p)} das entregas passaram de D+1.")
        )
    return CartaoGraficos(
        tipo="graficos",
        id="prazo-12-meses",
        largura=7,
        cabecalho="vgx",
        titulo="Prazo de entrega, 12 meses",
        subtitulo="Dias úteis do pedido até a chegada. A linha é o % no prazo (até D+1)",
        explicacao=(
            "Pense numa encomenda: quanto antes chega, melhor. Cada coluna é um mês, dividida "
            "pelo tempo que os pedidos levaram para chegar: azul forte no mesmo dia, azul claro "
            "no dia útil seguinte (D+1, o prazo desta empresa) e laranja depois disso. A linha "
            "mostra quantos chegaram no prazo. Preocupe-se quando o laranja cresce mês após mês"
            + (
                f". As entregas disponíveis vão até {dia_mes_ano(ref)}."
                if k.d.ancorada
                else "; o mês em curso vem hachurado porque ainda não fechou."
            )
        ),
        graficos=[
            GraficoCartao(
                grafico=GraficoPrazo(
                    tipo="prazo",
                    unidade="pct",
                    casas=0,
                    faixas=FAIXAS_PRAZO,
                    linha=LinhaPrazo(nome="No prazo"),
                    rotulo_entregas="Entregas",
                    pontos=pontos,
                )
            )
        ],
        legenda=legenda,
        rodape=rodape or None,
        nota=(
            "Ainda não é o OTIF: falta a data prometida ao cliente e a quantidade pedida "
            "contra a entregue."
        ),
    )


def _por_rota(entregas: Iterable[Entrega]) -> dict[str, list[Entrega]]:
    saida: dict[str, list[Entrega]] = defaultdict(list)
    for e in entregas:
        saida[e.rota or "Sem rota"].append(e)
    return saida


def cartao_etapas(k: Contexto) -> CartaoEtapas | None:
    itens: list[tuple[Decimal, ItemEtapas]] = []
    for rota, es in _por_rota(k.janela).items():
        r = resumir(es, k.prazos)
        if r.separacao is None or r.estrada is None:
            continue
        total = r.separacao + r.estrada
        itens.append(
            (
                total,
                ItemEtapas(
                    rotulo=rota,
                    valores=[cru(q(r.separacao, 1)), cru(q(r.estrada, 1))],
                    total=Valor(valor=q(total, 1), unidade="dias", casas=1),
                    status="atencao" if total > PRAZO_DIAS else "saudavel",
                ),
            )
        )
    if not itens:
        return None
    itens.sort(key=lambda x: x[0], reverse=True)
    r = k.r
    nota = None
    if r.separacao is not None and r.estrada is not None and r.separacao + r.estrada > 0:
        parte = r.separacao / (r.separacao + r.estrada) * CEM
        nota = (
            f"{_pct(parte)} do tempo passa no depósito: a separação leva {_dias(r.separacao)} "
            f"em média; a estrada, {_dias(r.estrada)}."
        )
        longas = [it.rotulo for t, it in itens if it.valores[0] > 1]
        if longas:
            nota += (
                f" {'Nas rotas' if len(longas) > 1 else 'Na rota'} {lista(longas[:3])}, a "
                "espera para sair passa de 1 dia."
            )
    return CartaoEtapas(
        tipo="etapas",
        id="onde-prazo",
        largura=5,
        cabecalho="vgx",
        titulo="Onde o prazo se perde",
        subtitulo=f"Dias úteis em cada etapa, média dos {k.d.trinta_dias}",
        explicacao=(
            "Pense no pedido como uma viagem em duas partes: primeiro espera no depósito "
            "(separação, do pedido à saída do caminhão), depois anda na estrada (da saída à "
            "chegada ao cliente). Cada barra soma as duas partes numa rota, e a linha "
            "tracejada é o prazo de 1 dia útil. O sinal laranja marca as rotas que passam do "
            "prazo. Se a separação é a parte maior, o problema está no depósito, não no "
            "caminhão."
        ),
        escala=Escala(unidade="dias", casas=1),
        etapas=[
            EtapaPrazo(id="separacao", nome="Separação", detalhe="pedido → saída"),
            EtapaPrazo(id="estrada", nome="Estrada", detalhe="saída → chegada"),
        ],
        limite=LimiteEtapas(valor=PRAZO_DIAS, rotulo=f"prazo: {PRAZO_DIAS} dia útil"),
        itens=[it for _, it in itens],
        mostrar_primeiros=LIMITE_LISTA,
        nota=nota,
    )


# ---------- cartões: rotas e motoristas ----------

COLUNAS_VIAGEM = [
    ColunaLista(rotulo="Viagem", alinhar="esquerda"),
    ColunaLista(rotulo="Veículo", alinhar="esquerda", ocultar_no_celular=True),
    ColunaLista(rotulo="Entregas", ocultar_no_celular=True),
    ColunaLista(rotulo="Peso", ocultar_no_celular=True),
    ColunaLista(rotulo="Ocupação"),
    ColunaLista(rotulo="No prazo"),
    ColunaLista(rotulo="Valor", ocultar_no_celular=True),
]
COLUNAS_PEDIDO = [
    ColunaLista(rotulo="Pedido", ocultar_no_celular=True),
    ColunaLista(rotulo="Cliente", alinhar="esquerda"),
    ColunaLista(rotulo="Chegada", alinhar="esquerda"),
    ColunaLista(rotulo="Valor"),
    ColunaLista(rotulo="Peso", ocultar_no_celular=True),
]


def _linha_pedido(k: Contexto, e: Entrega) -> LinhaLista:
    n = k.prazos(e.pedido_em, e.chegada)
    onde = " · ".join(x for x in (e.cidade, e.bairro) if x)
    return LinhaLista(
        id=f"pedido-{slug(e.pedido)}",
        celulas=[
            Celula(valor=e.pedido, sub=f"pedido {dia_mes(e.pedido_em)}"),
            Celula(
                valor=e.cliente_nome or (f"Cliente {e.cliente}" if e.cliente else "—"),
                sub=onde or None,
            ),
            Celula(
                valor=_prazo_texto(n),
                sub=f"chegou {dia_mes(e.chegada)}",
                tom="atencao" if n > PRAZO_DIAS else None,
            ),
            Celula(valor=brl(e.valor, compacto=False)),
            Celula(valor=qtd(e.peso, 0, sufixo="kg")),
        ],
    )


def _linha_viagem(k: Contexto, v: Viagem, *, sub_veiculo: str, com_pedidos: bool) -> LinhaLista:
    no_prazo = sum(1 for e in v.entregas if k.prazos(e.pedido_em, e.chegada) <= PRAZO_DIAS)
    n = len(v.entregas)
    veiculo = veiculo_rotulo(k.d, v.veiculo)
    abre = None
    if com_pedidos:
        abre = AberturaLista(
            titulo=f"Pedidos da carga {v.carga}",
            subtitulo=f"{veiculo} · {motorista_rotulo(k.d, v.motorista)} · saiu "
            f"{dia_mes(v.saida)}, {n} {'entrega' if n == 1 else 'entregas'}",
            colunas=COLUNAS_PEDIDO,
            linhas=[_linha_pedido(k, e) for e in v.entregas],
        )
    return LinhaLista(
        id=f"carga-{slug(v.carga)}",
        celulas=[
            Celula(valor=f"Carga {v.carga}", sub=f"saiu {dia_mes(v.saida)}"),
            Celula(valor=veiculo, sub=sub_veiculo),
            Celula(valor=qtd(Decimal(n))),
            Celula(valor=qtd(v.peso / MIL, 1, sufixo="t")),
            _ocupacao_celula(v.ocupacao),
            Celula(valor=f"{no_prazo} de {n}", tom="atencao" if no_prazo < n else None),
            Celula(valor=brl(v.valor)),
        ],
        abre=abre,
    )


ORDEM_FAROL: Mapping[Status, int] = {"critico": 0, "atencao": 1, "saudavel": 2}


def farol_rota(r: Resumo) -> Status:
    p, o = r.pct_prazo, r.ocupacao
    return pior(
        status_prazo(p) if p is not None else None,
        status_ocupacao(o) if o is not None else None,
    )


def cartao_rotas(k: Contexto) -> CartaoLista | None:
    grupos = _por_rota(k.janela)
    if not grupos:
        return None
    resumos = {rota: resumir(es, k.prazos) for rota, es in grupos.items()}
    total_valor = sum((r.valor for r in resumos.values()), ZERO)
    linhas: list[LinhaLista] = []
    for rota, r in sorted(resumos.items(), key=lambda kv: kv[1].valor, reverse=True):
        cidades = k.d.rotas.get(rota)
        farol = farol_rota(r)
        vs = r.viagens
        mostradas = vs[:VIAGENS_NA_ROTA]
        linhas.append(
            LinhaLista(
                id=slug(rota) or "sem-rota",
                celulas=[
                    Celula(valor=rota, sub=cidades, ordem=rota),
                    Celula(valor=brl(r.valor), negrito=True, ordem=cru(q(r.valor, 0))),
                    Celula(valor=qtd(Decimal(r.entregas)), ordem=r.entregas),
                    Celula(valor=qtd(Decimal(len(vs))), ordem=len(vs)),
                    Celula(valor=qtd(Decimal(r.clientes)), ordem=r.clientes),
                    Celula(valor=_t(r.peso), ordem=cru(q(r.peso / MIL, 2))),
                    Celula(valor=pct(r.margem, 1), ordem=cru(q(r.margem, 1)))
                    if r.margem is not None
                    else Celula(valor="—", tom="apagado"),
                    _ocupacao_celula(r.ocupacao),
                    _prazo_celula(r.pct_prazo),
                    Celula(pill=farol, ordem=ORDEM_FAROL[farol]),
                ],
                chaves={"farol": farol},
                busca=f"{rota} {cidades or ''}".strip(),
                abre=AberturaLista(
                    titulo=f"Viagens de {rota}",
                    subtitulo=(
                        f"As {len(mostradas)} mais recentes de {len(vs)} viagens nos 30 dias. "
                        "Abra uma viagem para ver os pedidos."
                        if len(vs) > len(mostradas)
                        else "As viagens dos 30 dias. Abra uma viagem para ver os pedidos."
                    ),
                    colunas=COLUNAS_VIAGEM,
                    linhas=[
                        _linha_viagem(
                            k, v, sub_veiculo=motorista_rotulo(k.d, v.motorista), com_pedidos=True
                        )
                        for v in mostradas
                    ],
                ),
            )
        )
    nota = None
    ruins = sorted(
        ((rota, r) for rota, r in resumos.items() if farol_rota(r) != "saudavel"),
        key=lambda x: x[1].pct_prazo if x[1].pct_prazo is not None else CEM,
    )[:2]
    if ruins and total_valor > 0:
        parte = sum((r.valor for _, r in ruins), ZERO) / total_valor * CEM
        prazos_txt = lista([_pct(r.pct_prazo) for _, r in ruins if r.pct_prazo is not None])
        nomes = lista([rota for rota, _ in ruins])
        nota = (
            f"{nomes} {'levam' if len(ruins) > 1 else 'leva'} {_pct(parte)} do valor "
            f"entregue, com {'os piores prazos' if len(ruins) > 1 else 'o pior prazo'} "
            f"({prazos_txt} no prazo)."
        )
    return CartaoLista(
        tipo="lista",
        id="rotas",
        largura=12,
        cabecalho="vgx",
        titulo="Rotas",
        subtitulo=(
            f"{_maiuscula(k.d.trinta_dias)}, do maior valor entregue. Clique na rota para "
            "ver viagens e pedidos"
        ),
        explicacao=(
            "Pense em cada rota como uma linha de ônibus: o ideal é sair cheia e chegar na "
            "hora. Para cada rota, a tabela mostra o valor entregue, a margem das vendas "
            "entregues, a ocupação dos caminhões (peso sobre capacidade) e as entregas no "
            "prazo (até D+1). O farol fica vermelho com prazo abaixo de 80% ou ocupação abaixo "
            "de 60% ou acima de 100%, e laranja com prazo abaixo de 90% ou ocupação abaixo de "
            "80%. O custo de frete não é dividido por rota: ele é da empresa inteira (cascata "
            "no fim do painel)."
        ),
        ordenacao=OrdenacaoLista(coluna=1, direcao="desc"),
        limite=LIMITE_LISTA,
        busca=BuscaLista(rotulo="Buscar rota ou cidade"),
        filtros=[
            FiltroLista(
                id="farol",
                rotulo="Farol",
                todos="Todos os faróis",
                opcoes=[
                    OpcaoFiltro(id="critico", rotulo="Crítico"),
                    OpcaoFiltro(id="atencao", rotulo="Atenção"),
                    OpcaoFiltro(id="saudavel", rotulo="Saudável"),
                ],
            )
        ],
        rotulo_total="rotas",
        vazio="Nenhuma rota com esses filtros.",
        colunas=[
            ColunaLista(rotulo="Rota", alinhar="esquerda", sub_no_celular=False, ordenavel=True),
            ColunaLista(rotulo="Valor entregue", ordenavel=True),
            ColunaLista(rotulo="Entregas", ocultar_no_celular=True, ordenavel=True),
            ColunaLista(rotulo="Viagens", ocultar_no_celular=True, ordenavel=True),
            ColunaLista(rotulo="Clientes", ocultar_no_celular=True, ordenavel=True),
            ColunaLista(rotulo="Peso", ocultar_no_celular=True, ordenavel=True),
            ColunaLista(rotulo="Margem da carga", ocultar_no_celular=True, ordenavel=True),
            ColunaLista(rotulo="Ocupação", ocultar_no_celular=True, ordenavel=True),
            ColunaLista(rotulo="No prazo", ordenavel=True),
            ColunaLista(rotulo="Farol", alinhar="centro", ocultar_no_celular=True, ordenavel=True),
        ],
        linhas=linhas,
        nota=nota,
    )


def cartao_motoristas(k: Contexto) -> CartaoLista | None:
    por_motorista: dict[str, list[Entrega]] = defaultdict(list)
    for e in k.janela:
        if e.motorista:
            por_motorista[e.motorista].append(e)
    if not por_motorista:
        return None
    linhas: list[LinhaLista] = []
    rotas_principais: dict[str, str] = {}
    piores: list[tuple[Decimal, str, str]] = []
    for codigo, es in sorted(por_motorista.items(), key=lambda kv: -len(kv[1])):
        r = resumir(es, k.prazos)
        nome = motorista_rotulo(k.d, codigo)
        rota = Counter(e.rota or "Sem rota" for e in es).most_common(1)[0][0]
        rotas_principais[slug(rota) or "sem-rota"] = rota
        vs = r.viagens
        mostradas = vs[:VIAGENS_NO_MOTORISTA]
        if r.pct_prazo is not None and r.pct_prazo < PRAZO_SAUDAVEL:
            piores.append((r.pct_prazo, nome, rota))
        linhas.append(
            LinhaLista(
                id=f"motorista-{slug(codigo)}",
                celulas=[
                    Celula(valor=nome, sub=rota, ordem=nome),
                    Celula(valor=qtd(Decimal(r.entregas)), negrito=True, ordem=r.entregas),
                    Celula(valor=qtd(Decimal(len(vs))), ordem=len(vs)),
                    Celula(valor=qtd(r.peso / MIL, 1, sufixo="t"), ordem=cru(q(r.peso / MIL, 2))),
                    _prazo_celula(r.pct_prazo),
                ],
                chaves={"rota": slug(rota) or "sem-rota"},
                busca=f"{nome} {rota}",
                abre=AberturaLista(
                    titulo=f"Viagens de {nome}",
                    subtitulo=(
                        f"As {len(mostradas)} mais recentes de {len(vs)} viagens nos 30 dias"
                        if len(vs) > len(mostradas)
                        else "As viagens dos 30 dias"
                    ),
                    colunas=COLUNAS_VIAGEM,
                    linhas=[
                        _linha_viagem(k, v, sub_veiculo=v.rota or "Sem rota", com_pedidos=False)
                        for v in mostradas
                    ],
                ),
            )
        )
    nota = None
    if piores:
        p, nome, rota = min(piores)
        nota = (
            f"{nome} tem o menor % no prazo ({_pct(p)}), na rota {rota}. O prazo depende da "
            "rota: compare com os motoristas da mesma rota antes de concluir."
        )
    return CartaoLista(
        tipo="lista",
        id="motoristas",
        largura=12,
        cabecalho="vgx",
        titulo="Motoristas",
        subtitulo=(
            f"{_maiuscula(k.d.trinta_dias)}, de quem mais entregou. Clique no motorista "
            "para ver as viagens"
        ),
        explicacao=(
            "Pense em cada motorista como o rosto da empresa na porta do cliente. A tabela "
            f"mostra as entregas de cada um nos {k.d.trinta_dias}, as viagens, o peso e o % no "
            "prazo (até D+1). Laranja e vermelho seguem o farol das rotas. O prazo depende "
            "muito da rota: compare motoristas da mesma rota, não entre rotas."
        ),
        ordenacao=OrdenacaoLista(coluna=1, direcao="desc"),
        limite=LIMITE_LISTA,
        busca=BuscaLista(rotulo="Buscar motorista"),
        filtros=[
            FiltroLista(
                id="rota",
                rotulo="Rota principal",
                todos="Todas as rotas",
                opcoes=[
                    OpcaoFiltro(id=chave, rotulo=r)
                    for chave, r in sorted(rotas_principais.items(), key=lambda kv: kv[1])
                ],
            )
        ],
        rotulo_total="motoristas",
        vazio="Nenhum motorista com esses filtros.",
        colunas=[
            ColunaLista(rotulo="Motorista", alinhar="esquerda", ordenavel=True),
            ColunaLista(rotulo="Entregas", ordenavel=True),
            ColunaLista(rotulo="Viagens", ocultar_no_celular=True, ordenavel=True),
            ColunaLista(rotulo="Peso", ocultar_no_celular=True, ordenavel=True),
            ColunaLista(rotulo="No prazo", ordenavel=True),
        ],
        linhas=linhas,
        nota=nota,
    )


# ---------- cartões: ocupação ----------


def _ocupacao_por_veiculo(
    d: DadosLogistica, vs: Sequence[Viagem]
) -> list[tuple[str, Decimal, int, str, Decimal | None]]:
    """(rótulo, ocupação média, viagens, código, capacidade) de cada veículo, da maior
    ocupação para a menor."""
    por: dict[str, list[Viagem]] = defaultdict(list)
    for v in vs:
        if v.veiculo and v.ocupacao is not None:
            por[v.veiculo].append(v)
    saida = []
    for codigo, lista_v in por.items():
        o = ocupacao_media(lista_v)
        if o is None:
            continue
        caps = [c for v in lista_v if (c := v.capacidade)]
        saida.append(
            (veiculo_rotulo(d, codigo), o, len(lista_v), codigo, max(caps) if caps else None)
        )
    return sorted(saida, key=lambda x: x[1], reverse=True)


def cartao_ocupacao(k: Contexto) -> CartaoOcupacao | None:
    por_veiculo = _ocupacao_por_veiculo(k.d, k.r.viagens)
    if not por_veiculo:
        return None
    itens = []
    for nome, o, n, codigo, cap in por_veiculo:
        v = k.d.veiculos.get(codigo)
        partes = [
            x for x in (v.placa if v else None, f"{numero(cap / MIL, 1)} t" if cap else None) if x
        ]
        itens.append(
            ItemOcupacao(
                id=slug(nome) or f"veiculo-{slug(codigo)}",
                rotulo=nome,
                sub=" · ".join(partes) or None,
                valor=pct(o, 0),
                detalhe=f"{n} {'viagem' if n == 1 else 'viagens'}",
                status="saudavel" if OCUPACAO_BOA <= o <= OCUPACAO_MAX else "atencao",
                sobrecarga=True if o > OCUPACAO_MAX else None,
            )
        )
    nota = None
    baixos = [x for x in por_veiculo if x[1] < OCUPACAO_CRITICA]
    altos = [x for x in por_veiculo if x[1] > OCUPACAO_MAX]
    if baixos:
        nomes = lista([x[0] for x in baixos[-2:]])
        nota = (
            f"{nomes} {'saem' if len(baixos[-2:]) > 1 else 'sai'} com pouco mais da metade da "
            "carga, ou menos."
        )
    elif altos:
        nomes = lista([x[0] for x in altos[:2]])
        nota = f"{nomes} {'saem' if len(altos[:2]) > 1 else 'sai'} acima da capacidade, em média."
    return CartaoOcupacao(
        tipo="ocupacao",
        id="ocupacao-veiculos",
        largura=6,
        cabecalho="vgx",
        titulo="Ocupação dos veículos",
        subtitulo="Peso carregado sobre a capacidade, média das viagens de 30 dias",
        explicacao=(
            "Pense no caminhão como uma caixa: quanto mais cheia sai, menos viagens são "
            "precisas para entregar o mesmo. Cada barra mostra quanto da capacidade do veículo "
            f"foi usada, na média das viagens dos {k.d.trinta_dias}. Azul é de 80% a 100%, o bom "
            "uso; laranja é abaixo de 80% (espaço sobrando) ou acima de 100% (sobrecarga, com "
            "risco de multa e de avaria). Preocupe-se com o veículo abaixo de 60%: ele roda "
            "quase pela metade."
        ),
        escala=EscalaOcupacao(unidade="pct", max=110),
        faixas=[
            FaixaOcupacao(ate=80, status="atencao", rotulo="abaixo de 80%"),
            FaixaOcupacao(ate=100, status="saudavel", rotulo="80 a 100%"),
            FaixaOcupacao(ate=110, status="atencao", rotulo="acima de 100%"),
        ],
        itens=itens,
        limite=LIMITE_LISTA,
        nota=nota,
    )


def _faixa_folga(o: Decimal) -> int:
    for i, (ate, _, _) in enumerate(FAIXAS_FOLGA):
        if ate is not None and o < ate:
            return i
    return len(FAIXAS_FOLGA) - 1


def cartao_folga(k: Contexto) -> CartaoGraficos | None:
    vs = [v for v in k.r.viagens if v.ocupacao is not None]
    if not vs:
        return None
    contagem = [0] * len(FAIXAS_FOLGA)
    for v in vs:
        contagem[_faixa_folga(v.ocupacao or ZERO)] += 1
    grupos = [
        GrupoBarras(
            rotulo=r,
            titulo=t,
            barras=[
                Barra(
                    nome="Viagens",
                    valor=Decimal(n),
                    estilo="saudavel" if r in ("80–90", "90–100") else "atencao",
                )
            ],
        )
        for (_, r, t), n in zip(FAIXAS_FOLGA, contagem, strict=True)
    ]
    acima = sum(1 for v in vs if (v.ocupacao or ZERO) > OCUPACAO_MAX)
    baixas = [v for v in vs if (v.ocupacao or ZERO) < OCUPACAO_CRITICA]
    rodape = None
    if baixas:
        rotas = Counter(v.rota or "Sem rota" for v in baixas).most_common(2)
        nas = sum(n for _, n in rotas)
        rodape = [
            Trecho(
                texto=f"{len(baixas)} {'viagem saiu' if len(baixas) == 1 else 'viagens saíram'} "
                "com menos de 60%",
                destaque=True,
            ),
            Trecho(
                texto=f": {nas} {'dela' if nas == 1 else 'delas'} "
                f"{'na rota' if len(rotas) == 1 else 'nas rotas'} {lista([r for r, _ in rotas])}. "
                "São as candidatas a juntar carga."
            ),
        ]
    return CartaoGraficos(
        tipo="graficos",
        id="viagens-folga",
        largura=6,
        cabecalho="vgx",
        titulo="Viagens com folga",
        subtitulo=f"As {len(vs)} viagens de 30 dias por faixa de ocupação (% da capacidade)",
        explicacao=(
            "Pense em cada viagem como um caminhão saindo do depósito: aqui elas estão "
            "agrupadas pelo quanto saíram cheias. Azul são as viagens de 80% a 100% da "
            "capacidade, o bom uso; laranja, as que saíram com espaço sobrando ou acima da "
            "capacidade. Muitas viagens à esquerda querem dizer caminhões rodando vazios, com "
            "carga que dava para juntar. As de mais de 100% preocupam pelo risco de multa e de "
            "avaria."
        ),
        legenda=[
            ItemLegenda(nome="80 a 100%", marca="quadrado-saudavel"),
            ItemLegenda(nome="Fora de 80 a 100%", marca="quadrado-atencao"),
        ],
        graficos=[
            GraficoCartao(
                grafico=GraficoBarras(
                    tipo="barras", unidade="qtd", rotulos_nas_barras=True, grupos=grupos
                )
            )
        ],
        nota=(
            f"{acima} {'viagem saiu' if acima == 1 else 'viagens saíram'} acima da capacidade: "
            "risco de multa e de avaria."
            if acima
            else None
        ),
        rodape=rodape,
    )


# ---------- cartões: custo ----------


def cartao_custo(c: Custos) -> CartaoGraficos | None:
    pcts = [c.pct(m) for m in c.meses]
    com_valor = [v for v in pcts if v is not None]
    if not com_valor:
        return None
    media_12 = sum(com_valor, ZERO) / len(com_valor)
    rotulos = [rotulo_eixo(m) for m in c.meses]
    titulos = [f"{nome_mes(m)} de {m.year}" for m in c.meses]
    marcadores = []
    marcados = [(i, v) for i, v in enumerate(pcts) if v is not None]
    for i, v in dict.fromkeys((marcados[0], marcados[-1])):
        marcadores.append(Marcador(serie=0, i=i, rotulo=_pct(v, 1)))
    atual = c.pct(c.ref)
    nota_receita: list[Trecho] = []
    if atual is not None:
        nota_receita = [
            Trecho(texto=f"{nome_mes(c.ref).capitalize()}: "),
            Trecho(texto=_pct(atual, 1), destaque=True),
            Trecho(
                texto=(
                    ", acima da média de 12 meses"
                    if atual > media_12
                    else ", na média de 12 meses ou abaixo dela"
                )
                + f" ({_pct(media_12, 1)})."
            ),
        ]
    series = []
    for gid, nome, _ in GRUPOS_CUSTO:
        valores = [c.grupos.get(m, {}).get(gid, ZERO) for m in c.meses]
        if any(v > 0 for v in valores):
            series.append(SerieEmpilhada(nome=nome, valores=[q(v, 0) for v in valores]))
    nota_grupos: list[Trecho] = []
    primeiro, ultimo = c.meses[0], c.meses[-1]
    variacao = c.total(ultimo) - c.total(primeiro)
    if c.total(primeiro) > 0 and variacao != 0:
        por_grupo = {
            nome: c.grupos.get(ultimo, {}).get(gid, ZERO)
            - c.grupos.get(primeiro, {}).get(gid, ZERO)
            for gid, nome, _ in GRUPOS_CUSTO
        }
        maior_nome, maior = max(por_grupo.items(), key=lambda kv: abs(kv[1]))
        nota_grupos = [
            Trecho(texto=f"Em 12 meses o custo {'subiu' if variacao > 0 else 'caiu'} "),
            Trecho(texto=f"{moeda(abs(variacao))} por mês", destaque=True),
        ]
        if maior and (maior > 0) == (variacao > 0):
            parte = min(abs(maior) / abs(variacao) * CEM, CEM)
            nota_grupos.append(
                Trecho(texto=f": {maior_nome.lower()} explica {_pct(parte)} da variação.")
            )
        else:
            nota_grupos.append(Trecho(texto="."))
    return CartaoGraficos(
        tipo="graficos",
        id="custo-logistico",
        largura=5,
        cabecalho="vgx",
        titulo="Custo logístico, 12 meses",
        subtitulo="Meses fechados na contabilidade, contra a média de 12 meses",
        explicacao=(
            "Pense no custo de entregar como o frete de uma compra pela internet: quanto menor "
            "a fatia do preço, melhor. A linha mostra, mês a mês, quanto da receita foi para "
            "veículos e manutenção, folha da logística, fretes de terceiros e seguro de carga; "
            "o tracejado é a média dos 12 meses. Na chave “Por grupo”, o mesmo custo em reais, "
            "por tipo de gasto. Preocupe-se quando a linha fica acima da média por vários "
            "meses seguidos."
        ),
        rotulo_visoes="Ver",
        graficos=[],
        visoes=[
            VisaoGraficos(
                id="receita",
                rotulo="% da receita",
                graficos=[
                    GraficoCartao(
                        grafico=GraficoLinhas(
                            tipo="linhas",
                            unidade="pct",
                            casas=1,
                            rotulos=rotulos,
                            titulos=titulos,
                            series=[
                                SerieLinha(
                                    nome="Custo logístico",
                                    valores=[None if v is None else q(v, 2) for v in pcts],
                                    estilo="principal",
                                    area=True,
                                )
                            ],
                            referencia=ReferenciaLinha(
                                valor=q(media_12, 2), rotulo=f"média {_pct(media_12, 1)}"
                            ),
                            marcadores=marcadores,
                        )
                    )
                ],
                nota=nota_receita or None,
            ),
            VisaoGraficos(
                id="grupos",
                rotulo="Por grupo",
                graficos=[
                    GraficoCartao(
                        grafico=GraficoEmpilhado(
                            tipo="empilhado", unidade="brl", rotulos=rotulos, series=series
                        )
                    )
                ],
                nota=nota_grupos or None,
            ),
        ],
    )


def _piso(v: Decimal) -> Decimal | None:
    """Um número redondo abaixo de `v` (o começo da escala da cascata); None se não vale."""
    if v <= 0:
        return None
    passo = Decimal(10) ** (len(str(int(v))) - 2) if v >= 100 else Decimal(1)
    piso = (v // passo) * passo
    return piso if piso > 0 else None


def cartao_margem(d: DadosLogistica, c: Custos) -> CartaoGraficos | None:
    """Da margem das vendas entregues no mês do custo à margem depois da logística."""
    com_custo = [e for e in _entregas_do_mes(d, c.ref) if e.custo is not None]
    valor = sum((e.valor for e in com_custo), ZERO)
    margem = valor - sum((e.custo or ZERO for e in com_custo), ZERO)
    total = c.total(c.ref)
    if margem <= 0 or total <= 0:
        return None
    apos = margem - total
    piso = _piso(apos - (margem - apos)) if apos > 0 else None
    base = piso or ZERO
    passos = [
        PassoCascata(
            rotulo="Margem da carga",
            de=base,
            ate=q(margem, 0),
            valor=q(margem, 0),
            estilo="total",
        )
    ]
    corrente = margem
    for gid, _, curto in GRUPOS_CUSTO:
        v = c.grupos.get(c.ref, {}).get(gid, ZERO)
        if v <= 0:
            continue
        passos.append(
            PassoCascata(
                rotulo=curto,
                de=q(corrente, 0),
                ate=q(corrente - v, 0),
                valor=q(-v, 0),
                estilo="negativo",
            )
        )
        corrente -= v
    passos.append(
        PassoCascata(
            rotulo="Após entrega",
            de=base,
            ate=q(apos, 0),
            valor=q(apos, 0),
            estilo="total",
        )
    )
    mes = nome_mes(c.ref)
    return CartaoGraficos(
        tipo="graficos",
        id="margem-apos-entrega",
        largura=7,
        cabecalho="vgx",
        titulo="Da margem da carga à margem após entrega",
        subtitulo=(
            f"{mes.capitalize()}, empresa inteira: o que sobra da margem depois de pagar a "
            "logística"
        ),
        explicacao=(
            "Pense na margem como o dinheiro que sobra de cada venda para pagar as contas: "
            "aqui se vê quanto a entrega come dela. A primeira coluna é a margem bruta das "
            f"vendas entregues em {mes}; cada degrau tira um grupo do custo logístico "
            "(veículos, pessoal, fretes de terceiros e seguro de carga) e a última coluna é o "
            "que sobra. O custo é da empresa inteira, não dividido por rota. Preocupe-se se os "
            "degraus crescem de um mês para o outro."
        ),
        graficos=[
            GraficoCartao(
                grafico=GraficoCascata(
                    tipo="cascata",
                    unidade="brl",
                    piso=piso if piso is not None else None,
                    passos=passos,
                )
            )
        ],
        nota=f"Escala a partir de {moeda(piso)}." if piso is not None else None,
        rodape=[
            Trecho(
                texto=f"A logística consome {_pct(total / margem * CEM, 1)} da margem das "
                "vendas entregues",
                destaque=True,
            ),
            Trecho(
                texto=f": {moeda(total)} de {moeda(margem)}. Sobram {moeda(apos)}, "
                f"{_pct(apos / valor * CEM, 1)} do faturamento entregue."
            ),
        ],
    )


# ---------- cartões: o que fazer ----------


def cartao_o_que_fazer(k: Contexto) -> CartaoDestaques | None:
    itens: list[ItemDestaque] = []
    r = k.r
    vs = [v for v in r.viagens if v.ocupacao is not None]
    baixas = [v for v in vs if (v.ocupacao or ZERO) < OCUPACAO_CRITICA]
    if baixas:
        rotas = Counter(v.rota or "Sem rota" for v in baixas).most_common(2)
        parte = Decimal(len(baixas)) / Decimal(len(vs)) * CEM
        itens.append(
            ItemDestaque(
                categoria="Juntar carga",
                titulo=f"{lista([x for x, _ in rotas])} com caminhão vazio",
                texto=(
                    f"{len(baixas)} de {len(vs)} viagens saíram com menos de 60% da capacidade "
                    f"nos {k.d.trinta_dias}, {sum(n for _, n in rotas)} delas "
                    f"{'na rota' if len(rotas) == 1 else 'nessas rotas'}. Com saídas em dias "
                    "fixos e o caminhão cheio, dá para fazer menos viagens."
                ),
                status="critico" if parte >= 20 else "atencao",
            )
        )
    if (
        r.separacao is not None
        and r.estrada is not None
        and r.pct_prazo is not None
        and r.pct_prazo < PRAZO_SAUDAVEL
    ):
        no_deposito = r.separacao >= r.estrada
        itens.append(
            ItemDestaque(
                categoria="Separação" if no_deposito else "Prazo",
                titulo=(
                    "O atraso começa no depósito" if no_deposito else "O atraso está na estrada"
                ),
                texto=(
                    f"{_pct(r.pct_prazo)} das entregas chegaram até D+1. Do pedido à saída são "
                    f"{_dias(r.separacao)}; na estrada, {_dias(r.estrada)}."
                ),
                status=status_prazo(r.pct_prazo),
            )
        )
    acima = [v for v in vs if (v.ocupacao or ZERO) > OCUPACAO_MAX]
    if acima:
        itens.append(
            ItemDestaque(
                categoria="Sobrecarga",
                titulo=f"{len(acima)} {'viagem' if len(acima) == 1 else 'viagens'} acima da "
                "capacidade",
                texto=(
                    "Caminhão acima do peso arrisca multa e avaria. Conferir a montagem das "
                    "cargas e passar o excedente para outro veículo."
                ),
                status="atencao",
            )
        )
    c = k.d.custos
    if c is not None and (atual := c.pct(c.ref)) is not None:
        com_valor = [v for m in c.meses if (v := c.pct(m)) is not None]
        media_12 = sum(com_valor, ZERO) / len(com_valor)
        if atual > media_12:
            itens.append(
                ItemDestaque(
                    categoria="Custo",
                    titulo=f"Custo logístico acima da média em {nome_mes(c.ref)}",
                    texto=(
                        f"{_pct(atual, 1)} da receita, contra a média de {_pct(media_12, 1)} "
                        "dos 12 meses. Ver no cartão do custo o grupo que mais subiu."
                    ),
                    status="atencao",
                )
            )
    if not itens:
        return None
    ordem = {"critico": 0, "atencao": 1, "saudavel": 2}
    itens = sorted(itens, key=lambda i: ordem[i.status])[:3]
    return CartaoDestaques(
        tipo="destaques",
        id="o-que-fazer",
        largura=12,
        cabecalho="vgx",
        titulo="O que fazer",
        subtitulo=(
            "Três frentes, pelo que o painel mostrou"
            if len(itens) == 3
            else "Pelo que o painel mostrou"
        ),
        explicacao=(
            "Pense nisto como a lista de tarefas que sai do painel: cada frente vem de um "
            "cartão acima. O sinal vermelho marca a frente mais urgente; o laranja, as que "
            f"pedem atenção. São sugestões tiradas dos números dos {k.d.trinta_dias}, para "
            "conversar com a equipe de logística."
        ),
        itens=itens,
    )


# ---------- montagem ----------


def aviso(d: DadosLogistica) -> Aviso:
    texto = f"Entregas, prazo e ocupação: últimos 30 dias, {d.periodo}."
    if d.ancorada:
        texto = (
            f"Sem entregas nos 30 dias até {dia_mes_ano(d.carga)}. Entregas, prazo e ocupação "
            f"mostram as últimas entregas disponíveis, {d.periodo}."
        )
    if d.custos is not None:
        mes = mes_ano(d.custos.ref) if d.ancorada else nome_mes(d.custos.ref)
        texto += f" Custos: {mes}, último mês fechado na contabilidade."
    return Aviso(tom="info", texto=[Trecho(texto=texto)])


def aviso_sem_entrega_no_filtro(d: DadosLogistica) -> Aviso:
    texto = f"Nenhuma entrega nos {d.trinta_dias} com esses filtros."
    if d.ancorada:
        texto += " São as últimas entregas disponíveis."
    return Aviso(tom="info", texto=[Trecho(texto=texto)])


def montar_conteudo(d: DadosLogistica, pedidos: Mapping[str, str | None]) -> Conteudo:
    """O painel a partir dos dados lidos (função pura). `pedidos`: os filtros da tela."""
    escolher(FILTRO_DEVOLUCAO, pedidos.get("devolucao"))
    if not d.entregas:
        for id_filtro in FILTROS_DOS_DADOS:
            escolher(None, pedidos.get(id_filtro))
        return Conteudo(aviso=Aviso(tom="info", texto=[Trecho(texto=MSG_SEM_ENTREGAS)]))
    toda_janela = [e for e in d.entregas if e.chegada >= d.inicio]
    o = filtros_da_tela(d, toda_janela)
    escolhas = {id_filtro: escolher(o[id_filtro], pedidos.get(id_filtro)) for id_filtro in o}
    filtros = [o[id_filtro].filtro for id_filtro in FILTROS_DOS_DADOS]
    entregas = [e for e in d.entregas if _passa(e, escolhas)]
    janela = [e for e in entregas if e.chegada >= d.inicio]
    if not janela:
        return Conteudo(filtros=filtros, aviso=aviso_sem_entrega_no_filtro(d))
    prazos = Prazos(d.feriados)
    k = Contexto(
        d=d,
        prazos=prazos,
        entregas=entregas,
        janela=janela,
        r=resumir(janela, prazos),
        anteriores=[
            resumir([e for e in entregas if na_janela(e, ini, fim)], prazos)
            for ini, fim in janelas_anteriores(d)
        ],
    )
    cartoes: list[Cartao | None] = [
        cartao_prazo(k),
        cartao_etapas(k),
        cartao_rotas(k),
        cartao_ocupacao(k),
        cartao_folga(k),
        cartao_motoristas(k),
        cartao_custo(d.custos) if d.custos is not None else None,
        cartao_margem(d, d.custos) if d.custos is not None else None,
        cartao_o_que_fazer(k),
    ]
    return Conteudo(
        filtros=filtros,
        aviso=aviso(d),
        destaques=destaques(k),
        apoios=apoios(k),
        cartoes=em_fileiras([c for c in cartoes if c is not None]),
    )


def montar(
    ctx: ContextoConsolidado,
    escolhido: date | None,
    carga: UltimaCarga,
    pedidos: Mapping[str, str | None],
    a_decidir: bool = False,
) -> Conteudo:
    """O painel dos 30 dias até a carga, ou até a última entrega se não houver nenhuma neles
    (`escolhido` não vale: a tela não tem mês)."""
    escolher(FILTRO_DEVOLUCAO, pedidos.get("devolucao"))
    # os filtros não mudam a leitura: em cache, sem eles (ver base.lidos)
    dados = lidos(TELA, lambda: ler_dados(ctx, carga))
    if dados is None:
        for id_filtro in FILTROS_DOS_DADOS:
            escolher(None, pedidos.get(id_filtro))
        return Conteudo(aviso=Aviso(tom="info", texto=[Trecho(texto=MSG_SEM_ENTREGAS)]))
    return montar_conteudo(dados, pedidos)
