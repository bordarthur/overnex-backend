"""Regras provisórias do padrão visual M3.8 (manual do padrão, seção 13), num lugar só.

REGRAS PROVISÓRIAS do mockup: os limites vão ser ajustáveis por empresa e, depois, pelo
benchmark do segmento (ver TODO.md, "A decidir"). Mudou um limite, mude o texto da regra que
vai na caixa ("Como o status é dado:") no mesmo lugar.

Arredondamento: o status é decidido sobre o número que aparece (arredondado meio para cima),
para a cor nunca discordar dele.
"""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from app.telas.contrato import Status

CEM = Decimal(100)
ZERO = Decimal(0)


def arredondado(v: Decimal, casas: int) -> Decimal:
    return v.quantize(Decimal(1).scaleb(-casas), rounding=ROUND_HALF_UP)


def sem_vermelho(status: Status) -> Status:
    """O status de uma barra ou coluna contra a referência: só azul (saudável) e laranja
    (atenção); o crítico também fica laranja (manual do padrão, 6.2)."""
    return "atencao" if status == "critico" else status


# ---------- contra a meta ou o orçado (Vendas, Visão geral) ----------

# % pior que a referência: até ATENCAO, saudável; até CRITICO, atenção; além, crítico
META_ATENCAO = Decimal(2)
META_CRITICO = Decimal(10)
REGRA_META = (
    "Contra a meta: saudável se estiver melhor ou até 2% pior; atenção de 2% a 10% pior; "
    "crítico mais de 10% pior. Sem meta, compara com a média dos últimos 12 meses. Regra "
    "provisória do mockup: os limites vão ser ajustáveis por empresa."
)
REGRA_ORCADO = (
    "Contra o orçado (ou a meta): saudável se estiver melhor ou até 2% pior; atenção de 2% "
    "a 10% pior; crítico mais de 10% pior. Sem orçado, compara com a média dos últimos 12 "
    "meses. Regra provisória do mockup: os limites vão ser ajustáveis por empresa e, depois, "
    "pelo benchmark do segmento."
)


def desvio_pct(valor: Decimal, referencia: Decimal, casas: int = 1) -> Decimal:
    """(valor ÷ referência − 1) em %, arredondado como aparece."""
    return arredondado((valor / referencia - 1) * CEM, casas)


def status_contra(
    valor: Decimal, referencia: Decimal, maior_melhor: bool = True, casas: int = 1
) -> Status:
    """Status de um valor contra a meta (ou orçado, ou média): pior em até 2%, saudável; de
    2% a 10%, atenção; mais de 10%, crítico."""
    if referencia <= 0:
        return "saudavel"
    d = desvio_pct(valor, referencia, casas)
    pior = -d if maior_melhor else d
    if pior <= META_ATENCAO:
        return "saudavel"
    return "atencao" if pior <= META_CRITICO else "critico"


# ---------- margem bruta (p.p.) ----------

MARGEM_ATENCAO = Decimal("0.3")
MARGEM_CRITICO = Decimal("1.5")
REGRA_MARGEM = (
    "Contra o orçado: saudável até 0,3 p.p. pior; atenção de 0,3 a 1,5 p.p. pior; crítico "
    "mais de 1,5 p.p. pior. Sem orçado, compara com a média dos últimos 12 meses. Regra "
    "provisória do mockup: ajustável por empresa."
)


def status_margem(valor: Decimal, referencia: Decimal) -> Status:
    pior = arredondado(referencia - valor, 1)
    if pior <= MARGEM_ATENCAO:
        return "saudavel"
    return "atencao" if pior <= MARGEM_CRITICO else "critico"


# ---------- meta do dia (Vendas, manual 13.8) ----------

# sem fonte de supermeta: a meta + 10%
SUPERMETA = Decimal("1.10")
# o peso de cada dia da semana vem dos últimos 3 meses; mais 12% no dia seguinte a feriado e 6%
# nos dois últimos dias úteis do mês
MESES_PESO = 3
PESO_POS_FERIADO = Decimal("1.12")
PESO_FIM_DO_MES = Decimal("1.06")
DIAS_FIM_DO_MES = 2


def pos_feriado(dia: date, feriados: frozenset[date] | set[date]) -> bool:
    """O dia útil logo depois de um feriado em dia de semana (o anterior, pulando o fim de
    semana)."""
    antes = dia - timedelta(days=1)
    while antes.weekday() >= 5 and antes not in feriados:
        antes -= timedelta(days=1)
    return antes in feriados


# ---------- Receber e pagar (manual 13) ----------

# lançado para os próximos 30 dias ÷ mediana paga por mês nos últimos 6 meses, em %
PAGAR_LANCADO_SAUDAVEL = Decimal(90)
PAGAR_LANCADO_ATENCAO = Decimal(50)
REGRA_PAGAR_LANCADO = (
    "Lançado para os próximos 30 dias contra a mediana paga por mês nos últimos 6 meses: "
    "saudável com 90% ou mais; atenção de 50% a 90%; crítico abaixo de 50%. Regra provisória "
    "do mockup."
)


def status_pagar_lancado(percentual: Decimal) -> Status:
    p = arredondado(percentual, 0)
    if p >= PAGAR_LANCADO_SAUDAVEL:
        return "saudavel"
    return "atencao" if p >= PAGAR_LANCADO_ATENCAO else "critico"


# inadimplência contra a média dos 12 meses fechados, em p.p. acima
INAD_ATENCAO = Decimal("0.5")
INAD_CRITICO = Decimal(2)
REGRA_INADIMPLENCIA = (
    "Vencido sobre a carteira a receber, contra a média dos 12 meses fechados: saudável até "
    "0,5 p.p. acima; atenção de 0,5 a 2 p.p. acima; crítico mais de 2 p.p. acima. Regra "
    "provisória do mockup."
)


def status_inadimplencia(valor: Decimal, media: Decimal) -> Status:
    acima = arredondado(valor, 1) - arredondado(media, 1)
    if acima <= INAD_ATENCAO:
        return "saudavel"
    return "atencao" if acima <= INAD_CRITICO else "critico"


# prazos médios, em dias pior que a média de 12 meses
PRAZO_ATENCAO = 1
PRAZO_CRITICO = 5
REGRA_PRAZO = (
    "Contra a média de 12 meses: saudável se estiver melhor ou até 1 dia pior; atenção de 2 "
    "a 5 dias pior; crítico mais de 5 dias pior. Regra provisória do mockup."
)


def status_prazo(valor: Decimal, media: Decimal, maior_pior: bool = True) -> Status:
    """`maior_pior`: no recebimento e no vencido, mais dias é pior; no pagamento, menos."""
    d = arredondado(valor, 0) - arredondado(media, 0)
    pior = d if maior_pior else -d
    if pior <= PRAZO_ATENCAO:
        return "saudavel"
    return "atencao" if pior <= PRAZO_CRITICO else "critico"


# safra: % ainda em aberto na idade, contra a média de 12 meses na mesma idade
SAFRA_ATENCAO = Decimal("1.15")
REGRA_SAFRA = (
    "Cada célula contra a média de 12 meses na mesma idade: azul até a média; laranja até "
    "15% acima dela; vermelho mais de 15% acima. Regra provisória do mockup."
)


def status_safra(valor: Decimal, media: Decimal, casas: int = 1) -> Status:
    v, m = arredondado(valor, casas), arredondado(media, casas)
    if v <= m:
        return "saudavel"
    return "atencao" if v <= arredondado(media * SAFRA_ATENCAO, casas) else "critico"


# ---------- estoque real × ideal por seção (painel Estoque e Visão geral) ----------

# o desvio da soma (seção, família) contra o ideal, em %: azul de 10% abaixo a 15% acima;
# laranja fora disso. Sem vermelho (barra contra referência). Decisão do usuário em 11/12/2026:
# a soma de vários produtos compensa os de cima com os de baixo, por isso a faixa é mais
# apertada que a do produto (mínimo e 1,5× o ideal, em app/telas/paineis/estoque.py)
REAL_IDEAL_ACIMA = Decimal(15)
REAL_IDEAL_ABAIXO = Decimal(10)
REGRA_REAL_IDEAL_SOMA = (
    "Seção e família: azul de 10% abaixo a 15% acima do ideal; laranja fora disso. Produto: "
    "azul entre o mínimo (metade do ideal) e 1,5 vez o ideal; laranja zerado, abaixo do "
    "mínimo ou acima de 1,5 vez. Regra provisória: ajustável por empresa."
)


def status_real_ideal(desvio: Decimal) -> Status:
    """`desvio` em %, já arredondado como aparece: só azul ou laranja."""
    if desvio > REAL_IDEAL_ACIMA or desvio < -REAL_IDEAL_ABAIXO:
        return "atencao"
    return "saudavel"


# ---------- Clientes e atendimentos (mockup M3.7.0) ----------

# itens da curva A com margem bruta abaixo deste %: "margem baixa"
CL_MARGEM_BAIXA = Decimal(27)
# itens da curva C sem venda há mais destes dias (contados até o fim do último mês fechado)
CL_DIAS_SEM_VENDA = 90
REGRA_CL_ITENS = (
    "Atenção (losango): na curva A, margem abaixo de 27% (vende muito e deixa pouco); na C, "
    "item sem venda há mais de 90 dias. Regra provisória do mockup: os limites vão ser "
    "ajustáveis por empresa."
)
# dia da semana que caiu mais que este % contra os 3 meses anteriores: exceção (laranja)
CL_QUEDA_DIA = Decimal(5)
REGRA_CL_DIA_SEMANA = (
    "Exceção: laranja o dia que caiu mais de 5% contra os 3 meses anteriores; os outros em "
    "cinza. Regra provisória do mockup."
)


def status_dia_semana(variacao: Decimal) -> Status | None:
    """`variacao` em %, já arredondada como aparece."""
    return "atencao" if variacao < -CL_QUEDA_DIA else None


# ---------- Fluxo de caixa (mockup M3.9.2) ----------

# variação do caixa e geração operacional (FCO): negativa, crítico; o resto, saudável. Sem o
# lucro do mês ao lado do caixa, não há a "atenção" do mockup (geração bem abaixo do lucro)
REGRA_FC_VARIACAO = (
    "Crítico quando o caixa cai no período; saudável quando fica igual ou sobe. Regra "
    "provisória do mockup."
)
REGRA_FC_FCO = (
    "Crítico quando a operação consome caixa no período (geração negativa); saudável quando "
    "gera. Regra provisória do mockup."
)


def status_caixa(valor: Decimal) -> Status:
    """Variação do caixa e FCO: negativo é crítico, o resto saudável (sobre o valor em reais
    inteiros, como aparece)."""
    return "critico" if arredondado(valor, 0) < 0 else "saudavel"
