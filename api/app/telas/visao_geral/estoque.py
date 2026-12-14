"""Seção Estoque da Visão geral (módulo Distribuidora, padrão visual M3.8: `vgx-par`).

Só vem quando alguma unidade somada é do setor Distribuidora; com unidades de outros setores
também somadas, conta só as da Distribuidora (`escopo` "Conta só a Distribuidora"). Os
números são os do painel Estoque (app/telas/paineis/estoque.py, a mesma leitura e as mesmas
regras): o retrato de hoje, sem mês.

- kpis: os 4 destaques do painel (valor em estoque, acima do ideal, abaixo do mínimo e
  cobertura média, `estoque.destaques`), com o mesmo desvio, referência, status, explicação
  e regra, sem minigráfico (o DW não guarda o estoque por mês);
- real × ideal por seção do cadastro (as 5 com mais estoque e "Outros"), a custo, com o
  desvio e o status da regra comum com o painel (regras_m38.status_real_ideal: azul de 10%
  abaixo a 15% acima, laranja fora disso; sem vermelho desde 11/12/2026);
- saúde: as faixas do painel em três grupos (adequado, em excesso, que soma o excesso e o
  parado, e abaixo do mínimo, que soma o zerado), em valor e em produtos, com percentuais
  inteiros que somam 100.
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal

from app.seguranca.acesso import ContextoConsolidado
from app.seguranca.setores import DISTRIBUIDORA, rotulo_escopo_secao
from app.telas.paineis import estoque
from app.telas.paineis.base import lidos, rotulo
from app.telas.paineis.formato import CEM, plural
from app.telas.paineis.vendas import inteiros_que_somam_cem
from app.telas.regras_m38 import arredondado, status_real_ideal
from app.telas.visao_geral.contrato import (
    BlocoPar,
    BlocoRealIdeal,
    BlocoSaude,
    CartaoVgxPar,
    KpiVg,
    LegendaRealIdeal,
    LinhaRealIdeal,
    LinhaSaude,
    ParteSaude,
    Secao,
)
from app.telas.visao_geral.texto import moeda, numero
from app.telas.visao_geral.vendas import SecaoDoMes

ZERO = Decimal(0)
SECOES_ABERTAS = 5
SEM_SECAO = "Sem seção"
# os grupos da saúde, na ordem da barra (do cinza mais escuro ao mais claro)
GRUPOS = (
    ("Adequado", (estoque.IDEAL,)),
    ("Em excesso", (estoque.EXCESSO, estoque.PARADO)),
    ("Abaixo do mínimo", (estoque.ABAIXO, estoque.ZERADO)),
)


def _desvio(d: Decimal) -> str:
    return ("−" if d < 0 else "+") + numero(abs(d)) + "%"


def bloco_real_ideal(produtos: Sequence[estoque.Produto]) -> BlocoRealIdeal | None:
    por_secao: dict[str, tuple[Decimal, Decimal]] = {}
    for p in produtos:
        nome = rotulo(p.secao) if p.secao else SEM_SECAO
        real, ideal = por_secao.get(nome, (ZERO, ZERO))
        por_secao[nome] = (real + p.estoque, ideal + p.ideal)
    com_ideal = sorted(((n, r, i) for n, (r, i) in por_secao.items() if i > 0), key=lambda x: -x[1])
    if not com_ideal:
        return None
    abertas = com_ideal[:SECOES_ABERTAS]
    resto = com_ideal[SECOES_ABERTAS:] + [
        (n, r, i) for n, (r, i) in por_secao.items() if i <= 0 and r > 0
    ]
    if resto:
        abertas.append(
            ("Outros", sum((r for _, r, _ in resto), ZERO), sum((i for _, _, i in resto), ZERO))
        )
    linhas = []
    for nome, real, ideal in abertas:
        if ideal <= 0:
            continue
        d = arredondado((real - ideal) / ideal * CEM, 0)
        linhas.append(
            LinhaRealIdeal(
                nome=nome,
                real=arredondado(real, 0),
                ideal=arredondado(ideal, 0),
                status=status_real_ideal(d),
                desvio=_desvio(d),
                desvio_texto="acima" if d >= 0 else "abaixo",
            )
        )
    dias = {p.dias_ideais for p in produtos if p.venda_dia > 0}
    ideal_txt = (
        f"a cobertura de {numero(next(iter(dias)))} dias"
        if len(dias) == 1
        else "a cobertura dos dias ideais de cada seção"
    )
    return BlocoRealIdeal(
        tipo="real-ideal",
        titulo="Estoque real × ideal",
        explicacao=(
            "Quanto há em estoque em cada seção (a barra) contra o ideal (o traço preto), a "
            f"preço de custo. O ideal é {ideal_txt} pela venda média por dia dos últimos 12 "
            "meses. À direita, quanto a seção está acima ou abaixo do ideal. Azul: no ideal "
            "(até 15% acima ou 10% abaixo). Laranja: fora do ideal (mais de 15% acima ou mais "
            "de 10% abaixo, risco de faltar)."
        ),
        explicacao_simples=(
            "Cada linha é uma seção do estoque. A barra é quanto dinheiro está parado em "
            "mercadoria; o traço preto é quanto deveria ter. Barra passando do traço é "
            "dinheiro parado a mais; barra antes do traço é risco de faltar produto."
        ),
        unidade="brl",
        rotulo_ideal="ideal",
        legenda=LegendaRealIdeal(saudavel="No ideal", atencao="Fora do ideal", ideal="Ideal"),
        linhas=linhas,
    )


def bloco_saude(produtos: Sequence[estoque.Produto], data: date) -> BlocoSaude:
    grupos: list[tuple[str, list[estoque.Produto]]] = [
        (nome, [p for p in produtos if estoque.faixa(p, data) in faixas]) for nome, faixas in GRUPOS
    ]
    valores = [sum((p.estoque for p in ps), ZERO) for _, ps in grupos]
    contagens = [Decimal(len(ps)) for _, ps in grupos]
    pct_valor = inteiros_que_somam_cem(valores)
    pct_qtd = inteiros_que_somam_cem(contagens)
    excesso = grupos[1][1]
    alem = sum((max(p.estoque - p.ideal, ZERO) for p in excesso), ZERO)
    zerados = sum(1 for p in grupos[2][1] if estoque.faixa(p, data) == estoque.ZERADO)

    def texto_valor(i: int) -> str:
        if i == 1 and alem > 0:
            return f"{moeda(valores[i])} · {moeda(alem)} além do ideal"
        return moeda(valores[i])

    def texto_qtd(i: int) -> str:
        n = numero(contagens[i])
        if i == 2 and zerados:
            return f"{n} · {zerados} {'zerado' if zerados == 1 else 'zerados'}"
        return n

    total = sum(valores, ZERO)
    return BlocoSaude(
        tipo="saude",
        titulo="Saúde do estoque",
        explicacao=(
            f"Os {plural(len(produtos), 'produto', 'produtos')} com estoque ou venda em três "
            "grupos, do cinza mais escuro ao mais claro. Adequado: entre o estoque mínimo e "
            "1,5 vez o ideal. Em excesso: acima disso, ou parado há 90 dias ou mais (dinheiro "
            "parado). Abaixo do mínimo: menos de metade do ideal, risco de faltar"
            + (f"; {zerados} deles estão zerados" if zerados else "")
            + ". A barra de cima pesa pelo valor em estoque; a de baixo conta os produtos."
        ),
        explicacao_simples=(
            "Os produtos em três grupos: na quantidade certa, em excesso (dinheiro parado) e "
            "abaixo do mínimo (pode faltar na prateleira). A barra de cima pesa pelo dinheiro; "
            "a de baixo conta quantos produtos há em cada grupo."
        ),
        linhas=[
            LinhaSaude(
                rotulo="Em valor",
                unidade="brl",
                total_texto=moeda(total),
                partes=[
                    ParteSaude(
                        nome=nome,
                        valor=arredondado(valores[i], 0),
                        percentual=pct_valor[i],
                        texto=texto_valor(i),
                    )
                    for i, (nome, _) in enumerate(grupos)
                ],
            ),
            LinhaSaude(
                rotulo="Em produtos",
                unidade="qtd",
                total_texto=plural(len(produtos), "produto", "produtos"),
                partes=[
                    ParteSaude(
                        nome=nome, valor=contagens[i], percentual=pct_qtd[i], texto=texto_qtd(i)
                    )
                    for i, (nome, _) in enumerate(grupos)
                ],
            ),
        ],
    )


def montar_secao(
    produtos: Sequence[estoque.Produto], data: date, escopo: str | None
) -> Secao | None:
    """A seção a partir dos produtos do painel (função pura, para os testes)."""
    todos = [p for p in produtos if estoque.conta(p)]
    if not todos:
        return None
    kpis = [
        KpiVg(
            rotulo=k.rotulo,
            valor=k.valor,
            curto=k.curto,
            delta=k.delta,
            delta_ruim=k.delta_ruim,
            status=k.status,
            explicacao=k.explicacao,
            regra=k.regra,
            tela_destino="estoque",
        )
        for k in estoque.destaques(todos, data, False)
    ]
    real_ideal = bloco_real_ideal(todos)
    saude = bloco_saude(todos, data)
    blocos: list[BlocoPar] = [b for b in (real_ideal, saude) if b is not None]
    status = (
        max(
            (ln.status for ln in real_ideal.linhas),
            key=lambda s: ("saudavel", "atencao", "critico").index(s),
        )
        if real_ideal is not None and real_ideal.linhas
        else None
    )
    acima = next((k for k in kpis if k.rotulo == "Acima do ideal"), None)
    abaixo = next((k for k in kpis if k.rotulo == "Abaixo do mínimo"), None)
    partes = []
    if acima is not None and not isinstance(acima.valor, str) and acima.valor.valor > 0:
        partes.append(f"{moeda(acima.valor.valor)} acima do ideal")
    if abaixo is not None and not isinstance(abaixo.valor, str) and abaixo.valor.valor > 0:
        n = int(abaixo.valor.valor)
        partes.append(f"{plural(n, 'produto abaixo', 'produtos abaixo')} do mínimo")
    resumo = (
        (" e ".join(partes) + f", em {data:%d/%m}.").capitalize()
        if partes
        else f"Estoque no ideal em {data:%d/%m}."
    )
    return Secao(
        id="estoque",
        titulo="Estoque",
        modulo="Distribuidora",
        escopo=escopo,
        resumo=resumo,
        kpis=kpis,
        cartoes=[
            CartaoVgxPar(
                tipo="vgx-par",
                id="estoque-par",
                titulo="Estoque real × ideal e saúde do estoque",
                tela_destino="estoque",
                status=status,
                proporcao="minmax(0, 7fr) minmax(0, 5fr)",
                blocos=blocos,
            )
        ],
        indicadores=[],
    )


def secao_estoque(ctx: ContextoConsolidado, data: date) -> SecaoDoMes | None:
    """None sem unidade da Distribuidora somada, ou sem fonte de vendas e de estoque."""
    do_setor = ctx.empresas_do_setor(DISTRIBUIDORA)
    if not do_setor:
        return None
    escopo = None
    if len(do_setor) < len(ctx.empresas):
        # outras unidades somadas: só as da Distribuidora
        ctx = replace(ctx, empresas=do_setor, unidades=do_setor)
        escopo = rotulo_escopo_secao({DISTRIBUIDORA})
    lido = lidos("estoque", lambda: estoque.ler_produtos(ctx, data), do_setor)
    if lido is None:
        return None
    produtos, _ = lido
    secao = montar_secao(produtos, data, escopo)
    return None if secao is None else SecaoDoMes(secao=secao, mes=data.replace(day=1))
