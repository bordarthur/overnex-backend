"""Cartões `vd-*` de Vendas no padrão visual M3.8 (mockup M3.6.4), espelho de
src/contracts/vendas.ts do overnex-frontend. A base comum (`CartaoPadraoBase`, `ItemVgx`) está
em app.telas.padrao.

Como no resto do contrato, o front só desenha: todo número, status, percentual, texto, rótulo
e nome de série vem pronto (a `legenda` de cada cartão é um objeto com os nomes das séries).
`tipo` nunca tem padrão: com response_model_exclude_defaults, sumiria do JSON. Pelo mesmo
motivo, campo que o front precisa receber como `null` não tem padrão.
"""

from typing import Literal

from app.telas.contrato import Status
from app.telas.contrato import Valor as Numero
from app.telas.moldura import ModeloCamel
from app.telas.padrao import CartaoPadraoBase
from app.telas.visao_geral.contrato import DetalheDia, Trecho, Unidade, Valor

# ---------- Como o mês está andando ----------


class TrechoRegua(ModeloCamel):
    """Um trecho da régua do mês: vendido (azul cheio), projeção (listrado azul), falta
    (listrado vermelho)."""

    estilo: Literal["real", "proj", "falta"]
    de: Numero
    ate: Numero
    # legenda embaixo: o nome e o valor pronto ("Vendido até hoje" · "R$ 2,18 mi")
    rotulo: str
    valor: str


class MarcaRegua(ModeloCamel):
    valor: Numero
    rotulo: str
    classe: Literal["meta", "proj"]
    lado: Literal["cima", "baixo"]


class ReguaMes(ModeloCamel):
    # o fim da barra (a supermeta)
    max: Numero
    trechos: list[TrechoRegua]
    marcas: list[MarcaRegua]
    # no fim da legenda ("Supermeta R$ 7,59 mi")
    fim: str


class RotulosAcumuladoMes(ModeloCamel):
    hoje: str
    meta: str
    supermeta: str
    previsto: str


class AcumuladoMes(ModeloCamel):
    """Um ponto por dia corrido do mês."""

    # null depois de hoje
    realizado: list[Numero | None]
    meta: list[Numero]
    supermeta: list[Numero]
    # null antes de hoje
    previsto: list[Numero | None]
    # None (sai null) quando a projeção passa da meta
    necessario: list[Numero | None] | None
    hoje: int
    rotulos: RotulosAcumuladoMes


class VisaoAndamento(ModeloCamel):
    """Uma visão do cartão (a chave Valor / Volume)."""

    id: str
    rotulo: str
    unidade: Unidade
    casas: int | None = None
    # "t" no volume
    sufixo: str | None = None
    regua: ReguaMes
    acumulado: AcumuladoMes


class DiaCorrido(ModeloCamel):
    rotulo: str
    semana: str
    # false: fim de semana ou feriado (faixa cinza); o false precisa sair
    util: bool
    # título da dica ("12/10 · seg · feriado")
    titulo: str


class LegendaAndamentoVd(ModeloCamel):
    realizado: str
    meta: str
    supermeta: str
    previsto: str
    necessario: str


class LegendaCurtaAndamento(ModeloCamel):
    meta: str
    supermeta: str
    previsto: str


class CartaoVdAndamento(CartaoPadraoBase):
    tipo: Literal["vd-andamento"]
    # a primeira é a padrão
    visoes: list[VisaoAndamento]
    dias: list[DiaCorrido]
    legenda: LegendaAndamentoVd
    legenda_curta: LegendaCurtaAndamento | None = None


# ---------- Por que a meta escorrega ----------


class TotalFatores(ModeloCamel):
    rotulo: str
    valor: Valor
    delta: str
    delta_ruim: bool
    curto: str


class ColunasFatores(ModeloCamel):
    projecao: str
    meta: str
    diferenca: str


class FatorMeta(ModeloCamel):
    nome: str
    status: Status
    projecao: str
    meta: str
    diferenca: str
    # a diferença em cinza, sem seta (fator no ponto)
    neutro: bool | None = None
    ruim: bool | None = None
    # "×", antes do nome (do segundo fator em diante)
    operador: str | None = None


class CartaoVdFatores(CartaoPadraoBase):
    tipo: Literal["vd-fatores"]
    total: TotalFatores
    equacao: str
    colunas: ColunasFatores
    fatores: list[FatorMeta]
    conclusao: list[Trecho]


# ---------- Ritmo por dia útil ----------


class DiaUtil(ModeloCamel):
    rotulo: str
    semana: str
    titulo: str
    # vendido no dia; nos dias que faltam, a nova meta do dia
    valor: Numero
    # meta do dia; nos dias que faltam, a meta original
    meta: Numero
    status: Status | None = None
    futuro: bool | None = None
    subiu: bool | None = None
    # "pós-feriado", "fim do mês"
    marca: str | None = None
    detalhe: DetalheDia | None = None


class MediaRitmo(ModeloCamel):
    valor: Numero
    rotulo: str


class RotulosRitmo(ModeloCamel):
    necessario: str
    hoje: str


class LegendaRitmo(ModeloCamel):
    bateu: str
    abaixo: str
    nova_meta: str
    meta_dia: str
    vendido: str
    nova_meta_dia: str
    meta_original: str
    media: str


class CartaoVdRitmo(CartaoPadraoBase):
    tipo: Literal["vd-ritmo"]
    dias: list[DiaUtil]
    media: MediaRitmo | None = None
    # obrigatório: o false precisa sair
    subiu: bool
    rotulos: RotulosRitmo
    legenda: LegendaRitmo
    leitura: list[Trecho]


# ---------- Os outros meses, no mesmo ponto ----------


class MesNoPonto(ModeloCamel):
    rotulo: str
    mes: str | None = None
    atual: bool | None = None
    # a data do ponto naquele mês ("09/10")
    ponto: str
    ate: Numero
    meta_ate: Numero
    pct_ate: Numero
    resto: Numero
    precisava: Numero
    pct_resto: Numero
    dias_resto: int
    status_ate: Status
    status_resto: Status
    fechou: Numero | None = None
    bateu: bool | None = None


class ModoOutrosMeses(ModeloCamel):
    id: str
    rotulo: str
    titulo_ate: str
    apoio_ate: str
    titulo_resto: str
    meses: list[MesNoPonto]
    atual: MesNoPonto
    falta: Numero
    rotulo_falta: str
    leitura_ate: list[Trecho]
    leitura_resto: list[Trecho]


class LegendaOutrosMeses(ModeloCamel):
    bateu: str
    abaixo: str
    projecao: str
    meta: str
    vendido_ate: str
    meta_ate: str
    pct_ate: str
    vendido_resto: str
    precisava: str
    dias_resto: str


class CartaoVdOutrosMeses(CartaoPadraoBase):
    tipo: Literal["vd-outros-meses"]
    modos: list[ModoOutrosMeses]
    modo_padrao: str
    legenda: LegendaOutrosMeses


# ---------- Linhas de produto ----------


class LinhaProdutoVd(ModeloCamel):
    nome: str
    receita: Numero
    # em %
    part: Numero
    # p.p. contra a média de 3 meses; None (sai null) sem base
    dif_part: Numero | None
    margem: Numero
    dif_margem: Numero | None
    # true vermelho (caiu), false azul (subiu), None cinza; o false precisa sair
    dif_margem_ruim: bool | None


class CartaoVdLinhas(CartaoPadraoBase):
    tipo: Literal["vd-linhas"]
    colunas: list[str]
    linhas: list[LinhaProdutoVd]
    total: LinhaProdutoVd
    conclusao: list[Trecho]


# ---------- Canais ----------


class CanalVenda(ModeloCamel):
    nome: str
    # "107%"
    pct: str
    vendido: Numero
    projecao: Numero
    meta: Numero
    # "−R$ 397 mil"
    diferenca: str
    ruim: bool
    # "2 vendedores"
    vendedores: str


class LegendaCanais(ModeloCamel):
    vendido: str
    projecao: str
    falta: str
    meta: str
    da_meta: str
    vendido_ate_hoje: str


class CartaoVdCanais(CartaoPadraoBase):
    tipo: Literal["vd-canais"]
    itens: list[CanalVenda]
    legenda: LegendaCanais
    conclusao: list[Trecho]


# ---------- Vendas nos últimos 12 meses ----------


class MesDoze(ModeloCamel):
    rotulo: str
    valor: Numero
    meta: Numero
    # % da meta (na dica)
    pct: Numero
    status: Status
    projecao: bool | None = None
    # só no bloco dos clientes
    ticket: Numero | None = None


class BlocoVendasDoze(ModeloCamel):
    titulo: str
    apoio: str | None = None
    meses: list[MesDoze]


class LinhaClientesDoze(ModeloCamel):
    nome: str


class BlocoClientesDoze(ModeloCamel):
    titulo: str
    apoio: str | None = None
    linha: LinhaClientesDoze | None = None
    meses: list[MesDoze]


class LegendaDoze(ModeloCamel):
    bateu: str
    abaixo: str
    projecao: str
    meta: str
    realizado: str
    pct_meta: str


class CartaoVdDozeMeses(CartaoPadraoBase):
    tipo: Literal["vd-doze-meses"]
    vendas: BlocoVendasDoze
    clientes: BlocoClientesDoze
    legenda: LegendaDoze


# ---------- Participação ----------


class SerieParticipacao(ModeloCamel):
    nome: str
    # em %, um por mês
    valores: list[Numero]


class CartaoVdParticipacao(CartaoPadraoBase):
    """Participação de cada linha nas vendas: % de cada linha por mês (somam 100), da maior
    (a destacada) à menor; até 7, o resto em "Outros"."""

    tipo: Literal["vd-participacao"]
    rotulos: list[str]
    series: list[SerieParticipacao]


# todos os cartões vd-*, numa união simples (sem Annotated): ela se achata dentro da união
# discriminada paineis.contrato.Cartao
CartaoVendas = (
    CartaoVdAndamento
    | CartaoVdFatores
    | CartaoVdRitmo
    | CartaoVdOutrosMeses
    | CartaoVdLinhas
    | CartaoVdCanais
    | CartaoVdDozeMeses
    | CartaoVdParticipacao
)
