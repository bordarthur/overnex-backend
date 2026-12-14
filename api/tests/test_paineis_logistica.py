"""Painel Logística (LOG-01): acesso, filtros e o demo — sem banco.

Sem fonte de entregas do cliente, fora do demo a tela sai vazia, só com o aviso. A regra
com dado está em test_paineis_logistica_regra.py (sem banco) e _db.py (com banco).
"""

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.db import Sessao, get_sessao
from app.main import create_app
from app.seguranca.auth import UsuarioToken
from app.telas import preleitura
from app.telas.moldura import Cliente, UltimaCarga
from app.telas.paineis import router as paineis
from app.telas.paineis.contrato import PainelPayload
from app.telas.preleitura import Inicio

REF = date(2026, 10, 12)
USUARIO = UUID("a1000000-0000-4000-8000-000000000001")
CLIENTE = UUID("c1000000-0000-4000-8000-00000000000a")
EMPRESA = UUID("e1000000-0000-4000-8000-0000000000a1")
LOJA = UUID("e1000000-0000-4000-8000-0000000000a2")


class _Resultado:
    def __init__(self, linha: dict[str, Any] | None) -> None:
        self.linha = linha

    def fetchone(self) -> dict[str, Any] | None:
        return self.linha

    def fetchall(self) -> list[dict[str, Any]]:
        return [] if self.linha is None else [self.linha]


class _Conexao:
    def __init__(self, estado: dict[str, Any]) -> None:
        self.estado = estado

    def execute(self, consulta: str, params: Any = None) -> _Resultado:
        if "cfg.fonte_carga" in consulta:
            # as fontes do cliente: nenhuma (o painel sai vazio, só com o aviso)
            return _Resultado(None)
        assert "seg.contexto_acesso" in consulta
        unidades: dict[UUID, str | None] = self.estado["unidades"]
        return _Resultado(
            {
                "usuario_id": USUARIO,
                "ativo": True,
                "vinculos": [{"cliente_id": str(CLIENTE), "papel": "gestor"}],
                # True: o perfil vê dado nominal
                "perfis_tela": {str(CLIENTE): self.estado["nominal"]},
                "empresas": [
                    {"cliente_id": str(CLIENTE), "empresa_id": str(u), "setor": s}
                    for u, s in unidades.items()
                ],
                "perfil": "cliente_principal",
                "cliente_id": CLIENTE,
                "setores": sorted({s for s in unidades.values() if s}),
            }
        )


@pytest.fixture
def estado(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    e: dict[str, Any] = {
        "unidades": {EMPRESA: "distribuidora"},
        "nominal": True,
        "carga": UltimaCarga(REF, datetime(2026, 10, 12, 12, tzinfo=UTC)),
    }

    def preler(sessao: Any, cliente_id: Any, *, com_meses: bool = False) -> Inicio:
        return Inicio(
            carga=e["carga"],
            cliente=Cliente(nome="Alfa", sigla="AL", logo_url=None),
            meses=None,
            versao="",
        )

    monkeypatch.setattr(paineis, "preler", preler)
    for modulo in (paineis, preleitura):
        monkeypatch.setattr(modulo, "consultas_adiantadas", lambda conn, **_: {})
    return e


def _client(estado: dict[str, Any], *, demo: bool) -> TestClient:
    app = create_app()
    settings = get_settings().model_copy(
        update={"visao_geral_cache_segundos": 0, "visao_geral_demo": demo}
    )
    app.dependency_overrides[get_sessao] = lambda: Sessao(
        conn=_Conexao(estado),  # type: ignore[arg-type]
        usuario=UsuarioToken(id_autenticacao=UUID(int=1)),
    )
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


@pytest.fixture
def client(estado: dict[str, Any]) -> TestClient:
    return _client(estado, demo=False)


@pytest.fixture
def demo(estado: dict[str, Any]) -> TestClient:
    return _client(estado, demo=True)


# ---------- sem dado (fora do demo) ----------


def test_sem_tabelas_de_entregas_a_tela_sai_vazia(client: TestClient) -> None:
    r = client.get("/api/telas/logistica")

    assert r.status_code == 200
    corpo = r.json()
    assert corpo["tela"] == "logistica"
    assert corpo["dadosAte"] == "2026-10-12"
    for campo in ("filtros", "destaques", "kpis", "apoios", "cartoes"):
        assert corpo[campo] == [], campo
    assert corpo["escopo"] == {
        "setores": ["distribuidora"],
        "rotulo": "Este painel soma só a Distribuidora",
    }
    # com o escopo, o aviso explica a tela vazia (no lugar do aviso dos 30 dias)
    assert corpo["aviso"] == {
        "tom": "info",
        "texto": [
            {
                "texto": "Ainda sem dado de entregas nesta empresa. A Logística aparece quando a "
                "carga trouxer as entregas, as rotas e os veículos."
            }
        ],
    }


def test_sem_dado_a_chave_da_devolucao_vale_e_os_outros_filtros_nao(client: TestClient) -> None:
    for valor in ("rotas", "motoristas"):
        assert client.get("/api/telas/logistica", params={"devolucao": valor}).status_code == 200
    pedidos = [
        {"devolucao": "clientes"},
        {"rota": "fortaleza-centro"},
        {"veiculo": "vuc-01"},
        {"motorista": "todos"},
        {"cidade": "fortaleza"},
    ]
    for pedido in pedidos:
        r = client.get("/api/telas/logistica", params=pedido)
        assert (r.status_code, r.json()) == (422, {"detail": "Filtro inválido."}), pedido


def test_antes_da_primeira_carga_vem_vazio(client: TestClient, estado: dict[str, Any]) -> None:
    estado["carga"] = None
    corpo = client.get("/api/telas/logistica").json()
    assert (corpo["dadosAte"], corpo["cartoes"]) == (None, [])


# ---------- acesso ----------


def test_sem_unidade_pedida_do_setor_so_o_aviso(client: TestClient, estado: dict[str, Any]) -> None:
    estado["unidades"] = {EMPRESA: "distribuidora", LOJA: "varejo"}
    corpo = client.get("/api/telas/logistica", params={"unidades": str(LOJA)}).json()
    assert (corpo["cartoes"], corpo["kpis"]) == ([], [])
    assert corpo["aviso"] == {
        "tom": "info",
        "texto": [
            {
                "texto": "Logística é um painel da Distribuidora. Volta quando ela estiver "
                "marcada em Negócios."
            }
        ],
    }


def test_sem_distribuidora_ou_sem_dado_nominal_403(
    client: TestClient, estado: dict[str, Any]
) -> None:
    estado["unidades"] = {EMPRESA: "varejo"}
    assert client.get("/api/telas/logistica").status_code == 403
    # mostra motoristas e clientes: só para quem vê dado nominal
    estado["unidades"] = {EMPRESA: "distribuidora"}
    estado["nominal"] = False
    r = client.get("/api/telas/logistica")
    assert (r.status_code, r.json()) == (403, {"detail": "Acesso negado."})


def test_sem_mes(client: TestClient) -> None:
    # a tela não tem período: `mes` não é parâmetro dela (fica de fora, sem 422)
    assert client.get("/api/telas/logistica", params={"mes": "2026-09"}).status_code == 200


# ---------- demo ----------


def test_demo_e_o_mockup(demo: TestClient) -> None:
    r = demo.get("/api/telas/logistica")

    assert r.status_code == 200
    corpo = PainelPayload.model_validate(r.json())
    assert [(c.id, c.tipo, c.largura) for c in corpo.cartoes] == [
        ("prazo-12-meses", "graficos", 7),
        ("onde-prazo", "etapas", 5),
        ("rotas", "lista", 12),
        ("ocupacao-veiculos", "ocupacao", 6),
        ("viagens-folga", "graficos", 6),
        ("devolucoes-motivo", "barras-horizontais", 5),
        ("quem-devolve", "tabela", 7),
        ("motoristas", "lista", 12),
        ("custo-logistico", "graficos", 5),
        ("margem-apos-entrega", "graficos", 7),
        ("o-que-fazer", "destaques", 12),
    ]
    assert [f.id for f in corpo.filtros] == ["rota", "veiculo", "motorista", "cidade", "devolucao"]
    # padrão M3.8: o topo em cartões pequenos (destaques) e linha de números (apoios)
    assert corpo.kpis == []
    assert len(corpo.destaques) == 4
    assert all(r.json()["destaques"][i]["padrao"] == "vgx" for i in range(4))
    assert all(c["cabecalho"] == "vgx" and c["explicacao"] for c in r.json()["cartoes"])
    assert r.json()["escopo"]["setores"] == ["distribuidora"]
    # a rota abre as viagens, e a viagem abre os pedidos
    rotas = r.json()["cartoes"][2]
    viagem = rotas["linhas"][0]["abre"]["linhas"][0]
    assert rotas["linhas"][0]["abre"]["colunas"]
    assert viagem["abre"]["linhas"]


def test_demo_troca_onde_mais_volta_pelos_motoristas(demo: TestClient) -> None:
    def quem_devolve(params: dict[str, str]) -> dict[str, Any]:
        cartoes = demo.get("/api/telas/logistica", params=params).json()["cartoes"]
        (cartao,) = [c for c in cartoes if c["id"] == "quem-devolve"]
        return cartao

    rotas = quem_devolve({})
    motoristas = quem_devolve({"devolucao": "motoristas"})
    assert motoristas != rotas
    assert quem_devolve({"devolucao": "rotas"}) == rotas
    # os outros cartões não mudam
    todos = demo.get("/api/telas/logistica", params={"devolucao": "motoristas"}).json()
    assert len(todos["cartoes"]) == 11
    # os filtros da barra são conferidos contra os da fixture, mas não mudam os números
    assert demo.get("/api/telas/logistica", params={"rota": "caucaia"}).status_code == 200
    assert demo.get("/api/telas/logistica", params={"rota": "x"}).status_code == 422
