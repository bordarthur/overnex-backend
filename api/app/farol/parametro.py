"""Faixas do farol de um indicador: cfg.parametro_cliente, com padrão no código.

Chave `farol.<indicador>`, valor jsonb com qualquer um destes campos (os ausentes vêm do
padrão): {"atencao": 100, "critico": 90, "maior_melhor": true, "min": 80, "max": 110,
"meta": 100, "referencia": 1120, "atencao_alem": 118}. Vale o parâmetro vigente na data de
referência. `atencao_alem` é o limite de atenção do outro lado da meta, só nos velocímetros
(ver Farol); sem ele, o de Farol.limite_alem. `critico_alem` (do velocímetro de 5 faixas, de
15/12/2026) é aceito e ignorado, com aviso no log.
`referencia` é a meta fixa do indicador na unidade dele (ex.: 1.120 clientes), para os
indicadores que, sem ela, comparam com a média dos meses anteriores.

Parâmetro inválido não derruba a tela: registra no log e usa o padrão.

Os parâmetros do cliente são lidos uma vez por requisição (parametros_do_cliente) e
escolhidos aqui pela vigência.
"""

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError

from app.core.cache import existe, memo
from app.core.db import Conexao
from app.farol.status import Faixa, status
from app.telas.contrato import Status

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Farol:
    """Faixas de um indicador.

    `faixa` são os limites do lado ruim da meta (abaixo dela quando maior é melhor). No
    velocímetro (desde 15/12/2026), o lado "bom" é saudável até quase a ponta do arco, com
    uma faixa pequena de atenção no fim (`atencao_alem`, na unidade do indicador; sem ele, o
    de `limite_alem`); do lado bom nunca é crítico. O arco fica simétrico em torno da meta,
    com 4 faixas: crítico › atenção › saudável › atenção (pequena), espelhadas no menor é
    melhor.

    `status` continua de um lado só (tabelas, kpis e cartões sem arco); `status_no_arco`
    segue a faixa do ponteiro.
    """

    faixa: Faixa
    # escala pedida do velocímetro; o arco desenhado é `arco()` (simétrico em torno da meta)
    minimo: Decimal
    maximo: Decimal
    meta: Decimal
    # referência fixa do indicador, na unidade dele (ex.: meta de 1.120 clientes).
    # None = o indicador usa a referência dele (ex.: média dos meses anteriores).
    referencia: Decimal | None = None
    # limite de atenção do outro lado da meta (o lado "bom"); None = o padrão de limite_alem()
    atencao_alem: Decimal | None = None

    def __post_init__(self) -> None:
        if self.atencao_alem is None:
            return
        a, c = self._normal(self.faixa.atencao), self._normal(self.faixa.critico)
        if self._normal(self.atencao_alem) <= max(a, c):
            raise ValueError(
                "atencao_alem precisa ficar além do limite de atenção, do lado bom da meta"
            )

    # ---- coordenada normalizada: distância da meta, positiva do lado bom ----

    def _sentido(self) -> Decimal:
        return Decimal(1) if self.faixa.maior_melhor else Decimal(-1)

    def _normal(self, valor: Decimal) -> Decimal:
        return (valor - self.meta) * self._sentido()

    def _absoluto(self, x: Decimal) -> Decimal:
        return self.meta + x * self._sentido()

    def _largura_atencao(self) -> Decimal:
        """Largura da faixa de atenção do lado ruim; sem ela (atenção = crítico), um décimo
        da escala pedida."""
        w = self._normal(self.faixa.atencao) - self._normal(self.faixa.critico)
        return w if w > 0 else (self.maximo - self.minimo) / 10

    def _alem_antigo(self) -> Decimal:
        """O limite do lado bom do velocímetro de 5 faixas (normalizado): depois da meta, a
        largura da faixa de atenção do lado ruim (ou o espelho do limite de atenção, se ele
        fica antes da meta e mais longe). Ex.: margem EBITDA (atenção −0,5 p.p., crítico
        −2,5 p.p.): +2 p.p."""
        a = self._normal(self.faixa.atencao)
        w = self._largura_atencao()
        return max(-a, w) if a < 0 else a + w

    def _raio(self) -> Decimal:
        """Meia largura do arco: cobre a escala pedida e deixa à vista a faixa crítica do
        lado ruim, com pelo menos metade da largura da atenção vizinha."""
        c = self._normal(self.faixa.critico)
        return max(
            self.meta - self.minimo,
            self.maximo - self.meta,
            -c + self._largura_atencao() / 2,
        )

    def limite_alem(self) -> Decimal:
        """Limite de atenção do lado bom da meta, na unidade do indicador: além dele, o
        velocímetro marca atenção.

        Padrão (PROVISÓRIO, a confirmar com o negócio; decisão do usuário de 15/12/2026): a
        ponta do arco menos meia largura da faixa de atenção do lado ruim, para o amarelo
        ficar pequeno no fim. Se isso cair antes do espelho do limite de atenção, vale o
        limite antigo (`_alem_antigo`). Ex.: vendas contra a meta (atenção 100, crítico 90,
        escala 80 a 110): arco de 80 a 120, atenção acima de 115."""
        if self.atencao_alem is not None:
            return self.atencao_alem
        a = self._normal(self.faixa.atencao)
        a2 = self._raio() - self._largura_atencao() / 2
        if a2 <= abs(a):
            a2 = self._alem_antigo()
        return self._absoluto(a2)

    def arco(self) -> tuple[Decimal, Decimal]:
        """(início, fim) do velocímetro: simétrico em torno da meta (ver `_raio`)."""
        raio = self._raio()
        return self.meta - raio, self.meta + raio

    def status(self, valor: Decimal) -> Status:
        """Status de um lado só: o lado bom da meta é sempre saudável."""
        s = status(valor, self.faixa)
        if s is None:  # status() só devolve None sem valor
            raise ValueError("valor sem status")
        return s

    def status_no_arco(self, valor: Decimal) -> Status:
        """Status da faixa do velocímetro em que o valor cai: longe demais da meta do lado
        bom é atenção (nunca crítico). Valor no limite fica na faixa melhor."""
        if self._normal(valor) > self._normal(self.limite_alem()):
            return "atencao"
        return self.status(valor)

    def ponteiro(self, valor: Decimal) -> Decimal:
        """O valor dentro do arco: fora dele, o ponteiro fica no limite."""
        inicio, fim = self.arco()
        return min(max(valor, inicio), fim)

    def faixa_saudavel(self) -> tuple[Decimal, Decimal]:
        """(de, até) da faixa saudável, dentro do arco (o fundo do minigráfico).

        Do limite de atenção até o limite do lado bom de antes de 15/12/2026 (`atencao_alem`
        ou `_alem_antigo`), e não até o de `limite_alem`: com ele, a faixa ficaria larga e
        achataria a linha. A DECIDIR com o usuário."""
        a2 = (
            self.atencao_alem
            if self.atencao_alem is not None
            else self._absoluto(self._alem_antigo())
        )
        de, ate = sorted((self.faixa.atencao, a2))
        return self.ponteiro(de), self.ponteiro(ate)

    def faixas(self) -> list[tuple[Decimal, Decimal, Status]]:
        """(de, até, status) das 4 faixas coloridas do velocímetro, da esquerda para a
        direita: crítico › atenção › saudável › atenção (pequena, no fim do arco) quando
        maior é melhor; atenção (pequena, no começo) › saudável › atenção › crítico quando
        menor é melhor."""
        f = self.faixa
        inicio, fim = self.arco()
        a2 = self.limite_alem()
        if f.maior_melhor:
            trechos: list[tuple[Decimal, Decimal, Status]] = [
                (inicio, f.critico, "critico"),
                (f.critico, f.atencao, "atencao"),
                (f.atencao, a2, "saudavel"),
                (a2, fim, "atencao"),
            ]
        else:
            trechos = [
                (inicio, a2, "atencao"),
                (a2, f.atencao, "saudavel"),
                (f.atencao, f.critico, "atencao"),
                (f.critico, fim, "critico"),
            ]
        recortados = [(self.ponteiro(de), self.ponteiro(ate), s) for de, ate, s in trechos]
        return [(de, ate, s) for de, ate, s in recortados if ate > de]


class _Parametro(BaseModel):
    model_config = ConfigDict(extra="forbid")

    atencao: Decimal | None = None
    critico: Decimal | None = None
    maior_melhor: bool | None = None
    min: Decimal | None = None
    max: Decimal | None = None
    meta: Decimal | None = None
    referencia: Decimal | None = None
    atencao_alem: Decimal | None = None
    # do velocímetro de 5 faixas (15/12/2026): aceito para o parâmetro gravado não cair no
    # padrão inteiro, e ignorado (farol() avisa no log)
    critico_alem: Any = None


# PROVISÓRIOS: os mesmos limites do mockup, até o negócio definir os de cada cliente.
# O lado "bom" da meta nos velocímetros vem do padrão de Farol.limite_alem() (decisão do
# usuário de 15/12/2026, no lugar dos atencao_alem/critico_alem confirmados mais cedo).
PADROES: dict[str, Farol] = {
    # atingimento da meta de vendas, em %
    "vendas_meta": Farol(
        faixa=Faixa(atencao=Decimal(100), critico=Decimal(90)),
        minimo=Decimal(80),
        maximo=Decimal(110),
        meta=Decimal(100),
    ),
    # os três abaixo: valor do mês em % da referência (média de 6 meses ou meta cadastrada)
    "clientes_compraram": Farol(
        faixa=Faixa(atencao=Decimal(100), critico=Decimal(90)),
        minimo=Decimal(80),
        maximo=Decimal(110),
        meta=Decimal(100),
    ),
    "ticket_pedido": Farol(
        faixa=Faixa(atencao=Decimal(100), critico=Decimal(95)),
        minimo=Decimal(85),
        maximo=Decimal(115),
        meta=Decimal(100),
    ),
    # CMV (desde 15/12/2026, pedido de 10/12): limites RELATIVOS em % do EBITDA médio de
    # 12 meses, o peso do aumento do CMV sobre o EBITDA: atenção acima da referência,
    # crítico acima de 10% do EBITDA. Convertidos em p.p. de CMV por escalado(), com o
    # EBITDA médio em % do faturado (seção Custos); ex.: EBITDA de 5,5%, crítico a partir
    # de +0,55 p.p.
    "cmv_ebitda": Farol(
        faixa=Faixa(atencao=Decimal(0), critico=Decimal(10), maior_melhor=False),
        minimo=Decimal(-30),
        maximo=Decimal(30),
        meta=Decimal(0),
    ),
    # CMV sem o EBITDA médio (sem lançamentos da DRE ou EBITDA ≤ 0): limites RELATIVOS, em
    # p.p. acima da referência do ramo (ver deslocado())
    "cmv": Farol(
        faixa=Faixa(atencao=Decimal("0.3"), critico=Decimal("1.5"), maior_melhor=False),
        minimo=Decimal(-4),
        maximo=Decimal(6),
        meta=Decimal(0),
    ),
    "produtos_cliente": Farol(
        faixa=Faixa(atencao=Decimal(100), critico=Decimal(90)),
        minimo=Decimal(70),
        maximo=Decimal(110),
        meta=Decimal(100),
    ),
    # Resultado: limites RELATIVOS, em p.p. da receita líquida contra o orçado (ou a média)
    "margem_ebitda": Farol(
        faixa=Faixa(atencao=Decimal("-0.5"), critico=Decimal("-2.5")),
        minimo=Decimal(-5),
        maximo=Decimal(2),
        meta=Decimal(0),
    ),
    "despesas_fixas": Farol(
        faixa=Faixa(atencao=Decimal(0), critico=Decimal("0.6"), maior_melhor=False),
        minimo=Decimal("-2.4"),
        maximo=Decimal("2.6"),
        meta=Decimal(0),
    ),
    # Visão geral (desde 15/12/2026, no lugar das fixas): despesas variáveis (grupo 130)
    "despesas_variaveis": Farol(
        faixa=Faixa(atencao=Decimal(0), critico=Decimal("0.6"), maior_melhor=False),
        minimo=Decimal("-2.4"),
        maximo=Decimal("2.6"),
        meta=Decimal(0),
    ),
    "folha_receita": Farol(
        faixa=Faixa(atencao=Decimal("0.3"), critico=Decimal("1.1"), maior_melhor=False),
        minimo=Decimal("-1.9"),
        maximo=Decimal("2.1"),
        meta=Decimal(0),
    ),
    # Resultado (painel): margem de segurança, em % da receita líquida (abaixo de 0, prejuízo)
    "margem_seguranca": Farol(
        faixa=Faixa(atencao=Decimal(10), critico=Decimal(0)),
        minimo=Decimal(-20),
        maximo=Decimal(50),
        meta=Decimal(20),
    ),
    # Financeiro: vencido sobre a carteira, em p.p. acima da média de 12 meses (RELATIVO)
    "inadimplencia": Farol(
        faixa=Faixa(atencao=Decimal(0), critico=Decimal(2), maior_melhor=False),
        minimo=Decimal(-6),
        maximo=Decimal(4),
        meta=Decimal(0),
    ),
    # prazos médios: limites RELATIVOS, em dias de distância da média de 6 meses
    "prazo_recebimento": Farol(
        faixa=Faixa(atencao=Decimal(0), critico=Decimal(5), maior_melhor=False),
        minimo=Decimal(-13),
        maximo=Decimal(17),
        meta=Decimal(0),
    ),
    "prazo_pagamento": Farol(
        faixa=Faixa(atencao=Decimal(0), critico=Decimal(-6)),
        minimo=Decimal(-16),
        maximo=Decimal(14),
        meta=Decimal(0),
    ),
    # Pessoas: desligamentos de 12 meses sobre a média de colaboradores, em %
    "turnover": Farol(
        faixa=Faixa(atencao=Decimal(15), critico=Decimal(30), maior_melhor=False),
        minimo=Decimal(0),
        maximo=Decimal(60),
        meta=Decimal(10),
    ),
    # a pagar lançado nos próximos 30 dias, em % da média paga por mês
    "pagar_lancado": Farol(
        faixa=Faixa(atencao=Decimal(80), critico=Decimal(50)),
        minimo=Decimal(0),
        maximo=Decimal(120),
        meta=Decimal(100),
    ),
}


def escalado(f: Farol, fator: Decimal) -> Farol:
    """Farol de limites relativos com os limites multiplicados por `fator` (> 0), para
    trocar de unidade antes do deslocado(). Ex.: o do CMV em % do EBITDA, com o EBITDA de
    5,5% do faturado (fator 0,055): crítico a partir de +0,55 p.p. de CMV."""
    if fator <= 0:
        raise ValueError("o fator precisa ser positivo")
    return Farol(
        faixa=Faixa(
            atencao=f.faixa.atencao * fator,
            critico=f.faixa.critico * fator,
            maior_melhor=f.faixa.maior_melhor,
        ),
        minimo=f.minimo * fator,
        maximo=f.maximo * fator,
        meta=f.meta * fator,
        referencia=f.referencia,
        atencao_alem=None if f.atencao_alem is None else f.atencao_alem * fator,
    )


def deslocado(f: Farol, base: Decimal) -> Farol:
    """Farol de limites relativos (ex.: CMV em p.p. da referência) levado para a base.

    Com base 84 e o padrão do CMV: meta 84, atenção a partir de 84,3, crítico a partir
    de 85,5, escala de 80 a 90.
    """
    return Farol(
        faixa=Faixa(
            atencao=f.faixa.atencao + base,
            critico=f.faixa.critico + base,
            maior_melhor=f.faixa.maior_melhor,
        ),
        minimo=f.minimo + base,
        maximo=f.maximo + base,
        meta=f.meta + base,
        referencia=f.referencia,
        atencao_alem=None if f.atencao_alem is None else f.atencao_alem + base,
    )


@dataclass(frozen=True)
class Parametro:
    chave: str
    valor: Any
    vigente_de: date
    vigente_ate: date | None


def parametros_do_cliente(conn: Conexao, cliente_id: UUID) -> list[Parametro]:
    """Todos os parâmetros do cliente (cfg.parametro_cliente), uma vez por requisição;
    vazio sem a migration 8."""

    def ler() -> list[Parametro]:
        if not existe(conn, "cfg.parametro_cliente"):
            return []
        return parametros_das_linhas(conn.execute(SQL_PARAMETROS, (cliente_id,)).fetchall())

    return memo(("parametros", cliente_id), ler)


SQL_PARAMETROS = """
    select chave, valor, vigente_de, vigente_ate
      from cfg.parametro_cliente
     where cliente_id = %s
"""


def parametros_das_linhas(linhas: list[Any]) -> list[Parametro]:
    return [Parametro(r["chave"], r["valor"], r["vigente_de"], r["vigente_ate"]) for r in linhas]


def vigente(parametros: list[Parametro], chave: str, data: date) -> Any | None:
    """Valor do parâmetro vigente na data (o de vigente_de mais recente); None sem ele."""
    validos = [
        p
        for p in parametros
        if p.chave == chave
        and p.vigente_de <= data
        and (p.vigente_ate is None or p.vigente_ate >= data)
    ]
    return max(validos, key=lambda p: p.vigente_de).valor if validos else None


def farol(conn: Conexao, cliente_id: UUID, indicador: str, referencia: date) -> Farol:
    padrao = PADROES[indicador]
    valor = vigente(parametros_do_cliente(conn, cliente_id), f"farol.{indicador}", referencia)
    if valor is None:
        return padrao
    try:
        p = _Parametro.model_validate(valor)
        if p.critico_alem is not None:
            logger.warning(
                "Parâmetro farol.%s (cliente %s): critico_alem ignorado (o velocímetro não tem "
                "mais crítico do lado bom)",
                indicador,
                cliente_id,
            )
        return Farol(
            faixa=Faixa(
                atencao=p.atencao if p.atencao is not None else padrao.faixa.atencao,
                critico=p.critico if p.critico is not None else padrao.faixa.critico,
                maior_melhor=(
                    p.maior_melhor if p.maior_melhor is not None else padrao.faixa.maior_melhor
                ),
            ),
            minimo=p.min if p.min is not None else padrao.minimo,
            maximo=p.max if p.max is not None else padrao.maximo,
            meta=p.meta if p.meta is not None else padrao.meta,
            referencia=p.referencia if p.referencia is not None else padrao.referencia,
            atencao_alem=p.atencao_alem if p.atencao_alem is not None else padrao.atencao_alem,
        )
    except (ValidationError, ValueError) as exc:
        logger.warning("Parâmetro farol.%s inválido (cliente %s): %s", indicador, cliente_id, exc)
        return padrao
