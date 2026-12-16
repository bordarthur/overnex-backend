"""Painel Carteira de clientes (COM-04, "Módulo Distribuidora"; só com unidade do setor
Distribuidora, app/seguranca/setores.py): o aviso, 4 KPIs, a Matriz RFV e o que fazer, os
clientes por segmento, os sem comprar, quem entrou e saiu, a inatividade, a retenção dos
novos, a presença por cidade, a curva ABC de clientes e as devoluções por cliente.

Análise cliente a cliente: só contam as vendas com o código do cliente (o aviso diz quanto
pesam as outras). A montagem é a função pura `montar_conteudo`, sobre os dados de
`ler_dados`. Filtro da tela: `retencao` (safra ou ativos), a chave do cartão da retenção.
A lista dos clientes por segmento vem em páginas de 50 (`paginada`): a primeira no cartão
e as outras, com a busca, os filtros (segmento e vendedor) e a ordem, pela rota de linhas
(router.py, sobre `lista_segmentos_completa`). Nas outras listas, a busca, os filtros e a
ordenação são do front, sobre as linhas que vieram.

REGRAS PROVISÓRIAS (do mockup M3.2.0, pacote 01: regras D-01 a D-05, D-18, D-19 e D-22 da
ficha 6.2 do manual M3.1; confirmar com a LANN, ver TODO.md):

- **Referência:** a data da carga; com `mes` fechado, o último dia dele. "12 meses" é (um
  ano antes, referência]; "3 meses", (três meses antes, referência].
- **Fontes:** vendas (f_vendas_*: data, cliente, pedido, valor, custo, vendedor e linha),
  cadastro de clientes (d_cliente_*: nome fantasia ou razão social, cidade e o vendedor
  `ven_codigo`), vendedores (d_vendedor_*: nome) e devoluções (f_devolucao_* com as colunas
  de data, valor e cliente: motivo e documento também). Sem cadastro, o cliente sai pelo
  código e sem cidade (sem o cartão da presença por cidade); sem devoluções com cliente, sem
  o cartão delas.
- **Clientes da análise:** os que compraram nos 12 meses.
- **RFV:** nota de 1 a 5 em recência (dias desde a última compra), frequência (pedidos
  distintos em 12 meses; sem o papel pedido, os dias com compra) e valor (12 meses), pela
  posição entre os clientes da análise: 1 + 5 × (quantos estão pior) ÷ total, no máximo 5
  (os 20% melhores levam 5; empate leva a mesma nota). Frequência e valor juntam pela média
  das duas notas (o meio arredonda para cima); o segmento sai da grade do mockup (GRADE).
- **Ativo:** comprou nos últimos 90 dias. **Saiu:** completou 90 dias sem comprar (no dia da
  última compra + 90). **Entrou:** comprou sem ter comprado nos 90 dias antes. O mart guarda
  13 meses de vendas, então não se sabe a primeira compra da vida do cliente: "entrou" é o
  cliente novo ou o que voltou, e o saldo do mês é a variação dos ativos. Só contam os meses
  fechados que começam 90 dias ou mais depois da primeira venda lida.
- **Ciclo:** a média dos intervalos entre os dias de compra em 12 meses ((última − primeira)
  ÷ (dias − 1)), só com 3 dias de compra ou mais. Sem comprar a partir de 2× o ciclo,
  âmbar; a partir de 3×, vermelho.
- **Compra média por mês:** o comprado em 12 meses ÷ os meses em que o cliente comprou (da
  primeira à última compra dos 12 meses, de 1 a 12).
- **Clientes por segmento:** todos os clientes da análise, da maior venda em 12 meses para
  a menor, 50 por página.
- **Clientes sem comprar:** com ciclo, sem comprar há 2× o ciclo ou mais e ainda ativos;
  "Ligar hoje" a partir de 3×. Ligar hoje primeiro; dentro de cada um, a maior compra média.
- **Vendedor:** o do cadastro do cliente; vazio, o da última venda.
- **Inatividade:** os clientes da análise por dias sem comprar (31 a 60, 61 a 90, 91 a 180,
  mais de 180) e a soma das compras médias por mês deles.
- **Retenção, safra:** a safra é o mês em que o cliente entrou (as 8 últimas com o mês
  seguinte fechado); Mk = comprou no k-ésimo mês depois (só meses fechados). Fundo contra a
  média das safras na mesma idade: na média ou acima, azul; até 4 pontos abaixo, âmbar;
  mais, vermelho. **Ativos:** % das safras ativas no fim do k-ésimo mês, do M3 ao M8: a
  metade mais antiga das safras que chegaram ao M3 contra a mais recente.
- **Presença por cidade:** participação de cada cidade (cadastro) nas vendas dos últimos 3
  meses e dos 3 anteriores; as 7 maiores e as outras juntas.
- **Curva ABC (`cl-abc`, o padrão de toda curva ABC):** A até 70% da venda de 12 meses (com o
  cliente que passa dos 70%), B até 90%, C o resto. "A cada N dias": a mediana dos ciclos da
  curva. "Mudou": quem entrou e quem saiu de cada curva contra a curva dos 12 meses que
  terminam 3 meses antes (só com a venda lida desde o começo dessa janela).
- **Devoluções:** 3 meses, por cliente: devolvido, % das compras do cliente nos mesmos 3
  meses (âmbar a partir de 2%, vermelho a partir de 5%), documentos e o motivo de maior
  valor.
- **Topo (padrão M3.8, `destaques` em ItemVgx, sem `kpis`):** ativos hoje contra o fim do
  mês anterior (menos, atenção: REGRA_ATIVOS), com a tendência dos ativos no fim de cada um
  dos últimos 6 meses (do histórico já lido, sem ida nova ao banco); valiosos em risco (Em
  risco e Não posso perdê-los; crítico com algum: REGRA_RISCO); Campeões; Hibernando ou
  perdidos (os dois neutros).
- **Cartões (padrão M3.8):** todos com `cabecalho="vgx"` e a `explicacao`; a leitura que era
  a `chamada` vai no `rodape` (gráficos e tabela) ou na `nota` (lista e barras, que não têm
  rodapé). O sinal do cartão: Clientes sem comprar (crítico com alguém para ligar hoje;
  atenção só com os da semana), Entraram e saíram (saldo negativo no último mês, atenção; 3
  meses seguidos ou mais, crítico) e a retenção na chave Ativos (as safras recentes abaixo
  das antigas no 3º mês, atenção). Barras sem vermelho: no tempo sem comprar, laranja quem
  ainda está na carteira (31 a 90 dias) e neutro quem já saiu; na compra mês a mês do
  cliente, laranja o mês abaixo da metade da média. As curvas ABC sem cor de status.
"""

import math
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from psycopg import sql

from app.core.db import em_uma_ida
from app.seguranca.acesso import ContextoConsolidado
from app.telas.calendario import menos_meses, mes_parcial, ultimo_dia_do_mes, um_ano_antes
from app.telas.contrato import Status
from app.telas.moldura import UltimaCarga
from app.telas.padrao import ItemVgx, NomesTendencia, TendenciaVgx
from app.telas.paineis.base import (
    CAMPOS_VENDAS,
    COLUNAS_VENDAS_PAINEL,
    COLUNAS_VENDEDOR,
    Consulta,
    Conteudo,
    Opcoes,
    Tipo,
    Vendedor,
    coluna,
    em_fileiras,
    escolher,
    mediana,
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
    BarraHorizontal,
    BuscaLista,
    Cartao,
    CartaoBarrasHorizontais,
    CartaoFaixas,
    CartaoGraficos,
    CartaoLista,
    CartaoRfv,
    CartaoTabela,
    Celula,
    ColunaLista,
    ColunaTabela,
    EixosRfv,
    Escala,
    EstiloSegmento,
    FiltroLista,
    FiltroPainel,
    GraficoBarras,
    GraficoCartao,
    GraficoEntraSai,
    GraficoLinhas,
    GrupoBarras,
    ItemLegenda,
    ItemValor,
    LinhaFaixa,
    LinhaLista,
    LinhaTabela,
    MarcaLegenda,
    NomesEntraSai,
    OpcaoFiltro,
    OrdenacaoLista,
    PaginadaLista,
    PillComRotulo,
    PontoEntraSai,
    QuadroRfv,
    ReferenciaBarras,
    SegmentoLista,
    SegmentoRfv,
    SerieLinha,
)
from app.telas.paineis.contrato_clientes import (
    BlocoAbc,
    BlocosAbc,
    CartaoClAbc,
    ClasseAbcCl,
    LinhaAbc,
    MarcaPareto,
    Pareto,
    RotulosAbc,
)
from app.telas.paineis.formato import (
    CEM,
    brl,
    cru,
    mes_ano,
    moeda_mil,
    nome_mes,
    pct,
    pct_texto,
    plural,
    q,
    qtd,
)
from app.telas.paineis.paginas import com_primeira_pagina
from app.telas.paineis.vendas import inteiros_que_somam_cem
from app.telas.visao_geral.contra_referencia import MESES_CURTOS, rotulo_eixo
from app.telas.visao_geral.contrato import Trecho, Valor
from app.telas.visao_geral.texto import moeda, numero
from app.telas.visao_geral.vendas import filtro_empresa, mes_menos, tabelas_do_cliente

COLUNAS_CLIENTE: Mapping[str, str] = {
    "codigo": "en_codigocliente",
    "nome": "en_fantasia",
    "razao": "en_razaosocial",
    "cidade": "en_cidade",
    # o vendedor do cadastro (código)
    "vendedor": "ven_codigo",
}
COLUNAS_DEVOLUCAO: Mapping[str, str] = {
    "data": "en_dataemissao",
    "valor": "en_valortotal",
    "cliente": "en_codigocliente",
    "motivo": "en_motivo",
    "documento": "en_numdocumento",
}

ZERO = Decimal(0)
# régua da carteira ativa (regra D-02)
DIAS_ATIVO = 90
# lista dos clientes por segmento: linhas por página
POR_PAGINA = 50
# linhas que o front mostra antes do "Mostrar mais"
LIMITE_LISTA = 10
# sem comprar: atenção a partir de 2× o ciclo, crítico a partir de 3×
ATRASO_ATENCAO = Decimal(2)
ATRASO_CRITICO = Decimal(3)
# ciclo só com 3 dias de compra ou mais
MIN_COMPRAS_CICLO = 3
# devoluções: atenção a partir de 2% das compras, crítico a partir de 5%
DEVOLUCAO_ATENCAO = Decimal(2)
DEVOLUCAO_CRITICO = Decimal(5)
MAX_DEVOLUCOES = 200
# curva ABC de clientes: limites da venda acumulada
LIMITE_A = Decimal(70)
LIMITE_B = Decimal(90)
MESES_GRAFICO = 12
# retenção: safras na tabela, idades (M1 a M8), a primeira idade dos ativos e a tolerância
# (pontos abaixo da média das safras na mesma idade) do âmbar
SAFRAS = 8
IDADES = 8
IDADE_ATIVOS = 3
TOLERANCIA_SAFRA = Decimal(4)
# nome de item de legenda: até 22 caracteres, para não quebrar (padrão M3.8)
MAX_LEGENDA = 22
DIAS_MES = 30.4375
SEM_ORDEM = -1.0
# barras sem vermelho (padrão M3.8): laranja quem ainda está na carteira, neutro quem já saiu
FAIXAS_INATIVIDADE: tuple[tuple[str, int, int | None, Status | None], ...] = (
    ("31 a 60 dias", 31, 60, "atencao"),
    ("61 a 90 dias", 61, 90, "atencao"),
    ("91 a 180 dias", 91, 180, None),
    ("Mais de 180 dias", 181, None, None),
)
# pontos da tendência do topo (os ativos no fim de cada mês)
MESES_TENDENCIA = 6

# REGRAS PROVISÓRIAS do padrão M3.8 (o texto vai na caixa "Como o status é dado:"); mudou
# a regra, mude o texto no mesmo lugar
REGRA_ATIVOS = (
    "Contra o fim do mês anterior: saudável com o mesmo número de clientes ativos ou mais; "
    "atenção com menos. Regra provisória do mockup: vai ser ajustável por empresa."
)
REGRA_RISCO = (
    "Crítico com algum cliente nos segmentos Em risco ou Não posso perdê-los da Matriz RFV; "
    "saudável com nenhum. Regra provisória do mockup: vai ser ajustável por empresa."
)


# ---------- segmentos ----------


@dataclass(frozen=True)
class Segmento:
    id: str
    nome: str
    estilo: EstiloSegmento
    acao: str
    # na coluna "O que fazer" da lista
    curta: str


SEGMENTOS: tuple[Segmento, ...] = (
    Segmento(
        "camp",
        "Campeões",
        "saudavel-forte",
        "Proteger: atendimento prioritário e estoque garantido",
        "Atendimento prioritário",
    ),
    Segmento(
        "leal",
        "Leais",
        "saudavel",
        "Ampliar o mix com as linhas que ainda não compram",
        "Ampliar o mix",
    ),
    Segmento(
        "pot",
        "Potenciais",
        "saudavel-claro",
        "Aumentar a frequência com rota fixa de visita",
        "Rota fixa de visita",
    ),
    Segmento(
        "novo",
        "Novos",
        "saudavel-contorno",
        "Garantir a segunda compra em até 30 dias",
        "Garantir a 2ª compra",
    ),
    Segmento(
        "aten",
        "Precisam de atenção",
        "atencao-claro",
        "Contato do vendedor nesta semana",
        "Contato nesta semana",
    ),
    Segmento("risco", "Em risco", "atencao", "Visita e condição comercial", "Visita e condição"),
    Segmento(
        "nao", "Não posso perdê-los", "critico", "O gestor liga pessoalmente", "O gestor liga"
    ),
    Segmento("hib", "Hibernando", "neutro-claro", "Campanha de reativação", "Reativar"),
    Segmento(
        "perd",
        "Perdidos",
        "neutro",
        "Baixa prioridade: entender o motivo da saída",
        "Entender o motivo",
    ),
)
POR_ID: Mapping[str, Segmento] = {s.id: s for s in SEGMENTOS}
# linha = 5 − nota de frequência e valor (a de cima é a maior); coluna = nota de recência − 1
# (a da esquerda comprou há mais tempo)
GRADE: tuple[tuple[str, str, str, str, str], ...] = (
    ("nao", "nao", "leal", "camp", "camp"),
    ("risco", "risco", "leal", "leal", "camp"),
    ("risco", "aten", "aten", "pot", "pot"),
    ("hib", "hib", "aten", "pot", "novo"),
    ("perd", "hib", "hib", "novo", "novo"),
)
EM_RISCO = ("risco", "nao")
FORA = ("hib", "perd")

FILTRO_RETENCAO = Opcoes(
    filtro=FiltroPainel(
        id="retencao",
        rotulo="Retenção",
        opcoes=[OpcaoFiltro(id="safra", rotulo="Safra"), OpcaoFiltro(id="ativos", rotulo="Ativos")],
        padrao="safra",
        cartao="retencao",
    ),
    valores={"ativos": ("ativos",)},
)


# ---------- os dados ----------


@dataclass(frozen=True)
class MesCliente:
    """As compras de um cliente num mês."""

    valor: Decimal
    primeiro: date
    ultimo: date


@dataclass(frozen=True)
class Cliente:
    """Um cliente que comprou nos 12 meses."""

    codigo: str
    nome: str
    cidade: str | None
    # o nome do vendedor (o do cadastro ou o da última venda); None sem vendedor
    vendedor: str | None
    # 12 meses
    valor: Decimal
    # None: as vendas não trazem custo
    custo: Decimal | None
    # pedidos distintos (sem o papel pedido, os dias com compra)
    frequencia: int
    # dias distintos com compra
    dias: int
    primeira: date
    ultima: date
    # últimos 3 meses e os 3 antes deles
    valor3: Decimal = ZERO
    valor3_antes: Decimal = ZERO
    # a linha de produto em que mais compra
    linha: str | None = None

    def dias_sem(self, ref: date) -> int:
        return (ref - self.ultima).days

    @property
    def ciclo(self) -> Decimal | None:
        """Média dos intervalos entre os dias de compra; None com menos de 3 compras."""
        if self.dias < MIN_COMPRAS_CICLO:
            return None
        return Decimal((self.ultima - self.primeira).days) / (self.dias - 1)

    def atraso(self, ref: date) -> Decimal | None:
        """Dias sem comprar ÷ ciclo; None sem ciclo."""
        c = self.ciclo
        return None if not c else Decimal(self.dias_sem(ref)) / c

    @property
    def margem(self) -> Decimal | None:
        if self.custo is None or self.valor <= 0:
            return None
        return (self.valor - self.custo) / self.valor * CEM

    @property
    def meses_ativos(self) -> int:
        """Meses da primeira à última compra dos 12 meses, de 1 a 12."""
        meses = math.ceil((self.ultima - self.primeira).days / DIAS_MES)
        return min(MESES_GRAFICO, max(1, meses))

    @property
    def compra_mensal(self) -> Decimal:
        return self.valor / self.meses_ativos


@dataclass(frozen=True)
class Devolucao:
    # None: devolução sem cliente (só entra no total)
    cliente: str | None
    valor: Decimal
    documentos: int
    motivo: str | None


@dataclass
class DadosCarteira:
    ref: date
    # a primeira venda lida (com ou sem cliente); None sem venda
    inicio: date | None
    clientes: list[Cliente] = field(default_factory=list)
    # todas as compras lidas até a referência (não só 12 meses), por cliente e mês
    historico: Mapping[str, Mapping[date, MesCliente]] = field(default_factory=dict)
    # vendas de 12 meses: todas e as sem cliente; e de 3 meses, todas
    total: Decimal = ZERO
    sem_cliente: Decimal = ZERO
    total3: Decimal = ZERO
    # None: sem fonte de devoluções com cliente
    devolucoes: list[Devolucao] | None = None
    # venda de 12 meses terminados 3 meses antes, por cliente (o "mudou" da curva ABC)
    valor_antes: Mapping[str, Decimal] = field(default_factory=dict)


# ---------- a regra ----------


def notas(valores: Sequence[Decimal], maior_melhor: bool = True) -> list[int]:
    """Nota de 1 a 5 pela posição: 1 + 5 × (quantos estão pior) ÷ total, no máximo 5."""
    n = len(valores)
    s = sorted(valores)
    saida: list[int] = []
    for v in valores:
        piores = bisect_left(s, v) if maior_melhor else n - bisect_right(s, v)
        saida.append(min(5, 1 + 5 * piores // n))
    return saida


@dataclass(frozen=True)
class Rfv:
    # recência e frequência e valor, de 1 a 5
    r: int
    fv: int

    @property
    def segmento(self) -> str:
        return GRADE[5 - self.fv][self.r - 1]


def classificar(clientes: Sequence[Cliente], ref: date) -> dict[str, Rfv]:
    """O RFV de cada cliente da análise, pelo código."""
    if not clientes:
        return {}
    r = notas([Decimal(c.dias_sem(ref)) for c in clientes], maior_melhor=False)
    f = notas([Decimal(c.frequencia) for c in clientes])
    v = notas([c.valor for c in clientes])
    return {
        c.codigo: Rfv(r=ri, fv=(fi + vi + 1) // 2)
        for c, ri, fi, vi in zip(clientes, r, f, v, strict=True)
    }


def ativo(ultima: date | None, dia: date) -> bool:
    """Comprou nos 90 dias até `dia` (inclusive)."""
    return ultima is not None and ultima <= dia and (dia - ultima).days < DIAS_ATIVO


def ultima_ate(meses: Mapping[date, MesCliente], fim_do_mes: date) -> date | None:
    """A última compra até o fim de um mês."""
    dias = [m.ultimo for inicio, m in meses.items() if inicio <= fim_do_mes]
    return max(dias) if dias else None


def ativos_no_fim(historico: Mapping[str, Mapping[date, MesCliente]], fim_do_mes: date) -> int:
    return sum(
        1 for meses in historico.values() if ativo(ultima_ate(meses, fim_do_mes), fim_do_mes)
    )


@dataclass(frozen=True)
class Eventos:
    # (cliente, dia) de cada entrada; o dia de cada saída
    entradas: list[tuple[str, date]]
    saidas: list[date]


def eventos(historico: Mapping[str, Mapping[date, MesCliente]], ref: date) -> Eventos:
    """Entradas (compra depois de 90 dias ou mais sem comprar, ou a primeira lida) e saídas
    (a última compra + 90 dias, quando passaram 90 dias sem compra). Um intervalo de 90 dias
    ou mais só pode cruzar meses: as compras de cada mês bastam."""
    entradas: list[tuple[str, date]] = []
    saidas: list[date] = []
    passo = timedelta(days=DIAS_ATIVO)
    for codigo, meses in historico.items():
        anterior: date | None = None
        for inicio in sorted(meses):
            m = meses[inicio]
            if anterior is None or (m.primeiro - anterior).days >= DIAS_ATIVO:
                if anterior is not None:
                    saidas.append(anterior + passo)
                entradas.append((codigo, m.primeiro))
            anterior = m.ultimo
        if anterior is not None and (ref - anterior).days >= DIAS_ATIVO:
            saidas.append(anterior + passo)
    return Eventos(entradas=entradas, saidas=saidas)


def meses_validos(inicio: date | None, ref: date) -> list[date]:
    """Os meses fechados (fim até a referência) que começam 90 dias ou mais depois da
    primeira venda lida: neles se sabe quem entrou e quem saiu."""
    if inicio is None:
        return []
    limite = inicio + timedelta(days=DIAS_ATIVO)
    primeiro = limite if limite.day == 1 else mes_menos(limite.replace(day=1), -1)
    saida: list[date] = []
    m = primeiro
    while ultimo_dia_do_mes(m) <= ref:
        saida.append(m)
        m = mes_menos(m, -1)
    return saida


def fechado(mes: date, ref: date) -> bool:
    return ultimo_dia_do_mes(mes) <= ref


@dataclass(frozen=True)
class Safra:
    mes: date
    clientes: tuple[str, ...]


def safras(ev: Eventos, validos: Sequence[date]) -> list[Safra]:
    """Os clientes que entraram em cada mês válido, do mais antigo para o mais recente."""
    por_mes: dict[date, list[str]] = {}
    ok = set(validos)
    for codigo, dia in ev.entradas:
        m = dia.replace(day=1)
        if m in ok:
            por_mes.setdefault(m, []).append(codigo)
    return [Safra(m, tuple(sorted(por_mes[m]))) for m in sorted(por_mes)]


def _dias(n: int | Decimal) -> Valor:
    return Valor(valor=Decimal(n), unidade="dias")


def _ciclo_texto(ciclo: Decimal) -> str:
    return plural(int(q(ciclo, 0)), "dia", "dias")


def _status_atraso(atraso: Decimal | None) -> Status | None:
    if atraso is None or atraso < ATRASO_ATENCAO:
        return None
    return "critico" if atraso >= ATRASO_CRITICO else "atencao"


def _periodo(meses: Sequence[date], curto: bool) -> str:
    """ "jan a mar" (curto) ou "janeiro a março"; com anos diferentes, com o ano."""
    um_ano = len({m.year for m in meses}) == 1

    def nome(m: date) -> str:
        if curto:
            return MESES_CURTOS[m.month - 1] if um_ano else rotulo_eixo(m)
        return nome_mes(m) if um_ano else mes_ano(m)

    a, b = meses[0], meses[-1]
    return nome(a) if a == b else f"{nome(a)} a {nome(b)}"


def _metades(itens: Sequence[Safra]) -> tuple[list[Safra], list[Safra]]:
    """A metade mais antiga (com a do meio, se ímpar) e a mais recente."""
    n = len(itens) - len(itens) // 2
    return list(itens[:n]), list(itens[n:])


# ---------- os cartões ----------


def cartao_rfv(clientes: Sequence[Cliente], rfv: Mapping[str, Rfv]) -> CartaoRfv:
    total = sum((c.valor for c in clientes), ZERO)
    por_segmento: dict[str, list[Cliente]] = {}
    for c in clientes:
        por_segmento.setdefault(rfv[c.codigo].segmento, []).append(c)
    quadros = Counter((x.fv, x.r) for x in rfv.values())
    segmentos = []
    for s in SEGMENTOS:
        dele = por_segmento.get(s.id, [])
        receita = sum((c.valor for c in dele), ZERO)
        segmentos.append(
            SegmentoRfv(
                id=s.id,
                nome=s.nome,
                estilo=s.estilo,
                clientes=qtd(Decimal(len(dele))),
                receita=Valor(valor=q(receita), unidade="brl", casas=1),
                participacao=pct(receita / total * CEM if total > 0 else ZERO, 0),
                acao=s.acao,
            )
        )
    return CartaoRfv(
        id="matriz-rfv",
        tipo="rfv",
        largura=12,
        titulo="Matriz RFV e o que fazer",
        subtitulo="Recência contra frequência e valor, 12 meses. Clique num quadro para filtrar.",
        explicacao=(
            "Pense numa feira: o freguês que veio ontem, vem toda semana e leva bastante é o "
            "que você não pode perder. Cada cliente ganha uma nota de 1 a 5 em recência (dias "
            "desde a última compra) e em frequência e valor (pedidos e compras de 12 meses), "
            "pela posição entre todos: os 20% melhores levam 5. As linhas são frequência e "
            "valor; as colunas, a recência; cada quadro cai num segmento com a sua ação. Os "
            "tons de azul vão bem, laranja e vermelho estão esfriando e cinza já pararam: "
            "preocupe-se quando Em risco e Não posso perdê-los crescem."
        ),
        cabecalho="vgx",
        eixos=EixosRfv(
            linhas="Frequência e valor",
            colunas="Recência",
            inicio="compraram há mais tempo",
            fim="compraram há pouco",
        ),
        segmentos=segmentos,
        grade=[
            [
                QuadroRfv(segmento=GRADE[5 - fv][r - 1], clientes=qtd(Decimal(quadros[(fv, r)])))
                for r in range(1, 6)
            ]
            for fv in range(5, 0, -1)
        ],
        rotulo_limpar="Limpar seleção",
    )


def _celula_cliente(c: Cliente) -> Celula:
    return Celula(valor=c.nome, sub=c.cidade, ordem=c.nome)


def _celula_vendedor(c: Cliente) -> Celula:
    if c.vendedor is None:
        return Celula(valor="—", tom="apagado", ordem="")
    return Celula(valor=c.vendedor, ordem=c.vendedor)


def _busca(c: Cliente) -> str:
    return " ".join(x for x in (c.nome, c.cidade) if x)


def _chaves(c: Cliente, **outras: str) -> dict[str, str]:
    chaves = dict(outras)
    if c.vendedor is not None:
        chaves["vendedor"] = slug(c.vendedor)
    return chaves


def _filtro_vendedor(clientes: Iterable[Cliente]) -> FiltroLista | None:
    nomes = {slug(c.vendedor): c.vendedor for c in clientes if c.vendedor is not None}
    if len(nomes) < 2:
        return None
    return FiltroLista(
        id="vendedor",
        rotulo="Vendedor",
        todos="Todos os vendedores",
        opcoes=[OpcaoFiltro(id=k, rotulo=v) for k, v in sorted(nomes.items(), key=lambda x: x[1])],
    )


def _filtros(*filtros: FiltroLista | None) -> list[FiltroLista] | None:
    validos = [f for f in filtros if f is not None]
    return validos or None


FILTRO_SEGMENTO = FiltroLista(
    id="segmento",
    rotulo="Segmento",
    todos="Todos os segmentos",
    # na ordem da matriz; o clique num quadro da Matriz RFV escolhe este filtro
    opcoes=[OpcaoFiltro(id=s.id, rotulo=s.nome) for s in SEGMENTOS],
)


def ordem_da_lista(clientes: Sequence[Cliente]) -> list[Cliente]:
    """Da maior venda em 12 meses para a menor (o empate pelo nome e pelo código)."""
    return sorted(clientes, key=lambda c: (-c.valor, c.nome, c.codigo))


def _celula_sem_comprar(c: Cliente, ref: date) -> Celula:
    ciclo = c.ciclo
    return Celula(
        valor=_dias(c.dias_sem(ref)),
        sub=f"ciclo de {_ciclo_texto(ciclo)}" if ciclo else "menos de 3 compras",
        fundo=_status_atraso(c.atraso(ref)),
        ordem=float(c.dias_sem(ref)),
    )


def _celula_margem(c: Cliente) -> Celula:
    m = c.margem
    if m is None:
        return Celula(valor="—", tom="apagado", ordem=SEM_ORDEM)
    return Celula(valor=pct(m), ordem=cru(m))


COLUNAS_SEGMENTO = [
    ColunaLista(rotulo="Cliente", alinhar="esquerda", ordenavel=True),
    ColunaLista(rotulo="Segmento", alinhar="esquerda", ocultar_no_celular=True, ordenavel=True),
    ColunaLista(rotulo="Vendas 12 meses", ordenavel=True),
    ColunaLista(rotulo="Margem", ocultar_no_celular=True, ordenavel=True),
    ColunaLista(rotulo="Sem comprar", ocultar_no_celular=True, ordenavel=True),
    ColunaLista(rotulo="O que fazer", alinhar="esquerda", ordenavel=True),
    ColunaLista(rotulo="Vendedor", alinhar="esquerda", ocultar_no_celular=True, ordenavel=True),
]


def lista_segmentos_completa(
    clientes: Sequence[Cliente], rfv: Mapping[str, Rfv], ref: date
) -> CartaoLista:
    """A lista com todos os clientes da análise (a rota de linhas pagina esta); no painel vai
    `lista_segmentos`, só com a primeira página."""
    linhas = []
    for c in ordem_da_lista(clientes):
        s = POR_ID[rfv[c.codigo].segmento]
        linhas.append(
            LinhaLista(
                id=c.codigo,
                celulas=[
                    _celula_cliente(c),
                    Celula(valor=s.nome, amostra=s.estilo, ordem=float(SEGMENTOS.index(s))),
                    Celula(valor=brl(c.valor), ordem=cru(c.valor)),
                    _celula_margem(c),
                    _celula_sem_comprar(c, ref),
                    Celula(valor=s.curta, ordem=s.curta),
                    _celula_vendedor(c),
                ],
                chaves=_chaves(c, segmento=s.id),
                busca=_busca(c),
            )
        )
    totais = Counter(x.segmento for x in rfv.values())
    return CartaoLista(
        id="clientes-segmento",
        tipo="lista",
        largura=12,
        titulo="Clientes por segmento",
        subtitulo="Do que mais comprou em 12 meses para o que menos comprou, com o que fazer.",
        explicacao=(
            "Pense numa agenda de visitas: cada cliente com o seu segmento e o que fazer com "
            "ele. O segmento e a ação vêm da Matriz RFV; o vendedor é o do cadastro do cliente "
            "(vazio, o da última venda). Sem comprar fica laranja a partir de 2 vezes o ciclo "
            "normal do cliente e vermelho a partir de 3 vezes. Comece pelos clientes grandes em "
            "laranja ou vermelho."
        ),
        cabecalho="vgx",
        colunas=COLUNAS_SEGMENTO,
        linhas=linhas,
        ordenacao=OrdenacaoLista(coluna=2, direcao="desc"),
        paginada=PaginadaLista(por_pagina=POR_PAGINA),
        busca=BuscaLista(rotulo="Buscar cliente ou cidade"),
        filtros=_filtros(FILTRO_SEGMENTO, _filtro_vendedor(clientes)),
        rotulo_total="clientes",
        total=len(clientes),
        segmento=SegmentoLista(
            chave="segmento",
            cartao="matriz-rfv",
            totais={s.id: totais[s.id] for s in SEGMENTOS},
        ),
        vazio="Nenhum cliente com esses filtros.",
    )


def lista_segmentos(clientes: Sequence[Cliente], rfv: Mapping[str, Rfv], ref: date) -> CartaoLista:
    """O cartão do painel: a primeira página, da maior venda para a menor."""
    return com_primeira_pagina(lista_segmentos_completa(clientes, rfv, ref))


def _doze_meses(ref: date) -> list[date]:
    """Os 12 meses até o da referência (o dela por último)."""
    atual = ref.replace(day=1)
    return [mes_menos(atual, k) for k in range(MESES_GRAFICO - 1, -1, -1)]


def abertura_sem_comprar(
    c: Cliente, s: Segmento, meses: Mapping[date, MesCliente], ref: date
) -> AberturaLista:
    media = c.compra_mensal
    ciclo = c.ciclo
    atraso = c.atraso(ref)
    grupos = []
    for m in _doze_meses(ref):
        valor = meses[m].valor if m in meses else ZERO
        titulo = mes_ano(m)
        if m == ref.replace(day=1) and mes_parcial(ref):
            titulo += f" (até {ref:%d/%m})"
        grupos.append(
            GrupoBarras(
                rotulo=rotulo_eixo(m),
                titulo=titulo,
                barras=[
                    Barra(
                        nome="Compras",
                        valor=q(valor),
                        # sem vermelho em barra contra a referência (padrão M3.8)
                        estilo="atencao" if valor < media / 2 else "serie",
                    )
                ],
            )
        )
    partes = [p for p in (c.cidade, c.vendedor and f"vendedor {c.vendedor}") if p]
    if ciclo:
        partes.append(f"compra a cada {_ciclo_texto(ciclo)}")
    if mes_parcial(ref):
        partes.append(f"{nome_mes(ref)} até {ref:%d/%m}")
    numeros = [
        ItemValor(
            rotulo="Última compra",
            valor=_dias(c.dias_sem(ref)),
            contexto=(
                f"{numero(atraso, 1)} vezes o ciclo de {_ciclo_texto(ciclo)}"
                if atraso is not None and ciclo
                else None
            ),
            status=_status_atraso(atraso),
        ),
        ItemValor(
            rotulo="Compra média por mês",
            valor=brl(media),
            contexto=(
                "nos últimos 12 meses"
                if c.meses_ativos == MESES_GRAFICO
                else "no mês em que comprou"
                if c.meses_ativos == 1
                else f"nos {c.meses_ativos} meses em que comprou"
            ),
        ),
    ]
    if (margem := c.margem) is not None:
        numeros.append(
            ItemValor(
                rotulo="Margem",
                valor=pct(margem),
                contexto=f"compra principalmente {c.linha.lower()}" if c.linha else None,
            )
        )
    return AberturaLista(
        titulo=f"{c.nome}: compras mês a mês",
        subtitulo=" · ".join(partes) or None,
        # só o que está desenhado
        legenda=[
            ItemLegenda(nome="Compras do mês", marca="quadrado-escuro"),
            *(
                [ItemLegenda(nome="Abaixo de meia média", marca="quadrado-atencao")]
                if any(b.estilo == "atencao" for g in grupos for b in g.barras)
                else []
            ),
            ItemLegenda(nome="Compra média por mês", marca="media"),
        ],
        grafico=GraficoBarras(
            tipo="barras",
            unidade="brl",
            grupos=grupos,
            referencias=[
                ReferenciaBarras(nome="Compra média por mês", valor=q(media, 0), estilo="media")
            ],
        ),
        numeros=numeros,
        acao=[
            Trecho(texto="O que fazer: "),
            Trecho(texto=s.acao, destaque=True),
            Trecho(texto=f" (segmento {s.nome})."),
        ],
    )


COLUNAS_SEM_COMPRAR = [
    ColunaLista(rotulo="Cliente", alinhar="esquerda", ordenavel=True),
    ColunaLista(rotulo="Sem comprar", ordenavel=True),
    ColunaLista(rotulo="Atraso no ciclo", ordenavel=True),
    ColunaLista(rotulo="Média por mês", ocultar_no_celular=True, ordenavel=True),
    ColunaLista(rotulo="O que fazer", alinhar="esquerda", ocultar_no_celular=True, ordenavel=True),
    ColunaLista(rotulo="Vendedor", alinhar="esquerda", ocultar_no_celular=True, ordenavel=True),
]


def atrasados(clientes: Sequence[Cliente], ref: date) -> list[Cliente]:
    """Com ciclo, sem comprar há 2× o ciclo ou mais e ainda ativos: ligar hoje (3× ou mais)
    primeiro, depois a maior compra média."""
    saida = [
        c
        for c in clientes
        if (a := c.atraso(ref)) is not None and a >= ATRASO_ATENCAO and c.dias_sem(ref) < DIAS_ATIVO
    ]

    def hoje(c: Cliente) -> bool:
        a = c.atraso(ref)
        return a is not None and a >= ATRASO_CRITICO

    return sorted(saida, key=lambda c: (not hoje(c), -c.compra_mensal, c.nome))


def lista_sem_comprar(
    clientes: Sequence[Cliente],
    rfv: Mapping[str, Rfv],
    historico: Mapping[str, Mapping[date, MesCliente]],
    ref: date,
) -> CartaoLista:
    linhas = []
    lista = atrasados(clientes, ref)
    n_hoje = 0
    for c in lista:
        atraso = c.atraso(ref) or ZERO
        hoje = atraso >= ATRASO_CRITICO
        n_hoje += hoje
        s = POR_ID[rfv[c.codigo].segmento]
        linhas.append(
            LinhaLista(
                id=c.codigo,
                celulas=[
                    _celula_cliente(c),
                    Celula(
                        valor=_dias(c.dias_sem(ref)),
                        sub=f"ciclo de {_ciclo_texto(c.ciclo or ZERO)}",
                        ordem=float(c.dias_sem(ref)),
                    ),
                    Celula(
                        valor=Valor(valor=q(atraso, 1), unidade="vezes", casas=1),
                        fundo=_status_atraso(atraso),
                        ordem=cru(atraso),
                    ),
                    Celula(valor=brl(c.compra_mensal), ordem=cru(c.compra_mensal)),
                    Celula(
                        pill=PillComRotulo(status="critico", rotulo="Ligar hoje")
                        if hoje
                        else PillComRotulo(status="atencao", rotulo="Esta semana"),
                        ordem=0 if hoje else 1,
                    ),
                    _celula_vendedor(c),
                ],
                chaves=_chaves(c, prioridade="hoje" if hoje else "semana"),
                busca=_busca(c),
                abre=abertura_sem_comprar(c, s, historico.get(c.codigo, {}), ref),
            )
        )
    # a leitura (era a chamada): na nota, porque a lista não tem rodapé
    nota = None
    if lista:
        n = len(lista)
        soma = sum((c.compra_mensal for c in lista), ZERO)
        nota = (
            f"{plural(n, 'cliente', 'clientes')} que "
            f"{'comprava' if n == 1 else 'compravam'} {moeda(soma)} por mês "
            f"{'está parado' if n == 1 else 'estão parados'} há 2 vezes o próprio ciclo ou mais."
        )
        if n_hoje:
            nota += (
                " Ele pede ligação hoje."
                if n == 1
                else f" {numero(Decimal(n_hoje))} {'pede' if n_hoje == 1 else 'pedem'} "
                "ligação hoje."
            )
    return CartaoLista(
        id="sem-comprar",
        tipo="lista",
        largura=12,
        titulo="Clientes sem comprar",
        subtitulo="Passaram de 2 vezes o ciclo e têm menos de 90 dias parados. Clique para abrir.",
        explicacao=(
            "Pense no cliente que passava toda semana e sumiu há um mês: ainda dá tempo de "
            "ligar. O ciclo é a média de dias entre as compras do cliente em 12 meses (só com 3 "
            "compras ou mais). Laranja: parado há 2 vezes o ciclo ou mais, ligar nesta semana; "
            "vermelho: 3 vezes ou mais, ligar hoje. O sinal do cartão fica crítico com alguém "
            "para ligar hoje; com 90 dias parado, o cliente sai da carteira ativa."
        ),
        cabecalho="vgx",
        status=("critico" if n_hoje else "atencao") if lista else None,
        colunas=COLUNAS_SEM_COMPRAR,
        linhas=linhas,
        limite=LIMITE_LISTA,
        busca=BuscaLista(rotulo="Buscar cliente ou cidade"),
        filtros=_filtros(
            FiltroLista(
                id="prioridade",
                rotulo="O que fazer",
                todos="Ligar hoje e esta semana",
                opcoes=[
                    OpcaoFiltro(id="hoje", rotulo="Ligar hoje"),
                    OpcaoFiltro(id="semana", rotulo="Esta semana"),
                ],
            ),
            _filtro_vendedor(lista),
        ),
        rotulo_total="clientes",
        nota=nota,
        vazio="Nenhum cliente atrasado com esses filtros.",
    )


def cartao_entra_sai(ev: Eventos, validos: Sequence[date]) -> CartaoGraficos | None:
    meses = list(validos[-MESES_GRAFICO:])
    if len(meses) < 2:
        return None
    entraram = Counter(dia.replace(day=1) for _, dia in ev.entradas)
    sairam = Counter(dia.replace(day=1) for dia in ev.saidas)
    pontos = [
        PontoEntraSai(
            rotulo=rotulo_eixo(m),
            titulo=mes_ano(m),
            entraram=Decimal(entraram[m]),
            sairam=Decimal(sairam[m]),
            saldo=Decimal(entraram[m] - sairam[m]),
        )
        for m in meses
    ]
    # a leitura (era a chamada) vai no rodapé; o status, só no sinal do cartão
    rodape = None
    status: Status | None = None
    if pontos[-1].saldo < 0:
        inicio = len(pontos) - 1
        while inicio > 0 and pontos[inicio - 1].saldo < 0:
            inicio -= 1
        ultimo = pontos[-1]
        rodape = [
            Trecho(texto=f"Em {nome_mes(meses[-1])} saíram {numero(ultimo.sairam)} e entraram "),
            Trecho(texto=f"{numero(ultimo.entraram)}: "),
            Trecho(texto=f"saldo de −{numero(-ultimo.saldo)}", destaque=True),
            Trecho(texto="."),
        ]
        if inicio < len(pontos) - 1:
            rodape = [
                Trecho(texto=f"Desde {nome_mes(meses[inicio])} "),
                Trecho(texto="saem mais clientes do que entram", destaque=True),
                Trecho(
                    texto=(
                        f". Em {nome_mes(meses[-1])} saíram {numero(ultimo.sairam)} e entraram "
                        f"{numero(ultimo.entraram)}: saldo de −{numero(-ultimo.saldo)}."
                    )
                ),
            ]
        status = "critico" if len(pontos) - inicio >= 3 else "atencao"
    return CartaoGraficos(
        id="entraram-sairam",
        tipo="graficos",
        largura=7,
        titulo=f"Entraram e saíram, {len(meses)} meses",
        subtitulo="Entrou: comprou após 90 dias ou mais parado. Saiu: completou 90 dias parado.",
        explicacao=(
            "Pense numa porta giratória: uns clientes entram, outros saem. Azul é quem entrou "
            "no mês (comprou depois de 90 dias ou mais sem comprar: novo ou de volta); laranja "
            "é quem completou 90 dias sem comprar. A linha é o saldo, entraram menos saíram. "
            "Preocupe-se quando o saldo fica abaixo de zero mês após mês: o sinal do cartão "
            "fica em atenção com saldo negativo no último mês e crítico com 3 meses seguidos."
        ),
        cabecalho="vgx",
        status=status,
        legenda=[
            ItemLegenda(nome="Entraram", marca="quadrado-azul"),
            ItemLegenda(nome="Saíram", marca="quadrado-laranja"),
            ItemLegenda(nome="Saldo do mês", marca="linha"),
        ],
        graficos=[
            GraficoCartao(
                grafico=GraficoEntraSai(
                    tipo="entra-sai",
                    unidade="qtd",
                    nomes=NomesEntraSai(entraram="Entraram", sairam="Saíram", saldo="Saldo"),
                    pontos=pontos,
                )
            )
        ],
        rodape=rodape,
        nota=(
            "O sistema guarda 13 meses de vendas: um cliente que volta depois de 90 dias "
            "parado conta como entrada, como o novo."
        ),
    )


def cartao_inatividade(clientes: Sequence[Cliente], ref: date) -> CartaoBarrasHorizontais | None:
    if not any(c.dias_sem(ref) > 30 for c in clientes):
        return None
    itens = []
    parados = ZERO
    for nome, de, ate, status in FAIXAS_INATIVIDADE:
        da_faixa = [
            c for c in clientes if de <= c.dias_sem(ref) and (ate is None or c.dias_sem(ref) <= ate)
        ]
        soma = sum((c.compra_mensal for c in da_faixa), ZERO)
        if ate is not None and ate <= DIAS_ATIVO:
            parados += soma
        itens.append(
            BarraHorizontal(
                rotulo=nome,
                sub=plural(len(da_faixa), "cliente", "clientes"),
                valor=q(soma),
                status=status,
            )
        )
    em_dia = sum(1 for c in clientes if c.dias_sem(ref) <= 30)
    # a leitura (era a chamada) na nota, porque o tipo não tem rodapé
    nota = (
        f"Até 30 dias sem comprar: {plural(em_dia, 'cliente', 'clientes')}, comprando normalmente."
    )
    if parados > 0:
        nota = (
            f"{moeda(parados)} por mês estão em clientes parados de 31 a 90 dias, que ainda não "
            f"saíram da carteira: é onde a ligação rende mais. {nota}"
        )
    # a legenda só com o que está desenhado
    marcas: tuple[tuple[str, MarcaLegenda, Status | None], ...] = (
        ("Ainda na carteira", "quadrado-atencao", "atencao"),
        ("Já saíram", "quadrado-escuro", None),
    )
    legenda = [
        ItemLegenda(nome=nome, marca=marca)
        for nome, marca, status in marcas
        if any(i.status == status and i.valor > 0 for i in itens)
    ]
    return CartaoBarrasHorizontais(
        id="inatividade",
        tipo="barras-horizontais",
        largura=5,
        titulo="Tempo sem comprar",
        subtitulo="Clientes por tempo sem comprar e quanto compravam por mês",
        explicacao=(
            "Pense num amigo que some: quanto mais tempo sem notícia, mais difícil retomar o "
            "contato. Cada barra soma quanto os clientes da faixa compravam por mês quando "
            "estavam ativos. Laranja: parados de 31 a 90 dias, ainda na carteira, onde a "
            "ligação rende mais; cinza escuro: mais de 90 dias, já saíram. Preocupe-se quando "
            "as barras laranja crescem."
        ),
        cabecalho="vgx",
        legenda=legenda or None,
        escala=Escala(unidade="brl"),
        itens=itens,
        nota=nota,
    )


@dataclass(frozen=True)
class LinhaSafra:
    safra: Safra
    # idade (1 a 8) → % que comprou no mês; só as idades com o mês fechado
    retencao: dict[int, Decimal]


def retencao_safras(
    lista: Sequence[Safra], historico: Mapping[str, Mapping[date, MesCliente]], ref: date
) -> list[LinhaSafra]:
    """As últimas 8 safras com o mês seguinte fechado."""
    saida = []
    for s in lista:
        if not s.clientes or not fechado(mes_menos(s.mes, -1), ref):
            continue
        ret: dict[int, Decimal] = {}
        for k in range(1, IDADES + 1):
            mes = mes_menos(s.mes, -k)
            if not fechado(mes, ref):
                break
            compraram = sum(1 for c in s.clientes if mes in historico.get(c, {}))
            ret[k] = Decimal(compraram) / len(s.clientes) * CEM
        saida.append(LinhaSafra(s, ret))
    return saida[-SAFRAS:]


def _fundo_safra(valor: Decimal, media: Decimal) -> Status:
    if valor >= media:
        return "saudavel"
    return "atencao" if valor >= media - TOLERANCIA_SAFRA else "critico"


def tabela_retencao(linhas: Sequence[LinhaSafra]) -> CartaoTabela | None:
    if len(linhas) < 2:
        return None
    idades = max(max(x.retencao, default=0) for x in linhas)
    medias: dict[int, Decimal] = {}
    for k in range(1, idades + 1):
        na_idade = [x.retencao[k] for x in linhas if k in x.retencao]
        if na_idade:
            medias[k] = sum(na_idade, ZERO) / len(na_idade)
    corpo = []
    for x in linhas:
        celulas = [
            Celula(valor=rotulo_eixo(x.safra.mes)),
            Celula(valor=qtd(Decimal(len(x.safra.clientes)))),
        ]
        for k in range(1, idades + 1):
            r = x.retencao.get(k)
            celulas.append(
                Celula() if r is None else Celula(valor=pct(r, 0), fundo=_fundo_safra(r, medias[k]))
            )
        corpo.append(LinhaTabela(celulas=celulas))
    # a legenda só com as cores que aparecem, na ordem azul, laranja, vermelho
    fundos = {c.fundo for x in corpo for c in x.celulas if c.fundo is not None}
    marcas: tuple[tuple[str, MarcaLegenda, Status], ...] = (
        ("Na média ou acima", "quadrado-saudavel", "saudavel"),
        ("Até 4 p.p. abaixo", "quadrado-atencao", "atencao"),
        ("Mais de 4 p.p. abaixo", "quadrado-critico", "critico"),
    )
    return CartaoTabela(
        id="retencao",
        tipo="tabela",
        variante="calor",
        largura=7,
        titulo="Retenção dos clientes novos",
        subtitulo="De cada mês de entrada, quantos compraram de novo 1, 2, 3… meses depois",
        explicacao=(
            "Pense numa turma nova de alunos: quantos voltam no mês seguinte, e no outro. Cada "
            "linha é uma safra, os clientes que entraram num mês (novos ou de volta depois de "
            "90 dias parados); M1 é o mês seguinte, M2 o outro, e assim por diante. Cada quadro "
            "compara a safra com a média das safras na mesma idade: azul na média ou acima, "
            "laranja até 4 pontos abaixo, vermelho mais que isso. Preocupe-se quando as safras "
            "mais recentes ficam vermelhas."
        ),
        cabecalho="vgx",
        legenda=[ItemLegenda(nome=n, marca=m) for n, m, st in marcas if st in fundos] or None,
        colunas=[
            ColunaTabela(rotulo="Safra"),
            ColunaTabela(rotulo="Entraram", ocultar_no_celular=True),
            # no celular, a safra e as 3 primeiras idades
            *(
                ColunaTabela(rotulo=f"M{k}", alinhar="centro", ocultar_no_celular=k > 3)
                for k in range(1, idades + 1)
            ),
        ],
        linhas=corpo,
        rodape=_rodape_retencao(linhas),
        # as safras em sequência
        ordenar=False,
    )


def _rodape_retencao(linhas: Sequence[LinhaSafra]) -> list[Trecho] | None:
    """A leitura: as safras mais recentes contra as mais antigas, em 3 meses."""
    com_m3 = [x for x in linhas if IDADE_ATIVOS in x.retencao]
    if len(com_m3) < 2:
        return None

    def media(xs: Sequence[LinhaSafra]) -> Decimal:
        return sum((x.retencao[IDADE_ATIVOS] for x in xs), ZERO) / len(xs)

    antigas, recentes = _metades([x.safra for x in com_m3])
    a = [x for x in com_m3 if x.safra in antigas]
    b = [x for x in com_m3 if x.safra in recentes]
    ma, mb = q(media(a), 0), q(media(b), 0)
    comparacao = (
        "As safras mais recentes retêm menos"
        if mb < ma
        else "As safras mais recentes retêm mais"
        if mb > ma
        else "As safras mais recentes retêm o mesmo"
    )
    return [
        Trecho(texto=comparacao, destaque=True),
        Trecho(
            texto=(
                f": em 3 meses, {pct_texto(mb, 0)} nas de "
                f"{_periodo([s.mes for s in recentes], curto=False)} contra {pct_texto(ma, 0)} "
                f"nas de {_periodo([s.mes for s in antigas], curto=False)}. Média das safras: "
                f"{pct_texto(media(com_m3), 0)}."
            )
        ),
    ]


def grafico_ativos(
    lista: Sequence[Safra], historico: Mapping[str, Mapping[date, MesCliente]], ref: date
) -> CartaoGraficos | None:
    """% das safras ativas no fim do k-ésimo mês (M3 a M8): as antigas contra as recentes."""
    chegaram = [s for s in lista if s.clientes and fechado(mes_menos(s.mes, -IDADE_ATIVOS), ref)]
    chegaram = chegaram[-SAFRAS:]
    if len(chegaram) < 2:
        return None
    antigas, recentes = _metades(chegaram)
    idades = list(range(IDADE_ATIVOS, IDADES + 1))

    def curva(grupo: Sequence[Safra]) -> list[Decimal | None]:
        valores: list[Decimal | None] = []
        for k in idades:
            total = ativos = 0
            for s in grupo:
                fim = ultimo_dia_do_mes(mes_menos(s.mes, -k))
                if fim > ref:
                    continue
                total += len(s.clientes)
                ativos += sum(
                    1 for c in s.clientes if ativo(ultima_ate(historico.get(c, {}), fim), fim)
                )
            valores.append(q(Decimal(ativos) / total * CEM, 1) if total else None)
        return valores

    def nome(grupo: Sequence[Safra]) -> str:
        meses = [s.mes for s in grupo]
        texto = f"{'Safra' if len(meses) == 1 else 'Safras'} de {_periodo(meses, curto=True)}"
        # a legenda não quebra: até 22 caracteres ("Safras dez-25 a fev-26")
        return texto if len(texto) <= MAX_LEGENDA else texto.replace(" de ", " ", 1)

    a, b = curva(antigas), curva(recentes)
    todos = [v for v in (*a, *b) if v is not None]
    piso = Decimal(min(50, int(min(todos) // 10 * 10)))

    def fim(valores: list[Decimal | None]) -> str | None:
        ultimos = [v for v in valores if v is not None]
        return pct_texto(ultimos[-1], 0) if ultimos else None

    # a leitura (era a chamada) vai no rodapé; o status, só no sinal do cartão
    rodape = None
    if a[0] is not None and b[0] is not None and b[0] < a[0]:
        rodape = [
            Trecho(texto="As safras recentes ficam menos", destaque=True),
            Trecho(
                texto=(
                    f": no {IDADE_ATIVOS}º mês, {pct_texto(b[0], 0)} das de "
                    f"{_periodo([s.mes for s in recentes], curto=False)} seguiam ativas, contra "
                    f"{pct_texto(a[0], 0)} das de "
                    f"{_periodo([s.mes for s in antigas], curto=False)}."
                )
            ),
        ]
    return CartaoGraficos(
        id="retencao",
        tipo="graficos",
        largura=7,
        titulo="Retenção dos clientes novos",
        subtitulo="Dos que entraram, quantos seguem ativos (compra em 90 dias) N meses depois",
        explicacao=(
            "Pense numa turma nova de alunos: quantos ainda frequentam meses depois. Safra é o "
            "mês em que o cliente entrou (novo ou de volta depois de 90 dias parado); cada "
            "ponto é a parte da safra que seguia ativa, com compra nos 90 dias anteriores, N "
            "meses depois. A linha escura são as safras mais antigas; a clara, as mais "
            "recentes. Preocupe-se quando a clara fica abaixo da escura no 3º mês: é quando o "
            "sinal do cartão fica em atenção."
        ),
        cabecalho="vgx",
        status="atencao" if rodape is not None else None,
        legenda=[
            ItemLegenda(nome=nome(antigas), marca="linha"),
            ItemLegenda(nome=nome(recentes), marca="linha-clara"),
        ],
        graficos=[
            GraficoCartao(
                grafico=GraficoLinhas(
                    tipo="linhas",
                    unidade="pct",
                    casas=0,
                    piso=piso,
                    rotulos=[f"M{k}" for k in idades],
                    titulos=[f"{k} meses depois da entrada" for k in idades],
                    series=[
                        SerieLinha(
                            nome=nome(antigas), valores=a, estilo="principal", rotulo_fim=fim(a)
                        ),
                        SerieLinha(
                            nome=nome(recentes),
                            valores=b,
                            estilo="secundaria",
                            rotulo_fim=fim(b),
                        ),
                    ],
                )
            )
        ],
        rodape=rodape,
    )


def cartao_cidades(clientes: Sequence[Cliente]) -> CartaoFaixas | None:
    recente: dict[str, Decimal] = {}
    antes: dict[str, Decimal] = {}
    nomes: dict[str, str] = {}
    sem_cidade = ZERO
    for c in clientes:
        if c.cidade is None:
            sem_cidade += c.valor3
            continue
        k = slug(c.cidade)
        nomes.setdefault(k, c.cidade)
        recente[k] = recente.get(k, ZERO) + c.valor3
        antes[k] = antes.get(k, ZERO) + c.valor3_antes
    t_rec, t_ant = sum(recente.values(), ZERO), sum(antes.values(), ZERO)
    if len(nomes) < 2 or t_rec <= 0:
        return None

    def par(rec: Decimal, ant: Decimal) -> tuple[Decimal, Decimal]:
        return (q(ant / t_ant * CEM if t_ant > 0 else ZERO, 1), q(rec / t_rec * CEM, 1))

    # todas, da maior venda recente para a menor: o front mostra as `LIMITE_LISTA` primeiras
    ordem = sorted(nomes, key=lambda k: (-recente[k], nomes[k]))
    linhas = [LinhaFaixa(rotulo=nomes[k], valores=par(recente[k], antes[k])) for k in ordem]
    return CartaoFaixas(
        id="presenca-cidade",
        tipo="faixas",
        largura=5,
        titulo="Presença por cidade",
        subtitulo="Participação de cada cidade nas vendas: últimos 3 meses contra os 3 anteriores",
        explicacao=(
            "Pense num mapa com alfinetes: onde estão as vendas da empresa. Cada cidade tem duas "
            "barras, a participação nas vendas dos 3 meses anteriores e a dos últimos 3 meses, "
            "pelo endereço do cadastro do cliente. Compara só as vendas da própria empresa, não "
            "o mercado da cidade. Preocupe-se quando uma cidade grande perde espaço de um "
            "trimestre para o outro."
        ),
        cabecalho="vgx",
        series=("3 meses anteriores", "Últimos 3 meses"),
        escala=Escala(unidade="pct", casas=1),
        linhas=linhas,
        limite=LIMITE_LISTA,
        nota=(
            f"{moeda(sem_cidade)} das vendas dos últimos 3 meses são de clientes sem cidade "
            "no cadastro e ficam fora da conta."
            if sem_cidade > 0
            else None
        ),
    )


@dataclass(frozen=True)
class ClienteAbc:
    c: Cliente
    classe: str
    # venda acumulada até este cliente, em % do total
    acumulado: Decimal


def _fila(valores: Iterable[tuple[str, Decimal]]) -> list[tuple[str, Decimal, str, Decimal]]:
    """(código, valor, curva, acumulado) do que mais comprou ao que menos comprou; vazia com
    menos de 3 clientes com venda."""
    validos = sorted(((k, v) for k, v in valores if v > 0), key=lambda x: (-x[1], x[0]))
    total = sum((v for _, v in validos), ZERO)
    if len(validos) < 3 or total <= 0:
        return []
    saida = []
    antes = ZERO
    for k, v in validos:
        # a classe é a do ponto em que o cliente começa: o que cruza 70% ainda é A
        classe = "A" if antes < LIMITE_A else "B" if antes < LIMITE_B else "C"
        antes += v / total * CEM
        saida.append((k, v, classe, antes))
    return saida


def curva_abc(clientes: Sequence[Cliente]) -> list[ClienteAbc] | None:
    por_codigo = {c.codigo: c for c in clientes}
    fila = _fila((c.codigo, c.valor) for c in clientes)
    if not fila:
        return None
    return [ClienteAbc(c=por_codigo[k], classe=x, acumulado=a) for k, _, x, a in fila]


def curva_antes(d: DadosCarteira) -> dict[str, str] | None:
    """A curva de cada cliente nos 12 meses terminados 3 meses antes. None sem a venda lida
    desde o começo dessa janela (aí todo cliente pareceria novo) ou com menos de 3 clientes."""
    inicio = um_ano_antes(menos_meses(d.ref, 3))
    if d.inicio is None or d.inicio > inicio + timedelta(days=1):
        return None
    fila = _fila(d.valor_antes.items())
    return {k: x for k, _, x, _ in fila} or None


def _mudou(letra: str, agora: set[str], antes: Mapping[str, str] | None) -> str | None:
    """ "9 entraram e 5 saíram em 3 meses"; None sem a curva de antes ou sem mudança."""
    if antes is None:
        return None
    eram = {k for k, x in antes.items() if x == letra}
    entraram, sairam = len(agora - eram), len(eram - agora)
    partes = []
    if entraram:
        partes.append(f"{numero(Decimal(entraram))} {'entrou' if entraram == 1 else 'entraram'}")
    if sairam:
        partes.append(f"{numero(Decimal(sairam))} {'saiu' if sairam == 1 else 'saíram'}")
    return f"{' e '.join(partes)} em 3 meses" if partes else None


# as curvas sem cor de status (padrão M3.8: sem borda colorida; curva não é saúde)
_CLASSES: Mapping[str, tuple[str, str | None]] = {
    "A": ("Proteger", None),
    "B": ("Desenvolver", "Dá para subir para A com mix e frequência."),
    "C": ("Custo baixo", "Televendas e pedido mínimo."),
}
# os N primeiros clientes, marcados no Pareto (com mais de 2N clientes)
DESTAQUE_PARETO = 10


def _clientes(n: int) -> str:
    return plural(n, "cliente", "clientes")


def _pct_int(v: Decimal) -> str:
    return f"{numero(q(v, 0))}%"


def cartao_curva(
    curva: Sequence[ClienteAbc], antes: Mapping[str, str] | None = None
) -> CartaoClAbc:
    """O cartão no padrão `cl-abc` (o mesmo da curva dos itens, em Clientes). `antes`: a curva
    de cada cliente 3 meses antes (o "mudou"); None sem ela."""
    n = len(curva)
    total = sum((i.c.valor for i in curva), ZERO)
    letras = [x for x in _CLASSES if any(i.classe == x for i in curva)]
    por = {x: [i for i in curva if i.classe == x] for x in letras}

    def margem(itens: Iterable[ClienteAbc]) -> Decimal:
        return sum((i.c.valor - i.c.custo for i in itens if i.c.custo is not None), ZERO)

    def inteiros(valores: list[Decimal]) -> dict[str, int]:
        return dict(zip(letras, (int(v) for v in inteiros_que_somam_cem(valores)), strict=True))

    margens = [max(margem(por[x]), ZERO) for x in letras]
    com_custo = any(i.c.custo is not None for i in curva) and sum(margens, ZERO) > 0
    pct_itens = inteiros([Decimal(len(por[x])) for x in letras])
    pct_receita = inteiros([sum((i.c.valor for i in por[x]), ZERO) for x in letras])
    pct_margem = inteiros(margens) if com_custo else None

    classes = []
    for x in letras:
        dela = por[x]
        k = len(dela)
        acao, fim = _CLASSES[x]
        valor = sum((i.c.valor for i in dela), ZERO)
        texto = f"Compram {moeda_mil(valor / k / MESES_GRAFICO)} por mês"
        ciclos = [ciclo for i in dela if (ciclo := i.c.ciclo) is not None]
        if ciclos:
            texto += f", a cada {_ciclo_texto(mediana(ciclos))}"
        if fim is None:
            venda_custos = sum((i.c.valor for i in dela if i.c.custo is not None), ZERO)
            if com_custo and venda_custos > 0:
                texto += f", com margem de {pct_texto(margem(dela) / venda_custos * CEM)}"
            texto += "."
        else:
            texto += f". {fim}"
        classes.append(
            ClasseAbcCl(
                id=x,
                nome=f"Curva {x}",
                acao=acao,
                itens=k,
                rotulo_itens=_clientes(k),
                pct_itens=pct_itens[x],
                pct_receita=pct_receita[x],
                pct_margem=None if pct_margem is None else pct_margem[x],
                texto=texto,
                mudou=_mudou(x, {i.c.codigo for i in dela}, antes),
                zona=f"{x} · {_clientes(k)}",
                # a Carteira não tem a lista da curva: o front não mostra o link
                link="Ver o cliente" if k == 1 else f"Ver os {numero(Decimal(k))} clientes",
            )
        )
    linhas = [
        LinhaAbc(id="itens", rotulo="Clientes", total=_clientes(n)),
        LinhaAbc(id="receita", rotulo="Receita", total=moeda(total)),
    ]
    if pct_margem is not None:
        linhas.append(LinhaAbc(id="margem", rotulo="Margem bruta", total=moeda(margem(curva))))

    primeira = letras[0]
    leitura_peso = [
        Trecho(
            texto=f"{pct_itens[primeira]}% dos clientes fazem {pct_receita[primeira]}% da receita",
            destaque=True,
        ),
        Trecho(texto=f" e {pct_margem[primeira]}% da margem." if pct_margem is not None else "."),
    ]
    if "C" in letras:
        leitura_peso.append(
            Trecho(
                texto=f" A curva C tem {pct_itens['C']}% dos clientes e faz "
                f"{pct_receita['C']}% da receita."
            )
        )
    leitura_itens: list[Trecho] = []
    destaque: MarcaPareto | None = None
    if n > 2 * DESTAQUE_PARETO:
        topo = _pct_int(curva[DESTAQUE_PARETO - 1].acumulado)
        destaque = MarcaPareto(apos=DESTAQUE_PARETO, rotulo=f"{DESTAQUE_PARETO} primeiros: {topo}")
        leitura_itens.append(
            Trecho(
                texto=f"Os {DESTAQUE_PARETO} primeiros clientes fazem {topo} da receita.",
                destaque=True,
            )
        )
    if "C" in letras:
        da_c = por["C"]
        receita_c = sum((i.c.valor for i in da_c), ZERO)
        texto = f" Os {numero(Decimal(len(da_c)))} da curva C, somados, fazem {pct_receita['C']}%"
        primeiro = curva[0].c
        if receita_c < primeiro.valor:
            texto += f": menos que o 1º cliente sozinho ({primeiro.nome}, {moeda(primeiro.valor)})."
        else:
            texto += " da receita."
        leitura_itens.append(Trecho(texto=texto if leitura_itens else texto.lstrip()))

    cortes: list[MarcaPareto] = []
    contados = 0
    for x in letras[:-1]:
        contados += len(por[x])
        cortes.append(MarcaPareto(apos=contados, rotulo=_pct_int(curva[contados - 1].acumulado)))
    return CartaoClAbc(
        id="curva-abc-clientes",
        tipo="cl-abc",
        largura=12,
        titulo="Curva ABC de clientes",
        explicacao_simples=(
            "Pense numa loja em que poucos fregueses fazem a maior parte do caixa. Os clientes "
            "vão do que mais comprou ao que menos comprou: os primeiros (a curva A, em cinza "
            "escuro) são poucos e fazem quase toda a receita. Os últimos (a curva C, em cinza "
            "claro) são muitos e compram pouco. As faixas mostram como a fatia de cada curva "
            "muda quando se olha para a quantidade de clientes, para a receita e para a margem."
        ),
        explicacao=(
            f"Os clientes que compraram nos últimos {MESES_GRAFICO} meses, ordenados pela "
            f"receita. A curva A são os primeiros, até somarem {numero(LIMITE_A)}% da receita; "
            f"a B, os que levam de {numero(LIMITE_A)}% a {numero(LIMITE_B)}%; a C, o resto. "
            + (
                "A margem é a margem bruta das vendas de cada cliente. "
                if pct_margem is not None
                else "Sem o custo das vendas na fonte, a margem não aparece. "
            )
            + "Preocupe-se quando a curva A fica muito pequena: perder um cliente grande pesa "
            "demais."
        ),
        regra="Sem status: é a composição da receita da carteira.",
        classes=classes,
        linhas=linhas,
        blocos=BlocosAbc(
            peso=BlocoAbc(
                titulo="Quanto cada curva pesa",
                apoio=f"últimos {MESES_GRAFICO} meses",
                leitura=leitura_peso,
            ),
            itens=BlocoAbc(
                titulo="Cada cliente, do que mais compra ao que menos compra",
                apoio=f"{_clientes(n)} · linha: receita acumulada",
                leitura=leitura_itens,
            ),
        ),
        pareto=Pareto(
            nomes=[i.c.nome for i in curva],
            receitas=[q(i.c.valor, 0) for i in curva],
            acumulado=[q(i.acumulado, 1) for i in curva],
            classes=[i.classe for i in curva],
            cortes=cortes,
            destaque=destaque,
        ),
        rotulos=RotulosAbc(
            itens="Clientes",
            receita="Receita",
            margem="Margem",
            acumulado="Receita acumulada",
            receita_item=f"Receita {MESES_GRAFICO} meses",
        ),
    )


COLUNAS_DEVOLUCOES = [
    ColunaLista(rotulo="Cliente", alinhar="esquerda", ordenavel=True),
    ColunaLista(rotulo="Devolvido", ordenavel=True),
    ColunaLista(rotulo="% das compras", ordenavel=True),
    ColunaLista(rotulo="Devoluções", ocultar_no_celular=True, ordenavel=True),
    ColunaLista(
        rotulo="Motivo principal", alinhar="esquerda", ocultar_no_celular=True, ordenavel=True
    ),
    ColunaLista(rotulo="Vendedor", alinhar="esquerda", ocultar_no_celular=True, ordenavel=True),
]
SEM_MOTIVO = "Sem motivo"


def status_devolucao(p: Decimal | None) -> Status | None:
    if p is None or p < DEVOLUCAO_ATENCAO:
        return None
    return "critico" if p >= DEVOLUCAO_CRITICO else "atencao"


def lista_devolucoes(
    devolucoes: Sequence[Devolucao], clientes: Mapping[str, Cliente], total3: Decimal
) -> CartaoLista:
    com_cliente = sorted(
        (d for d in devolucoes if d.cliente is not None and d.valor > 0),
        key=lambda d: (-d.valor, d.cliente or ""),
    )
    mostradas = com_cliente[:MAX_DEVOLUCOES]
    linhas = []
    motivos: dict[str, str] = {}
    vendedores: list[Cliente] = []
    for d in mostradas:
        codigo = d.cliente or ""
        c = clientes.get(codigo)
        motivo = rotulo(d.motivo) if d.motivo else SEM_MOTIVO
        motivos[slug(motivo)] = motivo
        compras = c.valor3 if c is not None else ZERO
        p = d.valor / compras * CEM if compras > 0 else None
        if c is not None:
            vendedores.append(c)
        n_docs = max(d.documentos, 1)
        linhas.append(
            LinhaLista(
                id=codigo,
                celulas=[
                    _celula_cliente(c) if c else Celula(valor=f"Cliente {codigo}", ordem=codigo),
                    Celula(valor=brl(d.valor), ordem=cru(d.valor)),
                    Celula(valor="—", tom="apagado", ordem=SEM_ORDEM)
                    if p is None
                    else Celula(valor=pct(p), fundo=status_devolucao(p), ordem=cru(p)),
                    Celula(valor=qtd(Decimal(n_docs)), ordem=float(n_docs)),
                    Celula(valor=motivo, ordem=motivo),
                    _celula_vendedor(c) if c else Celula(valor="—", tom="apagado", ordem=""),
                ],
                chaves=_chaves(c, motivo=slug(motivo)) if c else {"motivo": slug(motivo)},
                busca=_busca(c) if c else f"Cliente {codigo}",
            )
        )
    # a leitura (era a chamada) e o total da empresa na nota, porque a lista não tem rodapé
    frases: list[str] = []
    topo = mostradas[:LIMITE_LISTA]
    principais = Counter(rotulo(d.motivo) if d.motivo else SEM_MOTIVO for d in topo)
    if principais:
        motivo, vezes = max(principais.items(), key=lambda x: (x[1], x[0] != SEM_MOTIVO))
        if vezes >= 2 and motivo != SEM_MOTIVO:
            soma = sum(
                (d.valor for d in topo if (rotulo(d.motivo) if d.motivo else SEM_MOTIVO) == motivo),
                ZERO,
            )
            frases.append(
                f"{motivo} é o motivo principal de {vezes} dos {len(topo)} clientes que mais "
                f"devolveram: {moeda_mil(soma)} em 3 meses."
            )
    total_dev = sum((d.valor for d in devolucoes), ZERO)
    if total_dev > 0:
        total = f"Devoluções da empresa nos últimos 3 meses: {moeda(total_dev)}"
        total += f", {pct_texto(total_dev / total3 * CEM)} das vendas." if total3 > 0 else "."
        frases.append(total)
    filtro_motivo = (
        FiltroLista(
            id="motivo",
            rotulo="Motivo",
            todos="Todos os motivos",
            opcoes=[
                OpcaoFiltro(id=k, rotulo=v) for k, v in sorted(motivos.items(), key=lambda x: x[1])
            ],
        )
        if len(motivos) >= 2
        else None
    )
    return CartaoLista(
        id="devolucoes-cliente",
        tipo="lista",
        largura=12,
        titulo="Devoluções por cliente",
        subtitulo="Os clientes que mais devolveram nos últimos 3 meses, com o motivo principal",
        explicacao=(
            "Pense numa troca no balcão: cada devolução é venda que volta. A lista soma as "
            "devoluções de cada cliente nos últimos 3 meses e compara com o que ele comprou no "
            "mesmo período; o motivo principal é o que mais pesou em valor. Laranja a partir de "
            "2% das compras do cliente; vermelho a partir de 5%. Preocupe-se quando um mesmo "
            "motivo se repete entre os que mais devolveram."
        ),
        cabecalho="vgx",
        colunas=COLUNAS_DEVOLUCOES,
        linhas=linhas,
        ordenacao=OrdenacaoLista(coluna=1, direcao="desc"),
        limite=LIMITE_LISTA,
        busca=BuscaLista(rotulo="Buscar cliente ou cidade"),
        filtros=_filtros(filtro_motivo, _filtro_vendedor(vendedores)),
        rotulo_total="clientes",
        total=len(com_cliente) if len(com_cliente) > len(mostradas) else None,
        nota=" ".join(frases) or None,
        vazio="Nenhuma devolução com esses filtros.",
    )


def _variacao(n: int) -> tuple[str, bool | None]:
    """O desvio do cartão pequeno ("+25", "−25", "igual") e se ele é ruim."""
    if n == 0:
        return "igual", None
    if n > 0:
        return f"+{numero(Decimal(n))}", False
    return f"−{numero(Decimal(-n))}", True


def tendencia_ativos(
    historico: Mapping[str, Mapping[date, MesCliente]],
    ref: date,
    inicio: date | None,
    atual: int,
) -> TendenciaVgx | None:
    """Os ativos no fim de cada um dos 5 meses anteriores e na referência, do histórico já
    lido. Só os meses em que a régua de 90 dias cabe no histórico (o fim menos 90 dias depois
    da primeira venda lida)."""
    mes = ref.replace(day=1)
    pontos: list[tuple[date, Decimal]] = []
    for k in range(MESES_TENDENCIA - 1, 0, -1):
        m = mes_menos(mes, k)
        fim = ultimo_dia_do_mes(m)
        if inicio is None or fim - timedelta(days=DIAS_ATIVO) < inicio:
            continue
        pontos.append((m, Decimal(ativos_no_fim(historico, fim))))
    pontos.append((mes, Decimal(atual)))
    if len(pontos) < 2:
        return None
    return TendenciaVgx(
        rotulos=[rotulo_eixo(m) for m, _ in pontos],
        real=[v for _, v in pontos],
        unidade="qtd",
        casas=0,
        nomes=NomesTendencia(real="Clientes ativos no fim do mês"),
        estilo="linha",
    )


def destaques(d: DadosCarteira, rfv: Mapping[str, Rfv]) -> list[ItemVgx]:
    """Os 4 cartões pequenos do topo (padrão M3.8)."""
    clientes, ref = d.clientes, d.ref
    n = len(clientes)
    total = sum((c.valor for c in clientes), ZERO)
    ativos = sum(1 for c in clientes if ativo(c.ultima, ref))
    fim_anterior = ref.replace(day=1) - timedelta(days=1)
    antes = ativos_no_fim(d.historico, fim_anterior)
    segmento = {c.codigo: rfv[c.codigo].segmento for c in clientes}

    def grupo(ids: Sequence[str]) -> tuple[int, Decimal]:
        dele = [c for c in clientes if segmento[c.codigo] in ids]
        return len(dele), sum((c.valor for c in dele), ZERO)

    def partes(qtde: int, valor: Decimal) -> tuple[str, str]:
        return (
            pct_texto(Decimal(qtde) / n * CEM, 0),
            pct_texto(valor / total * CEM if total > 0 else ZERO, 0),
        )

    risco, risco_valor = grupo(EM_RISCO)
    camp, camp_valor = grupo(("camp",))
    fora, fora_valor = grupo(FORA)
    p_camp, r_camp = partes(camp, camp_valor)
    p_fora, r_fora = partes(fora, fora_valor)
    delta, ruim = _variacao(ativos - antes)
    return [
        ItemVgx(
            padrao="vgx",
            rotulo="Clientes ativos",
            valor=qtd(Decimal(ativos)),
            delta=delta,
            delta_ruim=ruim,
            curto=f"em {fim_anterior:%d/%m} eram {numero(Decimal(antes))}",
            status="saudavel" if ativos >= antes else "atencao",
            explicacao=(
                f"Clientes que compraram nos últimos {DIAS_ATIVO} dias: a carteira viva da "
                f"empresa. No fim de {nome_mes(fim_anterior)} eram {numero(Decimal(antes))}; "
                f"em {ref:%d/%m}, {numero(Decimal(ativos))}. O gráfico mostra os ativos no "
                "fim de cada um dos últimos meses."
            ),
            regra=REGRA_ATIVOS,
            tendencia=tendencia_ativos(d.historico, ref, d.inicio, ativos),
        ),
        ItemVgx(
            padrao="vgx",
            rotulo="Valiosos em risco",
            valor=qtd(Decimal(risco)),
            curto=f"{moeda(risco_valor)} em 12 meses",
            status="critico" if risco else "saudavel",
            explicacao=(
                "Clientes que compravam bem e estão sumindo: os segmentos Em risco e Não posso "
                f"perdê-los da Matriz RFV. Juntos, compraram {moeda(risco_valor)} em 12 meses. "
                "Cada um pede visita, condição comercial ou a ligação do gestor."
            ),
            regra=REGRA_RISCO,
        ),
        ItemVgx(
            padrao="vgx",
            rotulo="Campeões",
            valor=qtd(Decimal(camp)),
            curto=f"{p_camp} dos clientes, {r_camp} da receita",
            explicacao=(
                "Os clientes que compram muito, com frequência e há pouco tempo: o melhor "
                f"segmento da Matriz RFV. São {p_camp} dos clientes e fazem {r_camp} da receita "
                "de 12 meses. Proteger: atendimento prioritário e estoque garantido."
            ),
        ),
        ItemVgx(
            padrao="vgx",
            rotulo="Hibernando ou perdidos",
            valor=qtd(Decimal(fora)),
            curto=f"{p_fora} dos clientes, {r_fora} da receita",
            explicacao=(
                "Clientes que pararam de comprar há tempo (Hibernando) ou que já se foram "
                f"(Perdidos), pela Matriz RFV. São {p_fora} dos clientes e ficaram com "
                f"{r_fora} da receita de 12 meses. Uma campanha de reativação traz parte deles "
                "de volta."
            ),
        ),
    ]


def aviso(d: DadosCarteira) -> Aviso:
    texto = (
        "Análises cliente a cliente: dependem de cada venda identificar o cliente. Vendas dos "
        f"últimos 12 meses até {d.ref:%d/%m}; o vendedor de cada cliente vem do cadastro (o "
        "da última venda, quando o cadastro está vazio)."
    )
    if d.total > 0 and d.sem_cliente > 0:
        parte = d.sem_cliente / d.total * CEM
        if parte >= 1:
            texto += (
                f" {pct_texto(parte, 0)} das vendas ({moeda(d.sem_cliente)}) não identificam o "
                "cliente e ficam fora."
            )
    return Aviso(tom="info", texto=[Trecho(texto=texto)])


def montar_conteudo(d: DadosCarteira, pedidos: Mapping[str, str | None]) -> Conteudo:
    """O painel a partir dos dados lidos (função pura). `pedidos`: o filtro `retencao`."""
    ativos = escolher(FILTRO_RETENCAO, pedidos.get("retencao")) is not None
    if not d.clientes:
        return Conteudo()
    ref = d.ref
    rfv = classificar(d.clientes, ref)
    ev = eventos(d.historico, ref)
    validos = meses_validos(d.inicio, ref)
    lista_safras = safras(ev, validos)
    retencao: Cartao | None = (
        grafico_ativos(lista_safras, d.historico, ref)
        if ativos
        else tabela_retencao(retencao_safras(lista_safras, d.historico, ref))
    )
    curva = curva_abc(d.clientes)
    por_codigo = {c.codigo: c for c in d.clientes}
    cartoes: list[Cartao | None] = [
        cartao_rfv(d.clientes, rfv),
        lista_segmentos(d.clientes, rfv, ref),
        lista_sem_comprar(d.clientes, rfv, d.historico, ref),
        cartao_entra_sai(ev, validos),
        cartao_inatividade(d.clientes, ref),
        retencao,
        cartao_cidades(d.clientes),
        cartao_curva(curva, curva_antes(d)) if curva is not None else None,
        # só com alguma devolução: a fonte vazia (a PJ não alimenta) não quer dizer zero
        lista_devolucoes(d.devolucoes, por_codigo, d.total3) if d.devolucoes else None,
    ]
    return Conteudo(
        filtros=[FILTRO_RETENCAO.filtro] if retencao is not None else [],
        aviso=aviso(d),
        destaques=destaques(d, rfv),
        cartoes=em_fileiras([c for c in cartoes if c is not None]),
    )


# ---------- leitura ----------

CAMPOS_CLIENTE: Mapping[str, tuple[str, Tipo]] = {
    "codigo": ("codigo", "texto"),
    "nome": ("nome", "texto"),
    "razao": ("razao", "texto"),
    "cidade": ("cidade", "texto"),
    "vendedor": ("vendedor", "texto"),
}
CAMPOS_VENDEDOR: Mapping[str, tuple[str, Tipo]] = {
    "codigo": ("codigo", "texto"),
    "nome": ("nome", "texto"),
    "canal": ("canal", "texto"),
    "supervisor": ("supervisor", "texto"),
}
CAMPOS_DEVOLUCAO: Mapping[str, tuple[str, Tipo]] = {
    "dia": ("data", "data"),
    "valor": ("valor", "numero"),
    "cliente": ("cliente", "texto"),
    "motivo": ("motivo", "texto"),
    "documento": ("documento", "texto"),
}


def referencia(escolhido: date | None, carga: UltimaCarga) -> date:
    """A data da carga; com um mês fechado escolhido, o último dia dele."""
    data = carga.data_snapshot
    if escolhido is not None and escolhido < data.replace(day=1):
        return ultimo_dia_do_mes(escolhido)
    return data


def _consultas(ctx: ContextoConsolidado, ref: date) -> tuple[dict[str, Consulta], bool] | None:
    """As consultas da tela (numa ida só) e se há fonte de devoluções; None sem vendas com
    cliente."""
    conn = ctx.sessao.conn
    c = ctx.cliente_id
    vendas = [
        t
        for t in tabelas_do_cliente(conn, c, "f_vendas_", COLUNAS_VENDAS_PAINEL)
        if coluna(t, "cliente") and coluna(t, "data") and coluna(t, "valor")
    ]
    if not vendas:
        return None
    cadastro = tabelas_do_cliente(conn, c, "d_cliente_", COLUNAS_CLIENTE)
    cadastro = [t for t in cadastro if coluna(t, "codigo")]
    vendedores = [
        t
        for t in tabelas_do_cliente(conn, c, "d_vendedor_", COLUNAS_VENDEDOR)
        if coluna(t, "codigo")
    ]
    devolucoes = [
        t
        for t in tabelas_do_cliente(conn, c, "f_devolucao_", COLUNAS_DEVOLUCAO)
        if coluna(t, "cliente") and coluna(t, "data") and coluna(t, "valor")
    ]
    filtro = filtro_empresa(ctx)
    v = selecao(vendas, CAMPOS_VENDAS, filtro)
    p = parametros(
        ctx,
        ref=ref,
        inicio=um_ano_antes(ref),
        tres=menos_meses(ref, 3),
        seis=menos_meses(ref, 6),
        inicio_antes=um_ano_antes(menos_meses(ref, 3)),
    )
    consultas: dict[str, Consulta] = {
        "meses": (
            sql.SQL(
                """
                select cliente, date_trunc('month', dia)::date as mes, sum(valor) as valor,
                       min(dia) as primeiro, max(dia) as ultimo
                  from ({v}) v
                 where cliente is not null and dia is not null and dia <= %(ref)s
                 group by 1, 2
                """
            ).format(v=v),
            p,
        ),
        "clientes": (
            sql.SQL(
                """
                with v as materialized (
                    select dia, cliente, pedido, valor, custo, vendedor, linha
                      from ({v}) t
                     where cliente is not null and dia > %(inicio)s and dia <= %(ref)s
                ),
                a as (
                    select cliente, sum(valor) as valor, sum(custo) as custo,
                           count(distinct pedido) as pedidos, count(distinct dia) as dias,
                           min(dia) as primeira, max(dia) as ultima,
                           coalesce(sum(valor) filter (where dia > %(tres)s), 0) as valor3,
                           coalesce(sum(valor) filter (where dia > %(seis)s
                                                         and dia <= %(tres)s), 0)
                               as valor3_antes
                      from v
                     group by cliente
                ),
                l as (
                    select distinct on (cliente) cliente, linha
                      from (select cliente, linha, sum(valor) as s
                              from v where linha is not null group by 1, 2) x
                     order by cliente, s desc, linha
                ),
                u as (
                    select distinct on (cliente) cliente, vendedor
                      from v where vendedor is not null
                     order by cliente, dia desc, vendedor
                )
                select a.*, l.linha, u.vendedor as vendedor_venda
                  from a
                  left join l on l.cliente = a.cliente
                  left join u on u.cliente = a.cliente
                """
            ).format(v=v),
            p,
        ),
        # a curva ABC de 3 meses antes: os 12 meses terminados em `tres`
        "antes": (
            sql.SQL(
                """
                select cliente, sum(valor) as valor
                  from ({v}) v
                 where cliente is not null and dia > %(inicio_antes)s and dia <= %(tres)s
                 group by cliente
                """
            ).format(v=v),
            p,
        ),
        "totais": (
            sql.SQL(
                """
                select min(dia) as inicio,
                       coalesce(sum(valor) filter (where dia > %(inicio)s), 0) as total,
                       coalesce(sum(valor) filter (where dia > %(inicio)s
                                                     and cliente is null), 0) as sem_cliente,
                       coalesce(sum(valor) filter (where dia > %(tres)s), 0) as total3
                  from ({v}) v
                 where dia is not null and dia <= %(ref)s
                """
            ).format(v=v),
            p,
        ),
    }
    if cadastro:
        consultas["cadastro"] = (
            um_por_codigo(
                selecao(cadastro, CAMPOS_CLIENTE, filtro),
                "nome, razao, cidade, vendedor",
                ("nome", "cidade"),
            ),
            p,
        )
    if vendedores:
        consultas["vendedores"] = (
            um_por_codigo(selecao(vendedores, CAMPOS_VENDEDOR, filtro), "nome, canal, supervisor"),
            p,
        )
    if devolucoes:
        consultas["devolucoes"] = (
            sql.SQL(
                """
                with d as materialized (
                    select cliente, abs(valor) as valor, motivo, documento
                      from ({d}) t
                     where dia > %(tres)s and dia <= %(ref)s and valor is not null
                ),
                m as (
                    select distinct on (cliente) cliente, motivo
                      from (select cliente, motivo, sum(valor) as s
                              from d where cliente is not null and motivo is not null
                             group by 1, 2) x
                     order by cliente, s desc, motivo
                )
                select d.cliente, sum(d.valor) as valor,
                       count(distinct d.documento) as documentos, max(m.motivo) as motivo
                  from d left join m on m.cliente = d.cliente
                 group by d.cliente
                """
            ).format(d=selecao(devolucoes, CAMPOS_DEVOLUCAO, filtro)),
            p,
        )
    return consultas, bool(devolucoes)


def _nome_vendedor(codigo: str | None, cadastro: Mapping[str, Vendedor]) -> str | None:
    if codigo is None:
        return None
    v = cadastro.get(codigo)
    return v.exibicao if v is not None else f"Vendedor {codigo}"


def dados_das_linhas(
    ref: date, linhas: Mapping[str, list[Any]], com_devolucoes: bool
) -> DadosCarteira:
    """As linhas das consultas viram os dados da regra."""
    cadastro = {r["codigo"]: r for r in linhas.get("cadastro", [])}
    vendedores = {
        r["codigo"]: Vendedor(r["codigo"], r["nome"], r["canal"], r["supervisor"])
        for r in linhas.get("vendedores", [])
    }
    historico: dict[str, dict[date, MesCliente]] = {}
    for r in linhas["meses"]:
        historico.setdefault(r["cliente"], {})[r["mes"]] = MesCliente(
            valor=r["valor"] or ZERO, primeiro=r["primeiro"], ultimo=r["ultimo"]
        )
    clientes = []
    for r in linhas["clientes"]:
        item = cadastro.get(r["cliente"], {})
        nome = item.get("nome") or item.get("razao")
        cidade = item.get("cidade")
        clientes.append(
            Cliente(
                codigo=r["cliente"],
                nome=rotulo(nome) if nome else f"Cliente {r['cliente']}",
                cidade=rotulo(cidade) if cidade else None,
                vendedor=_nome_vendedor(item.get("vendedor") or r["vendedor_venda"], vendedores),
                valor=r["valor"] or ZERO,
                custo=r["custo"],
                frequencia=r["pedidos"] or r["dias"],
                dias=r["dias"],
                primeira=r["primeira"],
                ultima=r["ultima"],
                valor3=r["valor3"],
                valor3_antes=r["valor3_antes"],
                linha=rotulo(r["linha"]) if r["linha"] else None,
            )
        )
    totais = linhas["totais"][0] if linhas["totais"] else {}
    return DadosCarteira(
        ref=ref,
        inicio=totais.get("inicio"),
        clientes=clientes,
        historico=historico,
        total=totais.get("total") or ZERO,
        sem_cliente=totais.get("sem_cliente") or ZERO,
        total3=totais.get("total3") or ZERO,
        valor_antes={r["cliente"]: r["valor"] or ZERO for r in linhas.get("antes", [])},
        devolucoes=(
            [
                Devolucao(
                    cliente=r["cliente"],
                    valor=r["valor"] or ZERO,
                    documentos=r["documentos"] or 0,
                    motivo=r["motivo"],
                )
                for r in linhas.get("devolucoes", [])
            ]
            if com_devolucoes
            else None
        ),
    )


def ler_dados(ctx: ContextoConsolidado, ref: date) -> DadosCarteira | None:
    """Tudo o que a tela lê, numa ida ao banco. None sem vendas com o código do cliente."""
    montadas = _consultas(ctx, ref)
    if montadas is None:
        return None
    consultas, com_devolucoes = montadas
    return dados_das_linhas(ref, em_uma_ida(ctx.sessao.conn, consultas), com_devolucoes)


def segmentos_completa(
    ctx: ContextoConsolidado, escolhido: date | None, carga: UltimaCarga
) -> CartaoLista | None:
    """A lista inteira dos clientes por segmento, para a rota de linhas (com o mesmo `mes`
    do painel). None sem vendas com o código do cliente."""
    dados = ler_dados(ctx, referencia(escolhido, carga))
    if dados is None or not dados.clientes:
        return None
    return lista_segmentos_completa(
        dados.clientes, classificar(dados.clientes, dados.ref), dados.ref
    )


def montar(
    ctx: ContextoConsolidado,
    escolhido: date | None,
    carga: UltimaCarga,
    pedidos: Mapping[str, str | None],
    a_decidir: bool = False,
) -> Conteudo:
    escolher(FILTRO_RETENCAO, pedidos.get("retencao"))
    dados = ler_dados(ctx, referencia(escolhido, carga))
    if dados is None:
        return Conteudo()
    return montar_conteudo(dados, pedidos)
