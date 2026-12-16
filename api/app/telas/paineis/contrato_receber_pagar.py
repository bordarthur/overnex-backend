"""Cartões `rp-*` de Receber e pagar no padrão visual M3.8 (mockup M3.8.3), espelho de
src/contracts/receberPagar.ts do overnex-frontend. A base comum (`CartaoPadraoBase`,
`ItemVgx`, `CaixaProximosDias`) está em app.telas.padrao.

Como no resto do contrato, o front só desenha: todo número, total, percentual, status, texto,
rótulo e frase de leitura vem pronto. `tipo` nunca tem padrão: com
response_model_exclude_defaults, sumiria do JSON. Pelo mesmo motivo, booleano que o front
precisa receber também como `false` (`quadro`, `vencido` das faixas) e campo que precisa
sair como `null` (`vencido` dos maiores saldos, `valor` e `status` da safra, `motivo` e
`chanceStatus`) são obrigatórios, sem padrão.
"""

from typing import Literal

from app.telas.contrato import Status
from app.telas.contrato import Valor as Numero
from app.telas.moldura import ModeloCamel
from app.telas.padrao import CaixaProximosDias, CartaoPadraoBase, ItemVgx, LarguraCartao
from app.telas.visao_geral.contrato import Trecho, Unidade, Valor

# tom de uma faixa de idade, o mesmo na barra, no leque, nos quadros e no mês a mês: c3 mais
# de 90 dias, c2 61 a 90, c1 31 a 60, warn 1 a 30, ok em compensação, av a vencer
TomIdade = Literal["c3", "c2", "c1", "warn", "ok", "av"]
TomVencido = Literal["c3", "c2", "c1", "warn"]


class ItemLegendaStatus(ModeloCamel):
    """Um quadradinho da legenda: a cor do status e o nome."""

    status: Status
    rotulo: str


# ---------- Caixa nos próximos dias ----------


class CartaoRpCascata(CaixaProximosDias):
    """A mesma cascata da Visão geral (`vgx-janelas`), com os dados dentro do cartão."""

    tipo: Literal["rp-cascata"]
    largura: LarguraCartao


# ---------- Contas a receber e a pagar ----------


class FaixaIdadeRp(ModeloCamel):
    """Um pedaço da barra de idade, na ordem da barra (do mais velho ao a vencer)."""

    id: str
    rotulo: str
    # em reais
    valor: Numero
    # % do em aberto: a largura do pedaço
    pct: Numero
    tom: TomIdade
    # na dica ("0,8% da carteira", "menos de 0,1% do total")
    pct_texto: str
    # embaixo do valor no quadro ("0,8%", "0,04%")
    pct_curto: str
    # obrigatórios: o `false` precisa sair
    quadro: bool
    vencido: bool


class AlertaLado(ModeloCamel):
    status: Status
    # "só 59% lançado"
    texto: str
    dica: str | None = None


class VencidoLado(ModeloCamel):
    # "Vencido total"
    rotulo: str
    valor: Valor
    # "7,4% da carteira · 64 clientes"
    texto: str


class LegendaMaiores(ModeloCamel):
    # "em R$"
    unidade: str
    # "tem vencido"
    vencido: str


class LinhaMaior(ModeloCamel):
    nome: str
    # em reais; None (sai null): sem título vencido, a linha fica neutra com o traço
    vencido: Numero | None
    a_vencer: Numero
    total: Numero
    # % do em aberto
    pct: Numero


class MaioresSaldos(ModeloCamel):
    titulo: str
    # Cliente (ou Fornecedor) · Vencido · A vencer · Total · %
    colunas: list[str]
    legenda: LegendaMaiores
    linhas: list[LinhaMaior]
    # o traço da linha sem vencido
    vazio: str


class LadoContas(ModeloCamel):
    id: str
    titulo: str
    # "em aberto R$ 7,13 mi"
    total: str
    alerta: AlertaLado | None = None
    faixas: list[FaixaIdadeRp]
    vencido: VencidoLado
    leitura: list[Trecho]
    maiores: MaioresSaldos


class CartaoRpLados(CartaoPadraoBase):
    tipo: Literal["rp-lados"]
    lados: list[LadoContas]


# ---------- Prazos médios ----------


class GrupoPrazos(ModeloCamel):
    # "A receber", "A pagar"
    rotulo: str
    itens: list[ItemVgx]


class CartaoRpPrazos(ModeloCamel):
    """A linha de números dos prazos médios, sem título de cartão."""

    tipo: Literal["rp-prazos"]
    id: str
    largura: LarguraCartao
    # nome da linha para o leitor de tela ("Prazos médios")
    rotulo: str
    grupos: list[GrupoPrazos]


# ---------- Inadimplência por mês de vencimento e em 12 meses ----------


class CelulaSafra(ModeloCamel):
    # % do que venceu no mês ainda em aberto na idade; None: o mês não chegou na idade
    valor: Numero | None
    status: Status | None


class LinhaSafra(ModeloCamel):
    mes: str
    celulas: list[CelulaSafra]


class MediaSafra(ModeloCamel):
    rotulo: str
    valores: list[Numero]


class CartaoRpSafra(CartaoPadraoBase):
    tipo: Literal["rp-safra"]
    colunas: list[str]
    # os 6 últimos meses de vencimento, o mais velho em cima
    linhas: list[LinhaSafra]
    media: MediaSafra
    vazio: str
    vazio_dica: str | None = None
    legenda: list[ItemLegendaStatus]
    leitura: list[Trecho]


class MediaSerie(ModeloCamel):
    valor: Numero
    # "Média"
    nome: str
    # "5,9%"
    rotulo: str
    # "Média de 12 meses"
    nome_dica: str | None = None


class MarcoSerie(ModeloCamel):
    i: int
    rotulo: str
    embaixo: bool | None = None


class SerieMensal(ModeloCamel):
    """Série mês a mês em linha: os meses fechados e, por último, o mês corrente."""

    rotulos: list[str]
    # título da dica de cada ponto ("out-26 · até 12/10")
    titulos: list[str] | None = None
    valores: list[Numero]
    unidade: Unidade
    casas: int | None = None
    nome: str
    media: MediaSerie | None = None
    marcos: list[MarcoSerie] | None = None
    # a escala não desce abaixo disto (0 nos percentuais)
    piso: Numero | None = None


class LegendaMensal(ModeloCamel):
    # "Fim do mês", "Mês fechado"
    fechado: str
    # "Outubro, até 12/10"
    atual: str
    media: str | None = None


class CartaoRpInad12(CartaoPadraoBase):
    tipo: Literal["rp-inad12"]
    serie: SerieMensal
    legenda: LegendaMensal
    leitura: list[Trecho]


# ---------- Idade dos vencidos mês a mês ----------


class SerieIdade(ModeloCamel):
    id: str
    nome: str
    tom: TomVencido
    # em reais, um por mês
    valores: list[Numero]
    # % do vencido do mês, um por mês
    participacoes: list[Numero]


class CartaoRpIdade(CartaoPadraoBase):
    tipo: Literal["rp-idade"]
    rotulos: list[str]
    # de baixo (1 a 30 dias) para cima (mais de 90)
    series: list[SerieIdade]
    # o total vencido de cada mês
    totais: list[Numero]
    rotulo_total: str
    leitura: list[Trecho]


# ---------- Ciclo de caixa ----------


class EtapaCiclo(ModeloCamel):
    tom: Literal["transito", "estoque", "recebimento", "pagamento", "preso"]
    # em dias, já somados
    de: Numero
    ate: Numero
    # "Estoque 20 d"; quando não cabe, `curto` ("20 d")
    rotulo: str
    curto: str


class LinhaCiclo(ModeloCamel):
    rotulo: str
    etapas: list[EtapaCiclo]


class HojeCiclo(ModeloCamel):
    titulo: str
    # "trânsito + estoque + receber − pagar"
    apoio: str
    linhas: list[LinhaCiclo]
    leitura: list[Trecho]


class MensalCiclo(ModeloCamel):
    titulo: str
    apoio: str
    serie: SerieMensal
    leitura: list[Trecho]


class CartaoRpCiclo(CartaoPadraoBase):
    tipo: Literal["rp-ciclo"]
    legenda: LegendaMensal
    hoje: HojeCiclo
    mensal: MensalCiclo


# ---------- Módulo Distribuidora ----------


class CartaoRpModulo(ModeloCamel):
    """Separador do módulo Distribuidora (sem título de cartão): os cartões depois dele só
    vêm para quem tem o módulo."""

    tipo: Literal["rp-modulo"]
    id: str
    largura: LarguraCartao
    rotulo: str
    texto: str


class LegendaChance(ModeloCamel):
    # "Chance de receber:"
    rotulo: str
    itens: list[ItemLegendaStatus]


class LinhaCobrar(ModeloCamel):
    nome: str
    # "parou de comprar"; None sai null
    motivo: str | None
    # em reais
    vencido: Numero
    # dias de atraso
    atraso: int
    # "Alta", "Média", "Baixa", "sem histórico"
    chance: str
    # None (sai null): sem histórico, sem sinal
    chance_status: Status | None
    vendedor: str


class BotoesCobrar(ModeloCamel):
    # "Ver todos os 20"
    todos: str
    # "Ver só os maiores"
    menos: str


class CartaoRpCobrar(CartaoPadraoBase):
    tipo: Literal["rp-cobrar"]
    # linhas mostradas antes de "Ver todos"
    primeiras: int
    colunas: list[str]
    legenda: LegendaChance
    linhas: list[LinhaCobrar]
    botoes: BotoesCobrar
    leitura: list[Trecho]


class LinhaLimite(ModeloCamel):
    nome: str
    # "tem título vencido"; None sai null
    motivo: str | None
    # em reais
    limite: Numero
    aberto: Numero
    excesso: Numero


class CartaoRpLimite(CartaoPadraoBase):
    tipo: Literal["rp-limite"]
    colunas: list[str]
    # todas, do maior excesso para o menor
    linhas: list[LinhaLimite]
    # linhas mostradas antes do botão, como no "Quem cobrar hoje"; sem ele, todas
    primeiras: int | None = None
    # "Ver todos os 23" e "Ver só os maiores"; sem eles, o front escreve "Ver mais N" e
    # "Ver menos"
    botoes: BotoesCobrar | None = None
    nota: str
    leitura: list[Trecho]


# todos os cartões rp-*, numa união simples (sem Annotated): ela se achata dentro da união
# discriminada paineis.contrato.Cartao
CartaoReceberPagar = (
    CartaoRpCascata
    | CartaoRpLados
    | CartaoRpPrazos
    | CartaoRpSafra
    | CartaoRpInad12
    | CartaoRpIdade
    | CartaoRpCiclo
    | CartaoRpModulo
    | CartaoRpCobrar
    | CartaoRpLimite
)
