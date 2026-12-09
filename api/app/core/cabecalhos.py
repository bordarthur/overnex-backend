"""Cabeçalhos de segurança de toda resposta de /api/*.

- `Cache-Control: no-store`: as respostas trazem números financeiros, cadastro e dados de
  pessoas; o navegador não pode guardá-las no cache em disco (computador compartilhado,
  dado que continua lá depois da saída). Uma rota que já define o próprio Cache-Control
  fica com o dela.
- `X-Content-Type-Options: nosniff`: o navegador não tenta adivinhar o tipo do corpo.

O `_headers` do front não alcança /api/*: essas respostas saem daqui, pelo Worker.

Middleware ASGI puro (sem BaseHTTPMiddleware): só mexe no início da resposta e não lê o corpo.
"""

from starlette.types import ASGIApp, Message, Receive, Scope, Send

PREFIXO = "/api/"
CABECALHOS: tuple[tuple[bytes, bytes], ...] = (
    (b"cache-control", b"no-store"),
    (b"x-content-type-options", b"nosniff"),
)


class CabecalhosDaApi:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(PREFIXO):
            await self.app(scope, receive, send)
            return

        async def enviar(mensagem: Message) -> None:
            if mensagem["type"] == "http.response.start":
                headers = list(mensagem.get("headers", []))
                presentes = {nome.lower() for nome, _ in headers}
                headers.extend(c for c in CABECALHOS if c[0] not in presentes)
                mensagem = {**mensagem, "headers": headers}
            await send(mensagem)

        await self.app(scope, receive, enviar)
