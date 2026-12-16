"""Storage, tipos do arquivo, fontes e conexão — sem banco e sem Storage de verdade."""

import uuid
from datetime import date, datetime
from decimal import Decimal

import httpx
import pyarrow as pa
import pytest

from carga import tabela
from carga.arquivo import Progresso, abrir_parquet, ler_data_snapshot
from carga.config import Settings
from carga.db import conectar
from carga.erros import ErroCarga
from carga.fontes import Fonte, fontes_em_conflito
from carga.lancamento import preparar
from carga.main import baixar_uma_vez
from carga.storage import baixar
from carga.tabela import no_formato_do_mart, origem_das_colunas, separar_do_cliente
from tests.conftest import gerar_parquet

D = date(2026, 10, 13)


def _settings(**kwargs: object) -> Settings:
    base: dict[str, object] = {
        "database_url_carga": "postgresql://carga@127.0.0.1:5432/postgres",
        "supabase_url": "https://xyz.supabase.co/",
        "supabase_secret_key": "sb_secret_teste",
    }
    return Settings(**(base | kwargs))  # type: ignore[arg-type]


# --- config -----------------------------------------------------------------------


def test_config_padroes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATA_ESPERADA", "")  # input vazio do workflow = não definido
    s = _settings()
    assert s.supabase_bucket == "overnex-bucket"
    assert s.exigir_snapshot_novo is False
    assert s.data_esperada is None
    assert s.supabase_url == "https://xyz.supabase.co"


def test_config_le_ambiente(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXIGIR_SNAPSHOT_NOVO", "true")
    monkeypatch.setenv("DATA_ESPERADA", "2026-10-13")
    s = _settings()
    assert s.exigir_snapshot_novo is True
    assert s.data_esperada == D


def test_pooler_em_modo_transacao_recusado() -> None:
    s = _settings(
        database_url_carga="postgresql://carga.ref:x@aws-0.pooler.supabase.com:6543/postgres"
    )
    with pytest.raises(ErroCarga, match="modo sessão"):
        conectar(s)


# --- storage ----------------------------------------------------------------------


def _cliente(
    status: int, corpo: bytes = b"", vistos: list[httpx.Request] | None = None
) -> httpx.Client:
    def responder(request: httpx.Request) -> httpx.Response:
        if vistos is not None:
            vistos.append(request)
        return httpx.Response(status, content=corpo)

    return httpx.Client(transport=httpx.MockTransport(responder))


def test_storage_baixa_com_chave_nos_dois_headers() -> None:
    vistos: list[httpx.Request] = []
    dados = baixar(_settings(), "dataflow/t/t.parquet", _cliente(200, b"PAR1", vistos))
    assert dados == b"PAR1"
    req = vistos[0]
    assert (
        str(req.url)
        == "https://xyz.supabase.co/storage/v1/object/overnex-bucket/dataflow/t/t.parquet"
    )
    assert req.headers["apikey"] == "sb_secret_teste"
    assert req.headers["authorization"] == "Bearer sb_secret_teste"


@pytest.mark.parametrize(
    ("status", "corpo"),
    [
        (404, b""),
        (400, b'{"statusCode":"404","error":"not_found","message":"Object not found"}'),
    ],
)
def test_storage_404(status: int, corpo: bytes) -> None:
    with pytest.raises(
        ErroCarga, match=r"arquivo não existe no bucket: overnex-bucket/x/x\.parquet"
    ):
        baixar(_settings(), "x/x.parquet", _cliente(status, corpo))


@pytest.mark.parametrize(
    ("status", "corpo"),
    [(401, b""), (403, b""), (400, b'{"statusCode":"403","error":"Unauthorized"}')],
)
def test_storage_chave_errada(status: int, corpo: bytes) -> None:
    with pytest.raises(ErroCarga, match=r"acesso negado ao Storage.*SUPABASE_SECRET_KEY"):
        baixar(_settings(), "x/x.parquet", _cliente(status, corpo))


def test_storage_outro_erro() -> None:
    with pytest.raises(ErroCarga, match="HTTP 500"):
        baixar(_settings(), "x/x.parquet", _cliente(500, b"boom"))


# --- arquivo ----------------------------------------------------------------------

LINHAS = [("ALFA IND", date(2026, 1, 5), 1, Decimal("10.10"))]


def test_parquet_invalido() -> None:
    with pytest.raises(ErroCarga, match="Parquet válido"):
        abrir_parquet(b"isto nao e parquet")


def test_ler_data_snapshot() -> None:
    assert ler_data_snapshot(abrir_parquet(gerar_parquet(LINHAS, D))) == D


def test_sem_coluna_data_snapshot() -> None:
    arquivo = abrir_parquet(gerar_parquet(LINHAS, D, sem_colunas=["_data_snapshot"]))
    with pytest.raises(ErroCarga, match="não tem a coluna _data_snapshot"):
        ler_data_snapshot(arquivo)


def _tabela(**colunas: pa.Array) -> pa.Table:  # type: ignore[type-arg]
    base: dict[str, pa.Array] = {  # type: ignore[type-arg]
        "Empresa": pa.array(["A"]),
        "Data": pa.array([date(2026, 1, 5)], pa.date32()),
        "Id_Descritivo": pa.array([1], pa.int64()),
        "Valor": pa.array([Decimal("1.00")], pa.decimal128(18, 2)),
    }
    return pa.table(base | colunas)


def test_preparar_aceita_timestamp_e_converte_para_data() -> None:
    t = preparar(_tabela(Data=pa.array([datetime(2026, 1, 5, 13, 30)], pa.timestamp("us"))))
    assert t.column("Data").type == pa.date32()
    assert t.column("Data").to_pylist() == [date(2026, 1, 5)]


def test_preparar_aceita_id_decimal_inteiro_e_valor_float() -> None:
    preparar(
        _tabela(
            Id_Descritivo=pa.array([Decimal(7)], pa.decimal128(10, 0)),
            Valor=pa.array([0.1], pa.float64()),
        )
    )


@pytest.mark.parametrize(
    ("colunas", "mensagem"),
    [
        ({"Empresa": pa.array([1])}, "Empresa precisa ser texto"),
        ({"Data": pa.array(["2026-01-05"])}, "Data precisa ser data"),
        ({"Id_Descritivo": pa.array([1.5])}, "Id_Descritivo precisa ser inteiro"),
        ({"Valor": pa.array(["1,00"])}, "Valor precisa ser numérico"),
        ({"Valor": pa.array([float("nan")])}, "NaN ou infinito"),
        ({"Valor": pa.array([float("inf")])}, "NaN ou infinito"),
        ({"Empresa": pa.array([None], pa.string())}, r"nulos em: Empresa \(1\)"),
    ],
)
def test_preparar_recusa(colunas: dict[str, pa.Array], mensagem: str) -> None:  # type: ignore[type-arg]
    with pytest.raises(ErroCarga, match=mensagem):
        preparar(_tabela(**colunas))


# --- fontes -----------------------------------------------------------------------


def test_fontes_em_conflito() -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    fontes = [
        Fonte(1, a, "lancamento", "x/1.parquet"),
        Fonte(2, a, "lancamento", "x/2.parquet"),
        Fonte(3, b, "lancamento", "x/3.parquet"),
    ]
    assert fontes_em_conflito(fontes) == {1, 2}


def test_separar_do_cliente() -> None:
    dados = pa.table(
        {
            "EMPRESA": pa.array(["1 PJ", "1 Rap10", None, "2 PJ", "9 Nova", "1 PJ"]),
            "valor": pa.array([1, 2, 3, 4, 5, 6]),
        }
    )
    sep = separar_do_cliente(
        dados, "EMPRESA", do_cliente={"1 PJ", "2 PJ"}, todos={"1 PJ", "2 PJ", "1 Rap10"}
    )
    assert sep.dados.column("valor").to_pylist() == [1, 4, 6]
    assert sep.descartadas == 3
    assert sep.sem_cliente == ["9 Nova"]
    assert sep.linhas_sem_cliente == 1
    assert sep.sem_empresa == 1


def test_separar_do_cliente_com_empresa_numerica() -> None:
    dados = pa.table({"EMPRESA": pa.array([1, 2, 1]), "valor": pa.array([10, 20, 30])})
    sep = separar_do_cliente(dados, "EMPRESA", do_cliente={"1"}, todos={"1", "2"})
    assert sep.dados.column("valor").to_pylist() == [10, 30]
    assert sep.sem_cliente == []
    assert sep.linhas_sem_cliente == 0


def test_so_do_cliente_separa_os_motivos_e_marca_pendencia(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Auditoria de 16/12/2026, OV-05: com A (do cliente), B (de outro cliente), uma unidade
    nova e um nulo no mesmo arquivo, as linhas fecham por motivo, e só a unidade nova e o
    nulo viram pendência (em contagens, sem o código da unidade)."""
    monkeypatch.setattr(tabela, "empresas_mapeadas", lambda conn, cliente: ({"A"}, {"A", "B"}))
    dados = pa.table(
        {
            "EMPRESA": pa.array(["A", "A", "B", "B", "B", "Nova", "Nova", None]),
            "valor": pa.array(range(8)),
        }
    )
    fonte = Fonte(1, uuid.uuid4(), "tabela", "x/x.parquet")
    progresso = Progresso()

    ficou = tabela._so_do_cliente(object(), fonte, "EMPRESA", dados, progresso)  # type: ignore[arg-type]

    sep = separar_do_cliente(dados, "EMPRESA", {"A"}, {"A", "B"})
    # 2 do cliente + 3 de outro cliente + 2 da unidade nova + 1 sem empresa = 8
    assert ficou.num_rows == 2
    assert (sep.descartadas, sep.linhas_sem_cliente, sep.sem_empresa) == (6, 2, 1)
    assert progresso.pendencias == [
        "1 unidade do arquivo sem cadastro em nenhuma empresa (2 linhas fora da carga)",
        "1 linhas sem a unidade preenchida (fora da carga)",
    ]
    assert all("Nova" not in p for p in progresso.pendencias)
    # o código fica no aviso (mart.carga_fonte.mensagem), que a Gestão não mostra em fonte ok
    assert "Nova" in progresso.avisos[0]


def test_so_do_cliente_sem_pendencia_quando_so_ha_outros_clientes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tabela, "empresas_mapeadas", lambda conn, cliente: ({"A"}, {"A", "B"}))
    dados = pa.table({"EMPRESA": pa.array(["A", "B"]), "valor": pa.array([1, 2])})
    progresso = Progresso()
    fonte = Fonte(1, uuid.uuid4(), "tabela", "x/x.parquet")
    tabela._so_do_cliente(object(), fonte, "EMPRESA", dados, progresso)  # type: ignore[arg-type]
    assert progresso.pendencias == []


def test_baixar_uma_vez_guarda_so_o_arquivo_de_mais_de_uma_fonte() -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    fontes = [
        Fonte(1, a, "tabela", "x/comum.parquet"),
        Fonte(2, a, "tabela", "x/so_a.parquet"),
        Fonte(3, b, "tabela", "x/comum.parquet"),
    ]
    pedidos: list[str] = []

    def contar(caminho: str) -> bytes:
        pedidos.append(caminho)
        return caminho.encode()

    baixar_cache = baixar_uma_vez(contar, fontes)
    assert baixar_cache("x/comum.parquet") == b"x/comum.parquet"
    assert baixar_cache("x/so_a.parquet") == b"x/so_a.parquet"
    assert baixar_cache("x/comum.parquet") == b"x/comum.parquet"
    assert pedidos == ["x/comum.parquet", "x/so_a.parquet"]
    # depois da última fonte, o arquivo sai da memória: um pedido a mais baixa de novo
    baixar_cache("x/comum.parquet")
    assert pedidos.count("x/comum.parquet") == 2


def test_origem_das_colunas() -> None:
    origem = origem_das_colunas(
        ["en_numdoc", "Valor", "CodConta"], {"en_numdoc": "en_numdocumento", "CodConta": None}, "t"
    )
    assert origem == {"en_numdoc": "en_numdocumento", "Valor": "Valor", "CodConta": None}


def test_origem_das_colunas_recusa_coluna_que_nao_existe_no_mart() -> None:
    with pytest.raises(ErroCarga, match=r"não existem em mart\.t: Outra"):
        origem_das_colunas(["Valor"], {"Outra": "x"}, "t")


def test_no_formato_do_mart() -> None:
    dados = pa.table({"ID Descritivo": pa.array(["a", "b"]), "Valor": pa.array([1.0, 2.0])})
    tabela = no_formato_do_mart(
        dados,
        {"Id_Descritivo": "ID Descritivo", "Valor": "Valor", "Data": None, "CodConta": None},
        {"Id_Descritivo": "text", "Valor": "numeric", "Data": "date", "CodConta": "text"},
    )
    assert tabela.column_names == ["Id_Descritivo", "Valor", "Data", "CodConta"]
    assert tabela.column("Id_Descritivo").to_pylist() == ["a", "b"]
    assert tabela.column("Data").type == pa.date32()
    assert tabela.column("CodConta").to_pylist() == [None, None]
