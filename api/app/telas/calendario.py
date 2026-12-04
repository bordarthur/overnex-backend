"""Calendário de dias úteis: segunda a sexta, fora dos feriados. Nas contas de venda
(ritmo, projeção, meta por dia), também o dia que teve venda, menos o domingo: o sábado ou
o feriado em que a empresa vendeu conta como dia útil (`com_venda`).

Feriados nacionais: biblioteca `holidays` (BR). Feriados do cliente (estaduais,
municipais, ponto facultativo): cfg.feriado (migration 9).
"""

from collections.abc import Set as AbstractSet
from datetime import date, timedelta
from uuid import UUID

import holidays

from app.core.cache import existe, memo
from app.core.db import Conexao


def ultimo_dia_do_mes(mes: date) -> date:
    proximo = date(mes.year + mes.month // 12, mes.month % 12 + 1, 1)
    return proximo - timedelta(days=1)


def menos_meses(d: date, n: int) -> date:
    """O mesmo dia `n` meses antes (31/05 − 3 = 28/02 ou 29/02)."""
    indice = d.year * 12 + d.month - 1 - n
    m = date(indice // 12, indice % 12 + 1, 1)
    return m.replace(day=min(d.day, ultimo_dia_do_mes(m).day))


def um_ano_antes(d: date) -> date:
    """A janela de 12 meses é (um ano antes, d]: 29/02 vira 28/02."""
    return menos_meses(d, 12)


def mes_parcial(d: date) -> bool:
    """`d` não é o último dia do mês (o mês ainda não fechou)."""
    return d != ultimo_dia_do_mes(d)


def feriados_nacionais(ano: int) -> set[date]:
    return set(holidays.country_holidays("BR", years=ano))


def feriados(conn: Conexao, cliente_id: UUID, inicio: date, fim: date) -> set[date]:
    """Nacionais + do cliente entre `inicio` e `fim` (inclusive)."""
    nacionais = set().union(*(feriados_nacionais(a) for a in range(inicio.year, fim.year + 1)))
    do_cliente = memo(("feriados", cliente_id), lambda: _feriados_do_cliente(conn, cliente_id))
    return {d for d in nacionais | do_cliente if inicio <= d <= fim}


def _feriados_do_cliente(conn: Conexao, cliente_id: UUID) -> set[date]:
    """Todos os feriados do cliente (cfg.feriado é pequena); vazio sem a migration 9."""
    if not existe(conn, "cfg.feriado"):
        return set()
    return {r["data"] for r in conn.execute(SQL_FERIADOS, (cliente_id,))}


SQL_FERIADOS = "select data from cfg.feriado where cliente_id = %s"


def util(
    dia: date, feriados: AbstractSet[date], com_venda: AbstractSet[date] = frozenset()
) -> bool:
    """Segunda a sexta fora dos feriados, ou dia com venda que não é domingo."""
    if dia.weekday() < 5 and dia not in feriados:
        return True
    return dia.weekday() != 6 and dia in com_venda


def dias_uteis(
    inicio: date,
    fim: date,
    feriados: AbstractSet[date],
    com_venda: AbstractSet[date] = frozenset(),
) -> int:
    """Dias úteis de `inicio` a `fim`, inclusive (com `com_venda`, ver `util`)."""
    total = 0
    dia = inicio
    while dia <= fim:
        if util(dia, feriados, com_venda):
            total += 1
        dia += timedelta(days=1)
    return total


def mais_dias_uteis(dia: date, n: int, feriados: AbstractSet[date]) -> date:
    """O n-ésimo dia útil depois de `dia` (D+n), sem contar o próprio `dia`."""
    while n > 0:
        dia += timedelta(days=1)
        if dia.weekday() < 5 and dia not in feriados:
            n -= 1
    return dia
