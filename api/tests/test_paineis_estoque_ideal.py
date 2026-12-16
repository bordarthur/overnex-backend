"""Painel Estoque (EST-01): real contra ideal, saúde, KPIs e as listas — sem banco."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.telas.paineis import estoque
from app.telas.paineis.contrato import CartaoRealIdeal, CartaoSaudeEstoque, CartaoTabela
from app.telas.paineis.estoque import (
    ABACAXI,
    ABAIXO,
    ESTRELA,
    EXCESSO,
    PARADO,
    VACA,
    ZERADO,
    Produto,
    aviso,
    cartao_real_ideal,
    cartao_saude,
    comparar,
    destaques,
    faixa,
    montar_conteudo,
    quantidade_kg,
    tabela_criticos,
    tabela_preso,
    vendido_a_peso,
)
from tests import estoque_demo

D = Decimal
DATA = date(2026, 10, 12)


def _p(
    codigo: str,
    estoque: float,
    *,
    venda_dia: float = 100,
    custo_ano: float = 36500,
    familia: str = "Cortes",
    secao: str | None = "BOVINOS",
    sem_venda: int | None = 0,
    faturado: float | None = None,
    quilos: float | None = None,
) -> Produto:
    """Produto com a venda por dia pedida (padrão: R$ 100 por dia; ideal de 10 dias = R$ 1.000)
    e o estoque a custo pedido. `sem_venda`: dias desde a última venda (None: nenhuma nos
    dados)."""
    return Produto(
        codigo=codigo,
        nome=f"Produto {codigo}",
        familia=familia,
        secao=secao,
        faturado=D(str(custo_ano * 1.5 if faturado is None else faturado)),
        custo_vendas=D(str(custo_ano)),
        estoque=D(str(estoque)),
        dias_ideais=D(10),
        ultima_venda=None if sem_venda is None else DATA - timedelta(days=sem_venda),
        quilos=None if quilos is None else D(str(quilos)),
        venda_dia=D(str(venda_dia)),
    )


# ---------- a regra ----------


def test_ideal_e_cobertura() -> None:
    p = _p("1", 1500)
    assert (p.venda_dia, p.ideal, p.cobertura) == (D(100), D(1000), D(15))


@pytest.mark.parametrize(
    ("produto", "esperada"),
    [
        (_p("zerado", 0), ZERADO),
        (_p("abaixo", 999), ABAIXO),
        # só duas faixas, como no BI da PJ: no ideal já é excesso
        (_p("no-ideal", 1000), EXCESSO),
        (_p("excesso", 5000), EXCESSO),
        # parado vence as outras: estoque e 90 dias sem venda
        (_p("parado", 9000, venda_dia=0, sem_venda=90), PARADO),
        (_p("quase", 9000, venda_dia=0, sem_venda=89), EXCESSO),
        # sem venda em 12 meses e com estoque: parado
        (_p("sem-venda", 100, venda_dia=0, custo_ano=0, faturado=0, sem_venda=None), PARADO),
        # sem estoque e sem venda nos 60 dias: fora da saúde (não falta nem sobra)
        (_p("zerado-velho", 0, venda_dia=0, sem_venda=70), None),
    ],
)
def test_faixas_na_prioridade(produto: Produto, esperada: str | None) -> None:
    assert faixa(produto, DATA) == esperada


@pytest.mark.parametrize(
    ("real", "ideal", "status", "texto"),
    [
        # padrão M3.8: barra contra o ideal só em azul ou laranja (sem vermelho); de 10%
        # abaixo a 15% acima, azul
        (0, 1000, "atencao", "zerado"),
        (850, 1000, "atencao", "−R$ 150 · abaixo do ideal"),
        (900, 1000, "saudavel", "−R$ 100 · abaixo do ideal"),
        (1000, 1000, "saudavel", "+R$ 0 · 1,0×"),
        (1150, 1000, "saudavel", "+R$ 150 · 1,2×"),
        (1160, 1000, "atencao", "+R$ 160 · 1,2×"),
        (300000, 120000, "atencao", "+R$ 180 mil · 2,5×"),
        (5000, 0, "atencao", "+R$ 5 mil · sem venda"),
        (0, 0, "saudavel", "sem estoque nem venda"),
    ],
)
def test_comparar(real: int, ideal: int, status: str, texto: str) -> None:
    assert comparar(D(real), D(ideal)) == (status, texto)


def test_aviso_com_a_data() -> None:
    assert aviso(DATA, DATA).texto[0].texto == "Retrato do estoque de hoje, 12/10, a custo. "
    assert aviso(DATA, DATA + timedelta(days=1)).texto[0].texto == (
        "Retrato do estoque de 12/10, a custo. "
    )
    assert aviso(DATA, DATA).texto[1].texto == (
        "O sistema ainda não guarda o estoque dia a dia, então tudo aqui se compara com o "
        "ideal da empresa, e não com o mês passado."
    )


@pytest.mark.parametrize(
    ("unidade", "esperado"),
    [("KG", True), (" Kg. ", True), ("quilos", True), ("UN", False), ("CX", False), (None, False)],
)
def test_vendido_a_peso(unidade: str | None, esperado: bool) -> None:
    assert vendido_a_peso(unidade) is esperado


def test_quantidade_kg_so_com_tudo_a_peso() -> None:
    assert quantidade_kg([_p("a", 10, quilos=13000.4), _p("b", 10, quilos=640)]) == "13.640 kg"
    assert quantidade_kg([_p("a", 10, quilos=0)]) == "0 kg"
    # um vendido em unidade: sem a linha
    assert quantidade_kg([_p("a", 10, quilos=500), _p("b", 10)]) is None
    assert quantidade_kg([]) is None


# ---------- topo ----------


def test_destaques() -> None:
    produtos = [
        _p("a", 1000),  # no ideal: excesso sem nada preso
        _p("b", 3000),  # excesso: 2.000 acima
        _p("c", 0),  # zerado
        _p("d", 500),  # abaixo
    ]
    valor, acima, abaixo, cobertura = destaques(produtos, DATA, secao_escolhida=False)
    assert all(d.padrao == "vgx" and d.explicacao for d in (valor, acima, abaixo, cobertura))
    # 4.500 contra o ideal de 4.000: +13%, dentro da faixa (azul); neutro, sem regra
    assert valor.valor.valor == D(4500)  # type: ignore[union-attr]
    assert (valor.delta, valor.delta_ruim, valor.curto) == ("+13%", False, "ideal R$ 4 mil")
    assert (valor.status, valor.regra, valor.tendencia) == (None, None, None)
    # o estoque em excesso do BI: o que passa do ideal
    assert acima.valor.valor == D(2000)  # type: ignore[union-attr]
    assert (acima.curto, acima.delta) == ("44% do estoque · 1 produto", None)
    assert (acima.status, acima.regra) == ("critico", estoque.REGRA_ACIMA)
    assert acima.rotulo == "Acima do ideal"
    assert abaixo.rotulo == "Abaixo do ideal"
    assert (abaixo.valor.valor, abaixo.valor.sufixo) == (D(2), "produtos")  # type: ignore[union-attr]
    assert (abaixo.curto, abaixo.status, abaixo.regra) == (
        "1 deles zerado",
        "atencao",
        estoque.REGRA_ABAIXO,
    )
    # 4.500 ÷ 400 por dia = 11,25 dias; ideal 10: até 15% acima é saudável
    assert (cobertura.valor.valor, cobertura.valor.unidade) == (D("11.3"), "dias")  # type: ignore[union-attr]
    assert (cobertura.curto, cobertura.status) == ("ideal da empresa: 10 dias", "saudavel")
    assert (cobertura.delta, cobertura.delta_ruim) == ("+1 dia", False)
    assert cobertura.regra == estoque.REGRA_COBERTURA
    # rótulo numa linha (≤ 24) e desvio + referência numa linha (≤ 34)
    for d in (valor, acima, abaixo, cobertura):
        assert len(d.rotulo) <= 24
        assert len(f"{d.delta or ''} {d.curto}".strip()) <= 34
        assert "-" not in (d.delta or "")


def test_destaques_abaixo_do_ideal_e_na_secao() -> None:
    valor, acima, abaixo, cobertura = destaques([_p("a", 800)], DATA, secao_escolhida=True)
    # 20% abaixo do ideal: o desvio é vermelho
    assert (valor.delta, valor.delta_ruim) == ("−20%", True)
    assert (acima.curto, acima.status) == ("nenhum acima do ideal", "saudavel")
    assert (abaixo.curto, abaixo.status) == ("nenhum zerado", "atencao")
    assert cobertura.curto == "ideal da seção: 10 dias"
    assert (cobertura.delta, cobertura.delta_ruim, cobertura.status) == ("−2 dias", True, "atencao")
    # 5% abaixo: azul
    valor, *_ = destaques([_p("a", 950)], DATA, secao_escolhida=False)
    assert (valor.delta, valor.delta_ruim) == ("−5%", False)
    # no ideal
    valor, *_, cobertura = destaques([_p("a", 1000)], DATA, secao_escolhida=False)
    assert (valor.delta, cobertura.delta) == ("no ideal", "no ideal")


def test_destaques_sem_venda() -> None:
    # sem venda nos 60 dias: sem a cobertura (3 destaques) e o valor sem desvio
    valor, _, _ = destaques([_p("v", 2000, venda_dia=0, sem_venda=70)], DATA, False)
    assert (valor.delta, valor.curto) == (None, "a custo, sem venda em 60 dias")


def test_acima_do_ideal_atencao_entre_10_e_20_por_cento() -> None:
    # 300 acima de um estoque de 1.000 + 1.300 = 2.300 → 13%
    acima = destaques([_p("a", 1000), _p("b", 1300)], DATA, secao_escolhida=False)[1]
    assert acima.status == "atencao"
    # o parado conta inteiro
    acima = destaques([_p("a", 1000), _p("p", 500, venda_dia=0, sem_venda=100)], DATA, False)[1]
    assert (acima.valor.valor, acima.status) == (D(500), "critico")  # type: ignore[union-attr]


# ---------- real contra ideal ----------


def test_real_ideal_secao_familia_e_outros() -> None:
    bov = [
        _p("1", 3000, familia="Cortes"),
        _p("2", 1000, familia="Cortes"),
        _p("3", 500, familia="Moídas"),
        _p("4", 2000, familia="Moídas"),  # fora dos principais
    ]
    aves = [_p("5", 1000, secao="AVES", familia="Frango")]
    principais = [bov[0], bov[1], bov[2], aves[0]]
    cartao = cartao_real_ideal([*bov, *aves], principais, "aves")
    assert isinstance(cartao, CartaoRealIdeal)
    assert (cartao.rotulo_raiz, cartao.aberto) == ("Todas as seções", ["aves"])
    # do maior desvio para o menor: Bovinos (+2,5 mil), Aves (0)
    bovinos, frango = cartao.itens
    assert (bovinos.id, bovinos.nome, bovinos.sub) == ("bovinos", "Bovinos", "ideal de 10 dias")
    assert (bovinos.real, bovinos.ideal) == (D(6500), D(4000))
    assert (bovinos.diferenca, bovinos.status) == ("+R$ 3 mil · 1,6×", "atencao")
    assert bovinos.subtitulo_aberto == (
        "Famílias da seção Bovinos, do maior desvio para o menor. Clique para abrir os produtos."
    )
    assert bovinos.itens is not None
    cortes, moidas, outros = bovinos.itens
    assert (cortes.id, cortes.sub, cortes.diferenca) == (
        "familia-cortes",
        "2 produtos",
        "+R$ 2 mil · 2,0×",
    )
    assert (moidas.sub, moidas.diferenca, moidas.status) == (
        "1 produto",
        "−R$ 500 · abaixo do ideal",
        "atencao",
    )
    assert (outros.nome, outros.sub, outros.outros, outros.itens) == (
        "Outros produtos da seção",
        "fora dos principais",
        True,
        None,
    )
    assert cortes.itens is not None
    assert [p.id for p in cortes.itens] == ["1", "2"]
    assert cortes.itens[0].sub == "cobertura 30,0 dias · ideal 10"
    assert cortes.itens[0].itens is None
    # a mesma regra no produto: o 2, no ideal, é azul
    assert cortes.itens[1].status == "saudavel"
    # sem fora dos principais: sem a linha "Outros"
    assert frango.itens is not None
    assert [f.nome for f in frango.itens] == ["Frango"]
    # padrão M3.8: cabeçalho, explicação e a legenda só com o desenhado (nomes ≤ 22)
    assert (cartao.cabecalho, bool(cartao.explicacao)) == ("vgx", True)
    assert [(i.nome, i.marca) for i in cartao.legenda or []] == [
        ("Na faixa ideal", "quadrado-saudavel"),
        ("Excesso ou falta", "quadrado-atencao"),
        ("Ideal", "traco"),
    ]
    assert all(len(i.nome) <= 22 for i in cartao.legenda or [])
    # tudo na faixa: sem o laranja na legenda
    so_azul = cartao_real_ideal([_p("1", 1000)], [_p("1", 1000)], None)
    assert [i.nome for i in so_azul.legenda or []] == ["Na faixa ideal", "Ideal"]


def test_real_ideal_quilos_em_todos_os_niveis() -> None:
    bov = [
        _p("1", 9000, familia="Cortes", quilos=300),
        _p("2", 3000, familia="Cortes", quilos=100),
        _p("3", 6000, familia="Cortes", quilos=13240),  # fora dos principais
    ]
    merc = [
        _p("4", 3000, secao="MERCEARIA", familia="Frios", quilos=50),
        _p("5", 3000, secao="MERCEARIA", familia="Frios"),  # vendido em unidade
    ]
    cartao = cartao_real_ideal([*bov, *merc], [bov[0], bov[1], *merc], None)
    bovinos, mercearia = cartao.itens
    assert bovinos.quantidade == "13.640 kg"
    assert bovinos.itens is not None
    cortes, outros = bovinos.itens
    assert (cortes.quantidade, outros.quantidade) == ("400 kg", "13.240 kg")
    assert [p.quantidade for p in cortes.itens or []] == ["300 kg", "100 kg"]
    # um produto em unidade tira os quilos da família e da seção, não do outro produto
    assert mercearia.quantidade is None
    frios = (mercearia.itens or [])[0]
    assert frios.quantidade is None
    assert sorted(str(p.quantidade) for p in frios.itens or []) == ["50 kg", "None"]


def test_real_ideal_produto_sem_estoque_e_secao_que_nao_existe() -> None:
    cartao = cartao_real_ideal([_p("1", 0)], [_p("1", 0)], "outra")
    assert cartao.aberto is None
    familia = cartao.itens[0].itens[0]  # type: ignore[index]
    assert familia.itens[0].sub == "sem estoque · ideal 10 dias"  # type: ignore[index]


# ---------- saúde ----------


def test_saude_em_duas_faixas_como_o_bi() -> None:
    produtos = [
        _p("z", 0),
        _p("a", 500),
        _p("i", 1000),
        _p("e", 3000),
        _p("p", 500, venda_dia=0, sem_venda=120),
        # sem estoque e sem venda nos 60 dias: fora da saúde
        _p("fora", 0, venda_dia=0, sem_venda=70),
    ]
    cartao = cartao_saude(produtos, DATA)
    assert isinstance(cartao, CartaoSaudeEstoque)
    # só a barra por produtos: o valor de cada grupo fica na lista
    (quantos,) = cartao.barras
    assert quantos.rotulo == "Em produtos"
    assert quantos.total.valor == D(5)  # type: ignore[union-attr]
    assert [p.faixa for p in quantos.partes] == ["zerado", "abaixo", "excesso", "parado"]
    assert [g.rotulo for g in cartao.grupos] == ["Crítico", "Excesso"]
    zerado, abaixo = cartao.grupos[0].faixas
    assert (zerado.estilo, zerado.valor) == ("critico", None)
    assert abaixo.valor.valor == D(500)  # type: ignore[union-attr]
    assert [f.valor.valor for f in cartao.grupos[1].faixas] == [D(4000), D(500)]  # type: ignore[union-attr]
    assert (abaixo.rotulo, abaixo.estilo) == ("Abaixo do ideal", "critico-claro")
    assert abaixo.produtos.sufixo == "produto"  # type: ignore[union-attr]
    assert [f.estilo for f in cartao.grupos[1].faixas] == ["atencao", "atencao-escura"]
    assert (cartao.cabecalho, bool(cartao.explicacao)) == ("vgx", True)


# ---------- as listas ----------


def test_criticos_zerados_primeiro_e_o_rodape() -> None:
    a, b, c = _p("a", 900), _p("b", 0), _p("c", 300)
    fora = [_p("f1", 0), _p("f2", 100)]
    principais = {"a", "b", "c"}
    codigos = {"a": ESTRELA, "b": ABACAXI, "c": ESTRELA, "f1": ESTRELA, "f2": ABACAXI}
    tabela = tabela_criticos([a, b, c, *fora, _p("ok", 3000)], principais, codigos, None, DATA)
    assert isinstance(tabela, CartaoTabela)
    assert [linha.celulas[0].valor for linha in tabela.linhas] == [
        "Produto b",
        "Produto c",
        "Produto a",
    ]
    assert [c.rotulo for c in tabela.colunas][3] == "Ideal"
    zerado = tabela.linhas[0].celulas
    assert zerado[1].quadrante is not None
    assert (zerado[1].quadrante.id, zerado[1].ordem) == ("abacaxi", 3)
    assert zerado[3].valor.valor == D(1000)  # type: ignore[union-attr]
    assert zerado[4].sub == "ideal 10"
    assert (zerado[6].pill.rotulo, zerado[6].ordem) == ("Zerado", 0)  # type: ignore[union-attr]
    assert zerado[6].link is not None
    assert zerado[6].link.tela == "compras"
    assert (zerado[5].valor, zerado[5].tom) == ("—", "apagado")
    # o motivo embaixo do nome; a cobertura em tinta (o status está na situação)
    assert zerado[0].sub == "zerado · Cortes"
    assert tabela.linhas[1].celulas[0].sub == "abaixo do ideal · Cortes"
    assert tabela.linhas[1].celulas[6].pill.rotulo == "Abaixo do ideal"  # type: ignore[union-attr]
    assert (zerado[4].tom, zerado[4].negrito) == (None, True)
    assert [(t.texto, t.destaque) for t in tabela.rodape or []] == [
        ("3 principais produtos para comprar já", True),
        (", 1 zerado. ", False),
        ("Mais 2 produtos abaixo do ideal fora dos principais ", False),
        ("(1 zerado).", False),
    ]
    assert (tabela.cabecalho, bool(tabela.explicacao), tabela.chamada) == ("vgx", True, None)
    assert all(len(c.rotulo) <= 16 for c in tabela.colunas)
    assert sum(not c.ocultar_no_celular for c in tabela.colunas) <= 4
    assert all(c.ordenavel for c in tabela.colunas)
    # filtro de classe: cada produto pela classe da família dele, inclusive no rodapé
    so_estrela = tabela_criticos([a, b, c, *fora], principais, codigos, ESTRELA, DATA)
    assert len(so_estrela.linhas) == 2
    assert [t.texto for t in so_estrela.rodape or []] == [
        "2 principais produtos para comprar já",
        ". ",
        "Mais 1 produto abaixo do ideal fora dos principais ",
        "(1 zerado).",
    ]
    vazio = tabela_criticos([_p("ok", 3000)], {"ok"}, {"ok": ESTRELA}, None, DATA)
    assert vazio.rodape is None
    so_abacaxi = tabela_criticos([a, b, c, *fora], principais, codigos, ABACAXI, DATA)
    assert [linha.celulas[0].valor for linha in so_abacaxi.linhas] == ["Produto b"]
    assert so_abacaxi.rodape is not None


def test_listas_com_os_quilos_no_sub() -> None:
    abaixo = _p("a", 500, quilos=644)
    unidade = _p("u", 500)
    criticos = tabela_criticos(
        [abaixo, unidade], {"a", "u"}, {"a": ESTRELA, "u": ESTRELA}, None, DATA
    )
    assert [linha.celulas[2].sub for linha in criticos.linhas] == ["644 kg", None]
    # o dinheiro preso em kg, na proporção do valor: 2.000 de 3.000 presos
    excesso = _p("e", 3000, quilos=900)
    parado = _p("p", 4000, venda_dia=0, sem_venda=100, quilos=1234.6)
    preso = tabela_preso([excesso, parado], {"e"}, {"e": ESTRELA}, None, "tudo", DATA)
    assert [linha.celulas[2].sub for linha in preso.linhas] == ["1.235 kg", "600 kg"]


def test_dinheiro_preso_excesso_e_parados() -> None:
    excesso = _p("e", 7000)  # 6.000 preso
    parado = _p("p", 4000, venda_dia=0, sem_venda=100)  # 4.000 preso, fora dos principais
    parado_velho = _p("v", 2000, venda_dia=0, custo_ano=0, faturado=0, sem_venda=None)
    fora = _p("f", 2000)  # excesso fora dos principais: só no rodapé
    recorte = [excesso, parado, parado_velho, fora]
    principais = {"e"}
    codigos = {"e": ESTRELA, "p": ABACAXI, "v": ABACAXI, "f": VACA}

    tabela = tabela_preso(recorte, principais, codigos, None, "tudo", DATA)
    assert tabela.limite == 10
    linhas = [linha.celulas for linha in tabela.linhas]
    assert [c[0].valor for c in linhas] == ["Produto e", "Produto p", "Produto v"]
    assert [c[2].valor.valor for c in linhas] == [D(6000), D(4000), D(2000)]  # type: ignore[union-attr]
    assert [(c[2].barra.proporcao, c[2].barra.estilo) for c in linhas] == [  # type: ignore[union-attr]
        (1.0, "atencao"),
        (0.667, "atencao-escura"),
        (0.333, "atencao-escura"),
    ]
    # o parado com a classe da família e a ação de liquidar
    assert linhas[1][1].quadrante.id == ABACAXI  # type: ignore[union-attr]
    assert linhas[1][0].sub == "parado · fora dos principais"
    assert linhas[0][0].sub == "excesso · Cortes"
    assert linhas[1][5].valor == "Liquidar: promoção com os vendedores"
    assert linhas[0][5].valor == "Segurar a compra"
    # cobertura e sem venda
    assert (linhas[0][3].valor.valor, linhas[0][3].sub) == (D(70), "ideal 10")  # type: ignore[union-attr]
    assert (linhas[1][3].valor, linhas[1][3].ordem) == ("—", 9999)
    assert (linhas[0][4].valor, linhas[0][4].tom) == ("vende", "apagado")
    assert linhas[1][4].valor.valor == D(100)  # type: ignore[union-attr]
    assert (linhas[2][4].valor, linhas[2][4].ordem) == ("mais de 1 ano", 9999)
    assert [(t.texto, t.destaque) for t in tabela.rodape or []] == [
        ("R$ 12 mil presos em 3 produtos", True),
        (". Mais 1 produto com excesso fora dos principais: R$ 1 mil.", False),
    ]
    assert (tabela.cabecalho, bool(tabela.explicacao), tabela.chamada) == ("vgx", True, None)
    assert all(len(c.rotulo) <= 16 for c in tabela.colunas)
    assert sum(not c.ocultar_no_celular for c in tabela.colunas) <= 4

    so_parados = tabela_preso(recorte, principais, codigos, None, "parados", DATA)
    assert len(so_parados.linhas) == 2
    assert [t.texto for t in so_parados.rodape or []][-1] == "."
    so_excesso = tabela_preso(recorte, principais, codigos, None, "excesso", DATA)
    assert len(so_excesso.linhas) == 1
    # classe: cada produto pela classe da família dele (o rodapé também)
    so_estrela = tabela_preso(recorte, principais, codigos, ESTRELA, "tudo", DATA)
    assert len(so_estrela.linhas) == 1
    assert [t.texto for t in so_estrela.rodape or []][-1] == "."
    vazio = tabela_preso([_p("ok", 1000)], set(), {}, None, "tudo", DATA)
    assert (vazio.linhas, vazio.rodape, vazio.vazio) == ([], None, "Nada preso neste recorte.")


# ---------- a montagem ----------


def test_montar_conteudo_filtra_pela_secao() -> None:
    carteira = estoque_demo.produtos()
    secoes = [p.secao for p in carteira if p.secao]
    tudo = montar_conteudo(carteira, secoes, {}, DATA, DATA)
    aves = montar_conteudo(carteira, secoes, {"secao": "aves"}, DATA, DATA)
    assert (tudo.kpis, aves.kpis) == ([], [])
    assert tudo.destaques[0].valor.valor > aves.destaques[0].valor.valor  # type: ignore[union-attr]
    real_ideal = aves.cartoes[2]
    assert isinstance(real_ideal, CartaoRealIdeal)
    # o real contra ideal lista todas as seções, aberto na escolhida
    assert (len(real_ideal.itens), real_ideal.aberto) == (4, ["aves"])
    saude = aves.cartoes[3]
    assert isinstance(saude, CartaoSaudeEstoque)
    assert saude.barras[0].total.valor < tudo.cartoes[3].barras[0].total.valor  # type: ignore[union-attr, attr-defined]


def test_montar_conteudo_com_a_classe() -> None:
    carteira = estoque_demo.produtos()
    secoes = [p.secao for p in carteira if p.secao]
    tudo = montar_conteudo(carteira, secoes, {}, DATA, DATA)
    estrela = montar_conteudo(carteira, secoes, {"classe": ESTRELA}, DATA, DATA)
    # os destaques não mudam com a classe; a saúde fica só com ela
    assert estrela.destaques == tudo.destaques
    saude, saude_tudo = estrela.cartoes[3], tudo.cartoes[3]
    assert isinstance(saude, CartaoSaudeEstoque)
    assert isinstance(saude_tudo, CartaoSaudeEstoque)
    assert saude.barras[0].total.valor < saude_tudo.barras[0].total.valor  # type: ignore[union-attr]
    preso = estrela.cartoes[5]
    assert isinstance(preso, CartaoTabela)
    assert all(linha.celulas[1].quadrante.id == ESTRELA for linha in preso.linhas)  # type: ignore[union-attr]
    criticos = estrela.cartoes[4]
    assert isinstance(criticos, CartaoTabela)
    assert all(linha.celulas[1].quadrante.id == ESTRELA for linha in criticos.linhas)  # type: ignore[union-attr]
    # a seção e a classe juntas
    junto = montar_conteudo(carteira, secoes, {"secao": "aves", "classe": ESTRELA}, DATA, DATA)
    bcg = junto.cartoes[0]
    assert all(p.dica[0].valor == "Aves" for p in bcg.pontos)  # type: ignore[union-attr]


@pytest.mark.parametrize("pedidos", [{"lista": "outra"}, {"classe": "x"}, {"secao": "x"}])
def test_montar_conteudo_filtro_invalido(pedidos: dict[str, str]) -> None:
    with pytest.raises(HTTPException) as exc:
        montar_conteudo(estoque_demo.produtos(), ["BOVINOS"], pedidos, DATA, DATA)
    assert exc.value.status_code == 422


def test_montar_conteudo_sem_produto() -> None:
    conteudo = montar_conteudo([_p("x", 0, custo_ano=0, faturado=0)], [], {}, DATA, DATA)
    assert (conteudo.cartoes, conteudo.destaques, conteudo.kpis, conteudo.aviso) == (
        [],
        [],
        [],
        None,
    )
    assert [f.id for f in conteudo.filtros] == ["classe", "lista"]


def test_demo_tem_todas_as_partes() -> None:
    p = estoque_demo.payload()
    assert [c.id for c in p.cartoes] == [
        "matriz-bcg",
        "acoes-bcg",
        "real-ideal",
        "saude-estoque",
        "criticos",
        "excesso-parados",
    ]
    # padrão M3.8: o topo em destaques, sem kpis; todo cartão com o cabeçalho e a explicação,
    # sem chamada, títulos e subtítulos curtos
    assert (len(p.destaques), p.kpis, p.apoios) == (4, [], [])
    assert all(c.explicacao and c.cabecalho == "vgx" and c.chamada is None for c in p.cartoes)
    assert all(
        len(c.titulo) <= (34 if c.largura <= 5 else 48 if c.largura <= 8 else 72) for c in p.cartoes
    )
    assert all(len(c.subtitulo or "") <= 90 for c in p.cartoes)
    assert all(len(i.nome) <= 22 for c in p.cartoes for i in c.legenda or [])
    parados = estoque_demo.payload(lista="parados").cartoes[5]
    assert isinstance(parados, CartaoTabela)
    assert len(parados.linhas) == len(estoque_demo.PARADOS)
