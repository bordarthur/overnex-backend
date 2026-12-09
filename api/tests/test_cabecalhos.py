"""Cabeçalhos de segurança de /api/* (app/core/cabecalhos.py) — sem banco."""

from fastapi import FastAPI, Response
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.cabecalhos import CabecalhosDaApi
from app.core.config import Ambiente, Settings
from app.main import create_app


def _app_simples() -> TestClient:
    app = FastAPI()

    @app.get("/api/dado")
    def dado() -> dict[str, int]:
        return {"valor": 1}

    @app.get("/api/com-cache")
    def com_cache(response: Response) -> dict[str, int]:
        response.headers["Cache-Control"] = "private, max-age=60"
        return {"valor": 2}

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.add_middleware(CabecalhosDaApi)
    return TestClient(app)


def test_api_sai_sem_cache_e_com_nosniff() -> None:
    r = _app_simples().get("/api/dado")

    assert r.status_code == 200
    assert r.json() == {"valor": 1}
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff"


def test_rota_que_define_o_proprio_cache_fica_com_ele() -> None:
    r = _app_simples().get("/api/com-cache")

    assert r.headers.get_list("cache-control") == ["private, max-age=60"]
    assert r.headers["x-content-type-options"] == "nosniff"


def test_fora_de_api_nao_muda() -> None:
    r = _app_simples().get("/health")

    assert "cache-control" not in r.headers
    assert "x-content-type-options" not in r.headers


def test_erros_da_api_tambem_saem_sem_cache() -> None:
    """No app de verdade: um 404 e o 403 do segredo do proxy também levam os cabeçalhos."""
    settings = Settings(
        database_url=SecretStr("postgresql://x@localhost/x"),
        supabase_url="https://projeto-teste.supabase.co",
        supabase_anon_key=SecretStr("sb_publishable_teste"),
        front_url="https://overnex.teste",
        ambiente=Ambiente.DEV,
        auth_fake=False,
        proxy_segredo=SecretStr("segredo-do-proxy-com-mais-de-32-caracteres"),
    )
    # sem o "with": o lifespan (que abre o pool de verdade) não roda
    cliente = TestClient(create_app(settings))

    negado = cliente.get("/api/sessao")
    assert negado.status_code == 403
    assert negado.headers.get_list("cache-control") == ["no-store"]
    assert negado.headers["x-content-type-options"] == "nosniff"

    inexistente = cliente.get(
        "/api/nao-existe", headers={"X-Proxy-Segredo": "segredo-do-proxy-com-mais-de-32-caracteres"}
    )
    assert inexistente.status_code == 404
    assert inexistente.headers["cache-control"] == "no-store"
