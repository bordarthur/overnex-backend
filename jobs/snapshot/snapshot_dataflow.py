"""
Snapshot diário de tabelas do Azure SQL Database para o Supabase Storage.

Como funciona:
  1. Conecta no Azure SQL Database.
  2. Para cada tabela listada em TABELAS, lê todas as linhas (SELECT *).
  3. Mantém os tipos do banco (inteiros, decimais, datas etc.), adiciona a
     coluna _data_snapshot e grava um Parquet (zstd) em:
        <bucket>/<PREFIXO>/<tabela>/<tabela>.parquet
  4. Cada execução sobrescreve o arquivo anterior da tabela
     (fica sempre só a versão mais recente, sem histórico).

Agende para rodar uma vez por dia, depois da última carga das tabelas.

Variáveis de ambiente:
  SQL_SERVER            servidor, ex.: meuservidor.database.windows.net
  SQL_DATABASE          nome do banco
  TABELAS               tabelas separadas por vírgula ou uma por linha, no
                        formato schema.tabela (sem schema = dbo),
                        ex.: dbo.Vendas,Clientes
  SUPABASE_URL          ex.: https://xxxx.supabase.co
  SUPABASE_SECRET_KEY   chave secret (ou service_role legada) do projeto
  SUPABASE_BUCKET       bucket de destino (crie como privado)
  PREFIXO               (opcional) pasta raiz no bucket, padrão "dataflow"
  FUSO                  (opcional) fuso usado para a data do snapshot,
                        padrão America/Fortaleza
  DATA_SNAPSHOT         (opcional) força a data da coluna _data_snapshot,
                        AAAA-MM-DD
  SQL_DRIVER            (opcional) driver ODBC, padrão
                        "ODBC Driver 18 for SQL Server"

Autenticação no banco (uma das duas):
  - usuário SQL: SQL_USER e SQL_PASSWORD, ou
  - service principal do Entra ID: AZURE_CLIENT_ID e AZURE_CLIENT_SECRET,
    com um usuário criado no banco para o app e o papel db_datareader.
"""

import io
import os
import re
import struct
import sys
import unicodedata
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from time import sleep
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pyodbc
import requests


# ---------------------------------------------------------------- utilitários

def env(nome, padrao=None, obrigatoria=False):
    valor = os.environ.get(nome) or padrao  # vazio conta como não definida
    if obrigatoria and not valor:
        sys.exit(f"Variável de ambiente obrigatória ausente: {nome}")
    return valor


def slug(texto):
    """'dbo.Vendas Diárias' -> 'dbo_vendas_diarias' (seguro para caminho de arquivo)."""
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", texto.lower()).strip("_") or "tabela"


def separar_tabela(nome):
    """'dbo.Vendas' -> ('dbo', 'Vendas'); 'Vendas' -> ('dbo', 'Vendas')."""
    schema, _, tabela = nome.rpartition(".")
    return schema or "dbo", tabela


def colchetes(identificador):
    return "[" + identificador.replace("]", "]]") + "]"


# ---------------------------------------------------------------- Azure SQL

TENTATIVAS = 5  # conexões tentadas antes de desistir
ESPERA = 30     # segundos entre tentativas

def _valor_odbc(valor):
    """Protege valores com ; ou } na string de conexão."""
    return "{" + valor.replace("}", "}}") + "}"


def _datetimeoffset(valor):
    """pyodbc não converte datetimeoffset sozinho; devolve datetime em UTC."""
    a, mes, d, h, mi, s, ns, oh, om = struct.unpack("<6hI2h", valor)
    local = datetime(a, mes, d, h, mi, s, ns // 1000, timezone(timedelta(hours=oh, minutes=om)))
    return local.astimezone(timezone.utc)


def conectar():
    partes = [
        f"DRIVER={_valor_odbc(env('SQL_DRIVER', 'ODBC Driver 18 for SQL Server'))}",
        f"SERVER=tcp:{env('SQL_SERVER', obrigatoria=True)},1433",
        f"DATABASE={_valor_odbc(env('SQL_DATABASE', obrigatoria=True))}",
        "Encrypt=yes",
        "TrustServerCertificate=no",
        "Connection Timeout=120",
    ]
    if env("SQL_USER"):
        partes += [f"UID={_valor_odbc(env('SQL_USER'))}", f"PWD={_valor_odbc(env('SQL_PASSWORD', ''))}"]
    elif env("AZURE_CLIENT_ID"):
        partes += [
            "Authentication=ActiveDirectoryServicePrincipal",
            f"UID={_valor_odbc(env('AZURE_CLIENT_ID'))}",
            f"PWD={_valor_odbc(env('AZURE_CLIENT_SECRET', obrigatoria=True))}",
        ]
    else:
        sys.exit("Defina SQL_USER e SQL_PASSWORD, ou AZURE_CLIENT_ID e AZURE_CLIENT_SECRET.")

    # Banco serverless pausado demora para acordar: a 1ª tentativa costuma
    # dar timeout (HYT00) ou "not currently available" (40613).
    for tentativa in range(1, TENTATIVAS + 1):
        try:
            conexao = pyodbc.connect(";".join(partes))
            break
        except pyodbc.Error as erro:
            if tentativa == TENTATIVAS or not any(c in str(erro) for c in ("HYT00", "40613", "40197", "40501")):
                raise
            print(f"Banco indisponível (tentativa {tentativa}/{TENTATIVAS}), aguardando {ESPERA}s...")
            sleep(ESPERA)
    conexao.add_output_converter(-155, _datetimeoffset)  # -155 = datetimeoffset
    return conexao


# ---------------------------------------------------------------- tipos

def tipo_arrow(descricao):
    """Tipo do Parquet a partir de cursor.description (None = deixar o pyarrow inferir)."""
    _, tipo_py, _, _, precisao, escala, _ = descricao
    if tipo_py is Decimal and precisao:
        return pa.decimal128(min(precisao, 38), escala or 0)
    return {
        bool: pa.bool_(),
        int: pa.int64(),
        float: pa.float64(),
        str: pa.string(),
        bytes: pa.binary(),
        bytearray: pa.binary(),
        date: pa.date32(),
        datetime: pa.timestamp("us"),
        time: pa.time64("us"),
    }.get(tipo_py)


def coluna_arrow(valores, tipo):
    if tipo is not None:
        try:
            return pa.array(valores, type=tipo)
        except (pa.ArrowInvalid, pa.ArrowTypeError):
            pass  # ex.: datetimeoffset chega como datetime com fuso; deixa inferir
    return pa.array(valores)


# Linhas por lote: cada lote vira uma tabela Arrow e os objetos Python dele saem da memória.
# Com fetchall(), a tabela inteira ficava em objetos Python (várias vezes o tamanho dela no
# Parquet) e ainda em uma segunda cópia, transposta, antes do Arrow.
LOTE_LEITURA = 50_000


def _lote_arrow(descricao, tipos, linhas):
    colunas = list(zip(*linhas)) if linhas else [[] for _ in descricao]
    return pa.table({
        d[0]: coluna_arrow(list(valores), tipo)
        for d, tipo, valores in zip(descricao, tipos, colunas)
    })


def ler_tabela(conexao, schema, tabela):
    cursor = conexao.cursor()
    cursor.execute(f"SELECT * FROM {colchetes(schema)}.{colchetes(tabela)}")
    descricao = cursor.description
    tipos = [tipo_arrow(d) for d in descricao]
    lotes = []
    while linhas := cursor.fetchmany(LOTE_LEITURA):
        lotes.append(_lote_arrow(descricao, tipos, linhas))
    if not lotes:
        return _lote_arrow(descricao, tipos, [])
    # "permissive": a coluna de tipo inferido (sem tipo_arrow) pode sair nula num lote e com
    # valor em outro; os lotes se juntam no tipo de quem tem valor
    return pa.concat_tables(lotes, promote_options="permissive")


def para_parquet(tabela):
    buffer = io.BytesIO()
    pq.write_table(tabela, buffer, compression="zstd")
    return buffer.getvalue()


# ---------------------------------------------------------------- Supabase

# Erro 5xx ou queda de conexão no Storage costuma ser passageiro (ex.: 520 do Cloudflare em
# 06/11/2026, que derrubou o snapshot inteiro e, com ele, a carga do dia): tenta de novo
# depois de 10 s e de 30 s. Erro 4xx (chave, bucket, caminho) não melhora com outra tentativa.
ESPERAS_REENVIO = (10, 30)


def enviar_supabase(url_projeto, chave, bucket, caminho, dados):
    destino = f"{url_projeto.rstrip('/')}/storage/v1/object/{bucket}/{quote(caminho)}"
    resposta, motivo = None, ""
    for tentativa in range(len(ESPERAS_REENVIO) + 1):
        if tentativa:
            espera = ESPERAS_REENVIO[tentativa - 1]
            print(f"  nova tentativa de {caminho} em {espera} s ({motivo})", file=sys.stderr)
            sleep(espera)
        try:
            resposta = requests.post(
                destino,
                headers={
                    "Authorization": f"Bearer {chave}",
                    "apikey": chave,
                    "x-upsert": "true",  # sobrescreve o arquivo do dia se já existir
                    "Content-Type": "application/octet-stream",
                },
                data=dados,
                timeout=600,
            )
        except (requests.ConnectionError, requests.Timeout) as erro:
            resposta, motivo = None, type(erro).__name__
            continue
        if resposta.status_code < 300:
            return
        motivo = f"HTTP {resposta.status_code}"
        if resposta.status_code < 500:
            break
    # a página de erro do Cloudflare tem centenas de linhas de HTML: só o começo
    raise RuntimeError(f"Falha ao enviar {caminho}: {motivo} {resposta_curta(resposta)}")


def resposta_curta(resposta, limite=300):
    if resposta is None:
        return ""
    texto = " ".join(resposta.text.split())
    titulo = re.search(r"<title>(.*?)</title>", texto, re.IGNORECASE)
    if titulo:
        return titulo.group(1)
    return texto[:limite]


# ---------------------------------------------------------------- principal

def main():
    tabelas = [t.strip() for t in re.split(r"[,\n]", env("TABELAS", obrigatoria=True)) if t.strip()]
    sb_url = env("SUPABASE_URL", obrigatoria=True)
    sb_chave = env("SUPABASE_SECRET_KEY", obrigatoria=True)
    bucket = env("SUPABASE_BUCKET", obrigatoria=True)
    prefixo = env("PREFIXO", "dataflow").strip("/")
    fuso = ZoneInfo(env("FUSO", "America/Fortaleza"))
    dia = env("DATA_SNAPSHOT") or datetime.now(fuso).date().isoformat()

    conexao = conectar()
    falhas = []
    for nome in tabelas:
        schema, tabela = separar_tabela(nome)
        try:
            dados = ler_tabela(conexao, schema, tabela)
            dados = dados.append_column(
                "_data_snapshot",
                pa.repeat(pa.scalar(date.fromisoformat(dia), pa.date32()), dados.num_rows),
            )
            arquivo = para_parquet(dados)
            nome_slug = slug(nome)
            destino = f"{prefixo}/{nome_slug}/{nome_slug}.parquet"
            enviar_supabase(sb_url, sb_chave, bucket, destino, arquivo)
            print(f"OK  {nome}: {dados.num_rows:,} linhas, {len(arquivo) / 1e6:.1f} MB -> {bucket}/{destino}")
        except Exception as erro:  # segue para as próximas tabelas e falha no final
            print(f"ERRO  {nome}: {erro}", file=sys.stderr)
            falhas.append(nome)
    conexao.close()

    if falhas:
        sys.exit(f"Falha em {len(falhas)} tabela(s): {', '.join(falhas)}")


if __name__ == "__main__":
    main()
