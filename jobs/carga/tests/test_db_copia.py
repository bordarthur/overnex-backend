"""COPY das tabelas do arquivo (carga.db.copiar), sem banco: o que vai para o COPY."""

import csv
import io
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pyarrow as pa
from psycopg import sql

from carga import db


class Copia:
    def __init__(self) -> None:
        self.bytes = b""
        self.linhas: list[tuple[Any, ...]] = []

    def write(self, dados: Any) -> None:
        self.bytes += bytes(dados)

    def write_row(self, linha: tuple[Any, ...]) -> None:
        self.linhas.append(linha)


class Conexao:
    def __init__(self) -> None:
        self.copia = Copia()
        self.comandos: list[Any] = []

    @contextmanager
    def cursor(self) -> Iterator["Conexao"]:
        yield self

    @contextmanager
    def copy(self, comando: Any) -> Iterator[Copia]:
        self.comandos.append(comando)
        yield self.copia


def _copiar(dados: pa.Table, **kw: Any) -> Conexao:
    conn = Conexao()
    db.copiar(conn, sql.SQL("t (a, b)"), dados, **kw)  # type: ignore[arg-type]
    return conn


def test_csv_numerado_com_vazio_e_nulo_distintos() -> None:
    dados = pa.table({"a": ["", None, 'x"y,z'], "b": [1, None, 3]})
    conn = _copiar(dados, numerar=True)
    assert "format csv" in repr(conn.comandos[0])
    assert conn.copia.linhas == []
    assert conn.copia.bytes == b'1,"",1\n2,,\n3,"x""y,z",3\n'
    # o leitor de CSV lê o que o Postgres lê: aspas vazias = texto vazio
    linhas = list(csv.reader(io.StringIO(conn.copia.bytes.decode())))
    assert linhas == [["1", "", "1"], ["2", "", ""], ["3", 'x"y,z', "3"]]


def test_numeracao_continua_entre_lotes(monkeypatch: Any) -> None:
    monkeypatch.setattr(db, "LOTE_COPY", 2)
    conn = _copiar(pa.table({"a": ["p", "q", "r"], "b": [1, 2, 3]}), numerar=True)
    assert [linha.split(",")[0] for linha in conn.copia.bytes.decode().splitlines()] == [
        "1",
        "2",
        "3",
    ]


def test_sem_numerar() -> None:
    conn = _copiar(pa.table({"a": ["p"], "b": [1]}))
    assert conn.copia.bytes == b'"p",1\n'


def test_tipo_que_o_csv_nao_escreve_cai_no_copy_linha_a_linha() -> None:
    dados = pa.table({"a": pa.array([[1, 2], None], pa.list_(pa.int64())), "b": [1, 2]})
    assert not db._csv_serve(dados)
    conn = _copiar(dados, numerar=True)
    assert "format csv" not in repr(conn.comandos[0])
    assert conn.copia.linhas == [(1, [1, 2], 1), (2, None, 2)]
