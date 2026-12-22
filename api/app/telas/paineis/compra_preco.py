"""Painel Compra × preço (CMP-02, "Módulo Distribuidora"; só com unidade do setor
Distribuidora, app/seguranca/setores.py): 4 destaques no padrão M3.8, preço e custo mês a
mês (com o seletor de seção ou item), onde a margem caiu item a item, os fornecedores, o preço
contra a margem-alvo e as devoluções por produto.

É o retrato até a carga, como o Compras: sem `mes`. A montagem é a função pura
`montar_conteudo`, sobre os dados de `ler_dados`. Filtro: `recorte` (todas, uma seção ou um
item), o seletor com busca no cartão `preco-custo`; as opções vêm todas na resposta, com a
seção e a família ao lado do nome (o front busca nos dois).

REGRAS PROVISÓRIAS (do mockup M3.2.0, pacote 04: ficha 6.3 do manual M3.1, comitê de 26/11,
regras D-09, D-10 e D-18; confirmar com a LANN, ver TODO.md):

- **Meses:** do mês de um ano antes ao mês da carga (13 pontos; o último, aberto, até a
  data da carga). "Em 12 meses" é o mês da carga contra o mesmo mês de um ano antes; "3
  meses", contra o terceiro mês antes. Se o mês da carga ainda não tem item para comparar
  (nenhum vendido, com preço, nele e no mesmo mês de um ano antes: o começo do mês), tudo vai
  até o fim do mês anterior, que passa a ser o "mês da carga".
- **Preço e custo médios** de um item no mês: valor ÷ quantidade e custo ÷ quantidade das
  vendas. **Por kg:** por enquanto, a quantidade de todo item conta como kg (o cadastro ainda
  não diz a unidade de venda, regra D-10).
- **Mesma cesta** (seção ou empresa): Laspeyres com as quantidades do primeiro mês, só com os
  itens vendidos no primeiro mês e no mês do ponto (item novo ou que saiu fica fora). A
  margem da faixa de baixo é a margem bruta de todos os itens do recorte no mês.
- **Item da lista:** vendido no primeiro mês e no mês da carga. **Efeito na margem** = (margem
  de hoje − margem de um ano antes) × venda média por mês dos 3 meses fechados. A lista vem
  do item que mais perdeu em reais, até 50 linhas (cada uma leva o gráfico na abertura).
- **Item do seletor:** todo item com preço de venda (valor e quantidade) em algum dos 13 meses.
  Sem preço no primeiro mês ou no mês da carga, o cartão mostra os meses que existem e diz que
  falta base para comparar os 12 meses, sem variação nem status. A chave dos 80% conta as
  opções do seletor.
- **Curva A:** os itens que fazem 80% da venda dos últimos 12 meses (com o que passa dos 80%).
- **Fornecedores:** compras de 12 meses (f_compras_*, como no Compras). A alta do custo de
  compra compara o custo unitário médio dos dois primeiros meses da série com o dos dois
  últimos, item a item, ponderada pelo valor recente; o repasse é a alta do preço de venda
  dos mesmos itens (mesma ponderação) sobre a alta do custo: menos de 55%, vermelho; até 90%,
  âmbar; mais, azul.
- **Margem-alvo** (D-09): a margem média dos 12 meses fechados da seção. Preço para o alvo =
  custo ÷ (1 − alvo); o custo para o alvo, o caminho inverso com o preço de hoje.
- **Topo** (padrão M3.8, `ItemVgx` em `destaques`, `kpis` vazio): margem do mês contra a
  média de 12 meses (até 2 p.p. abaixo, atenção; mais, crítico); altas do custo (neutra) e
  do preço na mesma cesta, o repasse pinta o preço; itens que perderam margem (crítico com
  algum). Os textos de "Como o status é dado:" ficam em `REGRA_*`, aqui.
- **Cartões** no cabeçalho do padrão (`cabecalho="vgx"`), com a explicação de cada um
  (`EXPLICACAO_*`, aqui) e a leitura no `rodape` (sem `chamada`). PENDENTE: enquanto
  app/telas/paineis/explicacoes.py tiver textos para "compra-preco", o router troca a
  explicação destes cartões pelos de lá (o "compra-preco" de lá tem de ficar vazio).
- **Devoluções** (f_devolucao_* com produto, D-18): 3 meses, por produto (com o motivo que mais
  pesou), contra a venda dele nos mesmos 3 meses (âmbar a partir de 2%, vermelho a partir de
  5%).
"""

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from psycopg import sql

from app.core.db import em_uma_ida
from app.seguranca.acesso import ContextoConsolidado
from app.telas.calendario import menos_meses, ultimo_dia_do_mes
from app.telas.contrato import Status
from app.telas.moldura import UltimaCarga
from app.telas.padrao import ItemVgx, NomesTendencia, TendenciaVgx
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
    lidos,
    mediana,
    parametros,
    rotulo,
    selecao,
    slug,
    um_por_codigo,
)
from app.telas.paineis.carteira import (
    COLUNAS_DEVOLUCAO,
    DEVOLUCAO_ATENCAO,
    status_devolucao,
)
from app.telas.paineis.compras import (
    CAMPOS_COMPRAS,
    CAMPOS_FORNECEDOR,
    COLUNAS_COMPRAS,
    COLUNAS_FORNECEDOR,
)
from app.telas.paineis.contrato import (
    AberturaLista,
    BlocoAbertura,
    BuscaLista,
    Cartao,
    CartaoGraficos,
    CartaoLista,
    CartaoTabela,
    Celula,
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
from app.telas.paineis.formato import CEM, brl, cru, mes_ano, pct, pct_texto, q, qtd
from app.telas.regras_m38 import arredondado
from app.telas.visao_geral.contra_referencia import rotulo_eixo
from app.telas.visao_geral.contrato import Trecho, Valor
from app.telas.visao_geral.texto import moeda, numero
from app.telas.visao_geral.vendas import filtro_empresa, mes_menos, tabelas_do_cliente

ZERO = Decimal(0)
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
SEM_MOTIVO = "Sem motivo"
SEM_SECAO = "Sem seção"
TODAS = "todas"
COLUNAS_DEVOLUCAO_PRODUTO: Mapping[str, str] = {
    **COLUNAS_DEVOLUCAO,
    "produto": "en_codigoproduto",
    "quantidade": "en_quantidade",
}
NOMES = NomesPrecoCusto(preco="Preço médio", custo="Custo médio", margem="Margem bruta")
# meses do minigráfico do topo
MESES_TENDENCIA = 6
# limites do padrão M3.8 (regras-m38): linha curta do topo e nome de item de legenda
CURTO_MAX = 34

# ---------- regras e explicações (provisórias, do mockup; ajustáveis por empresa) ----------

REGRA_MARGEM_MES = (
    "Margem do mês contra a média dos 12 meses fechados: saudável na média ou acima; atenção "
    "até 2 p.p. abaixo; crítico mais de 2 p.p. abaixo. Regra provisória do mockup: os limites "
    "vão ser ajustáveis por empresa."
)
REGRA_REPASSE = (
    "Quanto da alta do custo foi para o preço, na mesma cesta: saudável se o preço subiu "
    "tanto quanto o custo ou mais; atenção com repasse de 55% a 100%; crítico abaixo de 55%. "
    "Regra provisória do mockup: os limites vão ser ajustáveis por empresa."
)
REGRA_ITENS = (
    "Crítico quando algum item tem margem menor que a do mesmo mês de um ano antes; saudável "
    "quando nenhum tem. Regra provisória do mockup: ajustável por empresa."
)
EXPLICACAO_ITENS = (
    "Pense numa feira em que cada barraca vende um produto: aqui está, item a item, quanto o "
    "custo e o preço subiram em 12 meses e o que isso fez com a margem. O custo fica em "
    "vermelho quando subiu mais que o preço; a margem, em vermelho quando caiu 2 p.p. ou mais "
    "e em laranja quando caiu menos. O efeito na margem é quanto a margem de hoje rende por "
    "mês a mais (azul) ou a menos (vermelho) que a de um ano antes, sobre a venda média dos "
    "últimos 3 meses. Comece pelo topo: a lista vem do item que mais perdeu em reais, com o "
    "motivo embaixo do nome; clique para ver o histórico e os fornecedores."
)
EXPLICACAO_FORNECEDORES = (
    "Pense nos fornecedores como as bancas onde você faz a feira: quanto mais à direita, mais "
    "você compra ali; quanto mais alto, mais o custo dos itens que vêm dela subiu em 12 meses. "
    "O tamanho da bolha é o volume comprado e a cor diz quanto dessa alta foi para o seu preço "
    "de venda: azul, 90% ou mais; laranja, de 55% a 90%; vermelho, menos de 55%. As linhas "
    "cruzadas são a mediana do volume e a alta do custo da empresa. Preocupe-se com as bolhas "
    "vermelhas grandes no alto à direita: é com elas que se negocia primeiro."
)
EXPLICACAO_MARGEM_ALVO = (
    "Pense no alvo como o nível de sempre: a margem-alvo de cada seção é a média dos seus "
    "últimos 12 meses, e a tabela diz o caminho para voltar a ela. Preço sobe é quanto o preço "
    "médio teria de subir com o custo de hoje; ou custo cai, quanto o custo de compra teria de "
    "cair com o preço de hoje. A margem fica em vermelho com 2 p.p. ou mais abaixo do alvo, em "
    "laranja abaixo por menos e em azul no alvo ou acima. A tabela começa pela seção mais "
    "longe do alvo, e o sinal no canto é o dela."
)
EXPLICACAO_DEVOLUCOES = (
    "Pense num cliente que devolve parte do que comprou: aqui está, produto a produto, quanto "
    "voltou nos últimos 3 meses e quanto isso é do que ele vendeu. O percentual fica em "
    "laranja a partir de 2% das vendas e em vermelho a partir de 5%; o sinal no canto é o do "
    "pior produto. Embaixo do nome vem o motivo que mais pesou em valor, e a última coluna é o "
    "fornecedor principal. Preocupe-se com o produto que volta muito pelo mesmo motivo: leve o "
    "caso ao fornecedor junto com o preço."
)


def explicacao_preco_custo(base: str, item: bool, comparavel: bool = True) -> str:
    """O "i" do cartão de preço e custo: na mesma cesta (seção ou todas) ou de um item;
    `comparavel`: o item tem preço no primeiro mês e no mês da carga."""
    if item and not comparavel:
        return (
            "Pense na etiqueta de preço do item e na nota do fornecedor, mês a mês: a linha "
            "azul é o preço médio de venda por kg e a laranja, o custo médio por kg, em reais, "
            "só nos meses com venda. O espaço entre as duas é a margem por kg, e a linha de "
            f"baixo é a margem bruta do item. Sem preço de venda em {base} ou no mês da carga, "
            "não dá para dizer quanto o custo e o preço subiram em 12 meses, e o cartão fica "
            "sem o sinal do repasse."
        )
    if item:
        return (
            "Pense na etiqueta de preço do item e na nota do fornecedor, mês a mês: a linha "
            "azul é o preço médio de venda por kg e a laranja, o custo médio por kg, em reais. "
            "O espaço entre as duas é a margem por kg, e a linha de baixo é a margem bruta do "
            "item, com o tracejado da média de 12 meses. O sinal no canto segue o repasse: "
            "azul se o preço subiu tanto quanto o custo, laranja se repassou de 55% a 100% da "
            "alta, vermelho abaixo de 55%. Preocupe-se quando as linhas se aproximam."
        )
    return (
        "Pense no carrinho do mês: os mesmos itens, nas mesmas quantidades, comprados todo "
        f"mês. As linhas mostram quanto o preço de venda (azul) e o custo (laranja) desse "
        f"carrinho subiram desde {base}; item novo ou que saiu fica fora, para a troca de mix "
        "não parecer reajuste. A área entre as duas é a alta do custo que não foi para o preço, "
        "e a linha de baixo é a margem bruta, com o tracejado da média de 12 meses. O sinal no "
        "canto segue o repasse: azul se o preço subiu tanto quanto o custo, laranja de 55% a "
        "100%, vermelho abaixo de 55%. Escolha uma seção ou um item no seletor para ver de perto."
    )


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
    # código → família do cadastro (en_grupo), para a busca do seletor
    familias: Mapping[str, str] = field(default_factory=dict)
    # produto → mês → vendas
    vendas: Mapping[str, Mapping[date, Mensal]] = field(default_factory=dict)
    # valor vendido nos 3 meses, por produto
    venda3: Mapping[str, Decimal] = field(default_factory=dict)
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


def _pp(v: Decimal, sinal: bool = False) -> str:
    """ "3,4 p.p."; com `sinal`, "+0,2 p.p." ou "−1,4 p.p." (U+2212)."""
    v = arredondado(v, 1)
    frente = ("+" if v > 0 else "−" if v < 0 else "") if sinal else ("−" if v < 0 else "")
    return f"{frente}{numero(abs(v), 1)} p.p."


def _parcial(d: DadosPreco) -> str | None:
    return f"até {d.ref:%d/%m}" if d.parcial else None


def _titulo_mes(d: DadosPreco, mes: date) -> str | None:
    """Só no mês aberto ("out-26, até 12/10"); nos outros, o rótulo basta."""
    if mes == d.meses[-1] and d.parcial:
        return f"{rotulo_eixo(mes)}, até {d.ref:%d/%m}"
    return None


def _legenda(d: DadosPreco, modo: str, mes_aberto: bool = True) -> list[ItemLegenda]:
    """`mes_aberto`: o mês da carga está no gráfico."""
    legenda = [
        ItemLegenda(nome="Preço médio", marca="linha-azul"),
        ItemLegenda(nome="Custo médio", marca="linha-laranja"),
        ItemLegenda(nome="Custo não repassado", marca="area-alta")
        if modo == "variacao"
        else ItemLegenda(nome="Margem por kg", marca="area-margem"),
        ItemLegenda(nome="Margem bruta", marca="linha"),
    ]
    if d.parcial and mes_aberto:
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
    """Preço e custo por kg nos meses com venda; None sem nenhum. Com um mês só, um ponto."""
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
    if not pontos:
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
        parcial=_parcial(d) if pontos[-1].parcial else None,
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


def meses_com_preco(d: DadosPreco, produto: str) -> list[date]:
    serie = d.vendas.get(produto, {})
    return [m for m in d.meses if m in serie and serie[m].preco is not None]


def _sub_do_item(d: DadosPreco, produto: str) -> str:
    """ "Bovinos · Dianteiro": a seção e a família. O front busca neste texto e no nome."""
    secao, familia = rotulo(d.secao(produto)), rotulo(d.familias.get(produto) or "")
    return secao if slug(familia) in ("", slug(secao)) else f"{secao} · {familia}"


def filtro_recorte(d: DadosPreco, lista: Sequence[Item]) -> Opcoes:
    """Todas as seções, cada seção e cada item com preço em algum mês da janela: pela venda do
    mês da carga e, sem ela, pela dos 13 meses."""
    secoes = [s for s in _secoes(d, lista) if s != SEM_SECAO]
    a = curva_a(d)
    atual = d.meses[-1]
    produtos = [p for p in d.vendas if meses_com_preco(d, p)]

    def ordem(p: str) -> tuple[Decimal, Decimal, str]:
        serie = d.vendas[p]
        hoje = serie[atual].valor if atual in serie else ZERO
        return -hoje, -sum((serie[m].valor for m in d.meses if m in serie), ZERO), d.nome(p)

    opcoes = [
        OpcaoFiltro(id=TODAS, rotulo="Todas as seções", grupo="secao"),
        *(OpcaoFiltro(id=slug(s), rotulo=rotulo(s), grupo="secao") for s in secoes),
        *(
            OpcaoFiltro(
                id=p, rotulo=d.nome(p), grupo="item", sub=_sub_do_item(d, p), curva_a=p in a
            )
            for p in sorted(produtos, key=ordem)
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
                    itens=sum(1 for p in produtos if p in a),
                    total=len(produtos),
                )
            ),
        ),
        valores={o.id: (o.id,) for o in opcoes if o.id != TODAS},
    )


def _pct(v: Decimal, casas: int = 1) -> str:
    """ "33,3%", com o sinal de menos (U+2212) no negativo."""
    return ("−" if arredondado(v, casas) < 0 else "") + pct_texto(abs(v), casas)


def _status_altas(preco: Decimal, custo: Decimal) -> Status:
    """O repasse (REGRA_REPASSE), sobre as altas como aparecem (uma casa)."""
    preco, custo = arredondado(preco, 1), arredondado(custo, 1)
    if custo <= 0 or preco >= custo:
        return "saudavel"
    return "critico" if preco / custo * CEM < REPASSE_CRITICO else "atencao"


def _nome_fornecedor(d: DadosPreco, codigo: str) -> str:
    return d.nomes.get(codigo) or f"Fornecedor {codigo}"


def _leitura_sem_base(d: DadosPreco, produto: str, meses: Sequence[date]) -> list[Trecho]:
    """O rodapé do item sem preço no primeiro mês ou no mês da carga: o que falta e o que há,
    sem variação. `meses`: os com preço (ao menos um)."""
    faltam = [f"em {mes_ano(m)}" for m in (d.meses[0], d.meses[-1]) if m not in meses]
    ultimo = d.vendas[produto][meses[-1]]
    m = _pct(margem(ultimo.valor, ultimo.custo) or ZERO)
    if len(meses) == 1:
        existe = (
            f" Só {mes_ano(meses[0])} tem venda: preço de {_kg(ultimo.preco or ZERO)}, custo "
            f"de {_kg(ultimo.custo_unitario or ZERO)} e margem de {m}."
        )
    else:
        existe = (
            f" O gráfico mostra os meses com venda, de {mes_ano(meses[0])} a "
            f"{mes_ano(meses[-1])}; no último, a margem foi de {m}."
        )
    return [
        Trecho(texto=f"{d.nome(produto)}: falta base para comparar os 12 meses.", destaque=True),
        Trecho(texto=f" Sem preço de venda {' e '.join(faltam)}."),
        Trecho(texto=existe),
    ]


def cartao_preco_custo(
    d: DadosPreco,
    lista: Sequence[Item],
    recorte: str,
    compras: Sequence[CompraFornecedorItem],
) -> CartaoGraficos | None:
    secoes = _secoes(d, lista)
    por_slug = {slug(s): s for s in secoes}
    base = rotulo_eixo(d.meses[0])
    # o item escolhido; com preço no primeiro mês e no mês da carga, também está na lista
    meses = meses_com_preco(d, recorte)
    item = next((i for i in lista if i.codigo == recorte), None)
    status: Status | None = None
    rodape: list[Trecho] | None = None
    if meses:
        grafico = grafico_reais(d, recorte)
        modo = "reais"
        subtitulo = f"{d.nome(recorte)} · {rotulo(d.secao(recorte))} · em reais por kg"
        if item is None:
            rodape = _leitura_sem_base(d, recorte, meses)
        else:
            status = _status_altas(item.alta_preco, item.alta_custo)
            rodape = [
                Trecho(
                    texto=(
                        f"{item.nome}: custo {_sinal(item.alta_custo)} e preço "
                        f"{_sinal(item.alta_preco)} em 12 meses."
                    ),
                    destaque=True,
                ),
                Trecho(
                    texto=f" Margem de {_pct(item.margem_antes)} para {_pct(item.margem_hoje)}."
                ),
            ]
        principais = sorted((c for c in compras if c.produto == recorte), key=lambda c: -c.valor)
        if principais:
            p = principais[0]
            rodape.append(
                Trecho(
                    texto=(
                        f" Principal fornecedor: {_nome_fornecedor(d, p.fornecedor)}, "
                        f"{moeda(p.valor)} em 12 meses."
                    )
                )
            )
    else:
        nome = por_slug.get(recorte) if recorte != TODAS else None
        produtos = secoes[nome] if nome else [p for ps in secoes.values() for p in ps]
        grafico = grafico_variacao(d, produtos)
        modo = "variacao"
        subtitulo = (
            f"{rotulo(nome) if nome else 'Todas as seções'} · alta desde {base}, na mesma cesta"
        )
        if grafico is not None:
            primeiro, ultimo = grafico.pontos[0], grafico.pontos[-1]
            preco, custo = Decimal(str(ultimo.preco)), Decimal(str(ultimo.custo))
            rodape = [
                Trecho(
                    texto=f"Em 12 meses, custo {_sinal(custo)} e preço {_sinal(preco)}.",
                    destaque=True,
                ),
                Trecho(
                    texto=(
                        f" A margem bruta foi de {_pct(Decimal(str(primeiro.margem)))} para "
                        f"{_pct(Decimal(str(ultimo.margem)))}."
                    )
                ),
            ]
            if nome is None:
                pior = _secao_que_mais_perdeu(d, secoes)
                if pior is not None:
                    s, (sp, sc) = pior
                    rodape.append(
                        Trecho(
                            texto=(
                                f" {rotulo(s)} é onde o custo mais passou do preço: custo "
                                f"{_sinal(sc)}, preço {_sinal(sp)}."
                            )
                        )
                    )
            status = _status_altas(preco, custo)
    if grafico is None:
        return None
    return CartaoGraficos(
        id="preco-custo",
        tipo="graficos",
        largura=12,
        cabecalho="vgx",
        titulo="Preço e custo, mês a mês",
        subtitulo=subtitulo,
        status=status,
        explicacao=explicacao_preco_custo(base, bool(meses), item is not None),
        legenda=_legenda(d, modo, not meses or meses[-1] == d.meses[-1]),
        graficos=[GraficoCartao(alto=True, grafico=grafico)],
        rodape=rodape,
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
    ColunaLista(rotulo="Custo, 12 meses", sub_no_celular=False, ordenavel=True),
    ColunaLista(rotulo="Preço, 12 meses", sub_no_celular=False, ordenavel=True),
    ColunaLista(rotulo="Margem", ordenavel=True),
    ColunaLista(rotulo="Efeito na margem", ocultar_no_celular=True, ordenavel=True),
    ColunaLista(rotulo="Fornecedor", alinhar="esquerda", ocultar_no_celular=True, ordenavel=True),
]


def _tom_margem(i: Item) -> Status | None:
    queda = i.margem_antes - i.margem_hoje
    if queda >= TOLERANCIA_MARGEM:
        return "critico"
    return "atencao" if queda > 0 else None


def motivo_item(i: Item) -> str | None:
    """O motivo do alerta, embaixo do nome do item: o custo que passou o preço ou a margem
    que caiu; None sem alerta."""
    if i.alta_custo > i.alta_preco:
        return "custo subiu mais que o preço"
    queda = arredondado(i.margem_antes, 1) - arredondado(i.margem_hoje, 1)
    if queda > 0:
        return f"margem caiu {_pp(queda)}"
    return None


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
                        sub=f"{rotulo(i.secao)} · "
                        + (motivo_item(i) or f"curva {'A' if i.curva_a else 'B ou C'}"),
                        ordem=i.nome,
                    ),
                    Celula(
                        valor=pct(i.alta_custo),
                        com_sinal=True,
                        tom="critico" if i.alta_custo > i.alta_preco else None,
                        sub=_sub_unitario(i.hoje.custo_unitario, alta_custo3),
                        ordem=cru(i.alta_custo),
                    ),
                    Celula(
                        valor=pct(i.alta_preco),
                        com_sinal=True,
                        sub=_sub_unitario(i.hoje.preco, alta_preco3),
                        ordem=cru(i.alta_preco),
                    ),
                    Celula(
                        valor=pct(i.margem_hoje),
                        negrito=True,
                        tom=_tom_margem(i),
                        sub=f"era {pct_texto(i.margem_antes)}",
                        ordem=cru(i.margem_hoje),
                    ),
                    Celula(
                        valor=Valor(valor=q(efeito), unidade="brl", casas_mil=1),
                        com_sinal=True,
                        tom="critico" if efeito < 0 else "saudavel" if efeito > 0 else None,
                        sub="por mês",
                        ordem=cru(efeito),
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
        cabecalho="vgx",
        titulo="Onde a margem caiu, item a item",
        subtitulo="Custo e preço em 12 meses, a margem de hoje e o efeito por mês. Clique no item",
        explicacao=EXPLICACAO_ITENS,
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
    rodape = None
    if criticos:
        nomes = " e ".join(f.nome for f in criticos)
        altas = " e ".join(_sinal(f.alta_custo or ZERO) for f in criticos)
        rodape = [
            Trecho(texto=f"{nomes}: negociar primeiro.", destaque=True),
            Trecho(
                texto=(
                    f" {moeda(sum((f.valor for f in criticos), ZERO))} comprados em 12 meses, "
                    f"custo {altas} e menos de {numero(REPASSE_CRITICO)}% da alta repassada "
                    "ao preço."
                )
            ),
        ]
    # a legenda só com as cores desenhadas, na ordem azul, laranja, vermelho
    presentes = {f.status for f in com_alta}
    legenda = [
        legenda_
        for status_, legenda_ in (
            (
                "saudavel",
                ItemLegenda(nome=f"{numero(REPASSE_ATENCAO)}% ou mais", marca="ponto-saudavel"),
            ),
            (
                "atencao",
                ItemLegenda(
                    nome=f"De {numero(REPASSE_CRITICO)}% a {numero(REPASSE_ATENCAO)}%",
                    marca="ponto-atencao",
                ),
            ),
            (
                "critico",
                ItemLegenda(
                    nome=f"Repassou menos de {numero(REPASSE_CRITICO)}%", marca="ponto-critico"
                ),
            ),
        )
        if status_ in presentes
    ]
    corte_y = (
        alta_empresa
        if alta_empresa is not None
        else mediana([f.alta_custo or ZERO for f in com_alta])
    )
    return CartaoGraficos(
        id="fornecedores",
        tipo="graficos",
        largura=7,
        cabecalho="vgx",
        titulo="Fornecedores: compra e alta do custo",
        subtitulo="12 meses. Tamanho: o volume comprado; cor: quanto da alta foi ao preço",
        explicacao=EXPLICACAO_FORNECEDORES,
        legenda=legenda,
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
        rodape=rodape,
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
        # a distância como aparece (uma casa), para a cor não discordar do número
        linhas_brutas.append((arredondado(alvo - m, 1), s, m, alvo, hoje))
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
        # sem fundo na linha (padrão M3.8): a cor fica só na margem
        linhas.append(LinhaTabela(celulas=celulas))
    gap, s, m, alvo, _ = linhas_brutas[0]
    rodape = None
    status: Status = "saudavel"
    if gap > 0:
        sobe = ((1 - m / CEM) / (1 - alvo / CEM) - 1) * CEM
        cai = ((1 - alvo / CEM) / (1 - m / CEM) - 1) * CEM
        status = "critico" if gap >= TOLERANCIA_MARGEM else "atencao"
        rodape = [
            Trecho(texto=f"{rotulo(s)}: {_pp(gap)} abaixo do alvo.", destaque=True),
            Trecho(texto=f" Dá {_sinal(sobe)} no preço ou {_sinal(cai)} no custo de compra."),
        ]
    return CartaoTabela(
        id="margem-alvo",
        tipo="tabela",
        variante="compacta",
        largura=5,
        cabecalho="vgx",
        titulo="Preço contra a margem-alvo",
        subtitulo="Quanto o preço sobe, ou o custo cai, para cada seção voltar ao alvo",
        status=status,
        explicacao=EXPLICACAO_MARGEM_ALVO,
        colunas=[
            ColunaTabela(rotulo="Seção", alinhar="esquerda"),
            ColunaTabela(rotulo="Margem"),
            ColunaTabela(rotulo="Preço sobe"),
            ColunaTabela(rotulo="ou custo cai", ocultar_no_celular=True),
        ],
        linhas=linhas,
        limite=LIMITE_LISTA,
        rodape=rodape,
    )


def _motivo(m: str | None) -> str:
    return rotulo(m) if m else SEM_MOTIVO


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
    # todos, do maior valor devolvido para o menor; o status e o rodapé olham os
    # `LIMITE_LISTA` primeiros, os que o front mostra antes do "Ver mais"
    ordem = sorted(soma, key=lambda p: (-soma[p], p))
    linhas = []
    rodape: list[Trecho] | None = None
    piores: list[Status] = []
    for i, p in enumerate(ordem):
        visivel = i < LIMITE_LISTA
        xs = por[p]
        motivos: dict[str, Decimal] = {}
        for x in xs:
            motivos[_motivo(x.motivo)] = motivos.get(_motivo(x.motivo), ZERO) + x.valor
        motivo = max(motivos.items(), key=lambda m: (m[1], m[0] != SEM_MOTIVO))[0]
        venda = d.venda3.get(p, ZERO)
        parte = soma[p] / venda * CEM if venda > 0 else None
        quilos = sum((x.quantidade for x in xs), ZERO)
        tom = status_devolucao(parte) if parte is not None else None
        if tom is not None and visivel:
            piores.append(tom)
        linhas.append(
            LinhaTabela(
                celulas=[
                    # o motivo embaixo do nome: no celular, a coluna do fornecedor some
                    Celula(valor=d.nome(p), sub=f"{rotulo(d.secao(p))} · {motivo.lower()}"),
                    Celula(
                        valor=Valor(valor=q(soma[p]), unidade="brl", casas_mil=1),
                        sub=f"{numero(quilos)} kg" if quilos > 0 else None,
                    ),
                    # sem fundo colorido (padrão M3.8): a cor no número
                    Celula(valor=pct(parte), tom=tom)
                    if parte is not None
                    else Celula(valor="—", tom="apagado"),
                    Celula(valor=principal[p])
                    if p in principal
                    else Celula(valor="—", tom="apagado"),
                ]
            )
        )
        if visivel and rodape is None and parte is not None and parte >= DEVOLUCAO_ATENCAO:
            rodape = [
                Trecho(texto=f"{d.nome(p)} volta {pct_texto(parte)} do que vende.", destaque=True),
                Trecho(texto=f" Principalmente por {motivo.lower()}: {moeda(soma[p])} em 3 meses."),
            ]
            if p in principal:
                rodape.append(Trecho(texto=f" Leve ao {principal[p]} junto com o preço."))
    return CartaoTabela(
        id="devolucoes-produto",
        tipo="tabela",
        variante="compacta",
        largura=12,
        cabecalho="vgx",
        titulo="Os produtos que mais voltam",
        subtitulo="Últimos 3 meses, do maior valor devolvido ao menor; embaixo, o motivo",
        status="critico" if "critico" in piores else "atencao" if piores else "saudavel",
        explicacao=EXPLICACAO_DEVOLUCOES,
        colunas=[
            ColunaTabela(rotulo="Produto", alinhar="esquerda"),
            ColunaTabela(rotulo="Devolvido"),
            ColunaTabela(rotulo="% das vendas"),
            ColunaTabela(rotulo="Fornecedor", alinhar="esquerda", ocultar_no_celular=True),
        ],
        linhas=linhas,
        limite=LIMITE_LISTA,
        rodape=rodape,
    )


def _tendencia(
    d: DadosPreco,
    serie: Callable[[date], Decimal | None],
    nome: str,
    referencia: Callable[[date], Decimal | None] | None = None,
    nome_referencia: str | None = None,
) -> TendenciaVgx | None:
    """Os últimos 6 meses (o último pode estar aberto), em %; só os meses com valor. Sai dos
    dados já lidos, sem ida nova ao banco."""
    pontos = [(m, serie(m)) for m in d.meses[-MESES_TENDENCIA:]]
    meses = [(m, v) for m, v in pontos if v is not None]
    if len(meses) < 2:
        return None
    ref = [referencia(m) for m, _ in meses] if referencia else None
    return TendenciaVgx(
        rotulos=[rotulo_eixo(m) for m, _ in meses],
        real=[q(v, 1) for _, v in meses if v is not None],
        referencia=[None if r is None else q(r, 1) for r in ref] if ref else None,
        unidade="pct",
        casas=1,
        nomes=NomesTendencia(real=nome, referencia=nome_referencia if ref else None),
        estilo="linha",
    )


def destaques(d: DadosPreco, lista: Sequence[Item]) -> list[ItemVgx]:
    """Os 4 cartões pequenos do topo (padrão M3.8): margem, altas do custo e do preço na
    mesma cesta e os itens que perderam margem."""
    todos = list(d.vendas)
    atual = d.meses[-1]
    base = rotulo_eixo(d.meses[0])
    saida: list[ItemVgx] = []
    hoje = soma_mes(d, todos, atual)
    m = margem(hoje.valor, hoje.custo)
    media = margem_media(d, todos)
    aberto = f"Até {d.ref:%d/%m}, o mês ainda está aberto. " if d.parcial else ""
    if m is not None:
        status: Status | None = None
        delta: str | None = None
        curto = f"até {d.ref:%d/%m}" if d.parcial else "no mês"
        if media is not None:
            diff = arredondado(m, 1) - arredondado(media, 1)
            status = (
                "saudavel" if diff >= 0 else "atencao" if diff >= -TOLERANCIA_MARGEM else "critico"
            )
            delta = "na média" if diff == 0 else _pp(diff, sinal=True)
            curto = f"média 12m {_pct(media)}"
        saida.append(
            ItemVgx(
                padrao="vgx",
                rotulo="Margem bruta",
                valor=pct(m),
                delta=delta,
                delta_ruim=None if media is None else arredondado(m, 1) < arredondado(media, 1),
                curto=curto,
                status=status,
                explicacao=(
                    "De cada R$ 100 vendidos no mês, quanto sobra depois do custo da mercadoria. "
                    f"{aberto}O tracejado do gráfico é a média dos 12 meses fechados"
                    + (f" ({_pct(media)})." if media is not None else ".")
                ),
                regra=REGRA_MARGEM_MES if status else None,
                tendencia=_tendencia(
                    d,
                    lambda x: margem(soma_mes(d, todos, x).valor, soma_mes(d, todos, x).custo),
                    "Margem bruta",
                    (lambda _: media) if media is not None else None,
                    "Média de 12 meses",
                ),
            )
        )
    altas = cesta(d, todos, atual)
    if altas is not None:
        preco, custo = altas

        def alta(i: int) -> Callable[[date], Decimal | None]:
            def f(x: date) -> Decimal | None:
                a = cesta(d, todos, x)
                return a[i] if a else None

            return f

        curto = "mesma cesta de itens"
        pior = _secao_que_mais_perdeu(d, _secoes(d, lista))
        texto_pior = ""
        if pior is not None:
            com_secao = f"mesma cesta; {rotulo(pior[0]).lower()} {_sinal(pior[1][1])}"
            if len(com_secao) <= CURTO_MAX:
                curto = com_secao
            texto_pior = (
                f" {rotulo(pior[0])} é a seção em que o custo mais passou do preço: "
                f"{_sinal(pior[1][1])}."
            )
        saida.append(
            ItemVgx(
                padrao="vgx",
                rotulo="Custo em 12 meses",
                valor=pct(custo),
                curto=curto,
                explicacao=(
                    f"Quanto o custo médio por kg subiu desde {base}, na mesma cesta de itens: "
                    "item novo ou que saiu fica fora, para a troca de mix não parecer reajuste."
                    f"{texto_pior} O gráfico mostra a alta acumulada nos últimos seis meses."
                ),
                tendencia=_tendencia(d, alta(1), "Alta do custo"),
            )
        )
        sem_alta = arredondado(custo, 1) <= 0
        repasse = None if sem_alta else preco / custo * CEM
        diff = arredondado(preco, 1) - arredondado(custo, 1)
        saida.append(
            ItemVgx(
                padrao="vgx",
                rotulo="Preço em 12 meses",
                valor=pct(preco),
                delta=None if sem_alta else _pp(diff, sinal=True) if diff else "igual ao custo",
                delta_ruim=None if sem_alta else diff < 0,
                curto="o custo não subiu"
                if repasse is None
                else f"repassou {pct_texto(repasse, 0)} da alta",
                status=None if repasse is None else _status_altas(preco, custo),
                explicacao=(
                    f"Quanto o preço médio por kg subiu desde {base}, na mesma cesta de itens. "
                    "O desvio é a diferença para a alta do custo, e o repasse, a alta do preço "
                    "sobre a do custo. No gráfico, o tracejado é a alta do custo."
                ),
                regra=None if repasse is None else REGRA_REPASSE,
                tendencia=_tendencia(d, alta(0), "Alta do preço", alta(1), "Alta do custo"),
            )
        )
    perderam = [i for i in lista if i.margem_hoje < i.margem_antes]
    perda = sum((i.efeito for i in perderam if i.efeito < 0), ZERO)
    secao_texto = ""
    if perderam:
        secao, n = Counter(i.secao for i in perderam).most_common(1)[0]
        secao_texto = f" {n} {'é' if n == 1 else 'são'} de {rotulo(secao).lower()}."
    saida.append(
        ItemVgx(
            padrao="vgx",
            rotulo="Itens perdendo margem",
            valor=qtd(Decimal(len(perderam))),
            curto=f"{moeda(-perda)} a menos por mês" if perderam else "nenhum perdeu margem",
            status="critico" if perderam else "saudavel",
            explicacao=(
                f"Itens vendidos em {base} e no mês da carga cuja margem hoje é menor que a de "
                "um ano antes. Juntos, rendem "
                f"{moeda(-perda)} a menos por mês, sobre a venda média dos últimos 3 meses."
                f"{secao_texto} A lista Onde a margem caiu mostra cada um."
            ),
            regra=REGRA_ITENS,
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
        cartoes.append(tabela_devolucoes(d, d.devolucoes, compras))
    return Conteudo(
        filtros=[filtro.filtro],
        destaques=destaques(d, lista),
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
    k: CAMPOS_ITEM[k] for k in ("codigo", "nome", "familia", "secao")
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
            um_por_codigo(
                selecao(itens_, CAMPOS_CADASTRO, filtro),
                "nome, familia, secao",
                ("nome", "familia"),
            ),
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
            um_por_codigo(
                selecao(cadastro, CAMPOS_FORNECEDOR, filtro),
                "coalesce(nome, razao) as nome",
                ("nome", "razao"),
            ),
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
        familias={r["codigo"]: r["familia"] for r in linhas.get("itens", []) if r.get("familia")},
        vendas=vendas,
        venda3=venda3,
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


def _ler_com_itens(ctx: ContextoConsolidado, ref: date) -> DadosPreco | None:
    """Até `ref`; sem item para comparar nesse mês, até o fim do mês anterior."""
    dados = ler_dados(ctx, ref)
    if dados is not None and not itens(dados):
        dados = ler_dados(ctx, ref.replace(day=1) - timedelta(days=1))
    return dados


def montar(
    ctx: ContextoConsolidado,
    escolhido: date | None,
    carga: UltimaCarga,
    pedidos: Mapping[str, str | None],
    a_decidir: bool = False,
) -> Conteudo:
    """O retrato até a carga (`escolhido` não vale: a tela não tem mês). Sem vendas com
    quantidade: nenhum filtro vale. Mês da carga ainda sem item para comparar (o começo do
    mês, ou o sistema do cliente atrasado): o retrato vai até o fim do mês anterior, com uma ida
    a mais ao banco. Não basta ter venda no mês: com um ou dois dias, pode haver venda sem
    nenhum item que também tenha preço no mesmo mês de um ano antes (PJ Cortes, 02/12/2026)."""
    # o recorte não muda a leitura: em cache, sem ele (ver base.lidos)
    dados = lidos("compra-preco", lambda: _ler_com_itens(ctx, carga.data_snapshot))
    if dados is None:
        if pedidos.get("recorte") not in (None, TODAS):
            escolher(None, pedidos.get("recorte"))
        return Conteudo()
    return montar_conteudo(dados, pedidos)
