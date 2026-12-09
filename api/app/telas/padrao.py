"""Peças comuns do padrão visual M3.8, espelho de src/contracts/padrao.ts do overnex-frontend.

O cartão pequeno do topo (`ItemVgx`, nos destaques e apoios dos painéis), a série do
minigráfico (`TendenciaVgx`), a barra de progresso (`ProgressoVgx`), a cascata do Caixa nos
próximos dias (`CaixaProximosDias`) e a base dos cartões grandes do padrão (`vd-*`, `rp-*`,
`vgx-*`). As peças que a Visão geral também usa moram em app.telas.visao_geral.contrato (para
não haver importação circular) e são reexportadas aqui.

Como no resto do contrato, tudo vem pronto: número, status, desvio, referência, textos e a
série do minigráfico. O front só formata e desenha. Sinal de menos nos textos: "−" (U+2212).
"""

from typing import Literal

from app.telas.contrato import Status
from app.telas.moldura import ModeloCamel
from app.telas.visao_geral.contrato import (
    CaixaProximosDias,
    CartaoPequeno,
    KpiVg,
    MarcaProgresso,
    NomesTendencia,
    ProgressoVgx,
    TendenciaVgx,
    TrechoProgresso,
)

__all__ = [
    "CaixaProximosDias",
    "CartaoPadraoBase",
    "CartaoPequeno",
    "ItemVgx",
    "KpiVg",
    "LarguraCartao",
    "MarcaProgresso",
    "NomesTendencia",
    "ProgressoVgx",
    "TendenciaVgx",
    "TrechoProgresso",
]

# colunas da grade de 12 que o cartão ocupa
LarguraCartao = Literal[4, 5, 6, 7, 8, 12]


class ItemVgx(CartaoPequeno):
    """Destaque ou apoio do topo do painel no padrão M3.8 (cartão pequeno com minigráfico de
    6 meses, ou item da linha de números). Sem `padrao`, o front desenha o formato antigo
    (`ItemValor`)."""

    # obrigatório (sem padrão): com response_model_exclude_defaults, um padrão sumiria do JSON
    padrao: Literal["vgx"]


class CartaoPadraoBase(ModeloCamel):
    """Campos comuns dos cartões grandes do padrão M3.8 (`vd-*`, `rp-*`). Diferente do
    `CartaoBase` antigo dos painéis: não tem `subtitulo`, `legenda` em lista, `chamada` nem
    `nota`; a `legenda` de cada cartão, quando existe, é um objeto com os nomes das séries."""

    id: str
    largura: LarguraCartao
    titulo: str
    # o "i" ao lado do título (3 a 5 frases para quem não é da área)
    explicacao_simples: str | None = None
    # a caixa que abre ao clicar no título
    explicacao: str | None = None
    # "Como o status é dado:", na caixa
    regra: str | None = None
    # tela do link "Ver painel →" na caixa
    tela_destino: str | None = None
    # só em cartão com regra; vira só o sinal no canto (sem filete)
    status: Status | None = None
