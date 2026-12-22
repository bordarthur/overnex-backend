"""Painel Compras (CMP-01, "Módulo Distribuidora"; só com unidade do setor Distribuidora,
app/seguranca/setores.py), no padrão visual M3.8: 4 cartões pequenos no topo (`destaques`,
`ItemVgx`: os mesmos da seção Compras da Visão geral, de `itens_topo`), 4 números de apoio
neutros, a sugestão de compra (com as chaves Horizonte e Simular faturamento no cabeçalho
dela), as compras mês a mês, a concentração de fornecedores, o volume contra o prazo e onde
negociar prazo; todos os cartões com o cabeçalho `vgx` e a `explicacao`, e a leitura no
`rodape` (sem `chamada`).

É o retrato do dia da carga, como o Estoque: sem `mes`. A montagem é a função pura
`montar_conteudo`, sobre os dados de `ler_dados`.

REGRAS PROVISÓRIAS (do mockup M3.2.0, pacote 03; confirmar com a LANN, ver TODO.md):

- **Fontes:** compras (f_compras_*, no formato da PJ: emissão, vencimento, pedido,
  recebimento, fornecedor, produto, quantidade e custo unitário; o valor da linha é o papel
  `valor` ou quantidade × custo unitário), o Estoque (estoque.ler_produtos: estoque de hoje a
  custo, cadastro, dias ideais, quilos e a Classe BCG), as vendas dos últimos 3 meses a custo,
  os fornecedores (d_fornecedor_*), o prazo de recebimento dos clientes (f_receitas_*) e o
  saldo projetado do Fluxo de caixa (fluxo_caixa.ler_fluxo, visão "lançados + provisões").
- **Referência:** a data da carga; o pedido sugerido é do dia seguinte. "12 meses" é (um
  ano antes, referência]; "3 meses", (três meses antes, referência].
- **Sugestão** de cada produto vendido nos 3 meses: venda por dia (custo vendido nos 3 meses ÷
  os dias da janela) × o fator de Simular faturamento × os dias a cobrir (a entrega do
  fornecedor + o horizonte), menos o estoque de hoje e o em trânsito, nunca abaixo de zero.
  Entrega: parâmetro `compras.dias_entrega` (`{"padrao": 2, "fornecedores": {"<código>":
  3}}`; sem ele, 2 dias): o DW não tem a data de recebimento.
- **Mínimo** (BI da PJ: [Estoque Mínimo2], decisão do usuário em 15/12/2026): o ideal do
  Estoque, a venda por dia dos últimos 60 dias (÷ os dias de segunda a sábado) × os dias
  ideais (10). **Dias de venda** (BI: dias_de_venda): estoque ÷ a mesma venda por dia; sem
  venda nos 60 dias, pela venda por dia dos 3 meses. Abaixo do mínimo: estoque menor que o
  mínimo. Zerado: sem estoque. A sugestão continua com a venda dos 3 meses.
- **Em trânsito:** as linhas de compra sem recebimento, emitidas nos últimos 60 dias. Sem o
  papel recebimento, sem trânsito (e sem o KPI).
- **Fornecedor principal** de um produto: o de maior compra dele em 12 meses. **Prazo** de um
  fornecedor: vencimento − emissão, ponderado pelo valor, em 12 meses. Produto sem compra:
  sem fornecedor, com o prazo médio de todas as compras.
- **Vencimento** do pedido sugerido: o dia do pedido + o prazo; o pagamento vai para o
  próximo dia útil e entra no saldo projetado. **Aviso de caixa:** o menor saldo dos 60 dias
  com os pagamentos, contra o caixa mínimo (`financeiro.caixa_minimo`): abaixo, crítico; até
  20% acima, atenção; mais, saudável. Sem caixa mínimo, a régua é o zero. Vencimento num dia
  em que o saldo com os pagamentos fica abaixo dessa régua (+20%): "no aperto".
- **Compras mês a mês:** pedidos emitidos no mês, a custo. Sem orçamento de compras (o DW
  não tem), a régua é a mediana dos meses fechados (até 12). Na coluna, regra de exceção: o
  mês até a mediana neutro, acima dela em laranja (atenção; nunca vermelho em coluna). No
  cartão "Comprado" do topo: atenção acima da mediana, crítico mais de 10% acima
  (REGRA_COMPRADO).
- **Status do topo** (REGRA_*, provisórias): Comprado contra a mediana; Sugestão de compra
  pelo aviso de caixa; Prazo de pagamento contra o prazo dos clientes (pagar no mesmo prazo
  ou depois, saudável; antes, atenção).
- **Concentração:** compras de 12 meses por fornecedor; o corte é onde o acumulado chega a
  80%. **Volume contra prazo e onde negociar:** os maiores fornecedores contra o prazo de
  recebimento dos clientes (pagamento − emissão dos títulos pagos em 3 meses, ponderado pelo
  valor, como no Receber e pagar); "+10 dias liberam" = compras por mês ÷ 30 × 10.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from psycopg import sql

from app.core.db import em_uma_ida
from app.farol.parametro import parametros_do_cliente, vigente
from app.seguranca.acesso import ContextoConsolidado
from app.telas.calendario import menos_meses, mes_parcial, um_ano_antes
from app.telas.contrato import Status
from app.telas.moldura import UltimaCarga
from app.telas.padrao import ItemVgx, NomesTendencia, TendenciaVgx
from app.telas.paineis import estoque, fluxo_caixa, projecao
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
from app.telas.paineis.contrato import (
    AberturaLista,
    AlertaLista,
    BlocoAbertura,
    BuscaLista,
    Cartao,
    CartaoGraficos,
    CartaoLista,
    CartaoPareto,
    CartaoTabela,
    Celula,
    ColunaLista,
    ColunaTabela,
    CortePareto,
    EixoDispersao,
    Escala,
    FiltroPainel,
    GraficoCartao,
    GraficoCombo,
    GraficoDispersao,
    IdQuadranteBcg,
    ItemLegenda,
    ItemPareto,
    ItemValor,
    LinhaBloco,
    LinhaLista,
    LinhaTabela,
    LinkTela,
    NomesCombo,
    OpcaoFiltro,
    OpcaoSecaoLista,
    OrdenacaoLista,
    OutrosPareto,
    PontoCombo,
    PontoDispersao,
    Quadrante,
    QuadroCartao,
    ResumoLista,
    SecoesLista,
)
from app.telas.paineis.formato import (
    CEM,
    brl,
    cru,
    dia_mes,
    dias_texto,
    mes_ano,
    nome_mes,
    pct,
    pct_texto,
    plural,
    q,
    qtd,
)
from app.telas.regras_m38 import arredondado
from app.telas.visao_geral.contra_referencia import rotulo_eixo
from app.telas.visao_geral.contrato import Trecho, Valor
from app.telas.visao_geral.financeiro import COLUNAS_RECEBER
from app.telas.visao_geral.texto import moeda, moeda_sinal, numero
from app.telas.visao_geral.vendas import filtro_empresa, mes_menos, tabelas_do_cliente

COLUNAS_COMPRAS: Mapping[str, str] = {
    "data": "en_dataemissao",
    "vencimento": "en_datavencimento",
    "pedido": "en_numpedido",
    "recebimento": "en_numrecebimento",
    "fornecedor": "en_codigofornecedor",
    "produto": "nf_codigoproduto",
    "quantidade": "nf_quantidade",
    "custo_unitario": "nf_custounitario",
    # o total da linha, quando a fonte tiver; senão, quantidade × custo unitário
    "valor": "en_valortotal",
}
COLUNAS_FORNECEDOR: Mapping[str, str] = {
    "codigo": "en_codigofornecedor",
    "nome": "en_fantasia",
    "razao": "en_razaosocial",
}

ZERO = Decimal(0)
HORIZONTES = ("7", "15", "30")
SIMULACOES: Mapping[str, tuple[str, Decimal]] = {
    "menos10": ("−10%", Decimal("0.9")),
    "atual": ("Atual", Decimal(1)),
    "mais10": ("+10%", Decimal("1.1")),
    "mais20": ("+20%", Decimal("1.2")),
}
PARAMETRO_ENTREGA = "compras.dias_entrega"
ENTREGA_PADRAO = Decimal(2)
DIAS_TRANSITO = 60
# a régua do caixa: até 20% acima do mínimo é "aperta"
FOLGA_CAIXA = Decimal("1.2")
# compras do mês mais de 10% acima da mediana: vermelho
ACIMA_MEDIANA = Decimal("1.1")
MESES_GRAFICO = 12
MIN_MESES_MEDIANA = 3
CORTE_PARETO = Decimal(80)
LIMITE_PARETO = 10
MAIORES = 3
NA_DISPERSAO = 10
ROTULADOS = 5
# linhas (ou itens) que o front mostra antes do "Ver mais"; a API manda todas
LIMITE_LISTA = 10
DIAS_A_MAIS = 10
LIMITE_SUGESTAO = 15
NO_APERTO = "Vence quando o caixa está mais apertado."
LINKS = [
    LinkTela(rotulo="Ver no Estoque →", tela="estoque"),
    LinkTela(rotulo="Preço de compra →", tela="compra-preco"),
]

FILTRO_HORIZONTE = Opcoes(
    filtro=FiltroPainel(
        id="horizonte",
        rotulo="Horizonte",
        opcoes=[OpcaoFiltro(id=h, rotulo=f"{h} dias") for h in HORIZONTES],
        padrao="15",
        cartao="sugestao",
    ),
    valores={h: (h,) for h in HORIZONTES if h != "15"},
)
FILTRO_SIMULAR = Opcoes(
    filtro=FiltroPainel(
        id="simular",
        rotulo="Simular faturamento",
        opcoes=[OpcaoFiltro(id=k, rotulo=r) for k, (r, _) in SIMULACOES.items()],
        padrao="atual",
        cartao="sugestao",
    ),
    valores={k: (k,) for k in SIMULACOES if k != "atual"},
)


# ---------- os dados ----------


@dataclass(frozen=True)
class CompraFornecedorProduto:
    """As compras de 12 meses de um produto a um fornecedor."""

    fornecedor: str
    produto: str
    valor: Decimal
    # Σ (vencimento − emissão) × valor e Σ valor, só das linhas com vencimento
    dias_valor: Decimal = ZERO
    valor_prazo: Decimal = ZERO


@dataclass(frozen=True)
class MesCompras:
    valor: Decimal
    pedidos: int


@dataclass(frozen=True)
class Caixa:
    """O saldo projetado dos 60 dias (lançados + provisões), do Fluxo de caixa."""

    dias: list[date]
    saldos: list[Decimal]
    minimo: Decimal | None
    feriados: frozenset[date] = frozenset()


@dataclass
class DadosCompras:
    ref: date
    produtos: list[estoque.Produto] = field(default_factory=list)
    # custo vendido nos 3 meses, por produto, e os dias da janela
    venda3: Mapping[str, Decimal] = field(default_factory=dict)
    dias3: int = 92
    compras: list[CompraFornecedorProduto] = field(default_factory=list)
    meses: Mapping[date, MesCompras] = field(default_factory=dict)
    # None: a fonte não diz o que foi recebido
    transito: Mapping[str, Decimal] | None = None
    # o custo unitário da última compra de cada produto
    custo_unitario: Mapping[str, Decimal] = field(default_factory=dict)
    # prazo médio de pagamento (dias) nos 3 meses e nos 3 antes
    prazo_recente: Decimal | None = None
    prazo_anterior: Decimal | None = None
    # os dias que os clientes levam para pagar; None sem títulos pagos
    prazo_clientes: Decimal | None = None
    nomes: Mapping[str, str] = field(default_factory=dict)
    entrega_padrao: Decimal = ENTREGA_PADRAO
    entrega: Mapping[str, Decimal] = field(default_factory=dict)
    caixa: Caixa | None = None


# ---------- a regra ----------


@dataclass(frozen=True)
class Fornecedor:
    codigo: str
    nome: str
    valor: Decimal
    # dias; None sem vencimento nas compras
    prazo: Decimal | None
    # o que fornece ("bovinos"); None sem seção
    fornece: str | None


def fornecedores(d: DadosCompras) -> list[Fornecedor]:
    """Os fornecedores com compra em 12 meses, do maior para o menor."""
    secao = {p.codigo: p.secao for p in d.produtos}
    soma: dict[str, Decimal] = {}
    dias: dict[str, Decimal] = {}
    com_prazo: dict[str, Decimal] = {}
    por_secao: dict[str, Counter[str]] = {}
    for c in d.compras:
        soma[c.fornecedor] = soma.get(c.fornecedor, ZERO) + c.valor
        dias[c.fornecedor] = dias.get(c.fornecedor, ZERO) + c.dias_valor
        com_prazo[c.fornecedor] = com_prazo.get(c.fornecedor, ZERO) + c.valor_prazo
        if s := secao.get(c.produto):
            por_secao.setdefault(c.fornecedor, Counter())[s] += int(c.valor)
    saida = []
    for codigo, valor in soma.items():
        if valor <= 0:
            continue
        secoes = por_secao.get(codigo)
        saida.append(
            Fornecedor(
                codigo=codigo,
                nome=d.nomes.get(codigo) or f"Fornecedor {codigo}",
                valor=valor,
                prazo=dias[codigo] / com_prazo[codigo] if com_prazo[codigo] > 0 else None,
                fornece=rotulo(secoes.most_common(1)[0][0]).lower() if secoes else None,
            )
        )
    return sorted(saida, key=lambda f: (-f.valor, f.nome))


def prazo_geral(d: DadosCompras) -> Decimal | None:
    total = sum((c.valor_prazo for c in d.compras), ZERO)
    return sum((c.dias_valor for c in d.compras), ZERO) / total if total > 0 else None


@dataclass(frozen=True)
class Sugestao:
    p: estoque.Produto
    quadrante: IdQuadranteBcg
    # custo vendido por dia nos 3 meses, sem e com a simulação
    venda_dia: Decimal
    venda_simulada: Decimal
    entrega: Decimal
    horizonte: int
    transito: Decimal
    fornecedor: Fornecedor | None
    # dias
    prazo: int
    pedido: date
    # o preço por kg (produto vendido a peso)
    preco_kg: Decimal | None

    @property
    def dias_cobrir(self) -> Decimal:
        return self.entrega + self.horizonte

    @property
    def necessidade(self) -> Decimal:
        return self.venda_simulada * self.dias_cobrir

    @property
    def valor(self) -> Decimal:
        return max(ZERO, self.necessidade - self.p.estoque - self.transito)

    @property
    def dias_minimo(self) -> Decimal:
        return self.p.dias_ideais

    @property
    def minimo(self) -> Decimal:
        """O ideal do Estoque (o estoque mínimo do BI da PJ)."""
        return self.p.ideal

    @property
    def cobertura(self) -> Decimal:
        """Dias de venda pela venda dos 60 dias do Estoque; sem ela, pela dos 3 meses."""
        c = self.p.cobertura
        if c is not None:
            return c
        return self.p.estoque / self.venda_dia if self.venda_dia > 0 else ZERO

    @property
    def zerado(self) -> bool:
        return self.p.estoque <= 0

    @property
    def abaixo(self) -> bool:
        return self.zerado or self.p.abaixo_do_ideal

    @property
    def vencimento(self) -> date:
        return self.pedido + timedelta(days=self.prazo)

    @property
    def quilos(self) -> Decimal | None:
        if self.preco_kg is None or self.preco_kg <= 0:
            return None
        return self.valor / self.preco_kg


def quadrantes(produtos: Sequence[estoque.Produto]) -> dict[str, IdQuadranteBcg]:
    """A Classe BCG de cada produto, como no Estoque (a da família dele)."""
    return estoque.classes([p for p in produtos if estoque.conta(p)])


def sugestoes(d: DadosCompras, horizonte: int, fator: Decimal) -> list[Sugestao]:
    """Uma por produto vendido nos 3 meses, da maior sugestão para a menor."""
    quad = quadrantes(d.produtos)
    forn = {f.codigo: f for f in fornecedores(d)}
    principal: dict[str, tuple[Decimal, str]] = {}
    for c in d.compras:
        if c.valor > principal.get(c.produto, (ZERO, ""))[0]:
            principal[c.produto] = (c.valor, c.fornecedor)
    geral = prazo_geral(d)
    pedido = d.ref + timedelta(days=1)
    saida = []
    for p in d.produtos:
        venda = d.venda3.get(p.codigo, ZERO)
        if venda <= 0:
            continue
        venda_dia = venda / d.dias3
        f = forn.get(principal[p.codigo][1]) if p.codigo in principal else None
        prazo = f.prazo if f is not None and f.prazo is not None else geral
        preco_kg = None
        if p.quilos is not None:
            if p.quilos > 0 and p.estoque > 0:
                preco_kg = p.estoque / p.quilos
            else:
                preco_kg = d.custo_unitario.get(p.codigo)
        saida.append(
            Sugestao(
                p=p,
                quadrante=quad.get(p.codigo, estoque.ABACAXI),
                venda_dia=venda_dia,
                venda_simulada=venda_dia * fator,
                entrega=d.entrega.get(f.codigo, d.entrega_padrao) if f else d.entrega_padrao,
                horizonte=horizonte,
                transito=(d.transito or {}).get(p.codigo, ZERO),
                fornecedor=f,
                prazo=int(q(prazo or ZERO, 0)),
                pedido=pedido,
                preco_kg=preco_kg,
            )
        )
    return sorted(saida, key=lambda s: (-s.valor, s.p.nome))


@dataclass(frozen=True)
class EfeitoCaixa:
    status: Status
    # o menor saldo sem e com os pagamentos, e o dia dele
    antes: tuple[Decimal, date]
    depois: tuple[Decimal, date]
    regua: Decimal
    # os dias em que o saldo com os pagamentos fica abaixo da régua + 20%
    aperto: frozenset[date]


def dia_de_pagar(vencimento: date, fer: frozenset[date]) -> date:
    return projecao.proximo_util(vencimento, fer)


def efeito_caixa(c: Caixa, lista: Sequence[Sugestao]) -> EfeitoCaixa | None:
    """O saldo projetado com os pagamentos dos pedidos sugeridos."""
    if not c.dias:
        return None
    pagar: dict[date, Decimal] = {}
    for s in lista:
        if s.valor > 0:
            dia = dia_de_pagar(s.vencimento, c.feriados)
            pagar[dia] = pagar.get(dia, ZERO) + s.valor
    depois = []
    acumulado = ZERO
    for dia, saldo in zip(c.dias, c.saldos, strict=True):
        acumulado += pagar.get(dia, ZERO)
        depois.append(saldo - acumulado)
    i_antes = min(range(len(c.saldos)), key=lambda i: (c.saldos[i], i))
    i_depois = min(range(len(depois)), key=lambda i: (depois[i], i))
    # sem caixa mínimo, a régua é o zero
    regua = c.minimo or ZERO
    menor = depois[i_depois]
    limiar = regua * FOLGA_CAIXA
    status: Status
    if menor < regua:
        status = "critico"
    elif menor < limiar:
        status = "atencao"
    else:
        status = "saudavel"
    return EfeitoCaixa(
        status=status,
        antes=(c.saldos[i_antes], c.dias[i_antes]),
        depois=(menor, c.dias[i_depois]),
        regua=regua,
        aperto=frozenset(d for d, v in zip(c.dias, depois, strict=True) if v < limiar),
    )


def no_aperto(s: Sugestao, efeito: EfeitoCaixa | None, fer: frozenset[date]) -> bool:
    return efeito is not None and s.valor > 0 and dia_de_pagar(s.vencimento, fer) in efeito.aperto


# ---------- textos ----------


def _kg(v: Decimal) -> str:
    return f"≈ {numero(v)} kg"


def _pagamentos(lista: Sequence[Sugestao]) -> str | None:
    vencimentos = [s.vencimento for s in lista if s.valor > 0]
    if not vencimentos:
        return None
    a, b = min(vencimentos), max(vencimentos)
    return f"pagamentos em {dia_mes(a)}" if a == b else f"pagamentos de {dia_mes(a)} a {dia_mes(b)}"


def _resumo(lista: Sequence[Sugestao], com_pagamentos: bool) -> ResumoLista:
    com = [s for s in lista if s.valor > 0]
    partes = [f"em {plural(len(com), 'produto', 'produtos')}"]
    if com_pagamentos and (pg := _pagamentos(lista)):
        partes.append(pg)
    else:
        quilos = [k for s in com if (k := s.quilos) is not None]
        if quilos:
            partes.append(_kg(sum(quilos, ZERO)))
    partes.append(f"{numero(Decimal(sum(1 for s in lista if s.abaixo)))} abaixo do mínimo")
    return ResumoLista(
        valor=brl(sum((s.valor for s in com), ZERO)), texto=[Trecho(texto="; ".join(partes))]
    )


def alerta_caixa(lista: Sequence[Sugestao], efeito: EfeitoCaixa | None) -> AlertaLista | None:
    pagamentos = _pagamentos(lista)
    if efeito is None or pagamentos is None:
        return None
    (v0, d0), (v1, d1) = efeito.antes, efeito.depois
    vencimentos = [s.vencimento for s in lista if s.valor > 0]
    primeiro, ultimo = min(vencimentos), max(vencimentos)
    um = primeiro == ultimo
    vencem = (
        f"O pagamento vence em {dia_mes(primeiro)}"
        if um
        else f"Os pagamentos vencem de {dia_mes(primeiro)} a {dia_mes(ultimo)}"
    )
    cabeca = {
        "critico": "Não cabe no caixa. ",
        "atencao": "Cabe, mas aperta o caixa. ",
        "saudavel": "Cabe no caixa. ",
    }[efeito.status]
    if efeito.regua > 0:
        fim = {
            "critico": f", abaixo do caixa mínimo de {moeda(efeito.regua)}.",
            "atencao": f", perto do caixa mínimo de {moeda(efeito.regua)}.",
            "saudavel": f", acima do caixa mínimo de {moeda(efeito.regua)}.",
        }[efeito.status]
    else:
        fim = ", abaixo de zero." if efeito.status == "critico" else "."
    texto = [
        Trecho(texto=cabeca, destaque=True),
        Trecho(
            texto=(
                f"{vencem}; com {'ele' if um else 'eles'}, o menor saldo projetado cai de "
                f"{moeda_sinal(v0)} ({dia_mes(d0)}) para "
            )
        ),
        Trecho(texto=f"{moeda_sinal(v1)} em {dia_mes(d1)}", destaque=True),
        Trecho(texto=fim),
    ]
    return AlertaLista(status=efeito.status, texto=texto)


# ---------- os cartões ----------

COLUNAS_SUGESTAO = [
    ColunaLista(rotulo="Produto", alinhar="esquerda", ordenavel=True),
    ColunaLista(rotulo="Estoque", ocultar_no_celular=True, ordenavel=True),
    ColunaLista(rotulo="Mínimo", ocultar_no_celular=True, ordenavel=True),
    ColunaLista(rotulo="Em trânsito", ocultar_no_celular=True, ordenavel=True),
    ColunaLista(rotulo="Dias de venda", ordenavel=True),
    ColunaLista(rotulo="Entrega", ocultar_no_celular=True, ordenavel=True),
    ColunaLista(rotulo="Venda por dia", ocultar_no_celular=True, ordenavel=True),
    ColunaLista(rotulo="Sugestão", ordenavel=True),
    ColunaLista(rotulo="Vence", ocultar_no_celular=True, ordenavel=True),
]


def _secao(p: estoque.Produto) -> str:
    return rotulo(p.secao) if p.secao else "Sem seção"


def abertura(s: Sugestao, aperto: bool, com_unidade: bool, horizonte: int) -> AberturaLista:
    conta = BlocoAbertura(
        titulo="A conta",
        linhas=[
            LinhaBloco(
                rotulo="Venda média por dia, últimos 3 meses",
                valor=Valor(valor=q(s.venda_simulada), unidade="brl", casas_mil=1),
            ),
            LinhaBloco(
                rotulo=f"Dias a cobrir: entrega do fornecedor + {horizonte} do horizonte",
                valor=Valor(valor=q(s.dias_cobrir, 1), unidade="dias"),
                operador="×",
            ),
            LinhaBloco(rotulo="Necessidade", valor=brl(s.necessidade), operador="="),
            LinhaBloco(rotulo="Estoque hoje", valor=brl(s.p.estoque), operador="−"),
            LinhaBloco(rotulo="Em trânsito", valor=brl(s.transito), operador="−"),
            LinhaBloco(rotulo="Sugestão de compra", valor=brl(s.valor), operador="=", forte=True),
        ],
    )
    linhas = [
        LinhaBloco(rotulo="Fornecedor", valor=s.fornecedor.nome if s.fornecedor else "—"),
        LinhaBloco(rotulo="Prazo de pagamento", valor=plural(s.prazo, "dia", "dias")),
        LinhaBloco(
            rotulo=f"Pedido em {dia_mes(s.pedido)} vence em",
            valor=dia_mes(s.vencimento),
            tom="atencao" if aperto else None,
        ),
    ]
    if s.p.quilos is not None:
        kg = s.quilos
        linhas.append(
            LinhaBloco(
                rotulo="Em quilos",
                valor=(
                    f"{_kg(kg)}, a R$ {numero(s.preco_kg or ZERO, 2)} por kg"
                    if kg is not None
                    else "sem o preço por kg"
                ),
            )
        )
    elif com_unidade:
        linhas.append(LinhaBloco(rotulo="Em quilos", valor="vende por unidade"))
    return AberturaLista(
        blocos=[
            conta,
            BlocoAbertura(titulo="O pedido", linhas=linhas, alerta=NO_APERTO if aperto else None),
        ],
        links=LINKS,
    )


def _busca(p: estoque.Produto) -> str:
    """Nome, família e código: quem procura "dianteiro" acha os cortes da família."""
    familia = "" if p.familia == estoque.SEM_FAMILIA else p.familia
    return " ".join(x for x in (p.nome, familia, p.codigo) if x)


def lista_sugestao(
    lista: Sequence[Sugestao],
    efeito: EfeitoCaixa | None,
    fer: frozenset[date],
    horizonte: int,
    sem_transito: bool,
) -> CartaoLista:
    com_unidade = any(s.p.quilos is not None for s in lista)
    linhas = []
    for s in lista:
        aperto = no_aperto(s, efeito, fer)
        p = s.p
        # o motivo embaixo do nome; o zerado (crítico) com o fundo vermelho em Dias de venda,
        # a exceção do manual para a linha crítica da lista de ação
        motivo = "Zerado" if s.zerado else "Abaixo do mínimo" if s.abaixo else None
        kg = s.quilos
        linhas.append(
            LinhaLista(
                id=p.codigo,
                celulas=[
                    Celula(
                        valor=p.nome,
                        sub=" · ".join(
                            x for x in (motivo, _secao(p), estoque.ROTULOS[s.quadrante]) if x
                        ),
                        negrito=True,
                        ordem=p.nome,
                    ),
                    Celula(valor=brl(p.estoque), ordem=cru(p.estoque)),
                    Celula(
                        valor=brl(s.minimo),
                        sub=f"{dias_texto(s.dias_minimo)} dias",
                        ordem=cru(s.minimo),
                    ),
                    Celula(valor=brl(s.transito), ordem=cru(s.transito))
                    if s.transito > 0
                    else Celula(valor="—", tom="apagado", ordem=0),
                    Celula(
                        valor=Valor(valor=q(s.cobertura, 1), unidade="dias", casas=1),
                        fundo="critico" if s.zerado else None,
                        ordem=cru(s.cobertura),
                    ),
                    Celula(
                        valor=Valor(valor=q(s.entrega, 1), unidade="dias"), ordem=cru(s.entrega)
                    ),
                    Celula(
                        valor=Valor(valor=q(s.venda_simulada), unidade="brl", casas_mil=1),
                        ordem=cru(s.venda_simulada),
                    ),
                    Celula(
                        valor=brl(s.valor),
                        negrito=s.valor > 0,
                        tom="apagado" if s.valor <= 0 else None,
                        sub=_kg(kg) if kg is not None and s.valor > 0 else None,
                        ordem=cru(s.valor),
                    ),
                    Celula(
                        valor=dia_mes(s.vencimento),
                        tom="atencao" if aperto else None,
                        ordem=float(s.prazo),
                    ),
                ],
                chaves={"secao": slug(_secao(p))},
                busca=_busca(p),
                abre=abertura(s, aperto, com_unidade, horizonte),
            )
        )
    por_secao: dict[str, list[Sugestao]] = {}
    for s in lista:
        por_secao.setdefault(_secao(s.p), []).append(s)
    ordem = sorted(por_secao, key=lambda k: (-sum((s.valor for s in por_secao[k]), ZERO), k))
    com_pedido = any(s.valor > 0 for s in lista)
    return CartaoLista(
        id="sugestao",
        tipo="lista",
        largura=12,
        cabecalho="vgx",
        titulo="Sugestão de compra",
        subtitulo=(
            f"Para cobrir a entrega e os próximos {horizonte} dias, já sem o estoque e o trânsito"
        ),
        explicacao=(
            "Pense na lista do mercado de casa: você anota o que precisa para durar até a "
            "próxima compra, sem contar o que ainda tem na despensa. Para cada produto, a "
            "conta é a venda média por dia dos últimos 3 meses, a preço de custo, vezes os dias "
            f"até o pedido chegar mais os {horizonte} dias do horizonte, menos o estoque e o "
            "que já está a caminho. Embaixo do nome vem o motivo: abaixo do mínimo é o estoque "
            "que dura menos que os dias ideais da seção, pela venda média dos últimos 60 dias "
            "(o estoque mínimo do Power BI da PJ); zerado, com o fundo vermelho, "
            "é para comprar já. O sinal no canto e o aviso em cima dizem se os pagamentos "
            "desses pedidos cabem no caixa (azul), apertam (laranja) ou furam o caixa mínimo "
            "(vermelho)."
        ),
        status=efeito.status if efeito is not None and com_pedido else None,
        colunas=COLUNAS_SUGESTAO,
        linhas=linhas,
        ordenacao=OrdenacaoLista(coluna=7, direcao="desc"),
        limite=LIMITE_SUGESTAO,
        busca=BuscaLista(rotulo="Buscar produto"),
        rotulo_total="produtos",
        vazio="Nenhum produto com essa busca neste recorte.",
        resumo=_resumo(lista, com_pagamentos=True),
        alerta=alerta_caixa(lista, efeito),
        secoes=SecoesLista(
            chave="secao",
            rotulo_todas="Todas",
            opcoes=[
                OpcaoSecaoLista(
                    id=slug(k), rotulo=k, resumo=_resumo(por_secao[k], com_pagamentos=False)
                )
                for k in ordem
            ],
        )
        if len(ordem) >= 2
        else None,
        nota=(
            "Em trânsito: a fonte de compras não diz o que já foi recebido."
            if sem_transito
            else None
        ),
    )


@dataclass(frozen=True)
class SerieMensal:
    # os meses fechados (até 12, do mais antigo) e o da referência
    meses: list[date]
    atual: date
    mediana: Decimal | None


def serie_mensal(d: DadosCompras) -> SerieMensal:
    atual = d.ref.replace(day=1)
    fechados = [mes_menos(atual, k) for k in range(MESES_GRAFICO, 0, -1)]
    com_dado = [m for m in fechados if m in d.meses]
    mediana_ = (
        mediana([d.meses[m].valor for m in com_dado])
        if len(com_dado) >= MIN_MESES_MEDIANA
        else None
    )
    return SerieMensal(meses=com_dado[-(MESES_GRAFICO - 1) :], atual=atual, mediana=mediana_)


def _status_mes(valor: Decimal, mediana_: Decimal | None) -> Status | None:
    if mediana_ is None or mediana_ <= 0:
        return None
    if valor > mediana_ * ACIMA_MEDIANA:
        return "critico"
    return "atencao" if valor > mediana_ else None


def cartao_mensal(d: DadosCompras, s: SerieMensal) -> CartaoGraficos | None:
    if s.mediana is None:
        return None
    med = s.mediana
    atual = d.meses.get(s.atual, MesCompras(ZERO, 0))

    def cor(valor: Decimal) -> Status | None:
        # regra de exceção: o mês normal neutro; o que passou da mediana em laranja (nunca
        # vermelho em coluna)
        return "atencao" if valor > med else None

    def cor_coluna(valor: Decimal) -> Literal["azul", "laranja"]:
        # pedido do usuário (11/12/2026): acima da régua em azul, na régua ou abaixo em laranja
        return "azul" if valor > med else "laranja"

    pontos = [
        PontoCombo(
            rotulo=rotulo_eixo(m),
            titulo=mes_ano(m).capitalize(),
            valor=q(d.meses[m].valor),
            referencia=q(med),
            linha=q(d.meses[m].valor / med * CEM, 1),
            status=cor(d.meses[m].valor),
            cor=cor_coluna(d.meses[m].valor),
        )
        for m in s.meses
    ]
    parcial = mes_parcial(d.ref)
    pontos.append(
        PontoCombo(
            rotulo=f"até {dia_mes(d.ref)}" if parcial else rotulo_eixo(s.atual),
            titulo=f"{mes_ano(s.atual).capitalize()}"
            + (f", até {dia_mes(d.ref)}" if parcial else ""),
            valor=q(atual.valor),
            referencia=q(med),
            linha=q(atual.valor / med * CEM, 1),
            status=cor(atual.valor),
            cor=cor_coluna(atual.valor),
        )
    )
    doze = sum((d.meses[m].valor for m in s.meses), ZERO) + atual.valor
    pedidos = sum(d.meses[m].pedidos for m in s.meses) + atual.pedidos
    status_atual = _status_mes(atual.valor, med)
    rodape = None
    if parcial and atual.valor > med:
        rodape = [
            Trecho(
                texto=(
                    f"{nome_mes(s.atual).capitalize()} já passou da mediana de um mês inteiro em "
                    f"{plural(d.ref.day, 'dia', 'dias')}"
                ),
                destaque=True,
            ),
            Trecho(texto=f": {moeda(atual.valor)} contra {moeda(med)}."),
        ]
    elif s.meses and _status_mes(d.meses[s.meses[-1]].valor, med) == "critico":
        ultimo = s.meses[-1]
        acima = (d.meses[ultimo].valor / med - 1) * CEM
        rodape = [
            Trecho(
                texto=f"{nome_mes(ultimo).capitalize()} fechou {pct_texto(acima, 0)} acima da "
                "mediana",
                destaque=True,
            ),
            Trecho(texto=f": {moeda(d.meses[ultimo].valor)} contra {moeda(med)}."),
        ]
    # laranja e azul (11/12/2026, pedido do usuário): laranja na mediana ou abaixo, azul acima
    legenda = [ItemLegenda(nome="Na mediana ou abaixo", marca="quadrado-laranja")]
    if any(p.status for p in pontos):
        legenda.append(ItemLegenda(nome="Acima da mediana", marca="quadrado-azul"))
    legenda.append(ItemLegenda(nome="Mediana", marca="traco"))
    ate = f", só até {dia_mes(d.ref)}" if parcial else ""
    return CartaoGraficos(
        id="compras-mes",
        tipo="graficos",
        largura=7,
        cabecalho="vgx",
        titulo="Compras mês a mês",
        subtitulo=(
            f"Contra a mediana de 12 meses; a última coluna é {nome_mes(s.atual)}"
            + (f" até {dia_mes(d.ref)}" if parcial else "")
        ),
        explicacao=(
            "Pense na conta do mercado de casa: um mês ou outro passa do normal, mas vários "
            "seguidos acima pedem atenção. Cada coluna é quanto a empresa comprou no mês "
            "(pedidos emitidos, a preço de custo) e o traço é a mediana dos últimos 12 meses "
            "fechados, a régua enquanto não há orçamento de compras; a linha de cima é o mês "
            "em % da mediana. Coluna laranja ficou na mediana ou abaixo; azul passou dela. A "
            f"última coluna é {nome_mes(s.atual)}{ate}"
            + (
                ": se ela já passou da mediana antes de o mês acabar, o mês vai fechar acima."
                if parcial
                else "."
            )
        ),
        legenda=legenda,
        graficos=[
            GraficoCartao(
                alto=True,
                grafico=GraficoCombo(
                    tipo="combo",
                    unidade="brl",
                    nomes=NomesCombo(valor="Comprado", referencia="Mediana", linha="% da mediana"),
                    escala_linha=Escala(unidade="pct", casas=0),
                    pontos=pontos,
                ),
            )
        ],
        quadros=[
            QuadroCartao(
                rotulo=f"Comprado em {len(s.meses) + 1} meses",
                titulo=moeda(doze),
                texto=plural(pedidos, "pedido", "pedidos"),
            ),
            QuadroCartao(
                rotulo="Mediana mensal",
                titulo=moeda(med),
                texto="a régua, sem orçamento de compras",
            ),
            QuadroCartao(
                rotulo=f"{nome_mes(s.atual).capitalize()}"
                + (f" até {dia_mes(d.ref)}" if parcial else ""),
                titulo=moeda(atual.valor),
                texto=f"{pct_texto(atual.valor / med * CEM, 0)} da mediana",
                status=status_atual,
            ),
        ],
        rodape=rodape,
    )


def cartao_pareto(lista: Sequence[Fornecedor], ref: date) -> CartaoPareto | None:
    total = sum((f.valor for f in lista), ZERO)
    if not lista or total <= 0:
        return None
    itens = []
    acumulado = ZERO
    corte: int | None = None
    for i, f in enumerate(lista, start=1):
        parte = f.valor / total * CEM
        acumulado += parte
        if corte is None and acumulado >= CORTE_PARETO:
            corte = i
        itens.append(
            ItemPareto(
                id=f.codigo,
                posicao=i,
                nome=f.nome,
                sub=f.fornece,
                valor=q(f.valor),
                participacao=pct(parte),
                acumulado=pct(min(acumulado, CEM)),
            )
        )
    n = len(lista)
    fora = lista[LIMITE_PARETO:]
    topo = sum((f.valor for f in lista[:MAIORES]), ZERO) / total * CEM
    oitenta = corte or n
    maiores = "o maior" if min(n, MAIORES) == 1 else f"os {min(n, MAIORES)} maiores"
    de_n = plural(n, "fornecedor", "fornecedores")
    return CartaoPareto(
        id="concentracao",
        tipo="pareto",
        largura=5,
        cabecalho="vgx",
        titulo="Concentração de fornecedores",
        subtitulo=f"Compras de 12 meses até {dia_mes(ref)}: {moeda(total)} em {de_n}",
        explicacao=(
            "Pense numa feira em que quase tudo vem de poucas bancas: é cômodo, mas se uma "
            "faltar, falta mercadoria. Cada barra é um fornecedor, do que mais vendeu para a "
            "empresa nos últimos 12 meses ao que menos vendeu, com a parte dele nas compras e a "
            "soma acumulada. O tracejado marca onde a soma chega a 80% das compras. Preocupe-se "
            "quando poucos fornecedores fazem quase tudo: dão força para negociar, mas também "
            "risco se um deles falhar."
        ),
        escala=Escala(unidade="brl"),
        destaque=ResumoLista(
            valor=pct(topo, 0),
            texto=[
                Trecho(texto=f"das compras com {maiores}; "),
                Trecho(texto=plural(oitenta, "fornecedor", "fornecedores"), destaque=True),
                Trecho(texto=" fazem 80%" if oitenta != 1 else " faz 80%"),
            ],
        ),
        itens=itens,
        limite=LIMITE_PARETO,
        corte=CortePareto(
            posicao=oitenta,
            rotulo=f"80% das compras até aqui: {oitenta} de {de_n}",
        )
        if oitenta < n
        else None,
        outros=OutrosPareto(
            rotulo=f"Outros {plural(len(fora), 'fornecedor', 'fornecedores')}",
            valor=q(sum((f.valor for f in fora), ZERO)),
            participacao=pct(sum((f.valor for f in fora), ZERO) / total * CEM),
        )
        if fora
        else None,
        rotulo_acumulado="acumulado",
        busca=BuscaLista(rotulo="Buscar fornecedor"),
        vazio="Nenhum fornecedor com esse nome.",
        link=LinkTela(rotulo="Preço de compra por fornecedor →", tela="compra-preco"),
    )


def _curto(nome: str) -> str:
    """ "Frigorífico Boi Bom" → "Frig. Boi Bom" (o nome ao lado da bolha)."""
    palavras = nome.split()
    if len(nome) > 16 and len(palavras) > 1 and len(palavras[0]) > 5:
        return f"{palavras[0][:4]}. {' '.join(palavras[1:])}"
    return nome


def cartao_dispersao(
    lista: Sequence[Fornecedor], prazo_clientes: Decimal | None
) -> CartaoGraficos | None:
    total = sum((f.valor for f in lista), ZERO)
    maiores = [f for f in lista if f.prazo is not None][:NA_DISPERSAO]
    if len(maiores) < 2 or total <= 0:
        return None
    corte_y = (
        prazo_clientes
        if prazo_clientes is not None
        else mediana([f.prazo for f in maiores if f.prazo is not None])
    )
    corte_x = total / 10
    pontos = []
    for i, f in enumerate(maiores):
        prazo = f.prazo or ZERO
        abaixo = prazo_clientes is not None and prazo < prazo_clientes
        dica = [ItemValor(rotulo="Fornecedor", valor=f.nome)]
        if f.fornece:
            dica.append(ItemValor(rotulo="Fornece", valor=f.fornece))
        dica += [
            ItemValor(rotulo="Compras em 12 meses", valor=brl(f.valor)),
            ItemValor(
                rotulo="Prazo médio de pagamento",
                valor=Valor(valor=q(prazo, 0), unidade="dias"),
            ),
        ]
        pontos.append(
            PontoDispersao(
                nome=_curto(f.nome),
                x=q(f.valor),
                y=q(prazo, 1),
                tamanho=q(f.valor),
                rotular=i < ROTULADOS,
                status="atencao" if abaixo else None,
                dica=dica,
            )
        )
    linha = (
        f"o prazo dos clientes ({_dias(prazo_clientes)})"
        if prazo_clientes is not None
        else f"a mediana dos prazos ({_dias(corte_y)})"
    )
    rodape = None
    topo = [f for f in lista[:MAIORES] if f.prazo is not None]
    if (
        prazo_clientes is not None
        and topo
        and all((f.prazo or ZERO) < prazo_clientes for f in topo)
    ):
        prazos = sorted(int(q(f.prazo or ZERO, 0)) for f in topo)
        faixa = (
            f"{prazos[0]} dias" if prazos[0] == prazos[-1] else f"{prazos[0]} a {prazos[-1]} dias"
        )
        parte = sum((f.valor for f in topo), ZERO) / total * CEM
        quem, verbo = ("O maior", "dá") if len(topo) == 1 else (f"Os {len(topo)} maiores", "dão")
        rodape = [
            Trecho(
                texto=f"{quem}, com {pct_texto(parte, 0)} das compras, {verbo} {faixa} de prazo",
                destaque=True,
            ),
            Trecho(
                texto=(
                    f": menos que os {_dias(prazo_clientes)} dos clientes. A empresa paga o "
                    "fornecedor antes de receber do cliente."
                )
            ),
        ]
    legenda = []
    if any(p.status == "atencao" for p in pontos):
        legenda.append(ItemLegenda(nome="Negociar prazo", marca="ponto-atencao"))
    legenda.append(ItemLegenda(nome="Demais fornecedores", marca="ponto"))
    return CartaoGraficos(
        id="volume-prazo",
        tipo="graficos",
        largura=7,
        cabecalho="vgx",
        titulo="Fornecedores: volume contra prazo",
        subtitulo=f"Os {len(maiores)} maiores; a linha horizontal é {linha}",
        explicacao=(
            "Pense em quem te vende fiado: quanto mais você compra de alguém, mais força tem "
            "para pedir prazo. Cada bolha é um fornecedor: para a direita, mais compras em 12 "
            "meses; para cima, mais dias de prazo para pagar (vencimento menos emissão do "
            f"pedido). A linha horizontal é {linha}; a vertical, 10% das compras "
            f"({moeda(corte_x)} em 12 meses). "
            + (
                "Bolha laranja: o fornecedor dá menos prazo do que os clientes levam para "
                "pagar, e a empresa paga antes de receber; preocupe-se quando as maiores "
                "estão aí, embaixo à direita."
                if prazo_clientes is not None
                else "Embaixo à direita ficam os grandes com prazo curto: é ali que negociar "
                "rende mais."
            )
        ),
        legenda=legenda,
        graficos=[
            GraficoCartao(
                grafico=GraficoDispersao(
                    tipo="dispersao",
                    eixo_x=EixoDispersao(rotulo="Compras em 12 meses", unidade="brl"),
                    eixo_y=EixoDispersao(rotulo="Prazo de pagamento", unidade="dias"),
                    corte_x=q(corte_x),
                    corte_y=q(corte_y, 1),
                    quadrantes=[
                        Quadrante(posicao="superior-esquerdo", rotulo="Prazo bom, pouco volume"),
                        Quadrante(posicao="superior-direito", rotulo="Prazo bom, muito volume"),
                        Quadrante(posicao="inferior-esquerdo", rotulo="Prazo curto, pouco volume"),
                        Quadrante(posicao="inferior-direito", rotulo="Negociar prazo"),
                    ],
                    pontos=pontos,
                )
            )
        ],
        rodape=rodape,
    )


def liberam(f: Fornecedor) -> Decimal:
    """Compras por mês ÷ 30 × 10."""
    return f.valor / MESES_GRAFICO / 30 * DIAS_A_MAIS


def tabela_negociar(
    lista: Sequence[Fornecedor],
    prazo_clientes: Decimal | None,
    sugestao: Decimal,
    horizonte: int,
) -> CartaoTabela | None:
    if prazo_clientes is None:
        return None
    # todos, do maior para o menor: o front mostra os `LIMITE_LISTA` primeiros
    curtos = [f for f in lista if f.prazo is not None and f.prazo < prazo_clientes]
    if not curtos:
        return None
    linhas = [
        LinhaTabela(
            celulas=[
                Celula(
                    valor=f.nome,
                    sub=f"{moeda(f.valor / MESES_GRAFICO)} por mês",
                    negrito=True,
                ),
                Celula(valor=Valor(valor=q(f.prazo or ZERO, 0), unidade="dias")),
                Celula(valor=brl(liberam(f)), negrito=True),
            ]
        )
        for f in curtos
    ]
    topo = curtos[:MAIORES]
    soma = sum((liberam(f) for f in topo), ZERO)
    quem = "o maior" if len(topo) == 1 else f"os {len(topo)} maiores"
    fim = ", sem custo financeiro"
    if sugestao > 0:
        fim += f": {pct_texto(soma / sugestao * CEM, 0)} da sugestão de {horizonte} dias."
    else:
        fim += "."
    texto = [
        Trecho(texto=f"+{DIAS_A_MAIS} dias com {quem} liberam "),
        Trecho(texto=f"{moeda(soma)} no caixa", destaque=True),
        Trecho(texto=fim),
    ]
    return CartaoTabela(
        id="negociar-prazo",
        tipo="tabela",
        variante="compacta",
        largura=5,
        cabecalho="vgx",
        titulo="Onde negociar prazo",
        subtitulo=(
            f"Maiores fornecedores que dão menos de {_dias(prazo_clientes)}, do maior para o menor"
        ),
        explicacao=(
            "Pense em pagar a conta alguns dias depois sem juros: o dinheiro fica mais tempo "
            "com você. Aqui estão os maiores fornecedores que dão menos prazo do que os "
            f"clientes levam para pagar a empresa ({_dias(prazo_clientes)}). A última coluna é "
            f"quanto fica no caixa se cada um der {DIAS_A_MAIS} dias a mais: o que a empresa "
            f"compra dele em {DIAS_A_MAIS} dias (compras por mês ÷ 30 × {DIAS_A_MAIS}). Comece "
            "pelos de cima, que são os que mais liberam."
        ),
        colunas=[
            ColunaTabela(rotulo="Fornecedor", alinhar="esquerda"),
            ColunaTabela(rotulo="Prazo hoje"),
            ColunaTabela(rotulo=f"+{DIAS_A_MAIS} dias liberam"),
        ],
        linhas=linhas,
        limite=LIMITE_LISTA,
        rodape=texto,
    )


# ---------- o topo (padrão M3.8) ----------

# REGRAS PROVISÓRIAS do status do topo (as mesmas da seção Compras da Visão geral); os limites
# vão ser ajustáveis por empresa. Mudou um limite, mude o texto aqui.
REGRA_COMPRADO = (
    "Contra a mediana do que a empresa comprou por mês nos últimos 12 meses fechados (ainda "
    "não há orçamento de compras): até a mediana, sem sinal; acima dela, atenção; mais de 10% "
    "acima, crítico. Regra provisória: vai ser ajustável por empresa."
)
REGRA_SUGESTAO = (
    "O menor saldo de caixa projetado dos próximos 60 dias, já com os pagamentos destes "
    "pedidos, contra o caixa mínimo: saudável mais de 20% acima dele; atenção até 20% acima; "
    "crítico abaixo. Sem caixa mínimo cadastrado, a régua é o zero. Regra provisória: vai ser "
    "ajustável por empresa."
)
REGRA_PRAZO = (
    "Contra o prazo em que os clientes pagam a empresa (títulos pagos nos últimos 3 meses): "
    "saudável se a empresa paga os fornecedores no mesmo prazo ou depois; atenção se paga "
    "antes de receber. Regra provisória: vai ser ajustável por empresa."
)
MENOS = "−"
# meses do minigráfico, com o corrente
MESES_TENDENCIA = 6
TELA = "compras"


def _pct_sinal(v: Decimal) -> str:
    """+27%, −52% (inteiro); zero: "na mediana"."""
    r = arredondado(v, 0)
    if r == 0:
        return "na mediana"
    return (MENOS if r < 0 else "+") + numero(abs(r)) + "%"


def _dias(v: Decimal) -> str:
    """ "1 dia", "31 dias" (inteiro)."""
    r = arredondado(v, 0)
    return "1 dia" if r == 1 else f"{numero(r)} dias"


def itens_topo(
    d: DadosCompras,
    serie: SerieMensal,
    lista: Sequence[Sugestao],
    efeito: EfeitoCaixa | None,
    horizonte: int,
    *,
    painel: bool,
) -> list[dict[str, Any]]:
    """Os cartões pequenos do topo (comprado no mês, sugestão de compra, prazo de pagamento e
    em trânsito), como campos de `CartaoPequeno`: o painel faz `ItemVgx` e a seção Compras
    da Visão geral, `KpiVg` (`painel=False`: com o link para o painel, o valor por extenso
    e sem a `regra`, como ela sempre foi)."""
    fechado = not mes_parcial(d.ref)
    med = serie.mediana if serie.mediana is not None and serie.mediana > 0 else None
    atual = d.meses.get(serie.atual, MesCompras(ZERO, 0)).valor
    compacto = None if painel else False
    destino = None if painel else TELA

    def com_regra(regra: str, status: Status | None) -> str | None:
        return regra if painel and status is not None else None

    periodo = (
        f"Compras de {nome_mes(serie.atual)}" if fechado else f"Compras de 1º a {dia_mes(d.ref)}"
    )
    meses_t = [*serie.meses[-(MESES_TENDENCIA - 1) :], serie.atual]
    real_t = [q(d.meses.get(m, MesCompras(ZERO, 0)).valor, 0) for m in meses_t]
    status_comprado = _status_mes(atual, med)
    comprado: dict[str, Any] = {
        "rotulo": f"Comprado em {nome_mes(serie.atual)}"
        if fechado
        else f"Comprado até {dia_mes(d.ref)}",
        "valor": brl(atual, compacto=compacto),
        "tela_destino": destino,
    }
    if med is not None:
        desvio = (atual / med - 1) * CEM
        comprado |= {
            "curto": f"mediana {moeda(med)}",
            "delta": _pct_sinal(desvio),
            "delta_ruim": arredondado(desvio, 0) > 0,
            "status": status_comprado,
            "explicacao": (
                f"{periodo}, contra a mediana do que a empresa comprou por mês nos últimos 12 "
                f"meses fechados ({moeda(med)}). Ainda não há orçamento de compras: a mediana é "
                + ("a régua." if painel else "a régua, como no painel Compras.")
                + (
                    " O minigráfico mostra os últimos seis meses; o último é o mês em andamento."
                    if painel and not fechado
                    else ""
                )
            ),
            "regra": com_regra(REGRA_COMPRADO, status_comprado),
            "tendencia": TendenciaVgx(
                rotulos=[rotulo_eixo(m) for m in meses_t],
                real=real_t,
                referencia=[q(med, 0)] * len(meses_t),
                unidade="brl",
                casas=2,
                nomes=NomesTendencia(real="Comprado", referencia="Mediana"),
            ),
        }
    else:
        comprado |= {
            "curto": "pedidos emitidos, a custo",
            "explicacao": (
                f"{periodo}: os pedidos de compra emitidos, a preço de custo. Ainda não há meses "
                "fechados suficientes para a mediana, a régua das compras do mês."
            ),
            "tendencia": TendenciaVgx(
                rotulos=[rotulo_eixo(m) for m in meses_t],
                real=real_t,
                unidade="brl",
                casas=2,
                nomes=NomesTendencia(real="Comprado"),
            ),
        }
    itens = [comprado]
    com = [s for s in lista if s.valor > 0]
    n = plural(len(com), "produto", "produtos")
    status_sugestao = efeito.status if efeito is not None and com else None
    itens.append(
        {
            "rotulo": "Sugestão de compra",
            "valor": brl(sum((s.valor for s in com), ZERO), compacto=compacto),
            "curto": f"{n}, {horizonte} dias",
            "status": status_sugestao,
            "explicacao": (
                f"O que comprar para repor o mínimo dos próximos {horizonte} dias, em {n}."
                + (
                    " O status é o do caixa: o menor saldo dos próximos 60 dias com os "
                    "pagamentos desses pedidos, contra o caixa mínimo."
                    if status_sugestao is not None
                    else ""
                )
                + (
                    f" Os pagamentos vencem {pg.removeprefix('pagamentos ')}."
                    if painel and (pg := _pagamentos(lista))
                    else ""
                )
            ),
            "regra": com_regra(REGRA_SUGESTAO, status_sugestao),
            "tela_destino": destino,
        }
    )
    if d.prazo_recente is not None:
        prazo = arredondado(d.prazo_recente, 0)
        delta: str | None = None
        ruim: bool | None = None
        status: Status | None = None
        if d.prazo_clientes is not None:
            clientes = arredondado(d.prazo_clientes, 0)
            curto = f"recebe em {_dias(clientes)}"
            dif = prazo - clientes
            delta = (MENOS if dif < 0 else "+") + _dias(abs(dif))
            ruim = d.prazo_recente < d.prazo_clientes
            status = "saudavel" if d.prazo_recente >= d.prazo_clientes else "atencao"
        else:
            curto = "nas compras dos últimos 3 meses"
        antes = ""
        if painel and d.prazo_anterior is not None:
            anterior = arredondado(d.prazo_anterior, 0)
            antes = (
                " Nos 3 meses anteriores, era o mesmo."
                if anterior == prazo
                else f" Nos 3 meses anteriores, eram {_dias(anterior)}."
            )
        itens.append(
            {
                "rotulo": "Prazo de pagamento",
                "valor": Valor(valor=prazo, unidade="dias", casas=0),
                "curto": curto,
                "delta": delta,
                "delta_ruim": ruim,
                "status": status,
                "explicacao": (
                    "Em quantos dias, em média, a empresa paga os fornecedores"
                    + (
                        ", contra o prazo em que os clientes pagam: a diferença sai do caixa."
                        if d.prazo_clientes is not None
                        else ", nas compras dos últimos 3 meses."
                    )
                    + antes
                ),
                "regra": com_regra(REGRA_PRAZO, status),
                "tela_destino": destino,
            }
        )
    if d.transito is not None:
        itens.append(
            {
                "rotulo": "Em trânsito",
                "valor": brl(sum(d.transito.values(), ZERO), compacto=compacto),
                "curto": "pedidos não recebidos",
                "explicacao": (
                    f"Pedidos de compra feitos nos últimos {DIAS_TRANSITO} dias e ainda não "
                    "recebidos."
                ),
                "tela_destino": destino,
            }
        )
    # sem os None: o CartaoPequeno usa o padrão dele
    return [{k: v for k, v in item.items() if v is not None} for item in itens]


def destaques(
    d: DadosCompras,
    serie: SerieMensal,
    lista: Sequence[Sugestao],
    efeito: EfeitoCaixa | None,
    horizonte: int,
) -> list[ItemVgx]:
    return [
        ItemVgx(padrao="vgx", **campos)
        for campos in itens_topo(d, serie, lista, efeito, horizonte, painel=True)
    ]


def apoios(d: DadosCompras, lista: Sequence[Fornecedor], s: SerieMensal) -> list[ItemVgx]:
    """A linha de números, neutra (sem status)."""
    total = sum((f.valor for f in lista), ZERO)
    saida = [
        ItemVgx(
            padrao="vgx",
            rotulo="Fornecedores ativos",
            valor=qtd(Decimal(len(lista))),
            curto="com compra em 12 meses",
            explicacao="Quantos fornecedores venderam para a empresa nos últimos 12 meses.",
        )
    ]
    if total > 0:
        topo = sum((f.valor for f in lista[:MAIORES]), ZERO) / total * CEM
        saida.append(
            ItemVgx(
                padrao="vgx",
                rotulo=f"{MAIORES} maiores fornecedores",
                valor=pct(topo, 0),
                curto="das compras de 12 meses",
                explicacao=(
                    f"Quanto das compras dos últimos 12 meses foi para os {MAIORES} maiores "
                    "fornecedores. Quanto maior, mais a empresa depende deles."
                ),
            )
        )
    atual = d.meses.get(s.atual)
    fechado = not mes_parcial(d.ref)
    saida.append(
        ItemVgx(
            padrao="vgx",
            rotulo="Pedidos de compra",
            valor=qtd(Decimal(atual.pedidos if atual else 0)),
            curto=f"em {nome_mes(s.atual)}" if fechado else f"de 1º a {dia_mes(d.ref)}",
            explicacao=(
                f"Quantos pedidos de compra foram emitidos em {nome_mes(s.atual)}"
                + ("." if fechado else f", até {dia_mes(d.ref)}.")
            ),
        )
    )
    if s.mediana is not None:
        saida.append(
            ItemVgx(
                padrao="vgx",
                rotulo="Mediana mensal",
                valor=brl(s.mediana),
                curto="dos 12 meses fechados",
                explicacao=(
                    "O valor do meio do que a empresa comprou por mês nos últimos 12 meses "
                    "fechados: a régua das compras do mês, enquanto não há orçamento de compras."
                ),
            )
        )
    return saida


def montar_conteudo(d: DadosCompras, pedidos: Mapping[str, str | None]) -> Conteudo:
    """O painel a partir dos dados lidos (função pura). `pedidos`: horizonte e simular."""
    h = escolher(FILTRO_HORIZONTE, pedidos.get("horizonte"))
    horizonte = int(h[0]) if h else int(FILTRO_HORIZONTE.filtro.padrao)
    sim = escolher(FILTRO_SIMULAR, pedidos.get("simular"))
    fator = SIMULACOES[sim[0] if sim else "atual"][1]
    filtros = [FILTRO_HORIZONTE.filtro, FILTRO_SIMULAR.filtro]
    lista_forn = fornecedores(d)
    if not lista_forn and not d.venda3:
        return Conteudo(filtros=filtros)
    lista = sugestoes(d, horizonte, fator)
    fer = d.caixa.feriados if d.caixa is not None else frozenset()
    efeito = efeito_caixa(d.caixa, lista) if d.caixa is not None else None
    serie = serie_mensal(d)
    total_sugestao = sum((s.valor for s in lista), ZERO)
    cartoes: list[Cartao | None] = [
        lista_sugestao(lista, efeito, fer, horizonte, d.transito is None) if lista else None,
        cartao_mensal(d, serie),
        cartao_pareto(lista_forn, d.ref),
        cartao_dispersao(lista_forn, d.prazo_clientes),
        tabela_negociar(lista_forn, d.prazo_clientes, total_sugestao, horizonte),
    ]
    return Conteudo(
        filtros=filtros,
        destaques=destaques(d, serie, lista, efeito, horizonte),
        apoios=apoios(d, lista_forn, serie),
        cartoes=em_fileiras([c for c in cartoes if c is not None]),
    )


# ---------- leitura ----------

CAMPOS_COMPRAS: Mapping[str, tuple[str, Tipo]] = {
    "dia": ("data", "data"),
    "vencimento": ("vencimento", "data"),
    "pedido": ("pedido", "texto"),
    "recebimento": ("recebimento", "texto"),
    "fornecedor": ("fornecedor", "texto"),
    "produto": ("produto", "texto"),
    "quantidade": ("quantidade", "numero"),
    "custo_unitario": ("custo_unitario", "numero"),
    "valor": ("valor", "numero"),
}
CAMPOS_FORNECEDOR: Mapping[str, tuple[str, Tipo]] = {
    "codigo": ("codigo", "texto"),
    "nome": ("nome", "texto"),
    "razao": ("razao", "texto"),
}
CAMPOS_RECEBER: Mapping[str, tuple[str, Tipo]] = {
    "emissao": ("emissao", "data"),
    "pagamento": ("pagamento", "data"),
    "valor": ("valor", "numero"),
}


def entrega(valor: Any) -> tuple[Decimal, dict[str, Decimal]]:
    """`compras.dias_entrega` → (padrão, dias por fornecedor); inválido vale o padrão."""
    padrao = ENTREGA_PADRAO
    por_fornecedor: dict[str, Decimal] = {}
    if isinstance(valor, dict):
        try:
            if valor.get("padrao") is not None:
                padrao = Decimal(str(valor["padrao"]))
            for codigo, dias in (valor.get("fornecedores") or {}).items():
                por_fornecedor[str(codigo).strip()] = Decimal(str(dias))
        except (ArithmeticError, AttributeError, ValueError):
            return ENTREGA_PADRAO, {}
    return padrao, por_fornecedor


def _consultas(ctx: ContextoConsolidado, ref: date) -> tuple[dict[str, Consulta], bool] | None:
    """As consultas das compras, numa ida; e se a fonte diz o que foi recebido. None sem
    compras por produto."""
    conn = ctx.sessao.conn
    c = ctx.cliente_id
    compras = [
        t
        for t in tabelas_do_cliente(conn, c, "f_compras_", COLUNAS_COMPRAS)
        if coluna(t, "data")
        and coluna(t, "fornecedor")
        and coluna(t, "produto")
        and (coluna(t, "valor") or (coluna(t, "quantidade") and coluna(t, "custo_unitario")))
    ]
    if not compras:
        return None
    vendas = tabelas_do_cliente(conn, c, "f_vendas_", COLUNAS_VENDAS_PAINEL)
    cadastro = [
        t
        for t in tabelas_do_cliente(conn, c, "d_fornecedor_", COLUNAS_FORNECEDOR)
        if coluna(t, "codigo")
    ]
    receber = [
        t
        for t in tabelas_do_cliente(conn, c, "f_receitas_", COLUNAS_RECEBER)
        if coluna(t, "emissao") and coluna(t, "pagamento") and coluna(t, "valor")
    ]
    com_recebimento = all(coluna(t, "recebimento") for t in compras)
    filtro = filtro_empresa(ctx)
    inicio = um_ano_antes(ref)
    tres = menos_meses(ref, 3)
    p = parametros(
        ctx,
        ref=ref,
        inicio=inicio,
        tres=tres,
        seis=menos_meses(ref, 6),
        transito=ref - timedelta(days=DIAS_TRANSITO),
        meses=mes_menos(ref.replace(day=1), MESES_GRAFICO),
    )
    linhas_compra = sql.SQL(
        """
        select dia, vencimento, pedido, recebimento, fornecedor, produto, custo_unitario,
               coalesce(valor, quantidade * custo_unitario) as valor
          from ({c}) x
         where dia is not null and dia <= %(ref)s
        """
    ).format(c=selecao(compras, CAMPOS_COMPRAS, filtro))
    consultas: dict[str, Consulta] = {
        "compras": (
            sql.SQL(
                """
                with c as materialized ({linhas})
                select 'fp' as parte, fornecedor, produto, null::date as mes,
                       sum(valor) as valor,
                       sum((vencimento - dia) * valor) filter (where vencimento is not null)
                           as dias_valor,
                       sum(valor) filter (where vencimento is not null) as valor_prazo,
                       null::bigint as pedidos
                  from c
                 where dia > %(inicio)s and fornecedor is not null and produto is not null
                 group by fornecedor, produto
                union all
                select 'mes', null, null, date_trunc('month', dia)::date, sum(valor), null,
                       null, count(distinct pedido)
                  from c where dia >= %(meses)s group by 4
                union all
                select 'transito', null, produto, null, sum(valor), null, null, null
                  from c
                 where recebimento is null and dia > %(transito)s and produto is not null
                 group by produto
                union all
                select 'prazo', null, null, null, null,
                       sum((vencimento - dia) * valor) filter (where dia > %(tres)s),
                       sum(valor) filter (where dia > %(tres)s),
                       null
                  from c where vencimento is not null and dia > %(seis)s
                union all
                select 'prazo_antes', null, null, null, null,
                       sum((vencimento - dia) * valor) filter (where dia <= %(tres)s),
                       sum(valor) filter (where dia <= %(tres)s),
                       null
                  from c where vencimento is not null and dia > %(seis)s
                """
            ).format(linhas=linhas_compra),
            p,
        ),
        "custo": (
            sql.SQL(
                """
                select distinct on (produto) produto, custo_unitario
                  from ({linhas}) c
                 where produto is not null and custo_unitario > 0
                 order by produto, dia desc
                """
            ).format(linhas=linhas_compra),
            p,
        ),
    }
    if vendas:
        consultas["venda3"] = (
            sql.SQL(
                """
                select produto, sum(coalesce(custo, 0)) as custo
                  from ({v}) v
                 where produto is not null and dia > %(tres)s and dia <= %(ref)s
                 group by produto
                """
            ).format(v=selecao(vendas, CAMPOS_VENDAS, filtro)),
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
    if receber:
        consultas["receber"] = (
            sql.SQL(
                """
                select sum(greatest(pagamento - emissao, 0) * valor) as dias_valor,
                       sum(valor) as valor
                  from ({r}) r
                 where pagamento > %(tres)s and pagamento <= %(ref)s and emissao is not null
                   and pagamento >= date '1901-01-01' and valor > 0
                """
            ).format(r=selecao(receber, CAMPOS_RECEBER, filtro)),
            p,
        )
    return consultas, com_recebimento


def _razao(dias_valor: Any, valor: Any) -> Decimal | None:
    return Decimal(dias_valor) / Decimal(valor) if dias_valor is not None and valor else None


def dados_das_linhas(
    ref: date, linhas: Mapping[str, list[Any]], com_recebimento: bool
) -> DadosCompras:
    d = DadosCompras(ref=ref, dias3=(ref - menos_meses(ref, 3)).days)
    compras: list[CompraFornecedorProduto] = []
    meses: dict[date, MesCompras] = {}
    transito: dict[str, Decimal] = {}
    for r in linhas["compras"]:
        parte = r["parte"]
        if parte == "fp":
            compras.append(
                CompraFornecedorProduto(
                    fornecedor=r["fornecedor"],
                    produto=r["produto"],
                    valor=r["valor"] or ZERO,
                    dias_valor=r["dias_valor"] or ZERO,
                    valor_prazo=r["valor_prazo"] or ZERO,
                )
            )
        elif parte == "mes":
            meses[r["mes"]] = MesCompras(valor=r["valor"] or ZERO, pedidos=r["pedidos"] or 0)
        elif parte == "transito":
            transito[r["produto"]] = r["valor"] or ZERO
        elif parte == "prazo":
            d.prazo_recente = _razao(r["dias_valor"], r["valor_prazo"])
        else:
            d.prazo_anterior = _razao(r["dias_valor"], r["valor_prazo"])
    d.compras = compras
    d.meses = meses
    d.transito = transito if com_recebimento else None
    d.custo_unitario = {r["produto"]: r["custo_unitario"] for r in linhas.get("custo", [])}
    d.venda3 = {r["produto"]: r["custo"] or ZERO for r in linhas.get("venda3", [])}
    d.nomes = {r["codigo"]: rotulo(r["nome"]) for r in linhas.get("fornecedores", []) if r["nome"]}
    if linhas.get("receber"):
        r = linhas["receber"][0]
        d.prazo_clientes = _razao(r["dias_valor"], r["valor"])
    return d


def ler_caixa(ctx: ContextoConsolidado, carga: UltimaCarga) -> Caixa | None:
    """O saldo projetado dos 60 dias, como na visão "Lançados + provisões" do Fluxo de
    caixa; None sem caixa."""
    lido = lidos("fluxo", lambda: fluxo_caixa.ler_fluxo(ctx, carga))
    if lido is None or lido[2] is None:
        return None
    entrada = lido[2]
    proj = projecao.Projecao(entrada)
    return Caixa(
        dias=proj.dias,
        saldos=proj.saldos(projecao.PROVISOES),
        minimo=entrada.minimo,
        feriados=entrada.feriados,
    )


def ler_dados(ctx: ContextoConsolidado, carga: UltimaCarga) -> DadosCompras | None:
    """Tudo o que a tela lê: as compras, as vendas de 3 meses e os cadastros numa ida, os
    produtos do Estoque numa ida e o caixa (como no Fluxo de caixa). None sem compras por
    produto. Os produtos e o caixa são os mesmos das telas Estoque e Fluxo de caixa: vêm do
    cache delas quando já foram lidos (base.lidos, com a pré-montagem quase sempre)."""
    ref = carga.data_snapshot
    montadas = _consultas(ctx, ref)
    if montadas is None:
        return None
    consultas, com_recebimento = montadas
    d = dados_das_linhas(ref, em_uma_ida(ctx.sessao.conn, consultas), com_recebimento)
    # o mesmo nome e a mesma data do estoque.montar
    produtos = lidos("estoque", lambda: estoque.ler_produtos(ctx, ref))
    if produtos is not None:
        d.produtos = produtos[0]
    d.entrega_padrao, d.entrega = entrega(
        vigente(parametros_do_cliente(ctx.sessao.conn, ctx.cliente_id), PARAMETRO_ENTREGA, ref)
    )
    d.caixa = ler_caixa(ctx, carga)
    return d


def montar(
    ctx: ContextoConsolidado,
    escolhido: date | None,
    carga: UltimaCarga,
    pedidos: Mapping[str, str | None],
    a_decidir: bool = False,
) -> Conteudo:
    """O painel do dia da carga (`escolhido` não vale: a tela não tem mês)."""
    escolher(FILTRO_HORIZONTE, pedidos.get("horizonte"))
    escolher(FILTRO_SIMULAR, pedidos.get("simular"))
    # o horizonte e a simulação não mudam a leitura: em cache, sem eles (ver base.lidos)
    dados = lidos("compras", lambda: ler_dados(ctx, carga))
    if dados is None:
        return Conteudo(filtros=[FILTRO_HORIZONTE.filtro, FILTRO_SIMULAR.filtro])
    return montar_conteudo(dados, pedidos)
