"""Painel Compra × preço (CMP-02): as regras e a rota — sem banco."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.db import Sessao, get_sessao
from app.main import create_app
from app.seguranca.auth import UsuarioToken
from app.telas import preleitura
from app.telas.moldura import Cliente, UltimaCarga
from app.telas.paineis import compra_preco
from app.telas.paineis import router as paineis
from app.telas.paineis.compra_preco import (
    CompraMes,
    DadosPreco,
    Devolucao,
    Mensal,
    cartao_preco_custo,
    cesta,
    compras_por_item,
    destaques,
    filtro_recorte,
    fornecedores,
    itens,
    montar_conteudo,
    tabela_devolucoes,
    tabela_margem_alvo,
)
from app.telas.paineis.contrato import CartaoGraficos, CartaoLista, CartaoTabela, PainelPayload
from app.telas.preleitura import Inicio
from app.telas.visao_geral.vendas import mes_menos

D = Decimal
REF = date(2026, 10, 12)
ATUAL = REF.replace(day=1)
MESES = [mes_menos(ATUAL, k) for k in range(12, -1, -1)]


def _texto(trechos: Any) -> str:
    return "".join(t.texto for t in trechos or [])


def _serie(
    qtd: int, preco0: str, preco1: str, custo0: str, custo1: str, desde: int = 0
) -> dict[date, Mensal]:
    """Preço e custo por kg andando em linha reta do primeiro ao último mês."""
    p0, p1, c0, c1 = D(preco0), D(preco1), D(custo0), D(custo1)
    saida = {}
    for k, m in enumerate(MESES):
        if k < desde:
            continue
        f = D(k) / 12
        preco, custo = p0 + (p1 - p0) * f, c0 + (c1 - c0) * f
        saida[m] = Mensal(valor=preco * qtd, custo=custo * qtd, quantidade=D(qtd))
    return saida


def dados() -> DadosPreco:
    """A carne (custo +13,3%, preço +6%), o frango (custo +5%, preço +6,7%) e o queijo, novo
    desde o 3º mês (fora da cesta)."""
    compras = []
    for k, m in enumerate(MESES):
        f = D(k) / 12
        compras.append(CompraMes("F1", "carne", m, (30 + 4 * f) * 1000, D(1000)))
        compras.append(CompraMes("F2", "frango", m, (10 + D("0.5") * f) * 2000, D(2000)))
    return DadosPreco(
        ref=REF,
        itens={
            "carne": ("Contrafilé", "BOVINOS"),
            "frango": ("Peito de frango", "AVES"),
            "queijo": ("Queijo coalho", "LATICINIOS"),
        },
        familias={"carne": "TRASEIRO", "frango": "AVES"},
        vendas={
            "carne": _serie(1000, "40", "42.4", "30", "34"),
            "frango": _serie(2000, "15", "16", "10", "10.5"),
            "queijo": _serie(100, "30", "30", "20", "20", desde=3),
        },
        venda3={"carne": D(120_000), "frango": D(90_000), "queijo": D(9_000)},
        compras=compras,
        nomes={"F1": "Frigorífico Boi Bom", "F2": "Avícola Sertão"},
        devolucoes=[
            Devolucao("carne", "AVARIA NO TRANSPORTE", D(6_000), D(150)),
            Devolucao("carne", "PEDIDO ERRADO", D(1_000), D(25)),
            Devolucao("frango", "VALIDADE CURTA", D(900), D(60)),
            Devolucao(None, None, D(100), D(0)),
        ],
    )


# ---------- a regra ----------


def test_cesta_com_as_quantidades_do_primeiro_mes_e_sem_o_item_novo() -> None:
    d = dados()
    preco, custo = cesta(d, list(d.vendas), ATUAL) or (D(0), D(0))
    # (1000 × 42,4 + 2000 × 16) ÷ (1000 × 40 + 2000 × 15) − 1; o queijo não estava no 1º mês
    assert preco == pytest.approx((D(42_400) + D(32_000)) / D(70_000) * 100 - 100)
    assert custo == pytest.approx((D(34_000) + D(21_000)) / D(50_000) * 100 - 100)


def test_itens_do_que_mais_perdeu_em_reais() -> None:
    lista = itens(dados())
    # o queijo não foi vendido no primeiro mês: fora da lista
    assert [i.codigo for i in lista] == ["carne", "frango"]
    carne = lista[0]
    assert carne.alta_custo == pytest.approx(D(4) / 30 * 100)
    assert carne.alta_preco == pytest.approx(D(6))
    # margem de 25% para 19,8%, sobre a venda média dos 3 meses fechados
    assert carne.margem_antes == 25
    assert carne.margem_hoje == pytest.approx((D("42.4") - 34) / D("42.4") * 100)
    assert carne.efeito < 0
    assert carne.curva_a


def test_seletor_com_as_secoes_e_os_itens() -> None:
    d = dados()
    lista = itens(d)
    filtro = filtro_recorte(d, lista).filtro
    assert (filtro.id, filtro.cartao, filtro.padrao) == ("recorte", "preco-custo", "todas")
    assert [(o.id, o.grupo) for o in filtro.opcoes] == [
        ("todas", "secao"),
        ("bovinos", "secao"),
        ("aves", "secao"),
        ("laticinios", "secao"),
        ("carne", "item"),
        ("frango", "item"),
        # novo desde o 3º mês: fora da lista, mas no seletor
        ("queijo", "item"),
    ]
    carne = filtro.opcoes[4]
    assert (carne.rotulo, carne.sub, carne.curva_a) == ("Contrafilé", "Bovinos · Traseiro", True)
    # sem família no cadastro, ou com a família igual à seção, só a seção
    assert [o.sub for o in filtro.opcoes[5:]] == ["Aves", "Laticinios"]
    assert filtro.seletor is not None
    assert filtro.seletor.curva_a is not None
    # os números da chave contam as opções do seletor
    assert (filtro.seletor.curva_a.itens, filtro.seletor.curva_a.total) == (2, 3)
    with pytest.raises(HTTPException):
        montar_conteudo(d, {"recorte": "nao-existe"})


def test_preco_custo_em_variacao_ou_em_reais() -> None:
    d = dados()
    lista = itens(d)
    compras = compras_por_item(d)
    todas = cartao_preco_custo(d, lista, "todas", compras)
    assert isinstance(todas, CartaoGraficos)
    g = todas.graficos[0].grafico
    assert (g.tipo, g.modo, g.sufixo) == ("preco-custo", "variacao", None)  # type: ignore[union-attr]
    assert len(g.pontos) == 13  # type: ignore[union-attr]
    assert g.pontos[0].preco == 0  # type: ignore[union-attr]
    assert g.pontos[-1].parcial  # type: ignore[union-attr]
    assert todas.subtitulo is not None
    assert todas.subtitulo.startswith("Todas as seções · ")
    # padrão M3.8: a leitura no rodapé (a ideia principal em destaque), sem chamada
    assert todas.chamada is None
    # custo +10,0% e preço +6,3% na cesta: repasse de 63%, atenção
    assert (todas.cabecalho, todas.status) == ("vgx", "atencao")
    assert todas.rodape is not None
    assert [t.destaque for t in todas.rodape][:2] == [True, False]
    assert "Bovinos é onde o custo mais passou do preço: custo +13,3%, preço +6,0%." in _texto(
        todas.rodape
    )
    assert [x.nome for x in todas.legenda or []][2] == "Custo não repassado"
    item = cartao_preco_custo(d, lista, "carne", compras)
    assert isinstance(item, CartaoGraficos)
    gi = item.graficos[0].grafico
    assert (gi.modo, gi.sufixo, gi.pontos[-1].preco) == ("reais", "por kg", D("42.40"))  # type: ignore[union-attr]
    assert [x.marca for x in item.legenda or []][2] == "area-margem"
    assert item.subtitulo == "Contrafilé · Bovinos · em reais por kg"
    assert _texto(item.rodape).endswith(
        "Principal fornecedor: Frigorífico Boi Bom, R$ 386 mil em 12 meses."
    )
    assert item.explicacao is not None
    assert item.explicacao != todas.explicacao


def test_fornecedores_pelo_repasse() -> None:
    d = dados()
    forn = {f.codigo: f for f in fornecedores(d, compras_por_item(d))}
    # carne: custo de compra dos 2 primeiros meses contra os 2 últimos; repassou menos de 55%
    assert forn["F1"].status == "critico"
    assert forn["F2"].status == "saudavel"
    assert forn["F1"].quantidade == 12_000


def test_lista_de_itens_abre_com_os_fornecedores() -> None:
    conteudo = montar_conteudo(dados(), {})
    lista = next(c for c in conteudo.cartoes if c.id == "itens")
    assert isinstance(lista, CartaoLista)
    carne = lista.linhas[0]
    assert carne.chaves == {"secao": "bovinos", "curva": "a"}
    # o motivo do alerta embaixo do nome
    assert carne.celulas[0].sub == "Bovinos · custo subiu mais que o preço"
    assert carne.celulas[1].tom == "critico"
    # o frango: o preço subiu mais que o custo e a margem não caiu
    assert lista.linhas[1].celulas[0].sub == "Aves · curva A"
    assert carne.abre is not None
    assert carne.abre.blocos is not None
    (fornecedor,) = carne.abre.blocos[0].linhas
    assert fornecedor.rotulo == "Frigorífico Boi Bom"
    assert fornecedor.tom == "critico"
    assert _texto(carne.abre.acao).startswith("Levar ao Frigorífico Boi Bom: ")
    assert [n.rotulo for n in carne.abre.numeros or []] == [
        "Margem",
        "Efeito na margem, por mês",
        "Para voltar a 25,0%",
    ]


def test_margem_alvo_pela_media_de_12_meses() -> None:
    d = dados()
    cartao = tabela_margem_alvo(d, itens(d))
    assert isinstance(cartao, CartaoTabela)
    bovinos = cartao.linhas[0]
    assert bovinos.celulas[0].valor == "Bovinos"
    assert bovinos.celulas[1].tom == "critico"
    # sem fundo na linha: o status do cartão é o sinal no canto
    assert bovinos.status is None
    assert cartao.status == "critico"
    assert _texto(cartao.rodape).startswith("Bovinos: ")
    assert " p.p. abaixo do alvo. Dá +" in _texto(cartao.rodape)
    assert cartao.limite == 10


def test_devolucoes_por_produto_contra_a_venda() -> None:
    d = dados()
    cartao = tabela_devolucoes(d, d.devolucoes or [], compras_por_item(d))
    assert isinstance(cartao, CartaoTabela)
    carne = cartao.linhas[0]
    # 7 mil de 120 mil vendidos = 5,8%: vermelho no número, sem fundo; o motivo de maior valor
    # embaixo do nome e o fornecedor na coluna que some no celular
    assert (carne.celulas[2].tom, carne.celulas[2].fundo) == ("critico", None)
    assert carne.celulas[0].sub == "Bovinos · avaria no transporte"
    assert carne.celulas[3].valor == "Frigorífico Boi Bom"
    assert cartao.status == "critico"
    assert cartao.chamada is None
    assert cartao.limite == 10
    assert _texto(cartao.rodape).startswith("Contrafilé volta 5,8% do que vende.")
    assert "Leve ao Frigorífico Boi Bom" in _texto(cartao.rodape)


def test_painel_inteiro() -> None:
    conteudo = montar_conteudo(dados(), {"recorte": "aves"})
    assert [c.id for c in conteudo.cartoes] == [
        "preco-custo",
        "itens",
        "fornecedores",
        "margem-alvo",
        "devolucoes-produto",
    ]
    # sem o "Devoluções por motivo", a tabela ocupa a fileira inteira
    assert [c.largura for c in conteudo.cartoes] == [12, 12, 7, 5, 12]
    assert conteudo.kpis == []
    assert [k.rotulo for k in conteudo.destaques] == [
        "Margem bruta",
        "Custo em 12 meses",
        "Preço em 12 meses",
        "Itens perdendo margem",
    ]
    assert conteudo.cartoes[0].subtitulo is not None
    assert conteudo.cartoes[0].subtitulo.startswith("Aves · ")


def test_destaques_do_topo_no_padrao() -> None:
    d = dados()
    margem, custo, preco, perderam = destaques(d, itens(d))
    assert {x.padrao for x in (margem, custo, preco, perderam)} == {"vgx"}
    # margem de out-26 contra a média dos 12 meses fechados, com o minigráfico de 6 meses
    assert margem.tendencia is not None
    assert len(margem.tendencia.rotulos) == 6
    assert margem.status in ("atencao", "critico")
    assert margem.delta_ruim is True
    assert isinstance(margem.delta, str)
    assert margem.delta.startswith("−")
    assert margem.delta.endswith(" p.p.")
    assert margem.regra is not None
    # a alta do custo é neutra; o preço leva o repasse
    assert (custo.status, custo.regra) == (None, None)
    assert custo.curto == "mesma cesta; bovinos +13,3%"
    assert preco.status == "atencao"
    assert preco.curto is not None
    assert preco.curto.startswith("repassou ")
    assert preco.tendencia is not None
    assert preco.tendencia.referencia is not None
    assert perderam.status == "critico"
    assert perderam.curto is not None
    assert perderam.curto.endswith(" a menos por mês")


def test_textos_cabem_no_padrao() -> None:
    # padrão M3.8.2: rótulo do topo até 24, linha curta até 34, título pela largura, colunas
    # até 16, legenda até 22, sem chamada e com o cabeçalho do padrão e a explicação
    for recorte in ("todas", "bovinos", "carne", "queijo"):
        conteudo = montar_conteudo(dados(), {"recorte": recorte})
        for x in conteudo.destaques:
            assert len(x.rotulo) <= 24, x.rotulo
            linha = " ".join(t for t in (x.delta, x.curto) if isinstance(t, str))
            assert len(linha) <= 34, linha
            assert x.explicacao
        for c in conteudo.cartoes:
            limite = 34 if c.largura <= 5 else 48 if c.largura <= 8 else 72
            assert len(c.titulo) <= limite, c.titulo
            assert c.subtitulo is None or len(c.subtitulo) <= 90, c.subtitulo
            assert (c.cabecalho, c.chamada) == ("vgx", None), c.id
            assert c.explicacao, c.id
            assert all(len(x.nome) <= 22 for x in c.legenda or []), c.id
            for coluna in getattr(c, "colunas", None) or []:
                assert len(coluna.rotulo) <= 16, coluna.rotulo
            assert "-" not in _texto(getattr(c, "rodape", None)).replace("margem-alvo", "")


def test_sem_devolucoes_sem_a_tabela() -> None:
    d = dados()
    d.devolucoes = None
    ids = [c.id for c in montar_conteudo(d, {}).cartoes]
    assert ids == ["preco-custo", "itens", "fornecedores", "margem-alvo"]


# ---------- o item sem base para os 12 meses ----------


def _com(codigo: str, serie: dict[date, Mensal]) -> DadosPreco:
    """Os dados com mais um item: o acém, da família do dianteiro."""
    d = dados()
    d.itens = {**d.itens, codigo: ("Acém", "BOVINOS")}
    d.familias = {**d.familias, codigo: "DIANTEIRO"}
    d.vendas = {**d.vendas, codigo: serie}
    return d


def _so_em(*meses: date) -> dict[date, Mensal]:
    return {m: Mensal(valor=D(2500), custo=D(2000), quantidade=D(100)) for m in meses}


def _preco_custo(d: DadosPreco, recorte: str) -> CartaoGraficos:
    cartao = montar_conteudo(d, {"recorte": recorte}).cartoes[0]
    assert isinstance(cartao, CartaoGraficos)
    assert cartao.id == "preco-custo"
    return cartao


@pytest.mark.parametrize(
    ("meses", "leitura"),
    [
        (
            MESES[5:],
            " Sem preço de venda em outubro de 2025. O gráfico mostra os meses com venda, "
            "de março de 2026 a outubro de 2026; no último, a margem foi de 20,0%.",
        ),
        (
            MESES[:9],
            " Sem preço de venda em outubro de 2026. O gráfico mostra os meses com venda, "
            "de outubro de 2025 a junho de 2026; no último, a margem foi de 20,0%.",
        ),
        (
            MESES[3:6],
            " Sem preço de venda em outubro de 2025 e em outubro de 2026. O gráfico mostra "
            "os meses com venda, de janeiro de 2026 a março de 2026; no último, a margem "
            "foi de 20,0%.",
        ),
        (
            MESES[4:5],
            " Sem preço de venda em outubro de 2025 e em outubro de 2026. Só fevereiro de "
            "2026 tem venda: preço de R$ 25,00 por kg, custo de R$ 20,00 por kg e margem "
            "de 20,0%.",
        ),
    ],
    ids=["novo", "saiu", "so-no-meio", "um-mes"],
)
def test_item_sem_base_mostra_a_serie_sem_variacao(meses: list[date], leitura: str) -> None:
    d = _com("acem", _so_em(*meses))
    cartao = _preco_custo(d, "acem")
    g = cartao.graficos[0].grafico
    assert len(g.pontos) == len(meses)  # type: ignore[union-attr]
    assert _texto(cartao.rodape) == "Acém: falta base para comparar os 12 meses." + leitura
    # sem variação, sem sinal do repasse, e o "i" diz por quê
    assert cartao.status is None
    assert cartao.explicacao is not None
    assert "sem o sinal do repasse" in cartao.explicacao
    # "mês aberto" na legenda só com ele no gráfico
    aberto = meses[-1] == ATUAL
    assert any(x.nome.startswith("Mês aberto") for x in cartao.legenda or []) is aberto
    assert (g.parcial is not None) is aberto  # type: ignore[union-attr]


def test_item_sem_base_fica_fora_da_lista_e_dos_destaques() -> None:
    antes = montar_conteudo(dados(), {})
    depois = montar_conteudo(_com("acem", _so_em(*MESES[3:6])), {})
    ids = [[x.id for x in c.cartoes[1].linhas] for c in (antes, depois)]  # type: ignore[union-attr]
    assert ids == [["carne", "frango"], ["carne", "frango"]]
    # a margem do mês, as altas na mesma cesta e os itens perdendo margem não mudam
    assert [x.valor for x in depois.destaques] == [x.valor for x in antes.destaques]


def test_seletor_ordena_e_so_oferece_quem_tem_preco() -> None:
    d = _com("acem", _so_em(*MESES[3:6]))
    # devolvido mais do que vendeu, e venda sem quantidade: sem preço em mês nenhum
    d.vendas = {
        **d.vendas,
        "estorno": {ATUAL: Mensal(D(-100), D(-80), D(-4))},
        "sem-peso": {ATUAL: Mensal(D(100), D(80), D(0))},
    }
    filtro = filtro_recorte(d, itens(d)).filtro
    opcoes = [o for o in filtro.opcoes if o.grupo == "item"]
    # pela venda do mês da carga; quem não vendeu nele, no fim
    assert [o.id for o in opcoes] == ["carne", "frango", "queijo", "acem"]
    # o front procura no nome e no `sub`: "dianteiro" acha o acém pela família
    assert [o.id for o in opcoes if "dianteiro" in f"{o.rotulo} {o.sub}".lower()] == ["acem"]
    assert filtro.seletor is not None
    curva = filtro.seletor.curva_a
    assert curva is not None
    assert (curva.itens, curva.total) == (sum(1 for o in opcoes if o.curva_a), len(opcoes))


# ---------- a rota ----------

USUARIO = UUID("d1000000-0000-4000-8000-00000000000a")
CLIENTE = UUID("c1000000-0000-4000-8000-00000000000a")
EMPRESA = UUID("e1000000-0000-4000-8000-0000000000a1")


class _Resultado:
    def __init__(self, linha: dict[str, Any]) -> None:
        self.linha = linha

    def fetchone(self) -> dict[str, Any]:
        return self.linha


class _Conexao:
    def __init__(self, estado: dict[str, Any]) -> None:
        self.estado = estado

    def execute(self, consulta: str, params: Any = None) -> _Resultado:
        assert "seg.contexto_acesso" in consulta
        unidades: dict[UUID, str | None] = self.estado["unidades"]
        return _Resultado(
            {
                "usuario_id": USUARIO,
                "ativo": True,
                "vinculos": [{"cliente_id": str(CLIENTE), "papel": "gestor"}],
                "perfis_tela": {str(CLIENTE): False},
                "empresas": [
                    {"cliente_id": str(CLIENTE), "empresa_id": str(u), "setor": s}
                    for u, s in unidades.items()
                ],
                "perfil": "cliente_principal",
                "cliente_id": CLIENTE,
                "setores": sorted({s for s in unidades.values() if s}),
            }
        )


@pytest.fixture
def estado(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    e: dict[str, Any] = {
        "unidades": {EMPRESA: "distribuidora"},
        "carga": UltimaCarga(REF, datetime(2026, 10, 12, 12, tzinfo=UTC)),
        "dados": dados(),
    }

    def preler(sessao: Any, cliente_id: Any, *, com_meses: bool = False) -> Inicio:
        return Inicio(
            carga=e["carga"],
            cliente=Cliente(nome="Alfa", sigla="AL", logo_url=None),
            meses=None,
            versao="",
        )

    monkeypatch.setattr(paineis, "preler", preler)
    for modulo in (paineis, preleitura):
        monkeypatch.setattr(modulo, "consultas_adiantadas", lambda conn, **_: {})

    def ler_dados(ctx: Any, ref: date) -> Any:
        e["lido"] = (ctx.empresas, ref)
        return e["dados"]

    monkeypatch.setattr(compra_preco, "ler_dados", ler_dados)
    return e


@pytest.fixture
def client(estado: dict[str, Any]) -> Iterator[TestClient]:
    app = create_app()
    settings = get_settings().model_copy(update={"visao_geral_cache_segundos": 0})
    app.dependency_overrides[get_sessao] = lambda: Sessao(
        conn=_Conexao(estado),  # type: ignore[arg-type]
        usuario=UsuarioToken(id_autenticacao=UUID(int=1)),
    )
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def test_rota_com_o_recorte_e_o_escopo(client: TestClient, estado: dict[str, Any]) -> None:
    r = client.get("/api/telas/compra-preco", params={"recorte": "carne"})
    assert r.status_code == 200
    corpo = PainelPayload.model_validate(r.json())
    assert corpo.tela == "compra-preco"
    assert estado["lido"] == ((EMPRESA,), REF)
    assert r.json()["cartoes"][0]["graficos"][0]["grafico"]["modo"] == "reais"
    assert r.json()["filtros"][0]["seletor"]["curvaA"]["total"] == 3
    # o curvaA false também sai
    assert r.json()["filtros"][0]["opcoes"][-1]["curvaA"] is not None
    assert r.json()["escopo"]["setores"] == ["distribuidora"]
    com_i = {c.id for c in corpo.cartoes if c.explicacao}
    assert com_i == {c.id for c in corpo.cartoes}


def test_recorte_invalido_422(client: TestClient) -> None:
    r = client.get("/api/telas/compra-preco", params={"recorte": "outro"})
    assert (r.status_code, r.json()) == (422, {"detail": "Filtro inválido."})


def test_sem_distribuidora_403(client: TestClient, estado: dict[str, Any]) -> None:
    estado["unidades"] = {EMPRESA: "varejo"}
    assert client.get("/api/telas/compra-preco").status_code == 403


NOVEMBRO = date(2026, 11, 1)


@pytest.mark.parametrize("venda_sem_par", [False, True])
def test_mes_da_carga_sem_item_vai_ao_mes_anterior(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, venda_sem_par: bool
) -> None:
    # carga do dia 1º: as vendas de dados() vão só até outubro; o retrato vai até 31/10.
    # venda_sem_par: novembro já tem venda, mas só do queijo, que não tem preço em novembro do
    # ano anterior (o caso da PJ Cortes em 02/12): a lista de itens sairia vazia do mesmo jeito
    lidos: list[date] = []

    def ler_dados(ctx: Any, ref: date) -> DadosPreco:
        lidos.append(ref)
        d = dados()
        d.ref = ref
        if venda_sem_par and ref >= NOVEMBRO:
            d.vendas["queijo"][NOVEMBRO] = Mensal(valor=D(500), custo=D(300), quantidade=D(10))
        return d

    monkeypatch.setattr(compra_preco, "ler_dados", ler_dados)
    estado_carga = UltimaCarga(date(2026, 11, 1), datetime(2026, 11, 1, 12, tzinfo=UTC))
    monkeypatch.setattr(
        paineis,
        "preler",
        lambda *a, **k: Inicio(
            carga=estado_carga,
            cliente=Cliente(nome="Alfa", sigla="AL", logo_url=None),
            meses=None,
            versao="",
        ),
    )
    corpo = client.get("/api/telas/compra-preco").json()
    assert lidos == [date(2026, 11, 1), date(2026, 10, 31)]
    assert [c["id"] for c in corpo["cartoes"]][:2] == ["preco-custo", "itens"]


def test_sem_vendas_com_quantidade_vazio(client: TestClient, estado: dict[str, Any]) -> None:
    estado["dados"] = None
    corpo = client.get("/api/telas/compra-preco").json()
    assert (corpo["cartoes"], corpo["filtros"]) == ([], [])
    assert client.get("/api/telas/compra-preco", params={"recorte": "todas"}).status_code == 200
