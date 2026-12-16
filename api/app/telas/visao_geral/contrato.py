"""Contrato da Visão geral, espelho de src/contracts/visaoGeral.ts do overnex-frontend.

O front só desenha o que vem aqui: todo número, status, ponteiro, delta e texto vem pronto.
Mudou aqui, mude lá (ou gere os tipos do front a partir do OpenAPI).
"""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import Field

from app.telas.contrato import Status
from app.telas.contrato import Valor as Numero
from app.telas.moldura import Cliente, ModeloCamel

PeriodoId = Literal["mes", "ano"]
Unidade = Literal["brl", "pct", "pp", "dias", "vezes", "qtd"]


class Valor(ModeloCamel):
    valor: Numero
    unidade: Unidade
    casas: int | None = None
    # brl compacto (padrão do front: true): R$ 6,54 mi / R$ 360 mil; brl cheio: R$ 2.995
    compacto: bool | None = None
    # brl compacto em milhares com casas (R$ 54,7 mil); sem ele, milhares saem inteiros
    casas_mil: int | None = None
    # sufixo, por exemplo para qtd: "clientes", "linhas"
    sufixo: str | None = None


class Trecho(ModeloCamel):
    texto: str
    destaque: bool = False


class Kpi(ModeloCamel):
    rotulo: str
    valor: Valor
    contexto: str
    status: Status | None = None


class Faixa(ModeloCamel):
    de: Numero
    ate: Numero
    status: Status


class Gauge(ModeloCamel):
    min: Numero
    max: Numero
    meta: Numero
    unidade: Unidade
    faixas: list[Faixa]


class IndicadorPeriodo(ModeloCamel):
    status: Status
    valor: Valor
    # posição no velocímetro, na escala do gauge
    ponteiro: Numero
    # delta com valor 0 aparece como "na média"; em texto, vai como veio ("na meta")
    delta: Valor | str | None
    delta_ruim: bool
    # frase completa, na caixa explicativa
    referencia: str
    # padrão M3.8: a referência curta da linha do cartão ("orçado 70,0%"); sem ela, vai a
    # `referencia`
    curto: str | None = None


class PeriodosIndicador(ModeloCamel):
    mes: IndicadorPeriodo
    ano: IndicadorPeriodo


class NomesTendencia(ModeloCamel):
    """Nomes das duas linhas do minigráfico na dica ("Vendido até o 7º dia útil", "Meta até
    a data")."""

    real: str | None = None
    referencia: str | None = None


class Tendencia(ModeloCamel):
    """Série do minigráfico de 6 meses (e do gráfico ampliado na caixa explicativa): o
    `TendenciaVgx` de src/contracts/padrao.ts, que também serve aos indicadores da Visão
    geral."""

    # um rótulo por ponto ("mai-26")
    rotulos: list[str]
    # realizado, a linha preta; o último ponto leva a cor do status
    real: list[Numero]
    # referência (meta, orçado, média), o tracejado; None num ponto parte o tracejado;
    # vazia ou ausente: sem tracejado
    referencia: list[Numero | None] | None = None
    # faixa saudável, de/até, na escala dos valores
    faixa: tuple[Numero, Numero] | None = None
    unidade: Unidade
    casas: int | None = None
    nomes: NomesTendencia | None = None
    # "colunas": os valores em R$ do Resultado, uma coluna por mês desde o zero
    estilo: Literal["linha", "colunas"] | None = None


# o nome do contrato do padrão M3.8 (src/contracts/padrao.ts)
TendenciaVgx = Tendencia


class TrechoProgresso(ModeloCamel):
    # real: azul cheio; proj: listrado azul
    estilo: Literal["real", "proj"]
    de: Numero
    ate: Numero
    rotulo: str


class MarcaProgresso(ModeloCamel):
    valor: Numero
    rotulo: str
    # traço cinza com o rótulo embaixo (sem ela, o traço da meta, laranja)
    secundaria: bool | None = None


class ProgressoVgx(ModeloCamel):
    """Barra de progresso do cartão pequeno (Meta do mês): os trechos e as marcas, do zero a
    `max`."""

    # o fim da barra (a supermeta)
    max: Numero
    # o que o leitor de tela lê no lugar da barra
    aria: str
    trechos: list[TrechoProgresso]
    marcas: list[MarcaProgresso]


class CartaoPequeno(ModeloCamel):
    """Cartão pequeno do topo e item da linha de números do padrão M3.8 (manual 5.2 e 5.3).
    Os kpis da Visão geral são isto (`KpiVg`); nos painéis, com `padrao: "vgx"` (`ItemVgx`,
    em app.telas.padrao). Tudo pronto: o front só formata e desenha."""

    rotulo: str
    # número a formatar pela unidade, ou texto pronto
    valor: Valor | str
    # a referência em cinza, depois do desvio ("meta R$ 6,90 mi", "orçado 34,1%")
    curto: str | None = None
    # desvio com a seta ("−5%", "na meta"); a seta sai do sinal da frente (− é U+2212)
    delta: Valor | str | None = None
    # true: o desvio em vermelho; false: em azul (qualquer que seja o status)
    delta_ruim: bool | None = None
    # sem status, o cartão é neutro: sem sinal, sem filete, último ponto preto
    status: Status | None = None
    # texto da caixa explicativa (clicar no cartão)
    explicacao: str | None = None
    # "Como o status é dado:", na caixa
    regra: str | None = None
    tendencia: Tendencia | None = None
    # no lugar do minigráfico, a barra de progresso (Meta do mês)
    progresso: ProgressoVgx | None = None
    # tela do link "Ver painel →" na caixa
    tela_destino: str | None = None
    # "cadastro": o valor veio de cadastro manual (etiqueta ao lado do rótulo)
    origem: Literal["dw", "cadastro"] | None = None


class KpiVg(CartaoPequeno):
    """Kpi da seção da Visão geral no padrão M3.8. `contexto` é o campo do contrato antigo:
    sem `curto`, o front o mostra no lugar dele."""

    contexto: str | None = None


class Indicador(ModeloCamel):
    id: str
    nome: str
    tela_destino: str | None = None
    origem: Literal["dw", "cadastro"]
    gauge: Gauge
    periodos: PeriodosIndicador
    tendencia: Tendencia
    # padrão M3.8: texto da caixa explicativa (clicar no cartão) e "Como o status é dado:"
    explicacao: str | None = None
    regra: str | None = None


class ItemCarteira(ModeloCamel):
    rotulo: str
    valor: Valor
    percentual: Numero
    status: Status
    # a faixa fica só na barra, com o rótulo dentro, sem quadro embaixo (o a vencer)
    so_na_barra: bool | None = None


class SerieInadimplencia(ModeloCamel):
    rotulos: list[str]
    valores: list[Numero]
    media: Numero


class CartaoInadimplencia(ModeloCamel):
    tipo: Literal["inadimplencia"]
    # cabeçalho opcional (os outros cartões sempre têm); sem explicação, sem o botão "i"
    titulo: str | None = None
    subtitulo: str | None = None
    explicacao: str | None = None
    # padrão M3.8: o "i" ao lado do título e a tela do link "Ver painel →" na caixa do título
    explicacao_simples: str | None = None
    tela_destino: str | None = None
    status: Status
    percentual: Valor
    texto: list[Trecho]
    nota: str
    carteira: list[ItemCarteira]
    serie: SerieInadimplencia


class ValorRotulado(ModeloCamel):
    """Valor com o rótulo ao lado dele no gráfico ("lançado", "média paga R$ 6,31 mi")."""

    valor: Valor
    rotulo: str


class ModoProximosDias(ModeloCamel):
    """Um modo do seletor do cartão ("Só o lançado", "Com a projeção")."""

    id: str
    rotulo: str
    # true: completa o a pagar com o que falta lançar
    com_falta: bool
    # true: completa o a receber com as vendas novas
    com_novas: bool | None = None
    status: Status | None


class LegendaProximosDias(ModeloCamel):
    saldo: str | None
    receber: str
    novas: str | None = None
    pagar: str
    falta: str


class MinimoCaixa(ModeloCamel):
    """Caixa mínimo da empresa: a linha tracejada ("caixa mínimo R$ 500 mil")."""

    valor: Numero
    rotulo: str


class FimJanela(ModeloCamel):
    valor: Valor
    status: Status | None
    # embaixo do valor: "entra mais do que sai"
    texto: str


class JanelaProximosDias(ModeloCamel):
    titulo: str
    # "até 19/10"
    ate: str
    receber: Valor
    pagar: Valor
    # o que falta lançar para chegar à média paga, proporcional aos dias
    falta: Valor
    # vendas novas para chegar à média recebida, proporcional aos dias
    novas: Valor | None = None
    # onde o caixa termina em cada modo, pelo id do modo
    fim: dict[str, FimJanela]


class CartaoProximosDias(ModeloCamel):
    """Próximos 7, 15 e 30 dias: saldo de hoje (quando houver), mais o que vence a receber,
    menos o que vence a pagar."""

    tipo: Literal["proximos-dias"]
    titulo: str
    subtitulo: str
    explicacao: str | None = None
    # padrão M3.8: o "i" ao lado do título e a tela do link "Ver painel →" na caixa do título
    explicacao_simples: str | None = None
    tela_destino: str | None = None
    nota: str
    # o primeiro é o padrão
    modos: list[ModoProximosDias]
    legenda: LegendaProximosDias
    saldo: Valor | None
    minimo: MinimoCaixa | None
    janelas: list[JanelaProximosDias]


class CaixaProximosDias(ModeloCamel):
    """Caixa nos próximos dias em cascata (padrão M3.8, manual 11): a mesma na Visão geral
    (`vgx-janelas`) e em Receber e pagar (`rp-cascata`). Saldo de hoje → + a receber → (+
    vendas novas) → − a pagar → (− contas a lançar) → caixa no fim; uma janela e um modo por
    vez, com o fim de cada janela em cada modo pronto. Espelho de `CaixaProximosDias` em
    src/contracts/padrao.ts; os cartões acrescentam `tipo` (e `largura`)."""

    id: str
    titulo: str
    # vão na caixa explicativa (clicar no título)
    subtitulo: str | None = None
    explicacao: str | None = None
    # o "i" ao lado do título
    explicacao_simples: str | None = None
    nota: str | None = None
    # conta na faixa da seção; o sinal do canto é o do fim da janela escolhida
    status: Status | None = None
    regra: str | None = None
    tela_destino: str | None = None
    # o primeiro é o padrão
    modos: list[ModoProximosDias]
    legenda: LegendaProximosDias
    saldo: Valor | None
    minimo: MinimoCaixa | None
    janelas: list[JanelaProximosDias]
    # índice da janela que abre primeiro; sem ele, a última
    janela_padrao: int | None = None


class PagoNoMes(ModeloCamel):
    rotulo: str
    valor: Valor


class ProximosLancado(ModeloCamel):
    rotulo: str
    lancado: ValorRotulado
    falta: ValorRotulado


class GrupoPagar(ModeloCamel):
    """Um grupo de pagamento: o que foi pago por mês e o que está lançado para os próximos
    dias."""

    nome: str
    # None: grupo sem farol (capex oscila muito para tratar o que falta como falta)
    status: Status | None
    percentual: Valor
    # ao lado do percentual: "lançado; falta R$ 1,04 mi"
    texto: str
    pagos: list[PagoNoMes]
    media: ValorRotulado
    proximos: ProximosLancado
    # embaixo do gráfico do grupo
    nota: str | None


class CartaoPagarLancado(ModeloCamel):
    """O que já está lançado a pagar nos próximos dias, contra o que a empresa pagou por mês,
    por grupo."""

    tipo: Literal["pagar-lancado"]
    titulo: str
    subtitulo: str
    explicacao: str | None = None
    # padrão M3.8: o "i" ao lado do título e a tela do link "Ver painel →" na caixa do título
    explicacao_simples: str | None = None
    tela_destino: str | None = None
    status: Status
    percentual: Valor
    # o texto ao lado do número grande
    texto: str
    # embaixo do texto: quanto falta e em quais grupos
    nota: str
    # acima dos grupos ("Por grupo de pagamento")
    rotulo_grupos: str
    grupos: list[GrupoPagar]


class ReguaCobertura(ModeloCamel):
    """Um quadrado por dia: os cobertos preenchidos e, até a referência, contornados."""

    total: int
    cobertos: int
    referencia: int
    rotulo_cobertos: str
    rotulo_referencia: str
    # datas nas pontas ("12/10", "11/11")
    inicio: str
    fim: str


class MediaRotulada(ModeloCamel):
    valor: Numero
    rotulo: str


class SerieCobertura(ModeloCamel):
    titulo: str
    # o último é o de hoje
    rotulos: list[str]
    valores: list[Numero]
    media: MediaRotulada


class CartaoCobertura(ModeloCamel):
    """Quantos dias o saldo de hoje paga, se nada entrar: a régua de dias e os últimos
    meses."""

    tipo: Literal["cobertura"]
    titulo: str
    subtitulo: str
    explicacao: str | None = None
    # padrão M3.8: o "i" ao lado do título e a tela do link "Ver painel →" na caixa do título
    explicacao_simples: str | None = None
    tela_destino: str | None = None
    status: Status
    dias: Valor
    texto: list[Trecho]
    nota: str
    regua: ReguaCobertura
    serie: SerieCobertura


# ---------- cartões de seção do padrão M3.8 (vgx-*), espelho de src/contracts/visaoGeralNovo.ts


class CartaoVgxJanelas(CaixaProximosDias):
    """Caixa nos próximos dias em cascata (Financeiro; substitui `proximos-dias`)."""

    tipo: Literal["vgx-janelas"]


class DiaAcumulado(ModeloCamel):
    # eixo ("01")
    rotulo: str
    # título da dica ("01/10")
    data: str
    # false: dia sem venda (fim de semana, feriado), a faixa cinza
    util: bool


class LegendaAcumulado(ModeloCamel):
    realizado: str
    meta: str
    previsto: str
    necessario: str
    # o nome no fim da linha no celular ("Proj."); folga: na dica do dia sem venda
    previsto_curto: str | None = None
    folga: str | None = None


class RotulosAcumulado(ModeloCamel):
    hoje: str
    previsto: str
    meta: str


class AcumuladoAndamento(ModeloCamel):
    titulo: str
    unidade: Unidade
    explicacao: str
    explicacao_simples: str | None = None
    # um por dia corrido do mês
    dias: list[DiaAcumulado]
    # índice de hoje em `dias`
    hoje: int
    # acumulado vendido até hoje; depois, None
    realizado: list[Numero | None]
    meta: list[Numero]
    # de hoje em diante (antes, None)
    previsto: list[Numero | None]
    necessario: list[Numero | None]
    legenda: LegendaAcumulado
    rotulos: RotulosAcumulado


class NumeroDetalhe(ModeloCamel):
    rotulo: str
    # texto pronto
    valor: str
    status: Status | None = None


class ItensDetalhe(ModeloCamel):
    colunas: list[str]
    linhas: list[list[str]]


class DetalheDia(ModeloCamel):
    """O dia aberto ao clicar na barra: os números e os produtos que mais venderam."""

    titulo: str
    texto: str
    numeros: list[NumeroDetalhe]
    itens: ItensDetalhe


class DiaPorDia(ModeloCamel):
    rotulo: str
    data: str
    # meta do dia (nos dias que faltam, a meta original)
    meta: Numero
    # vendido no dia; nos dias que faltam, a nova meta do dia
    valor: Numero
    # saudavel: bateu a meta do dia; atencao: abaixo; None (sai null) nos dias que faltam
    status: Status | None
    futuro: bool | None = None
    # nos dias que faltam: a nova meta subiu (listrado vermelho) ou não baixou (cinza)
    subiu: bool | None = None
    detalhe: DetalheDia | None = None


class LegendaPorDia(ModeloCamel):
    realizado: str
    meta: str
    necessario: str
    saudavel: str | None = None
    atencao: str | None = None


class RotulosPorDia(ModeloCamel):
    # "Nova meta: R$ 337 mil por dia, em média"
    necessario: str
    # quando o longo não cabe
    curto: str


class PorDiaAndamento(ModeloCamel):
    titulo: str
    unidade: Unidade
    explicacao: str
    explicacao_simples: str | None = None
    # os dias úteis do mês
    dias: list[DiaPorDia]
    legenda: LegendaPorDia
    rotulos: RotulosPorDia
    subiu: bool


class LegendaMensalAndamento(ModeloCamel):
    realizado: str
    meta: str
    projecao: str
    projecao_curto: str | None = None


class MensalAndamento(ModeloCamel):
    titulo: str
    unidade: Unidade
    explicacao: str
    explicacao_simples: str | None = None
    rotulos: list[str]
    # o mês corrente vem None: a projeção dele é `projecao`
    real: list[Numero | None]
    meta: list[Numero]
    projecao: Numero
    rotulo_projecao: str
    rotulo_meta: str
    legenda: LegendaMensalAndamento


class CartaoVgxAndamento(ModeloCamel):
    """Andamento das vendas do mês (Vendas; substitui os velocímetros): o acumulado, o dia a
    dia e os 13 meses."""

    tipo: Literal["vgx-andamento"]
    id: str
    tela_destino: str | None = None
    status: Status | None = None
    acumulado: AcumuladoAndamento
    por_dia: PorDiaAndamento
    mensal: MensalAndamento


class LegendaRealIdeal(ModeloCamel):
    saudavel: str | None = None
    atencao: str | None = None
    critico: str | None = None
    ideal: str


class LinhaRealIdeal(ModeloCamel):
    nome: str
    real: Numero
    ideal: Numero
    status: Status
    # "+68%", "−14%"
    desvio: str
    # "acima", "abaixo"
    desvio_texto: str


class BlocoRealIdeal(ModeloCamel):
    tipo: Literal["real-ideal"]
    titulo: str
    explicacao: str
    explicacao_simples: str | None = None
    unidade: Unidade
    rotulo_ideal: str
    legenda: LegendaRealIdeal
    linhas: list[LinhaRealIdeal]


class ParteSaude(ModeloCamel):
    nome: str
    valor: Numero
    # inteiro, já arredondado
    percentual: Numero
    # "R$ 2,22 mi"
    texto: str


class LinhaSaude(ModeloCamel):
    rotulo: str
    unidade: Unidade
    total_texto: str
    # na ordem da barra
    partes: list[ParteSaude]


class BlocoSaude(ModeloCamel):
    tipo: Literal["saude"]
    titulo: str
    explicacao: str
    explicacao_simples: str | None = None
    linhas: list[LinhaSaude]


class LegendaComprasMes(ModeloCamel):
    comprado: str
    acima: str
    orcado: str
    projecao: str


class BlocoComprasMes(ModeloCamel):
    tipo: Literal["compras-mes"]
    titulo: str
    explicacao: str
    explicacao_simples: str | None = None
    rotulos: list[str]
    real: list[Numero]
    orcado: list[Numero]
    # o mês (ou a projeção dele, no corrente) passou do orçado
    acima: list[bool]
    parcial: bool
    rotulo_parcial: str
    projetado: Numero | None
    rotulo_projecao: str
    legenda: LegendaComprasMes


class LinhaSugestaoVgx(ModeloCamel):
    produto: str
    motivo: str
    status: Status
    dias: Numero
    # "zerado", "3 dias"
    rotulo_dias: str
    quantidade: str
    valor: str
    # o mínimo do produto em dias (o traço da linha); sem ele, o `dias_minimo` do bloco
    dias_minimo: Numero | None = None


class ResumoSugestaoVgx(ModeloCamel):
    numero: str
    texto: str
    detalhe: str | None = None
    status: Status


class BlocoSugestao(ModeloCamel):
    tipo: Literal["sugestao"]
    titulo: str
    explicacao: str
    explicacao_simples: str | None = None
    colunas: list[str]
    linhas: list[LinhaSugestaoVgx]
    dias_ideal: Numero
    dias_minimo: Numero | None
    resumo: list[ResumoSugestaoVgx]
    rotulo_link: str | None = None


BlocoPar = Annotated[
    BlocoRealIdeal | BlocoSaude | BlocoComprasMes | BlocoSugestao,
    Field(discriminator="tipo"),
]


class CartaoVgxPar(ModeloCamel):
    """Dois blocos lado a lado (Estoque e Compras do módulo Distribuidora)."""

    tipo: Literal["vgx-par"]
    id: str
    titulo: str
    tela_destino: str | None = None
    status: Status | None = None
    # "minmax(0, 5fr) minmax(0, 7fr)"; sem ela, duas colunas iguais
    proporcao: str | None = None
    blocos: list[BlocoPar]


CartaoSecao = Annotated[
    CartaoInadimplencia
    | CartaoProximosDias
    | CartaoPagarLancado
    | CartaoCobertura
    # padrão M3.8
    | CartaoVgxJanelas
    | CartaoVgxAndamento
    | CartaoVgxPar,
    Field(discriminator="tipo"),
]


class OpcaoSeletor(ModeloCamel):
    id: str
    rotulo: str


class SeletorSecao(ModeloCamel):
    """Escolha que fica salva para o cliente e muda o que a seção mostra (na Custos: quantas
    linhas de custo viram velocímetro). Trocar grava em PUT
    /api/telas/visao-geral/preferencias/{id}."""

    id: str
    rotulo: str
    opcoes: list[OpcaoSeletor]
    valor: str
    nota: str


class Secao(ModeloCamel):
    id: str
    titulo: str
    modulo: str | None
    resumo: str
    # padrão M3.8: KpiVg; o Kpi antigo (com `contexto`) vale enquanto a seção não migra
    kpis: Sequence[KpiVg | Kpi]
    seletor: SeletorSecao | None = None
    cartoes: list[CartaoSecao]
    indicadores: list[Indicador]
    # seção de um módulo de setor (Compras, Estoque, Logística, quando existirem): só vem se
    # alguma unidade pedida é do setor; com unidades de outros setores também pedidas, o
    # texto "Conta só a Distribuidora" (setores.rotulo_escopo_secao). Ausente nas outras
    escopo: str | None = None
    # padrão M3.8: como os indicadores aparecem (cartões, linha de números na Vendas,
    # cartões com o acelerador na Custos)
    estilo_indicadores: Literal["cartoes", "linha", "acelerador"] | None = None
    # o nome da referência no acelerador ("orçado")
    rotulo_meta: str | None = None
    # altura do minigráfico dos cartões (Custos: 76); grafico_alto: 92 px (Resultado)
    altura_grafico: int | None = None
    grafico_alto: bool | None = None
    # cartões por linha na grade dos indicadores
    colunas: int | None = None
    # só os N primeiros indicadores; o resto abre no botão rotulo_mais (fecha no rotulo_menos)
    mostrar_primeiros: int | None = None
    rotulo_mais: str | None = None
    rotulo_menos: str | None = None


class Periodo(ModeloCamel):
    id: PeriodoId
    rotulo: str


class VisaoGeralPayload(ModeloCamel):
    tela: Literal["visao-geral"]
    versao_contrato: Literal["1.0"]
    cliente: Cliente
    # data dos dados (data_snapshot da última carga 'ok'); None se nunca houve carga
    dados_ate: date | None
    # quando essa carga terminou, com fuso
    atualizado_em: datetime | None
    # uma fonte que a tela lê ficou para trás de `dadosAte`, como nos painéis por cartões
    # (PainelPayload.aviso_dados); sem atraso, fora do JSON
    aviso_dados: str | None = None
    # a chave de cada velocímetro ("Mês", "Acumulado"); o primeiro é o padrão
    periodos: list[Periodo]
    # a nota no topo da tela, sobre como os cartões comparam
    nota: str | None = None
    secoes: list[Secao]
