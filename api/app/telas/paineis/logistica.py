"""Painel Logística (LOG-01, só Distribuidora; mockup M3.2.0 05-logistica): entregas, prazo,
ocupação da frota, devoluções na entrega e custo logístico.

AINDA SEM DADO (04/12/2026): o DW não tem as tabelas que a tela exige (`f_entregas_`,
`d_rotas_`, `d_veiculos_`, `d_motorista_`), e a PJ não alimenta entregas. Por isso, por
enquanto, a tela de verdade sai vazia (sem cartões, KPIs nem filtros), só com o `aviso` que
explica a falta das entregas (o front mostra a tela vazia com ele, pelo `escopo` e o `aviso`
juntos), o catálogo a marca sem dado na Gestão e o painel inteiro existe só no demo
(VISAO_GERAL_DEMO, `demo/logistica.json`, cópia da fixture do front). Quando as tabelas
chegarem, a regra entra aqui, no padrão do Compras (`ler_dados` → `montar_conteudo`, função
pura).

O que a tela vai ter (do mockup; regras L-01 a L-05 e D-17 da ficha 6.4 do manual M3.1,
a confirmar com a LANN, ver TODO.md):

- **Período:** sem `mes`. Entregas, prazo, ocupação e devoluções nos últimos 30 dias até a
  carga; custos no último mês fechado da contabilidade (o `aviso` diz os dois).
- **Entrega** = pedido distinto; **viagem** = carga distinta.
- **No prazo:** entregue até o dia útil seguinte ao pedido (D+1, parâmetro da empresa).
- **Ocupação** = peso ÷ capacidade do veículo, com as faixas 60, 80 e 100% (acima de 100%:
  sobrecarga).
- **Farol das rotas:** pelo prazo, pela ocupação e pela devolução.
- **Custo logístico** = contas de veículos, fretes, seguro de carga, armazenagem e diária,
  mais a folha do setor Logística, sobre a receita.

Filtros da tela: `rota`, `veiculo`, `motorista` e `cidade` (opções dos dados; "Todas" ou
"Todos" por padrão) e, no cartão `quem-devolve`, `devolucao` (`rotas` ou `motoristas`).
A tela mostra nomes de motoristas e de clientes: exige dado nominal, como a Carteira.
"""

from collections.abc import Mapping
from datetime import date

from app.seguranca.acesso import ContextoConsolidado
from app.telas.moldura import UltimaCarga
from app.telas.paineis.base import Conteudo, Opcoes, escolher
from app.telas.paineis.contrato import Aviso, FiltroPainel, OpcaoFiltro
from app.telas.visao_geral.contrato import Trecho

# a chave do cartão "Onde mais volta": opções fixas, valem mesmo sem dado
FILTRO_DEVOLUCAO = Opcoes(
    FiltroPainel(
        id="devolucao",
        rotulo="Ver",
        opcoes=[
            OpcaoFiltro(id="rotas", rotulo="Rotas"),
            OpcaoFiltro(id="motoristas", rotulo="Motoristas"),
        ],
        padrao="rotas",
        cartao="quem-devolve",
    ),
    {"rotas": ("rotas",), "motoristas": ("motoristas",)},
)
# filtros cujas opções saem dos dados (sem dado, qualquer valor é inválido)
FILTROS_DOS_DADOS = ("rota", "veiculo", "motorista", "cidade")
# a tela vazia, no lugar do aviso dos 30 dias (que não explica por que não há nada)
MSG_SEM_ENTREGAS = (
    "Ainda sem dado de entregas nesta empresa. A Logística aparece quando a carga trouxer as "
    "entregas, as rotas e os veículos."
)


def montar(
    ctx: ContextoConsolidado,
    escolhido: date | None,
    carga: UltimaCarga,
    pedidos: Mapping[str, str | None],
    a_decidir: bool = False,
) -> Conteudo:
    """Sem as tabelas de entregas no DW: a tela sai vazia, só com o aviso de que faltam as
    entregas. A chave `devolucao` é conferida (opções fixas); os filtros dos dados não têm
    opção, e qualquer valor deles é 422."""
    escolher(FILTRO_DEVOLUCAO, pedidos.get("devolucao"))
    for id_filtro in FILTROS_DOS_DADOS:
        escolher(None, pedidos.get(id_filtro))
    return Conteudo(aviso=Aviso(tom="info", texto=[Trecho(texto=MSG_SEM_ENTREGAS)]))
