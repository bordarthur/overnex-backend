"""Cartões `cl-*` de Clientes e pedidos no padrão visual M3.8 (mockup M3.7.0), espelho de
src/contracts/clientes.ts do overnex-frontend. A base comum (`CartaoPadraoBase`, `ItemVgx`) está
em app.telas.padrao.

Como no resto do contrato, o front só desenha: todo número, percentual, status, texto, rótulo,
a ordem das linhas e as faixas vêm prontos. `tipo` nunca tem padrão: com
response_model_exclude_defaults, sumiria do JSON. Pelo mesmo motivo, campo que o front precisa
receber como `null` não tem padrão.
"""

from typing import Literal

from app.telas.contrato import Status
from app.telas.contrato import Valor as Numero
from app.telas.moldura import ModeloCamel
from app.telas.padrao import CartaoPadraoBase
from app.telas.visao_geral.contrato import Trecho, Unidade


class ReferenciaSerieCl(ModeloCamel):
    """Orçado (laranja, um valor por mês) ou média (cinza tracejado, o mesmo em todos)."""

    tipo: Literal["orcado", "media"]
    nome: str
    valores: list[Numero]
    # o valor pronto do fim da linha ("R$ 2.934", "5,1")
    rotulo: str


class SerieLinhaCl(ModeloCamel):
    """Série mês a mês em linha: os meses fechados em preto, o último (o mês corrente)
    tracejado em azul, e a referência com o rótulo no fim."""

    titulo: str
    apoio: str | None = None
    nome: str
    rotulos: list[str]
    titulos: list[str] | None = None
    valores: list[Numero]
    unidade: Unidade
    casas: int | None = None
    # sem orçado nem média: null (o nome sai da legenda)
    referencia: ReferenciaSerieCl | None
    leitura: list[Trecho]


# ---------- Atendimentos e ticket médio ----------


class MesAtendimentosCl(ModeloCamel):
    rotulo: str
    # fechado: o número do mês; o corrente (aberto): a projeção do mês inteiro
    valor: Numero
    # o mês corrente: o realizado até hoje e, de `ate` até `valor`, a projeção listrada
    atual: bool | None = None
    ate: Numero | None = None
    titulo: str | None = None


class MediaAtendimentos(ModeloCamel):
    valor: Numero
    nome: str
    rotulo: str


class BlocoAtendimentos(ModeloCamel):
    titulo: str
    apoio: str | None = None
    meses: list[MesAtendimentosCl]
    # null: sem a linha da média
    media: MediaAtendimentos | None
    leitura: list[Trecho]


class LegendaAtendTicket(ModeloCamel):
    ate: str
    projecao: str
    media: str | None = None
    # sem orçado: null (sai da legenda)
    orcado: str | None
    atendimentos: str
    ate_hoje: str


class CartaoClAtendTicket(CartaoPadraoBase):
    tipo: Literal["cl-atend-ticket"]
    atendimentos: BlocoAtendimentos
    ticket: SerieLinhaCl
    legenda: LegendaAtendTicket


# ---------- Curva ABC ----------


class ClasseAbcCl(ModeloCamel):
    """Uma curva (A, B, C), na ordem: a primeira é a que mais vende."""

    id: str
    nome: str
    acao: str
    itens: int
    rotulo_itens: str
    # inteiros que somam 100 em cada linha (itens, receita, margem); margem null sem custo
    pct_itens: int
    pct_receita: int
    pct_margem: int | None
    texto: str
    mudou: str | None
    zona: str
    link: str


class LinhaAbc(ModeloCamel):
    id: Literal["itens", "receita", "margem"]
    rotulo: str
    total: str


class BlocoAbc(ModeloCamel):
    titulo: str
    apoio: str | None = None
    leitura: list[Trecho]


class BlocosAbc(ModeloCamel):
    peso: BlocoAbc
    itens: BlocoAbc


class MarcaPareto(ModeloCamel):
    # depois de quantos itens
    apos: int
    rotulo: str


class Pareto(ModeloCamel):
    """Um ponto por item, do que mais vende ao que menos vende."""

    nomes: list[str]
    receitas: list[Numero]
    # receita acumulada até o item, em % (0 a 100)
    acumulado: list[Numero]
    # a curva de cada item, pelo `id` da classe
    classes: list[str]
    # fim de cada curva menos a última
    cortes: list[MarcaPareto]
    destaque: MarcaPareto | None


class RotulosAbc(ModeloCamel):
    itens: str
    receita: str
    margem: str
    acumulado: str
    receita_item: str


class CartaoClAbc(CartaoPadraoBase):
    tipo: Literal["cl-abc"]
    classes: list[ClasseAbcCl]
    linhas: list[LinhaAbc]
    blocos: BlocosAbc
    pareto: Pareto
    rotulos: RotulosAbc


# ---------- Itens da curva ----------


class ItemCurva(ModeloCamel):
    # posição na fila da receita (1º é o que mais vende)
    rank: int
    nome: str
    # linha de produto, embaixo do nome ("" sem linha)
    linha: str
    # receita de 12 meses, em R$
    receita: Numero
    # receita acumulada até o item, em %
    acum: Numero
    # margem bruta, em %; null sem custo
    margem: Numero | None
    # receita mês a mês (12 meses)
    serie: list[Numero]
    # contra os 3 meses anteriores, em %; null sem venda (ou sem venda antes)
    vs3: Numero | None
    sem_venda: str | None = None
    mudou: str | None = None
    status: Status | None = None
    motivo: str | None = None


class CurvaItens(ModeloCamel):
    id: str
    opcao: str
    titulo: str
    acao: str
    resumo: str
    # quantos itens a curva tem (as `linhas` podem vir com teto)
    total: int
    # a ordem já vem pronta
    linhas: list[ItemCurva]
    # null: sem o botão "Ver todos"
    ver_todos: str | None
    leitura: list[Trecho]


class CartaoClItens(CartaoPadraoBase):
    tipo: Literal["cl-itens"]
    rotulo_chave: str
    curvas: list[CurvaItens]
    colunas: list[str]
    primeiras: int
    ver_menos: str
    periodo: str | None = None


# ---------- Movimento por dia da semana ----------


class DiaSemanaCl(ModeloCamel):
    rotulo: str
    nome: str
    # média de atendimentos por dia nos últimos 3 meses e nos 3 anteriores
    valor: Numero
    antes: Numero
    # ticket médio do dia, em R$
    ticket: Numero
    variacao: str
    # saudavel (igual ou acima dos 3 meses anteriores) ou atencao (abaixo); null sem eles
    status: Status | None


class LegendaDiaSemana(ModeloCamel):
    periodo: str
    # o texto do amarelo (atencao) e o do azul (saudavel)
    caiu: str
    acima: str | None = None
    antes: str
    ticket: str
    variacao: str
    ticket_dica: str
    por_dia: str


class CartaoClDiaSemana(CartaoPadraoBase):
    tipo: Literal["cl-dia-semana"]
    dias: list[DiaSemanaCl]
    legenda: LegendaDiaSemana
    leitura: list[Trecho]


# ---------- Faturamento por faixa de ticket ----------


class FaixaTicket(ModeloCamel):
    rotulo: str
    # participação inteira (cada coluna soma 100)
    atendimentos: int
    faturamento: int
    qtd: int
    valor: Numero
    ticket: Numero


class BarraFaixas(ModeloCamel):
    rotulo: str
    total: str


class BarrasFaixas(ModeloCamel):
    atendimentos: BarraFaixas
    faturamento: BarraFaixas


class RotulosFaixas(ModeloCamel):
    do_faturamento: str
    dos_atendimentos: str
    ticket: str


class CartaoClFaixas(CartaoPadraoBase):
    tipo: Literal["cl-faixas"]
    periodo: str
    faixas: list[FaixaTicket]
    barras: BarrasFaixas
    rotulos: RotulosFaixas
    leitura: list[Trecho]


# ---------- Itens por atendimento e valor por item ----------


class LegendaCesta(ModeloCamel):
    fechado: str
    atual: str
    media: str | None = None


class CartaoClCesta(CartaoPadraoBase):
    tipo: Literal["cl-cesta"]
    itens: SerieLinhaCl
    valor_item: SerieLinhaCl
    legenda: LegendaCesta


CartaoClientes = (
    CartaoClAtendTicket
    | CartaoClAbc
    | CartaoClItens
    | CartaoClDiaSemana
    | CartaoClFaixas
    | CartaoClCesta
)
