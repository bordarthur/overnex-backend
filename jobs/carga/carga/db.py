"""Conexão do role carga e o COPY das tabelas do arquivo."""

import io

import psycopg
import pyarrow as pa
import pyarrow.csv as pacsv
from psycopg import Connection, sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import TupleRow

from carga.config import Settings
from carga.erros import ErroCarga

Conexao = Connection[TupleRow]

LOTE_COPY = 50_000
# Sem cabeçalho; "needed" põe todo texto entre aspas, então o texto vazio vai como "" e o
# nulo como campo vazio sem aspas, que o COPY CSV lê como null.
_CSV = pacsv.WriteOptions(include_header=False, quoting_style="needed")


def _csv_serve(dados: pa.Table) -> bool:
    """O escritor de CSV do pyarrow conhece todos os tipos das colunas (testa sem linhas)."""
    try:
        pacsv.write_csv(dados.slice(0, 0), io.BytesIO(), _CSV)
    except (pa.ArrowNotImplementedError, pa.ArrowInvalid, pa.ArrowTypeError):
        return False
    return True


def copiar(
    conn: Conexao, destino: sql.Composable, dados: pa.Table, *, numerar: bool = False
) -> None:
    """COPY de `dados` para `destino` (tabela e colunas, na ordem das colunas de `dados`, com
    `_linha` na frente se `numerar`: 1, 2, 3... na ordem do arquivo).

    Cada lote vai como CSV escrito pelo pyarrow, sem passar linha a linha por objetos Python
    (o que pesava na carga das tabelas grandes). Com um tipo que o CSV do pyarrow não
    escreve, cai no COPY linha a linha do psycopg, como antes.
    """
    csv = _csv_serve(dados)
    formato = sql.SQL(" (format csv)") if csv else sql.SQL("")
    with (
        conn.cursor() as cur,
        cur.copy(sql.SQL("copy {} from stdin").format(destino) + formato) as copy,
    ):
        numero = 0
        for lote in dados.to_batches(max_chunksize=LOTE_COPY):
            if csv:
                if numerar:
                    linha = pa.array(range(numero + 1, numero + 1 + lote.num_rows), pa.int64())
                    lote = pa.RecordBatch.from_arrays(
                        [linha, *lote.columns], names=["_linha", *lote.schema.names]
                    )
                saida = io.BytesIO()
                pacsv.write_csv(lote, saida, _CSV)
                copy.write(saida.getbuffer())
                numero += lote.num_rows
                continue
            valores = [lote.column(i).to_pylist() for i in range(lote.num_columns)]
            for linha_py in zip(*valores, strict=True):
                numero += 1
                copy.write_row((numero, *linha_py) if numerar else linha_py)


# Pooler do Supabase em modo transação: quebra o COPY e a transação longa da carga.
PORTA_POOLER_TRANSACAO = "6543"


def conectar(settings: Settings) -> Conexao:
    """autocommit=True: cada escrita de controle (mart.carga*) é gravada na hora; a troca
    dos dados de cada fonte roda num `with conn.transaction()` explícito."""
    url = settings.database_url_carga.get_secret_value()
    if str(conninfo_to_dict(url).get("port", "")) == PORTA_POOLER_TRANSACAO:
        raise ErroCarga(
            "DATABASE_URL_CARGA aponta para o pooler em modo transação (6543); "
            "use o pooler em modo sessão (porta 5432)"
        )
    return psycopg.connect(url, autocommit=True, application_name="overnex-carga")
