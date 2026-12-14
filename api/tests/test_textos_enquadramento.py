"""Textos que cabem no lugar em que o front os desenha (manual do padrão visual M3.8.2).

Confere os demos (cópias das fixtures do front, o retrato de cada tela): o rótulo e a linha
curta do topo, os títulos dos cartões, as legendas e as opções de filtro. No front, a linha
de números do topo não quebra (o que passa da largura vira "…"), a legenda não quebra no meio e
o rótulo do cartão pequeno tem de caber numa linha em 230 px. Os limites são em caracteres,
medidos para Poppins 15 px (rótulo) e 13,5 px (linha curta e legenda) e Saira 18 px (título).
"""

import json
from pathlib import Path
from typing import Any

import pytest

DEMOS = [
    *sorted(Path("app/telas/paineis/demo").glob("*.json")),
    Path("app/telas/visao_geral/demo.json"),
]

# ~8,3 px por caractere: 26 cabem nos 233 px úteis do cartão de 4 por linha em 1440 px
ROTULO_TOPO = 26
CURTO_TOPO = 34
LEGENDA = 22
OPCAO_FILTRO = 20
# título do cartão grande pela largura (colunas da grade de 12)
TITULO = {4: 34, 5: 34, 6: 48, 7: 48, 8: 48, 12: 72}


def _ref(item: dict[str, Any]) -> str:
    return str(item.get("curto") or item.get("contexto") or "")


def _curto(item: dict[str, Any]) -> str:
    delta = item.get("delta")
    if isinstance(delta, dict):
        delta = "−0,0%"
    return f"{delta or ''} {item.get('curto') or item.get('contexto') or ''}".strip()


def _topo(itens: Any, onde: str, saida: list[str], linha: bool) -> None:
    """Cartões pequenos e linha de números do topo da tela (e dos kpis das seções da Visão
    geral): o rótulo numa linha. Na linha de números (`linha`), desvio e referência não
    quebram (o que passa vira "…"); no cartão pequeno, cada um cabe numa linha."""
    for i, item in enumerate(itens or []):
        if not isinstance(item, dict):
            continue
        if len(item["rotulo"]) > ROTULO_TOPO:
            saida.append(f"{onde}[{i}]: rótulo {item['rotulo']!r}")
        delta = item.get("delta")
        # o desvio numérico o front formata ("−5%"): só o texto pronto é conferido
        delta_texto = delta if isinstance(delta, str) else ""
        partes = [_curto(item)] if linha else [delta_texto, _ref(item)]
        for texto in partes:
            if len(texto) > CURTO_TOPO:
                saida.append(f"{onde}[{i}]: linha curta {texto!r}")


def _achados(no: Any, onde: str, saida: list[str]) -> None:
    if isinstance(no, list):
        for i, v in enumerate(no):
            _achados(v, f"{onde}[{i}]", saida)
        return
    if not isinstance(no, dict):
        return
    if "largura" in no and "titulo" in no and isinstance(no.get("titulo"), str):
        limite = TITULO.get(int(no["largura"]), 72)
        if len(no["titulo"]) > limite:
            saida.append(f"{onde}: título {no['titulo']!r} (largura {no['largura']})")
        legenda = no.get("legenda")
        if isinstance(legenda, list):
            for item in legenda:
                if isinstance(item, dict) and len(item.get("nome", "")) > LEGENDA:
                    saida.append(f"{onde}: legenda {item['nome']!r}")
    for chave, valor in no.items():
        _achados(valor, f"{onde}.{chave}", saida)


@pytest.mark.parametrize("arquivo", DEMOS, ids=lambda p: p.stem)
def test_textos_cabem(arquivo: Path) -> None:
    dados = json.loads(arquivo.read_text("utf-8"))
    achados: list[str] = []
    _achados(dados, arquivo.stem, achados)
    if isinstance(dados, dict):
        for chave in ("destaques", "apoios", "kpis"):
            _topo(dados.get(chave), chave, achados, linha=chave == "apoios")
        for secao in dados.get("secoes") or []:
            _topo(secao.get("kpis"), f"secao {secao['id']}", achados, linha=False)
        for f in dados.get("filtros") or []:
            for o in f.get("opcoes") or []:
                if len(o["rotulo"]) > OPCAO_FILTRO:
                    achados.append(f"filtro {f['id']}: opção {o['rotulo']!r}")
    assert not achados, "\n".join(achados)
