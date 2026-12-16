"""GET /api/sessao: o que a moldura do front precisa antes de abrir uma tela.

Usuário (nome e e-mail do cadastro em seg.usuario, não do token), perfil, os clientes que a
pessoa pode abrir (o seletor de empresa do front) e, do cliente escolhido: as unidades
liberadas (`empresas`, na ordem da árvore), a árvore da bandeja "Negócios" (`negocios`:
setor › grupo › unidade, app/negocios/arvore.py; em toda empresa com unidade, mesmo com um
negócio só; null só sem unidade), telas liberadas (menu) e períodos com dados (filtro
"Período": os meses com faturado no resumo mensal e o mês do último snapshot, do mais recente
para o mais antigo).

Cliente escolhido: o de `?cliente=<slug>`, que só vale entre os clientes da pessoa (os
vínculos; para o Admin BORD, todos os ativos); slug de fora responde 403. Sem o slug, quem
tem um cliente só já recebe esse; o admin, quem tem mais de um e quem não tem nenhum recebem
`cliente: null` e as listas vazias, e o front mostra a Gestão, a escolha de empresa ou o
`aviso`. O `slug` volta aqui para o front montar a URL certa.

Telas liberadas = ligadas no cliente (cfg.cliente_tela), que valem nos setores das
unidades liberadas à pessoa (app/seguranca/setores.py) e em algum perfil dela; para o
admin, as ligadas que valem nos setores das unidades do cliente.

Desempenho: as consultas vão todas numa ida ao banco (pipeline), e a sessão agenda a
pré-montagem, em segundo plano, das telas liberadas (app/telas/preparo.py): quando o front
abre a primeira tela, ela já está pronta ou sendo montada.
"""

from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.cache import existe
from app.core.config import Settings, get_settings
from app.core.db import Conexao, Consulta, Pool, Sessao, get_pool, get_sessao
from app.negocios.arvore import SQL_SETORES, SQL_UNIDADES, negocios, ordenar, unidade_da_linha
from app.negocios.contrato import NegociosSessao
from app.seguranca import perfis
from app.seguranca.acesso import ClienteDaQuery, ContextoSessao, verificar_sessao
from app.seguranca.setores import tela_vale
from app.telas import preparo
from app.telas.moldura import (
    SQL_MESES,
    SQL_ULTIMA_CARGA,
    Cliente,
    ModeloCamel,
    carga_da_linha,
    cliente_da_linha,
    meses_disponiveis,
    rotulo_mes,
    rotulo_mes_curto,
)
from app.telas.preleitura import CLIENTE_ATUAL

router = APIRouter(prefix="/api/sessao", tags=["sessao"])

MSG_SEM_CLIENTE = "Sua conta ainda não tem empresa. Fale com a BORD para liberar o acesso."


class Usuario(ModeloCamel):
    nome: str | None
    email: str


class PerfilSessao(ModeloCamel):
    # admin, consultor, cliente_principal ou cliente_usuario
    id: str
    rotulo: str


class ClienteSessao(Cliente):
    slug: str


class Empresa(ModeloCamel):
    id: UUID
    nome: str


class PeriodoDisponivel(ModeloCamel):
    # AAAA-MM
    id: str
    rotulo: str
    # data dos dados mais recentes do mês
    dados_ate: date
    # o ano do mês (agrupa a grade do calendário do filtro "Período")
    ano: int
    # nome curto do mês, com a inicial maiúscula (a célula da grade), ex.: "Dez"
    rotulo_curto: str


class SessaoPayload(ModeloCamel):
    usuario: Usuario
    perfil: PerfilSessao
    # a pessoa abre a Gestão: o Admin BORD (inteira) e o Consultor por carteira (só leitura,
    # com as empresas dele; o que ele pode fazer vem em GET /api/admin/gestao, `permissoes`)
    gestao: bool
    # clientes que a pessoa pode abrir, por nome (o seletor de empresa)
    clientes: list[ClienteSessao]
    # o cliente escolhido; null = nenhum (as listas abaixo vêm vazias e `negocios` null)
    cliente: ClienteSessao | None
    papel: str | None
    # as unidades liberadas no cliente escolhido (cfg.empresa), na ordem da árvore: setor
    # (cfg.setor), grupo e nome, com ordem natural
    empresas: list[Empresa]
    # a árvore da bandeja "Negócios", mesmo com um negócio só (desde 04/12/2026); null só sem
    # nenhuma unidade liberada ou sem cliente escolhido
    negocios: NegociosSessao | None
    # códigos das telas ligadas no cliente, que valem nos setores das unidades liberadas e
    # liberadas à pessoa (ex.: "VG-01")
    telas: list[str]
    periodos: list[PeriodoDisponivel]
    # texto pronto para quem não tem cliente nenhum; null nos outros casos
    aviso: str | None


# As leituras da moldura vão na mesma ida da checagem de acesso, depois de
# seg.contexto_acesso, que define app.usuario_id e app.cliente_id na transação: a pessoa e o
# cliente vêm dela, não de parâmetro. Sem cliente escolhido, as do cliente voltam vazias.
SQL_USUARIO = "select nome, email from seg.usuario where id = (select seg.usuario_atual())"
# o RLS só mostra os clientes que a pessoa pode abrir (seg.clientes_vinculados)
SQL_CLIENTES = "select id, nome, logo_url, slug from cfg.cliente where ativo order by nome, id"
# a mesma regra da checagem (migration 38): admin, todas as ligadas; Cliente usuário, as
# marcas da pessoa; os outros, os perfis do vínculo
SQL_TELAS = """
    select codigo_tela
      from seg.telas_da_pessoa((select seg.usuario_atual()), (select seg.cliente_atual()))
     order by codigo_tela
"""


def consultas_da_sessao(conn: Conexao) -> dict[str, Consulta]:
    """O que a moldura lê, para ir junto com a checagem (uma ida ao banco só)."""

    def do_cliente(consulta: str) -> Consulta:
        return consulta.replace("%s", CLIENTE_ATUAL), None

    consultas: dict[str, Consulta] = {
        "usuario": (SQL_USUARIO, None),
        "clientes": (SQL_CLIENTES, None),
        # o RLS só mostra as unidades liberadas à pessoa (para o admin, todas)
        "empresas": do_cliente(SQL_UNIDADES),
        "setores": (SQL_SETORES, None),
        "telas": (SQL_TELAS, None),
        "carga": do_cliente(SQL_ULTIMA_CARGA),
    }
    if existe(conn, "mart.resumo_mensal"):  # sem a migration 8, só o mês do snapshot
        consultas["meses"] = do_cliente(SQL_MESES)
    return consultas


def exigir_sessao_com_moldura(
    sessao: Annotated[Sessao, Depends(get_sessao)],
    cliente: ClienteDaQuery = None,
) -> ContextoSessao:
    """Dependência sem tela (usuário ativo e o cliente escolhido, se houver, ou 403), com as
    leituras da moldura na mesma ida (em `sessao.adiantadas`)."""
    return verificar_sessao(sessao, cliente, junto=consultas_da_sessao(sessao.conn))


def _cliente(linha: dict[str, Any]) -> ClienteSessao:
    base = cliente_da_linha(linha)
    return ClienteSessao(
        nome=base.nome, sigla=base.sigla, logo_url=base.logo_url, slug=linha["slug"]
    )


@router.get(
    "",
    response_model_exclude_defaults=True,
    responses={
        401: {"description": "Não autenticado."},
        403: {"description": "Acesso negado (inclusive `cliente` que a pessoa não pode abrir)."},
    },
)
def sessao(
    ctx: Annotated[ContextoSessao, Depends(exigir_sessao_com_moldura)],
    pool: Annotated[Pool, Depends(get_pool)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SessaoPayload:
    admin = ctx.perfil == perfis.ADMIN
    # lidas na mesma ida da checagem (exigir_sessao_com_moldura)
    linhas = ctx.sessao.adiantadas
    if not linhas.get("usuario"):  # a checagem já garantiu o usuário
        raise LookupError("usuário da sessão não encontrado")
    usuario = linhas["usuario"][0]
    clientes = [_cliente(r) for r in linhas["clientes"]]

    escolhido: ClienteSessao | None = None
    telas: list[str] = []
    periodos: list[PeriodoDisponivel] = []
    ordem = {r["id"]: i for i, r in enumerate(linhas.get("setores", []))}
    # sem cliente escolhido, nenhuma unidade (a consulta já volta vazia: o cliente é o da
    # transação)
    unidades = (
        ordenar((unidade_da_linha(r) for r in linhas.get("empresas", [])), ordem)
        if ctx.cliente_id is not None
        else []
    )
    arvore: NegociosSessao | None = None
    if ctx.cliente_id is not None:
        do_cliente = [r for r in linhas["clientes"] if r["id"] == ctx.cliente_id]
        if not do_cliente:  # a checagem já garantiu o cliente
            raise LookupError("cliente escolhido não encontrado")
        escolhido = _cliente(do_cliente[0])
        carga = carga_da_linha(linhas["carga"][0] if linhas["carga"] else None)
        # painel de outro setor fica fora do menu (e da pré-montagem), mesmo ligado
        telas = [
            r["codigo_tela"] for r in linhas["telas"] if tela_vale(r["codigo_tela"], ctx.setores)
        ]
        # do mais recente para o mais antigo; o primeiro é o padrão da Visão geral
        periodos = [
            PeriodoDisponivel(
                id=m.mes.strftime("%Y-%m"),
                rotulo=rotulo_mes(m.mes),
                dados_ate=m.dados_ate,
                ano=m.mes.year,
                rotulo_curto=rotulo_mes_curto(m.mes),
            )
            for m in meses_disponiveis(
                [r["mes"] for r in linhas.get("meses", [])],
                carga.data_snapshot if carga else None,
            )
        ]
        rotulos = {r["id"]: r["rotulo"] for r in linhas["setores"]}
        arvore = negocios(unidades, rotulos, telas)
        # as telas ficam prontas em segundo plano enquanto o front abre a primeira
        preparo.agendar(pool, ctx.sessao.usuario, telas, settings, escolhido.slug)

    return SessaoPayload(
        usuario=Usuario(nome=usuario["nome"], email=usuario["email"]),
        perfil=PerfilSessao(id=ctx.perfil, rotulo=perfis.rotulo(ctx.perfil)),
        gestao=admin or ctx.perfil == perfis.CONSULTOR,
        clientes=clientes,
        cliente=escolhido,
        papel=ctx.papel,
        empresas=[Empresa(id=u.id, nome=u.nome) for u in unidades],
        negocios=arvore,
        telas=telas,
        periodos=periodos,
        aviso=MSG_SEM_CLIENTE if not clientes and not admin else None,
    )
