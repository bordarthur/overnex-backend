"""Seção Custos da Visão geral. REGRAS PROVISÓRIAS: confirmar com o negócio (ver TODO.md).

Usa as tabelas de vendas (f_vendas_*): custo = en_precus (custo TOTAL da linha, não o
unitário), faturado = en_VALTOT, CMV = custo ÷ faturado, em %. A abertura é pela coluna do
papel "abertura": no DW padrão, o ramo do cliente (en_ramo); na PJ Cortes, o grupo do
produto (it_grupo). Colunas por papel: ver vendas.py. O nome da abertura nos textos vem de
custos.abertura em cfg.parametro_cliente (padrão: ramo do cliente).

- referência: o CMV dos até 6 meses anteriores (soma do custo ÷ soma do faturado); não há
  orçado por ramo;
- farol (desde 15/12/2026, pedido de 10/12): a variação do CMV contra a referência
  convertida em variação do EBITDA médio dos 12 meses antes do mês (EBITDA da DRE da seção
  Resultado, em % do faturado, soma ÷ soma): 1 p.p. de CMV pesa 100 ÷ margem % do EBITDA
  (EBITDA de 5,5%: cerca de 18%). Limites em % do EBITDA (farol.cmv_ebitda em
  cfg.parametro_cliente; padrão: acima da referência atenção, acima de 10% do EBITDA
  crítico, escala de −30% a +30%). Sem o EBITDA médio (cliente sem lançamentos da DRE ou
  EBITDA ≤ 0 nos 12 meses), a regra antiga, em p.p. acima da referência (farol.cmv; padrão
  do mockup: +0,3 atenção, +1,5 crítico, escala de −4 a +6). A DRE dos 12 meses vai na
  mesma ida do histórico (consultas_de_custos);
- velocímetros: as N linhas (ramos) de maior custo no mês e um "Outros (K linhas)" com o
  resto somado (inclusive o ramo vazio). N vem do seletor "Linhas de custo", salvo para o
  cliente (preferencias.py): de 1 a 7 ou, no automático, o menor número de linhas que soma
  80% do custo do mês, no máximo 7;
- cartões: CMV do mês, margem bruta, lucro bruto e efeito no lucro do mês (diferença de
  CMV contra a referência, aplicada ao faturado projetado em dias úteis).

O histórico por ramo vem de mart.resumo_mensal com dimensão (migration 10); o mês de
referência vem da própria tabela de vendas ou, fora da janela dela, também do resumo
(faturado_ramo e custo_ramo).
"""

import logging
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from psycopg import sql
from pydantic import BaseModel, ValidationError

from app.core.cache import existe_coluna
from app.core.db import Conexao, Consulta, em_uma_ida
from app.farol.parametro import (
    Farol,
    deslocado,
    escalado,
    farol,
    parametros_do_cliente,
    vigente,
)
from app.seguranca.acesso import ContextoConsolidado
from app.telas.contrato import Status
from app.telas.moldura import MESES
from app.telas.visao_geral.contra_referencia import (
    MESES_CURTOS,
    Mensal,
    Razao,
    gauge,
    rotulo_eixo,
)
from app.telas.visao_geral.contrato import (
    Indicador,
    IndicadorPeriodo,
    Kpi,
    PeriodosIndicador,
    Secao,
    Tendencia,
    Valor,
)
from app.telas.visao_geral.preferencias import (
    LINHAS_CUSTO,
    LINHAS_CUSTO_AUTO,
    LINHAS_CUSTO_MAXIMO,
    LINHAS_CUSTO_PARTICIPACAO,
    PREFERENCIAS,
)
from app.telas.visao_geral.preferencias import valor as preferencia
from app.telas.visao_geral.projecao import projetar_faturado
from app.telas.visao_geral.resultado import EbitdaMedio, consultas_ebitda_medio, ebitda_medio
from app.telas.visao_geral.texto import moeda, numero
from app.telas.visao_geral.vendas import (
    BaseVendas,
    SecaoDoMes,
    TabelaDoCliente,
    de_todas,
    filtro_empresa,
)

logger = logging.getLogger(__name__)

MESES_REFERENCIA = 6
MESES_TENDENCIA = 6
INDICADOR = "cmv"
# o farol do CMV em % do EBITDA médio (com ele, no lugar de INDICADOR)
INDICADOR_EBITDA = "cmv_ebitda"
CMV = Razao("custo", "faturado")
# rótulo da carga para linhas com o ramo vazio (carga/resumo.py, SEM_DIMENSAO)
SEM_RAMO = "(vazio)"


class Abertura(BaseModel):
    """Nome da abertura nos textos (custos.abertura em cfg.parametro_cliente)."""

    # "CMV sem ramo", "por ramo do cliente", "Outros (5 ramos)"
    nome: str = "ramo"
    descricao: str = "ramo do cliente"
    plural: str = "ramos"


def abertura(conn: Conexao, cliente_id: UUID) -> Abertura:
    valor = vigente(parametros_do_cliente(conn, cliente_id), "custos.abertura", date.today())
    if valor is None:
        return Abertura()
    try:
        return Abertura.model_validate(valor)
    except ValidationError as exc:
        logger.warning("Parâmetro custos.abertura inválido (cliente %s): %s", cliente_id, exc)
        return Abertura()


def cmv(mensal: Mensal, meses: list[date]) -> Decimal | None:
    """CMV em % dos meses (soma ÷ soma)."""
    razao = CMV.valor(mensal, meses)
    return razao * 100 if razao is not None else None


@dataclass(frozen=True)
class _Referencia:
    valor: Decimal
    # "média de 6 meses" ou "mês anterior"
    nome: str
    artigo: str  # "a" ou "o"
    # "mar a ago"; None com um mês só
    intervalo: str | None = None

    @property
    def com_intervalo(self) -> str:
        """ "a média de 6 meses (mar a ago)" / "o mês anterior"."""
        sufixo = f" ({self.intervalo})" if self.intervalo else ""
        return f"{self.artigo} {self.nome}{sufixo}"

    @property
    def contraido(self) -> str:
        """ "da média de 6 meses" / "do mês anterior"."""
        return f"d{self.artigo} {self.nome}"


def _referencia(mensal: Mensal, ref: date) -> _Referencia | None:
    anteriores = [m for m in sorted(mensal) if m < ref and CMV.tem(mensal, m)][-MESES_REFERENCIA:]
    valor = cmv(mensal, anteriores)
    if valor is None:
        return None
    if len(anteriores) == 1:
        return _Referencia(valor, "mês anterior", "o")
    primeiro, ultimo = MESES_CURTOS[anteriores[0].month - 1], MESES_CURTOS[anteriores[-1].month - 1]
    return _Referencia(valor, f"média de {len(anteriores)} meses", "a", f"{primeiro} a {ultimo}")


def _pct(valor: Decimal) -> str:
    return f"{numero(valor, 1)}%"


def _qtd(valor: Decimal, casas: int = 1) -> str:
    """10 → "10"; 7,5 → "7,5"."""
    return numero(valor, 0 if valor == valor.to_integral_value() else casas)


def _pp(valor: Decimal) -> str:
    return f"{'+' if valor > 0 else ''}{numero(valor, 2)} p.p."


REGRA_PROVISORIA = "Regra provisória: os limites vão ser ajustáveis por empresa."


def farol_do_cmv(
    base_pp: Farol, base_ebitda: Farol, ebitda: EbitdaMedio | None
) -> tuple[Farol, str]:
    """O farol do CMV (limites relativos, em p.p., antes do deslocado()) e o texto de
    "Como o status é dado". Com o EBITDA médio positivo, os limites em % do EBITDA levados
    para p.p. de CMV (× margem ÷ 100); sem ele, os em p.p. (farol.cmv)."""
    if ebitda is None or ebitda.margem <= 0:
        a, c = base_pp.faixa.atencao, base_pp.faixa.critico
        return base_pp, (
            "Sem EBITDA positivo nos 12 meses anteriores, o status vem da distância do CMV "
            f"à referência: atenção a partir de {_pp(a)}, crítico a partir de {_pp(c)}. "
            + REGRA_PROVISORIA
        )
    fator = ebitda.margem / 100
    f = escalado(base_ebitda, fator)
    n = len(ebitda.meses)
    janela = (
        f"do mês anterior ({rotulo_eixo(ebitda.meses[0])})"
        if n == 1
        else f"de {n} meses ({rotulo_eixo(ebitda.meses[0])} a {rotulo_eixo(ebitda.meses[-1])})"
    )
    a, c = base_ebitda.faixa.atencao, base_ebitda.faixa.critico
    saudavel = (
        "até a referência" if a == 0 else f"até {_qtd(a)}% do EBITDA ({_pp(f.faixa.atencao)})"
    )
    return f, (
        f"O aumento do CMV sobre a referência é medido em % do EBITDA médio {janela}: "
        f"{_pct(ebitda.margem)} do faturado, então 1 p.p. de CMV pesa "
        f"{_qtd(100 / ebitda.margem)}% do EBITDA. Saudável {saudavel}; atenção até "
        f"{_qtd(c)}% do EBITDA ({_pp(f.faixa.critico)}); crítico acima disso. " + REGRA_PROVISORIA
    )


def indicador_cmv(
    id_: str, nome: str, ref: date, mensal: Mensal, base: Farol, regra: str | None = None
) -> Indicador | None:
    """Velocímetro de CMV; None sem dado no mês, sem mês anterior ou com tendência curta."""
    meses = sorted(m for m in mensal if m <= ref and CMV.tem(mensal, m))
    if not meses or meses[-1] != ref:
        return None
    tendencia = meses[-MESES_TENDENCIA:]
    referencia = _referencia(mensal, ref)
    valor_mes = cmv(mensal, [ref])
    meses_ano = [m for m in meses if m.year == ref.year]
    valor_ano = cmv(mensal, meses_ano)
    if len(tendencia) < 2 or referencia is None or valor_mes is None or valor_ano is None:
        return None

    f = deslocado(base, referencia.valor)
    contra = f"{referencia.com_intervalo}: {_pct(referencia.valor)}"

    def periodo(valor: Decimal, texto: str) -> IndicadorPeriodo:
        return IndicadorPeriodo(
            status=f.status_no_arco(valor),
            valor=Valor(valor=valor, unidade="pct", casas=1),
            ponteiro=f.ponteiro(valor),
            delta=Valor(valor=valor - referencia.valor, unidade="pp", casas=1),
            delta_ruim=valor > referencia.valor,
            referencia=texto,
        )

    primeiro = MESES_CURTOS[meses_ano[0].month - 1]
    intervalo = primeiro if len(meses_ano) == 1 else f"{primeiro} a {MESES_CURTOS[ref.month - 1]}"
    return Indicador(
        id=id_,
        nome=nome,
        origem="dw",
        gauge=gauge(f, "pct"),
        periodos=PeriodosIndicador(
            mes=periodo(valor_mes, f"do faturado, contra {contra}"),
            ano=periodo(valor_ano, f"de {intervalo}, contra {contra}"),
        ),
        tendencia=Tendencia(
            rotulos=[rotulo_eixo(m) for m in tendencia],
            real=[cmv(mensal, [m]) or Decimal(0) for m in tendencia],
            referencia=[referencia.valor] * len(tendencia),
            # a faixa saudável do velocímetro
            faixa=f.faixa_saudavel(),
            unidade="pct",
            casas=1,
        ),
        regra=regra,
    )


def _id(ramo: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", ramo.lower()).strip("-")
    return f"cmv-{slug or 'ramo'}"


def _nome(ramo: str, a: Abertura) -> str:
    return f"CMV sem {a.nome}" if ramo == SEM_RAMO else f"CMV de {ramo.lower()}"


def linhas_em_destaque(custos: Mapping[str, Decimal], escolha: str) -> list[str]:
    """As linhas com velocímetro próprio, da de maior custo no mês para a menor.

    `escolha`: "1" a "7", ou "auto" (o menor número de linhas que soma
    LINHAS_CUSTO_PARTICIPACAO% do custo do mês, no máximo LINHAS_CUSTO_MAXIMO). O ramo vazio
    e as linhas sem custo positivo nunca têm velocímetro próprio (vão para Outros), mas o
    custo delas conta no total do automático.
    """
    ordenadas = sorted(
        (r for r, c in custos.items() if r != SEM_RAMO and c > 0), key=lambda r: (-custos[r], r)
    )
    if escolha != LINHAS_CUSTO_AUTO:
        return ordenadas[: int(escolha)]
    alvo = sum(custos.values(), Decimal(0)) * LINHAS_CUSTO_PARTICIPACAO / 100
    destaque: list[str] = []
    acumulado = Decimal(0)
    for r in ordenadas[:LINHAS_CUSTO_MAXIMO]:
        if acumulado >= alvo:
            break
        destaque.append(r)
        acumulado += custos[r]
    return destaque


def nome_outros(quantas: int, a: Abertura) -> str:
    """ "Outros (11 linhas)" / "Outros (1 grupo)"."""
    return f"Outros ({quantas} {a.nome if quantas == 1 else a.plural})"


MEDIDAS_RAMO = {"faturado_ramo": "faturado", "custo_ramo": "custo"}


def _consulta_ramos_do_mes(
    ctx: ContextoConsolidado, tabelas: list[TabelaDoCliente], mes: date
) -> Consulta:
    """Faturado e custo do mês por ramo (abertura), das próprias tabelas de vendas."""
    campos = {"dia": "data", "ramo": "abertura", "valor": "valor", "custo": "custo"}
    return sql.SQL(
        """
        with v as ({vendas})
        select coalesce(nullif(ramo, ''), %(sem_ramo)s) as ramo,
               coalesce(sum(valor), 0) as faturado,
               coalesce(sum(custo), 0) as custo
          from v
         where dia >= %(mes)s and dia < %(mes)s::date + interval '1 month'
         group by 1
        """
    ).format(vendas=de_todas(tabelas, campos, filtro_empresa(ctx))), {
        "cliente": ctx.cliente_id,
        "empresas": list(ctx.empresas),
        "mes": mes,
        "sem_ramo": SEM_RAMO,
    }


def _ramos_das_linhas(linhas: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Decimal]]:
    return {r["ramo"]: {"faturado": r["faturado"], "custo": r["custo"]} for r in linhas}


def _ramos_do_mes(
    conn: Conexao, ctx: ContextoConsolidado, tabelas: list[TabelaDoCliente], mes: date
) -> dict[str, dict[str, Decimal]]:
    return _ramos_das_linhas(conn.execute(*_consulta_ramos_do_mes(ctx, tabelas, mes)))


def _consulta_historico_por_ramo(
    ctx: ContextoConsolidado, tabelas: list[TabelaDoCliente], de: date, ate: date
) -> Consulta:
    """faturado_ramo e custo_ramo do resumo mensal (só com a migration 10)."""
    return sql.SQL(
        """
        select dimensao, mes, medida, sum(valor) as valor
          from mart.resumo_mensal
         where cliente_id = %(cliente)s and tabela = any(%(tabelas)s) and {filtro}
           and medida = any(%(medidas)s) and dimensao <> ''
           and mes between %(de)s and %(ate)s
         group by dimensao, mes, medida
        """
    ).format(filtro=filtro_empresa(ctx, "empresa_id")), {
        "cliente": ctx.cliente_id,
        "empresas": list(ctx.empresas),
        "tabelas": [t.tabela for t in tabelas],
        "medidas": list(MEDIDAS_RAMO),
        "de": de,
        "ate": ate,
    }


def _historico_das_linhas(linhas: Iterable[Mapping[str, Any]]) -> dict[str, Mensal]:
    por_ramo: dict[str, Mensal] = {}
    for r in linhas:
        mes = por_ramo.setdefault(r["dimensao"], {}).setdefault(r["mes"], {})
        mes[MEDIDAS_RAMO[r["medida"]]] = r["valor"]
    return por_ramo


def _historico_por_ramo(
    conn: Conexao, ctx: ContextoConsolidado, tabelas: list[TabelaDoCliente], de: date, ate: date
) -> dict[str, Mensal]:
    """faturado_ramo e custo_ramo do resumo mensal; vazio sem a migration 10."""
    if not existe_coluna(conn, "mart.resumo_mensal", "dimensao"):
        return {}
    return _historico_das_linhas(conn.execute(*_consulta_historico_por_ramo(ctx, tabelas, de, ate)))


def consultas_de_custos(
    ctx: ContextoConsolidado,
    tabelas: list[TabelaDoCliente],
    inicio: date,
    ref: date,
    do_mes_das_tabelas: bool,
) -> dict[str, Consulta]:
    """As consultas de `secao_custos`, para irem na mesma ida das da seção Vendas (ver
    `secao_vendas`): o histórico por ramo e, com o mês de referência das tabelas de vendas,
    o mês por ramo."""
    consultas: dict[str, Consulta] = {}
    if existe_coluna(ctx.sessao.conn, "mart.resumo_mensal", "dimensao"):
        consultas[LIDA_HISTORICO] = _consulta_historico_por_ramo(ctx, tabelas, inicio, ref)
    if do_mes_das_tabelas:
        consultas[LIDA_RAMOS] = _consulta_ramos_do_mes(ctx, tabelas, ref)
    # a DRE dos 12 meses anteriores, para o farol em % do EBITDA
    for nome, consulta in consultas_ebitda_medio(ctx.sessao.conn, ctx, ref).items():
        consultas[PREFIXO_DRE + nome] = consulta
    return consultas


# nomes das linhas lidas junto com a seção Vendas (BaseVendas.lidas)
LIDA_HISTORICO = "custos.historico"
LIDA_RAMOS = "custos.ramos"
# + nome da leitura de resultado.consultas ("agrupados", "lancamentos"...)
PREFIXO_DRE = "custos.dre."


def _ebitda(ctx: ContextoConsolidado, base: BaseVendas) -> EbitdaMedio | None:
    """EBITDA médio dos 12 meses antes do mês: das linhas lidas junto com a seção Vendas
    ou, sem elas, lidas aqui."""
    conn, ref = ctx.sessao.conn, base.mes.mes
    if base.lidas is not None:
        linhas = {
            nome.removeprefix(PREFIXO_DRE): lidas
            for nome, lidas in base.lidas.items()
            if nome.startswith(PREFIXO_DRE)
        }
    else:
        consultas = consultas_ebitda_medio(conn, ctx, ref)
        linhas = em_uma_ida(conn, consultas) if consultas else {}
    return ebitda_medio(conn, ctx, ref, linhas)


def _somar(mensais: list[Mensal]) -> Mensal:
    total: Mensal = {}
    for mensal in mensais:
        for mes, medidas in mensal.items():
            destino = total.setdefault(mes, {})
            for nome, valor in medidas.items():
                destino[nome] = destino.get(nome, Decimal(0)) + valor
    return total


def kpis_custos(
    ref: date,
    ultimo_dia: date,
    faturado: Decimal,
    custo: Decimal,
    mensal: Mensal,
    faturado_projetado: Decimal | None,
    base: Farol,
) -> list[Kpi]:
    """CMV do mês, margem bruta, lucro bruto e efeito no lucro (este só com referência)."""
    if not faturado:
        return []
    cmv_mes = custo / faturado * 100
    referencia = _referencia(mensal, ref)
    f = deslocado(base, referencia.valor) if referencia else None
    status: Status | None = f.status(cmv_mes) if f else None
    ate = ultimo_dia.strftime("%d/%m")

    if referencia is not None:
        diferenca = cmv_mes - referencia.valor
        lado = "acima" if diferenca > 0 else "abaixo"
        sinal = "+" if diferenca > 0 else ""
        contexto_cmv = (
            f"{sinal}{numero(diferenca, 1)} p.p. {lado} {referencia.contraido} "
            f"({_pct(referencia.valor)})"
        )
        contexto_margem = f"{referencia.nome}: {_pct(100 - referencia.valor)}"
    else:
        contexto_cmv = "custo sobre o faturado"
        contexto_margem = "faturado menos custo, sobre o faturado"

    kpis = [
        Kpi(
            rotulo="CMV do mês",
            valor=Valor(valor=cmv_mes, unidade="pct", casas=1),
            contexto=contexto_cmv,
            status=status,
        ),
        Kpi(
            rotulo="Margem bruta",
            valor=Valor(valor=100 - cmv_mes, unidade="pct", casas=1),
            contexto=contexto_margem,
            status=status,
        ),
        Kpi(
            rotulo=f"Lucro bruto até {ate}",
            valor=Valor(valor=faturado - custo, unidade="brl"),
            contexto=f"sobre {moeda(faturado)} de faturado",
        ),
    ]
    if referencia is not None and faturado_projetado is not None:
        efeito = (referencia.valor - cmv_mes) / 100 * faturado_projetado
        kpis.append(
            Kpi(
                rotulo="Efeito no lucro do mês",
                valor=Valor(valor=efeito, unidade="brl"),
                contexto=(
                    "CMV acima da referência, na projeção"
                    if efeito < 0
                    else "CMV abaixo da referência, na projeção"
                ),
                status=status if efeito < 0 else "saudavel",
            )
        )
    return kpis


def secao_custos(ctx: ContextoConsolidado, base: BaseVendas) -> SecaoDoMes | None:
    conn = ctx.sessao.conn
    v = base.mes
    # sem custo no mês (en_precus vazio), CMV de 0% enganaria: a seção não sai
    if not v.faturado or not v.custo:
        return None
    f, regra = farol_do_cmv(
        farol(conn, ctx.cliente_id, INDICADOR, v.mes),
        farol(conn, ctx.cliente_id, INDICADOR_EBITDA, v.mes),
        _ebitda(ctx, base),
    )

    a = abertura(conn, ctx.cliente_id)
    # lidas na mesma ida da seção Vendas (consultas_de_custos); sem elas, lê aqui
    if base.lidas is not None:
        historico = _historico_das_linhas(base.lidas.get(LIDA_HISTORICO, []))
    else:
        historico = _historico_por_ramo(conn, ctx, base.tabelas, base.inicio, v.mes)
    if base.do_resumo:
        do_mes = {ramo: m[v.mes] for ramo, m in historico.items() if v.mes in m}
    else:
        if base.lidas is not None and LIDA_RAMOS in base.lidas:
            do_mes = _ramos_das_linhas(base.lidas[LIDA_RAMOS])
        else:
            do_mes = _ramos_do_mes(conn, ctx, base.tabelas, v.mes)
        for ramo, medidas in do_mes.items():
            historico.setdefault(ramo, {})[v.mes] = medidas

    escolha = preferencia(conn, ctx.cliente_id, LINHAS_CUSTO)
    destaque = linhas_em_destaque({r: m["custo"] for r, m in do_mes.items()}, escolha)
    indicadores = [
        indicador_cmv(_id(r), _nome(r, a), v.mes, historico[r], f, regra) for r in destaque
    ]
    resto = [r for r in do_mes if r not in destaque]
    if resto:
        ids = {_id(r) for r in destaque}
        indicadores.append(
            indicador_cmv(
                "cmv-outros" if "cmv-outros" not in ids else "cmv-outros-resto",
                nome_outros(len(resto), a),
                v.mes,
                _somar([m for r, m in historico.items() if r not in destaque]),
                f,
                regra,
            )
        )

    nome_mes = MESES[v.mes.month - 1].lower()
    secao = Secao(
        id="custos",
        titulo="Custos",
        modulo=None,
        resumo=f"Dados de {nome_mes} de {v.mes.year}, por {a.descricao}.",
        kpis=kpis_custos(
            v.mes,
            v.ultimo_dia,
            v.faturado,
            v.custo,
            base.mensal,
            projetar_faturado(v.faturado, v.ultimo_dia, base.feriados, v.dias_venda),
            f,
        ),
        seletor=PREFERENCIAS[LINHAS_CUSTO].seletor(escolha),
        cartoes=[],
        indicadores=[i for i in indicadores if i is not None],
    )
    return SecaoDoMes(secao=secao, mes=v.mes)
