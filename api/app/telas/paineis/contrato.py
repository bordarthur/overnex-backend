"""Contrato dos painéis por cartões (Vendas, Equipe comercial, Clientes e pedidos,
Carteira de clientes, Resultado, Receber e pagar, Fluxo de caixa, Pessoas, Estoque, Compras,
Compra × preço e Logística), espelho de src/contracts/painel.ts do overnex-frontend.

Como na Visão geral, o front só desenha: todo número, status, texto, rótulo, média,
projeção e diferença vem pronto. Mudou aqui, mude lá (ou gere os tipos do front a partir
do OpenAPI).

Opcional do TypeScript (`campo?:`) é campo com padrão aqui: com
`response_model_exclude_defaults`, sai do JSON quando não tem valor. Booleano que o front
recebe também como `false` (ex.: `diferencaRuim`) tem padrão None, para o `false` sair.
"""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from app.telas.contrato import Status
from app.telas.contrato import Valor as Numero
from app.telas.moldura import Cliente, ModeloCamel
from app.telas.padrao import ItemVgx
from app.telas.paineis.contrato_clientes import CartaoClientes
from app.telas.paineis.contrato_receber_pagar import CartaoReceberPagar
from app.telas.paineis.contrato_vendas import CartaoVendas
from app.telas.visao_geral.contrato import Kpi, Trecho, Unidade, Valor

TelaPainel = Literal[
    "vendas",
    "equipe-comercial",
    "clientes",
    "carteira",
    "resultado",
    "receber-pagar",
    "fluxo-caixa",
    "pessoas",
    "estoque",
    "compras",
    "compra-preco",
    "logistica",
]

# número a formatar pela unidade, ou texto já pronto ("2 de 6")
Exibicao = Valor | str


class ItemValor(ModeloCamel):
    rotulo: str
    valor: Exibicao
    contexto: str | None = None
    status: Status | None = None
    # "+2,1%" em vez de "2,1%"
    com_sinal: bool = False
    # valores lado a lado ("R$ 1,21 mi · R$ 20 mil"), cada um inteiro; quando vem, o front
    # mostra estes no lugar de `valor` (por enquanto só nas estatísticas do andamento do mês)
    partes: list[Exibicao] | None = None


# destaque ou apoio do topo: o formato antigo ou o cartão pequeno do padrão M3.8
ItemTopo = ItemValor | ItemVgx


class OpcaoFiltro(ModeloCamel):
    id: str
    rotulo: str
    # só no seletor com busca (Compra × preço): seções em pílulas, itens em lista
    grupo: Literal["secao", "item"] | None = None
    # ao lado do rótulo, menor ("Bovinos", a seção do item)
    sub: str | None = None
    # o item está entre os que fazem 80% da receita (a chave "só os 80%" do seletor)
    curva_a: bool | None = None


class CurvaASeletor(ModeloCamel):
    # "Só os itens que fazem 80% da receita"
    rotulo: str
    # quantos itens têm `curvaA` e quantos são
    itens: int
    total: int


class Seletor(ModeloCamel):
    """O filtro vira um chip que abre uma caixa com busca (muitas opções)."""

    curva_a: CurvaASeletor | None = None


class FiltroPainel(ModeloCamel):
    """Filtro próprio da tela; o valor escolhido vem na consulta: ?{id}={opcao.id}."""

    id: str
    rotulo: str
    opcoes: list[OpcaoFiltro]
    # id da opção padrão ("todos"); com ela, o parâmetro não vem
    padrao: str
    # id do cartão que mostra este filtro como chave no cabeçalho (a projeção, no saldo
    # projetado); sem ele, o filtro fica na barra. Mais de um filtro pode morar no mesmo
    # cartão (as chaves ficam lado a lado, na ordem)
    cartao: str | None = None
    # com `cartao`: a chave vira um seletor com busca (a seção ou o item, no Compra × preço)
    seletor: Seletor | None = None


class Aviso(ModeloCamel):
    tom: Literal["info", "atencao"]
    texto: list[Trecho]


# ---------- gráficos ----------


class Escala(ModeloCamel):
    unidade: Unidade
    casas: int | None = None
    # reais em milhares com casas, na dica (R$ 54,7 mil)
    casas_mil: int | None = None
    # depois do número: "t", "clientes"
    sufixo: str | None = None


EstiloBarra = Literal[
    "saudavel",
    "atencao",
    "critico",
    "serie",
    "serie-media",
    "serie-clara",
    "fantasma",
    "projecao",
    # cores de série do mockup, fora de status (financiamentos, admissões, desligamentos)
    "serie-azul",
    "serie-laranja",
]


class Barra(ModeloCamel):
    nome: str
    valor: Numero
    estilo: EstiloBarra


class GrupoBarras(ModeloCamel):
    rotulo: str
    # título da dica; sem ele, o rótulo
    titulo: str | None = None
    barras: list[Barra]


class ReferenciaBarras(ModeloCamel):
    nome: str
    valor: Numero
    # media: cinza tracejada; minimo: laranja (o necessário)
    estilo: Literal["media", "minimo"]


class GraficoBarras(Escala):
    tipo: Literal["barras"]
    grupos: list[GrupoBarras]
    referencias: list[ReferenciaBarras] | None = None
    # valor escrito em cima de cada barra
    rotulos_nas_barras: bool = False


class NomesCombo(ModeloCamel):
    valor: str
    referencia: str | None = None
    linha: str | None = None


class PontoCombo(ModeloCamel):
    rotulo: str
    titulo: str | None = None
    valor: Numero
    referencia: Numero | None = None
    # atenção: o mês pior que a referência, em laranja; sem status, azul (desde 11/12/2026 a
    # API não manda crítico aqui: sem vermelho em coluna, padrão M3.8)
    status: Status | None = None
    linha: Numero | None = None
    # cor da coluna, quando a tela escolhe (11/12/2026, Compras mês a mês: azul acima da régua,
    # laranja na régua ou abaixo); vale no lugar do status, e sem ela o front segue o status
    cor: Literal["azul", "laranja"] | None = None


class GraficoCombo(Escala):
    """Barras contra uma referência (traço sobre a barra) e uma linha percentual em cima."""

    tipo: Literal["combo"]
    nomes: NomesCombo
    pontos: list[PontoCombo]
    escala_linha: Escala | None = None


# "projecao": a linha azul tracejada do que ainda vai acontecer (o saldo projetado do Fluxo de
# caixa), com o ponto marcado vazado
EstiloLinha = Literal["principal", "secundaria", "pontilhada", "projecao"]


class SerieLinha(ModeloCamel):
    nome: str
    # None: sem valor naquele ponto (vendedor que ainda não tinha entrado)
    valores: list[Numero | None]
    estilo: EstiloLinha
    area: bool = False
    # um status por ponto, na ordem de `valores` (o saldo projetado): o front pinta cada trecho
    # na cor do ponto em que ele termina. Sem ele, a cor do `estilo`
    status_pontos: list[Status | None] | None = None
    # rótulo no fim da linha
    rotulo_fim: str | None = None


class ReferenciaLinha(ModeloCamel):
    valor: Numero
    rotulo: str
    # media: cinza, rótulo à direita (padrão); minimo: laranja, rótulo à esquerda (o caixa
    # mínimo)
    estilo: Literal["media", "minimo"] | None = None


class Marcador(ModeloCamel):
    serie: int
    i: int
    rotulo: str


class GraficoLinhas(Escala):
    tipo: Literal["linhas"]
    rotulos: list[str]
    # título da dica de cada ponto; sem ele, o rótulo
    titulos: list[str] | None = None
    series: list[SerieLinha]
    # linha tracejada horizontal (a média)
    referencia: ReferenciaLinha | None = None
    marcadores: list[Marcador] | None = None
    # inclui este valor na escala (ex.: 0)
    piso: Numero | None = None


class SerieEmpilhada(ModeloCamel):
    nome: str
    valores: list[Numero]


class GraficoEmpilhado(Escala):
    """Barras empilhadas; as cores seguem a ordem das séries (até 7)."""

    tipo: Literal["empilhado"]
    # atraso: da faixa de 1 a 15 dias (mais clara) até mais de 90 (crítico)
    paleta: Literal["series", "atraso"] | None = None
    rotulos: list[str]
    series: list[SerieEmpilhada]
    # valor escrito dentro de cada parte (quando cabe)
    rotulos_nas_barras: bool = False
    # total escrito em cima de cada pilha, um por rótulo, já somado
    totais: list[Numero] | None = None


class PassoCascata(ModeloCamel):
    rotulo: str
    # início e fim da barra, já somados: o front não soma nada
    de: Numero
    ate: Numero
    valor: Numero
    # total: barra cheia; positivo ajudou; negativo atrapalhou
    estilo: Literal["total", "positivo", "negativo"]


class GraficoCascata(Escala):
    """Cascata: da receita ao lucro, do orçado ao realizado."""

    tipo: Literal["cascata"]
    passos: list[PassoCascata]
    # início da escala, para mostrar diferenças pequenas (ex.: ponte do EBITDA)
    piso: Numero | None = None


class EixoDispersao(Escala):
    rotulo: str


class Quadrante(ModeloCamel):
    posicao: Literal[
        "superior-esquerdo", "superior-direito", "inferior-esquerdo", "inferior-direito"
    ]
    rotulo: str


class PontoDispersao(ModeloCamel):
    nome: str
    x: Numero
    y: Numero
    # área da bolha proporcional a este valor
    tamanho: Numero
    status: Status | None = None
    # escreve o nome ao lado da bolha
    rotular: bool = False
    dica: list[ItemValor]


class GraficoDispersao(ModeloCamel):
    tipo: Literal["dispersao"]
    eixo_x: EixoDispersao
    eixo_y: EixoDispersao
    # linhas de corte (medianas), já calculadas
    corte_x: Numero | None = None
    corte_y: Numero | None = None
    quadrantes: list[Quadrante] | None = None
    pontos: list[PontoDispersao]


class DiaDegrau(ModeloCamel):
    rotulo: str
    # "13/10 · ter"
    titulo: str
    util: bool
    # rótulo aparece no eixo (e no celular, só os `eixo_curto`)
    eixo: bool = False
    eixo_curto: bool = False


class SerieDegrau(ModeloCamel):
    nome: str
    estilo: Literal["realizado", "projecao", "meta", "supermeta"]
    valores: list[Numero | None]
    rotulo_fim: str | None = None
    rotulo_fim_curto: str | None = None


class Hoje(ModeloCamel):
    indice: int
    rotulo: str


class Falta(ModeloCamel):
    de: Numero
    ate: Numero


class GraficoDegraus(Escala):
    """Acumulado do mês dia a dia, em degraus: plano nos dias sem venda."""

    tipo: Literal["degraus"]
    dias: list[DiaDegrau]
    series: list[SerieDegrau]
    hoje: Hoje | None = None
    # traço vermelho no fim: da projeção até a meta
    falta: Falta | None = None


class NomesEntraSai(ModeloCamel):
    entraram: str
    sairam: str
    saldo: str


class PontoEntraSai(ModeloCamel):
    rotulo: str
    titulo: str | None = None
    entraram: Numero
    # positivo: o desenho põe para baixo
    sairam: Numero
    # entraram − saíram, pronto
    saldo: Numero


class GraficoEntraSai(Escala):
    """Quem entrou (para cima) e quem saiu (para baixo), mês a mês, com a linha do saldo
    (clientes da carteira)."""

    tipo: Literal["entra-sai"]
    nomes: NomesEntraSai
    pontos: list[PontoEntraSai]


class NomesPrecoCusto(ModeloCamel):
    preco: str
    custo: str
    margem: str


class ReferenciaMargem(ModeloCamel):
    valor: Numero
    # "média de 12 meses: 34,7%"
    rotulo: str


class PontoPrecoCusto(ModeloCamel):
    rotulo: str
    titulo: str | None = None
    preco: Numero
    custo: Numero
    margem: Numero
    # o mês aberto (tracejado)
    parcial: bool | None = None


class GraficoPrecoCusto(Escala):
    """Preço e custo mês a mês, com a faixa da margem embaixo, em escala própria. `variacao`:
    % acumulado desde o primeiro ponto (seção, empresa); `reais`: R$ (o item)."""

    tipo: Literal["preco-custo"]
    modo: Literal["variacao", "reais"]
    nomes: NomesPrecoCusto
    escala_margem: Escala
    referencia_margem: ReferenciaMargem | None = None
    # embaixo do último rótulo, quando ele é o mês aberto ("até 12/10")
    parcial: str | None = None
    pontos: list[PontoPrecoCusto]


class FaixaPrazo(ModeloCamel):
    id: str
    nome: str
    # a cor da faixa: as do prazo em azul (forte e claro), depois âmbar e vermelho
    estilo: Literal["saudavel", "saudavel-claro", "atencao", "critico"]


class LinhaPrazo(ModeloCamel):
    # "No prazo"
    nome: str


class PontoPrazo(ModeloCamel):
    rotulo: str
    titulo: str | None = None
    # um por faixa, em %, somando 100
    valores: list[float]
    # o % no prazo
    linha: float
    entregas: int | None = None
    # o mês aberto, claro e hachurado
    parcial: bool | None = None
    # embaixo do rótulo do mês aberto ("até 12/10")
    marca: str | None = None


class GraficoPrazo(Escala):
    """Prazo de entrega mês a mês: barras 100% empilhadas por faixa de prazo (de baixo para
    cima, na ordem de `faixas`), com a linha do "% no prazo" numa faixa própria em cima."""

    tipo: Literal["prazo"]
    faixas: list[FaixaPrazo]
    linha: LinhaPrazo
    # o nome do número de entregas, na dica ("Entregas")
    rotulo_entregas: str | None = None
    pontos: list[PontoPrazo]


Grafico = Annotated[
    GraficoPrazo
    | GraficoPrecoCusto
    | GraficoBarras
    | GraficoCombo
    | GraficoLinhas
    | GraficoEmpilhado
    | GraficoDispersao
    | GraficoDegraus
    | GraficoCascata
    | GraficoEntraSai,
    Field(discriminator="tipo"),
]

MarcaLegenda = Literal[
    "linha",
    "linha-clara",
    "pontilhada",
    "media",
    "minimo",
    "quadrado-escuro",
    # o tom da barra `serie-media`
    "quadrado-medio",
    "quadrado-claro",
    # os tons das barras `serie-azul` e `serie-laranja` (ou `atencao`)
    "quadrado-azul",
    "quadrado-laranja",
    # o farol das barras (estoque real contra ideal) e o traço do ideal
    "quadrado-saudavel",
    "quadrado-atencao",
    "quadrado-critico",
    "traco",
    # as bolhas da dispersão: sem status (grafite), atenção, crítico e saudável
    "ponto",
    "ponto-atencao",
    "ponto-critico",
    "ponto-saudavel",
    # preço (azul) e custo (laranja), cores de série; o mês aberto, tracejado
    "linha-azul",
    "linha-laranja",
    "linha-tracejada",
    # a alta do custo não repassada (laranja claro) e a margem por kg (cinza)
    "area-alta",
    "area-margem",
    # o azul claro (D+1 no prazo) e o mês parcial hachurado (o prazo de entrega)
    "quadrado-saudavel-claro",
    "hachura",
]

# tons das faixas de saúde do estoque, que também pintam a barra pequena das listas: o
# vermelho cheio e o claro (zerado e abaixo do mínimo), o azul (ideal) e o laranja e o escuro
# (excesso e parado)
EstiloFaixa = Literal["critico", "critico-claro", "saudavel", "atencao", "atencao-escura"]

# a Classe BCG de um produto (Matriz BCG e as listas do Estoque)
IdQuadranteBcg = Literal["estrela", "vaca-leiteira", "interrogacao", "abacaxi"]

# cor de um segmento da Matriz RFV, numa escala do status (a cor fica no front, pelo estilo):
# os bons em azul (do mais forte ao contorno, o dos novos), os de atenção em âmbar, o crítico
# em vermelho e os que já saíram em cinza
EstiloSegmento = Literal[
    "saudavel-forte",
    "saudavel",
    "saudavel-claro",
    "saudavel-contorno",
    "atencao-claro",
    "atencao",
    "critico",
    "neutro-claro",
    "neutro",
]


class QuadranteBcg(ModeloCamel):
    # o id é também o id da opção do filtro `classe`; a cor fica no front, pelo id
    id: IdQuadranteBcg
    rotulo: str


class BarraCelula(ModeloCamel):
    proporcao: float
    estilo: EstiloFaixa


class LinkTela(ModeloCamel):
    """Atalho para outra tela do app, pelo trecho da rota ("compras"). O front só mostra se a
    tela existe nele e está em `telas` da sessão."""

    rotulo: str
    tela: str


# ---------- cartões ----------


class ItemLegenda(ModeloCamel):
    nome: str
    marca: MarcaLegenda


class Chamada(ModeloCamel):
    status: Status
    texto: list[Trecho]


class CartaoBase(ModeloCamel):
    id: str
    # colunas da grade de 12
    largura: Literal[4, 5, 6, 7, 8, 12]
    titulo: str
    subtitulo: str | None = None
    # pílula de status ao lado do título
    status: Status | None = None
    legenda: list[ItemLegenda] | None = None
    # caixa de destaque no fim do cartão
    chamada: Chamada | None = None
    nota: str | None = None
    # o que o gráfico mostra e como ler (texto puro); com ele, o título ganha o botão "i"
    explicacao: str | None = None
    # "vgx": o cabeçalho do padrão visual M3.8 (título em Saira que abre a caixa com a
    # explicação, o "i", legenda e chaves à direita, subtítulo embaixo); sem ele, o de sempre
    cabecalho: Literal["vgx"] | None = None


class TrechoRegua(ModeloCamel):
    estilo: Literal["realizado", "projecao", "falta"]
    rotulo: str
    de: Numero
    ate: Numero
    # o número da legenda ("+R$ 4,36 mi")
    valor: Valor
    com_sinal: bool = False


class MarcaRegua(ModeloCamel):
    rotulo: str
    valor: Numero
    secundaria: bool = False


class Regua(ModeloCamel):
    trechos: list[TrechoRegua]
    marcas: list[MarcaRegua]


class VisaoAndamento(ModeloCamel):
    id: str
    rotulo: str
    grafico: GraficoDegraus


class CartaoAndamentoMes(CartaoBase):
    """Régua do mês, estatísticas e o acumulado dia a dia (uma visão por unidade)."""

    tipo: Literal["andamento-mes"]
    regua: Regua
    estatisticas: list[ItemValor]
    visoes: list[VisaoAndamento]


class Fator(ModeloCamel):
    nome: str
    operador: str | None = None
    colunas: list[ItemValor]
    causa: bool = False


class CartaoFatores(CartaoBase):
    """Decomposição de um total em fatores, com o fator que mais pesa marcado."""

    tipo: Literal["fatores"]
    total: ItemValor
    fatores: list[Fator]
    conclusao: list[Trecho] | None = None


class ItemContraMeta(ModeloCamel):
    nome: str
    # "Varejo · novo, 3º mês"
    detalhe: str | None = None
    status: Status
    atingimento: Valor
    realizado: Valor
    meta: Valor
    diferenca: Valor | None = None
    diferenca_ruim: bool | None = None
    # linhas de rodapé do item ("Vendido até hoje R$ 948 mil", "2 vendedores")
    detalhes: list[str] | None = None


class CartaoContraMeta(CartaoBase):
    """Barras contra a meta de cada item: blocos (canais) ou ranking (vendedores)."""

    tipo: Literal["contra-meta"]
    layout: Literal["blocos", "ranking"]
    rotulo_realizado: str
    rotulo_meta: str
    itens: list[ItemContraMeta]
    # mostra só os primeiros itens, na ordem da API, com o botão "Ver mais"; sem ele, todos
    limite: int | None = None


class PillComRotulo(ModeloCamel):
    status: Status
    # texto da pílula ("Alta", "Média", "Baixa")
    rotulo: str


class Celula(ModeloCamel):
    valor: Exibicao | None = None
    # segunda linha, menor
    sub: str | None = None
    com_sinal: bool = False
    # ▲ ou ▼ antes do número, pelo sinal
    seta: bool = False
    # cor do texto
    tom: Status | Literal["apagado"] | None = None
    # fundo de farol
    fundo: Status | None = None
    # pílula de status; com rótulo, o texto é o da API
    pill: Status | PillComRotulo | None = None
    negrito: bool = False
    # etiqueta pequena depois do texto ("rampa")
    etiqueta: str | None = None
    # cor da etiqueta: azul (padrão, "rampa") ou vermelha ("parou de comprar")
    tom_etiqueta: Literal["azul", "vermelho"] | None = None
    # pílula escura antes do texto (o mês, na semana a semana)
    marca: str | None = None
    # a Classe BCG do produto: a bolinha na cor do quadrante e o nome (listas do Estoque)
    quadrante: QuadranteBcg | None = None
    # barra pequena embaixo do número ("dinheiro preso"): proporção (0 a 1) contra o maior
    barra: BarraCelula | None = None
    # atalho depois do conteúdo ("Comprar →")
    link: LinkTela | None = None
    # valor cru para ordenar a coluna: número ou texto. Se alguma célula da coluna o traz, a
    # coluna ordena só por ele (a célula sem ele vai para o fim); sem ele, o front ordena pelo
    # número do `valor` ou pelo texto. Pílula sem número (farol, "Chance") só ordena com ele
    ordem: float | str | None = None
    # quadradinho antes do texto, na cor de um segmento da Matriz RFV ("Campeões")
    amostra: EstiloSegmento | None = None


class ColunaTabela(ModeloCamel):
    rotulo: str
    alinhar: Literal["esquerda", "direita", "centro"] | None = None
    ocultar_no_celular: bool = False
    # false: o cabeçalho não ordena esta coluna; sem ele, o front ordena quando as células têm
    # o que ordenar (o `ordem`, o número do `valor` ou o texto)
    ordenavel: bool | None = None


class LinhaTabela(ModeloCamel):
    # pinta o fundo da linha
    status: Status | None = None
    # traço grosso em cima (outro mês começa)
    separar: bool | None = None
    celulas: list[Celula]


class NomesCartao(ModeloCamel):
    rotulo: str


class BuscaLista(ModeloCamel):
    rotulo: str


class FiltroTabela(ModeloCamel):
    """Lista suspensa da tabela pelo texto de uma coluna: as opções são os textos diferentes
    das células dela, e o front as tira e filtra."""

    # a posição da coluna, a partir de 0
    coluna: int
    # "Vendedor"
    rotulo: str
    # a opção sem filtro ("Todos os vendedores")
    todos: str


class CartaoTabela(CartaoBase):
    tipo: Literal["tabela"]
    # calor: células coloridas e centralizadas (atingimento mês a mês); tendencia: para ler a
    # tendência, não número a número (números curtos e farol claro, sem negrito); listrada:
    # linhas alternadas em cinza (semana a semana)
    variante: Literal["padrao", "compacta", "calor", "tendencia", "listrada"] | None = None
    colunas: list[ColunaTabela]
    linhas: list[LinhaTabela]
    vazio: str | None = None
    # chave "Mostrar nomes": só para quem vê dado nominal na tela; ligada, o front pede
    # GET /api/telas/{tela}/cartoes/{id}/nomes
    nomes: NomesCartao | None = None
    # mostra só as primeiras N linhas, com "Ver todas as M" (as listas do Estoque: 10)
    limite: int | None = None
    # texto embaixo da tabela ("Mais 23 produtos abaixo do mínimo fora dos principais.")
    rodape: list[Trecho] | None = None
    # atalho no cabeçalho do cartão ("Ver sugestão de compra em Compras →")
    link: LinkTela | None = None
    # false: a tabela fica na ordem da API, sem ordenar pelo cabeçalho e sem busca (a ordem é o
    # sentido dela: as safras, os indicadores fixos, o acumulado); sem ele, ordena
    ordenar: bool | None = None
    # o texto do campo de busca ("Procurar cliente"); sem ele, a tabela com mais de 8 linhas
    # ganha a busca com o texto do front
    busca: BuscaLista | None = None
    # listas suspensas pelo texto de uma coluna
    filtros: list[FiltroTabela] | None = None


class ItemRealIdeal(ModeloCamel):
    """Uma linha do "Estoque real contra ideal": seção, família ou produto."""

    # seção: o id da opção do filtro `secao`; família e produto: livres
    id: str
    nome: str
    # "ideal de 12 dias", "4 produtos", "cobertura 2,0 dias · ideal 12"
    sub: str
    # em reais, a custo
    real: Numero
    ideal: Numero
    # embaixo do valor, só quando tudo no item é vendido a peso ("57.060 kg"); null: sem a
    # linha
    quantidade: str | None = None
    # "+R$ 117 mil · 1,7×", "−R$ 17 mil · 0,9×", "abaixo do mínimo", "zerado"
    diferenca: str
    status: Status
    # a linha "Outros produtos da seção": apagada e sem abrir
    outros: bool | None = None
    # o nível de baixo; null no produto e no "Outros"
    itens: list["ItemRealIdeal"] | None
    # o subtítulo do cartão com este item aberto
    subtitulo_aberto: str | None = None


class CartaoRealIdeal(CartaoBase):
    """Estoque real contra o ideal, com o traço do ideal e a abertura por nível."""

    tipo: Literal["real-ideal"]
    escala: Escala
    # as seções, do maior desvio para o menor
    itens: list[ItemRealIdeal]
    # o primeiro passo da trilha ("Todas as seções")
    rotulo_raiz: str
    # ids do caminho aberto de início (com o filtro Seção, a seção dele); null: fechado
    aberto: list[str] | None = None


class FaixaSaude(ModeloCamel):
    # zerado, abaixo, ideal, excesso ou parado
    id: str
    rotulo: str
    # "sem saldo", "cobertura abaixo de metade do ideal"
    sub: str
    estilo: EstiloFaixa
    # "38 produtos"
    produtos: Exibicao
    # null: "—" (o zerado não tem valor)
    valor: Valor | None


class ParteSaude(ModeloCamel):
    # id da faixa
    faixa: str
    valor: Numero


class BarraSaude(ModeloCamel):
    # "Em valor", "Em produtos"
    rotulo: str
    total: Exibicao
    # a largura de cada parte é `valor` sobre a soma das partes
    partes: list[ParteSaude]


class GrupoSaude(ModeloCamel):
    # "Falta", "No ponto", "Sobra"
    rotulo: str
    faixas: list[FaixaSaude]


class CartaoSaudeEstoque(CartaoBase):
    """Onde está cada real e cada produto: duas barras empilhadas e as faixas por grupo."""

    tipo: Literal["saude-estoque"]
    barras: list[BarraSaude]
    grupos: list[GrupoSaude]


class TabelaNomes(ModeloCamel):
    """GET /api/telas/{tela}/cartoes/{id}/nomes: o cartão com uma linha por pessoa."""

    # no lugar do subtítulo do cartão
    subtitulo: str | None = None
    colunas: list[ColunaTabela]
    linhas: list[LinhaTabela]
    vazio: str | None = None
    # como no cartão `tabela`
    busca: BuscaLista | None = None
    filtros: list[FiltroTabela] | None = None


class ItemDestaque(ModeloCamel):
    categoria: str
    titulo: str
    texto: str
    status: Status


class CartaoDestaques(CartaoBase):
    """Cartões de destaque lado a lado ("O que fazer" da Logística)."""

    tipo: Literal["destaques"]
    itens: list[ItemDestaque]


# ---------- Equipe comercial e Pessoas no padrão M3.8 (equipe.ts e pessoas.ts do front) ----------


class ItemDestaqueMes(ModeloCamel):
    """Um quadro dos "Destaques do mês": quem entrega e quem precisa de apoio."""

    # a linha de cima, pronta ("Destaque · Mais vendas", "Atenção! Precisa de apoio")
    rotulo: str
    # o nome da pessoa
    titulo: str
    texto: str
    # filete e sinal do quadro
    status: Status


class CartaoEqDestaques(ModeloCamel):
    """ "Destaques do mês" da Equipe comercial: os quadros, sem moldura de cartão em volta."""

    tipo: Literal["eq-destaques"]
    id: str
    largura: Literal[4, 5, 6, 7, 8, 12]
    # nome da região para o leitor de tela
    titulo: str
    itens: list[ItemDestaqueMes]


class GrupoColunas(ModeloCamel):
    """Um grupo de colunas da tabela de indicadores (a chave em cima da tabela)."""

    id: str
    rotulo: str
    # índices de `colunas` do cartão, na ordem em que aparecem (o vendedor entra em todos)
    colunas: list[int]


class CartaoEqIndicadores(CartaoTabela):
    """ "Indicadores por vendedor": a tabela do report com a chave de grupos de colunas (um
    grupo por vez, cada um com ordenação e busca próprias)."""

    tipo: Literal["eq-indicadores"]  # type: ignore[assignment]
    # nome da chave para o leitor de tela ("Indicadores")
    rotulo_grupos: str
    grupos: list[GrupoColunas]
    # id do grupo que abre primeiro; sem ele, o primeiro
    grupo_padrao: str | None = None


class CartaoPesMudancas(ModeloCamel):
    """ "O que mudou na equipe" do Pessoas: o título e a linha de números, sem cartão em
    volta."""

    tipo: Literal["pes-mudancas"]
    id: str
    largura: Literal[4, 5, 6, 7, 8, 12]
    titulo: str
    itens: list[ItemVgx]


class SerieComposicao(ModeloCamel):
    nome: str
    # pessoas do setor em cada mês
    valores: list[Numero]
    # participação do setor na equipe do mês, em % (53,6)
    participacoes: list[Numero]


class CartaoPesComposicao(ModeloCamel):
    """ "Colaboradores por setor": uma coluna por mês (100% da equipe do mês), dividida pelos
    setores na ordem das séries; o total em cima da coluna."""

    tipo: Literal["pes-composicao"]
    id: str
    largura: Literal[4, 5, 6, 7, 8, 12]
    titulo: str
    subtitulo: str | None = None
    # o "i" e a caixa ao clicar no título
    explicacao: str | None = None
    unidade: Unidade
    # embaixo de cada coluna ("out/25")
    rotulos: list[str]
    # título da dica e começo do texto do leitor de tela ("out/25 · 125 pessoas")
    titulos: list[str]
    # pessoas no mês
    totais: list[Numero]
    series: list[SerieComposicao]


class GraficoCartao(ModeloCamel):
    titulo: str | None = None
    nota: str | None = None
    grafico: Grafico
    # índice da paleta das séries (0 a 6, a do empilhado): cada setor na cor dele
    cor: int | None = None
    # gráfico mais alto que o padrão (o saldo projetado)
    alto: bool | None = None


class QuadroCartao(ModeloCamel):
    """Quadro embaixo dos gráficos ("Próximos 30 dias: 58% da média paga"); sem status,
    cinza."""

    rotulo: str
    titulo: str
    texto: str
    status: Status | None = None


class VisaoGraficos(ModeloCamel):
    id: str
    rotulo: str
    graficos: list[GraficoCartao]
    # embaixo dos gráficos
    nota: list[Trecho] | None = None


class PaletaGrafico(ModeloCamel):
    """Uma opção de cores do gráfico: "azul-laranja" (no orçamento em azul, pior em laranja;
    o padrão do app) ou "cinza-vermelho" (as cores de antes; a API não manda mais desde
    11/12/2026, a pedido do usuário)."""

    id: Literal["azul-laranja", "cinza-vermelho"]
    rotulo: str


class CartaoGraficos(CartaoBase):
    """Um ou mais gráficos lado a lado. Com `visoes`, o cartão ganha uma chave (Todos,
    Logística...) e desenha só os gráficos da visão escolhida; aí `graficos` vem vazio."""

    tipo: Literal["graficos"]
    # gráficos por linha quando há mais de um (padrão do front: 2)
    colunas: Literal[2, 3] | None = None
    graficos: list[GraficoCartao]
    # nome da chave, para leitor de tela ("Setor")
    rotulo_visoes: str | None = None
    # a primeira é a padrão
    visoes: list[VisaoGraficos] | None = None
    # quadros lado a lado embaixo dos gráficos
    quadros: list[QuadroCartao] | None = None
    # texto com destaques no fim do cartão, antes da nota
    rodape: list[Trecho] | None = None
    # chave de cores do gráfico (o mês a mês do Resultado); a primeira é a padrão. Só muda o
    # desenho: a escolha não vai para a API
    paletas: list[PaletaGrafico] | None = None
    # nome da chave de cores para o leitor de tela ("Cores do gráfico mensal")
    rotulo_paletas: str | None = None


class LinhaFaixa(ModeloCamel):
    rotulo: str
    valores: tuple[Numero, Numero]


class CartaoFaixas(CartaoBase):
    """Pares de barras por faixa (participação nos atendimentos e na receita)."""

    tipo: Literal["faixas"]
    # as duas séries, na ordem das barras
    series: tuple[str, str]
    linhas: list[LinhaFaixa]
    escala: Escala
    # mostra só os primeiros itens, na ordem da API, com o botão "Ver mais"; sem ele, todos
    limite: int | None = None


class CelulaMatriz(ModeloCamel):
    valor: Numero
    # pinta a célula; sem ele, cinza na intensidade do valor
    status: Status | None = None


class CartaoMatriz(CartaoBase):
    """Matriz de contagens (curva de receita × curva de margem)."""

    tipo: Literal["matriz"]
    linhas: list[str]
    colunas: list[str]
    valores: list[list[CelulaMatriz]]


class TendenciaLista(ModeloCamel):
    realizado: list[Numero]
    comparacao: list[Numero]


class TendenciaDre(TendenciaLista):
    """Últimos 6 meses. brl: em reais; pct: em % da receita bruta, na base da coluna
    "% receita bruta" da linha. Sem unidade, o front desenha só a faísca."""

    unidade: Literal["brl", "pct"] | None = None


class LinhaDre(ModeloCamel):
    id: str
    # código da conta no plano ("100.01"); subtotais não têm
    codigo: str | None = None
    nome: str
    # 0 = subtotal (Receita líquida, Lucro bruto…); 1 a 3 = níveis do plano de contas
    nivel: Literal[0, 1, 2, 3]
    # id da linha de cima na árvore
    pai: str | None = None
    # a última linha (Lucro líquido final), em destaque
    final: bool = False
    realizado: Numero
    # CMV: sobre a receita bruta menos as devoluções
    percentual_receita_bruta: Numero
    comparacao: Numero
    diferenca: Numero
    diferenca_percentual: Numero | None
    # cor do texto da diferença (melhor ou pior que a comparação)
    tom_diferenca: Status | None = None
    # |diferença %| ≥ 3: fundo de farol na diferença
    destacar_diferenca: bool = False
    status: Status
    # esta linha ou alguma abaixo dela fora de "saudavel" (o que fica com "Só desvios")
    com_desvio: bool
    tendencia: TendenciaDre


class CartaoDre(CartaoBase):
    """DRE em árvore: abre por nível, filtra os desvios e mostra a tendência de cada conta."""

    tipo: Literal["dre"]
    # cabeçalho da primeira coluna ("Conta (R$ mil)") e da comparação ("Orçado", "Agosto")
    rotulo_conta: str
    rotulo_comparacao: str
    escala: Escala
    nivel_inicial: Literal[1, 2, 3]
    # níveis que a chave oferece
    niveis: list[Literal[1, 2, 3]]
    # na ordem de exibição, com os subtotais
    linhas: list[LinhaDre]
    rodape: list[str] | None = None


class ColunaArvore(ModeloCamel):
    # "abr-26"
    rotulo: str
    # "Abril de 2026"
    titulo: str | None = None
    # a coluna do período inteiro (acumulado), separada dos meses
    total: bool = False


class LinhaArvoreMensal(ModeloCamel):
    id: str
    nome: str
    # 0 = subtotal (Saldo inicial, geração de cada seção, Saldo final); 1 a 4 = níveis da
    # árvore (no fluxo de caixa: 1 = Entradas e Saídas da seção; 2 a 4 = níveis do plano)
    nivel: Literal[0, 1, 2, 3, 4]
    # id da linha de cima na árvore
    pai: str | None = None
    # a última linha (Saldo final), em destaque escuro
    final: bool = False
    # um por coluna, na ordem de `colunas`; None: mês sem movimento (célula vazia)
    valores: list[Numero | None]
    # fundo de farol de cada célula, na ordem de `colunas`
    fundos: list[Status | None] | None = None


class CartaoArvoreMensal(CartaoBase):
    """Árvore de contas com uma coluna por mês (fluxo de caixa realizado): abre por nível."""

    tipo: Literal["arvore-mensal"]
    # cabeçalho da primeira coluna ("Conta (R$)")
    rotulo_conta: str
    colunas: list[ColunaArvore]
    escala: Escala
    nivel_inicial: Literal[1, 2, 3, 4]
    # níveis que a chave oferece
    niveis: list[Literal[1, 2, 3, 4]]
    # na ordem de exibição, com os subtotais
    linhas: list[LinhaArvoreMensal]
    rodape: list[str] | None = None


class ParteBarra(ModeloCamel):
    rotulo: str
    # proporções da barra somam 1
    proporcao: Numero
    estilo: Literal["serie-clara", "saudavel", "atencao", "critico"]
    # o texto pronto da dica ao passar o mouse, tocar ou focar a parte ("Ponto de equilíbrio ·
    # R$ 4.720.000 · 69% da receita líquida"); sem ela, a parte não tem dica
    dica: str | None = None


class EscalaPartes(ModeloCamel):
    inicio: str
    fim: str


class CartaoBarraPartes(CartaoBase):
    """Uma barra dividida em partes (ponto de equilíbrio e folga), com a escala e um texto."""

    tipo: Literal["barra-partes"]
    partes: list[ParteBarra]
    escala: EscalaPartes
    texto: list[Trecho] | None = None


class ItemDesvio(ModeloCamel):
    nome: str
    detalhe: str | None = None
    valor: Numero


class GrupoDesvios(ModeloCamel):
    titulo: str
    status: Status
    itens: list[ItemDesvio]


class CartaoDesvios(CartaoBase):
    """Contas que mais pioram e mais melhoram o resultado contra a comparação."""

    tipo: Literal["desvios"]
    escala: Escala
    grupos: list[GrupoDesvios]


class LinhaJanela(ModeloCamel):
    rotulo: str
    valor: Valor
    tom: Status | None = None
    # cor do número fora de status: azul o que entra, vermelho o que sai
    cor: Literal["entra", "sai"] | None = None
    com_sinal: bool = False
    # total: com linha em cima; saldo: com o fundo do status da janela
    tipo: Literal["total", "saldo"] | None = None


class Janela(ModeloCamel):
    titulo: str
    status: Status | None = None
    linhas: list[LinhaJanela]


class AlertaJanelas(ModeloCamel):
    etiqueta: str
    texto: list[Trecho]
    rodape: str | None = None


class CartaoJanelas(CartaoBase):
    """Janelas de dias lado a lado (próximos 7, 15 e 30 dias), com um alerta opcional."""

    tipo: Literal["janelas"]
    janelas: list[Janela]
    alerta: AlertaJanelas | None = None


class FaixaIdade(ModeloCamel):
    rotulo: str
    valor: Valor
    # em % do total do lado
    participacao: Numero
    status: Status | None = None
    # a faixa fica só na barra, com o rótulo dentro, sem quadro embaixo (o a vencer)
    so_na_barra: bool | None = None


class ItemMaior(ModeloCamel):
    nome: str
    valor: Valor
    # em % do total do lado
    participacao: Numero
    etiqueta: str | None = None


class LadoConta(ModeloCamel):
    titulo: str
    # "em aberto: R$ 7,13 mi"
    total: str
    # etiqueta de qualidade do dado ao lado do total
    alerta: str | None = None
    kpis: list[Kpi]
    idade: list[FaixaIdade]
    # texto depois do percentual de cada faixa da idade: "da carteira", "do total"
    rotulo_participacao: str | None = None
    observacao: list[Trecho] | None = None
    maiores: list[ItemMaior]


class CartaoDoisLados(CartaoBase):
    """Os dois lados de uma visão (contas a receber × contas a pagar)."""

    tipo: Literal["dois-lados"]
    lados: list[LadoConta]


class BarraHorizontal(ModeloCamel):
    rotulo: str
    sub: str | None = None
    valor: Numero
    status: Status | None = None


class CartaoBarrasHorizontais(CartaoBase):
    """Lista de barras horizontais (a pagar por semana); a maior ocupa a largura toda."""

    tipo: Literal["barras-horizontais"]
    escala: Escala
    itens: list[BarraHorizontal]
    # mostra só os primeiros itens, na ordem da API, com o botão "Ver mais"; sem ele, todos
    limite: int | None = None


class VariacaoNumero(ModeloCamel):
    # "▲ 3% em 12 meses": a seta segue o sinal do valor; o tom diz se é bom ou ruim
    valor: Valor
    texto: str
    tom: Status


class NumeroDestaque(ModeloCamel):
    valor: Valor
    texto: list[Trecho]
    variacao: VariacaoNumero | None = None
    nota: str | None = None


class CartaoNumeroGrafico(CartaoBase):
    """Um número grande com o texto que o explica, ao lado de um gráfico (faturamento por
    colaborador)."""

    tipo: Literal["numero-grafico"]
    numero: NumeroDestaque
    grafico: Grafico


class DetalheLista(ModeloCamel):
    titulo: str
    grafico: GraficoLinhas


class ItemListaDetalhe(ModeloCamel):
    id: str
    # uma a menos que as colunas: a última é a tendência
    celulas: list[Celula]
    # realizado cheio, comparação tracejada
    tendencia: TendenciaLista
    detalhe: DetalheLista


class CartaoListaDetalhe(CartaoBase):
    """Lista em que cada linha abre o próprio gráfico ao lado (produtividade por setor). A
    primeira linha começa escolhida."""

    tipo: Literal["lista-detalhe"]
    # `ordenavel` e `ordenar` como no cartão `tabela`; a última coluna (a tendência) não ordena
    colunas: list[ColunaTabela]
    itens: list[ItemListaDetalhe]
    ordenar: bool | None = None


class TrechoCiclo(ModeloCamel):
    # texto dentro do trecho ("Estoque 15 d")
    rotulo: str
    # em dias, já calculados; a régua vai até o maior `ate`
    de: Numero
    ate: Numero
    estilo: Literal["estoque", "recebimento", "pagamento", "preso"]


class LinhaCiclo(ModeloCamel):
    rotulo: str
    trechos: list[TrechoCiclo]


class CartaoCicloCaixa(CartaoBase):
    """Ciclo de caixa em réguas de dias: compra → venda → recebe, compra → paga e o dinheiro
    preso."""

    tipo: Literal["ciclo-caixa"]
    linhas: list[LinhaCiclo]
    # frases do rodapé, lado a lado ("Eram 17 dias em março; hoje 22")
    rodape: list[list[Trecho]] | None = None
    # os prazos mês a mês, embaixo
    grafico: GraficoLinhas | None = None


class EtiquetaOrigem(ModeloCamel):
    rotulo: str
    # lancado cinza; nao-lancado e futuro (V2) em bege
    estilo: Literal["lancado", "nao-lancado", "futuro"]


class ItemOrigem(ModeloCamel):
    nome: str
    # com sinal: saída negativa
    valor: Valor
    etiqueta: EtiquetaOrigem
    # fora do saldo da visão escolhida: linha apagada e número riscado
    riscado: bool | None = None


class GrupoOrigem(ModeloCamel):
    titulo: str
    itens: list[ItemOrigem]


class ParteOrigem(ModeloCamel):
    rotulo: str
    # as proporções somam 1
    proporcao: Numero
    estilo: Literal["lancado", "nao-lancado"]
    # o texto pronto da dica ao passar o mouse ou focar a parte ("Lançado · R$ 9,33 mi · 36,1% do
    # movimento em 60 dias"); sem ela, a parte não tem dica
    dica: str | None = None


class CartaoOrigemProjecao(CartaoBase):
    """De onde vem a projeção de caixa: o lançado contra o que falta lançar, e uma linha por
    origem (títulos e cada provisão), em entradas e saídas."""

    tipo: Literal["origem-projecao"]
    barra: list[ParteOrigem]
    texto: list[Trecho] | None = None
    grupos: list[GrupoOrigem]


class TotalDestinos(ModeloCamel):
    rotulo: str
    valor: Valor


class DestinoDoCaixa(ModeloCamel):
    """Um grupo de saída do "Para onde vai o caixa": o valor, a parte do total e a dica."""

    rotulo: str
    valor: Valor
    # largura da barra: a parte do total previsto, de 0 a 1
    proporcao: Numero
    # "R$ 4.160.000 · 64% das saídas previstas"
    dica: str | None = None


class CartaoDestinos(CartaoBase):
    """Fluxo de caixa, padrão M3.8: o total previsto em cima e uma barra por grupo de saída,
    na parte do total."""

    tipo: Literal["fc-destinos"]
    # sem ele, só as barras
    total: TotalDestinos | None = None
    itens: list[DestinoDoCaixa]


class CartaoPonte(CartaoBase):
    """Fluxo de caixa, padrão M3.8: do saldo inicial ao final, um passo por linha (os passos
    da cascata, já somados). `piso`: o começo da escala (vai na `nota`); sem ele, o zero."""

    tipo: Literal["fc-ponte"]
    unidade: Unidade
    piso: Numero | None = None
    passos: list[PassoCascata]


class LinhaProvisao(ModeloCamel):
    """Um grupo das provisões pelo histórico. Valores em reais."""

    id: str
    nome: str
    # segunda linha, menor ("não recorrente: desligado")
    detalhe: str | None = None
    ligado: bool
    # média por mês no período escolhido
    media: Numero
    # lançado nos próximos 30 dias; None: nada lançado
    lancado: Numero | None
    # média − lançado, nunca abaixo de zero
    sugerida: Numero
    # o que a projeção usa nos próximos 30 dias: o valor digitado ou o sugerido
    usado: Numero
    # "personalizado por Ana em 05/11"; None (sai como null): usa o sugerido
    personalizado: str | None


class ColunasProvisoes(ModeloCamel):
    usar: str
    grupo: str
    media: str
    lancado: str
    sugerida: str
    usado: str


class CartaoProvisoes(CartaoBase):
    """Provisões pelo histórico: completa o que ainda não foi lançado com a média do
    período. Cada mudança vai por PUT e vale para o cliente."""

    tipo: Literal["provisoes"]
    periodos: list[OpcaoFiltro]
    periodo: str
    colunas: ColunasProvisoes
    grupos: list[LinhaProvisao]
    # False: só leitura
    editavel: bool


class MudancaPeriodoProvisoes(ModeloCamel):
    """Corpo de PUT /api/telas/fluxo-caixa/cartoes/provisoes/periodo."""

    periodo: str


class MudancaGrupoProvisao(ModeloCamel):
    """Corpo de PUT /api/telas/fluxo-caixa/cartoes/provisoes/grupos/{grupo}. `valor` em
    reais; None volta ao sugerido. Número conferido na rota (negativo ou não numérico →
    422 com a mensagem própria)."""

    ligado: bool
    valor: object = Field(default=None, json_schema_extra={"type": ["number", "null"]})


# ---------- Matriz BCG (Estoque; IdQuadranteBcg e QuadranteBcg ficam lá em cima) ----------


class CorteBcg(ModeloCamel):
    valor: Numero
    # "média 26.189 por mês", "média R$ 7,00"
    rotulo: str


class PontoBcg(ModeloCamel):
    """Uma bolha: uma família (desde 15/12/2026, com a regra do Power BI da PJ, a família não
    abre em produtos: `produtos`, `trilha` e `subtitulo_aberto` vêm null)."""

    id: str
    nome: str
    quadrante: IdQuadranteBcg
    # quantidade vendida por mês (12 meses ÷ 12; kg na PJ), na unidade de `eixo_x`
    x: Numero
    # margem por unidade vendida, R$ ((valor − custo) ÷ quantidade), na unidade de `eixo_y`
    y: Numero
    # faturamento de 12 meses, em reais (área da bolha)
    tamanho: Numero
    # sempre false desde o mockup M3.2.0 (os filtros tiram da matriz o que está de fora);
    # fica no contrato por compatibilidade
    apagado: bool
    # escreve o nome ao lado (os maiores do nível)
    rotular: bool
    # linhas da dica, prontas
    dica: list[ItemValor]
    # os produtos da família, para abrir com o clique; null desde 15/12/2026 (fica no
    # contrato por compatibilidade)
    produtos: list["PontoBcg"] | None
    # a trilha e o subtítulo da família aberta; null desde 15/12/2026
    trilha: str | None
    subtitulo_aberto: str | None


class CartaoBcg(CartaoBase):
    """Dispersão de bolhas, volume vendido por mês contra margem por unidade, uma por
    família, com os cortes nas médias de todas as famílias (a regra do Power BI da PJ)."""

    tipo: Literal["bcg"]
    eixo_x: EixoDispersao
    eixo_y: EixoDispersao
    corte_x: CorteBcg
    corte_y: CorteBcg
    # na ordem: Estrela, Vaca leiteira, Interrogação, Abacaxi
    quadrantes: list[QuadranteBcg]
    # as famílias vendidas em 12 meses (com a seção do filtro, as que têm produto nela,
    # somando só esses); com o filtro Classe BCG, só as famílias da classe
    pontos: list[PontoBcg]
    # "16 famílias vendidas em 12 meses"; com a classe, "4 famílias Abacaxi"
    trilha: str
    # "Todas as famílias"
    rotulo_voltar: str


class ItemAcaoBcg(ModeloCamel):
    quadrante: IdQuadranteBcg
    rotulo: str
    # "2 abaixo do mínimo", "31% do estoque", "48% do faturamento"
    nota: str
    acao: str
    # produtos, faturado 12m e em estoque (este com status crítico no alerta)
    numeros: list[ItemValor]
    # é o valor do filtro `classe` agora
    selecionado: bool


class CartaoAcoesBcg(CartaoBase):
    """O que fazer em cada quadrante. Clicar num item troca o filtro `classe` para o
    `quadrante` dele; clicar de novo volta a `todas`."""

    tipo: Literal["acoes-bcg"]
    itens: list[ItemAcaoBcg]


# ---------- Carteira de clientes (COM-04; EstiloSegmento fica lá em cima) ----------


class EixosRfv(ModeloCamel):
    # "Frequência e valor": a linha de cima é a maior
    linhas: str
    # "Recência": a coluna da esquerda comprou há mais tempo
    colunas: str
    # embaixo, nas pontas: "compraram há mais tempo", "compraram há pouco"
    inicio: str
    fim: str


class SegmentoRfv(ModeloCamel):
    id: str
    nome: str
    estilo: EstiloSegmento
    clientes: Valor
    receita: Valor
    # da receita de 12 meses
    participacao: Valor
    acao: str


class QuadroRfv(ModeloCamel):
    # id do segmento
    segmento: str
    clientes: Valor


class CartaoRfv(CartaoBase):
    """Matriz RFV 5×5 (frequência e valor nas linhas, recência nas colunas) e a lista dos
    segmentos com o que fazer. Escolher um segmento filtra, no front, as listas ligadas a
    este cartão (`segmento.cartao` da lista); a escolha não vai para a API."""

    tipo: Literal["rfv"]
    eixos: EixosRfv
    # na ordem da API
    segmentos: list[SegmentoRfv]
    # 5 linhas de 5 quadros; linha 0 = maior frequência e valor, coluna 0 = compraram há
    # mais tempo
    grade: list[list[QuadroRfv]]
    # "Limpar seleção"
    rotulo_limpar: str


class ColunaLista(ModeloCamel):
    rotulo: str
    alinhar: Literal["esquerda", "direita", "centro"] | None = None
    ocultar_no_celular: bool = False
    # false: o `sub` da célula some no celular
    sub_no_celular: bool | None = None
    # o cabeçalho ordena pelo `ordem` das células da coluna
    ordenavel: bool | None = None


class LinhaBloco(ModeloCamel):
    rotulo: str
    valor: Exibicao
    # antes do rótulo ("×", "=", "−"): a conta escrita, sem o front calcular nada
    operador: str | None = None
    # a linha do resultado, em negrito e com o traço em cima
    forte: bool | None = None
    # linha de baixo, menor ("68 t · custo +13,4%")
    sub: str | None = None
    # a cor do valor; com `sub`, a da linha de baixo
    tom: Status | None = None


class BlocoAbertura(ModeloCamel):
    """Um bloco de linhas rótulo e valor na abertura da lista ("A conta", "O pedido")."""

    titulo: str
    linhas: list[LinhaBloco]
    nota: str | None = None
    # aviso com o ícone de atenção
    alerta: str | None = None


class AberturaLista(ModeloCamel):
    """O que abre embaixo de uma linha da lista: um gráfico com os números ao lado (o
    cliente sem comprar), blocos de rótulo e valor ou uma sublista (as viagens da rota, os
    pedidos da viagem), e os atalhos."""

    titulo: str | None = None
    subtitulo: str | None = None
    legenda: list[ItemLegenda] | None = None
    grafico: Grafico | None = None
    # "Última compra", "Compra média por mês"; o status pinta o número
    numeros: list[ItemValor] | None = None
    # embaixo dos números ("O que fazer: o gestor liga pessoalmente")
    acao: list[Trecho] | None = None
    blocos: list[BlocoAbertura] | None = None
    links: list[LinkTela] | None = None
    # a sublista no lugar do gráfico: as linhas abrem de novo, uma por vez, até dois níveis;
    # sem busca, filtro nem ordenação, na ordem da API
    colunas: list[ColunaLista] | None = None
    linhas: list["LinhaLista"] | None = None
    # texto pequeno embaixo da sublista
    rodape: str | None = None


class LinhaLista(ModeloCamel):
    id: str
    celulas: list[Celula]
    # o id de cada filtro da lista e do segmento da matriz ({"segmento": "camp"})
    chaves: dict[str, str] | None = None
    # o texto em que a busca procura ("Atacadão Nordeste Fortaleza")
    busca: str | None = None
    # None: a linha não abre
    abre: AberturaLista | None = None


# a sublista da abertura usa a LinhaLista, que vem depois
AberturaLista.model_rebuild()


class OrdenacaoLista(ModeloCamel):
    coluna: int
    direcao: Literal["asc", "desc"]


class FiltroLista(ModeloCamel):
    """Lista suspensa da lista, pelo `chaves` das linhas (o front filtra; na lista com
    `paginada`, a API)."""

    id: str
    rotulo: str
    # a opção sem filtro ("Todos os vendedores")
    todos: str
    opcoes: list[OpcaoFiltro]


class SegmentoLista(ModeloCamel):
    # a chave das linhas ("segmento")
    chave: str
    # id do cartão `rfv`
    cartao: str
    # quantas linhas existem em cada segmento, sem filtro
    totais: dict[str, int]


class ResumoLista(ModeloCamel):
    """Um total com o texto que o explica ("R$ 611 mil em 71 produtos; …")."""

    valor: Valor
    texto: list[Trecho]


class AlertaLista(ModeloCamel):
    status: Status
    texto: list[Trecho]


class OpcaoSecaoLista(ModeloCamel):
    id: str
    rotulo: str
    resumo: ResumoLista


class SecoesLista(ModeloCamel):
    # a chave das linhas ("secao")
    chave: str
    # "Todas" (o total dela é o `resumo`)
    rotulo_todas: str
    opcoes: list[OpcaoSecaoLista]


class PaginadaLista(ModeloCamel):
    # linhas por página (a primeira vem no cartão; as outras, pela rota de linhas)
    por_pagina: int


class PaginaLista(ModeloCamel):
    """Uma página de uma lista com `paginada` (GET /api/telas/{tela}/cartoes/{id}/linhas)."""

    # no máximo `por_pagina`, já com `abre` quando a linha abre
    linhas: list[LinhaLista]
    # quantas linhas passam pela busca e pelos filtros
    total: int
    pagina: int
    por_pagina: int


class CartaoLista(CartaoBase):
    """Lista com ordenação, busca, filtros e linha que abre na própria tabela. Sem
    `paginada`, o front só filtra, procura e ordena as linhas que vieram; `total` e
    `segmento.totais` dizem quantas existem ("Mostrando 24 de 2.180 clientes"). Com
    `paginada`, `linhas` é a primeira página (na `ordenacao`, sem filtro) e o front pede as
    outras, e cada busca, filtro, segmento e ordem, pela rota de linhas: quem filtra e ordena
    a carteira inteira é a API."""

    tipo: Literal["lista"]
    colunas: list[ColunaLista]
    # na ordem da API
    linhas: list[LinhaLista]
    # a ordem em que as linhas vieram; None: a da API
    ordenacao: OrdenacaoLista | None = None
    # mostra só as primeiras, com o botão "Mostrar mais" (None com `paginada`)
    limite: int | None = None
    # None: a lista veio inteira (ou até um teto) e o front filtra e ordena o que veio
    paginada: PaginadaLista | None = None
    busca: BuscaLista | None = None
    filtros: list[FiltroLista] | None = None
    # "clientes", "itens"
    rotulo_total: str
    # quantas linhas existem, sem filtro (quando vem só uma parte)
    total: int | None = None
    segmento: SegmentoLista | None = None
    vazio: str | None = None
    # o total em cima da lista; com `secoes`, troca pelo da seção escolhida
    resumo: ResumoLista | None = None
    # aviso logo abaixo do total, antes da lista
    alerta: AlertaLista | None = None
    # botões de seção com o total de cada uma, pelo `chaves`
    secoes: SecoesLista | None = None


# ---------- Compras (CMP-01) ----------


class ItemPareto(ModeloCamel):
    id: str
    posicao: int
    nome: str
    # o que fornece, na dica do nome
    sub: str | None = None
    valor: Numero
    participacao: Valor
    acumulado: Valor


class CortePareto(ModeloCamel):
    # a linha tracejada depois do item desta posição
    posicao: int
    rotulo: str


class OutrosPareto(ModeloCamel):
    rotulo: str
    valor: Numero
    participacao: Valor


class CartaoPareto(CartaoBase):
    """Concentração: os itens do maior para o menor, com a participação e o acumulado, a
    linha de corte (onde o acumulado passa de 80%), a soma dos outros e a busca em todos."""

    tipo: Literal["pareto"]
    escala: Escala
    # "52%" + "das compras com os 3 maiores; 10 fornecedores fazem 80%"
    destaque: ResumoLista | None = None
    # todos, do maior para o menor; sem busca, o front mostra só os `limite` primeiros
    itens: list[ItemPareto]
    limite: int
    corte: CortePareto | None = None
    # a soma dos que ficaram fora dos `limite` primeiros
    outros: OutrosPareto | None = None
    # "acumulado"
    rotulo_acumulado: str
    busca: BuscaLista | None = None
    vazio: str | None = None
    link: LinkTela | None = None


# ---------- Logística (LOG-01) ----------


class EtapaPrazo(ModeloCamel):
    id: str
    # "Separação", "Estrada"
    nome: str
    # na legenda: "pedido → saída"
    detalhe: str | None = None


class LimiteEtapas(ModeloCamel):
    # a linha tracejada do prazo
    valor: float
    # "prazo: 1 dia útil"
    rotulo: str


class ItemEtapas(ModeloCamel):
    rotulo: str
    sub: str | None = None
    # um por etapa
    valores: list[float]
    total: Valor
    status: Status | None = None


class CartaoEtapas(CartaoBase):
    """Uma barra por item (rota) dividida em etapas (separação e estrada), na mesma escala
    para todas, com a linha tracejada do prazo. As cores seguem a posição da etapa."""

    tipo: Literal["etapas"]
    # { unidade: "dias", casas: 1 }
    escala: Escala
    # da esquerda para a direita
    etapas: list[EtapaPrazo]
    limite: LimiteEtapas | None = None
    # na ordem da API (o maior total primeiro)
    itens: list[ItemEtapas]
    # mostra só os primeiros itens, com o botão "Ver mais"; sem ele, todos (o `limite` daqui
    # é a linha do prazo)
    mostrar_primeiros: int | None = None


class EscalaOcupacao(ModeloCamel):
    unidade: Unidade
    # o fim do trilho (110): a escala é fixa
    max: float


class FaixaOcupacao(ModeloCamel):
    # o `ate` de cada faixa (menos a última) vira uma marca no trilho; a última é a sobrecarga
    ate: float
    status: Status
    rotulo: str


class ItemOcupacao(ModeloCamel):
    id: str
    rotulo: str
    # "RIX-2B41 · 1,6 t"
    sub: str | None = None
    valor: Valor
    # "46 viagens"
    detalhe: str | None = None
    status: Status | None = None
    # acima da capacidade: a barra fica hachurada
    sobrecarga: bool | None = None


class CartaoOcupacao(CartaoBase):
    """Ocupação dos veículos: uma barra por veículo num trilho de escala fixa (de 0 a
    `escala.max`), com as marcas das faixas e a cor do status de cada um."""

    tipo: Literal["ocupacao"]
    escala: EscalaOcupacao
    # em ordem; fazem as marcas do trilho e a legenda
    faixas: list[FaixaOcupacao]
    # na ordem da API (a maior ocupação primeiro)
    itens: list[ItemOcupacao]
    # mostra só os primeiros itens, na ordem da API, com o botão "Ver mais"; sem ele, todos
    limite: int | None = None


Cartao = Annotated[
    CartaoEtapas
    | CartaoOcupacao
    | CartaoAndamentoMes
    | CartaoFatores
    | CartaoContraMeta
    | CartaoTabela
    | CartaoDestaques
    | CartaoGraficos
    | CartaoFaixas
    | CartaoMatriz
    | CartaoDre
    | CartaoArvoreMensal
    | CartaoBarraPartes
    | CartaoDesvios
    | CartaoJanelas
    | CartaoDoisLados
    | CartaoBarrasHorizontais
    | CartaoNumeroGrafico
    | CartaoListaDetalhe
    | CartaoCicloCaixa
    | CartaoOrigemProjecao
    | CartaoProvisoes
    | CartaoBcg
    | CartaoAcoesBcg
    | CartaoRealIdeal
    | CartaoSaudeEstoque
    | CartaoRfv
    | CartaoLista
    | CartaoPareto
    # padrão visual M3.8: os cartões vd- (contrato_vendas) e rp- (contrato_receber_pagar)
    | CartaoVendas
    | CartaoReceberPagar
    | CartaoClientes
    # Fluxo de caixa
    | CartaoDestinos
    | CartaoPonte
    # Equipe comercial e Pessoas
    | CartaoEqDestaques
    | CartaoEqIndicadores
    | CartaoPesMudancas
    | CartaoPesComposicao,
    Field(discriminator="tipo"),
]


# os cartões de uma variante do demo (um filtro escolhido; ver router.demo_variante)
CartoesDemo: TypeAdapter[list[Cartao]] = TypeAdapter(list[Cartao])


class EscopoSetor(ModeloCamel):
    """O painel só vale em alguns setores e soma só as unidades deles (o Estoque: só a
    Distribuidora). Na bandeja "Negócios", o front trava os outros setores e mostra o
    `rotulo` no rodapé."""

    # ids de cfg.setor
    setores: list[str]
    # "Este painel soma só a Distribuidora"
    rotulo: str


class PainelPayload(ModeloCamel):
    tela: TelaPainel
    versao_contrato: Literal["1.0"]
    cliente: Cliente
    # data dos dados (data_snapshot da última carga 'ok'); None até a primeira carga
    dados_ate: date | None
    # quando essa carga terminou, com fuso
    atualizado_em: datetime | None
    # texto de frescor pronto, nas telas que são o retrato do dia (Estoque: "Estoque de hoje,
    # 12/10, atualizado às 9h"); sem ele, o front monta o de sempre com dadosAte
    frescor: str | None = None
    # uma fonte que a tela lê ficou para trás de `dadosAte` (carga parcial ou rodando):
    # "Contas a pagar até 15/12/2026; o resto até 16/12/2026. A próxima carga completa
    # atualiza." Sem atraso, fora do JSON (auditoria de 16/12/2026, OV-03)
    aviso_dados: str | None = None
    filtros: list[FiltroPainel]
    aviso: Aviso | None = None
    # números grandes do topo (até 3); com `padrao: "vgx"` (ItemVgx), os cartões pequenos do
    # padrão M3.8 (até 4 por linha)
    destaques: list[ItemTopo]
    # linha de KPIs (no lugar dos destaques, em Clientes)
    kpis: list[Kpi]
    # com `padrao: "vgx"`, a linha de números do padrão M3.8
    apoios: list[ItemTopo]
    cartoes: list[Cartao]
    # painel de um setor; ausente nos painéis de todos os setores. Sem nenhuma unidade pedida
    # do setor, o painel vem só com o `aviso` (cartões e KPIs vazios)
    escopo: EscopoSetor | None = None
