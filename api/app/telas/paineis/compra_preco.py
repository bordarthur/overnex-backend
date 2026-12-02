"""Painel Compra × preço (CMP-02, "Módulo Distribuidora"; só com unidade do setor
Distribuidora, app/seguranca/setores.py): 4 KPIs, preço e custo mês a mês (com o seletor de
seção ou item), onde a margem caiu item a item, os fornecedores, o preço contra a margem-alvo
e as devoluções por motivo e por produto.

É o retrato até a carga, como o Compras: sem `mes`. A montagem é a função pura
`montar_conteudo`, sobre os dados de `ler_dados`. Filtro: `recorte` (todas, uma seção ou um
item), o seletor com busca no cartão `preco-custo`; as opções vêm todas na resposta.

REGRAS PROVISÓRIAS (do mockup M3.2.0, pacote 04: ficha 6.3 do manual M3.1, comitê de 26/11,
regras D-09, D-10 e D-18; confirmar com a LANN, ver TODO.md):

- **Meses:** do mês de um ano antes ao mês da carga (13 pontos; o último, aberto, até a
  data da carga). "Em 12 meses" é o mês da carga contra o mesmo mês de um ano antes; "3
  meses", contra o terceiro mês antes. Se o mês da carga ainda não tem venda (dia 1º), tudo
  vai até o fim do mês anterior, que passa a ser o "mês da carga".
- **Preço e custo médios** de um item no mês: valor ÷ quantidade e custo ÷ quantidade das
  vendas. **Por kg:** por enquanto, a quantidade de todo item conta como kg (o cadastro ainda
  não diz a unidade de venda, regra D-10).
- **Mesma cesta** (seção ou empresa): Laspeyres com as quantidades do primeiro mês, só com os
  itens vendidos no primeiro mês e no mês do ponto (item novo ou que saiu fica fora). A
  margem da faixa de baixo é a margem bruta de todos os itens do recorte no mês.
- **Item da lista:** vendido no primeiro mês e no mês da carga. **Efeito na margem** = (margem
  de hoje − margem de um ano antes) × venda média por mês dos 3 meses fechados. A lista vem
  do item que mais perdeu em reais, até 50 linhas (cada uma leva o gráfico na abertura).
- **Curva A:** os itens que fazem 80% da venda dos últimos 12 meses (com o que passa dos 80%).
- **Fornecedores:** compras de 12 meses (f_compras_*, como no Compras). A alta do custo de
  compra compara o custo unitário médio dos dois primeiros meses da série com o dos dois
  últimos, item a item, ponderada pelo valor recente; o repasse é a alta do preço de venda
  dos mesmos itens (mesma ponderação) sobre a alta do custo: menos de 55%, vermelho; até 90%,
  âmbar; mais, azul.
- **Margem-alvo** (D-09): a margem média dos 12 meses fechados da seção. Preço para o alvo =
  custo ÷ (1 − alvo); o custo para o alvo, o caminho inverso com o preço de hoje.
- **KPIs:** margem do mês contra a média de 12 meses (até 2 p.p. abaixo, atenção; mais,
  crítico); altas do custo e do preço na mesma cesta; o repasse pinta o preço; itens que
  perderam margem (crítico com algum).
- **Devoluções** (f_devolucao_* com produto, D-18): 3 meses, pelo motivo e por produto, contra
  a venda do produto nos mesmos 3 meses (âmbar a partir de 2%, vermelho a partir de 5%).
"""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from psycopg import sql

from app.core.db import em_uma_ida
from app.seguranca.acesso import ContextoConsolidado
from app.telas.calendario import ultimo_dia_do_mes
from app.telas.contrato import Status
from app.telas.moldura import UltimaCarga
from app.telas.paineis.base import (
    CAMPOS_VENDAS,
    COLUNAS_VENDAS_PAINEL,
    Consulta,
    Conteudo,
    Opcoes,
    Tipo,
    coluna,
    em_fileiras,
    escolher,
    mediana,
    parametros,
    rotulo,
    selecao,
    slug,
)
from app.telas.paineis.carteira import COLUNAS_DEVOLUCAO, menos_meses
from app.telas.paineis.compras import (
    CAMPOS_COMPRAS,
    CAMPOS_FORNECEDOR,
    COLUNAS_COMPRAS,
    COLUNAS_FORNECEDOR,
)
from app.telas.paineis.contrato import (
    AberturaLista,
    BarraHorizontal,
    BlocoAbertura,
    BuscaLista,
    Cartao,
    CartaoBarrasHorizontais,
    CartaoGraficos,
    CartaoLista,
    CartaoTabela,
    Celula,
    Chamada,
    ColunaLista,
    ColunaTabela,
    CurvaASeletor,
    EixoDispersao,
    Escala,
    FiltroLista,
    FiltroPainel,
    GraficoCartao,
    GraficoDispersao,
    GraficoPrecoCusto,
    ItemLegenda,
    ItemValor,
    LinhaBloco,
    LinhaLista,
    LinhaTabela,
    NomesPrecoCusto,
    OpcaoFiltro,
    PontoDispersao,
    PontoPrecoCusto,
    Quadrante,
    ReferenciaMargem,
    Seletor,
)
from app.telas.paineis.estoque import CAMPOS_ITEM, COLUNAS_ITEM
from app.telas.paineis.formato import CEM, brl, pct, pct_texto, q, qtd
from app.telas.visao_geral.contra_referencia import rotulo_eixo
from app.telas.visao_geral.contrato import Kpi, Trecho, Valor
from app.telas.visao_geral.texto import moeda, numero
from app.telas.visao_geral.vendas import filtro_empresa, mes_menos, tabelas_do_cliente

ZERO = Decimal(0)
UM = Decimal(1)
MESES = 13
CURVA_A = Decimal(80)
# cada linha leva o gráfico de 13 meses e os fornecedores na abertura (~3,5 KB): 50 linhas
# dão ~180 KB
MAX_ITENS = 50
LIMITE_LISTA = 10
NA_DISPERSAO = 20
ROTULADOS = 5
# repasse da alta do custo ao preço: abaixo, vermelho; até, âmbar
REPASSE_CRITICO = Decimal(55)
REPASSE_ATENCAO = Decimal(90)
# margem do mês até 2 p.p. abaixo da média: atenção; mais, crítico
TOLERANCIA_MARGEM = Decimal(2)
DEVOLUCAO_ATENCAO = Decimal(2)
DEVOLUCAO_CRITICO = Decimal(5)
MOTIVOS = 6
NA_TABELA_DEVOLUCOES = 10
SEM_MOTIVO = "Sem motivo"
SEM_SECAO = "Sem seção"
TODAS = "todas"
COLUNAS_DEVOLUCAO_PRODUTO: Mapping[str, str] = {
    **COLUNAS_DEVOLUCAO,
    "produto": "en_codigoproduto",
    "quantidade": "en_quantidade",
}
NOMES = NomesPrecoCusto(preco="Preço médio", custo="Custo médio", margem="Margem bruta")


# ---------- os dados ----------


@dataclass(frozen=True)
class Mensal:
    """As vendas de um item num mês."""

    valor: Decimal
    custo: Decimal
    quantidade: Decimal

    @property
    def preco(self) -> Decimal | None:
        return self.valor / self.quantidade if self.quantidade > 0 and self.valor > 0 else None

    @property
    def custo_unitario(self) -> Decimal | None:
        return self.custo / self.quantidade if self.quantidade > 0 and self.valor > 0 else None


@dataclass(frozen=True)
class CompraMes:
    fornecedor: str
    produto: str
    mes: date
    valor: Decimal
    quantidade: Decimal


@dataclass(frozen=True)
class Devolucao:
    produto: str | None
    motivo: str | None
    valor: Decimal
    quantidade: Decimal


@dataclass
class DadosPreco:
    ref: date
    # código → (nome, seção do cadastro)
    itens: Mapping[str, tuple[str, str | None]] = field(default_factory=dict)
    # produto → mês → vendas
    vendas: Mapping[str, Mapping[date, Mensal]] = field(default_factory=dict)
    # valor vendido nos 3 meses, por produto, e de todos
    venda3: Mapping[str, Decimal] = field(default_factory=dict)
    total3: Decimal = ZERO
    compras: list[CompraMes] = field(default_factory=list)
    nomes: Mapping[str, str] = field(default_factory=dict)
    # None: sem fonte de devoluções por produto
    devolucoes: list[Devolucao] | None = None

    @property
    def meses(self) -> list[date]:
        atual = self.ref.replace(day=1)
        return [mes_menos(atual, k) for k in range(MESES - 1, -1, -1)]

    @property
    def parcial(self) -> bool:
        return self.ref != ultimo_dia_do_mes(self.ref)

    def nome(self, produto: str) -> str:
        item = self.itens.get(produto)
        return item[0] if item else f"Produto {produto}"

    def secao(self, produto: str) -> str:
        item = self.itens.get(produto)
        return item[1] if item and item[1] else SEM_SECAO


# ---------- a regra ----------


def margem(valor: Decimal, custo: Decimal) -> Decimal | None:
    return (valor - custo) / valor * CEM if valor > 0 else None


def variacao(depois: Decimal | None, antes: Decimal | None) -> Decimal | None:
    if depois is None or antes is None or antes <= 0:
        return None
    return (depois / antes - 1) * CEM


def soma_mes(d: DadosPreco, produtos: Iterable[str], mes: date) -> Mensal:
    valor = custo = quantidade = ZERO
    for p in produtos:
        m = d.vendas.get(p, {}).get(mes)
        if m is not None:
            valor += m.valor
            custo += m.custo
            quantidade += m.quantidade
    return Mensal(valor, custo, quantidade)


def margem_media(d: DadosPreco, produtos: Sequence[str]) -> Decimal | None:
    """Margem dos 12 meses fechados (a margem-alvo da seção, D-09)."""
    valor = custo = ZERO
    for mes in d.meses[:-1]:
        s = soma_mes(d, produtos, mes)
        valor += s.valor
        custo += s.custo
    return margem(valor, custo)


def cesta(d: DadosPreco, produtos: Sequence[str], mes: date) -> tuple[Decimal, Decimal] | None:
    """Alta do preço e do custo (%) do primeiro mês ao `mes`, na mesma cesta (Laspeyres com
    as quantidades do primeiro mês, só os itens vendidos nos dois meses)."""
    base = d.meses[0]
    p0 = p1 = c0 = c1 = ZERO
    for p in produtos:
        serie = d.vendas.get(p, {})
        a, b = serie.get(base), serie.get(mes)
        if a is None or b is None or a.preco is None or b.preco is None:
            continue
        p0 += a.valor
        c0 += a.custo
        p1 += a.quantidade * b.preco
        c1 += a.quantidade * (b.custo_unitario or ZERO)
    if p0 <= 0 or c0 <= 0:
        return None
    return (p1 / p0 - 1) * CEM, (c1 / c0 - 1) * CEM


@dataclass(frozen=True)
class Item:
    codigo: str
    nome: str
    secao: str
    curva_a: bool
    antes: Mensal
    hoje: Mensal
    tres: Mensal | None
    # venda média por mês dos 3 meses fechados
    venda_media: Decimal

    @property
    def alta_preco(self) -> Decimal:
        return variacao(self.hoje.preco, self.antes.preco) or ZERO

    @property
    def alta_custo(self) -> Decimal:
        return variacao(self.hoje.custo_unitario, self.antes.custo_unitario) or ZERO

    @property
    def margem_antes(self) -> Decimal:
        return margem(self.antes.valor, self.antes.custo) or ZERO

    @property
    def margem_hoje(self) -> Decimal:
        return margem(self.hoje.valor, self.hoje.custo) or ZERO

    @property
    def efeito(self) -> Decimal:
        """O que a margem de hoje rende por mês a mais ou a menos que a de um ano antes."""
        return (self.margem_hoje - self.margem_antes) / CEM * self.venda_media


def curva_a(d: DadosPreco) -> set[str]:
    """Os itens que fazem 80% da venda dos últimos 12 meses (com o que passa dos 80%)."""
    meses = d.meses[1:]
    venda = {p: sum((s[m].valor for m in meses if m in s), ZERO) for p, s in d.vendas.items()}
    ordem = sorted((p for p, v in venda.items() if v > 0), key=lambda p: (-venda[p], p))
    total = sum(venda[p] for p in ordem)
    saida: set[str] = set()
    acumulado = ZERO
    for p in ordem:
        if acumulado >= total * CURVA_A / CEM:
            break
        saida.add(p)
        acumulado += venda[p]
    return saida


def tem_venda_no_mes(d: DadosPreco) -> bool:
    """Algum item com venda no mês da carga (sem isso, a lista de itens sai vazia)."""
    return any(d.meses[-1] in serie for serie in d.vendas.values())


def itens(d: DadosPreco) -> list[Item]:
    """Os itens vendidos no primeiro mês e no mês da carga, do maior efeito negativo."""
    base, atual = d.meses[0], d.meses[-1]
    tres = mes_menos(atual, 3)
    fechados = d.meses[-4:-1]
    a = curva_a(d)
    saida = []
    for p, serie in d.vendas.items():
        antes, hoje = serie.get(base), serie.get(atual)
        if antes is None or hoje is None or antes.preco is None or hoje.preco is None:
            continue
        saida.append(
            Item(
                codigo=p,
                nome=d.nome(p),
                secao=d.secao(p),
                curva_a=p in a,
                antes=antes,
                hoje=hoje,
                tres=serie.get(tres),
                venda_media=sum((serie[m].valor for m in fechados if m in serie), ZERO) / 3,
            )
        )
    return sorted(saida, key=lambda i: (i.efeito, i.nome))


@dataclass(frozen=True)
class CompraFornecedorItem:
    fornecedor: str
    produto: str
    valor: Decimal
    quantidade: Decimal
    # custo unitário médio de compra nos dois primeiros e nos dois últimos meses
    custo_antes: Decimal | None
    custo_depois: Decimal | None
    # valor comprado nos dois últimos meses (o peso na média)
    valor_depois: Decimal

    @property
    def alta(self) -> Decimal | None:
        return variacao(self.custo_depois, self.custo_antes)


def compras_por_item(d: DadosPreco) -> list[CompraFornecedorItem]:
    meses = d.meses
    inicio, fim = set(meses[:2]), set(meses[-2:])
    doze = set(meses[1:])
    soma: dict[tuple[str, str], list[Decimal]] = {}
    for c in d.compras:
        s = soma.setdefault((c.fornecedor, c.produto), [ZERO] * 6)
        if c.mes in doze:
            s[0] += c.valor
            s[1] += c.quantidade
        if c.mes in inicio:
            s[2] += c.valor
            s[3] += c.quantidade
        if c.mes in fim:
            s[4] += c.valor
            s[5] += c.quantidade
    return [
        CompraFornecedorItem(
            fornecedor=f,
            produto=p,
            valor=s[0],
            quantidade=s[1],
            custo_antes=s[2] / s[3] if s[3] > 0 else None,
            custo_depois=s[4] / s[5] if s[5] > 0 else None,
            valor_depois=s[4],
        )
        for (f, p), s in soma.items()
        if s[0] > 0
    ]


@dataclass(frozen=True)
class Fornecedor:
    codigo: str
    nome: str
    valor: Decimal
    quantidade: Decimal
    # altas (%) do custo de compra e do preço de venda dos mesmos itens
    alta_custo: Decimal | None
    alta_preco: Decimal | None

    @property
    def repasse(self) -> Decimal | None:
        if self.alta_custo is None or self.alta_preco is None or self.alta_custo <= 0:
            return None
        return self.alta_preco / self.alta_custo * CEM

    @property
    def status(self) -> Status:
        r = self.repasse
        if r is None:
            return "saudavel"
        if r < REPASSE_CRITICO:
            return "critico"
        return "atencao" if r < REPASSE_ATENCAO else "saudavel"


def fornecedores(d: DadosPreco, compras: Sequence[CompraFornecedorItem]) -> list[Fornecedor]:
    base, atual = d.meses[0], d.meses[-1]
    por: dict[str, list[CompraFornecedorItem]] = {}
    for c in compras:
        por.setdefault(c.fornecedor, []).append(c)
    saida = []
    for codigo, lista in por.items():
        peso = custo = preco = ZERO
        for c in lista:
            alta = c.alta
            serie = d.vendas.get(c.produto, {})
            venda = variacao(
                serie[atual].preco if atual in serie else None,
                serie[base].preco if base in serie else None,
            )
            if alta is None or venda is None or c.valor_depois <= 0:
                continue
            peso += c.valor_depois
            custo += c.valor_depois * alta
            preco += c.valor_depois * venda
        saida.append(
            Fornecedor(
                codigo=codigo,
                nome=d.nomes.get(codigo) or f"Fornecedor {codigo}",
                valor=sum((c.valor for c in lista), ZERO),
                quantidade=sum((c.quantidade for c in lista), ZERO),
                alta_custo=custo / peso if peso > 0 else None,
                alta_preco=preco / peso if peso > 0 else None,
            )
        )
    return sorted(saida, key=lambda f: (-f.valor, f.nome))


# ---------- textos ----------


def _t(v: Decimal) -> str:
    """Quilos em toneladas: "68 t", "5,2 t"."""
    t = v / 1000
    return f"{numero(t, 0 if t >= 10 else 1)} t"


def _kg(v: Decimal) -> str:
    return f"R$ {numero(v, 2)} por kg"


def _sinal(v: Decimal, casas: int = 1) -> str:
    texto = pct_texto(abs(v), casas)
    return f"+{texto}" if v > 0 else f"−{texto}" if v < 0 else texto


def _pp(v: Decimal) -> str:
    return f"{numero(v, 1)} p.p."


def _parcial(d: DadosPreco) -> str | None:
    return f"até {d.ref:%d/%m}" if d.parcial else None


def _titulo_mes(d: DadosPreco, mes: date) -> str | None:
    """Só no mês aberto ("out-26, até 12/10"); nos outros, o rótulo basta."""
    if mes == d.meses[-1] and d.parcial:
        return f"{rotulo_eixo(mes)}, até {d.ref:%d/%m}"
    return None


def _legenda(d: DadosPreco, modo: str) -> list[ItemLegenda]:
    legenda = [
        ItemLegenda(nome="Preço médio", marca="linha-azul"),
        ItemLegenda(nome="Custo médio", marca="linha-laranja"),
        ItemLegenda(nome="Alta do custo não repassada", marca="area-alta")
        if modo == "variacao"
        else ItemLegenda(nome="Margem por kg", marca="area-margem"),
        ItemLegenda(nome="Margem bruta", marca="linha"),
    ]
    if d.parcial:
        legenda.append(ItemLegenda(nome=f"Mês aberto, até {d.ref:%d/%m}", marca="linha-tracejada"))
    return legenda


def _referencia(m: Decimal | None) -> ReferenciaMargem | None:
    if m is None:
        return None
    return ReferenciaMargem(valor=q(m, 1), rotulo=f"média de 12 meses: {pct_texto(m)}")


def grafico_variacao(d: DadosPreco, produtos: Sequence[str]) -> GraficoPrecoCusto | None:
    pontos = []
    for mes in d.meses:
        altas = cesta(d, produtos, mes)
        m = margem(soma_mes(d, produtos, mes).valor, soma_mes(d, produtos, mes).custo)
        if altas is None or m is None:
            continue
        pontos.append(
            PontoPrecoCusto(
                rotulo=rotulo_eixo(mes),
                titulo=_titulo_mes(d, mes),
                preco=q(altas[0], 1),
                custo=q(altas[1], 1),
                margem=q(m, 1),
                parcial=True if mes == d.meses[-1] and d.parcial else None,
            )
        )
    if len(pontos) < 2:
        return None
    return GraficoPrecoCusto(
        tipo="preco-custo",
        modo="variacao",
        unidade="pct",
        casas=1,
        nomes=NOMES,
        escala_margem=Escala(unidade="pct", casas=1),
        referencia_margem=_referencia(margem_media(d, produtos)),
        parcial=_parcial(d),
        pontos=pontos,
    )


def grafico_reais(d: DadosPreco, produto: str) -> GraficoPrecoCusto | None:
    serie = d.vendas.get(produto, {})
    pontos = []
    for mes in d.meses:
        s = serie.get(mes)
        if s is None or s.preco is None:
            continue
        pontos.append(
            PontoPrecoCusto(
                rotulo=rotulo_eixo(mes),
                titulo=_titulo_mes(d, mes),
                preco=q(s.preco),
                custo=q(s.custo_unitario or ZERO),
                margem=q(margem(s.valor, s.custo) or ZERO, 1),
                parcial=True if mes == d.meses[-1] and d.parcial else None,
            )
        )
    if len(pontos) < 2:
        return None
    return GraficoPrecoCusto(
        tipo="preco-custo",
        modo="reais",
        unidade="brl",
        casas=2,
        sufixo="por kg",
        nomes=NOMES,
        escala_margem=Escala(unidade="pct", casas=1),
        referencia_margem=_referencia(margem_media(d, [produto])),
        parcial=_parcial(d),
        pontos=pontos,
    )


def _secoes(d: DadosPreco, lista: Sequence[Item]) -> dict[str, list[str]]:
    """Seção → os produtos dela vendidos em algum mês (não só os da lista)."""
    saida: dict[str, list[str]] = {}
    for p in d.vendas:
        saida.setdefault(d.secao(p), []).append(p)
    ordem = Counter[str]()
    for i in lista:
        ordem[i.secao] += int(i.hoje.valor)
    return dict(sorted(saida.items(), key=lambda x: (-ordem[x[0]], x[0])))


def filtro_recorte(d: DadosPreco, lista: Sequence[Item]) -> Opcoes:
    """Todas as seções, cada seção e cada item da lista (pela venda de hoje)."""
    secoes = [s for s in _secoes(d, lista) if s != SEM_SECAO]
    por_venda = sorted(lista, key=lambda i: (-i.hoje.valor, i.nome))
    opcoes = [
        OpcaoFiltro(id=TODAS, rotulo="Todas as seções", grupo="secao"),
        *(OpcaoFiltro(id=slug(s), rotulo=rotulo(s), grupo="secao") for s in secoes),
        *(
            OpcaoFiltro(
                id=i.codigo, rotulo=i.nome, grupo="item", sub=rotulo(i.secao), curva_a=i.curva_a
            )
            for i in por_venda
        ),
    ]
    return Opcoes(
        filtro=FiltroPainel(
            id="recorte",
            rotulo="Ver",
            opcoes=opcoes,
            padrao=TODAS,
            cartao="preco-custo",
            seletor=Seletor(
                curva_a=CurvaASeletor(
                    rotulo="Só os itens que fazem 80% da receita",
                    itens=sum(1 for i in lista if i.curva_a),
                    total=len(lista),
                )
            ),
        ),
        valores={o.id: (o.id,) for o in opcoes if o.id != TODAS},
    )


def _altas_texto(preco: Decimal, custo: Decimal) -> list[Trecho]:
    return [
        Trecho(texto=" custo "),
        Trecho(texto=_sinal(custo), destaque=True),
        Trecho(texto=" e preço "),
        Trecho(texto=_sinal(preco), destaque=True),
    ]


def _status_altas(preco: Decimal, custo: Decimal) -> Status:
    if custo <= 0 or preco >= custo:
        return "saudavel"
    return "critico" if preco / custo * CEM < REPASSE_CRITICO else "atencao"


def cartao_preco_custo(
    d: DadosPreco,
    lista: Sequence[Item],
    recorte: str,
    compras: Sequence[CompraFornecedorItem],
) -> CartaoGraficos | None:
    secoes = _secoes(d, lista)
    por_slug = {slug(s): s for s in secoes}
    base = rotulo_eixo(d.meses[0])
    item = next((i for i in lista if i.codigo == recorte), None)
    chamada: Chamada | None = None
    if item is not None:
        grafico = grafico_reais(d, item.codigo)
        modo = "reais"
        subtitulo = (
            f"{item.nome} · {rotulo(item.secao)} · preço médio e custo médio por kg, em reais"
        )
        texto = [
            Trecho(texto=f"{item.nome}:"),
            *_altas_texto(item.alta_preco, item.alta_custo),
            Trecho(
                texto=(
                    f" em 12 meses; margem de {pct_texto(item.margem_antes)} para "
                    f"{pct_texto(item.margem_hoje)}."
                )
            ),
        ]
        principais = sorted(
            (c for c in compras if c.produto == item.codigo), key=lambda c: -c.valor
        )
        if principais:
            p = principais[0]
            texto.append(
                Trecho(
                    texto=(
                        f" O principal fornecedor é o {d.nomes.get(p.fornecedor) or p.fornecedor}: "
                        f"{moeda(p.valor)} comprados em 12 meses."
                    )
                )
            )
        chamada = Chamada(status=_status_altas(item.alta_preco, item.alta_custo), texto=texto)
    else:
        nome = por_slug.get(recorte) if recorte != TODAS else None
        produtos = secoes[nome] if nome else [p for ps in secoes.values() for p in ps]
        grafico = grafico_variacao(d, produtos)
        modo = "variacao"
        subtitulo = (
            f"{rotulo(nome) if nome else 'Todas as seções'} · quanto o preço médio e o custo "
            f"médio subiram desde {base}, na mesma cesta de itens"
        )
        if grafico is not None:
            primeiro, ultimo = grafico.pontos[0], grafico.pontos[-1]
            preco, custo = Decimal(str(ultimo.preco)), Decimal(str(ultimo.custo))
            texto = [
                Trecho(
                    texto="Em 12 meses o custo subiu "
                    if custo >= 0
                    else "Em 12 meses o custo caiu "
                ),
                Trecho(texto=pct_texto(abs(custo)), destaque=True),
                Trecho(texto=" e o preço, "),
                Trecho(texto=pct_texto(preco) if preco >= 0 else _sinal(preco), destaque=True),
                Trecho(
                    texto=(
                        f": a margem bruta foi de {pct_texto(Decimal(str(primeiro.margem)))} para "
                        f"{pct_texto(Decimal(str(ultimo.margem)))}."
                    )
                ),
            ]
            if nome is None:
                pior = _secao_que_mais_perdeu(d, secoes)
                if pior is not None:
                    s, (sp, sc) = pior
                    texto += [
                        Trecho(texto=f" {rotulo(s)} é onde o custo mais passou do preço:"),
                        *_altas_texto(sp, sc),
                        Trecho(texto="."),
                    ]
            chamada = Chamada(status=_status_altas(preco, custo), texto=texto)
    if grafico is None:
        return None
    return CartaoGraficos(
        id="preco-custo",
        tipo="graficos",
        largura=12,
        titulo="Preço e custo, mês a mês",
        subtitulo=subtitulo,
        legenda=_legenda(d, modo),
        graficos=[GraficoCartao(alto=True, grafico=grafico)],
        chamada=chamada,
    )


def _secao_que_mais_perdeu(
    d: DadosPreco, secoes: Mapping[str, list[str]]
) -> tuple[str, tuple[Decimal, Decimal]] | None:
    """A seção em que o custo mais passou do preço (só com custo acima do preço)."""
    pior: tuple[str, tuple[Decimal, Decimal]] | None = None
    for s, produtos in secoes.items():
        if s == SEM_SECAO:
            continue
        altas = cesta(d, produtos, d.meses[-1])
        if altas is None or altas[1] <= altas[0]:
            continue
        if pior is None or altas[1] - altas[0] > pior[1][1] - pior[1][0]:
            pior = (s, altas)
    return pior


COLUNAS_ITENS = [
    ColunaLista(rotulo="Item", alinhar="esquerda", ordenavel=True),
    ColunaLista(rotulo="Custo em 12 meses", sub_no_celular=False, ordenavel=True),
    ColunaLista(rotulo="Preço em 12 meses", sub_no_celular=False, ordenavel=True),
    ColunaLista(rotulo="Margem", ordenavel=True),
    ColunaLista(rotulo="Efeito na margem", ocultar_no_celular=True, ordenavel=True),
    ColunaLista(
        rotulo="Fornecedor principal", alinhar="esquerda", ocultar_no_celular=True, ordenavel=True
    ),
]


def _cru(v: Decimal) -> float:
    return float(q(v, 4))


def _tom_margem(i: Item) -> Status | None:
    queda = i.margem_antes - i.margem_hoje
    if queda >= TOLERANCIA_MARGEM:
        return "critico"
    return "atencao" if queda > 0 else None


def _sub_unitario(valor: Decimal | None, tres: Decimal | None) -> str | None:
    if valor is None:
        return None
    texto = _kg(valor)
    if tres is not None:
        texto += f" · 3 meses: {_sinal(tres)}"
    return texto


def abertura_item(d: DadosPreco, i: Item, compras: Sequence[CompraFornecedorItem]) -> AberturaLista:
    base = rotulo_eixo(d.meses[0])
    numeros = [
        ItemValor(
            rotulo="Margem",
            valor=pct(i.margem_hoje),
            contexto=f"era {pct_texto(i.margem_antes)} em {base}",
            status=_tom_margem(i),
        ),
        ItemValor(
            rotulo="Efeito na margem, por mês",
            valor=Valor(valor=q(i.efeito), unidade="brl", casas_mil=1),
            com_sinal=True,
            contexto=f"sobre {moeda(i.venda_media)} vendidos por mês",
        ),
    ]
    preco, custo = i.hoje.preco, i.hoje.custo_unitario
    alvo = i.margem_antes
    if preco and custo and i.margem_hoje < alvo < CEM:
        novo_preco = custo / (1 - alvo / CEM)
        novo_custo = preco * (1 - alvo / CEM)
        numeros.append(
            ItemValor(
                rotulo=f"Para voltar a {pct_texto(alvo)}",
                valor=Valor(valor=q(novo_preco), unidade="brl", compacto=False, casas=2),
                contexto=(
                    f"de preço por kg ({_sinal(variacao(novo_preco, preco) or ZERO)}), ou custo "
                    f"de R$ {numero(novo_custo, 2)} ({_sinal(variacao(novo_custo, custo) or ZERO)})"
                ),
            )
        )
    dele = sorted((c for c in compras if c.produto == i.codigo), key=lambda c: -c.valor)
    blocos = None
    acao = None
    if dele:
        linhas = []
        for c in dele:
            alta = c.alta
            sub = _t(c.quantidade)
            if alta is not None:
                sub += f" · custo {_sinal(alta)}"
            linhas.append(
                LinhaBloco(
                    rotulo=d.nomes.get(c.fornecedor) or f"Fornecedor {c.fornecedor}",
                    valor=brl(c.valor),
                    sub=sub,
                    tom="critico" if alta is not None and alta > i.alta_preco else None,
                )
            )
        blocos = [BlocoAbertura(titulo="Comprado em 12 meses", linhas=linhas)]
        p = dele[0]
        if p.alta is not None and p.alta > i.alta_preco:
            acao = [
                Trecho(texto="Levar ao "),
                Trecho(texto=d.nomes.get(p.fornecedor) or p.fornecedor, destaque=True),
                Trecho(
                    texto=(
                        f": {moeda(p.valor)} comprados em 12 meses e o custo de compra subiu "
                        f"{pct_texto(p.alta)}, contra {pct_texto(i.alta_preco)} no preço do item."
                    )
                ),
            ]
    return AberturaLista(
        titulo=f"{i.nome}: preço e custo por kg, 12 meses",
        subtitulo="Embaixo, a margem bruta do item mês a mês",
        legenda=_legenda(d, "reais"),
        grafico=grafico_reais(d, i.codigo),
        numeros=numeros,
        blocos=blocos,
        acao=acao,
    )


def lista_itens(
    d: DadosPreco, lista: Sequence[Item], compras: Sequence[CompraFornecedorItem]
) -> CartaoLista:
    principal: dict[str, CompraFornecedorItem] = {}
    nomes_forn: dict[str, list[str]] = {}
    for c in sorted(compras, key=lambda c: -c.valor):
        principal.setdefault(c.produto, c)
        nomes_forn.setdefault(c.produto, []).append(d.nomes.get(c.fornecedor) or c.fornecedor)
    mostrados = list(lista[:MAX_ITENS])
    linhas = []
    for i in mostrados:
        p = principal.get(i.codigo)
        tres = i.tres
        alta_custo3 = variacao(i.hoje.custo_unitario, tres.custo_unitario) if tres else None
        alta_preco3 = variacao(i.hoje.preco, tres.preco) if tres else None
        efeito = i.efeito
        linhas.append(
            LinhaLista(
                id=i.codigo,
                celulas=[
                    Celula(
                        valor=i.nome,
                        sub=f"{rotulo(i.secao)} · curva {'A' if i.curva_a else 'B ou C'}",
                        ordem=i.nome,
                    ),
                    Celula(
                        valor=pct(i.alta_custo),
                        com_sinal=True,
                        tom="critico" if i.alta_custo > i.alta_preco else None,
                        sub=_sub_unitario(i.hoje.custo_unitario, alta_custo3),
                        ordem=_cru(i.alta_custo),
                    ),
                    Celula(
                        valor=pct(i.alta_preco),
                        com_sinal=True,
                        sub=_sub_unitario(i.hoje.preco, alta_preco3),
                        ordem=_cru(i.alta_preco),
                    ),
                    Celula(
                        valor=pct(i.margem_hoje),
                        negrito=True,
                        tom=_tom_margem(i),
                        sub=f"era {pct_texto(i.margem_antes)}",
                        ordem=_cru(i.margem_hoje),
                    ),
                    Celula(
                        valor=Valor(valor=q(efeito), unidade="brl", casas_mil=1),
                        com_sinal=True,
                        tom="critico" if efeito < 0 else "saudavel" if efeito > 0 else None,
                        sub="por mês",
                        ordem=_cru(efeito),
                    ),
                    Celula(
                        valor=d.nomes.get(p.fornecedor) or p.fornecedor,
                        sub=f"{moeda(p.valor)} em 12 meses · {_t(p.quantidade)}",
                        ordem=d.nomes.get(p.fornecedor) or p.fornecedor,
                    )
                    if p
                    else Celula(valor="—", tom="apagado", ordem=""),
                ],
                chaves={"secao": slug(i.secao), **({"curva": "a"} if i.curva_a else {})},
                busca=" ".join([i.nome, rotulo(i.secao), *nomes_forn.get(i.codigo, [])]),
                abre=abertura_item(d, i, compras),
            )
        )
    secoes = sorted({i.secao for i in mostrados})
    return CartaoLista(
        id="itens",
        tipo="lista",
        largura=12,
        titulo="Onde a margem caiu, item a item",
        subtitulo=(
            "Alta do custo e do preço em 12 meses, a margem de hoje e o efeito em reais. Clique "
            "no item para ver o histórico e os fornecedores"
        ),
        colunas=COLUNAS_ITENS,
        linhas=linhas,
        limite=LIMITE_LISTA,
        busca=BuscaLista(rotulo="Procurar item ou fornecedor"),
        filtros=[
            FiltroLista(
                id="secao",
                rotulo="Seção",
                todos="Todas as seções",
                opcoes=[OpcaoFiltro(id=slug(s), rotulo=rotulo(s)) for s in secoes],
            ),
            FiltroLista(
                id="curva",
                rotulo="Itens",
                todos="Todos os itens",
                opcoes=[OpcaoFiltro(id="a", rotulo="Só os 80% da receita")],
            ),
        ],
        rotulo_total="itens",
        total=len(lista) if len(lista) > len(mostrados) else None,
        vazio="Nenhum item com esses filtros.",
    )


def cartao_fornecedores(
    d: DadosPreco, lista: Sequence[Fornecedor], alta_empresa: Decimal | None
) -> CartaoGraficos | None:
    com_alta = [f for f in lista if f.alta_custo is not None][:NA_DISPERSAO]
    if len(com_alta) < 2:
        return None
    pontos = []
    for k, f in enumerate(com_alta):
        alta = f.alta_custo or ZERO
        dica = [
            ItemValor(rotulo="Comprado em 12 meses", valor=brl(f.valor)),
            ItemValor(rotulo="Em peso", valor=qtd(f.quantidade / 1000, sufixo="t")),
            ItemValor(rotulo="Alta do custo", valor=pct(alta), com_sinal=True),
        ]
        if (r := f.repasse) is not None:
            dica.append(ItemValor(rotulo="Repassado ao preço", valor=pct(r, 0)))
        pontos.append(
            PontoDispersao(
                nome=f.nome,
                x=q(f.valor),
                y=q(alta, 1),
                tamanho=q(f.valor),
                status=f.status,
                rotular=k < ROTULADOS,
                dica=dica,
            )
        )
    criticos = [f for f in com_alta[:ROTULADOS] if f.status == "critico"][:2]
    chamada = None
    if criticos:
        nomes: list[Trecho] = []
        for k, f in enumerate(criticos):
            if k:
                nomes.append(Trecho(texto=" e "))
            nomes.append(Trecho(texto=f.nome, destaque=True))
        altas = " e ".join(_sinal(f.alta_custo or ZERO) for f in criticos)
        chamada = Chamada(
            status="critico",
            texto=[
                *nomes,
                Trecho(texto=": "),
                Trecho(texto=moeda(sum((f.valor for f in criticos), ZERO)), destaque=True),
                Trecho(
                    texto=(
                        f" comprados em 12 meses, custo {altas} e menos de "
                        f"{numero(REPASSE_CRITICO)}% da alta repassada ao preço. É com "
                        f"{'ele' if len(criticos) == 1 else 'eles'} que se negocia primeiro."
                    )
                ),
            ],
        )
    corte_y = (
        alta_empresa
        if alta_empresa is not None
        else mediana([f.alta_custo or ZERO for f in com_alta])
    )
    return CartaoGraficos(
        id="fornecedores",
        tipo="graficos",
        largura=7,
        titulo="Fornecedores: quanto comprei e quanto o custo subiu",
        subtitulo=(
            "12 meses. O tamanho é o volume comprado; a cor, quanto da alta foi repassado ao preço"
        ),
        legenda=[
            ItemLegenda(
                nome=f"Repassou menos de {numero(REPASSE_CRITICO)}%", marca="ponto-critico"
            ),
            ItemLegenda(
                nome=f"De {numero(REPASSE_CRITICO)}% a {numero(REPASSE_ATENCAO)}%",
                marca="ponto-atencao",
            ),
            ItemLegenda(nome=f"{numero(REPASSE_ATENCAO)}% ou mais", marca="ponto-saudavel"),
        ],
        graficos=[
            GraficoCartao(
                grafico=GraficoDispersao(
                    tipo="dispersao",
                    eixo_x=EixoDispersao(rotulo="Comprado em 12 meses", unidade="brl"),
                    eixo_y=EixoDispersao(
                        rotulo="Alta do custo em 12 meses", unidade="pct", casas=0
                    ),
                    corte_x=q(mediana([f.valor for f in com_alta])),
                    corte_y=q(corte_y, 1),
                    quadrantes=[
                        Quadrante(posicao="superior-esquerdo", rotulo="Compro pouco, custo subiu"),
                        Quadrante(posicao="superior-direito", rotulo="Compro muito, custo subiu"),
                        Quadrante(
                            posicao="inferior-esquerdo", rotulo="Compro pouco, custo estável"
                        ),
                        Quadrante(posicao="inferior-direito", rotulo="Compro muito, custo estável"),
                    ],
                    pontos=pontos,
                )
            )
        ],
        chamada=chamada,
    )


def _de_para(preco_kg: Decimal | None, sobe: Decimal) -> str | None:
    """ "R$ 41,80 → 43,89 por kg"."""
    if preco_kg is None:
        return None
    return f"R$ {numero(preco_kg, 2)} → {numero(preco_kg * (1 + sobe / CEM), 2)} por kg"


def tabela_margem_alvo(d: DadosPreco, lista: Sequence[Item]) -> CartaoTabela | None:
    atual = d.meses[-1]
    linhas_brutas = []
    for s, produtos in _secoes(d, lista).items():
        if s == SEM_SECAO:
            continue
        hoje = soma_mes(d, produtos, atual)
        m, alvo = margem(hoje.valor, hoje.custo), margem_media(d, produtos)
        if m is None or alvo is None or alvo >= CEM or m >= CEM:
            continue
        linhas_brutas.append((alvo - m, s, m, alvo, hoje))
    if not linhas_brutas:
        return None
    linhas_brutas.sort(key=lambda x: (-x[0], x[1]))
    linhas = []
    for gap, s, m, alvo, hoje in linhas_brutas:
        sobe = ((1 - m / CEM) / (1 - alvo / CEM) - 1) * CEM
        cai = ((1 - alvo / CEM) / (1 - m / CEM) - 1) * CEM
        abaixo = gap > 0
        tom: Status = (
            "saudavel" if not abaixo else "critico" if gap >= TOLERANCIA_MARGEM else "atencao"
        )
        preco_kg = hoje.valor / hoje.quantidade if hoje.quantidade > 0 else None
        celulas = [
            Celula(valor=rotulo(s), sub=f"alvo {pct_texto(alvo)}"),
            Celula(valor=pct(m), negrito=True, tom=tom),
        ]
        if abaixo:
            celulas += [
                Celula(
                    valor=pct(sobe),
                    com_sinal=True,
                    sub=_de_para(preco_kg, sobe),
                ),
                Celula(valor=pct(cai)),
            ]
        else:
            celulas += [
                Celula(valor="acima do alvo", tom="apagado"),
                Celula(valor="—", tom="apagado"),
            ]
        linhas.append(LinhaTabela(celulas=celulas, status="critico" if tom == "critico" else None))
    gap, s, m, alvo, _ = linhas_brutas[0]
    chamada = None
    if gap > 0:
        sobe = ((1 - m / CEM) / (1 - alvo / CEM) - 1) * CEM
        cai = ((1 - alvo / CEM) / (1 - m / CEM) - 1) * CEM
        chamada = Chamada(
            status="critico" if gap >= TOLERANCIA_MARGEM else "atencao",
            texto=[
                Trecho(texto=rotulo(s), destaque=True),
                Trecho(texto=f": {_pp(gap)} abaixo do alvo, "),
                Trecho(texto=f"{_sinal(sobe)} no preço", destaque=True),
                Trecho(texto=" ou "),
                Trecho(texto=f"{_sinal(cai)} no custo", destaque=True),
                Trecho(texto=" de compra."),
            ],
        )
    return CartaoTabela(
        id="margem-alvo",
        tipo="tabela",
        variante="compacta",
        largura=5,
        titulo="Preço contra a margem-alvo",
        subtitulo=(
            "Quanto o preço médio precisa subir, ou o custo cair, para cada seção chegar à "
            "margem-alvo"
        ),
        colunas=[
            ColunaTabela(rotulo="Seção", alinhar="esquerda"),
            ColunaTabela(rotulo="Margem"),
            ColunaTabela(rotulo="Preço sobe"),
            ColunaTabela(rotulo="ou custo cai", ocultar_no_celular=True),
        ],
        linhas=linhas,
        chamada=chamada,
    )


def _motivo(m: str | None) -> str:
    return rotulo(m) if m else SEM_MOTIVO


def cartao_motivos(d: DadosPreco, devolucoes: Sequence[Devolucao]) -> CartaoBarrasHorizontais:
    por: dict[str, Decimal] = {}
    for x in devolucoes:
        por[_motivo(x.motivo)] = por.get(_motivo(x.motivo), ZERO) + x.valor
    ordem = sorted(por.items(), key=lambda x: (-x[1], x[0]))
    itens = [BarraHorizontal(rotulo=k, valor=q(v)) for k, v in ordem[:MOTIVOS]]
    if len(ordem) > MOTIVOS:
        resto = sum((v for _, v in ordem[MOTIVOS:]), ZERO)
        itens.append(
            BarraHorizontal(rotulo=f"Outros {len(ordem) - MOTIVOS} motivos", valor=q(resto))
        )
    total = sum(por.values(), ZERO)
    subtitulo = f"Últimos 3 meses · {moeda(total)} devolvidos"
    if d.total3 > 0:
        subtitulo += f", {pct_texto(total / d.total3 * CEM)} das vendas"
    return CartaoBarrasHorizontais(
        id="devolucoes-motivo",
        tipo="barras-horizontais",
        largura=5,
        titulo="Devoluções por motivo",
        subtitulo=subtitulo,
        escala=Escala(unidade="brl"),
        itens=itens,
    )


def _status_devolucao(p: Decimal | None) -> Status | None:
    if p is None or p < DEVOLUCAO_ATENCAO:
        return None
    return "critico" if p >= DEVOLUCAO_CRITICO else "atencao"


def tabela_devolucoes(
    d: DadosPreco, devolucoes: Sequence[Devolucao], compras: Sequence[CompraFornecedorItem]
) -> CartaoTabela | None:
    por: dict[str, list[Devolucao]] = {}
    for x in devolucoes:
        if x.produto:
            por.setdefault(x.produto, []).append(x)
    if not por:
        return None
    principal: dict[str, str] = {}
    for c in sorted(compras, key=lambda c: -c.valor):
        principal.setdefault(c.produto, d.nomes.get(c.fornecedor) or c.fornecedor)
    soma = {p: sum((x.valor for x in xs), ZERO) for p, xs in por.items()}
    ordem = sorted(soma, key=lambda p: (-soma[p], p))[:NA_TABELA_DEVOLUCOES]
    linhas = []
    chamada = None
    for p in ordem:
        xs = por[p]
        motivos: dict[str, Decimal] = {}
        for x in xs:
            motivos[_motivo(x.motivo)] = motivos.get(_motivo(x.motivo), ZERO) + x.valor
        motivo = max(motivos.items(), key=lambda m: (m[1], m[0] != SEM_MOTIVO))[0]
        venda = d.venda3.get(p, ZERO)
        parte = soma[p] / venda * CEM if venda > 0 else None
        quilos = sum((x.quantidade for x in xs), ZERO)
        linhas.append(
            LinhaTabela(
                celulas=[
                    Celula(valor=d.nome(p), sub=rotulo(d.secao(p))),
                    Celula(
                        valor=Valor(valor=q(soma[p]), unidade="brl", casas_mil=1),
                        sub=f"{numero(quilos)} kg" if quilos > 0 else None,
                    ),
                    Celula(valor=pct(parte), fundo=_status_devolucao(parte))
                    if parte is not None
                    else Celula(valor="—", tom="apagado"),
                    Celula(valor=motivo, sub=principal.get(p)),
                ]
            )
        )
        if chamada is None and parte is not None and parte >= DEVOLUCAO_ATENCAO:
            texto = [
                Trecho(texto=d.nome(p), destaque=True),
                Trecho(
                    texto=(
                        f" volta {pct_texto(parte)} do que vende, principalmente por "
                        f"{motivo.lower()}: "
                    )
                ),
                Trecho(texto=f"{moeda(soma[p])}", destaque=True),
                Trecho(texto=" em 3 meses."),
            ]
            if p in principal:
                texto.append(Trecho(texto=f" Leve ao {principal[p]} junto com o preço."))
            chamada = Chamada(status=_status_devolucao(parte) or "atencao", texto=texto)
    return CartaoTabela(
        id="devolucoes-produto",
        tipo="tabela",
        variante="compacta",
        largura=7,
        titulo="Os produtos que mais voltam",
        subtitulo=(
            "Últimos 3 meses, do maior valor devolvido para o menor, com o motivo principal e o "
            "fornecedor"
        ),
        colunas=[
            ColunaTabela(rotulo="Produto", alinhar="esquerda"),
            ColunaTabela(rotulo="Devolvido"),
            ColunaTabela(rotulo="% das vendas"),
            ColunaTabela(
                rotulo="Motivo principal e fornecedor", alinhar="esquerda", ocultar_no_celular=True
            ),
        ],
        linhas=linhas,
        chamada=chamada,
    )


def kpis(d: DadosPreco, lista: Sequence[Item]) -> list[Kpi]:
    todos = list(d.vendas)
    atual = d.meses[-1]
    hoje = soma_mes(d, todos, atual)
    saida: list[Kpi] = []
    m = margem(hoje.valor, hoje.custo)
    media = margem_media(d, todos)
    if m is not None:
        contexto = f"até {d.ref:%d/%m}" if d.parcial else "no mês"
        status: Status | None = None
        if media is not None:
            contexto += f"; média de 12 meses: {pct_texto(media)}"
            status = (
                "saudavel"
                if m >= media
                else "atencao"
                if m >= media - TOLERANCIA_MARGEM
                else "critico"
            )
        saida.append(Kpi(rotulo="Margem bruta", valor=pct(m), contexto=contexto, status=status))
    altas = cesta(d, todos, atual)
    if altas is not None:
        preco, custo = altas
        contexto = "mesma cesta de itens"
        pior = _secao_que_mais_perdeu(d, _secoes(d, lista))
        if pior is not None:
            contexto += f"; {rotulo(pior[0]).lower()} {_sinal(pior[1][1])}"
        saida.append(Kpi(rotulo="Alta do custo em 12 meses", valor=pct(custo), contexto=contexto))
        repasse = preco / custo * CEM if custo > 0 else None
        saida.append(
            Kpi(
                rotulo="Alta do preço em 12 meses",
                valor=pct(preco),
                contexto=(
                    f"repassou {pct_texto(repasse, 0)} da alta do custo"
                    if repasse is not None
                    else "o custo não subiu"
                ),
                status=None if repasse is None else _status_altas(preco, custo),
            )
        )
    perderam = [i for i in lista if i.margem_hoje < i.margem_antes]
    perda = sum((i.efeito for i in perderam if i.efeito < 0), ZERO)
    contexto = f"{moeda(-perda)} a menos por mês"
    if perderam:
        secao, n = Counter(i.secao for i in perderam).most_common(1)[0]
        contexto += f"; {n} {'é' if n == 1 else 'são'} de {rotulo(secao).lower()}"
    saida.append(
        Kpi(
            rotulo="Itens que perderam margem",
            valor=qtd(Decimal(len(perderam))),
            contexto=contexto,
            status="critico" if perderam else "saudavel",
        )
    )
    return saida


def montar_conteudo(d: DadosPreco, pedidos: Mapping[str, str | None]) -> Conteudo:
    """O painel a partir dos dados lidos (função pura). `pedidos`: o `recorte`."""
    lista = itens(d)
    filtro = filtro_recorte(d, lista)
    escolhido = escolher(filtro, pedidos.get("recorte"))
    recorte = escolhido[0] if escolhido else TODAS
    if not lista:
        return Conteudo(filtros=[filtro.filtro])
    compras = compras_por_item(d)
    forn = fornecedores(d, compras)
    altas = cesta(d, list(d.vendas), d.meses[-1])
    cartoes: list[Cartao | None] = [
        cartao_preco_custo(d, lista, recorte, compras),
        lista_itens(d, lista, compras),
        cartao_fornecedores(d, forn, altas[1] if altas else None),
        tabela_margem_alvo(d, lista),
    ]
    if d.devolucoes:
        cartoes += [cartao_motivos(d, d.devolucoes), tabela_devolucoes(d, d.devolucoes, compras)]
    return Conteudo(
        filtros=[filtro.filtro],
        kpis=kpis(d, lista),
        cartoes=em_fileiras([c for c in cartoes if c is not None]),
    )


# ---------- leitura ----------

CAMPOS_DEVOLUCAO: Mapping[str, tuple[str, Tipo]] = {
    "dia": ("data", "data"),
    "valor": ("valor", "numero"),
    "produto": ("produto", "texto"),
    "motivo": ("motivo", "texto"),
    "quantidade": ("quantidade", "numero"),
}
CAMPOS_CADASTRO: Mapping[str, tuple[str, Tipo]] = {
    k: CAMPOS_ITEM[k] for k in ("codigo", "nome", "secao")
}


def _consultas(ctx: ContextoConsolidado, ref: date) -> dict[str, Consulta] | None:
    """As consultas da tela, numa ida. None sem vendas com produto e quantidade."""
    conn = ctx.sessao.conn
    c = ctx.cliente_id
    vendas = [
        t
        for t in tabelas_do_cliente(conn, c, "f_vendas_", COLUNAS_VENDAS_PAINEL)
        if coluna(t, "produto")
        and coluna(t, "quantidade")
        and coluna(t, "valor")
        and coluna(t, "data")
    ]
    if not vendas:
        return None
    itens_ = [
        t for t in tabelas_do_cliente(conn, c, "d_bitem_", COLUNAS_ITEM) if coluna(t, "codigo")
    ]
    compras = [
        t
        for t in tabelas_do_cliente(conn, c, "f_compras_", COLUNAS_COMPRAS)
        if coluna(t, "data")
        and coluna(t, "fornecedor")
        and coluna(t, "produto")
        and coluna(t, "quantidade")
        and (coluna(t, "valor") or coluna(t, "custo_unitario"))
    ]
    cadastro = [
        t
        for t in tabelas_do_cliente(conn, c, "d_fornecedor_", COLUNAS_FORNECEDOR)
        if coluna(t, "codigo")
    ]
    devolucoes = [
        t
        for t in tabelas_do_cliente(conn, c, "f_devolucao_", COLUNAS_DEVOLUCAO_PRODUTO)
        if coluna(t, "data") and coluna(t, "valor") and coluna(t, "produto")
    ]
    filtro = filtro_empresa(ctx)
    inicio = mes_menos(ref.replace(day=1), MESES - 1)
    p = parametros(ctx, ref=ref, inicio=inicio, tres=menos_meses(ref, 3))
    v = selecao(vendas, CAMPOS_VENDAS, filtro)
    consultas: dict[str, Consulta] = {
        "vendas": (
            sql.SQL(
                """
                select produto, date_trunc('month', dia)::date as mes, sum(valor) as valor,
                       sum(coalesce(custo, 0)) as custo, sum(quantidade) as quantidade
                  from ({v}) v
                 where produto is not null and dia >= %(inicio)s and dia <= %(ref)s
                 group by 1, 2
                """
            ).format(v=v),
            p,
        ),
        "venda3": (
            sql.SQL(
                """
                select produto, sum(valor) as valor
                  from ({v}) v
                 where dia > %(tres)s and dia <= %(ref)s
                 group by 1
                """
            ).format(v=v),
            p,
        ),
    }
    if itens_:
        consultas["itens"] = (
            sql.SQL(
                """
                select distinct on (codigo) codigo, nome, secao
                  from ({i}) i
                 where codigo is not null
                 order by codigo, nome is null
                """
            ).format(i=selecao(itens_, CAMPOS_CADASTRO, filtro)),
            p,
        )
    if compras:
        consultas["compras"] = (
            sql.SQL(
                """
                select fornecedor, produto, date_trunc('month', dia)::date as mes,
                       sum(coalesce(valor, quantidade * custo_unitario)) as valor,
                       sum(quantidade) as quantidade
                  from ({c}) c
                 where fornecedor is not null and produto is not null
                   and dia >= %(inicio)s and dia <= %(ref)s
                 group by 1, 2, 3
                """
            ).format(c=selecao(compras, CAMPOS_COMPRAS, filtro)),
            p,
        )
    if cadastro:
        consultas["fornecedores"] = (
            sql.SQL(
                """
                select distinct on (codigo) codigo, coalesce(nome, razao) as nome
                  from ({f}) f
                 where codigo is not null
                 order by codigo, nome is null, razao is null
                """
            ).format(f=selecao(cadastro, CAMPOS_FORNECEDOR, filtro)),
            p,
        )
    if devolucoes:
        consultas["devolucoes"] = (
            sql.SQL(
                """
                select produto, motivo, sum(abs(valor)) as valor,
                       sum(abs(coalesce(quantidade, 0))) as quantidade
                  from ({d}) d
                 where dia > %(tres)s and dia <= %(ref)s and valor is not null
                 group by 1, 2
                """
            ).format(d=selecao(devolucoes, CAMPOS_DEVOLUCAO, filtro)),
            p,
        )
    return consultas


def dados_das_linhas(ref: date, linhas: Mapping[str, list[Any]]) -> DadosPreco:
    vendas: dict[str, dict[date, Mensal]] = {}
    for r in linhas["vendas"]:
        vendas.setdefault(r["produto"], {})[r["mes"]] = Mensal(
            valor=r["valor"] or ZERO, custo=r["custo"] or ZERO, quantidade=r["quantidade"] or ZERO
        )
    venda3 = {r["produto"]: r["valor"] or ZERO for r in linhas["venda3"] if r["produto"]}
    return DadosPreco(
        ref=ref,
        itens={
            r["codigo"]: (rotulo(r["nome"]) if r["nome"] else f"Produto {r['codigo']}", r["secao"])
            for r in linhas.get("itens", [])
        },
        vendas=vendas,
        venda3=venda3,
        total3=sum((r["valor"] or ZERO for r in linhas["venda3"]), ZERO),
        compras=[
            CompraMes(
                fornecedor=r["fornecedor"],
                produto=r["produto"],
                mes=r["mes"],
                valor=r["valor"] or ZERO,
                quantidade=r["quantidade"] or ZERO,
            )
            for r in linhas.get("compras", [])
        ],
        nomes={r["codigo"]: rotulo(r["nome"]) for r in linhas.get("fornecedores", []) if r["nome"]},
        devolucoes=(
            [
                Devolucao(
                    produto=r["produto"],
                    motivo=r["motivo"],
                    valor=r["valor"] or ZERO,
                    quantidade=r["quantidade"] or ZERO,
                )
                for r in linhas["devolucoes"]
            ]
            if "devolucoes" in linhas
            else None
        ),
    )


def ler_dados(ctx: ContextoConsolidado, ref: date) -> DadosPreco | None:
    """Tudo o que a tela lê, numa ida ao banco. None sem vendas com produto e quantidade."""
    consultas = _consultas(ctx, ref)
    if consultas is None:
        return None
    return dados_das_linhas(ref, em_uma_ida(ctx.sessao.conn, consultas))


def montar(
    ctx: ContextoConsolidado,
    escolhido: date | None,
    carga: UltimaCarga,
    pedidos: Mapping[str, str | None],
    a_decidir: bool = False,
) -> Conteudo:
    """O retrato até a carga (`escolhido` não vale: a tela não tem mês). Sem vendas com
    quantidade: nenhum filtro vale. Mês da carga ainda sem venda (o dia 1º, ou o sistema do
    cliente atrasado): o retrato vai até o fim do mês anterior, com uma ida a mais ao banco."""
    ref = carga.data_snapshot
    dados = ler_dados(ctx, ref)
    if dados is not None and not tem_venda_no_mes(dados):
        dados = ler_dados(ctx, ref.replace(day=1) - timedelta(days=1))
    if dados is None:
        if pedidos.get("recorte") not in (None, TODAS):
            escolher(None, pedidos.get("recorte"))
        return Conteudo()
    return montar_conteudo(dados, pedidos)
