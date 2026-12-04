"""Conferência do cadastro depois do login (app.auth.cadastro) contra o banco local."""

from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest

from app.auth.cadastro import SessaoParada, UsuarioCadastrado, get_verificar_cadastro
from app.core.config import get_settings
from app.core.db import Pool, criar_pool
from tests.conftest import OID_A, OID_DESCONHECIDO, USUARIO_A

pytestmark = pytest.mark.db

RECURSO = "auth:teste"


@pytest.fixture(scope="module")
def pool() -> Iterator[Pool]:
    p = criar_pool(get_settings())
    p.open(wait=True, timeout=10)
    yield p
    p.close()


def _ultimo_log(conn: psycopg.Connection[tuple[Any, ...]], id_autenticacao: str) -> Any:
    return conn.execute(
        """
        select usuario_id::text, resultado, etapa_negada, motivo
          from seg.log_acesso
         where id_autenticacao = %s and codigo_tela = %s
         order by id desc
         limit 1
        """,
        (id_autenticacao, RECURSO),
    ).fetchone()


def test_usuario_ativo(pool: Pool, admin_conn: psycopg.Connection[tuple[Any, ...]]) -> None:
    cadastro = get_verificar_cadastro(pool)(UUID(OID_A), RECURSO)

    # Ana é Cliente principal: 4 h de sessão parada (padrão do perfil)
    assert cadastro == UsuarioCadastrado(
        nome="Ana Alfa", email="ana@alfa.example", inatividade_segundos=14400
    )
    assert _ultimo_log(admin_conn, OID_A) == (USUARIO_A, "permitido", None, None)


def test_usuario_desconhecido(pool: Pool, admin_conn: psycopg.Connection[tuple[Any, ...]]) -> None:
    assert get_verificar_cadastro(pool)(UUID(OID_DESCONHECIDO), RECURSO) is None
    assert _ultimo_log(admin_conn, OID_DESCONHECIDO) == (
        None,
        "negado",
        1,
        "usuário inexistente ou inativo",
    )


def test_usuario_inativo(pool: Pool, admin_conn: psycopg.Connection[tuple[Any, ...]]) -> None:
    admin_conn.execute("update seg.usuario set ativo = false where id = %s", (USUARIO_A,))
    try:
        assert get_verificar_cadastro(pool)(UUID(OID_A), RECURSO) is None
    finally:
        admin_conn.execute("update seg.usuario set ativo = true where id = %s", (USUARIO_A,))
    assert _ultimo_log(admin_conn, OID_A) == (
        USUARIO_A,
        "negado",
        1,
        "usuário inexistente ou inativo",
    )


# --- o uso da sessão de login na mesma ida ---------------------------------------------


def _sessoes(admin: psycopg.Connection[tuple[Any, ...]], sessao_id: UUID) -> int:
    linha = admin.execute(
        "select count(*) from seg.sessao_uso where sessao_id = %s", (sessao_id,)
    ).fetchone()
    assert linha is not None
    return int(linha[0])


def _logs(admin: psycopg.Connection[tuple[Any, ...]], recurso: str) -> int:
    linha = admin.execute(
        "select count(*) from seg.log_acesso where codigo_tela = %s", (recurso,)
    ).fetchone()
    assert linha is not None
    return int(linha[0])


def test_iniciar_registra_a_sessao_so_de_quem_esta_ativo(
    pool: Pool, admin_conn: psycopg.Connection[tuple[Any, ...]]
) -> None:
    verificar = get_verificar_cadastro(pool)
    ativa, inativa = uuid4(), uuid4()
    assert verificar(UUID(OID_A), RECURSO, sessao=("iniciar", ativa)) is not None
    assert _sessoes(admin_conn, ativa) == 1

    admin_conn.execute("update seg.usuario set ativo = false where id = %s", (USUARIO_A,))
    try:
        assert verificar(UUID(OID_A), RECURSO, sessao=("iniciar", inativa)) is None
    finally:
        admin_conn.execute("update seg.usuario set ativo = true where id = %s", (USUARIO_A,))
    assert _sessoes(admin_conn, inativa) == 0


def test_renovar_recusado_apaga_a_sessao_e_nao_grava_log(
    pool: Pool, admin_conn: psycopg.Connection[tuple[Any, ...]]
) -> None:
    verificar = get_verificar_cadastro(pool)
    sessao = uuid4()
    recurso = f"auth:teste-renovar-{sessao}"
    verificar(UUID(OID_A), recurso, sessao=("iniciar", sessao))
    assert _logs(admin_conn, recurso) == 1

    # dentro do limite: renova e grava o log
    assert verificar(UUID(OID_A), recurso, sessao=("renovar", sessao)) is not None
    assert _logs(admin_conn, recurso) == 2

    # parada há mais que as 4 h da Ana: recusada, sessão apagada, sem log
    admin_conn.execute(
        "update seg.sessao_uso set ultimo_uso = now() - interval '5 hours' where sessao_id = %s",
        (sessao,),
    )
    with pytest.raises(SessaoParada):
        verificar(UUID(OID_A), recurso, sessao=("renovar", sessao))
    assert _sessoes(admin_conn, sessao) == 0
    assert _logs(admin_conn, recurso) == 2
