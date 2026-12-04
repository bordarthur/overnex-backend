"""Plano de contas gerencial padrão da LANN (cfg.plano_conta, migration 17).

Diz, para cada Id_Descritivo, em que demonstrativo a conta entra, com que fator e os nomes:
- DRE: competência CO ou CO/CA; fluxo de caixa: CA ou CO/CA. Conta fora do plano não entra;
- fator: +1 soma no resultado, −1 subtrai (as redutoras de custo têm +1). O realizado já
  vem com o sinal do lançamento (Tipo E/S, contas a pagar); o fator dá o sinal do orçado,
  que o DW grava sem sinal;
- nomes: nível 1 e nível 2 (o nome mais comum de cada id, sem o "(+)" do plano) e nível 3
  (descritivo).

A pré-leitura (app/telas/preleitura.py) traz só a assinatura do plano a cada requisição; o
plano montado fica guardado no processo por assinatura (`plano_da_versao`). Sem a migration 17
ou com a tabela vazia, o plano fica vazio e vale a regra antiga: toda conta de um grupo da
DRE entra, com o sinal do grupo.
"""

import re
import threading
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any

from app.core.cache import existe, memo
from app.core.db import Conexao

COMPETENCIA_DRE = frozenset({"CO", "CO/CA"})
COMPETENCIA_CAIXA = frozenset({"CA", "CO/CA"})

SQL_PLANO = """
    select id_descritivo, descritivo, id_nivel_1, nivel_1, id_nivel_2, nivel_2, fator, caixa,
           competencia
      from cfg.plano_conta
"""


def normalizar(texto: str | None) -> str | None:
    """Id_Descritivo como no plano: números separados por ponto ("110.03;14" → "110.03.14").
    Sem separador, 3 + 2 + o resto dos dígitos ("1400101" → "140.01.01")."""
    if not texto:
        return None
    partes = re.findall(r"\d+", texto)
    if not partes:
        return None
    if len(partes) == 1:
        d = partes[0]
        partes = [d[:3], d[3:5], d[5:]]
    return ".".join(p for p in partes if p)


@dataclass(frozen=True)
class Conta:
    id_descritivo: str
    descritivo: str
    id_nivel_2: str
    nivel_2: str
    fator: int
    # FCO, FCI ou FCF
    caixa: str | None
    # CO, CA ou CO/CA
    competencia: str | None
    # grupo ("100.00", "(+) RECEITA BRUTA")
    id_nivel_1: str = ""
    nivel_1: str = ""


@dataclass(frozen=True)
class Plano:
    contas: Mapping[str, Conta] = field(default_factory=dict)

    @property
    def vazio(self) -> bool:
        return not self.contas

    def conta(self, codigo: str) -> Conta | None:
        return self.contas.get(codigo)

    def na_dre(self, codigo: str) -> bool:
        """Entra na DRE: competência CO ou CO/CA (plano vazio: toda conta)."""
        if self.vazio:
            return True
        c = self.contas.get(codigo)
        return c is not None and c.competencia in COMPETENCIA_DRE

    def no_caixa(self, codigo: str) -> bool:
        """Entra no fluxo de caixa: competência CA ou CO/CA (plano vazio: toda conta)."""
        if self.vazio:
            return True
        c = self.contas.get(codigo)
        return c is not None and c.competencia in COMPETENCIA_CAIXA

    def fator(self, codigo: str) -> int | None:
        c = self.contas.get(codigo)
        return c.fator if c is not None else None

    def nome(self, codigo: str) -> str | None:
        """Descritivo da conta (nível 3) ou o nome do nível 2."""
        if codigo in self.contas:
            return self.contas[codigo].descritivo
        return self._niveis_2.get(codigo)

    def nome_nivel_1(self, codigo: str) -> str | None:
        """Nome do grupo (nível 1), sem o sinal do plano: "(+) RECEITA BRUTA" → "RECEITA
        BRUTA"."""
        return self._niveis_1.get(codigo)

    @cached_property
    def _niveis_2(self) -> dict[str, str]:
        return _mais_comum((c.id_nivel_2, c.nivel_2) for c in self.contas.values())

    @cached_property
    def _niveis_1(self) -> dict[str, str]:
        return _mais_comum(
            (c.id_nivel_1, SINAL_DO_NOME.sub("", c.nivel_1).strip())
            for c in self.contas.values()
            if c.id_nivel_1
        )


# "(+) ", "(-) ", "(=) " no começo do nome do grupo
SINAL_DO_NOME = re.compile(r"^\s*\([+\-=]\)\s*")


def _mais_comum(pares: Iterable[tuple[str, str]]) -> dict[str, str]:
    # o plano repete o nome do nível em cada conta, às vezes diferente: vale o mais comum
    nomes: dict[str, Counter[str]] = {}
    for codigo, nome in pares:
        nomes.setdefault(codigo, Counter())[nome] += 1
    return {k: v.most_common(1)[0][0] for k, v in nomes.items()}


def plano_das_linhas(linhas: Iterable[Mapping[str, Any]]) -> Plano:
    contas: dict[str, Conta] = {}
    for r in linhas:
        codigo = normalizar(r["id_descritivo"])
        if codigo is None:
            continue
        contas[codigo] = Conta(
            id_descritivo=codigo,
            descritivo=r["descritivo"],
            id_nivel_2=normalizar(r["id_nivel_2"]) or "",
            nivel_2=r["nivel_2"],
            fator=int(r["fator"]),
            caixa=r["caixa"],
            competencia=r["competencia"],
            # sem as duas colunas na consulta (linhas antigas, testes): grupo sem nome
            id_nivel_1=normalizar(r.get("id_nivel_1")) or "",
            nivel_1=r.get("nivel_1") or "",
        )
    return Plano(contas)


# Assinatura do plano inteiro, pronta do banco: a pré-leitura traz só ela, e o plano montado
# fica guardado no processo por assinatura (o plano é o mesmo para todos os clientes e muda
# raramente; trazer e montar as ~640 linhas a cada requisição custava uns 5 ms de CPU).
SQL_VERSAO_PLANO = """
    select md5(coalesce(string_agg(
               concat_ws('|', id_descritivo, descritivo, id_nivel_1, nivel_1, id_nivel_2,
                         nivel_2, fator::text, coalesce(caixa, ''), coalesce(competencia, '')),
               ',' order by id_descritivo), '')) as versao
      from cfg.plano_conta
"""

_guardado: tuple[str, Plano] | None = None
_trava = threading.Lock()


def plano_guardado() -> bool:
    """Já há um plano montado no processo (a pré-leitura só pede as linhas quando não há)."""
    return _guardado is not None


def plano_da_versao(versao: str, ler: Callable[[], Plano]) -> Plano:
    """O plano montado da `versao`; outra versão (ou nenhuma guardada): `ler()` e guarda."""
    global _guardado
    atual = _guardado
    if atual is not None and atual[0] == versao:
        return atual[1]
    plano = ler()
    with _trava:
        _guardado = (versao, plano)
    return plano


def ler_plano(conn: Conexao) -> Plano:
    """O plano, uma vez por requisição; vazio sem a migration 17."""

    def ler() -> Plano:
        if not existe(conn, "cfg.plano_conta"):
            return Plano()
        return plano_das_linhas(conn.execute(SQL_PLANO).fetchall())

    return memo(("plano",), ler)
