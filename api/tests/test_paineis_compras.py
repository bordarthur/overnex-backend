"""Painel Compras (CMP-01): as regras e a rota — sem banco."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.db import Sessao, get_sessao
from app.main import create_app
from app.seguranca.auth import UsuarioToken
from app.telas import preleitura
from app.telas.moldura import Cliente, UltimaCarga
from app.telas.padrao import ItemVgx
from app.telas.paineis import base, compras
from app.telas.paineis import router as paineis
from app.telas.paineis.compras import (
    Caixa,
    CompraFornecedorProduto,
    DadosCompras,
    MesCompras,
    alerta_caixa,
    cartao_mensal,
    cartao_pareto,
    efeito_caixa,
    entrega,
    fornecedores,
    liberam,
    montar_conteudo,
    serie_mensal,
    sugestoes,
    tabela_negociar,
)
from app.telas.paineis.contrato import CartaoLista, PainelPayload
from app.telas.paineis.estoque import SEM_FAMILIA, Produto
from app.telas.preleitura import Inicio
from app.telas.visao_geral.vendas import mes_menos

D = Decimal
REF = date(2026, 10, 12)


def _texto(trechos: Any) -> str:
    return "".join(t.texto for t in trechos or [])


def _produto(
    codigo: str,
    estoque: int,
    *,
    secao: str = "BOVINOS",
    faturado: int = 100_000,
    quilos: Decimal | None = None,
    dias: int = 15,
    venda_dia: int = 0,
) -> Produto:
    return Produto(
        codigo=codigo,
        nome=f"Produto {codigo}",
        familia="Cortes",
        secao=secao,
        faturado=D(faturado),
        custo_vendas=D(faturado) * D("0.7"),
        estoque=D(estoque),
        dias_ideais=D(dias),
        ultima_venda=REF,
        quilos=quilos,
        venda_dia=D(venda_dia),
    )


def dados_ficticios() -> DadosCompras:
    """O Contrafilé e o Peito de frango do mockup, mais 12 fornecedores e 13 meses."""
    produtos = [
        # 29 mil a custo, vendido a peso: 726,8 kg a R$ 39,90
        # a venda por dia do Estoque (60 dias) igual à dos 3 meses
        _produto("contrafile", 29_000, quilos=D("726.817"), venda_dia=14_500),
        _produto("peito", 68_000, secao="AVES", dias=12, venda_dia=14_170),
        _produto("queijo", 5_000, secao="LATICINIOS", faturado=20_000, venda_dia=100),
    ]
    # custo vendido nos 92 dias da janela
    venda3 = {"contrafile": D(14_500) * 92, "peito": D(14_170) * 92, "queijo": D(100) * 92}
    compras_ = [
        CompraFornecedorProduto("F01", "contrafile", D(7_200_000), D(18 * 7_200_000), D(7_200_000)),
        CompraFornecedorProduto("F02", "peito", D(4_800_000), D(14 * 4_800_000), D(4_800_000)),
        CompraFornecedorProduto("F03", "queijo", D(3_600_000), D(45 * 3_600_000), D(3_600_000)),
        *(
            CompraFornecedorProduto(f"F{i:02d}", "queijo", D(1_000_000 - 50_000 * i), D(0), D(0))
            for i in range(4, 13)
        ),
    ]
    atual = REF.replace(day=1)
    meses = {mes_menos(atual, k): MesCompras(D(2_400_000 + 10_000 * k), 40) for k in range(1, 13)}
    meses[atual] = MesCompras(D(2_530_000), 46)
    return DadosCompras(
        ref=REF,
        produtos=produtos,
        venda3=venda3,
        dias3=92,
        compras=compras_,
        meses=meses,
        transito={"peito": D(60_000)},
        custo_unitario={"contrafile": D("39.90")},
        prazo_recente=D(24),
        prazo_anterior=D(24),
        prazo_clientes=D(31),
        nomes={"F01": "Frigorífico Boi Bom", "F02": "Avícola Sertão", "F03": "Queijaria"},
        entrega={"F02": D(1)},
    )


def _caixa(saldo: int, minimo: int | None = 500_000) -> Caixa:
    dias = [REF + timedelta(days=i) for i in range(1, 61)]
    return Caixa(
        dias=dias,
        saldos=[D(saldo)] * 60,
        minimo=None if minimo is None else D(minimo),
    )


# ---------- a regra ----------


def test_sugestao_a_conta_do_mockup() -> None:
    d = dados_ficticios()
    por_produto = {s.p.codigo: s for s in sugestoes(d, 15, D(1))}
    contrafile = por_produto["contrafile"]
    # 14.500 por dia × (2 de entrega + 15) − 29 mil de estoque = 217.500
    assert contrafile.venda_dia == 14_500
    assert (contrafile.dias_cobrir, contrafile.necessidade) == (17, 246_500)
    assert contrafile.valor == 217_500
    # ≈ 5.451 kg a R$ 39,90 por kg (o preço sai do estoque: 29 mil ÷ 726,8 kg)
    assert contrafile.quilos is not None
    assert round(contrafile.quilos) == 5451
    # mínimo: o ideal do Estoque (o estoque mínimo do BI), 15 dias; 2 dias de venda: abaixo
    assert (contrafile.dias_minimo, contrafile.minimo) == (D(15), 217_500)
    assert contrafile.cobertura == 2
    assert contrafile.abaixo
    # o pedido sai amanhã e vence no prazo do fornecedor principal (18 dias)
    assert contrafile.fornecedor is not None
    assert contrafile.fornecedor.nome == "Frigorífico Boi Bom"
    assert (contrafile.pedido, contrafile.vencimento) == (date(2026, 10, 13), date(2026, 10, 31))
    # o peito: 1 dia de entrega (parâmetro) e 60 mil em trânsito
    peito = por_produto["peito"]
    assert (peito.dias_cobrir, peito.transito) == (16, 60_000)
    assert peito.valor == D(14_170) * 16 - 68_000 - 60_000


def test_simular_muda_a_venda_e_nao_o_minimo() -> None:
    d = dados_ficticios()
    (base,) = [s for s in sugestoes(d, 15, D(1)) if s.p.codigo == "contrafile"]
    (mais,) = [s for s in sugestoes(d, 30, D("1.1")) if s.p.codigo == "contrafile"]
    assert mais.venda_simulada == D(14_500) * D("1.1")
    assert mais.valor == D(14_500) * D("1.1") * 32 - 29_000
    assert mais.minimo == base.minimo


def test_fornecedores_com_o_prazo_ponderado_e_o_que_fornece() -> None:
    lista = fornecedores(dados_ficticios())
    assert [f.codigo for f in lista[:3]] == ["F01", "F02", "F03"]
    assert (lista[0].prazo, lista[0].fornece) == (18, "bovinos")
    # sem vencimento nas compras, sem prazo
    assert lista[-1].prazo is None
    # sem cadastro, pelo código
    assert lista[-1].nome == "Fornecedor F12"


def test_pareto_com_o_corte_dos_80_e_os_outros() -> None:
    lista = fornecedores(dados_ficticios())
    cartao = cartao_pareto(lista, REF)
    assert cartao is not None
    total = sum(f.valor for f in lista)
    assert cartao.itens[0].participacao.valor == round(lista[0].valor / total * 100, 2)
    assert cartao.itens[-1].acumulado.valor == 100
    assert cartao.corte is not None
    acumulado = D(0)
    for i, f in enumerate(lista, start=1):
        acumulado += f.valor / total * 100
        if acumulado >= 80:
            assert cartao.corte.posicao == i
            break
    assert cartao.outros is not None
    assert cartao.outros.rotulo == "Outros 2 fornecedores"
    assert _texto(cartao.destaque.texto if cartao.destaque else None).startswith(
        "das compras com os 3 maiores; "
    )


def test_caixa_cabe_aperta_ou_nao_cabe() -> None:
    lista = sugestoes(dados_ficticios(), 15, D(1))
    total = sum(s.valor for s in lista)
    # sobra muito: cabe
    folgado = efeito_caixa(_caixa(10_000_000), lista)
    assert folgado is not None
    assert folgado.status == "saudavel"
    assert folgado.depois[0] == 10_000_000 - total
    # fica entre o mínimo e 20% acima: aperta
    apertado = efeito_caixa(_caixa(int(total) + 550_000), lista)
    assert apertado is not None
    assert apertado.status == "atencao"
    alerta = alerta_caixa(lista, apertado)
    assert alerta is not None
    assert _texto(alerta.texto).startswith("Cabe, mas aperta o caixa. Os pagamentos vencem de ")
    assert _texto(alerta.texto).endswith("perto do caixa mínimo de R$ 500 mil.")
    # abaixo do mínimo: não cabe
    curto = efeito_caixa(_caixa(int(total)), lista)
    assert curto is not None
    assert curto.status == "critico"
    # sem caixa mínimo, a régua é o zero
    sem_minimo = efeito_caixa(_caixa(int(total) + 1, minimo=None), lista)
    assert sem_minimo is not None
    assert sem_minimo.status == "saudavel"


def test_busca_da_sugestao_pelo_nome_pela_familia_e_pelo_codigo() -> None:
    d = dados_ficticios()
    contrafile, peito, queijo = d.produtos
    d.produtos = [
        replace(contrafile, nome="Acém", familia="Dianteiro", codigo="contrafile"),
        replace(peito, familia=SEM_FAMILIA),
        queijo,
    ]
    lista = next(c for c in montar_conteudo(d, {}).cartoes if c.id == "sugestao")
    assert isinstance(lista, CartaoLista)
    assert {x.id: x.busca for x in lista.linhas} == {
        "contrafile": "Acém Dianteiro contrafile",
        # "Sem família" não é nome de família: fica fora da busca
        "peito": "Produto peito peito",
        "queijo": "Produto queijo Cortes queijo",
    }


def test_vencimento_no_aperto_pinta_a_linha() -> None:
    d = dados_ficticios()
    lista = sugestoes(d, 15, D(1))
    total = sum(s.valor for s in lista)
    d.caixa = _caixa(int(total) + 100_000)
    conteudo = montar_conteudo(d, {})
    sugestao = conteudo.cartoes[0]
    assert isinstance(sugestao, CartaoLista)
    assert sugestao.alerta is not None
    assert sugestao.alerta.status == "critico"
    # o último a pagar leva o saldo abaixo da régua: no aperto
    ultima = max((s for s in lista if s.valor > 0), key=lambda s: s.vencimento)
    (linha,) = [x for x in sugestao.linhas if x.id == ultima.p.codigo]
    assert linha.celulas[8].tom == "atencao"
    assert linha.abre is not None
    assert linha.abre.blocos is not None
    assert linha.abre.blocos[1].alerta == "Vence quando o caixa está mais apertado."


def test_compras_do_mes_contra_a_mediana() -> None:
    d = dados_ficticios()
    s = serie_mensal(d)
    # a mediana dos 12 meses fechados (2,40 mi + 10 mil × 1..12)
    assert s.mediana == D(2_465_000)
    assert len(s.meses) == 11
    cartao = cartao_mensal(d, s)
    assert cartao is not None
    pontos = cartao.graficos[0].grafico.pontos  # type: ignore[union-attr]
    assert len(pontos) == 12
    assert pontos[-1].rotulo == "até 12/10"
    # a régua desenhada em cada coluna
    assert {p.referencia for p in pontos} == {D(2_465_000)}
    # regra de exceção: até a mediana neutro, acima em laranja, nunca vermelho na coluna;
    # outubro já passou da mediana em 12 dias
    assert pontos[-1].status == "atencao"
    assert all(p.status in (None, "atencao") for p in pontos)
    assert [p.status for p in pontos[:-1]] == [
        "atencao" if d.meses[m].valor > s.mediana else None for m in s.meses
    ]
    # a cor da coluna (11/12/2026): azul acima da régua, laranja na régua ou abaixo
    assert [p.cor for p in pontos] == ["azul" if p.status else "laranja" for p in pontos]
    assert pontos[-1].cor == "azul"
    assert cartao.chamada is None
    assert _texto(cartao.rodape) == (
        "Outubro já passou da mediana de um mês inteiro em 12 dias: R$ 2,53 mi contra R$ 2,47 mi."
    )
    assert cartao.rodape is not None
    assert [t.destaque for t in cartao.rodape] == [True, False]
    # a legenda só com o que está desenhado
    assert [i.nome for i in cartao.legenda or []] == [
        "Na mediana ou abaixo",
        "Acima da mediana",
        "Mediana",
    ]
    assert [i.marca for i in cartao.legenda or []] == [
        "quadrado-laranja",
        "quadrado-azul",
        "traco",
    ]


def test_negociar_prazo_com_os_fornecedores_abaixo_dos_clientes() -> None:
    lista = fornecedores(dados_ficticios())
    cartao = tabela_negociar(lista, D(31), D(1_000_000), 15)
    assert cartao is not None
    # a Queijaria dá 45 dias: fica de fora; os sem prazo também
    assert [c.celulas[0].valor for c in cartao.linhas] == [
        "Frigorífico Boi Bom",
        "Avícola Sertão",
    ]
    # 7,2 mi em 12 meses = 600 mil por mês; ÷ 30 × 10 = 200 mil
    assert liberam(lista[0]) == 200_000
    assert cartao.chamada is None
    assert _texto(cartao.rodape) == (
        "+10 dias com os 2 maiores liberam R$ 333 mil no caixa, sem custo financeiro: 33% da "
        "sugestão de 15 dias."
    )
    # o número em tinta: sem cor no prazo
    assert all(c.celulas[1].tom is None for c in cartao.linhas)
    assert tabela_negociar(lista, None, D(0), 15) is None
    # todos os que dão menos prazo; o front mostra os 10 primeiros
    assert cartao.limite == 10


def test_entrega_do_parametro() -> None:
    assert entrega({"padrao": 3, "fornecedores": {" F1 ": 5}}) == (D(3), {"F1": D(5)})
    assert entrega(None) == (D(2), {})
    assert entrega({"padrao": "x"}) == (D(2), {})


def test_painel_inteiro() -> None:
    d = dados_ficticios()
    d.caixa = _caixa(5_000_000)
    conteudo = montar_conteudo(d, {"horizonte": "30", "simular": "mais10"})
    assert [c.id for c in conteudo.cartoes] == [
        "sugestao",
        "compras-mes",
        "concentracao",
        "volume-prazo",
        "negociar-prazo",
    ]
    assert [c.largura for c in conteudo.cartoes] == [12, 7, 5, 7, 5]
    # padrão M3.8: cartões pequenos no topo, sem a linha de KPIs antiga
    assert conteudo.kpis == []
    topo = [x for x in conteudo.destaques if isinstance(x, ItemVgx)]
    assert [k.rotulo for k in topo] == [
        "Comprado até 12/10",
        "Sugestão de compra",
        "Prazo de pagamento",
        "Em trânsito",
    ]
    comprado, sugestao_, prazo, transito = topo
    assert (comprado.delta, comprado.delta_ruim, comprado.curto, comprado.status) == (
        "+3%",
        True,
        "mediana R$ 2,47 mi",
        "atencao",
    )
    assert comprado.regra == compras.REGRA_COMPRADO
    assert comprado.tendencia is not None
    assert comprado.tendencia.rotulos == [
        "mai-26",
        "jun-26",
        "jul-26",
        "ago-26",
        "set-26",
        "out-26",
    ]
    assert sugestao_.curto is not None
    assert sugestao_.curto.endswith(", 30 dias")
    assert (sugestao_.status, sugestao_.regra) == ("saudavel", compras.REGRA_SUGESTAO)
    assert (prazo.delta, prazo.curto, prazo.status, prazo.regra) == (
        "−7 dias",
        "recebe em 31 dias",
        "atencao",
        compras.REGRA_PRAZO,
    )
    assert prazo.explicacao is not None
    assert prazo.explicacao.endswith("Nos 3 meses anteriores, era o mesmo.")
    # neutro: sem status e sem regra
    assert (transito.status, transito.regra) == (None, None)
    assert all(k.explicacao and k.tela_destino is None for k in topo)
    apoios = [x for x in conteudo.apoios if isinstance(x, ItemVgx)]
    assert [a.rotulo for a in apoios] == [
        "Fornecedores ativos",
        "3 maiores fornecedores",
        "Pedidos de compra",
        "Mediana mensal",
    ]
    assert apoios[2].curto == "de 1º a 12/10"
    assert all(a.status is None and a.explicacao for a in apoios)
    # as duas chaves moram no cartão da sugestão
    assert [(f.id, f.cartao) for f in conteudo.filtros] == [
        ("horizonte", "sugestao"),
        ("simular", "sugestao"),
    ]
    sugestao = conteudo.cartoes[0]
    assert isinstance(sugestao, CartaoLista)
    assert sugestao.secoes is not None
    assert [o.rotulo for o in sugestao.secoes.opcoes] == ["Bovinos", "Aves", "Laticinios"]


def test_padrao_m38_nos_textos_e_nos_cartoes() -> None:
    """Os limites do padrão M3.8: o que passa deles sai do enquadramento no front."""
    d = dados_ficticios()
    d.caixa = _caixa(5_000_000)
    d.produtos = [*d.produtos, _produto("zero", 0, secao="AVES", dias=12)]
    d.venda3 = {**d.venda3, "zero": D(1_000) * 92}
    for pedidos in ({}, {"horizonte": "30", "simular": "mais20"}):
        conteudo = montar_conteudo(d, pedidos)
        for x in [*conteudo.destaques, *conteudo.apoios]:
            assert isinstance(x, ItemVgx)
            assert len(x.rotulo) <= 24, x.rotulo
            linha = f"{x.delta or ''} {x.curto or ''}".strip()
            assert len(linha) <= 34, linha
            assert "-" not in str(x.delta or "")
            assert x.explicacao
            assert (x.regra is not None) == (x.status is not None), x.rotulo
        for c in conteudo.cartoes:
            assert c.cabecalho == "vgx", c.id
            assert c.chamada is None, c.id
            assert c.explicacao, c.id
            assert len(c.titulo) <= (34 if c.largura <= 5 else 48), c.titulo
            assert len(c.subtitulo or "") <= 90, c.subtitulo
            assert all(len(i.nome) <= 22 for i in c.legenda or []), c.id
            for col in getattr(c, "colunas", None) or []:
                assert len(col.rotulo) <= 16, col.rotulo
            visiveis = [
                col for col in getattr(c, "colunas", None) or [] if not col.ocultar_no_celular
            ]
            assert len(visiveis) <= 4, c.id
    sugestao = montar_conteudo(d, {}).cartoes[0]
    assert isinstance(sugestao, CartaoLista)
    # o motivo embaixo do nome; o zerado com o fundo vermelho (a exceção da lista de ação)
    (zero,) = [x for x in sugestao.linhas if x.id == "zero"]
    assert zero.celulas[0].sub is not None
    assert zero.celulas[0].sub.startswith("Zerado · Aves · ")
    assert zero.celulas[4].fundo == "critico"
    # o número em tinta: só o "apagado" do que não tem valor
    assert all(c.tom in (None, "apagado") for c in zero.celulas[:8])
    (contrafile,) = [x for x in sugestao.linhas if x.id == "contrafile"]
    assert contrafile.celulas[0].sub is not None
    assert contrafile.celulas[0].sub.startswith("Abaixo do mínimo · Bovinos")
    assert contrafile.celulas[4].fundo is None
    # o sinal do cartão é o do caixa
    assert sugestao.status == "saudavel"


def test_sem_recebimento_sem_transito() -> None:
    d = dados_ficticios()
    d.transito = None
    conteudo = montar_conteudo(d, {})
    assert "Em trânsito" not in [k.rotulo for k in conteudo.destaques]
    assert conteudo.cartoes[0].nota is not None


@pytest.mark.parametrize("pedido", [{"horizonte": "10"}, {"simular": "mais30"}])
def test_filtro_invalido(pedido: dict[str, str]) -> None:
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        montar_conteudo(dados_ficticios(), pedido)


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
        "dados": dados_ficticios(),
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

    def ler_dados(ctx: Any, carga: Any) -> Any:
        e["lido"] = ctx.empresas
        return e["dados"]

    monkeypatch.setattr(compras, "ler_dados", ler_dados)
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


def test_rota_monta_o_compras_com_o_escopo(client: TestClient, estado: dict[str, Any]) -> None:
    r = client.get("/api/telas/compras", params={"horizonte": "7"})
    assert r.status_code == 200
    corpo = PainelPayload.model_validate(r.json())
    assert corpo.tela == "compras"
    assert estado["lido"] == (EMPRESA,)
    assert r.json()["destaques"][1]["curto"].endswith(", 7 dias")
    assert r.json()["escopo"]["setores"] == ["distribuidora"]
    assert all(c.explicacao for c in corpo.cartoes)


def test_trocar_o_horizonte_nao_le_de_novo_e_gravar_apaga(
    estado: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Com o cache ligado, os dados lidos valem para todos os horizontes e simulações; a
    resposta pronta de cada filtro, não. Depois de uma gravação do cliente, lê de novo."""
    leituras: list[Any] = []
    ler_antes = compras.ler_dados

    def contar(ctx: Any, carga: Any) -> Any:
        leituras.append(ctx.empresas)
        return ler_antes(ctx, carga)

    monkeypatch.setattr(compras, "ler_dados", contar)
    app = create_app()
    settings = get_settings().model_copy(update={"visao_geral_cache_segundos": 900})
    app.dependency_overrides[get_sessao] = lambda: Sessao(
        conn=_Conexao(estado),  # type: ignore[arg-type]
        usuario=UsuarioToken(id_autenticacao=UUID(int=1)),
    )
    app.dependency_overrides[get_settings] = lambda: settings
    c = TestClient(app)
    paineis._respostas.limpar()
    base._lidos.limpar()
    try:
        sete = c.get("/api/telas/compras", params={"horizonte": "7"}).json()
        trinta = c.get("/api/telas/compras", params={"horizonte": "30"}).json()
        assert len(leituras) == 1
        assert sete["destaques"][1]["curto"].endswith(", 7 dias")
        assert trinta["destaques"][1]["curto"].endswith(", 30 dias")
        paineis.apagar_respostas_do_cliente(CLIENTE)
        c.get("/api/telas/compras", params={"horizonte": "30"})
        assert len(leituras) == 2
    finally:
        paineis._respostas.limpar()
        base._lidos.limpar()


def test_filtro_invalido_422(client: TestClient) -> None:
    r = client.get("/api/telas/compras", params={"simular": "mais50"})
    assert (r.status_code, r.json()) == (422, {"detail": "Filtro inválido."})


def test_sem_unidade_da_distribuidora(client: TestClient, estado: dict[str, Any]) -> None:
    estado["unidades"] = {EMPRESA: "distribuidora", LOJA: "varejo"}
    corpo = client.get("/api/telas/compras", params={"unidades": str(LOJA)}).json()
    assert corpo["aviso"]["texto"][0]["texto"] == (
        "Compras é um painel da Distribuidora. Volta quando ela estiver marcada em Negócios."
    )
    estado["unidades"] = {EMPRESA: "varejo"}
    assert client.get("/api/telas/compras").status_code == 403


def test_sem_compras_so_os_filtros(client: TestClient, estado: dict[str, Any]) -> None:
    estado["dados"] = None
    corpo = client.get("/api/telas/compras").json()
    assert corpo["cartoes"] == []
    assert [f["id"] for f in corpo["filtros"]] == ["horizonte", "simular"]
