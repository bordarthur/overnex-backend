"""A lista "Clientes por segmento" da Carteira no demo (VISAO_GERAL_DEMO): os 2.180 clientes
fictícios por trás dos totais da Matriz RFV do mockup, para a rota de linhas paginar.

Os 24 clientes do mockup (BASE) e, até os totais de cada segmento (`segmento.totais` do
cartão em demo/carteira.json), clientes gerados com sorteio de semente fixa: a lista é
sempre a mesma. O cartão do demo/carteira.json traz a primeira página desta lista (o teste
confere); mudou a geração, gere o JSON de novo (`uv run python -m
app.telas.paineis.carteira_demo`).
"""

import json
import math
import random
from decimal import Decimal
from functools import cache
from pathlib import Path

from app.telas.paineis.base import slug
from app.telas.paineis.carteira import (
    FILTRO_SEGMENTO,
    POR_ID,
    POR_PAGINA,
    SEGMENTOS,
    _ciclo_texto,
    _dias,
    _status_atraso,
)
from app.telas.paineis.contrato import (
    CartaoLista,
    Celula,
    FiltroLista,
    LinhaLista,
    OpcaoFiltro,
    PaginadaLista,
)
from app.telas.paineis.formato import brl, cru, pct
from app.telas.paineis.paginas import com_primeira_pagina

ARQUIVO = Path(__file__).with_name("demo") / "carteira.json"
CARTAO = "clientes-segmento"
SEMENTE = 2180

VENDEDORES = ("Ana", "Bruno", "Carla", "Diego", "Elisa", "Fábio")

# (nome, cidade, segmento, vendas 12 meses, margem %, dias sem comprar, ciclo ou None,
# vendedor): os do mockup
BASE: tuple[tuple[str, str, str, int, str, int, int | None, str], ...] = (
    ("Atacadão Nordeste", "Fortaleza", "camp", 2388000, "29.3", 2, 4, "Ana"),
    ("Mercantil Aurora", "Eusébio", "nao", 1683000, "32.1", 41, 7, "Diego"),
    ("Rede Bom Preço Sul", "Caucaia", "risco", 1283000, "30.8", 38, 10, "Fábio"),
    ("Churrascaria Gaúcha", "Fortaleza", "camp", 1210000, "26.8", 2, 3, "Carla"),
    ("Distribuidora Vale Verde", "Caucaia", "camp", 1133000, "31.1", 3, 5, "Bruno"),
    ("Supermercado Primavera", "Fortaleza", "risco", 1044000, "35.8", 33, 9, "Bruno"),
    ("Frigorífico do Porto", "Maracanaú", "leal", 1001000, "27.9", 8, 6, "Carla"),
    ("Atacado Litoral", "Fortaleza", "nao", 992000, "32.9", 35, 8, "Diego"),
    ("Supermercado Ideal", "Eusébio", "camp", 905000, "30.2", 1, 4, "Carla"),
    ("Rede Vitória", "Fortaleza", "leal", 874000, "31.8", 7, 6, "Ana"),
    ("Empório Central", "Fortaleza", "aten", 712000, "33.6", 32, 12, "Elisa"),
    ("Rede Mais Sabor", "Aquiraz", "aten", 645000, "34.0", 30, 11, "Ana"),
    ("Comercial Serra Azul", "Maracanaú", "risco", 598000, "31.4", 31, 14, "Diego"),
    ("Restaurante Mar Aberto", "Fortaleza", "leal", 552000, "38.2", 6, 7, "Fábio"),
    ("Super Econômico", "Maracanaú", "pot", 455000, "32.6", 11, 8, "Ana"),
    ("Hotel Beira-Mar", "Fortaleza", "pot", 412000, "39.1", 9, 10, "Fábio"),
    ("Peixaria Mucuripe", "Fortaleza", "risco", 377000, "40.2", 29, 7, "Fábio"),
    ("Açougue Central", "Horizonte", "aten", 336000, "30.5", 24, 9, "Diego"),
    ("Mercadinho Bom Jesus", "Maranguape", "pot", 288000, "35.2", 10, 12, "Bruno"),
    ("Padaria Trigo Fino", "Pacatuba", "hib", 214000, "36.5", 63, 15, "Elisa"),
    ("Mercado São Jorge", "Fortaleza", "perd", 188000, "33.0", 97, 20, "Diego"),
    ("Lanchonete Ponto Certo", "Aquiraz", "hib", 98000, "36.9", 72, 21, "Diego"),
    ("Cantina da Vila", "Caucaia", "novo", 96000, "37.4", 5, None, "Elisa"),
    ("Mercearia Dois Irmãos", "Pacatuba", "novo", 64000, "34.4", 12, None, "Bruno"),
)

TIPOS = (
    "Mercadinho",
    "Supermercado",
    "Mercearia",
    "Padaria",
    "Restaurante",
    "Lanchonete",
    "Açougue",
    "Atacado",
    "Empório",
    "Comercial",
    "Distribuidora",
    "Hotel",
    "Pousada",
    "Cantina",
    "Peixaria",
    "Frigorífico",
    "Hortifruti",
    "Conveniência",
    "Pizzaria",
    "Churrascaria",
)
NOMES = (
    "Boa Vista",
    "Santa Luzia",
    "São José",
    "Nova Era",
    "Bom Sucesso",
    "Estrela",
    "Popular",
    "Sol Nascente",
    "Três Marias",
    "Iracema",
    "Aldeota",
    "Messejana",
    "Parangaba",
    "Jangada",
    "Cocó",
    "Benfica",
    "Montese",
    "Fátima",
    "Bela Vista",
    "Primor",
    "Recanto",
    "Ponte Velha",
    "Dona Maria",
    "Seu João",
    "Ouro Verde",
    "Brisa",
    "Farol",
    "Pirambu",
    "Cristal",
    "Esperança",
)
SUFIXOS = ("", " II", " Express", " da Família")
CIDADES = (
    "Fortaleza",
    "Fortaleza",
    "Fortaleza",
    "Caucaia",
    "Maracanaú",
    "Eusébio",
    "Aquiraz",
    "Maranguape",
    "Pacatuba",
    "Horizonte",
    "Itaitinga",
    "Pacajus",
)
# por segmento: vendas 12 meses (de, até), dias sem comprar (de, até) e ciclo (de, até; None:
# menos de 3 compras)
PERFIS: dict[str, tuple[tuple[int, int], tuple[int, int], tuple[int, int] | None]] = {
    "camp": ((120_000, 880_000), (0, 5), (3, 6)),
    "leal": ((60_000, 840_000), (3, 12), (5, 9)),
    "pot": ((30_000, 400_000), (5, 15), (7, 14)),
    "novo": ((5_000, 90_000), (2, 25), None),
    "aten": ((20_000, 300_000), (18, 40), (9, 15)),
    "risco": ((30_000, 480_000), (25, 60), (7, 16)),
    "nao": ((80_000, 880_000), (30, 60), (6, 10)),
    "hib": ((5_000, 200_000), (60, 120), (12, 25)),
    "perd": ((2_000, 180_000), (91, 300), (15, 30)),
}


def _linha(
    nome: str,
    cidade: str,
    segmento: str,
    valor: int,
    margem: Decimal,
    dias: int,
    ciclo: int | None,
    vendedor: str,
) -> LinhaLista:
    s = POR_ID[segmento]
    atraso = Decimal(dias) / Decimal(ciclo) if ciclo else None
    return LinhaLista(
        id=slug(nome),
        celulas=[
            Celula(valor=nome, sub=cidade, ordem=nome),
            Celula(valor=s.nome, amostra=s.estilo, ordem=float(SEGMENTOS.index(s))),
            Celula(valor=brl(Decimal(valor)), ordem=float(valor)),
            Celula(valor=pct(margem), ordem=cru(margem)),
            Celula(
                valor=_dias(dias),
                sub=f"ciclo de {_ciclo_texto(Decimal(ciclo))}" if ciclo else "menos de 3 compras",
                fundo=_status_atraso(atraso),
                ordem=float(dias),
            ),
            Celula(valor=s.curta, ordem=s.curta),
            Celula(valor=vendedor, ordem=vendedor),
        ],
        chaves={"segmento": s.id, "vendedor": slug(vendedor)},
        busca=f"{nome} {cidade}",
    )


def _nomes(sorteio: random.Random) -> list[str]:
    """Todos os nomes gerados, embaralhados, sem os do mockup."""
    usados = {b[0] for b in BASE}
    nomes = [f"{t} {n}{s}" for s in SUFIXOS for t in TIPOS for n in NOMES]
    sorteio.shuffle(nomes)
    return [n for n in nomes if n not in usados]


@cache
def linhas_demo(totais: tuple[tuple[str, int], ...]) -> tuple[LinhaLista, ...]:
    """Os clientes do demo, da maior venda para a menor; `totais`: quantos por segmento."""
    sorteio = random.Random(SEMENTE)  # noqa: S311 (dado fictício, semente fixa)
    nomes = iter(_nomes(sorteio))
    brutas: list[tuple[str, str, str, int, Decimal, int, int | None, str]] = [
        (n, c, s, v, Decimal(m), d, ci, ve) for n, c, s, v, m, d, ci, ve in BASE
    ]
    da_base = {s: sum(1 for b in BASE if b[2] == s) for s, _ in totais}
    for segmento, total in totais:
        (vmin, vmax), (dmin, dmax), ciclos = PERFIS[segmento]
        for _ in range(total - da_base[segmento]):
            # vendas espalhadas em escala log (muitos pequenos, poucos grandes)
            valor = math.exp(sorteio.uniform(math.log(vmin), math.log(vmax)))
            brutas.append(
                (
                    next(nomes),
                    sorteio.choice(CIDADES),
                    segmento,
                    round(valor / 1000) * 1000,
                    Decimal(sorteio.randint(240, 410)) / 10,
                    sorteio.randint(dmin, dmax),
                    sorteio.randint(*ciclos) if ciclos else None,
                    sorteio.choice(VENDEDORES),
                )
            )
    brutas.sort(key=lambda b: (-b[3], b[0]))
    return tuple(_linha(*b) for b in brutas)


FILTRO_VENDEDOR = FiltroLista(
    id="vendedor",
    rotulo="Vendedor",
    todos="Todos os vendedores",
    opcoes=[OpcaoFiltro(id=slug(v), rotulo=v) for v in VENDEDORES],
)


def completa(cartao: CartaoLista) -> CartaoLista:
    """O cartão do demo com todos os clientes (a rota de linhas pagina este)."""
    totais = tuple(
        (s.id, (cartao.segmento.totais if cartao.segmento else {}).get(s.id, 0)) for s in SEGMENTOS
    )
    return cartao.model_copy(
        update={
            "linhas": list(linhas_demo(totais)),
            "filtros": [FILTRO_SEGMENTO, FILTRO_VENDEDOR],
            "paginada": PaginadaLista(por_pagina=POR_PAGINA),
            "limite": None,
        }
    )


def gerar_json() -> None:
    """Grava no demo/carteira.json o cartão com a primeira página desta lista."""
    dados = json.loads(ARQUIVO.read_text("utf-8"))
    for i, bruto in enumerate(dados["cartoes"]):
        if bruto["id"] == CARTAO:
            cartao = com_primeira_pagina(completa(CartaoLista.model_validate(bruto)))
            dados["cartoes"][i] = cartao.model_dump(
                mode="json", by_alias=True, exclude_defaults=True
            )
    texto = json.dumps(dados, ensure_ascii=False, indent=2) + "\n"
    ARQUIVO.write_text(texto, "utf-8", newline="\n")


if __name__ == "__main__":
    gerar_json()
