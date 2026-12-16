"""Painel Estoque (EST-01, "Módulo Distribuidora"; só com unidade do setor Distribuidora,
app/seguranca/setores.py): o aviso, 4 destaques, a Matriz BCG e o que fazer em cada quadrante, o
estoque real contra o ideal, a saúde do estoque, os críticos (comprar já) e o excesso e os
parados (o dinheiro preso).

É o retrato de hoje: sem mês nem comparação. Filtros (mockup M3.2.0: tiram o que está de
fora, em vez de apagar): Seção (do cadastro; a tela inteira fica só com ela, e o real contra
ideal lista todas as seções, aberto nela), Classe BCG (a matriz passa a mostrar só as
famílias da classe; a saúde e as duas listas ficam só com os produtos das famílias da
classe; os KPIs e o "O que fazer" não mudam) e "O que mostrar" (`lista`: tudo, excesso
ou parados; só a lista do dinheiro preso, com a chave no cabeçalho dela). A montagem é a função pura
`montar_conteudo`, que a demo também usa.

REGRAS: as do Power BI da PJ Cortes para a Distribuidora (decisão do usuário em 15/12/2026,
pelos documentos "Posição de estoque", "Sugestão de compra" e "Matriz BCG" da LANN), com o
mínimo do BI no lugar do ideal; o que o BI não tem continua provisório (ver TODO.md):

- **Fontes:** vendas de 12 meses até a data da carga (f_vendas_*: produto, valor, custo e
  quantidade), saldo de hoje (f_estoque_*: produto e quantidade, somados entre as filiais;
  saldo negativo conta zero) e cadastro (d_bitem_*: nome, família `en_grupo`, seção
  `en_secao` e custo unitário `en_custounitario`).
- **Estoque a custo** = quantidade × custo unitário do cadastro (o DW não guarda o valor do
  estoque). Se a fonte de estoque informar o papel `custo_unitario` (colunas_modelo), vale o
  dela.
- **Venda por dia** (BI: [Vendas Medias Diarias]) = custo vendido nos últimos 60 dias (até a
  data da carga) ÷ os dias de segunda a sábado desses 60 dias (sem descontar feriado, como o
  `Calendário` do BI). O BI divide quilos; aqui é o custo, que dá o mesmo ideal em reais
  (quilos × custo médio do quilo vendido = custo vendido).
- **Ideal** (BI: [Estoque Mínimo]) = venda por dia × dias ideais (10, do BI; parâmetro
  `estoque.dias_ideais` do cliente, `{"padrao": 10, "secoes": {"<seção>": 8}}`). Não há mais
  mínimo à parte. **Cobertura** = estoque ÷ venda por dia.
- **Faixas** (BI: bi_bitem[Excesso ou Crítico?], só duas): abaixo do ideal, crítico (o
  zerado à parte); no ideal ou acima, excesso. Mais o **parado** (estoque e sem venda há 90
  dias ou mais, regra D-07; sem venda em 12 meses também), que o BI não separa: pela regra
  do BI ele é excesso inteiro (sem venda em 60 dias, o ideal é zero). Produto sem estoque e
  sem venda nos 60 dias fica fora da saúde (não falta nem sobra).
- **Matriz BCG** (BI: [Classificacao]), por família, com todas as famílias vendidas em 12
  meses (o BI usa o período escolhido): x = quantidade vendida por mês ([SomaQuantidadePorMes],
  12 meses ÷ 12); y = margem unitária ((valor − custo) ÷ quantidade, R$ por unidade vendida).
  Cortes: a quantidade média por família ([giro_medio_mes], Σ quantidade ÷ 12 ÷ famílias) e
  a margem unitária geral ([Margem Unit. Geral], Σ margem ÷ Σ quantidade). Acima ou na média,
  para cima ou para a direita (o BI chama o empate de "Outro"). O quadrante é o da família
  em toda a tela, com todos os produtos (o produto herda o dela; família sem venda em 12
  meses, Abacaxi); com uma seção escolhida, a bolha soma só os produtos da seção,
  sem mudar o quadrante. A família não abre em produtos (o BI não classifica produto).
- **Principais produtos** (só para as listas e o real contra ideal; a matriz usa todas as
  famílias) = a curva A do faturamento de 12 meses (até 80% do total, contando o produto
  que passa dos 80%), no máximo 40.
- **Quilos** (`quantidade` do real contra ideal e `sub` do estoque nas listas): o saldo de
  hoje, quando o cadastro diz que o produto é vendido a peso (papel `unidade` do d_bitem,
  padrão `en_unidade`, valor "KG"); num item com mais de um produto, só se todos forem.
  Sem a coluna no cadastro, nada sai em kg.
- **Status de uma linha do real contra ideal** (padrão M3.8: barra contra referência só em
  duas cores, sem vermelho), em todos os níveis: de 10% abaixo a 15% acima do ideal,
  saudável; fora disso, atenção (`regras_m38.status_real_ideal`); zerado ou sem venda,
  atenção. Diferença: "zerado", "abaixo do ideal" ou "+R$ 117 mil · 1,7×".
- **Topo** (padrão M3.8: 4 cartões pequenos em `destaques`, sem minigráfico, porque o DW
  não guarda o estoque por mês; o recorte da seção): valor em estoque (neutro; o desvio
  contra o ideal); acima do ideal (BI: [Estoque Excesso R$]) = Σ (real − ideal) dos produtos
  em excesso, parados inteiros (crítico acima de 20% do estoque, atenção acima de 10%, sobre
  o % que aparece); abaixo do ideal = zerados e abaixo (atenção com algum); cobertura média
  = Σ estoque ÷ Σ venda por dia (saudável de 10% abaixo a 15% acima do ideal ponderado; o
  desvio em dias contra o ideal). O desvio (`delta`) fica vermelho fora dessa faixa. Textos
  `REGRA_*`.
- **Críticos:** os principais zerados ou abaixo do ideal, zerados primeiro e depois a menor
  cobertura; o rodapé conta os de fora dos principais. **Em trânsito** (pedidos de compra
  sem recebimento, regra D-12) não tem fonte no DW: "—" em todas as linhas e a nota diz.
- **Dinheiro preso:** os principais em excesso (real − ideal) e os parados, principais ou
  não (o estoque inteiro), do maior para o menor, 10 de início. O rodapé soma e conta o
  excesso fora dos principais.
- **O que fazer:** conta as famílias de cada quadrante (com a seção, as que têm produto
  nela) e os produtos delas, respeita o filtro Seção e ignora o filtro Classe. Alerta
  (estoque em vermelho): Abacaxi com mais de 20% do estoque; Estrela com algum produto
  abaixo do ideal.
"""

from collections.abc import Iterable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from psycopg import sql

from app.admin.textos import FORTALEZA
from app.core.db import em_uma_ida
from app.farol.parametro import parametros_do_cliente, vigente
from app.seguranca.acesso import ContextoConsolidado
from app.telas.calendario import um_ano_antes
from app.telas.contrato import Status
from app.telas.moldura import UltimaCarga
from app.telas.padrao import ItemVgx
from app.telas.paineis.base import (
    CAMPOS_VENDAS,
    COLUNAS_VENDAS_PAINEL,
    Consulta,
    Conteudo,
    Opcoes,
    Tipo,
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
    Aviso,
    BarraCelula,
    BarraSaude,
    Cartao,
    CartaoAcoesBcg,
    CartaoBcg,
    CartaoRealIdeal,
    CartaoSaudeEstoque,
    CartaoTabela,
    Celula,
    ColunaTabela,
    CorteBcg,
    EixoDispersao,
    Escala,
    EstiloFaixa,
    FaixaSaude,
    FiltroPainel,
    GrupoSaude,
    IdQuadranteBcg,
    ItemAcaoBcg,
    ItemLegenda,
    ItemRealIdeal,
    ItemValor,
    LinhaTabela,
    LinkTela,
    OpcaoFiltro,
    ParteSaude,
    PillComRotulo,
    PontoBcg,
    QuadranteBcg,
)
from app.telas.paineis.formato import CEM, brl, cru, dias, dias_texto, pct, q, qtd
from app.telas.regras_m38 import REGRA_REAL_IDEAL_SOMA, arredondado, status_real_ideal
from app.telas.visao_geral.contrato import Trecho, Valor
from app.telas.visao_geral.texto import moeda, numero
from app.telas.visao_geral.vendas import filtro_empresa, tabelas_do_cliente

ZERO = Decimal(0)
COLUNAS_ESTOQUE: Mapping[str, str] = {"produto": "en_codigoproduto", "saldo": "en_saldoestoque"}
COLUNAS_ITEM: Mapping[str, str] = {
    "codigo": "en_codigoproduto",
    "nome": "en_nome",
    "familia": "en_grupo",
    "secao": "en_secao",
    "custo": "en_custounitario",
    # a unidade de venda ("KG", "UN"); a PJ ainda não tem a coluna
    "unidade": "en_unidade",
}
# valores da unidade de venda (pelo slug) que dizem "vendido a peso"
UNIDADES_KG = frozenset({"kg", "kgs", "quilo", "quilos", "kilo", "kilos"})

MESES_JANELA = 12
CURVA_A = Decimal("0.8")
MAX_PRINCIPAIS = 40
# o mínimo do BI da PJ ([Estoque Mínimo]: venda por dia × 10), que aqui é o ideal
DIAS_IDEAIS_PADRAO = Decimal(10)
PARAMETRO_DIAS_IDEAIS = "estoque.dias_ideais"
# venda por dia: os últimos 60 dias, divididos pelos dias de segunda a sábado (BI da PJ)
DIAS_JANELA_VENDA = 60
DOMINGO = 6
ALERTA_ABACAXI = Decimal(20)
# quantas famílias ganham o nome escrito (sem e com o filtro Classe BCG)
ROTULADOS = 5
ROTULADOS_CLASSE = 8
SEM_FAMILIA = "Sem família"
# parado: estoque e sem venda há 90 dias ou mais (regra D-07)
DIAS_PARADO = 90
# KPI "Acima do ideal": crítico acima de 20% do estoque, atenção acima de 10%
ACIMA_CRITICO = Decimal(20)
ACIMA_ATENCAO = Decimal(10)
# REGRAS PROVISÓRIAS do status (padrão M3.8): o texto vai na caixa "Como o status é dado:";
# mudou um limite, mude o texto junto
REGRA_ACIMA = (
    "O que passa do ideal nos produtos em excesso (os parados inteiros), em % do estoque: "
    "saudável até 10%; atenção de 10% a 20%; crítico acima de 20%. Regra provisória: os "
    "limites vão ser ajustáveis por empresa."
)
REGRA_ABAIXO = (
    "Produtos zerados ou com estoque para menos dos dias ideais: saudável com nenhum; "
    "atenção com algum. Regra do BI da PJ (o crítico do estoque mínimo)."
)
REGRA_COBERTURA = (
    "Dias de estoque contra os dias ideais: saudável de 10% abaixo a 15% acima do ideal; "
    "atenção fora disso. Regra provisória: ajustável por empresa."
)

ESTRELA: IdQuadranteBcg = "estrela"
VACA: IdQuadranteBcg = "vaca-leiteira"
INTERROGACAO: IdQuadranteBcg = "interrogacao"
ABACAXI: IdQuadranteBcg = "abacaxi"
QUADRANTES: tuple[IdQuadranteBcg, ...] = (ESTRELA, VACA, INTERROGACAO, ABACAXI)
ROTULOS: Mapping[IdQuadranteBcg, str] = {
    ESTRELA: "Estrela",
    VACA: "Vaca leiteira",
    INTERROGACAO: "Interrogação",
    ABACAXI: "Abacaxi",
}
ACOES: Mapping[IdQuadranteBcg, str] = {
    ESTRELA: "Repor e não deixar faltar.",
    VACA: "Proteger a margem: negociar custo e segurar preço.",
    INTERROGACAO: "Testar ou decidir: empurrar com o vendedor certo ou sair.",
    ABACAXI: "Liquidar o estoque e não recomprar.",
}
# a ação curta da lista de excesso: no excesso, a Estrela segura a compra
ACOES_EXCESSO: Mapping[IdQuadranteBcg, str] = {
    ESTRELA: "Segurar a compra",
    VACA: "Segurar a compra",
    INTERROGACAO: "Reduzir o próximo pedido",
    ABACAXI: "Liquidar e não recomprar",
}
# linhas da lista do dinheiro preso antes do "Ver todas"
LIMITE_LISTA = 10
SEM_SECAO = "sem-secao"
ACAO_PARADO = "Liquidar: promoção com os vendedores"

FILTRO_CLASSE = Opcoes(
    filtro=FiltroPainel(
        id="classe",
        rotulo="Classe BCG",
        opcoes=[
            OpcaoFiltro(id="todas", rotulo="Todas"),
            *(OpcaoFiltro(id=k, rotulo=ROTULOS[k]) for k in QUADRANTES),
        ],
        padrao="todas",
    ),
    valores={k: (k,) for k in QUADRANTES},
)


# ---------- a regra ----------


def dias_de_venda(data: date) -> int:
    """Os dias de segunda a sábado entre os DIAS_JANELA_VENDA dias que terminam em `data`
    (o divisor da venda por dia do BI: o `Calendário` sem os domingos, sem feriado)."""
    return sum(
        1 for i in range(DIAS_JANELA_VENDA) if (data - timedelta(days=i)).weekday() != DOMINGO
    )


@dataclass(frozen=True)
class Produto:
    codigo: str
    nome: str
    familia: str
    # valor de en_secao como no cadastro; None sem seção
    secao: str | None
    # 12 meses
    faturado: Decimal
    custo_vendas: Decimal
    # hoje, a custo
    estoque: Decimal
    dias_ideais: Decimal = DIAS_IDEAIS_PADRAO
    # a última venda nos dados (as vendas do mart, até a data da carga); None = nenhuma
    ultima_venda: date | None = None
    # o saldo de hoje em kg, se o produto é vendido a peso; None = em unidade (ou sem a
    # unidade no cadastro)
    quilos: Decimal | None = None
    # custo vendido por dia: os últimos 60 dias ÷ os dias de segunda a sábado deles
    # (dias_de_venda)
    venda_dia: Decimal = field(default=Decimal(0), kw_only=True)
    # quantidade vendida em 12 meses (kg na PJ), para a Matriz BCG
    quantidade: Decimal = field(default=Decimal(0), kw_only=True)

    @property
    def ideal(self) -> Decimal:
        """Estoque ideal a custo: venda por dia × dias ideais (o mínimo do BI da PJ)."""
        return self.venda_dia * self.dias_ideais

    @property
    def margem(self) -> Decimal:
        """Margem bruta de 12 meses, % (as dicas)."""
        return (self.faturado - self.custo_vendas) / self.faturado * CEM if self.faturado else ZERO

    @property
    def cobertura(self) -> Decimal | None:
        """Dias de venda que o estoque cobre; None sem venda nos 60 dias (cobre sempre)."""
        if self.venda_dia <= 0:
            return None
        return self.estoque / self.venda_dia

    @property
    def abaixo_do_ideal(self) -> bool:
        return self.estoque < self.ideal


def principais(produtos: Iterable[Produto]) -> list[Produto]:
    """A curva A do faturamento de 12 meses (até 80%, com o produto que passa dos 80%), no
    máximo MAX_PRINCIPAIS, do maior para o menor."""
    vendidos = sorted(
        (p for p in produtos if p.faturado > 0), key=lambda p: (-p.faturado, p.codigo)
    )
    total = sum((p.faturado for p in vendidos), Decimal(0))
    saida: list[Produto] = []
    acumulado = Decimal(0)
    for p in vendidos:
        if len(saida) >= MAX_PRINCIPAIS or (saida and acumulado >= total * CURVA_A):
            break
        saida.append(p)
        acumulado += p.faturado
    return saida


@dataclass(frozen=True)
class Familia:
    nome: str
    produtos: tuple[Produto, ...]

    @property
    def faturado(self) -> Decimal:
        return sum((p.faturado for p in self.produtos), Decimal(0))

    @property
    def custo_vendas(self) -> Decimal:
        return sum((p.custo_vendas for p in self.produtos), Decimal(0))

    @property
    def estoque(self) -> Decimal:
        return sum((p.estoque for p in self.produtos), Decimal(0))

    @property
    def quantidade(self) -> Decimal:
        return sum((p.quantidade for p in self.produtos), Decimal(0))

    @property
    def por_mes(self) -> Decimal:
        """Quantidade vendida por mês (BI: [SomaQuantidadePorMes])."""
        return self.quantidade / MESES_JANELA

    @property
    def margem_unitaria(self) -> Decimal | None:
        """(valor − custo) ÷ quantidade (BI: [Margem Unit.]); None sem quantidade."""
        if self.quantidade <= 0:
            return None
        return (self.faturado - self.custo_vendas) / self.quantidade

    @property
    def margem(self) -> Decimal:
        return (self.faturado - self.custo_vendas) / self.faturado * CEM if self.faturado else ZERO


def familias(produtos: Sequence[Produto]) -> list[Familia]:
    """Os produtos por família, da maior para a menor (faturado)."""
    grupos: dict[str, list[Produto]] = {}
    for p in produtos:
        grupos.setdefault(p.familia, []).append(p)
    return sorted(
        (Familia(nome, tuple(ps)) for nome, ps in grupos.items()),
        key=lambda f: (-f.faturado, f.nome),
    )


def vendidas(produtos: Sequence[Produto]) -> list[Familia]:
    """As famílias da matriz: as que venderam alguma quantidade em 12 meses."""
    return [f for f in familias(produtos) if f.quantidade > 0]


@dataclass(frozen=True)
class Cortes:
    # quantidade média vendida por mês por família (BI: [giro_medio_mes])
    por_mes: Decimal
    # margem unitária geral (BI: [Margem Unit. Geral])
    margem_unitaria: Decimal


def cortes(produtos: Sequence[Produto]) -> Cortes | None:
    """Os cortes da matriz, de todas as famílias vendidas; None sem nenhuma."""
    fams = vendidas(produtos)
    if not fams:
        return None
    quantidade = sum((f.quantidade for f in fams), Decimal(0))
    margem = sum((f.faturado - f.custo_vendas for f in fams), Decimal(0))
    return Cortes(
        por_mes=quantidade / MESES_JANELA / len(fams), margem_unitaria=margem / quantidade
    )


def quadrante(por_mes: Decimal, margem_unitaria: Decimal, c: Cortes) -> IdQuadranteBcg:
    alto_giro = por_mes >= c.por_mes
    alta_margem = margem_unitaria >= c.margem_unitaria
    if alto_giro:
        return ESTRELA if alta_margem else VACA
    return INTERROGACAO if alta_margem else ABACAXI


def quadrante_familia(f: Familia, c: Cortes) -> IdQuadranteBcg:
    m = f.margem_unitaria
    return ABACAXI if m is None else quadrante(f.por_mes, m, c)


def classes(produtos: Sequence[Produto]) -> dict[str, IdQuadranteBcg]:
    """A Classe BCG de cada produto: a da família dele, com todos os produtos (família sem
    venda em 12 meses, Abacaxi). Vazio sem família vendida."""
    c = cortes(produtos)
    if c is None:
        return {}
    saida: dict[str, IdQuadranteBcg] = {}
    for f in familias(produtos):
        k = quadrante_familia(f, c)
        for p in f.produtos:
            saida[p.codigo] = k
    return saida


# ---------- textos ----------


def _vezes(v: Decimal) -> str:
    return f"{numero(v, 1)}×"


def _pct(v: Decimal) -> str:
    return f"{numero(v, 0)}%"


def _plural(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def _secao_rotulo(secoes: Iterable[str | None]) -> str:
    nomes = sorted({rotulo(s) for s in secoes if s})
    if not nomes:
        return "Sem seção"
    return nomes[0] if len(nomes) == 1 else "Várias"


def _por_mes_texto(v: Decimal) -> str:
    return f"{numero(v, 0)} por mês"


def _margem_unit_texto(v: Decimal) -> str:
    return f"R$ {numero(v, 2)}"


def _dica(f: Familia, quad: IdQuadranteBcg) -> list[ItemValor]:
    n = len(f.produtos)
    m = f.margem_unitaria
    return [
        ItemValor(rotulo="Seção", valor=_secao_rotulo(p.secao for p in f.produtos)),
        ItemValor(rotulo="Produtos", valor=qtd(Decimal(n))),
        ItemValor(rotulo="Quadrante", valor=ROTULOS[quad]),
        ItemValor(rotulo="Volume vendido", valor=_por_mes_texto(f.por_mes)),
        ItemValor(rotulo="Margem unitária", valor="—" if m is None else _margem_unit_texto(m)),
        ItemValor(rotulo="Margem bruta", valor=pct(f.margem)),
        ItemValor(rotulo="Faturamento 12m", valor=brl(f.faturado)),
        ItemValor(rotulo="Estoque hoje", valor=brl(f.estoque)),
    ]


# ---------- os cartões ----------


def _maiores(pontos: list[PontoBcg], n: int = ROTULADOS) -> list[PontoBcg]:
    """Os `n` maiores ganham o nome escrito ao lado."""
    ordem = sorted(range(len(pontos)), key=lambda i: -pontos[i].tamanho)[:n]
    return [p.model_copy(update={"rotular": i in ordem}) for i, p in enumerate(pontos)]


def _ponto_familia(f: Familia, quad: IdQuadranteBcg) -> PontoBcg:
    m = f.margem_unitaria
    return PontoBcg(
        id=f"familia-{slug(f.nome) or 'sem-nome'}",
        nome=f.nome,
        quadrante=quad,
        x=q(f.por_mes, 0),
        y=q(m if m is not None else ZERO, 2),
        tamanho=q(f.faturado, 0),
        apagado=False,
        rotular=False,
        dica=_dica(f, quad),
        # o BI da PJ classifica a família, não o produto: a bolha não abre
        produtos=None,
        trilha=None,
        subtitulo_aberto=None,
    )


def da_secao(produtos: Sequence[Produto], secoes: tuple[str, ...] | None) -> list[Produto]:
    escolhidas = None if secoes is None else set(secoes)
    return [p for p in produtos if escolhidas is None or p.secao in escolhidas]


def quadrantes_familias(produtos: Sequence[Produto]) -> dict[str, IdQuadranteBcg]:
    """O quadrante de cada família, com todos os produtos (o mesmo em toda a tela)."""
    c = cortes(produtos)
    if c is None:
        return {}
    return {f.nome: quadrante_familia(f, c) for f in familias(produtos)}


def cartao_bcg(
    lista: Sequence[Produto],
    c: Cortes,
    quads: Mapping[str, IdQuadranteBcg],
    classe: IdQuadranteBcg | None,
) -> CartaoBcg:
    """`lista`: os produtos da seção escolhida (todos, sem ela); `c`: os cortes de todas as
    famílias; `quads`: o quadrante de cada família, com todos os produtos. Uma bolha por
    família vendida (a posição com os produtos da seção); com a classe, só as famílias
    dela."""
    fams = [(f, quads.get(f.nome, ABACAXI)) for f in vendidas(lista)]
    if classe is None:
        mostradas = fams
        pontos = _maiores([_ponto_familia(f, k) for f, k in mostradas])
        trilha = f"{_plural(len(mostradas), 'família', 'famílias')} vendidas em 12 meses"
        subtitulo = "Famílias, 12 meses. Cortes nas médias."
    else:
        nome = ROTULOS[classe]
        mostradas = [(f, k) for f, k in fams if k == classe]
        pontos = _maiores([_ponto_familia(f, k) for f, k in mostradas], ROTULADOS_CLASSE)
        trilha = f"{_plural(len(mostradas), 'família', 'famílias')} {nome}"
        subtitulo = f"Só as famílias {nome}, 12 meses. Toque no quadrante para voltar."
    return CartaoBcg(
        id="matriz-bcg",
        tipo="bcg",
        largura=8,
        titulo="Matriz BCG: volume contra margem",
        subtitulo=subtitulo,
        cabecalho="vgx",
        explicacao=(
            "Pense numa vitrine: a família que sai muito e deixa mais por unidade merece o "
            "melhor lugar. Cada bolha é uma família vendida nos últimos 12 meses, e o tamanho "
            "é o faturamento. Para a direita, mais volume vendido por mês; para cima, mais "
            "margem por unidade vendida (o preço médio menos o custo médio). As linhas "
            "tracejadas são as médias: o volume médio por família e a margem por unidade de "
            "todas as vendas, e separam Estrela, Vaca leiteira, Interrogação e Abacaxi. "
            "Preocupe-se com bolha grande no Abacaxi, embaixo à esquerda: vende pouco e "
            "rende pouco. Mesma regra do Power BI da PJ."
        ),
        nota=None,
        eixo_x=EixoDispersao(unidade="qtd", casas=0, rotulo="Volume vendido por mês"),
        eixo_y=EixoDispersao(unidade="brl", casas=2, rotulo="Margem por unidade vendida"),
        corte_x=CorteBcg(valor=q(c.por_mes, 0), rotulo=f"média {_por_mes_texto(c.por_mes)}"),
        corte_y=CorteBcg(
            valor=q(c.margem_unitaria, 2),
            rotulo=f"média {_margem_unit_texto(c.margem_unitaria)}",
        ),
        quadrantes=[QuadranteBcg(id=k, rotulo=ROTULOS[k]) for k in QUADRANTES],
        pontos=pontos,
        trilha=trilha,
        rotulo_voltar="Todas as famílias",
    )


def cartao_acoes(
    lista: Sequence[Produto], codigos: Mapping[str, IdQuadranteBcg], classe: IdQuadranteBcg | None
) -> CartaoAcoesBcg:
    """Um item por quadrante, com as famílias da seção escolhida (`lista`: os produtos dela)
    pela classe de cada produto (`codigos`, a da família; o filtro Classe só marca o item,
    não muda os números)."""
    por_quad: dict[IdQuadranteBcg, list[Produto]] = {k: [] for k in QUADRANTES}
    for p in lista:
        por_quad[codigos.get(p.codigo, ABACAXI)].append(p)
    total_fat = sum((p.faturado for p in lista), Decimal(0))
    total_est = sum((p.estoque for p in lista), Decimal(0))

    def parte(v: Decimal, total: Decimal) -> Decimal:
        return v / total * CEM if total > 0 else Decimal(0)

    itens: list[ItemAcaoBcg] = []
    algum_alerta = False
    for k in QUADRANTES:
        ps = por_quad[k]
        fat = sum((p.faturado for p in ps), Decimal(0))
        est = sum((p.estoque for p in ps), Decimal(0))
        alerta = False
        if k == ESTRELA:
            abaixo = sum(1 for p in ps if p.venda_dia > 0 and p.abaixo_do_ideal)
            nota = (
                "nenhum produto abaixo do ideal"
                if not abaixo
                else (f"{_plural(abaixo, 'produto', 'produtos')} abaixo do ideal")
            )
            alerta = abaixo > 0
        elif k == ABACAXI:
            fatia = parte(est, total_est)
            nota = f"{_pct(fatia)} do estoque"
            alerta = fatia > ALERTA_ABACAXI
        else:
            nota = f"{_pct(parte(fat, total_fat))} do faturamento"
        status: Status | None = "critico" if alerta else None
        algum_alerta = algum_alerta or alerta
        n_familias = len({p.familia for p in ps})
        itens.append(
            ItemAcaoBcg(
                quadrante=k,
                rotulo=ROTULOS[k],
                nota=nota,
                acao=ACOES[k],
                numeros=[
                    ItemValor(rotulo="Famílias", valor=qtd(Decimal(n_familias))),
                    ItemValor(rotulo="Faturado 12m", valor=brl(fat)),
                    ItemValor(rotulo="Em estoque", valor=brl(est), status=status),
                ],
                selecionado=classe == k,
            )
        )
    return CartaoAcoesBcg(
        id="acoes-bcg",
        tipo="acoes-bcg",
        largura=4,
        titulo="O que fazer em cada quadrante",
        subtitulo="Famílias, 12 meses. Clique para filtrar a matriz.",
        # só o sinal do alerta; sem alerta, neutro (o normal não ganha cor)
        status="critico" if algum_alerta else None,
        cabecalho="vgx",
        explicacao=(
            "É a lista de tarefas da matriz: cada quadrante com o que fazer com ele. Conta as "
            "famílias, quanto os produtos delas faturaram em 12 meses e quanto têm em estoque "
            "hoje, a custo. O estoque fica em vermelho quando os Abacaxis passam de 20% do "
            "estoque ou quando algum produto das Estrelas está abaixo do ideal (pode faltar o "
            "que mais vende). Clique num quadrante para ver só as famílias dele na matriz."
        ),
        itens=itens,
    )


def montar_bcg(
    produtos: Sequence[Produto],
    secoes: tuple[str, ...] | None,
    classe: IdQuadranteBcg | None,
) -> tuple[CartaoBcg, CartaoAcoesBcg] | None:
    """Os dois cartões da BCG; None sem nenhuma família vendida em 12 meses.

    `secoes`: os valores de en_secao do filtro (None = todas); `classe`: o quadrante do
    filtro (None = todos)."""
    c = cortes(produtos)
    if c is None:
        return None
    lista = da_secao(produtos, secoes)
    return (
        cartao_bcg(lista, c, quadrantes_familias(produtos), classe),
        cartao_acoes(lista, classes(produtos), classe),
    )


# ---------- real contra ideal, saúde e as listas ----------


@dataclass(frozen=True)
class Faixa:
    id: str
    rotulo: str
    sub: str
    estilo: EstiloFaixa
    grupo: str


ZERADO, ABAIXO, EXCESSO, PARADO = "zerado", "abaixo", "excesso", "parado"
FAIXAS: tuple[Faixa, ...] = (
    Faixa(ZERADO, "Zerado", "sem saldo", "critico", "Crítico"),
    Faixa(ABAIXO, "Abaixo do ideal", "menos que os dias ideais", "critico-claro", "Crítico"),
    Faixa(EXCESSO, "Excesso", "no ideal ou acima", "atencao", "Excesso"),
    Faixa(PARADO, "Parado", f"{DIAS_PARADO} dias ou mais sem venda", "atencao-escura", "Excesso"),
)
GRUPOS_SAUDE = ("Crítico", "Excesso")


def conta(p: Produto) -> bool:
    """O produto entra no painel: tem estoque hoje ou venda em 12 meses."""
    return p.estoque > 0 or p.faturado > 0


def dias_sem_venda(p: Produto, data: date) -> int | None:
    return None if p.ultima_venda is None else (data - p.ultima_venda).days


def parado(p: Produto, data: date) -> bool:
    """Estoque hoje e nenhuma venda há DIAS_PARADO dias ou mais (regra D-07); sem venda em 12
    meses também conta."""
    if p.estoque <= 0:
        return False
    if p.faturado <= 0:
        return True
    sem = dias_sem_venda(p, data)
    return sem is not None and sem >= DIAS_PARADO


def faixa(p: Produto, data: date) -> str | None:
    """A faixa da saúde (BI: Excesso ou Crítico?), nesta prioridade: parado, zerado, abaixo do
    ideal, excesso. None: sem estoque e sem venda nos 60 dias (não falta nem sobra)."""
    if parado(p, data):
        return PARADO
    if p.estoque <= 0:
        return ZERADO if p.venda_dia > 0 else None
    if p.abaixo_do_ideal:
        return ABAIXO
    return EXCESSO


def preso(p: Produto) -> Decimal:
    """O que passa do ideal (BI: [Estoque Excesso R$]); no parado, o estoque inteiro."""
    return max(p.estoque - p.ideal, ZERO)


def desvio(real: Decimal, ideal: Decimal) -> Decimal:
    """(real − ideal) ÷ ideal, em %, arredondado como aparece."""
    return arredondado((real - ideal) / ideal * CEM, 0)


def comparar(real: Decimal, ideal: Decimal) -> tuple[Status, str]:
    """Status e o texto da diferença de uma linha do real contra o ideal (barra contra
    referência, só azul ou laranja: regras_m38.status_real_ideal)."""
    if ideal <= 0:
        if real <= 0:
            return "saudavel", "sem estoque nem venda"
        return "atencao", f"+{moeda(real)} · sem venda"
    if real <= 0:
        return "atencao", "zerado"
    status = status_real_ideal(desvio(real, ideal))
    if real < ideal:
        return status, f"−{moeda(ideal - real)} · abaixo do ideal"
    return status, f"+{moeda(real - ideal)} · {_vezes(real / ideal)}"


def _soma(ps: Iterable[Produto], campo: str) -> Decimal:
    return sum((getattr(p, campo) for p in ps), Decimal(0))


def _kg(v: Decimal) -> str:
    """13640,4 → "13.640 kg"."""
    return f"{numero(v, 0)} kg"


def quantidade_kg(ps: Iterable[Produto]) -> str | None:
    """O estoque de hoje em kg ("13.640 kg") quando todos os produtos são vendidos a peso;
    None se algum é vendido em unidade (ou não há produto)."""
    quilos = [p.quilos for p in ps]
    if not quilos or any(k is None for k in quilos):
        return None
    return _kg(sum((k for k in quilos if k is not None), Decimal(0)))


def _item(
    id_: str,
    nome: str,
    sub: str,
    produtos: Sequence[Produto],
    itens: list[ItemRealIdeal] | None,
    *,
    outros: bool | None = None,
    subtitulo_aberto: str | None = None,
) -> ItemRealIdeal:
    """Uma linha do real contra ideal com as somas dos `produtos` (a mesma regra em todos
    os níveis e na Visão geral)."""
    real = _soma(produtos, "estoque")
    ideal = _soma(produtos, "ideal")
    status, diferenca = comparar(real, ideal)
    return ItemRealIdeal(
        id=id_,
        nome=nome,
        sub=sub,
        real=q(real),
        ideal=q(ideal),
        quantidade=quantidade_kg(produtos),
        diferenca=diferenca,
        status=status,
        outros=outros,
        itens=itens,
        subtitulo_aberto=subtitulo_aberto,
    )


# a legenda do real contra ideal, na ordem azul, laranja (só os status desenhados)
LEGENDA_REAL_IDEAL: tuple[tuple[Status, ItemLegenda], ...] = (
    ("saudavel", ItemLegenda(nome="Na faixa ideal", marca="quadrado-saudavel")),
    ("atencao", ItemLegenda(nome="Excesso ou falta", marca="quadrado-atencao")),
)


def _status_presentes(itens: Iterable[ItemRealIdeal]) -> set[Status]:
    """Os status pintados em algum nível (a legenda mostra só o que está desenhado)."""
    saida: set[Status] = set()
    for i in itens:
        saida.add(i.status)
        if i.itens:
            saida |= _status_presentes(i.itens)
    return saida


def _por_desvio(itens: list[ItemRealIdeal]) -> list[ItemRealIdeal]:
    return sorted(itens, key=lambda i: (-(Decimal(str(i.real)) - Decimal(str(i.ideal))), i.nome))


def id_secao(secao: str | None) -> str:
    """O id da seção: o mesmo da opção do filtro `secao` (base.opcoes)."""
    return slug(secao) if secao and slug(secao) else SEM_SECAO


def _sub_produto(p: Produto) -> str:
    d = dias_texto(p.dias_ideais)
    if p.estoque <= 0:
        return f"sem estoque · ideal {d} dias"
    c = p.cobertura
    if c is None:
        return f"sem venda em 60 dias · ideal {d}"
    return f"cobertura {numero(c, 1)} dias · ideal {d}"


def cartao_real_ideal(
    produtos: Sequence[Produto], lista: Sequence[Produto], aberta: str | None
) -> CartaoRealIdeal:
    """Seções (todos os produtos) › famílias (só as dos principais, mais a linha "Outros") ›
    produtos (os principais), do maior desvio para o menor."""
    codigos = {p.codigo for p in lista}
    por_secao: dict[str, list[Produto]] = {}
    for p in produtos:
        por_secao.setdefault(id_secao(p.secao), []).append(p)

    secoes: list[ItemRealIdeal] = []
    for sid, ps in por_secao.items():
        nome = _secao_rotulo([ps[0].secao])
        principais_da_secao = [p for p in ps if p.codigo in codigos]
        familias_da_secao: list[ItemRealIdeal] = []
        for fam in familias(principais_da_secao):
            produtos_fam = _por_desvio(
                [_item(p.codigo, p.nome, _sub_produto(p), [p], None) for p in fam.produtos]
            )
            n = len(fam.produtos)
            familias_da_secao.append(
                _item(
                    f"familia-{slug(fam.nome) or 'sem-nome'}",
                    fam.nome,
                    _plural(n, "produto", "produtos"),
                    fam.produtos,
                    produtos_fam,
                    subtitulo_aberto=(
                        f"Produtos da família {fam.nome}, do maior desvio para o menor."
                    ),
                )
            )
        filhos = _por_desvio(familias_da_secao)
        fora = [p for p in ps if p.codigo not in codigos]
        if fora:
            filhos.append(
                _item(
                    f"{sid}-outros",
                    "Outros produtos da seção",
                    "fora dos principais",
                    fora,
                    None,
                    outros=True,
                )
            )
        secoes.append(
            _item(
                sid,
                nome,
                f"ideal de {dias_texto(ps[0].dias_ideais)} dias",
                ps,
                filhos,
                subtitulo_aberto=(
                    f"Famílias da seção {nome}, do maior desvio para o menor. Clique para "
                    "abrir os produtos."
                ),
            )
        )
    presentes = _status_presentes(secoes)
    legenda = [item for status, item in LEGENDA_REAL_IDEAL if status in presentes]
    return CartaoRealIdeal(
        id="real-ideal",
        tipo="real-ideal",
        largura=7,
        titulo="Estoque real contra ideal",
        subtitulo="Por seção, do maior desvio para o menor. Clique para abrir.",
        cabecalho="vgx",
        explicacao=(
            "Pense numa despensa: o traço preto é quanto deveria ter para os dias ideais de "
            "venda (a venda média por dia dos últimos 60 dias, de segunda a sábado), e a barra "
            "é quanto há hoje, a custo. Laranja é risco de faltar ou dinheiro parado: "
            "preocupe-se com as linhas laranja do topo, as de maior desvio, e clique para ver "
            f"as famílias e os produtos. {REGRA_REAL_IDEAL_SOMA}"
        ),
        legenda=[*legenda, ItemLegenda(nome="Ideal", marca="traco")],
        escala=Escala(unidade="brl"),
        itens=_por_desvio(secoes),
        rotulo_raiz="Todas as seções",
        aberto=[aberta] if aberta is not None and aberta in por_secao else None,
    )


def _produtos(n: int) -> Valor:
    return qtd(Decimal(n), sufixo="produto" if n == 1 else "produtos")


def cartao_saude(produtos: Sequence[Produto], data: date) -> CartaoSaudeEstoque:
    """Todos os produtos do recorte, cada um numa faixa."""
    por_faixa: dict[str, list[Produto]] = {f.id: [] for f in FAIXAS}
    for p in produtos:
        if (k := faixa(p, data)) is not None:
            por_faixa[k].append(p)
    na_saude = [p for ps in por_faixa.values() for p in ps]
    valor = {f.id: _soma(por_faixa[f.id], "estoque") for f in FAIXAS}
    return CartaoSaudeEstoque(
        id="saude-estoque",
        tipo="saude-estoque",
        largura=5,
        titulo="Saúde do estoque",
        subtitulo="Onde está cada produto, e quanto vale cada grupo",
        cabecalho="vgx",
        explicacao=(
            "Pense no estoque como uma prateleira dividida em duas, como no Power BI da PJ: o "
            "que está abaixo do ideal (crítico) e o que está no ideal ou acima (excesso). A "
            "barra conta os produtos com estoque ou venda nos últimos 60 dias, não só os "
            "principais (e não o dinheiro, para um item caro como o bovino não tomar a barra "
            "inteira). Vermelho é crítico (zerado ou com estoque para menos que os dias "
            f"ideais); laranja é excesso (no tom mais escuro, parado há {DIAS_PARADO} dias ou "
            "mais). Preocupe-se quando o vermelho cresce nos produtos; o valor de cada grupo "
            "está na lista."
        ),
        # só a barra por produtos: na de valor, um item caro (o bovino) tomava a barra
        # inteira e escondia os outros grupos; o valor de cada grupo fica na lista
        barras=[
            BarraSaude(
                rotulo="Em produtos",
                total=_produtos(len(na_saude)),
                partes=[
                    ParteSaude(faixa=f.id, valor=Decimal(len(por_faixa[f.id])))
                    for f in FAIXAS
                    if por_faixa[f.id]
                ],
            ),
        ],
        grupos=[
            GrupoSaude(
                rotulo=g,
                faixas=[
                    FaixaSaude(
                        id=f.id,
                        rotulo=f.rotulo,
                        sub=f.sub,
                        estilo=f.estilo,
                        produtos=_produtos(len(por_faixa[f.id])),
                        valor=None if f.id == ZERADO else brl(valor[f.id]),
                    )
                    for f in FAIXAS
                    if f.grupo == g
                ],
            )
            for g in GRUPOS_SAUDE
        ],
    )


def _fora_da_faixa(real: Decimal, ideal: Decimal) -> bool:
    """Fora da faixa do ideal (de 10% abaixo a 15% acima): acima é dinheiro parado; abaixo,
    risco de faltar."""
    return status_real_ideal(desvio(real, ideal)) != "saudavel"


def _sinal(v: Decimal) -> str:
    return "−" if v < 0 else "+"


def destaques(produtos: Sequence[Produto], data: date, secao_escolhida: bool) -> list[ItemVgx]:
    """Os 4 cartões pequenos do topo (padrão M3.8), do recorte: valor em estoque, acima do
    ideal, abaixo do mínimo e cobertura média. Sem minigráfico: o DW não guarda o estoque por
    mês."""
    total = _soma(produtos, "estoque")
    ideal = _soma(produtos, "ideal")
    explicacao_valor = (
        "Quanto dinheiro está em mercadoria hoje, a preço de custo (a quantidade vezes o "
        "custo do cadastro). O ideal é a venda média por dia dos últimos 60 dias (de segunda "
        "a sábado) vezes os dias de estoque ideais, o estoque mínimo do Power BI da PJ."
    )
    if ideal > 0:
        d = arredondado((total / ideal - 1) * CEM, 0)
        valor = ItemVgx(
            padrao="vgx",
            rotulo="Valor em estoque",
            valor=brl(total),
            delta="no ideal" if d == 0 else f"{_sinal(d)}{numero(abs(d))}%",
            delta_ruim=_fora_da_faixa(total, ideal),
            curto=f"ideal {moeda(ideal)}",
            explicacao=(
                f"{explicacao_valor} O desvio fica vermelho mais de 15% acima do ideal "
                "(dinheiro parado) ou mais de 10% abaixo (risco de faltar)."
            ),
        )
    else:
        valor = ItemVgx(
            padrao="vgx",
            rotulo="Valor em estoque",
            valor=brl(total),
            curto="a custo, sem venda em 60 dias",
            explicacao=explicacao_valor,
        )
    saida = [valor]

    excesso = [p for p in produtos if faixa(p, data) in (EXCESSO, PARADO) and preso(p) > 0]
    acima = sum((preso(p) for p in excesso), Decimal(0))
    # o status sai do % que aparece (arredondado como no texto)
    fatia = arredondado(acima / total * CEM, 0) if total > 0 else Decimal(0)
    status: Status = "saudavel"
    if fatia > ACIMA_CRITICO:
        status = "critico"
    elif fatia > ACIMA_ATENCAO:
        status = "atencao"
    saida.append(
        ItemVgx(
            padrao="vgx",
            rotulo="Acima do ideal",
            valor=brl(acima),
            curto=(
                f"{_pct(fatia)} do estoque · {_plural(len(excesso), 'produto', 'produtos')}"
                if excesso
                else "nenhum acima do ideal"
            ),
            status=status,
            explicacao=(
                "Pense no que sobra na prateleira além do que a venda pede. Soma o que passa "
                "do ideal em cada produto, a custo (nos parados, o estoque inteiro): é dinheiro "
                "que poderia estar no caixa. É o estoque em excesso do Power BI da PJ. A lista "
                "do dinheiro preso mostra quais são."
            ),
            regra=REGRA_ACIMA,
        )
    )

    faltas = [p for p in produtos if faixa(p, data) in (ZERADO, ABAIXO)]
    zerados = sum(1 for p in faltas if faixa(p, data) == ZERADO)
    if not zerados:
        curto = "nenhum zerado"
    elif len(faltas) == 1:
        curto = "zerado"
    else:
        curto = f"{zerados} deles {'zerado' if zerados == 1 else 'zerados'}"
    saida.append(
        ItemVgx(
            padrao="vgx",
            rotulo="Abaixo do ideal",
            valor=_produtos(len(faltas)),
            curto=curto,
            status="atencao" if faltas else "saudavel",
            explicacao=(
                "Produtos que podem faltar na prateleira: zerados ou com estoque para menos "
                "que os dias ideais (o crítico do Power BI da PJ). Conta todos os produtos com "
                "venda nos últimos 60 dias, não só os principais; os principais estão em "
                '"Críticos: comprar já".'
            ),
            regra=REGRA_ABAIXO,
        )
    )

    por_dia = _soma(produtos, "venda_dia")
    if por_dia > 0:
        cobertura = total / por_dia
        dias_ideal = ideal / por_dia
        distintos = {p.dias_ideais for p in produtos if p.venda_dia > 0}
        onde = "da seção" if secao_escolhida else "da empresa"
        curto = (
            f"ideal {onde}: {dias_texto(next(iter(distintos)))} dias"
            if len(distintos) == 1
            else f"ideal ponderado: {numero(dias_ideal, 0)} dias"
        )
        d = arredondado(cobertura, 0) - arredondado(dias_ideal, 0)
        bom = not _fora_da_faixa(cobertura, dias_ideal)
        saida.append(
            ItemVgx(
                padrao="vgx",
                rotulo="Cobertura média",
                valor=dias(cobertura),
                delta=(
                    "no ideal"
                    if d == 0
                    else f"{_sinal(d)}{numero(abs(d))} {'dia' if abs(d) == 1 else 'dias'}"
                ),
                delta_ruim=_fora_da_faixa(cobertura, dias_ideal),
                curto=curto,
                status="saudavel" if bom else "atencao",
                explicacao=(
                    "Quantos dias a venda leva para esvaziar o estoque de hoje, se nada for "
                    "comprado: o estoque dividido pela venda média por dia dos últimos 60 dias "
                    "(de segunda a sábado), a custo. O desvio compara com os dias ideais e fica "
                    "vermelho mais de 15% acima deles (dinheiro parado) ou mais de 10% abaixo "
                    "(risco de faltar)."
                ),
                regra=REGRA_COBERTURA,
            )
        )
    return saida


def aviso(data: date, hoje: date) -> Aviso:
    quando = f"de hoje, {data:%d/%m}" if data == hoje else f"de {data:%d/%m}"
    return Aviso(
        tom="info",
        texto=[
            Trecho(texto=f"Retrato do estoque {quando}, a custo. "),
            Trecho(
                texto=(
                    "O sistema ainda não guarda o estoque dia a dia, então tudo aqui se compara "
                    "com o ideal da empresa, e não com o mês passado."
                )
            ),
        ],
    )


def _quadrante_celula(k: IdQuadranteBcg) -> Celula:
    return Celula(quadrante=QuadranteBcg(id=k, rotulo=ROTULOS[k]), ordem=QUADRANTES.index(k))


def _celula_produto(p: Produto, principal: bool, motivo: str) -> Celula:
    """O nome, com o motivo de estar na lista embaixo (lista que pede ação)."""
    origem = p.familia if principal else "fora dos principais"
    return Celula(valor=p.nome, sub=f"{motivo} · {origem}", ordem=p.nome)


COLUNAS_CRITICOS = [
    ColunaTabela(rotulo="Produto", alinhar="esquerda", ordenavel=True),
    ColunaTabela(rotulo="Classe BCG", alinhar="esquerda", ordenavel=True, ocultar_no_celular=True),
    ColunaTabela(rotulo="Estoque", ordenavel=True),
    ColunaTabela(rotulo="Ideal", ordenavel=True, ocultar_no_celular=True),
    ColunaTabela(rotulo="Cobertura", ordenavel=True),
    ColunaTabela(rotulo="Em trânsito", ordenavel=True, ocultar_no_celular=True),
    ColunaTabela(rotulo="Situação", alinhar="esquerda", ordenavel=True),
]
COMPRAR = LinkTela(rotulo="Comprar →", tela="compras")


def tabela_criticos(
    recorte: Sequence[Produto],
    principais_: AbstractSet[str],
    codigos: Mapping[str, IdQuadranteBcg],
    classe: IdQuadranteBcg | None,
    data: date,
) -> CartaoTabela:
    """Os principais zerados ou abaixo do ideal: zerados primeiro, depois a menor cobertura.
    `principais_`: os códigos dos principais; `codigos`: a classe de cada produto."""
    criticos = [
        p
        for p in recorte
        if p.codigo in principais_
        and faixa(p, data) in (ZERADO, ABAIXO)
        and (classe is None or codigos.get(p.codigo, ABACAXI) == classe)
    ]
    criticos.sort(key=lambda p: (p.estoque > 0, p.cobertura or Decimal(0), p.nome))
    linhas: list[LinhaTabela] = []
    for p in criticos:
        zerado = p.estoque <= 0
        cobertura = p.cobertura or Decimal(0)
        d = p.dias_ideais
        linhas.append(
            LinhaTabela(
                celulas=[
                    _celula_produto(p, True, "zerado" if zerado else "abaixo do ideal"),
                    _quadrante_celula(codigos.get(p.codigo, ABACAXI)),
                    Celula(valor=brl(p.estoque), sub=quantidade_kg([p]), ordem=cru(p.estoque)),
                    Celula(valor=brl(p.ideal), ordem=cru(p.ideal)),
                    # o número em tinta: o status está na situação
                    Celula(
                        valor=Valor(valor=q(cobertura, 1), unidade="dias", casas=1),
                        negrito=True,
                        sub=f"ideal {dias_texto(d)}",
                        ordem=cru(cobertura),
                    ),
                    # sem fonte de pedidos de compra em aberto (regra D-12)
                    Celula(valor="—", tom="apagado", ordem=0),
                    Celula(
                        pill=PillComRotulo(status="critico", rotulo="Zerado")
                        if zerado
                        else PillComRotulo(status="atencao", rotulo="Abaixo do ideal"),
                        link=COMPRAR,
                        ordem=0 if zerado else 1,
                    ),
                ]
            )
        )
    fora = [
        p
        for p in recorte
        if p.codigo not in principais_
        and faixa(p, data) in (ZERADO, ABAIXO)
        and (classe is None or codigos.get(p.codigo, ABACAXI) == classe)
    ]
    rodape: list[Trecho] = []
    if criticos:
        zerados_lista = sum(1 for p in criticos if p.estoque <= 0)
        rodape.append(
            Trecho(
                texto=_plural(len(criticos), "principal produto", "principais produtos")
                + " para comprar já",
                destaque=True,
            )
        )
        rodape.append(
            Trecho(
                texto=f", {_plural(zerados_lista, 'zerado', 'zerados')}. "
                if zerados_lista
                else ". "
            )
        )
    if fora:
        zerados = sum(1 for p in fora if p.estoque <= 0)
        rodape.append(
            Trecho(
                texto=f"Mais {_plural(len(fora), 'produto', 'produtos')} abaixo do ideal fora "
                f"dos principais{' ' if zerados else '.'}"
            )
        )
        if zerados:
            rodape.append(Trecho(texto=f"({_plural(zerados, 'zerado', 'zerados')})."))
    return CartaoTabela(
        id="criticos",
        tipo="tabela",
        largura=12,
        titulo="Críticos: comprar já",
        subtitulo="Principais produtos zerados ou abaixo do ideal",
        cabecalho="vgx",
        explicacao=(
            "É a lista de compras urgentes: os principais produtos (os que fazem 80% do "
            "faturamento) sem estoque ou com estoque para menos que os dias ideais (o crítico "
            "do Power BI da PJ). Os zerados vêm primeiro, depois a menor cobertura, que diz "
            "para quantos dias de venda o estoque de hoje dá. Vermelho é zerado; laranja, "
            "abaixo do ideal. Preocupe-se com qualquer zerado: é venda perdida; em Compras "
            "está quanto pedir."
        ),
        nota="Em trânsito: o DW ainda não tem os pedidos de compra sem recebimento.",
        colunas=COLUNAS_CRITICOS,
        linhas=linhas,
        vazio="Nenhum produto crítico neste recorte.",
        limite=LIMITE_LISTA,
        rodape=rodape or None,
        link=LinkTela(rotulo="Ver sugestão de compra em Compras →", tela="compras"),
    )


COLUNAS_PRESO = [
    ColunaTabela(rotulo="Produto", alinhar="esquerda", ordenavel=True),
    ColunaTabela(rotulo="Classe BCG", alinhar="esquerda", ordenavel=True, ocultar_no_celular=True),
    ColunaTabela(rotulo="Dinheiro preso", ordenavel=True),
    ColunaTabela(rotulo="Cobertura", ordenavel=True, ocultar_no_celular=True),
    ColunaTabela(rotulo="Sem venda há", ordenavel=True),
    ColunaTabela(rotulo="Ação sugerida", alinhar="esquerda", ocultar_no_celular=True),
]
SEM_ORDEM = 9999


def tabela_preso(
    recorte: Sequence[Produto],
    principais_: AbstractSet[str],
    codigos: Mapping[str, IdQuadranteBcg],
    classe: IdQuadranteBcg | None,
    lista: str,
    data: date,
) -> CartaoTabela:
    """Os principais em excesso (preso = real − ideal) e os parados, principais ou não (preso =
    o estoque inteiro), do maior dinheiro preso para o menor. `lista`: tudo, excesso ou
    parados."""
    linhas_brutas: list[tuple[Decimal, Produto, IdQuadranteBcg, bool]] = []
    for p in recorte:
        f = faixa(p, data)
        principal = p.codigo in principais_
        k = codigos.get(p.codigo, ABACAXI)
        if classe is not None and k != classe:
            continue
        if f == EXCESSO and principal and preso(p) > 0 and lista in ("tudo", "excesso"):
            linhas_brutas.append((preso(p), p, k, False))
        elif f == PARADO and lista in ("tudo", "parados"):
            linhas_brutas.append((p.estoque, p, k, True))
    linhas_brutas.sort(key=lambda x: (-x[0], x[1].nome))
    maior = linhas_brutas[0][0] if linhas_brutas else Decimal(0)

    linhas: list[LinhaTabela] = []
    for valor, p, k, e_parado in linhas_brutas:
        ideal_dias = f"ideal {dias_texto(p.dias_ideais)}"
        cobertura = p.cobertura
        if e_parado or cobertura is None:
            celula_cobertura = Celula(valor="—", tom="apagado", sub=ideal_dias, ordem=SEM_ORDEM)
        else:
            celula_cobertura = Celula(
                valor=Valor(valor=q(cobertura, 1), unidade="dias", casas=0),
                sub=ideal_dias,
                ordem=cru(cobertura),
            )
        if e_parado:
            sem = dias_sem_venda(p, data)
            celula_sem = (
                Celula(
                    valor=Valor(valor=Decimal(sem), unidade="dias", casas=0),
                    negrito=True,
                    ordem=sem,
                )
                if sem is not None
                else Celula(valor="mais de 1 ano", negrito=True, ordem=SEM_ORDEM)
            )
        else:
            celula_sem = Celula(valor="vende", tom="apagado", ordem=0)
        linhas.append(
            LinhaTabela(
                celulas=[
                    _celula_produto(
                        p, p.codigo in principais_, "parado" if e_parado else "excesso"
                    ),
                    _quadrante_celula(k),
                    Celula(
                        valor=brl(valor),
                        negrito=True,
                        # os quilos presos, na mesma proporção do valor
                        sub=None
                        if p.quilos is None or p.estoque <= 0
                        else _kg(p.quilos * valor / p.estoque),
                        barra=BarraCelula(
                            proporcao=float(q(valor / maior, 3)) if maior > 0 else 0.0,
                            estilo="atencao-escura" if e_parado else "atencao",
                        ),
                        ordem=cru(valor),
                    ),
                    celula_cobertura,
                    celula_sem,
                    Celula(valor=ACAO_PARADO if e_parado else ACOES_EXCESSO[k]),
                ]
            )
        )

    rodape: list[Trecho] | None = None
    if linhas_brutas:
        n = len(linhas_brutas)
        total = sum((x[0] for x in linhas_brutas), Decimal(0))
        fim = "."
        if lista != "parados":
            fora = [
                p
                for p in recorte
                if p.codigo not in principais_
                and faixa(p, data) == EXCESSO
                and preso(p) > 0
                and (classe is None or codigos.get(p.codigo, ABACAXI) == classe)
            ]
            if fora:
                fim += (
                    f" Mais {_plural(len(fora), 'produto', 'produtos')} com excesso fora dos "
                    f"principais: {moeda(sum((preso(p) for p in fora), Decimal(0)))}."
                )
        rodape = [
            Trecho(
                texto=f"{moeda(total)} presos em {_plural(n, 'produto', 'produtos')}",
                destaque=True,
            ),
            Trecho(texto=fim),
        ]
    return CartaoTabela(
        id="excesso-parados",
        tipo="tabela",
        largura=12,
        titulo="Excesso e parados: o dinheiro preso",
        subtitulo=f"Valor acima do ideal e produtos sem venda há {DIAS_PARADO} dias ou mais",
        cabecalho="vgx",
        explicacao=(
            "Pense no dinheiro que ficou na prateleira em vez de no caixa. Excesso: principal "
            "produto acima do ideal; conta só o que passa do ideal. Parado: "
            f"produto com estoque e sem venda há {DIAS_PARADO} dias ou mais; conta o estoque "
            "inteiro, na barra laranja mais escura. A ação sugerida sai da Classe BCG do "
            "produto; comece pelos maiores valores, no topo."
        ),
        colunas=COLUNAS_PRESO,
        linhas=linhas,
        vazio="Nada preso neste recorte.",
        limite=LIMITE_LISTA,
        rodape=rodape,
    )


FILTRO_LISTA = Opcoes(
    filtro=FiltroPainel(
        id="lista",
        rotulo="O que mostrar",
        opcoes=[
            OpcaoFiltro(id="tudo", rotulo="Tudo"),
            OpcaoFiltro(id="excesso", rotulo="Excesso"),
            OpcaoFiltro(id="parados", rotulo="Parados"),
        ],
        padrao="tudo",
        cartao="excesso-parados",
    ),
    valores={"excesso": ("excesso",), "parados": ("parados",)},
)


def montar_conteudo(
    produtos: Sequence[Produto],
    secoes: Sequence[str],
    pedidos: Mapping[str, str | None],
    data: date,
    hoje: date,
) -> Conteudo:
    """O painel a partir dos produtos lidos (função pura: a rota e a demo usam).

    `secoes`: os valores de en_secao do cadastro (opções do filtro); `pedidos`: os filtros
    da consulta (secao, classe e lista); `data`: a da carga; `hoje`: para o texto do aviso."""
    classe_pedida = escolher(FILTRO_CLASSE, pedidos.get("classe"))
    classe = None if classe_pedida is None else next(k for k in QUADRANTES if k == classe_pedida[0])
    lista_pedida = escolher(FILTRO_LISTA, pedidos.get("lista"))
    lista = "tudo" if lista_pedida is None else lista_pedida[0]
    filtro_secao = opcoes("secao", "Seção", secoes, todas=True) if secoes else None
    escolhidas = escolher(filtro_secao, pedidos.get("secao"))
    filtros = [FILTRO_CLASSE.filtro, FILTRO_LISTA.filtro]
    if filtro_secao is not None:
        filtros.insert(0, filtro_secao.filtro)

    todos = [p for p in produtos if conta(p)]
    if not todos:
        return Conteudo(filtros=filtros)
    recorte = da_secao(todos, escolhidas)
    cartoes: list[Cartao] = []
    lista_principais = principais(todos)
    codigos_principais = {p.codigo for p in lista_principais}
    bcg = montar_bcg(todos, escolhidas, classe)
    if bcg is not None:
        cartoes += list(bcg)
    codigos = classes(todos)
    aberta = pedidos.get("secao") if escolhidas is not None else None
    # a saúde fica só com os produtos das famílias da classe
    da_classe = [p for p in recorte if classe is None or codigos.get(p.codigo, ABACAXI) == classe]
    cartoes += [
        cartao_real_ideal(todos, lista_principais, aberta),
        cartao_saude(da_classe, data),
        tabela_criticos(recorte, codigos_principais, codigos, classe, data),
        tabela_preso(recorte, codigos_principais, codigos, classe, lista, data),
    ]
    return Conteudo(
        filtros=filtros,
        aviso=aviso(data, hoje),
        destaques=destaques(recorte, data, escolhidas is not None),
        cartoes=cartoes,
    )


# ---------- leitura ----------

CAMPOS_ESTOQUE: Mapping[str, tuple[str, Tipo]] = {
    "produto": ("produto", "texto"),
    "saldo": ("saldo", "numero"),
    "custo_unitario": ("custo_unitario", "numero"),
}
CAMPOS_ITEM: Mapping[str, tuple[str, Tipo]] = {
    "codigo": ("codigo", "texto"),
    "nome": ("nome", "texto"),
    "familia": ("familia", "texto"),
    "secao": ("secao", "texto"),
    "custo": ("custo", "numero"),
    "unidade": ("unidade", "texto"),
}


def vendido_a_peso(unidade: str | None) -> bool:
    """ "KG", "Kg.", "quilo" → True; "UN", "CX" ou sem unidade → False."""
    return unidade is not None and slug(unidade) in UNIDADES_KG


def dias_ideais(valor: Any) -> tuple[Decimal, Mapping[str, Decimal]]:
    """`estoque.dias_ideais` → (padrão, dias por seção pelo slug); inválido vale o padrão."""
    padrao = DIAS_IDEAIS_PADRAO
    por_secao: dict[str, Decimal] = {}
    if isinstance(valor, dict):
        try:
            if valor.get("padrao") is not None:
                padrao = Decimal(str(valor["padrao"]))
            for nome, dias in (valor.get("secoes") or {}).items():
                por_secao[slug(str(nome))] = Decimal(str(dias))
        except (ArithmeticError, AttributeError, ValueError):
            return DIAS_IDEAIS_PADRAO, {}
    return padrao, por_secao


def frescor(carga: UltimaCarga, hoje: date) -> str:
    """ "Estoque de hoje, 12/10, atualizado às 9h" (sem "hoje" se a carga é de outro dia)."""
    d = carga.data_snapshot
    quando = f"de hoje, {d:%d/%m}" if d == hoje else f"de {d:%d/%m}"
    texto = f"Estoque {quando}"
    if carga.fim is not None:
        local: datetime = carga.fim.astimezone(FORTALEZA)
        hora = f"{local.hour}h" if local.minute == 0 else f"{local.hour}h{local.minute:02d}"
        texto += f", atualizado às {hora}"
    return texto


def ler_produtos(ctx: ContextoConsolidado, data: date) -> tuple[list[Produto], list[str]] | None:
    """Os produtos com venda em 12 meses ou estoque hoje, e as seções do cadastro (opções do
    filtro). None sem fonte de vendas ou de estoque. A venda por dia é a dos 60 dias até
    `data` (dias_de_venda)."""
    conn = ctx.sessao.conn
    c = ctx.cliente_id
    vendas = tabelas_do_cliente(conn, c, "f_vendas_", COLUNAS_VENDAS_PAINEL)
    estoque = tabelas_do_cliente(conn, c, "f_estoque_", COLUNAS_ESTOQUE)
    itens = tabelas_do_cliente(conn, c, "d_bitem_", COLUNAS_ITEM)
    if not vendas or not estoque:
        return None
    filtro = filtro_empresa(ctx)
    inicio = um_ano_antes(data)
    consultas: dict[str, Consulta] = {
        "vendas": (
            sql.SQL(
                """
                select produto,
                       sum(valor) filter (where dia > %(inicio)s) as valor,
                       sum(coalesce(custo, 0)) filter (where dia > %(inicio)s) as custo,
                       sum(coalesce(quantidade, 0)) filter (where dia > %(inicio)s)
                           as quantidade,
                       sum(coalesce(custo, 0)) filter (where dia > %(inicio_venda)s)
                           as custo_recente,
                       max(dia) as ultima
                  from ({vendas}) v
                 where produto is not null and dia <= %(fim)s
                 group by produto
                """
            ).format(vendas=selecao(vendas, CAMPOS_VENDAS, filtro)),
            parametros(
                ctx,
                inicio=inicio,
                inicio_venda=data - timedelta(days=DIAS_JANELA_VENDA),
                fim=data,
            ),
        ),
        "estoque": (
            sql.SQL(
                """
                select produto, sum(greatest(coalesce(saldo, 0), 0)) as saldo,
                       max(custo_unitario) as custo_unitario
                  from ({estoque}) e
                 where produto is not null
                 group by produto
                """
            ).format(estoque=selecao(estoque, CAMPOS_ESTOQUE, filtro)),
            parametros(ctx),
        ),
    }
    if itens:
        consultas["itens"] = (
            um_por_codigo(
                selecao(itens, CAMPOS_ITEM, filtro),
                "nome, familia, secao, custo, unidade",
                ("nome", "familia"),
            ),
            parametros(ctx),
        )
    linhas = em_uma_ida(conn, consultas)

    padrao, por_secao = dias_ideais(
        vigente(parametros_do_cliente(conn, c), PARAMETRO_DIAS_IDEAIS, data)
    )
    cadastro = {r["codigo"]: r for r in linhas.get("itens", [])}
    vendido = {r["produto"]: r for r in linhas["vendas"]}
    saldo = {r["produto"]: r for r in linhas["estoque"]}
    dias_venda = dias_de_venda(data)
    produtos: list[Produto] = []
    for codigo in vendido.keys() | saldo.keys():
        item = cadastro.get(codigo, {})
        v = vendido.get(codigo, {})
        e = saldo.get(codigo, {})
        custo_unit = e.get("custo_unitario") or item.get("custo") or Decimal(0)
        secao = item.get("secao")
        saldo_hoje = e.get("saldo") or Decimal(0)
        produtos.append(
            Produto(
                codigo=codigo,
                nome=rotulo(item["nome"]) if item.get("nome") else f"Produto {codigo}",
                familia=rotulo(item["familia"]) if item.get("familia") else SEM_FAMILIA,
                secao=secao,
                faturado=v.get("valor") or Decimal(0),
                custo_vendas=v.get("custo") or Decimal(0),
                estoque=saldo_hoje * max(custo_unit, Decimal(0)),
                dias_ideais=por_secao.get(slug(secao), padrao) if secao else padrao,
                ultima_venda=v.get("ultima"),
                quilos=saldo_hoje if vendido_a_peso(item.get("unidade")) else None,
                venda_dia=(v.get("custo_recente") or ZERO) / dias_venda,
                quantidade=v.get("quantidade") or ZERO,
            )
        )
    secoes = [r["secao"] for r in cadastro.values() if r.get("secao")]
    return produtos, secoes


def montar(
    ctx: ContextoConsolidado,
    escolhido: date | None,
    carga: UltimaCarga,
    pedidos: Mapping[str, str | None],
    a_decidir: bool = False,
) -> Conteudo:
    """O painel do dia da carga (`escolhido` não vale: a tela não tem mês). Sem fonte de
    vendas ou de estoque: só o filtro de classe, sem cartões."""
    escolher(FILTRO_CLASSE, pedidos.get("classe"))
    escolher(FILTRO_LISTA, pedidos.get("lista"))
    hoje = date.today()
    texto = frescor(carga, hoje)
    # a seção, a classe e a lista não mudam a leitura: em cache, sem elas (ver base.lidos)
    lido = lidos("estoque", lambda: ler_produtos(ctx, carga.data_snapshot))
    if lido is None:
        escolher(None, pedidos.get("secao"))
        return Conteudo(filtros=[FILTRO_CLASSE.filtro], frescor=texto)
    produtos, secoes = lido
    conteudo = montar_conteudo(produtos, secoes, pedidos, carga.data_snapshot, hoje)
    conteudo.frescor = texto
    return conteudo


def cobertura_media(ctx: ContextoConsolidado, data: date) -> Decimal | None:
    """Dias de estoque da empresa (Σ estoque a custo ÷ Σ venda por dia a custo), o mesmo da
    "Cobertura média" do painel: o trecho de estoque do ciclo de caixa (Receber e pagar).
    None sem fonte de estoque ou sem venda."""
    lido = lidos("estoque", lambda: ler_produtos(ctx, data))
    if lido is None:
        return None
    produtos, _ = lido
    por_dia = _soma(produtos, "venda_dia")
    return _soma(produtos, "estoque") / por_dia if por_dia > 0 else None
