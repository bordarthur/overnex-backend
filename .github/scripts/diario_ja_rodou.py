"""Trava do diario.yml: a rodada do `schedule` do GitHub não roda se a carga já deu certo.

Desde 14/11/2026 o agendador do GitHub atrasa o `schedule` em até 17 h e descarta rodadas.
Quem dispara o diario.yml às 09:00 de Fortaleza é o pg_cron do Supabase
(supabase/producao/agendar_diario.sql), por `workflow_dispatch`. O `schedule` fica como
reserva: quando ele chega, este script procura uma rodada do workflow criada HOJE (desde a
meia-noite de Fortaleza, UTC−3) cujo job `carga` terminou com sucesso; se achar, os outros jobs
não rodam. Até 16/12/2026 a janela era de 20 horas: uma carga manual às 20h de ontem
dispensava a de hoje às 11h17 (auditoria de 16/12/2026, OV-19).

Só a biblioteca padrão (roda no Python do runner, sem instalar nada). Escreve `seguir=true` ou
`seguir=false` em $GITHUB_OUTPUT. Na dúvida (erro da API do GitHub), segue: rodar em dobro é
melhor que ficar sem carga.

Variáveis: GITHUB_EVENT_NAME, GITHUB_REPOSITORY, GITHUB_RUN_ID, GITHUB_TOKEN (permissão
actions: read), GITHUB_OUTPUT e, opcional, WORKFLOW (padrão diario.yml). Sem GITHUB_TOKEN,
consulta sem login (vale para repositório público).
"""

from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

API = "https://api.github.com"
JOB_CARGA = "carga"
# Fortaleza não tem horário de verão
FORTALEZA = timezone(timedelta(hours=-3))


def inicio_do_dia(agora: datetime) -> datetime:
    """A meia-noite de Fortaleza do dia de `agora`, em UTC (o dia de negócio da carga)."""
    local = agora.astimezone(FORTALEZA)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)


def _get(caminho: str, parametros: dict[str, str] | None = None) -> Any:
    url = f"{API}/{caminho}"
    if parametros:
        url += "?" + urllib.parse.urlencode(parametros)
    cabecalhos = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "overnex-diario-trava",
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        cabecalhos["Authorization"] = f"Bearer {token}"
    pedido = urllib.request.Request(url, headers=cabecalhos)
    with urllib.request.urlopen(pedido, timeout=20) as resposta:
        return json.load(resposta)


def carga_ok_recente(repo: str, workflow: str, run_atual: str, desde_utc: datetime) -> str | None:
    """A rodada mais nova (desde `desde_utc`) com o job `carga` em sucesso, como texto; ou
    None."""
    desde = desde_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    runs = _get(
        f"repos/{repo}/actions/workflows/{workflow}/runs",
        {"created": f">={desde}", "status": "completed", "per_page": "30"},
    )["workflow_runs"]
    for run in runs:  # a API devolve da mais nova para a mais antiga
        if str(run["id"]) == run_atual:
            continue
        jobs = _get(f"repos/{repo}/actions/runs/{run['id']}/jobs")["jobs"]
        if any(j["name"] == JOB_CARGA and j["conclusion"] == "success" for j in jobs):
            return f"rodada {run['id']} ({run['event']}, criada em {run['created_at']})"
    return None


def decidir() -> tuple[bool, str]:
    evento = os.environ.get("GITHUB_EVENT_NAME", "")
    if evento != "schedule":
        return True, f"evento {evento or '(vazio)'}: a trava só vale para o schedule"
    desde = inicio_do_dia(datetime.now(UTC))
    dia = f"{desde.astimezone(FORTALEZA):%d/%m/%Y}"
    try:
        achada = carga_ok_recente(
            os.environ["GITHUB_REPOSITORY"],
            os.environ.get("WORKFLOW", "diario.yml"),
            os.environ.get("GITHUB_RUN_ID", ""),
            desde,
        )
    except Exception as exc:  # noqa: BLE001 — qualquer falha aqui: segue com a carga
        return True, f"não deu para consultar o GitHub ({type(exc).__name__}): segue"
    if achada:
        return False, f"a carga já deu certo hoje ({dia}, Fortaleza): {achada}. Nada a fazer."
    return True, f"nenhuma carga com sucesso hoje ({dia}, Fortaleza): segue"


def main() -> int:
    seguir, motivo = decidir()
    print(motivo)
    saida = os.environ.get("GITHUB_OUTPUT")
    if saida:
        with open(saida, "a", encoding="utf-8") as arquivo:
            arquivo.write(f"seguir={'true' if seguir else 'false'}\n")
    if not seguir:
        # aparece no resumo da rodada no Actions
        print(f"::notice title=Rodada pulada::{motivo}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
