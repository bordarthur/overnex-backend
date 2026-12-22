"""Painel Carteira de clientes (COM-04): as regras e a rota — sem banco."""

import itertools
from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter

from app.core.config import get_settings
from app.core.db import Sessao, get_sessao
from app.main import create_app
from app.seguranca.auth import UsuarioToken
from app.telas import preleitura
from app.telas.moldura import Cliente as ClienteMoldura
from app.telas.moldura import MesComDados, UltimaCarga
from app.telas.padrao import ItemVgx
from app.telas.paineis import carteira
from app.telas.paineis import router as paineis
from app.telas.paineis.carteira import (
    POR_PAGINA,
    SEGMENTOS,
    Cliente,
    DadosCarteira,
    Devolucao,
    Eventos,
    MesCliente,
    Rfv,
    Safra,
    atrasados,
    cartao_cidades,
    cartao_curva,
    cartao_entra_sai,
    classificar,
    curva_abc,
    curva_antes,
    eventos,
    grafico_ativos,
    lista_devolucoes,
    lista_segmentos,
    lista_segmentos_completa,
    lista_sem_comprar,
    meses_validos,
    montar_conteudo,
    notas,
    referencia,
    retencao_safras,
    tabela_retencao,
    um_ano_antes,
)
from app.telas.paineis.contrato import (
    Cartao,
    CartaoBarrasHorizontais,
    CartaoLista,
    CartaoTabela,
    PainelPayload,
)
from app.telas.paineis.contrato_clientes import CartaoClAbc
from app.telas.preleitura import Inicio
from app.telas.visao_geral.texto import moeda

D = Decimal
REF = date(2026, 10, 12)

# (cliente, dia, valor, custo, pedido)
type Venda = tuple[str, date, Decimal, Decimal | None, str]


def _texto(trechos: Sequence[Any] | None) -> str:
    return "".join(t.texto for t in trechos or [])


def de_vendas(
    vendas: Sequence[Venda],
    ref: date = REF,
    *,
    cidades: dict[str, str] | None = None,
    vendedores: dict[str, str] | None = None,
    devolucoes: list[Devolucao] | None = None,
) -> DadosCarteira:
    """Os dados da regra a partir das vendas, como as consultas de `ler_dados` montam."""
    validas = [v for v in vendas if v[1] <= ref]
    historico: dict[str, dict[date, MesCliente]] = {}
    for c, dia, valor, _, _ in validas:
        m = dia.replace(day=1)
        meses = historico.setdefault(c, {})
        x = meses.get(m)
        meses[m] = (
            MesCliente(valor, dia, dia)
            if x is None
            else MesCliente(x.valor + valor, min(x.primeiro, dia), max(x.ultimo, dia))
        )
    inicio = um_ano_antes(ref)
    tres = carteira.menos_meses(ref, 3)
    seis = carteira.menos_meses(ref, 6)
    clientes = []
    for codigo in sorted({v[0] for v in validas if v[1] > inicio}):
        dele = [v for v in validas if v[0] == codigo and v[1] > inicio]
        custos = [v[3] for v in dele if v[3] is not None]
        clientes.append(
            Cliente(
                codigo=codigo,
                nome=f"Cliente {codigo}",
                cidade=(cidades or {}).get(codigo),
                vendedor=(vendedores or {}).get(codigo),
                valor=sum((v[2] for v in dele), D(0)),
                custo=sum(custos, D(0)) if custos else None,
                frequencia=len({v[4] for v in dele}),
                dias=len({v[1] for v in dele}),
                primeira=min(v[1] for v in dele),
                ultima=max(v[1] for v in dele),
                valor3=sum((v[2] for v in dele if v[1] > tres), D(0)),
                valor3_antes=sum((v[2] for v in dele if seis < v[1] <= tres), D(0)),
            )
        )
    total12 = sum((c.valor for c in clientes), D(0))
    # a venda dos 12 meses terminados 3 meses antes (a consulta "antes")
    inicio_antes = um_ano_antes(tres)
    valor_antes: dict[str, Decimal] = {}
    for c, dia, valor, _, _ in validas:
        if inicio_antes < dia <= tres:
            valor_antes[c] = valor_antes.get(c, D(0)) + valor
    return DadosCarteira(
        ref=ref,
        inicio=min((v[1] for v in validas), default=None),
        clientes=clientes,
        historico=historico,
        total=total12,
        total3=sum((c.valor3 for c in clientes), D(0)),
        devolucoes=devolucoes,
        valor_antes=valor_antes,
    )


def _compras(codigo: str, dias: Sequence[date], valor: int = 1000) -> list[Venda]:
    return [(codigo, d, D(valor), D(valor) * D("0.7"), f"{codigo}-{d}") for d in dias]


def _a_cada(inicio: date, fim: date, passo: int) -> list[date]:
    saida, d = [], inicio
    while d <= fim:
        saida.append(d)
        d += timedelta(days=passo)
    return saida


def carteira_ficticia() -> DadosCarteira:
    """Uns 60 clientes de 13 meses: regulares, que pararam, que voltaram e novos."""
    vendas: list[Venda] = []
    inicio = date(2025, 10, 1)
    for i in range(60):
        codigo = f"{i:03d}"
        passo = 3 + i % 17
        comeco = inicio + timedelta(days=i % 9)
        fim = REF
        if i % 5 == 0:
            fim = REF - timedelta(days=100 + i)
        elif i % 7 == 0:
            fim = REF - timedelta(days=passo * 3 + 1)
        if i % 6 == 0:
            # novos, de fevereiro a agosto
            comeco = date(2026, 2 + (i // 6) % 7, 3)
        dias = _a_cada(comeco, fim, passo)
        if i % 8 == 3:
            # pararam uns 4 meses e voltaram
            dias = [d for d in dias if not date(2026, 1, 1) <= d < date(2026, 5, 1)]
        vendas += _compras(codigo, dias, 500 + 300 * (i % 11))
    cidades = {f"{i:03d}": ("Fortaleza", "Caucaia", "Eusébio", "Aquiraz")[i % 4] for i in range(55)}
    vendedores = {f"{i:03d}": ("Ana Lima", "Bruno Sá", "Carla Melo")[i % 3] for i in range(60)}
    devolucoes = [
        Devolucao("001", D(3000), 2, "AVARIA NO TRANSPORTE"),
        Devolucao("002", D(1500), 1, "AVARIA NO TRANSPORTE"),
        Devolucao("003", D(800), 1, "PEDIDO ERRADO"),
        Devolucao(None, D(500), 1, None),
    ]
    return de_vendas(vendas, cidades=cidades, vendedores=vendedores, devolucoes=devolucoes)


# ---------- a regra ----------


def test_notas_pela_posicao_com_empate() -> None:
    assert notas([D(10), D(20), D(30), D(40), D(50)]) == [1, 2, 3, 4, 5]
    # empate leva a mesma nota
    assert notas([D(1), D(1), D(1), D(5)]) == [1, 1, 1, 4]
    # recência: menos dias é melhor
    assert notas([D(0), D(100)], maior_melhor=False) == [3, 1]


@pytest.mark.parametrize(
    ("r", "fv", "segmento"),
    [
        (5, 5, "camp"),
        (1, 5, "nao"),
        (1, 1, "perd"),
        (5, 1, "novo"),
        (3, 3, "aten"),
        (1, 4, "risco"),
    ],
)
def test_segmento_pela_grade_do_mockup(r: int, fv: int, segmento: str) -> None:
    assert Rfv(r=r, fv=fv).segmento == segmento


def test_frequencia_e_valor_juntos_arredondam_para_cima() -> None:
    clientes = [
        Cliente(str(i), "C", None, None, D(100 * i), None, i, 1, REF, REF) for i in range(1, 6)
    ]
    rfv = classificar(clientes, REF)
    assert [rfv[c.codigo].fv for c in clientes] == [1, 2, 3, 4, 5]
    # todos compraram hoje: empate na recência
    assert {x.r for x in rfv.values()} == {1}


def test_ciclo_atraso_e_compra_media() -> None:
    c = Cliente("1", "C", None, None, D(1000), D(700), 4, 4, date(2026, 1, 1), date(2026, 1, 31))
    assert c.ciclo == 10
    assert c.atraso(date(2026, 2, 25)) == D("2.5")
    assert c.margem == 30
    # da primeira à última compra: um mês só
    assert (c.meses_ativos, c.compra_mensal) == (1, D(1000))
    # com menos de 3 dias de compra, sem ciclo
    assert Cliente("2", "C", None, None, D(1), None, 2, 2, REF, REF).ciclo is None


def test_entradas_e_saidas_pela_regua_de_90_dias() -> None:
    meses = {
        date(2025, 10, 1): MesCliente(D(1), date(2025, 10, 5), date(2025, 10, 5)),
        date(2025, 11, 1): MesCliente(D(1), date(2025, 11, 5), date(2025, 11, 5)),
        date(2026, 3, 1): MesCliente(D(1), date(2026, 3, 10), date(2026, 3, 10)),
    }
    ev = eventos({"a": meses}, REF)
    # entrou na primeira compra lida e na volta; saiu 90 dias depois de cada última compra
    assert ev.entradas == [("a", date(2025, 10, 5)), ("a", date(2026, 3, 10))]
    assert ev.saidas == [date(2026, 2, 3), date(2026, 6, 8)]


def test_meses_validos_comecam_90_dias_depois_da_primeira_venda() -> None:
    assert meses_validos(date(2025, 10, 1), REF) == [date(2026, m, 1) for m in range(1, 10)]
    # 03/10 + 90 = 01/01: janeiro já vale
    assert meses_validos(date(2025, 10, 3), REF)[0] == date(2026, 1, 1)
    assert meses_validos(date(2025, 10, 4), REF)[0] == date(2026, 2, 1)
    assert meses_validos(None, REF) == []


def test_entra_sai_com_a_leitura_da_sequencia_negativa() -> None:
    validos = [date(2026, m, 1) for m in range(1, 10)]
    ev = Eventos(
        entradas=[("x", date(2026, 9, 2))],
        saidas=[date(2026, 8, 3), date(2026, 8, 9), *[date(2026, 9, d) for d in (1, 2, 3)]],
    )
    cartao = cartao_entra_sai(ev, validos)
    assert cartao is not None
    assert cartao.titulo == "Entraram e saíram, 9 meses"
    pontos = cartao.graficos[0].grafico.pontos  # type: ignore[union-attr]
    assert [(p.rotulo, p.entraram, p.sairam, p.saldo) for p in pontos[-2:]] == [
        ("ago-26", 0, 2, -2),
        ("set-26", 1, 3, -2),
    ]
    # padrão M3.8: o status só no sinal do cartão e a leitura no rodapé, sem a chamada
    assert (cartao.cabecalho, cartao.status, cartao.chamada) == ("vgx", "atencao", None)
    assert _texto(cartao.rodape) == (
        "Desde agosto saem mais clientes do que entram. Em setembro saíram 3 e entraram 1: "
        "saldo de −2."
    )
    assert [t.texto for t in cartao.rodape or [] if t.destaque] == [
        "saem mais clientes do que entram"
    ]


def _cliente(codigo: str, ciclo: int, sem: int, valor: int = 1200) -> Cliente:
    ultima = REF - timedelta(days=sem)
    return Cliente(
        codigo, f"Cliente {codigo}", "Fortaleza", "Ana Lima", D(valor), None, 4, 4,
        ultima - timedelta(days=3 * ciclo), ultima,
    )  # fmt: skip


def test_sem_comprar_ligar_hoje_primeiro_e_so_ativos() -> None:
    clientes = [
        _cliente("semana", ciclo=10, sem=25, valor=9000),
        _cliente("hoje", ciclo=10, sem=35),
        _cliente("em-dia", ciclo=10, sem=15),
        # 95 dias: já saiu da carteira ativa
        _cliente("saiu", ciclo=20, sem=95),
    ]
    assert [c.codigo for c in atrasados(clientes, REF)] == ["hoje", "semana"]

    historico = {"hoje": {date(2026, 9, 1): MesCliente(D(1200), REF, REF)}}
    cartao = lista_sem_comprar(clientes, classificar(clientes, REF), historico, REF)
    hoje, semana = cartao.linhas
    assert hoje.chaves == {"prioridade": "hoje", "vendedor": "ana-lima"}
    assert hoje.celulas[2].fundo == "critico"
    assert semana.celulas[4].pill is not None
    assert semana.celulas[4].pill.rotulo == "Esta semana"  # type: ignore[union-attr]
    # alguém para ligar hoje: o sinal do cartão é crítico; a leitura vai na nota
    assert (cartao.status, cartao.chamada) == ("critico", None)
    soma = clientes[0].compra_mensal + clientes[1].compra_mensal
    assert cartao.nota == (
        f"2 clientes que compravam {moeda(soma)} por mês estão parados há 2 vezes o próprio "
        "ciclo ou mais. 1 pede ligação hoje."
    )
    # a linha abre as compras de 12 meses, com o mês da referência pela metade
    assert hoje.abre is not None
    grupos = hoje.abre.grafico.grupos  # type: ignore[union-attr]
    assert len(grupos) == 12
    assert grupos[-1].titulo == "outubro de 2026 (até 12/10)"
    assert grupos[-2].barras[0].estilo == "serie"
    # abaixo da metade da média: laranja, nunca vermelho (barra contra a referência)
    assert grupos[-1].barras[0].estilo == "atencao"
    assert [i.nome for i in hoje.abre.legenda or []] == [
        "Compras do mês",
        "Abaixo de meia média",
        "Compra média por mês",
    ]
    assert hoje.abre.subtitulo == (
        "Fortaleza · vendedor Ana Lima · compra a cada 10 dias · outubro até 12/10"
    )


def test_lista_por_segmento_inteira_e_a_primeira_pagina_no_cartao() -> None:
    d = carteira_ficticia()
    muitos = [
        Cliente(f"x{i:03d}", f"X{i}", None, None, D(10_000 + i), None, 20, 20, REF, REF)
        for i in range(230)
    ]
    clientes = d.clientes + muitos
    rfv = classificar(clientes, REF)

    inteira = lista_segmentos_completa(clientes, rfv, REF)
    # todos os clientes, da maior venda para a menor
    assert len(inteira.linhas) == inteira.total == len(clientes)
    valores = [c.valor for c in sorted(clientes, key=lambda c: -c.valor)]
    assert [x.celulas[2].ordem for x in inteira.linhas] == [float(v) for v in valores]

    cartao = lista_segmentos(clientes, rfv, REF)
    assert cartao.paginada is not None
    assert cartao.paginada.por_pagina == POR_PAGINA == 50
    assert cartao.limite is None
    assert cartao.linhas == inteira.linhas[:POR_PAGINA]
    assert cartao.total == len(clientes)
    # o segmento antes do vendedor, na ordem da matriz, com o id das chaves das linhas
    segmento, vendedor = cartao.filtros or []
    assert (segmento.id, segmento.rotulo, segmento.todos) == (
        "segmento",
        "Segmento",
        "Todos os segmentos",
    )
    assert [(o.id, o.rotulo) for o in segmento.opcoes] == [(s.id, s.nome) for s in SEGMENTOS]
    assert segmento.opcoes[0].rotulo == "Campeões"
    assert segmento.opcoes[-1].rotulo == "Perdidos"
    assert {(x.chaves or {})["segmento"] for x in inteira.linhas} <= {s.id for s in SEGMENTOS}
    # o vendedor tem as opções da carteira inteira, não só da primeira página
    assert [o.rotulo for o in vendedor.opcoes] == ["Ana Lima", "Bruno Sá", "Carla Melo"]


def test_retencao_por_safra_contra_a_media_da_idade() -> None:
    def nos_meses(*meses: int) -> dict[date, MesCliente]:
        return {
            date(2026, m, 1): MesCliente(D(1), date(2026, m, 5), date(2026, m, 5)) for m in meses
        }

    historico = {"a": nos_meses(1, 2, 3), "b": nos_meses(1, 3), "c": nos_meses(2, 3)}
    lista = [Safra(date(2026, 1, 1), ("a", "b")), Safra(date(2026, 2, 1), ("c",))]
    linhas = retencao_safras(lista, historico, date(2026, 4, 15))
    assert [x.retencao for x in linhas] == [{1: 50, 2: 100}, {1: 100}]

    cartao = tabela_retencao(linhas)
    assert isinstance(cartao, CartaoTabela)
    assert [c.rotulo for c in cartao.colunas] == ["Safra", "Entraram", "M1", "M2"]
    # a legenda só com as cores que aparecem
    assert [i.nome for i in cartao.legenda or []] == ["Na média ou acima", "Mais de 4 p.p. abaixo"]
    jan, fev = cartao.linhas
    # M1 de janeiro: 50% contra a média de 75%
    assert [c.fundo for c in jan.celulas[2:]] == ["critico", "saudavel"]
    assert fev.celulas[3].valor is None
    assert (cartao.nota, cartao.rodape) == (None, None)
    # as safras ficam em sequência: o cabeçalho não ordena
    assert cartao.ordenar is False


def test_ativos_compara_as_safras_antigas_com_as_recentes() -> None:
    def compras(*dias: date) -> dict[date, MesCliente]:
        return {d.replace(day=1): MesCliente(D(1), d, d) for d in dias}

    historico = {
        "a": compras(date(2026, 1, 10)),
        "b": compras(date(2026, 2, 10), date(2026, 4, 20)),
        "c": compras(date(2026, 3, 5), date(2026, 6, 1)),
        "d": compras(date(2026, 4, 2)),
    }
    lista = [Safra(date(2026, m, 1), (x,)) for m, x in zip((1, 2, 3, 4), "abcd", strict=True)]
    cartao = grafico_ativos(lista, historico, date(2026, 8, 31))
    assert cartao is not None
    assert [i.nome for i in cartao.legenda or []] == ["Safras de jan a fev", "Safras de mar a abr"]
    grafico = cartao.graficos[0].grafico
    antigas, recentes = grafico.series  # type: ignore[union-attr]
    assert antigas.valores == [50, 50, 0, 0, 0, None]
    assert recentes.valores == [50, 50, 0, None, None, None]
    assert (cartao.rodape, cartao.status) == (None, None)


def test_ativos_com_as_safras_recentes_abaixo_no_3o_mes() -> None:
    def compras(*dias: date) -> dict[date, MesCliente]:
        return {d.replace(day=1): MesCliente(D(1), d, d) for d in dias}

    # as antigas seguem comprando; as recentes param logo
    historico = {
        "a": compras(date(2026, 1, 10), date(2026, 3, 10), date(2026, 4, 10)),
        "b": compras(date(2026, 2, 10), date(2026, 4, 10), date(2026, 5, 10)),
        "c": compras(date(2026, 3, 5)),
        "d": compras(date(2026, 4, 2)),
    }
    lista = [Safra(date(2026, m, 1), (x,)) for m, x in zip((1, 2, 3, 4), "abcd", strict=True)]
    cartao = grafico_ativos(lista, historico, date(2026, 8, 31))
    assert cartao is not None
    assert cartao.status == "atencao"
    assert _texto(cartao.rodape) == (
        "As safras recentes ficam menos: no 3º mês, 0% das de março a abril seguiam ativas, "
        "contra 100% das de janeiro a fevereiro."
    )


def test_presenca_por_cidade_com_a_nota_dos_sem_cidade() -> None:
    def cliente(codigo: str, cidade: str | None, recente: int, antes: int) -> Cliente:
        return Cliente(
            codigo, codigo, cidade, None, D(recente + antes), None, 1, 1, REF, REF,
            valor3=D(recente), valor3_antes=D(antes),
        )  # fmt: skip

    cartao = cartao_cidades(
        [
            cliente("1", "Fortaleza", 600, 500),
            cliente("2", "Caucaia", 400, 500),
            cliente("3", None, 261_000, 0),
        ]
    )
    assert cartao is not None
    assert [(x.rotulo, x.valores) for x in cartao.linhas] == [
        ("Fortaleza", (D(50), D(60))),
        ("Caucaia", (D(50), D(40))),
    ]
    assert cartao.nota == (
        "R$ 261 mil das vendas dos últimos 3 meses são de clientes sem cidade no cadastro e "
        "ficam fora da conta."
    )


def test_devolucoes_contra_as_compras_do_cliente_e_o_motivo_que_mais_aparece() -> None:
    clientes = {
        c.codigo: c
        for c in [
            Cliente("1", "Um", "Fortaleza", "Ana", D(1), None, 1, 1, REF, REF, valor3=D(10_000)),
            Cliente("2", "Dois", None, "Bruno", D(1), None, 1, 1, REF, REF, valor3=D(100_000)),
        ]
    }
    cartao = lista_devolucoes(
        [
            Devolucao("1", D(600), 3, "AVARIA NO TRANSPORTE"),
            Devolucao("2", D(2500), 2, "Avaria no transporte"),
            Devolucao("9", D(100), 0, None),
            Devolucao(None, D(800), 1, None),
        ],
        clientes,
        D(200_000),
    )
    assert isinstance(cartao, CartaoLista)
    assert [x.id for x in cartao.linhas] == ["2", "1", "9"]
    dois, um, nove = cartao.linhas
    # 2.500 de 100 mil = 2,5%: âmbar; 600 de 10 mil = 6%: vermelho
    assert (dois.celulas[2].fundo, um.celulas[2].fundo) == ("atencao", "critico")
    # cliente sem venda nos 3 meses: sem percentual
    assert nove.celulas[2].valor == "—"
    assert dois.chaves == {"motivo": "avaria-no-transporte", "vendedor": "bruno"}
    # a leitura (era a chamada) e o total da empresa, que conta também a devolução sem
    # cliente, na nota
    assert cartao.chamada is None
    assert cartao.nota == (
        "Avaria no transporte é o motivo principal de 2 dos 3 clientes que mais devolveram: "
        "R$ 3,1 mil em 3 meses. Devoluções da empresa nos últimos 3 meses: R$ 4 mil, 2,0% das "
        "vendas."
    )


def test_referencia_e_a_carga_ou_o_fim_do_mes_fechado() -> None:
    carga = UltimaCarga(REF, None)
    assert referencia(None, carga) == REF
    assert referencia(date(2026, 10, 1), carga) == REF
    assert referencia(date(2026, 8, 1), carga) == date(2026, 8, 31)


def test_listas_compridas_com_o_ver_mais() -> None:
    conteudo = montar_conteudo(carteira_ficticia(), {})
    limites = {c.id: getattr(c, "limite", None) for c in conteudo.cartoes}
    assert (
        limites["sem-comprar"],
        limites["presenca-cidade"],
        limites["devolucoes-cliente"],
    ) == (10, 10, 10)
    # as faixas fixas do tempo sem comprar ficam sem
    assert limites["inatividade"] is None


def test_presenca_por_cidade_manda_todas_da_maior_para_a_menor() -> None:
    clientes = [
        SimpleNamespace(cidade=f"Cidade {i:02}", valor3=Decimal(100 * i), valor3_antes=Decimal(50))
        for i in range(1, 13)
    ]
    cartao = carteira.cartao_cidades(cast(Any, clientes))
    assert cartao is not None
    # as 12, sem o "Outras N cidades" de antes: o front mostra as 10 primeiras
    assert [x.rotulo for x in cartao.linhas] == [f"Cidade {i:02}" for i in range(12, 0, -1)]
    assert cartao.limite == 10


def test_painel_inteiro_com_a_carteira_ficticia() -> None:
    d = carteira_ficticia()
    conteudo = montar_conteudo(d, {})
    assert [c.id for c in conteudo.cartoes] == [
        "matriz-rfv",
        "clientes-segmento",
        "sem-comprar",
        "entraram-sairam",
        "inatividade",
        "retencao",
        "presenca-cidade",
        "curva-abc-clientes",
        "devolucoes-cliente",
    ]
    # os pares da grade: 7 + 5
    assert [c.largura for c in conteudo.cartoes] == [12, 12, 12, 7, 5, 7, 5, 12, 12]
    # o topo no padrão M3.8: 4 cartões pequenos, sem os kpis antigos
    assert conteudo.kpis == []
    assert [(i.rotulo, i.status) for i in conteudo.destaques] == [
        ("Clientes ativos", "atencao"),
        ("Valiosos em risco", "critico"),
        ("Campeões", None),
        ("Hibernando ou perdidos", None),
    ]
    for item in conteudo.destaques:
        assert isinstance(item, ItemVgx)
        assert len(item.rotulo) <= 24
        assert len(f"{item.delta or ''} {item.curto or ''}") <= 34
        assert item.explicacao
        # regra só onde há status
        assert (item.regra is not None) == (item.status is not None)
    ativos = conteudo.destaques[0]
    assert isinstance(ativos, ItemVgx)
    assert (ativos.delta, ativos.delta_ruim, ativos.curto) == ("−1", True, "em 30/09 eram 49")
    assert ativos.tendencia is not None
    assert ativos.tendencia.rotulos == ["mai-26", "jun-26", "jul-26", "ago-26", "set-26", "out-26"]
    assert ativos.tendencia.real[-1] == ativos.valor.valor  # type: ignore[union-attr]
    # todos os cartões no cabeçalho do padrão, com a explicação e sem a caixa colorida
    for c in conteudo.cartoes:
        assert c.explicacao
        assert len(c.titulo) <= (34 if c.largura <= 5 else 48 if c.largura <= 8 else 72)
        if isinstance(c, CartaoClAbc):
            # o `cl-abc` (padrão de toda curva ABC) já nasce no padrão, sem esses campos
            assert c.explicacao_simples
            continue
        assert (c.cabecalho, c.chamada) == ("vgx", None)
        assert c.subtitulo is None or len(c.subtitulo) <= 90
        assert all(len(i.nome) <= 22 for i in c.legenda or [])
    # barras sem vermelho no tempo sem comprar
    inatividade = next(c for c in conteudo.cartoes if c.id == "inatividade")
    assert isinstance(inatividade, CartaoBarrasHorizontais)
    assert [i.status for i in inatividade.itens] == ["atencao", "atencao", None, None]
    rfv = conteudo.cartoes[0]
    # a grade conta todos os clientes da análise
    total = sum(q.clientes.valor for linha in rfv.grade for q in linha)  # type: ignore[union-attr]
    assert total == len(d.clientes)
    segmento = conteudo.cartoes[1]
    assert isinstance(segmento, CartaoLista)
    assert segmento.segmento is not None
    assert sum(segmento.segmento.totais.values()) == segmento.total == len(d.clientes)
    assert [f.id for f in conteudo.filtros] == ["retencao"]
    assert conteudo.aviso is not None

    ativos = montar_conteudo(d, {"retencao": "ativos"})
    assert next(c for c in ativos.cartoes if c.id == "retencao").tipo == "graficos"


def test_sem_cliente_nenhum_cartao() -> None:
    assert montar_conteudo(DadosCarteira(ref=REF, inicio=None), {}).cartoes == []


def _curva(d: DadosCarteira) -> CartaoClAbc:
    cartao = next(c for c in montar_conteudo(d, {}).cartoes if c.id == "curva-abc-clientes")
    assert "(a curva A) são poucos" in (cartao.explicacao_simples or "")
    assert "cinza" not in (cartao.explicacao_simples or "")
    assert isinstance(cartao, CartaoClAbc)
    # valida no schema do `cl-abc`, como o front recebe
    json = cartao.model_dump(mode="json", by_alias=True, exclude_defaults=True)
    assert json["tipo"] == "cl-abc"
    assert isinstance(TypeAdapter(Cartao).validate_python(json), CartaoClAbc)
    return cartao


def _confere_pareto(cartao: CartaoClAbc) -> None:
    p = cartao.pareto
    n = len(p.nomes)
    assert len(p.receitas) == len(p.acumulado) == len(p.classes) == n
    assert all(a <= b for a, b in itertools.pairwise(p.acumulado))
    assert p.acumulado[-1] == 100
    assert all(a >= b for a, b in itertools.pairwise(p.receitas))
    assert sum(k.itens for k in cartao.classes) == n
    for campo in ("pct_itens", "pct_receita", "pct_margem"):
        valores = [getattr(k, campo) for k in cartao.classes]
        assert all(v is None for v in valores) or sum(valores) == 100, campo
    # os cortes no fim de cada curva menos a última
    fins = list(itertools.accumulate(k.itens for k in cartao.classes))[:-1]
    assert [m.apos for m in p.cortes] == fins
    for m in p.cortes:
        assert p.classes[m.apos - 1] != p.classes[m.apos]


def test_curva_abc_de_clientes_no_padrao_cl_abc() -> None:
    d = carteira_ficticia()
    cartao = _curva(d)
    _confere_pareto(cartao)
    assert (cartao.largura, cartao.titulo, cartao.status) == (12, "Curva ABC de clientes", None)
    assert [k.id for k in cartao.classes] == ["A", "B", "C"]
    assert [k.acao for k in cartao.classes] == ["Proteger", "Desenvolver", "Custo baixo"]
    a, b, c = cartao.classes
    n = len(d.clientes)
    assert [x.id for x in cartao.linhas] == ["itens", "receita", "margem"]
    assert cartao.linhas[0].total == f"{n} clientes"
    assert cartao.linhas[1].total == moeda(sum((x.valor for x in d.clientes), D(0)))
    assert a.rotulo_itens == f"{a.itens} clientes"
    assert a.zona == f"A · {a.itens} clientes"
    # a A com a margem; a B e a C com o que fazer
    assert a.texto.startswith("Compram R$ ")
    assert ", com margem de 30,0%." in a.texto
    assert b.texto.endswith("Dá para subir para A com mix e frequência.")
    assert c.texto.endswith("Televendas e pedido mínimo.")
    # todas as vendas com 30% de margem: a fatia da margem é a da receita
    assert [k.pct_margem for k in cartao.classes] == [k.pct_receita for k in cartao.classes]
    # mais de 20 clientes: os 10 primeiros marcados
    assert cartao.pareto.destaque is not None
    assert cartao.pareto.destaque.apos == 10
    assert cartao.blocos.itens.leitura[0].texto.startswith("Os 10 primeiros clientes fazem ")
    assert cartao.blocos.peso.leitura[0].texto == (
        f"{a.pct_itens}% dos clientes fazem {a.pct_receita}% da receita"
    )
    assert cartao.rotulos.itens == "Clientes"
    # a venda de 13 meses começa depois do começo da janela de 3 meses antes: sem o "mudou"
    assert curva_antes(d) is None
    assert all(k.mudou is None for k in cartao.classes)


def test_curva_abc_de_clientes_sem_custo() -> None:
    vendas: list[Venda] = [
        (f"{i:02d}", date(2026, 9, 1 + i), D(1000 * (i + 1)), None, f"p{i}") for i in range(6)
    ]
    cartao = _curva(de_vendas(vendas))
    _confere_pareto(cartao)
    assert all(k.pct_margem is None for k in cartao.classes)
    assert [x.id for x in cartao.linhas] == ["itens", "receita"]
    assert "margem" not in cartao.classes[0].texto
    assert cartao.blocos.peso.leitura[1].texto == "."
    assert "a margem não aparece" in (cartao.explicacao or "")
    # até 20 clientes, sem os 10 primeiros marcados
    assert cartao.pareto.destaque is None


def test_curva_abc_de_clientes_com_poucos_clientes_fica_de_fora() -> None:
    for n in (0, 2):
        vendas: list[Venda] = [
            (f"{i}", date(2026, 9, 1), D(1000), D(700), f"p{i}") for i in range(n)
        ]
        d = de_vendas(vendas)
        assert curva_abc(d.clientes) is None
        ids = [c.id for c in montar_conteudo(d, {}).cartoes]
        assert "curva-abc-clientes" not in ids


def test_curva_abc_de_clientes_com_quem_entrou_e_saiu_em_3_meses() -> None:
    def vendas(com_inicio: bool) -> list[Venda]:
        v: list[Venda] = [
            # só nos 12 meses terminados 3 meses antes: era A e saiu
            ("a", date(2025, 8, 1), D(10_000), D(7_000), "a1"),
            # só nos 12 meses de agora: entrou na A
            ("b", date(2026, 9, 1), D(5_000), D(3_500), "b1"),
        ]
        for k in ("c", "d", "e"):
            v += [
                (k, date(2025, 7, 20), D(100), D(70), f"{k}1"),
                (k, date(2026, 9, 2), D(100), D(70), f"{k}2"),
            ]
        if com_inicio:
            # a venda lida desde o começo da janela de antes (12/07/2025)
            v.append(("f", date(2025, 7, 1), D(1), D(1), "f1"))
        return v

    d = de_vendas(vendas(True))
    assert curva_antes(d) == {"a": "A", "c": "C", "d": "C", "e": "C"}
    cartao = _curva(d)
    assert [(k.id, k.mudou) for k in cartao.classes] == [
        ("A", "1 entrou e 1 saiu em 3 meses"),
        ("C", None),
    ]
    # o que muda é só o "mudou"
    curva = curva_abc(d.clientes)
    assert curva is not None
    assert all(k.mudou is None for k in cartao_curva(curva).classes)

    # sem a venda lida desde o começo da janela, todo cliente pareceria novo: sem o "mudou"
    sem = _curva(de_vendas(vendas(False)))
    assert all(k.mudou is None for k in sem.classes)


# ---------- a rota ----------

USUARIO = UUID("d1000000-0000-4000-8000-00000000000a")
CLIENTE = UUID("c1000000-0000-4000-8000-00000000000a")
EMPRESA = UUID("e1000000-0000-4000-8000-0000000000a1")
LOJA = UUID("e1000000-0000-4000-8000-0000000000a2")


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
                # True: o perfil vê dado nominal
                "perfis_tela": {str(CLIENTE): self.estado["nominal"]},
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
        "nominal": True,
        "carga": UltimaCarga(REF, datetime(2026, 10, 12, 12, tzinfo=UTC)),
        "dados": carteira_ficticia(),
    }

    def preler(sessao: Any, cliente_id: Any, *, com_meses: bool = False) -> Inicio:
        return Inicio(
            carga=e["carga"],
            cliente=ClienteMoldura(nome="Alfa", sigla="AL", logo_url=None),
            meses=[
                MesComDados(date(2026, 10, 1), REF),
                MesComDados(date(2026, 9, 1), date(2026, 9, 30)),
            ]
            if com_meses
            else None,
            versao="",
        )

    monkeypatch.setattr(paineis, "preler", preler)
    for modulo in (paineis, preleitura):
        monkeypatch.setattr(modulo, "consultas_adiantadas", lambda conn, **_: {})

    def ler_dados(ctx: Any, ref: date) -> Any:
        e["lido"] = (ctx.empresas, ref)
        return e["dados"]

    monkeypatch.setattr(carteira, "ler_dados", ler_dados)
    return e


@pytest.fixture
def client(estado: dict[str, Any]) -> Iterator[TestClient]:
    app = create_app()
    settings = get_settings().model_copy(update={"visao_geral_cache_segundos": 0})

    def sessao() -> Sessao:
        s = Sessao(
            conn=_Conexao(estado),  # type: ignore[arg-type]
            usuario=UsuarioToken(id_autenticacao=UUID(int=1)),
        )
        # as linhas de seg.log_acesso de cada requisição (aqui ninguém grava)
        estado.setdefault("sessoes", []).append(s)
        return s

    app.dependency_overrides[get_sessao] = sessao
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


def test_rota_monta_a_carteira_com_o_escopo(client: TestClient, estado: dict[str, Any]) -> None:
    r = client.get("/api/telas/carteira")

    assert r.status_code == 200
    corpo = PainelPayload.model_validate(r.json())
    assert corpo.tela == "carteira"
    assert estado["lido"] == ((EMPRESA,), REF)
    assert [c.tipo for c in corpo.cartoes][:3] == ["rfv", "lista", "lista"]
    assert r.json()["escopo"] == {
        "setores": ["distribuidora"],
        "rotulo": "Este painel soma só a Distribuidora",
    }
    # a chave da retenção mora no cartão dela
    assert [(f.id, f.cartao, f.padrao) for f in corpo.filtros] == [
        ("retencao", "retencao", "safra")
    ]
    # padrão M3.8: todos os cartões com o "i"
    assert all(c.explicacao for c in corpo.cartoes)
    assert corpo.kpis == []
    assert len(corpo.destaques) == 4


def test_mes_fechado_termina_no_ultimo_dia(client: TestClient, estado: dict[str, Any]) -> None:
    assert client.get("/api/telas/carteira", params={"mes": "2026-09"}).status_code == 200
    assert estado["lido"][1] == date(2026, 9, 30)


def test_retencao_ativos_e_filtro_invalido(client: TestClient) -> None:
    r = client.get("/api/telas/carteira", params={"retencao": "ativos"})
    assert r.status_code == 200
    (retencao,) = [c for c in r.json()["cartoes"] if c["id"] == "retencao"]
    assert retencao["tipo"] == "graficos"
    r = client.get("/api/telas/carteira", params={"retencao": "outra"})
    assert (r.status_code, r.json()) == (422, {"detail": "Filtro inválido."})


def test_sem_unidade_pedida_do_setor_so_o_aviso(client: TestClient, estado: dict[str, Any]) -> None:
    estado["unidades"] = {EMPRESA: "distribuidora", LOJA: "varejo"}
    corpo = client.get("/api/telas/carteira", params={"unidades": str(LOJA)}).json()
    assert "lido" not in estado
    assert (corpo["cartoes"], corpo["kpis"]) == ([], [])
    assert corpo["aviso"]["texto"] == [
        {
            "texto": "Carteira de clientes é um painel da Distribuidora. Volta quando ela "
            "estiver marcada em Negócios."
        }
    ]


def test_sem_distribuidora_ou_sem_dado_nominal_403(
    client: TestClient, estado: dict[str, Any]
) -> None:
    estado["unidades"] = {EMPRESA: "varejo"}
    assert client.get("/api/telas/carteira").status_code == 403
    # mostra clientes e vendedores: só para quem vê dado nominal
    estado["unidades"] = {EMPRESA: "distribuidora"}
    estado["nominal"] = False
    r = client.get("/api/telas/carteira")
    assert (r.status_code, r.json()) == (403, {"detail": "Acesso negado."})


def test_sem_vendas_com_cliente_vazio(client: TestClient, estado: dict[str, Any]) -> None:
    estado["dados"] = None
    corpo = client.get("/api/telas/carteira").json()
    assert (corpo["cartoes"], corpo["filtros"]) == ([], [])


def _log(estado: dict[str, Any]) -> tuple[Any, ...]:
    """A linha de seg.log_acesso da última requisição."""
    (linha,) = estado["sessoes"][-1].logs
    return tuple(linha)


# ---------- a lista em páginas (GET .../cartoes/clientes-segmento/linhas) ----------

LINHAS = "/api/telas/carteira/cartoes/clientes-segmento/linhas"


def _demo(client: TestClient) -> None:
    app: Any = client.app
    demo = get_settings().model_copy(
        update={"visao_geral_demo": True, "visao_geral_cache_segundos": 0}
    )
    app.dependency_overrides[get_settings] = lambda: demo


def _ids(corpo: dict[str, Any]) -> list[str]:
    return [x["id"] for x in corpo["linhas"]]


def test_linhas_paginam_a_carteira_inteira(client: TestClient, estado: dict[str, Any]) -> None:
    cartao = next(
        c
        for c in client.get("/api/telas/carteira").json()["cartoes"]
        if c["id"] == "clientes-segmento"
    )
    clientes = estado["dados"].clientes
    assert cartao["paginada"] == {"porPagina": 50}
    assert "limite" not in cartao
    assert len(cartao["linhas"]) == 50
    assert cartao["total"] == len(clientes) > 50
    del estado["lido"]

    r = client.get(
        LINHAS, params={"mes": "2026-09", "unidades": str(EMPRESA), "retencao": "ativos"}
    )
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    corpo = r.json()
    # a página 1 sem nada é a do cartão (com o mesmo mês)
    assert (corpo["total"], corpo["pagina"], corpo["porPagina"]) == (len(clientes), 1, 50)
    assert estado["lido"] == ((EMPRESA,), date(2026, 9, 30))
    assert _log(estado)[4:6] == ("COM-04:clientes-segmento:linhas", "permitido")

    p1, p2 = (client.get(LINHAS, params={"pagina": n}).json() for n in (1, 2))
    assert p1["linhas"] == cartao["linhas"]
    assert len(p2["linhas"]) == len(clientes) - 50
    assert not set(_ids(p1)) & set(_ids(p2))
    # além do fim: sem linhas, com o total
    assert client.get(LINHAS, params={"pagina": 3}).json() == {
        "linhas": [],
        "total": len(clientes),
        "pagina": 3,
        "porPagina": 50,
    }


def test_linhas_com_segmento_vendedor_busca_e_ordem(
    client: TestClient, estado: dict[str, Any]
) -> None:
    clientes = estado["dados"].clientes
    rfv = classificar(clientes, REF)
    segmento = rfv[clientes[0].codigo].segmento
    do_segmento = {c.codigo for c in clientes if rfv[c.codigo].segmento == segmento}

    corpo = client.get(LINHAS, params={"filtro": f"segmento:{segmento}"}).json()
    assert set(_ids(corpo)) == do_segmento
    assert corpo["total"] == len(do_segmento)

    # dois filtros juntos (o vendedor é o slug do nome)
    corpo = client.get(
        LINHAS, params={"filtro": [f"segmento:{segmento}", "vendedor:ana-lima"]}
    ).json()
    assert {x["chaves"]["vendedor"] for x in corpo["linhas"]} <= {"ana-lima"}
    assert {x["chaves"]["segmento"] for x in corpo["linhas"]} <= {segmento}

    # busca na cidade, sem acento e sem caixa
    corpo = client.get(LINHAS, params={"busca": "EUSEBIO"}).json()
    assert corpo["total"] > 0
    assert all(x["celulas"][0]["sub"] == "Eusébio" for x in corpo["linhas"])

    # coluna "Sem comprar" (4), do maior para o menor
    corpo = client.get(LINHAS, params={"ordem": 4, "direcao": "desc"}).json()
    dias = [x["celulas"][4]["ordem"] for x in corpo["linhas"]]
    assert dias == sorted(dias, reverse=True)
    assert dias[0] == max(float(c.dias_sem(REF)) for c in clientes)


@pytest.mark.parametrize(
    ("params", "detalhe"),
    [
        ({"ordem": 7}, "Coluna sem ordem."),
        ({"filtro": "retencao:ativos"}, "Filtro desconhecido: retencao."),
        ({"filtro": "segmento:outro"}, "Filtro inválido."),
        ({"filtro": "segmento"}, "Filtro inválido."),
    ],
)
def test_linhas_parametro_errado_422(
    client: TestClient, params: dict[str, Any], detalhe: str
) -> None:
    r = client.get(LINHAS, params=params)
    assert (r.status_code, r.json()) == (422, {"detail": detalhe})


def test_linhas_parametro_fora_do_formato_422(client: TestClient) -> None:
    for params in ({"pagina": 0}, {"direcao": "cima"}, {"mes": "2026-08"}):
        assert client.get(LINHAS, params=params).status_code == 422


def test_linhas_negadas_como_a_tela(client: TestClient, estado: dict[str, Any]) -> None:
    estado["nominal"] = False
    r = client.get(LINHAS)
    assert (r.status_code, r.json()) == (403, {"detail": "Acesso negado."})
    assert _log(estado)[4:7] == ("COM-04:clientes-segmento:linhas", "negado", 6)
    assert "lido" not in estado
    estado["nominal"] = True
    estado["unidades"] = {EMPRESA: "varejo"}
    assert client.get(LINHAS).status_code == 403


def test_linhas_vazias_sem_dados_sem_carga_ou_fora_do_setor(
    client: TestClient, estado: dict[str, Any]
) -> None:
    vazia = {"linhas": [], "total": 0, "pagina": 1, "porPagina": 50}
    estado["dados"] = None
    assert client.get(LINHAS).json() == vazia
    estado["carga"] = None
    assert client.get(LINHAS).json() == vazia
    estado["unidades"] = {EMPRESA: "distribuidora", LOJA: "varejo"}
    assert client.get(LINHAS, params={"unidades": str(LOJA)}).json() == vazia


def test_linhas_demo(client: TestClient, estado: dict[str, Any]) -> None:
    _demo(client)
    cartoes = client.get("/api/telas/carteira").json()["cartoes"]
    cartao = next(c for c in cartoes if c["id"] == "clientes-segmento")
    assert cartao["paginada"] == {"porPagina": 50}
    assert [f["id"] for f in cartao["filtros"]] == ["segmento", "vendedor"]

    p1 = client.get(LINHAS).json()
    assert p1["linhas"] == cartao["linhas"]
    assert p1["total"] == cartao["total"] == 2180
    risco = client.get(LINHAS, params={"filtro": "segmento:risco"}).json()
    assert risco["total"] == cartao["segmento"]["totais"]["risco"]
    assert {x["chaves"]["segmento"] for x in risco["linhas"]} == {"risco"}
    assert client.get(LINHAS, params={"busca": "atacadão nordeste"}).json()["total"] == 1
