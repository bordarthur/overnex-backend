"""Listas em páginas (app/telas/paineis/paginas.py) e o demo da Carteira — sem banco."""

import json
from collections import Counter
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.telas.paineis import carteira_demo, paginas
from app.telas.paineis import router as paineis
from app.telas.paineis.base import slug
from app.telas.paineis.contrato import (
    BuscaLista,
    CartaoLista,
    Celula,
    ColunaLista,
    FiltroLista,
    LinhaLista,
    OpcaoFiltro,
    OrdenacaoLista,
    PaginadaLista,
    PaginaLista,
)
from app.telas.visao_geral.contrato import Valor


def _linha(id_: str, nome: str, valor: float | None, cor: str, cidade: str = "") -> LinhaLista:
    return LinhaLista(
        id=id_,
        celulas=[
            Celula(valor=nome, ordem=nome),
            Celula(valor=Valor(valor=Decimal(valor or 0), unidade="brl"), ordem=valor),
            # sem `ordem`: só não ordena
            Celula(valor=cor),
        ],
        chaves={"cor": cor},
        busca=f"{nome} {cidade}".strip(),
    )


def _lista(por_pagina: int = 2) -> CartaoLista:
    return CartaoLista(
        id="lista",
        tipo="lista",
        largura=12,
        titulo="Lista",
        colunas=[
            ColunaLista(rotulo="Nome", ordenavel=True),
            ColunaLista(rotulo="Valor", ordenavel=True),
            ColunaLista(rotulo="Cor", ordenavel=False),
        ],
        linhas=[
            _linha("a", "Álvaro", 10, "azul", "Fortaleza"),
            _linha("b", "beatriz", 30, "verde", "Caucaia"),
            _linha("c", "Caio", None, "azul", "Fortaleza"),
            _linha("d", "Débora", 30, "azul", "Eusébio"),
            _linha("e", "Edu", 20, "verde", "Fortaleza"),
        ],
        ordenacao=OrdenacaoLista(coluna=1, direcao="desc"),
        paginada=PaginadaLista(por_pagina=por_pagina),
        busca=BuscaLista(rotulo="Buscar"),
        filtros=[
            FiltroLista(
                id="cor",
                rotulo="Cor",
                todos="Todas",
                opcoes=[
                    OpcaoFiltro(id="azul", rotulo="Azul"),
                    OpcaoFiltro(id="verde", rotulo="Verde"),
                ],
            )
        ],
        rotulo_total="pessoas",
        total=5,
    )


def _ids(p: PaginaLista) -> list[str]:
    return [x.id for x in p.linhas]


def test_primeira_pagina_na_ordenacao_e_sem_valor_no_fim() -> None:
    lista = _lista(por_pagina=10)
    # desc pelo valor; empate (b e d, 30) na ordem em que vieram; sem valor no fim
    assert _ids(paginas.pagina(lista)) == ["b", "d", "e", "a", "c"]
    # asc: o sem valor continua no fim, e o empate continua na ordem em que veio
    assert _ids(paginas.pagina(lista, direcao="asc")) == ["a", "e", "b", "d", "c"]


def test_ordem_pelo_texto_sem_caixa_e_sem_acento() -> None:
    lista = _lista(por_pagina=10)
    assert _ids(paginas.pagina(lista, ordem=0, direcao="asc")) == ["a", "b", "c", "d", "e"]
    assert _ids(paginas.pagina(lista, ordem=0)) == ["e", "d", "c", "b", "a"]


def test_paginas_e_alem_do_fim() -> None:
    lista = _lista()
    p1, p3, p4 = (paginas.pagina(lista, n) for n in (1, 3, 4))
    assert (_ids(p1), p1.total, p1.pagina, p1.por_pagina) == (["b", "d"], 5, 1, 2)
    assert _ids(p3) == ["c"]
    # além do fim: sem linhas, com o total
    assert (_ids(p4), p4.total, p4.pagina) == ([], 5, 4)


def test_busca_sem_caixa_sem_acento_na_cidade_tambem() -> None:
    lista = _lista(por_pagina=10)
    assert _ids(paginas.pagina(lista, busca="  ALVARO ")) == ["a"]
    assert _ids(paginas.pagina(lista, busca="eusebio")) == ["d"]
    p = paginas.pagina(lista, busca="fortal")
    assert (_ids(p), p.total) == (["e", "a", "c"], 3)
    assert paginas.pagina(lista, busca="ninguém").total == 0
    # busca vazia: tudo
    assert paginas.pagina(lista, busca="").total == 5


def test_filtros_juntos_com_a_busca() -> None:
    lista = _lista(por_pagina=10)
    p = paginas.pagina(lista, filtros=["cor:azul"])
    assert (_ids(p), p.total) == (["d", "a", "c"], 3)
    assert _ids(paginas.pagina(lista, busca="fortaleza", filtros=["cor:verde"])) == ["e"]
    # o mesmo filtro duas vezes: vale o último
    assert _ids(paginas.pagina(lista, filtros=["cor:azul", "cor:verde"])) == ["b", "e"]


@pytest.mark.parametrize(
    ("filtros", "detalhe"),
    [
        (["tamanho:p"], "Filtro desconhecido: tamanho."),
        (["cor:roxo"], "Filtro inválido."),
        (["azul"], "Filtro inválido."),
    ],
)
def test_filtro_errado_422(filtros: list[str], detalhe: str) -> None:
    with pytest.raises(HTTPException) as erro:
        paginas.pagina(_lista(), filtros=filtros)
    assert (erro.value.status_code, erro.value.detail) == (422, detalhe)


@pytest.mark.parametrize("ordem", [2, 3, -1])
def test_coluna_sem_ordem_422(ordem: int) -> None:
    with pytest.raises(HTTPException) as erro:
        paginas.pagina(_lista(), ordem=ordem)
    assert (erro.value.status_code, erro.value.detail) == (422, "Coluna sem ordem.")


def test_com_primeira_pagina() -> None:
    cartao = paginas.com_primeira_pagina(_lista())
    assert [x.id for x in cartao.linhas] == ["b", "d"]
    assert cartao.total == 5


# ---------- o demo da Carteira ----------


def test_demo_da_carteira_tem_os_clientes_dos_totais_da_matriz() -> None:
    lista = paineis._lista_demo("carteira", "clientes-segmento")
    assert lista is not None
    assert lista.segmento is not None
    assert len(lista.linhas) == lista.total == 2180
    assert len({x.id for x in lista.linhas}) == 2180
    assert Counter((x.chaves or {})["segmento"] for x in lista.linhas) == Counter(
        lista.segmento.totais
    )
    # os 24 do mockup estão lá; o maior continua o primeiro
    ids = {x.id for x in lista.linhas}
    assert {slug(b[0]) for b in carteira_demo.BASE} <= ids
    assert lista.linhas[0].celulas[0].valor == "Atacadão Nordeste"
    # sempre a mesma lista
    p = paginas.pagina(lista, 3, filtros=["segmento:risco"], ordem=4, direcao="desc")
    assert (p.total, len(p.linhas)) == (186, 50)


def test_demo_json_tem_a_primeira_pagina_da_lista_do_demo() -> None:
    """Mudou carteira_demo.py? `uv run python -m app.telas.paineis.carteira_demo`."""
    cartao = next(c for c in paineis.demo("carteira").cartoes if c.id == "clientes-segmento")
    assert isinstance(cartao, CartaoLista)
    lista = paineis._lista_demo("carteira", "clientes-segmento")
    assert lista is not None
    assert cartao == paginas.com_primeira_pagina(lista)
    bruto = json.loads(carteira_demo.ARQUIVO.read_text("utf-8"))
    (json_cartao,) = (c for c in bruto["cartoes"] if c["id"] == "clientes-segmento")
    assert json_cartao["paginada"] == {"porPagina": 50}
    assert "limite" not in json_cartao
    assert [f["id"] for f in json_cartao["filtros"]] == ["segmento", "vendedor"]
    assert json_cartao["filtros"][0]["opcoes"][0] == {"id": "camp", "rotulo": "Campeões"}
