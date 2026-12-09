"""Hook PreToolUse do Claude Code: commit e push só com a mudança registrada.

Antes de um `git commit` ou `git push` que o Claude roda, confere se o docs/MUDANCAS.md
entra junto:

- commit: o arquivo precisa estar no índice (ou modificado, com `-a`); num `--amend`,
  vale também se o último commit já o alterou;
- push: os commits que ainda não estão no remoto (`@{u}..HEAD`, ou os que não estão em
  nenhum remoto) precisam alterar o arquivo pelo menos uma vez.

Faltando, nega o comando e diz ao Claude o que escrever. Vale só para os comandos que o
Claude roda; quem faz commit pelo terminal não passa por aqui. Qualquer erro do próprio
hook deixa o comando seguir (não trava o trabalho por causa de um problema de git).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys

ARQUIVO = "docs/MUDANCAS.md"

# `git commit` ou `git push`, com opções globais antes (-C dir, -c chave=valor, --algo).
GIT = re.compile(
    r"(?:^|[;&|(\s])git(?:\s+-[Cc]\s+\S+|\s+--[\w-]+(?:=\S+)?)*\s+(commit|push)\b(.*)",
    re.DOTALL,
)


def git(raiz: str, *args: str) -> list[str]:
    saida = subprocess.run(
        ["git", "-C", raiz, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    return [linha.strip() for linha in saida.splitlines() if linha.strip()]


def negar(motivo: str) -> None:
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": motivo,
                }
            },
            ensure_ascii=True,  # no Windows, a saída sai na página de código local
        )
    )


INSTRUCAO = (
    f"Antes, registre a mudança em {ARQUIVO}: uma entrada no topo, no formato do arquivo "
    "(data dd/mm/aaaa, título curto, o que mudou e por quê, o que foi e o que não foi "
    "testado). Se a mudança altera algo que o docs/DOCUMENTACAO.md descreve, atualize-o "
    "também. Depois faça `git add` dos dois e rode o comando de novo."
)


def conferir_commit(raiz: str, resto: str) -> str | None:
    no_indice = git(raiz, "diff", "--cached", "--name-only")
    if ARQUIVO in no_indice:
        return None
    todos = re.search(r"\s(?:--all\b|-[A-Za-z]*a[A-Za-z]*\b)", resto)
    if todos and ARQUIVO in git(raiz, "diff", "--name-only"):
        return None
    if "--amend" in resto and ARQUIVO in git(raiz, "show", "--name-only", "--format=", "HEAD"):
        return None
    return f"Commit sem registro da mudança: {ARQUIVO} não está no commit. {INSTRUCAO}"


def conferir_push(raiz: str) -> str | None:
    try:
        git(raiz, "rev-parse", "--abbrev-ref", "@{u}")
        faixa = ["@{u}..HEAD"]
    except subprocess.CalledProcessError:
        faixa = ["HEAD", "--not", "--remotes"]
    commits = git(raiz, "log", "--no-merges", "--format=%h %s", *faixa)
    if not commits:
        return None
    mexidos = git(raiz, "log", "--no-merges", "--name-only", "--format=", *faixa)
    if ARQUIVO in mexidos:
        return None
    lista = "; ".join(commits[:10])
    return (
        f"Push sem registro da mudança: nenhum dos commits a enviar ({lista}) altera "
        f"{ARQUIVO}. {INSTRUCAO} Registre num commit novo (sem reescrever os já feitos)."
    )


def main() -> None:
    entrada = json.load(sys.stdin)
    comando = str(entrada.get("tool_input", {}).get("command", ""))
    achado = GIT.search(comando)
    if not achado:
        return
    raiz = os.environ.get("CLAUDE_PROJECT_DIR") or entrada.get("cwd") or os.getcwd()
    acao, resto = achado.group(1), achado.group(2)
    motivo = conferir_commit(raiz, resto) if acao == "commit" else conferir_push(raiz)
    if motivo:
        negar(motivo)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 - o hook nunca trava o comando por erro próprio
        pass
