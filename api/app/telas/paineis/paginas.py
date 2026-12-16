"""Listas em páginas (`CartaoLista.paginada`): a busca, os filtros, a ordem e o corte da
página, sobre a lista inteira que a tela monta. Funções puras; a rota fica em router.py
(GET /api/telas/{tela}/cartoes/{id}/linhas).

- **Busca:** o texto pedido, sem caixa, sem acento e sem espaços nas pontas, dentro do
  `busca` da linha (o mesmo texto em que o front procurava).
- **Filtros:** `id:valor`, um por filtro escolhido, pelo `chaves` das linhas; `id` que a
  lista não tem → 422 "Filtro desconhecido: {id}."; valor fora das opções ou sem os dois
  pontos → 422 "Filtro inválido.".
- **Ordem:** pelo `ordem` das células da coluna (texto sem caixa e sem acento); a célula
  sem ele vai para o fim, nos dois sentidos (coluna sem nenhum `ordem`: pelo número do
  valor ou pelo texto, como o front). Empate fica na ordem em que a tela montou.
  Coluna fora da lista ou não ordenável → 422 "Coluna sem ordem.".
- **Página:** a partir de 1; além do fim, sem linhas e com o `total`.
"""

import unicodedata
from collections.abc import Sequence
from typing import Literal

from fastapi import HTTPException, status

from app.seguranca.acesso import MSG_FILTRO_INVALIDO
from app.telas.paineis.contrato import CartaoLista, Celula, LinhaLista, PaginaLista
from app.telas.visao_geral.contrato import Valor

MSG_SEM_ORDEM = "Coluna sem ordem."
MSG_FILTRO_DESCONHECIDO = "Filtro desconhecido: {id}."

Direcao = Literal["asc", "desc"]


def _erro(detalhe: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detalhe)


def normalizar(texto: str) -> str:
    """ "  Atacadão " → "atacadao": sem caixa, sem acento e sem espaços nas pontas."""
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )
    return sem_acento.casefold().strip()


def ler_filtros(pedidos: Sequence[str], lista: CartaoLista) -> dict[str, str]:
    """`["segmento:risco", "vendedor:ana"]` → `{"segmento": "risco", "vendedor": "ana"}`,
    conferido contra os `filtros` da lista. O mesmo id duas vezes: vale o último."""
    por_id = {f.id: {o.id for o in f.opcoes} for f in lista.filtros or []}
    escolhidos: dict[str, str] = {}
    for pedido in pedidos:
        id_filtro, dois_pontos, valor = pedido.partition(":")
        if not dois_pontos:
            raise _erro(MSG_FILTRO_INVALIDO)
        opcoes = por_id.get(id_filtro)
        if opcoes is None:
            raise _erro(MSG_FILTRO_DESCONHECIDO.format(id=id_filtro))
        if valor not in opcoes:
            raise _erro(MSG_FILTRO_INVALIDO)
        escolhidos[id_filtro] = valor
    return escolhidos


def coluna_da_ordem(lista: CartaoLista, ordem: int | None) -> int | None:
    """A coluna pedida (ou a da `ordenacao`), conferida: tem de existir e ser ordenável."""
    if ordem is None:
        return lista.ordenacao.coluna if lista.ordenacao else None
    if not 0 <= ordem < len(lista.colunas) or lista.colunas[ordem].ordenavel is False:
        raise _erro(MSG_SEM_ORDEM)
    return ordem


def _chave(celula: Celula, so_ordem: bool) -> float | str | None:
    """O que ordena a célula: o `ordem`; com `so_ordem` falso (nenhuma célula da coluna o
    traz), o número do valor ou o texto, como o front fazia."""
    bruto = celula.ordem
    if bruto is None and not so_ordem:
        v = celula.valor
        if isinstance(v, str):
            bruto = v
        elif isinstance(v, Valor):
            bruto = float(v.valor)
    if isinstance(bruto, str):
        return normalizar(bruto)
    return bruto


def ordenar(linhas: Sequence[LinhaLista], coluna: int, direcao: Direcao) -> list[LinhaLista]:
    """Pela célula da coluna; sem o que ordenar, no fim. Estável: o empate fica como veio."""
    celulas = [x.celulas[coluna] if coluna < len(x.celulas) else None for x in linhas]
    so_ordem = any(c is not None and c.ordem is not None for c in celulas)
    com: list[tuple[float | str, LinhaLista]] = []
    sem: list[LinhaLista] = []
    for linha, celula in zip(linhas, celulas, strict=True):
        k = None if celula is None else _chave(celula, so_ordem)
        if k is None:
            sem.append(linha)
        else:
            com.append((k, linha))
    # número antes de texto, se a coluna misturar (não deveria)
    com.sort(key=lambda x: (isinstance(x[0], str), x[0]), reverse=direcao == "desc")
    return [linha for _, linha in com] + sem


def filtrar(
    linhas: Sequence[LinhaLista], busca: str | None, filtros: dict[str, str]
) -> list[LinhaLista]:
    termo = normalizar(busca or "")
    return [
        linha
        for linha in linhas
        if (not termo or termo in normalizar(linha.busca or ""))
        and all((linha.chaves or {}).get(k) == v for k, v in filtros.items())
    ]


def pagina(
    lista: CartaoLista,
    numero: int = 1,
    *,
    busca: str | None = None,
    ordem: int | None = None,
    direcao: Direcao | None = None,
    filtros: Sequence[str] = (),
) -> PaginaLista:
    """Uma página da lista inteira (`lista.linhas` com todas as linhas, na ordem da tela).
    `lista.paginada` diz quantas por página."""
    if lista.paginada is None:
        raise ValueError(f"A lista {lista.id} não tem páginas.")
    por_pagina = lista.paginada.por_pagina
    escolhidos = ler_filtros(filtros, lista)
    coluna = coluna_da_ordem(lista, ordem)
    linhas = filtrar(lista.linhas, busca, escolhidos)
    if coluna is not None:
        sentido: Direcao = direcao or (lista.ordenacao.direcao if lista.ordenacao else "asc")
        linhas = ordenar(linhas, coluna, sentido)
    inicio = (numero - 1) * por_pagina
    return PaginaLista(
        linhas=linhas[inicio : inicio + por_pagina],
        total=len(linhas),
        pagina=numero,
        por_pagina=por_pagina,
    )


def com_primeira_pagina(lista: CartaoLista) -> CartaoLista:
    """O cartão como vai na tela: só a primeira página, na `ordenacao` e sem filtro."""
    return lista.model_copy(update={"linhas": pagina(lista).linhas})
