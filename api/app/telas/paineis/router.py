"""Painéis por cartões: GET /api/telas/vendas (COM-01), /equipe-comercial (COM-02),
/clientes (COM-03), /carteira (COM-04, só Distribuidora), /resultado (FIN-02),
/receber-pagar (FIN-03), /fluxo-caixa (FIN-04), /pessoas (PES-01), /estoque (EST-01, só
Distribuidora; sem `mes`: é o retrato do dia), /compras (CMP-01, idem), /compra-preco
(CMP-02, idem) e /logistica (LOG-01, idem).

Mesmo padrão da Visão geral (app/telas/visao_geral/router.py): acesso pela tela, `cliente`
(slug do cliente escolhido; opcional para quem tem um só), `unidades` opcional (ids
separados por vírgula; sem ele, todas as do vínculo), `mes` (AAAA-MM, um dos de
/api/sessao) e a resposta pronta em memória por VISAO_GERAL_CACHE_SEGUNDOS, com chave no
cliente, nas unidades, no mês, nos filtros, na última carga e na versão do cadastro do
cliente.

Painel de um setor (app/seguranca/setores.py; hoje a Carteira de clientes, o Estoque, o
Compras, o Compra × preço e a Logística, só Distribuidora): soma só as
unidades pedidas que são do setor e manda `escopo` (os setores e o texto do rodapé da
bandeja "Negócios"). Sem nenhuma unidade pedida do setor: 200 só com o `aviso`, sem cartões
nem KPIs (acontece por link: o menu esconde o painel).

Filtros próprios de cada tela, pelo `id` que a resposta manda em `filtros`: Vendas, canal e
linha; Equipe, canal e supervisor; Clientes, nenhum; Carteira, retencao (a chave do cartão
da retenção); Resultado, visao e cenario; Receber e pagar, vendedor e atraso; Fluxo de
caixa, visao e projecao; Pessoas, nenhum (o setor se escolhe dentro do cartão); Estoque,
secao, classe e lista (a chave do dinheiro preso); Compras, horizonte e simular (as duas chaves
da sugestão); Compra × preço, recorte (o seletor com busca do primeiro cartão); Logística,
rota, veiculo, motorista, cidade e devolucao (a chave de "Onde mais volta"). As opções
saem dos dados; opção fora da lista → 422 "Filtro inválido.". O Resultado aceita também
`comparar` (orcado ou mes-anterior), que vem do chip global "Comparar com" do front e não vai
em `filtros`. A
Equipe, a Carteira, o Receber e pagar e a Logística mostram nomes de pessoas (vendedores,
clientes, motoristas): exigem um perfil que veja dado nominal (etapa 6).
Pessoas tem dado de folha, mas sem nomes: abre para os perfis marcados na matriz da Gestão.

Cartões "a decidir" (A_DECIDIR): só saem com PAINEIS_A_DECIDIR (dev).

Nomes por cartão (NOMES; hoje só Pessoas, "Cargos e salários"): o cartão traz a chave
"Mostrar nomes" (`nomes`) só para quem vê dado nominal na tela (na PES-01, a chave "vê
nomes" da matriz); por isso o `ve_dado_nominal` entra na chave do cache. Ligada, o front pede
GET /api/telas/{tela}/cartoes/{id}/nomes, com os mesmos `mes` e `unidades` do painel. A rota
confere de novo (a chave não vale como permissão: qualquer um pode chamar a URL) e:
- 404 "Este cartão não tem nomes." para tela ou cartão fora de NOMES;
- 403 "Você não pode ver os nomes deste cartão." para quem tem a tela, mas não vê dado
  nominal; as outras negações são o 403 genérico;
- sem cache no back e com Cache-Control: no-store;
- o pedido vai para seg.log_acesso com o recurso "<código da tela>:<cartão>:nomes" e os
  filtros no motivo (quem, de qual cliente e unidades, com quais filtros).

Listas em páginas (PAGINADAS; hoje só "clientes-segmento" da Carteira): o cartão traz
`paginada` e a primeira página; as outras, com busca, filtros e ordem sobre a lista
inteira, vêm de GET /api/telas/{tela}/cartoes/{id}/linhas (app/telas/paineis/paginas.py),
com os mesmos `cliente`, `unidades` e `mes` do painel (as chaves da tela, como `retencao`, não
mudam a lista e são ignoradas). Mesma checagem da tela (com dado nominal, se a tela exige),
com o recurso "<código da tela>:<cartão>:linhas" no log; a lista inteira fica em memória
pelo mesmo prazo e com a mesma chave da resposta da tela (sem os filtros dela), e cada
página sai com Cache-Control: no-store. 404 "Esta lista não tem páginas." para tela ou
cartão fora de PAGINADAS; 422 "Coluna sem ordem.", "Filtro desconhecido: {id}." ou "Filtro
inválido.". Sem carga, sem unidade do setor ou sem dados: 200 com a página vazia.

Provisões por cartão (PROVISOES; hoje só "provisoes" do Fluxo de caixa): quem tem a tela
grava o período da média e cada grupo (PUT /api/telas/{tela}/cartoes/{id}/periodo e
.../grupos/{grupo}), para o cliente e as unidades do filtro (app/telas/paineis/provisoes.py).
Sem a tela no perfil, 403 com resposta própria; tela ou cartão sem provisões, 404. A rota
confirma antes de responder e apaga as respostas prontas do cliente.

Antes da primeira carga do cliente: 200 com dadosAte e atualizadoEm nulos e tudo vazio.
"""

import json
import logging
from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi import Path as CaminhoUrl

from app.core.cache import CacheComPrazo, por_requisicao
from app.core.config import Settings, get_settings
from app.core.db import Sessao, confirmar_agora, get_sessao
from app.core.erros import AcessoNegado
from app.farol.parametro import parametros_do_cliente
from app.seguranca.acesso import (
    ClienteDaQuery,
    ContextoConsolidado,
    UnidadesDaQuery,
    ler_unidades,
    verificar_acesso_consolidado,
)
from app.seguranca.setores import aviso_fora_do_escopo, rotulo_escopo
from app.telas.fontes_da_tela import USA
from app.telas.moldura import UltimaCarga, aviso_de_atraso
from app.telas.paineis import (
    carteira,
    carteira_demo,
    clientes,
    compra_preco,
    compras,
    equipe,
    estoque,
    fluxo_caixa,
    logistica,
    paginas,
    pessoas,
    provisoes,
    receber_pagar,
    resultado,
    vendas,
)
from app.telas.paineis.base import (
    MSG_FILTRO_INVALIDO,
    Conteudo,
    Opcoes,
    apagar_lidos_do_cliente,
    escolher,
    lidos_em_cache,
)
from app.telas.paineis.contrato import (
    Aviso,
    Cartao,
    CartaoLista,
    CartaoTabela,
    CartoesDemo,
    EscopoSetor,
    MudancaGrupoProvisao,
    MudancaPeriodoProvisoes,
    NomesCartao,
    PaginaLista,
    PainelPayload,
    TabelaNomes,
    TelaPainel,
)
from app.telas.paineis.explicacoes import com_explicacao
from app.telas.preleitura import Inicio, consultas_adiantadas, exigir_tela_com_inicio, preler
from app.telas.visao_geral.contrato import Trecho
from app.telas.visao_geral.router import FORMATO_MES, mes_escolhido

CODIGOS: Mapping[TelaPainel, str] = {
    "vendas": "COM-01",
    "equipe-comercial": "COM-02",
    "clientes": "COM-03",
    # só para empresas do setor Distribuidora (app/seguranca/setores.py)
    "carteira": "COM-04",
    "resultado": "FIN-02",
    "receber-pagar": "FIN-03",
    "fluxo-caixa": "FIN-04",
    "pessoas": "PES-01",
    # só para empresas do setor Distribuidora
    "estoque": "EST-01",
    "compras": "CMP-01",
    "compra-preco": "CMP-02",
    "logistica": "LOG-01",
}
# nome do painel no aviso de quando nenhuma unidade pedida é do setor dele
NOME_DO_PAINEL: Mapping[TelaPainel, str] = {
    "carteira": "Carteira de clientes",
    "estoque": "Estoque",
    "compras": "Compras",
    "compra-preco": "Compra × preço",
    "logistica": "Logística",
}
# telas que mostram nomes de pessoas: só para perfil que vê dado nominal (etapa 6)
NOMINAL: frozenset[TelaPainel] = frozenset(
    {"equipe-comercial", "carteira", "receber-pagar", "logistica"}
)
# cartões marcados "A decidir" no mockup: só com PAINEIS_A_DECIDIR
A_DECIDIR: Mapping[TelaPainel, frozenset[str]] = {
    "resultado": frozenset({"ponte-ebitda", "maiores-desvios"}),
}
# parâmetros que não são filtros da tela (chips globais do front): valem sempre
GLOBAIS = frozenset({"comparar"})
COMPARAR = ("orcado", "mes-anterior")
DEMO = Path(__file__).with_name("demo")

logger = logging.getLogger(__name__)

# (contexto, mês escolhido ou None, a última carga, filtros pedidos, cartões a decidir)
# → conteúdo
type Montador = Callable[
    [ContextoConsolidado, date | None, UltimaCarga, Mapping[str, str | None], bool], Conteudo
]
MONTADORES: dict[TelaPainel, Montador] = {
    "vendas": vendas.montar,
    "equipe-comercial": equipe.montar,
    "clientes": clientes.montar,
    "carteira": carteira.montar,
    "resultado": resultado.montar,
    "receber-pagar": receber_pagar.montar,
    "fluxo-caixa": fluxo_caixa.montar,
    "pessoas": pessoas.montar,
    "estoque": estoque.montar,
    "compras": compras.montar,
    "compra-preco": compra_preco.montar,
    "logistica": logistica.montar,
}

# (contexto, mês escolhido ou None, a última carga ou None) → a tabela de nomes
type MontadorNomes = Callable[[ContextoConsolidado, date | None, UltimaCarga | None], TabelaNomes]
# cartões com a chave "Mostrar nomes" (tabela de uma linha por pessoa): só para quem vê dado
# nominal na tela
NOMES: dict[tuple[TelaPainel, str], MontadorNomes] = {
    ("pessoas", "cargos-salarios"): pessoas.nomes_cargos,
}
CHAVE_NOMES = NomesCartao(rotulo="Mostrar nomes")
MSG_SEM_NOMES = "Este cartão não tem nomes."
MSG_NOMES_NEGADO = "Você não pode ver os nomes deste cartão."

# (contexto, mês escolhido ou None, a última carga) → a lista inteira (None: sem dados)
type MontadorLista = Callable[[ContextoConsolidado, date | None, UltimaCarga], CartaoLista | None]
# listas com `paginada`: a rota de linhas pagina a lista inteira
PAGINADAS: dict[tuple[TelaPainel, str], MontadorLista] = {
    ("carteira", "clientes-segmento"): carteira.segmentos_completa,
}
MSG_SEM_PAGINAS = "Esta lista não tem páginas."

_respostas: CacheComPrazo[PainelPayload] = CacheComPrazo(maximo=256)
# as listas inteiras (são grandes: poucas)
_listas: CacheComPrazo[CartaoLista | None] = CacheComPrazo(maximo=32)

router = APIRouter(prefix="/api/telas", tags=["telas"])

RESPOSTAS: dict[int | str, dict[str, str]] = {
    401: {"description": "Não autenticado."},
    403: {"description": "Acesso negado."},
    422: {"description": "`mes` fora do formato AAAA-MM, mês sem dados ou filtro inválido."},
}
RESPOSTAS_LINHAS: dict[int | str, dict[str, str]] = {
    401: {"description": "Não autenticado."},
    403: {"description": "Acesso negado (as mesmas negações da tela)."},
    404: {"description": MSG_SEM_PAGINAS},
    422: {
        "description": (
            '"Coluna sem ordem.", "Filtro desconhecido: {id}.", "Filtro inválido." ou `mes` '
            "fora do formato AAAA-MM ou sem dados."
        )
    },
}
RESPOSTAS_NOMES: dict[int | str, dict[str, str]] = {
    401: {"description": "Não autenticado."},
    403: {"description": f'Acesso negado, ou "{MSG_NOMES_NEGADO}" (perfil sem dado nominal).'},
    404: {"description": MSG_SEM_NOMES},
    422: {"description": "`mes` fora do formato AAAA-MM ou mês sem dados."},
}

Mes = Annotated[
    str | None,
    Query(pattern=FORMATO_MES, description="Mês da tela (AAAA-MM), um dos de /api/sessao."),
]


def _filtro(rotulo: str, padrao: str = "todos") -> object:
    return Query(
        max_length=100,
        description=f"{rotulo}: um `id` das opções do filtro na resposta. Sem ele, {padrao}.",
    )


@cache
def demo(tela: TelaPainel) -> PainelPayload:
    """Painel fictício do mockup (cópia de src/api/fixtures/<tela>.json do front)."""
    dados = json.loads((DEMO / f"{tela}.json").read_text("utf-8"))
    return PainelPayload.model_validate(dados)


@cache
def demo_variante(tela: TelaPainel, id_filtro: str, valor: str) -> list[Cartao] | None:
    """Cartões do demo com um filtro escolhido (cópia de src/api/fixtures/<tela>-<filtro>-
    <valor>.json do front, quando existe): trocam os do painel pelo `id`."""
    arquivo = DEMO / f"{tela}-{id_filtro}-{valor}.json"
    if not arquivo.is_file():
        return None
    return CartoesDemo.validate_json(arquivo.read_bytes())


@cache
def demo_nomes(tela: TelaPainel, cartao: str) -> TabelaNomes:
    """Tabela de nomes fictícia (cópia de src/api/fixtures/<tela>-<cartão>-nomes.json)."""
    dados = json.loads((DEMO / f"{tela}-{cartao}-nomes.json").read_text("utf-8"))
    return TabelaNomes.model_validate(dados)


@router.get("/vendas", response_model_exclude_defaults=True, responses=RESPOSTAS)
def tela_vendas(
    ctx: Annotated[ContextoConsolidado, Depends(exigir_tela_com_inicio(CODIGOS["vendas"]))],
    settings: Annotated[Settings, Depends(get_settings)],
    mes: Mes = None,
    canal: Annotated[str | None, _filtro("Canal")] = None,
    linha: Annotated[str | None, _filtro("Linha de produto")] = None,
) -> PainelPayload:
    return responder(ctx, settings, "vendas", mes, {"canal": canal, "linha": linha})


@router.get("/equipe-comercial", response_model_exclude_defaults=True, responses=RESPOSTAS)
def tela_equipe(
    ctx: Annotated[
        ContextoConsolidado,
        Depends(
            exigir_tela_com_inicio(
                CODIGOS["equipe-comercial"], exige_dado_nominal="equipe-comercial" in NOMINAL
            )
        ),
    ],
    settings: Annotated[Settings, Depends(get_settings)],
    mes: Mes = None,
    canal: Annotated[str | None, _filtro("Canal")] = None,
    supervisor: Annotated[str | None, _filtro("Supervisor")] = None,
) -> PainelPayload:
    filtros = {"canal": canal, "supervisor": supervisor}
    return responder(ctx, settings, "equipe-comercial", mes, filtros)


@router.get("/clientes", response_model_exclude_defaults=True, responses=RESPOSTAS)
def tela_clientes(
    ctx: Annotated[ContextoConsolidado, Depends(exigir_tela_com_inicio(CODIGOS["clientes"]))],
    settings: Annotated[Settings, Depends(get_settings)],
    mes: Mes = None,
) -> PainelPayload:
    return responder(ctx, settings, "clientes", mes, {})


@router.get("/carteira", response_model_exclude_defaults=True, responses=RESPOSTAS)
def tela_carteira(
    ctx: Annotated[
        ContextoConsolidado,
        Depends(
            exigir_tela_com_inicio(CODIGOS["carteira"], exige_dado_nominal="carteira" in NOMINAL)
        ),
    ],
    settings: Annotated[Settings, Depends(get_settings)],
    mes: Mes = None,
    retencao: Annotated[
        str | None, _filtro("Retenção dos clientes novos (safra ou ativos)", "safra")
    ] = None,
) -> PainelPayload:
    """Só Distribuidora. Com `mes` fechado, os 12 meses terminam no último dia dele; sem
    `mes` (ou com o da carga), na data da carga."""
    return responder(ctx, settings, "carteira", mes, {"retencao": retencao})


@router.get("/resultado", response_model_exclude_defaults=True, responses=RESPOSTAS)
def tela_resultado(
    ctx: Annotated[ContextoConsolidado, Depends(exigir_tela_com_inicio(CODIGOS["resultado"]))],
    settings: Annotated[Settings, Depends(get_settings)],
    mes: Mes = None,
    visao: Annotated[str | None, _filtro("Visão (mes, ano ou projecao)", "mes")] = None,
    cenario: Annotated[str | None, _filtro("Cenário do orçamento", "o padrão")] = None,
    comparar: Annotated[
        str | None,
        Query(
            max_length=20,
            description="Comparar com: `orcado` (padrão) ou `mes-anterior` (chip global).",
        ),
    ] = None,
) -> PainelPayload:
    filtros = {"visao": visao, "cenario": cenario, "comparar": _comparar(comparar)}
    return responder(ctx, settings, "resultado", mes, filtros)


@router.get("/receber-pagar", response_model_exclude_defaults=True, responses=RESPOSTAS)
def tela_receber_pagar(
    ctx: Annotated[
        ContextoConsolidado,
        Depends(
            exigir_tela_com_inicio(
                CODIGOS["receber-pagar"], exige_dado_nominal="receber-pagar" in NOMINAL
            )
        ),
    ],
    settings: Annotated[Settings, Depends(get_settings)],
    mes: Mes = None,
    vendedor: Annotated[str | None, _filtro("Vendedor")] = None,
    atraso: Annotated[str | None, _filtro("Atraso dos vencidos (Quem cobrar)")] = None,
) -> PainelPayload:
    filtros = {"vendedor": vendedor, "atraso": atraso}
    return responder(ctx, settings, "receber-pagar", mes, filtros)


@router.get("/fluxo-caixa", response_model_exclude_defaults=True, responses=RESPOSTAS)
def tela_fluxo_caixa(
    ctx: Annotated[ContextoConsolidado, Depends(exigir_tela_com_inicio(CODIGOS["fluxo-caixa"]))],
    settings: Annotated[Settings, Depends(get_settings)],
    mes: Mes = None,
    visao: Annotated[str | None, _filtro("Visão (mes, ano ou historico)", "mes")] = None,
    projecao: Annotated[
        str | None, _filtro("Projeção de 60 dias (lancados ou provisoes)", "lancados")
    ] = None,
) -> PainelPayload:
    filtros = {"visao": visao, "projecao": projecao}
    return responder(ctx, settings, "fluxo-caixa", mes, filtros)


@router.get("/pessoas", response_model_exclude_defaults=True, responses=RESPOSTAS)
def tela_pessoas(
    ctx: Annotated[ContextoConsolidado, Depends(exigir_tela_com_inicio(CODIGOS["pessoas"]))],
    settings: Annotated[Settings, Depends(get_settings)],
    mes: Mes = None,
) -> PainelPayload:
    return responder(ctx, settings, "pessoas", mes, {})


@router.get("/estoque", response_model_exclude_defaults=True, responses=RESPOSTAS)
def tela_estoque(
    ctx: Annotated[ContextoConsolidado, Depends(exigir_tela_com_inicio(CODIGOS["estoque"]))],
    settings: Annotated[Settings, Depends(get_settings)],
    secao: Annotated[str | None, _filtro("Seção", "todas")] = None,
    classe: Annotated[
        str | None, _filtro("Classe BCG (estrela, vaca-leiteira, interrogacao ou abacaxi)", "todas")
    ] = None,
    lista: Annotated[
        str | None, _filtro("O que mostrar no dinheiro preso (tudo, excesso ou parados)", "tudo")
    ] = None,
) -> PainelPayload:
    """O retrato do dia da carga: sem `mes` (o texto de frescor vem pronto em `frescor`)."""
    filtros = {"secao": secao, "classe": classe, "lista": lista}
    return responder(ctx, settings, "estoque", None, filtros)


@router.get("/compras", response_model_exclude_defaults=True, responses=RESPOSTAS)
def tela_compras(
    ctx: Annotated[ContextoConsolidado, Depends(exigir_tela_com_inicio(CODIGOS["compras"]))],
    settings: Annotated[Settings, Depends(get_settings)],
    horizonte: Annotated[
        str | None, _filtro("Horizonte da sugestão (7, 15 ou 30 dias)", "15")
    ] = None,
    simular: Annotated[
        str | None,
        _filtro("Simular faturamento (menos10, atual, mais10 ou mais20)", "atual"),
    ] = None,
) -> PainelPayload:
    """O retrato do dia da carga, como o Estoque: sem `mes`."""
    return responder(ctx, settings, "compras", None, {"horizonte": horizonte, "simular": simular})


@router.get("/compra-preco", response_model_exclude_defaults=True, responses=RESPOSTAS)
def tela_compra_preco(
    ctx: Annotated[ContextoConsolidado, Depends(exigir_tela_com_inicio(CODIGOS["compra-preco"]))],
    settings: Annotated[Settings, Depends(get_settings)],
    recorte: Annotated[
        str | None, _filtro("Recorte do preço e custo (uma seção ou o código de um item)", "todas")
    ] = None,
) -> PainelPayload:
    """O retrato até a carga, como o Compras: sem `mes`."""
    return responder(ctx, settings, "compra-preco", None, {"recorte": recorte})


@router.get("/logistica", response_model_exclude_defaults=True, responses=RESPOSTAS)
def tela_logistica(
    ctx: Annotated[
        ContextoConsolidado,
        Depends(
            exigir_tela_com_inicio(CODIGOS["logistica"], exige_dado_nominal="logistica" in NOMINAL)
        ),
    ],
    settings: Annotated[Settings, Depends(get_settings)],
    rota: Annotated[str | None, _filtro("Rota", "todas")] = None,
    veiculo: Annotated[str | None, _filtro("Veículo")] = None,
    motorista: Annotated[str | None, _filtro("Motorista")] = None,
    cidade: Annotated[str | None, _filtro("Cidade", "todas")] = None,
    devolucao: Annotated[
        str | None, _filtro("Onde mais volta: por rotas ou motoristas", "rotas")
    ] = None,
) -> PainelPayload:
    """Só Distribuidora. Sem `mes`: os 30 dias até a carga e o último mês fechado dos custos
    (o `aviso` diz os dois). Sem os cartões de devolução, que esperam o dado (ver
    logistica.py)."""
    filtros = {
        "rota": rota,
        "veiculo": veiculo,
        "motorista": motorista,
        "cidade": cidade,
        "devolucao": devolucao,
    }
    return responder(ctx, settings, "logistica", None, filtros)


def _comparar(valor: str | None) -> str | None:
    """`comparar` conferido antes de tudo (vale até sem carga); o padrão vira None, para a
    chave do cache ser a da pré-montagem."""
    if valor is not None and valor not in COMPARAR:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=MSG_FILTRO_INVALIDO
        )
    return None if valor == COMPARAR[0] else valor


def responder(
    ctx: ContextoConsolidado,
    settings: Settings,
    tela: TelaPainel,
    mes: str | None = None,
    filtros: Mapping[str, str | None] | None = None,
) -> PainelPayload:
    """A resposta da tela: do cache ou montada (também pela pré-montagem, app/telas/preparo.py)."""
    filtros = filtros or {}
    hoje = date.today()
    pedidos = tuple(sorted((k, v) for k, v in filtros.items() if v is not None))
    with por_requisicao():
        inicio = preler(ctx.sessao, ctx.cliente_id, com_meses=mes is not None)
        # tudo de que a resposta depende (ver a Visão geral)
        chave = (
            tela,
            ctx.cliente_id,
            ctx.unidades,
            ctx.empresas,
            # a chave "Mostrar nomes" só sai para quem vê dado nominal
            ctx.ve_dado_nominal,
            mes,
            pedidos,
            inicio.carga,
            hoje,
            settings.visao_geral_demo,
            settings.paineis_a_decidir,
            inicio.versao,
        )
        # os dados lidos valem para todos os filtros da tela (e para as outras telas que
        # leem o mesmo, como o caixa do Fluxo de caixa e do Compras): a chave é a da
        # resposta sem tela, mês e filtros; cada leitura junta o que depende dela
        chave_lidos = (
            ctx.cliente_id,
            ctx.unidades,
            ctx.empresas,
            ctx.ve_dado_nominal,
            inicio.carga,
            hoje,
            inicio.versao,
        )
        with lidos_em_cache(chave_lidos, settings.visao_geral_cache_segundos):
            return _respostas.obter_ou_montar(
                chave,
                lambda: montar(ctx, settings, tela, inicio, mes, filtros),
                settings.visao_geral_cache_segundos,
            )


def montar(
    ctx: ContextoConsolidado,
    settings: Settings,
    tela: TelaPainel,
    inicio: Inicio,
    mes: str | None,
    filtros: Mapping[str, str | None],
) -> PainelPayload:
    carga = inicio.carga
    escolhido: date | None = None
    if mes is not None:
        # mês da lista de /api/sessao (do demo também), antes de qualquer conta
        escolhido = mes_escolhido(mes, inicio.meses or [])

    escopo = None
    if ctx.escopo is not None:
        escopo = EscopoSetor(setores=sorted(ctx.escopo), rotulo=rotulo_escopo(ctx.escopo))

    if ctx.escopo is not None and not ctx.empresas:
        # nenhuma unidade pedida é do setor do painel: só o aviso
        texto = aviso_fora_do_escopo(NOME_DO_PAINEL.get(tela, tela), ctx.escopo)
        conteudo = Conteudo(aviso=Aviso(tom="info", texto=[Trecho(texto=texto)]))
    elif settings.visao_geral_demo:
        conteudo = conteudo_demo(tela, filtros)
        if not settings.paineis_a_decidir:
            conteudo.cartoes = sem_a_decidir(tela, conteudo.cartoes)
    elif carga is None:
        # antes da primeira carga: nada a mostrar, e nenhum filtro da tela vale
        for id_filtro, valor in filtros.items():
            if id_filtro not in GLOBAIS:
                escolher(None, valor)
        conteudo = Conteudo()
    else:
        conteudo = MONTADORES[tela](ctx, escolhido, carga, filtros, settings.paineis_a_decidir)
        conteudo.cartoes = com_explicacao(tela, conteudo.cartoes)
    conteudo.cartoes = com_nomes(tela, conteudo.cartoes, ctx.ve_dado_nominal)

    return PainelPayload(
        tela=tela,
        versao_contrato="1.0",
        cliente=inicio.cliente,
        dados_ate=carga.data_snapshot if carga else None,
        atualizado_em=carga.fim if carga else None,
        frescor=conteudo.frescor,
        # o demo não tem carga de verdade por trás
        aviso_dados=None if settings.visao_geral_demo else aviso_de_atraso(carga, USA[tela]),
        filtros=conteudo.filtros,
        aviso=conteudo.aviso,
        destaques=list(conteudo.destaques),
        kpis=conteudo.kpis,
        apoios=list(conteudo.apoios),
        cartoes=conteudo.cartoes,
        escopo=escopo,
    )


def conteudo_demo(tela: TelaPainel, filtros: Mapping[str, str | None]) -> Conteudo:
    """O mockup; os filtros são conferidos contra os da fixture, mas não mudam os números,
    a não ser que o front tenha uma variante do filtro (demo_variante: a chave Rotas /
    Motoristas da Logística). O aviso fica de fora: cita um módulo que ainda não existe. As
    explicações ("i") são as da fixture."""
    p = demo(tela)
    por_id = {f.id: f for f in p.filtros}
    trocas: dict[str, Cartao] = {}
    for id_filtro, valor in filtros.items():
        if id_filtro in GLOBAIS:
            continue
        f = por_id.get(id_filtro)
        o = None if f is None else Opcoes(f, {op.id: (op.id,) for op in f.opcoes})
        if valor is not None and escolher(o, valor) is not None:
            trocas |= {c.id: c for c in demo_variante(tela, id_filtro, valor) or []}
    return Conteudo(
        filtros=list(p.filtros),
        destaques=list(p.destaques),
        kpis=list(p.kpis),
        apoios=list(p.apoios),
        cartoes=[trocas.get(c.id, c) for c in p.cartoes],
        frescor=p.frescor,
    )


def com_nomes(tela: TelaPainel, cartoes: list[Cartao], ve_dado_nominal: bool) -> list[Cartao]:
    """A chave "Mostrar nomes" nos cartões de NOMES: com ela só para quem vê dado nominal;
    sem ela para os outros (o demo já traz a chave). Cópia: o demo fica em cache."""
    com = {c for t, c in NOMES if t == tela}
    return [
        c.model_copy(update={"nomes": CHAVE_NOMES if ve_dado_nominal else None})
        if isinstance(c, CartaoTabela) and c.id in com
        else c
        for c in cartoes
    ]


def sem_a_decidir(tela: TelaPainel, cartoes: list[Cartao]) -> list[Cartao]:
    """Sem os cartões a decidir da tela (as telas de verdade já montam assim; aqui é para o
    demo, que é o mockup inteiro)."""
    fora = A_DECIDIR.get(tela, frozenset())
    return [c for c in cartoes if c.id not in fora]


# ---------- nomes por cartão ----------


def _cartao_com_nomes(tela: str, cartao: str) -> tuple[TelaPainel, str]:
    for chave in NOMES:
        if chave == (tela, cartao):
            return chave
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=MSG_SEM_NOMES)


TelaUrl = Annotated[str, CaminhoUrl(max_length=40, description="Tela do painel (ex.: pessoas).")]
CartaoUrl = Annotated[
    str, CaminhoUrl(max_length=60, description="`id` do cartão (ex.: cargos-salarios).")
]


def exigir_nomes(
    sessao: Annotated[Sessao, Depends(get_sessao)],
    tela: TelaUrl,
    cartao: CartaoUrl,
    unidades: UnidadesDaQuery = None,
    mes: Mes = None,
    cliente: ClienteDaQuery = None,
) -> ContextoConsolidado:
    """Cartão com nomes (senão 404) e as 6 etapas, com dado nominal obrigatório; a negação na
    etapa 6 tem resposta própria. O log leva o cartão e os filtros."""
    tela_painel, id_cartao = _cartao_com_nomes(tela, cartao)
    codigo = CODIGOS[tela_painel]
    pedidas = ler_unidades(unidades)
    try:
        return verificar_acesso_consolidado(
            sessao,
            codigo,
            pedidas,
            exige_dado_nominal=True,
            recurso=f"{codigo}:{id_cartao}:nomes",
            detalhe=f"filtros: mes={mes or 'padrão'}",
            cliente=cliente,
            # a pré-leitura da rota, na mesma ida ao banco
            junto=consultas_adiantadas(sessao.conn, com_meses=mes is not None),
        )
    except AcessoNegado as negado:
        if negado.etapa == 6:
            negado.resposta = MSG_NOMES_NEGADO
        raise


@router.get(
    "/{tela}/cartoes/{cartao}/nomes",
    response_model_exclude_defaults=True,
    responses=RESPOSTAS_NOMES,
)
def nomes_do_cartao(
    ctx: Annotated[ContextoConsolidado, Depends(exigir_nomes)],
    settings: Annotated[Settings, Depends(get_settings)],
    response: Response,
    tela: TelaUrl,
    cartao: CartaoUrl,
    mes: Mes = None,
) -> TabelaNomes:
    """Tabela de uma linha por pessoa do cartão (só o perfil que vê dado nominal na tela). Sem
    cache, nem no back nem no navegador."""
    response.headers["Cache-Control"] = "no-store"
    tela_painel, id_cartao = _cartao_com_nomes(tela, cartao)
    logger.info(
        "Nomes do cartão %s/%s pedidos: usuário %s, cliente %s, unidades %s, mês %s",
        tela_painel,
        id_cartao,
        ctx.usuario_id,
        ctx.cliente_id,
        ",".join(str(u) for u in ctx.unidades) if ctx.unidades is not None else "todas",
        mes or "padrão",
    )
    # o memo da requisição guarda as linhas lidas com a checagem (fontes etc.): sem ele, a
    # tabela de nomes relê as fontes do cliente (uma ida a mais)
    with por_requisicao():
        inicio = preler(ctx.sessao, ctx.cliente_id, com_meses=mes is not None)
        escolhido = None if mes is None else mes_escolhido(mes, inicio.meses or [])
        if settings.visao_geral_demo:
            return demo_nomes(tela_painel, id_cartao)
        return NOMES[(tela_painel, id_cartao)](ctx, escolhido, inicio.carga)


# ---------- listas em páginas ----------


def _lista_paginada(tela: str, cartao: str) -> tuple[TelaPainel, str]:
    for chave in PAGINADAS:
        if chave == (tela, cartao):
            return chave
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=MSG_SEM_PAGINAS)


def exigir_linhas(
    sessao: Annotated[Sessao, Depends(get_sessao)],
    tela: TelaUrl,
    cartao: CartaoUrl,
    unidades: UnidadesDaQuery = None,
    mes: Mes = None,
    cliente: ClienteDaQuery = None,
) -> ContextoConsolidado:
    """Lista com páginas (senão 404) e as 6 etapas da tela, como no painel. O log leva o
    cartão."""
    tela_painel, id_cartao = _lista_paginada(tela, cartao)
    codigo = CODIGOS[tela_painel]
    return verificar_acesso_consolidado(
        sessao,
        codigo,
        ler_unidades(unidades),
        exige_dado_nominal=tela_painel in NOMINAL,
        recurso=f"{codigo}:{id_cartao}:linhas",
        cliente=cliente,
        junto=consultas_adiantadas(sessao.conn, com_meses=mes is not None),
    )


@router.get(
    "/{tela}/cartoes/{cartao}/linhas",
    response_model_exclude_defaults=True,
    responses=RESPOSTAS_LINHAS,
)
def linhas_da_lista(
    ctx: Annotated[ContextoConsolidado, Depends(exigir_linhas)],
    settings: Annotated[Settings, Depends(get_settings)],
    response: Response,
    tela: TelaUrl,
    cartao: CartaoUrl,
    mes: Mes = None,
    pagina: Annotated[int, Query(ge=1, le=100_000, description="Página, a partir de 1.")] = 1,
    busca: Annotated[
        str | None,
        Query(
            max_length=100,
            description="Procura no texto de busca da linha, sem caixa e sem acento.",
        ),
    ] = None,
    ordem: Annotated[
        int | None,
        Query(description="Índice da coluna (só coluna ordenável). Sem ele, o da `ordenacao`."),
    ] = None,
    direcao: Annotated[
        paginas.Direcao | None, Query(description="asc ou desc. Sem ela, a da `ordenacao`.")
    ] = None,
    filtro: Annotated[
        list[str] | None,
        Query(
            max_length=30,
            description="`id:valor`, um por filtro escolhido (`segmento:risco`), pelos "
            "`filtros` da lista.",
        ),
    ] = None,
) -> PaginaLista:
    """Uma página da lista (`paginada` no cartão): a busca, os filtros e a ordem valem sobre
    a lista inteira. Página além do fim: sem linhas, com o `total`."""
    response.headers["Cache-Control"] = "no-store"
    tela_painel, id_cartao = _lista_paginada(tela, cartao)
    lista = lista_inteira(ctx, settings, tela_painel, id_cartao, mes)
    if lista is None:
        # sem carga, sem unidade do setor ou sem dados: a página vazia (os parâmetros não
        # são conferidos: não há colunas nem filtros contra o que conferir)
        return PaginaLista(linhas=[], total=0, pagina=pagina, por_pagina=carteira.POR_PAGINA)
    return paginas.pagina(
        lista,
        pagina,
        busca=busca,
        ordem=ordem,
        direcao=direcao,
        filtros=filtro or [],
    )


def lista_inteira(
    ctx: ContextoConsolidado,
    settings: Settings,
    tela: TelaPainel,
    cartao: str,
    mes: str | None,
) -> CartaoLista | None:
    """A lista com todas as linhas: do cache ou montada (a mesma chave da resposta da tela,
    sem os filtros dela)."""
    hoje = date.today()
    with por_requisicao():
        inicio = preler(ctx.sessao, ctx.cliente_id, com_meses=mes is not None)
        chave = (
            tela,
            cartao,
            ctx.cliente_id,
            ctx.unidades,
            ctx.empresas,
            mes,
            inicio.carga,
            hoje,
            settings.visao_geral_demo,
            inicio.versao,
        )

        def montar_lista() -> CartaoLista | None:
            escolhido = None if mes is None else mes_escolhido(mes, inicio.meses or [])
            if ctx.escopo is not None and not ctx.empresas:
                return None
            if settings.visao_geral_demo:
                return _lista_demo(tela, cartao)
            if inicio.carga is None:
                return None
            return PAGINADAS[(tela, cartao)](ctx, escolhido, inicio.carga)

        return _listas.obter_ou_montar(chave, montar_lista, settings.visao_geral_cache_segundos)


def _lista_demo(tela: TelaPainel, cartao: str) -> CartaoLista | None:
    """A lista inteira do demo: a do mockup com todos os clientes fictícios."""
    for c in demo(tela).cartoes:
        if c.id == cartao and isinstance(c, CartaoLista):
            return carteira_demo.completa(c) if tela == "carteira" else c
    return None


# ---------- provisões (Fluxo de caixa) ----------

# cartões com provisões que quem vê a tela muda (PUT); hoje só o do Fluxo de caixa
PROVISOES: frozenset[tuple[TelaPainel, str]] = frozenset({("fluxo-caixa", "provisoes")})
MSG_SEM_PROVISOES = "Este cartão não tem provisões."
MSG_PROVISOES_NEGADO = "Você não pode mudar as provisões deste painel."
MSG_GRUPO_INEXISTENTE = "Grupo de provisão não encontrado."
MSG_PERIODO_INVALIDO = "Período inválido."
MSG_VALOR_INVALIDO = "O valor precisa ser zero ou mais."
RESPOSTAS_PROVISOES: dict[int | str, dict[str, str]] = {
    401: {"description": "Não autenticado."},
    403: {"description": f'"{MSG_PROVISOES_NEGADO}" (sem acesso à tela) ou acesso negado.'},
    404: {"description": f'"{MSG_SEM_PROVISOES}" ou "{MSG_GRUPO_INEXISTENTE}"'},
    422: {"description": f'"{MSG_PERIODO_INVALIDO}" ou "{MSG_VALOR_INVALIDO}"'},
}


def _cartao_com_provisoes(tela: str, cartao: str) -> tuple[TelaPainel, str]:
    for chave in PROVISOES:
        if chave == (tela, cartao):
            return chave
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=MSG_SEM_PROVISOES)


def exigir_provisoes(
    sessao: Annotated[Sessao, Depends(get_sessao)],
    tela: TelaUrl,
    cartao: CartaoUrl,
    unidades: UnidadesDaQuery = None,
    cliente: ClienteDaQuery = None,
) -> ContextoConsolidado:
    """Cartão com provisões (senão 404) e as 6 etapas na tela dele: quem vê o painel muda
    (sem restrição de papel). Sem a tela no perfil (etapa 4), a resposta é a própria."""
    tela_painel, id_cartao = _cartao_com_provisoes(tela, cartao)
    codigo = CODIGOS[tela_painel]
    pedidas = ler_unidades(unidades)
    try:
        return verificar_acesso_consolidado(
            sessao, codigo, pedidas, recurso=f"{codigo}:{id_cartao}:provisoes", cliente=cliente
        )
    except AcessoNegado as negado:
        if negado.etapa == 4:
            negado.resposta = MSG_PROVISOES_NEGADO
        raise


def apagar_respostas_do_cliente(cliente_id: UUID) -> int:
    """Apaga as respostas prontas das telas do cliente (todas as telas, meses e filtros) e os
    dados lidos delas."""
    apagar_lidos_do_cliente(cliente_id)
    _listas.apagar_se(lambda chave: isinstance(chave, tuple) and chave[2] == cliente_id)
    return _respostas.apagar_se(lambda chave: isinstance(chave, tuple) and chave[1] == cliente_id)


def _valor_provisao(valor: object) -> Decimal | None:
    """Reais, zero ou mais; None apaga a personalização. Outro → 422."""
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, int | float | Decimal):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=MSG_VALOR_INVALIDO
        )
    d = Decimal(str(valor))
    if not d.is_finite() or d < 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=MSG_VALOR_INVALIDO
        )
    return d


def _depois_de_gravar(ctx: ContextoConsolidado) -> Response:
    """Confirma antes de responder e apaga as respostas prontas do cliente: o front pede a
    tela de novo logo depois do 204 (a versão do cadastro já mudou a chave do cache)."""
    confirmar_agora(ctx.sessao)
    apagar_respostas_do_cliente(ctx.cliente_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(
    "/{tela}/cartoes/{cartao}/periodo",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses=RESPOSTAS_PROVISOES,
)
def gravar_periodo_provisoes(
    ctx: Annotated[ContextoConsolidado, Depends(exigir_provisoes)],
    tela: TelaUrl,
    cartao: CartaoUrl,
    corpo: MudancaPeriodoProvisoes,
) -> Response:
    """Grava o período da média das provisões para o cliente (e as unidades do filtro)."""
    if corpo.periodo not in provisoes.PERIODOS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=MSG_PERIODO_INVALIDO
        )
    provisoes.gravar_periodo(
        ctx.sessao.conn, ctx.cliente_id, ctx.usuario_id, ctx.unidades, corpo.periodo, date.today()
    )
    return _depois_de_gravar(ctx)


@router.put(
    "/{tela}/cartoes/{cartao}/grupos/{grupo}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses=RESPOSTAS_PROVISOES,
)
def gravar_grupo_provisao(
    ctx: Annotated[ContextoConsolidado, Depends(exigir_provisoes)],
    tela: TelaUrl,
    cartao: CartaoUrl,
    grupo: Annotated[str, CaminhoUrl(max_length=40, description="Id do grupo (ex.: folha).")],
    corpo: MudancaGrupoProvisao,
) -> Response:
    """Liga ou desliga um grupo de provisão e grava o valor dos próximos 30 dias (`null`
    volta ao sugerido), para o cliente (e as unidades do filtro)."""
    if grupo not in provisoes.POR_ID:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=MSG_GRUPO_INEXISTENTE)
    valor = _valor_provisao(corpo.valor)
    hoje = date.today()
    conn = ctx.sessao.conn
    anterior = provisoes.ler_escolhas(
        parametros_do_cliente(conn, ctx.cliente_id), ctx.unidades, hoje
    ).do_grupo(grupo)
    provisoes.gravar_grupo(
        conn,
        ctx.cliente_id,
        ctx.usuario_id,
        ctx.unidades,
        grupo,
        corpo.ligado,
        valor,
        anterior,
        hoje,
    )
    return _depois_de_gravar(ctx)
