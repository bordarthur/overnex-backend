"""Compras de mercadoria por produto (f_compras_pj), para o painel Compras.

Saem das mesmas notas de compra dos títulos a pagar (titulos.notas_de_compra): cada nota de
uma indústria é aberta nos produtos dela, pelo peso de cada produto nas vendas
(popularidade), com a quantidade pelo custo unitário do mês. O vencimento é a emissão mais o
prazo médio das parcelas do fornecedor. As notas dos últimos DIAS_TRANSITO dias ainda não
foram recebidas (sem `en_numrecebimento`): é o em trânsito do painel.

Só os últimos MESES meses (a fonte guarda 13 no mart).
"""

from dataclasses import dataclass
from datetime import date, timedelta

from demo.cadastros import Cadastro
from demo.calendario import inicio_mes, meses, somar_meses
from demo.modelo import EMPRESAS, LINHAS, Empresa, inflacao, margem
from demo.titulos import cmv_por_linha, notas_de_compra
from demo.vendas import ItemVenda

MESES = 13
# as notas saem entre os dias 1 e 26: do dia 27 ao 4 do mês seguinte, não há trânsito
DIAS_TRANSITO = 5


@dataclass(frozen=True)
class LinhaCompra:
    pedido: str
    recebimento: str | None
    fornecedor: str
    empresa: Empresa
    emissao: date
    vencimento: date
    produto: str
    quantidade: float
    custo_unitario: float
    linha: str


def gerar_compras(cad: Cadastro, vendas: list[ItemVenda], hoje: date) -> list[LinhaCompra]:
    """Uma linha por nota e produto, das notas emitidas antes de `hoje`."""
    cmv = cmv_por_linha(vendas)
    mes_hoje = inicio_mes(hoje)
    por_nome = {linha.nome: linha for linha in LINHAS}
    por_fornecedor = {
        f.codigo: [p for p in cad.produtos if p.fornecedor == f.codigo] for f in cad.fornecedores
    }
    saida: list[LinhaCompra] = []
    for m in meses(somar_meses(mes_hoje, -(MESES - 1)), mes_hoje):
        for e in EMPRESAS:
            notas, _ = notas_de_compra(cad, e, m, cmv)
            for nota in notas:
                if nota.emissao >= hoje:
                    continue
                produtos = por_fornecedor[nota.fornecedor]
                peso = sum(p.popularidade for p in produtos)
                recebida = nota.emissao < hoje - timedelta(days=DIAS_TRANSITO)
                prazo = round(sum(nota.prazos) / len(nota.prazos))
                linha = por_nome[nota.linha]
                for p in produtos:
                    custo = round(
                        p.preco_base * inflacao(m) * (1 - margem(linha, m) - p.ajuste_margem), 2
                    )
                    valor = nota.valor * p.popularidade / peso
                    if custo <= 0 or valor < 1:
                        continue
                    saida.append(
                        LinhaCompra(
                            pedido=f"PC{nota.numero}",
                            recebimento=f"RC{nota.numero}" if recebida else None,
                            fornecedor=nota.fornecedor,
                            empresa=e,
                            emissao=nota.emissao,
                            vencimento=nota.emissao + timedelta(days=prazo),
                            produto=p.codigo,
                            quantidade=round(valor / custo, 3),
                            custo_unitario=custo,
                            linha=nota.linha,
                        )
                    )
    return saida
