"""Confere, depois do login no Supabase Auth, se o usuário está ativo em seg.usuario, e
registra o uso da sessão de login (seg.sessao_uso), numa ida ao banco só.

Ter senha no Supabase não basta: só entra quem a LANN cadastrou e mantém ativo. A decisão
vai para seg.log_acesso (recurso "auth:<rota>"; negado = etapa 1).

Sessão parada: o limite é da pessoa, seg.usuario.sessao_minutos ou, sem ele, o padrão do
perfil (seg.limite_sessao, migration 28). Uso = pedido autenticado à API (gravado junto com
o commit, em app/core/db.py) ou renovação. Na conferência:
- "iniciar" (entrar, definir senha): a sessão nova conta como usada agora e marca o primeiro
  acesso, só se o cadastro está ativo;
- "renovar": a sessão parada há mais que o limite (ou sem registro) não renova e é apagada;
  aí não há conferência do cadastro nem log, e sai `SessaoParada` (o /renovar responde 401
  e encerra a sessão no GoTrue).
"""

from dataclasses import dataclass
from typing import Annotated, Literal, Protocol
from uuid import UUID

from fastapi import Depends

from app.core.db import Pool, get_pool


@dataclass(frozen=True)
class UsuarioCadastrado:
    nome: str | None
    email: str
    # tempo de sessão parada da pessoa (seg.limite_sessao), para o front contar
    inatividade_segundos: int


class SessaoParada(Exception):
    """A renovação foi recusada: sessão de login parada há mais que o limite ou sem registro."""


# o que fazer com a sessão de login na mesma ida: ("iniciar" | "renovar", session_id)
UsoDaSessao = tuple[Literal["iniciar", "renovar"], UUID]

# Tudo vai numa ida só (pipeline), em ordem. A renovação vem primeiro e guarda o resultado
# em app.renovou; o resolver define app.usuario_id (RLS de seg.usuario e do log; sem
# cadastro, fica vazio e o log sai com usuario_id nulo, como a política aceita).
SQL_RENOVAR = """
    select set_config('app.renovou', seg.renovar_sessao(%s, %s)::text, true) as renovou
"""

SQL_RESOLVER = """
    select set_config('app.usuario_id', u.id::text, true)
      from seg.resolver_usuario(%s) u
"""

SQL_CADASTRO = """
    select nome, email,
           extract(epoch from seg.limite_sessao(id_autenticacao))::integer as inatividade
      from seg.usuario
     where id = seg.usuario_atual()
       and ativo
"""

# sem log quando a renovação foi recusada (como antes de as duas irem juntas)
SQL_LOG = """
    insert into seg.log_acesso
        (usuario_id, id_autenticacao, codigo_tela, resultado, etapa_negada, motivo)
    select seg.usuario_atual(), %s, %s,
           case when c.ok then 'permitido' else 'negado' end,
           case when c.ok then null else 1 end,
           case when c.ok then null else 'usuário inexistente ou inativo' end
      from (select exists (
                select 1 from seg.usuario where id = seg.usuario_atual() and ativo
            ) as ok) c
     where current_setting('app.renovou', true) is distinct from 'false'
"""

# a sessão nova só para quem está ativo (iniciar_sessao marca o primeiro acesso)
SQL_INICIAR = """
    select seg.iniciar_sessao(%s, %s)
      from seg.usuario
     where id = seg.usuario_atual()
       and ativo
"""


class VerificarCadastro(Protocol):
    def __call__(
        self, id_autenticacao: UUID, recurso: str, *, sessao: UsoDaSessao | None = None
    ) -> UsuarioCadastrado | None:
        """Cadastro ativo, ou None se inexistente ou inativo; `sessao`: o uso da sessão de
        login na mesma ida (renovação recusada: SessaoParada)."""
        ...


def get_verificar_cadastro(pool: Annotated[Pool, Depends(get_pool)]) -> VerificarCadastro:
    def verificar(
        id_autenticacao: UUID, recurso: str, *, sessao: UsoDaSessao | None = None
    ) -> UsuarioCadastrado | None:
        acao, sessao_id = sessao if sessao is not None else (None, None)
        with pool.connection() as conn:
            try:
                # conexão em autocommit: o begin e o commit vão como comandos no mesmo
                # pipeline (o conn.commit() não confirmaria um begin ainda não enviado)
                with conn.pipeline():
                    conn.execute("begin")
                    renovou = (
                        conn.execute(SQL_RENOVAR, (sessao_id, id_autenticacao))
                        if acao == "renovar"
                        else None
                    )
                    conn.execute(SQL_RESOLVER, (id_autenticacao,))
                    dados = conn.execute(SQL_CADASTRO)
                    conn.execute(SQL_LOG, (id_autenticacao, recurso))
                    if acao == "iniciar":
                        conn.execute(SQL_INICIAR, (sessao_id, id_autenticacao))
                    # o commit grava também a sessão apagada pela renovação recusada
                    conn.execute("commit")
                linha = dados.fetchone()
                linha_renovou = renovou.fetchone() if renovou is not None else None
            except BaseException:
                conn.rollback()
                raise
        if linha_renovou is not None and linha_renovou["renovou"] != "true":
            raise SessaoParada
        if linha is None:
            return None
        return UsuarioCadastrado(
            nome=linha["nome"],
            email=linha["email"],
            inatividade_segundos=linha["inatividade"],
        )

    return verificar
