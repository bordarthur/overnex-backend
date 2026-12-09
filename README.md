# Overnex

| Pasta | O que é |
|---|---|
| [api/](api/) | API em FastAPI: a única peça que fala com o banco para servir o front |
| [supabase/](supabase/) | banco: migrations, seed e testes pgTAP |
| [jobs/snapshot/](jobs/snapshot/) | snapshot diário Azure SQL → Parquet no Storage |
| [jobs/carga/](jobs/carga/) | carga diária Parquet do Storage → mart |
| [jobs/demo/](jobs/demo/) | dados fictícios da Distribuidora Overnex (empresa de demonstração) → Storage, todo dia |
| [.github/workflows/](.github/workflows/) | `ci.yml` (checagens das PRs), `diario.yml` (snapshot e demo às 9h de Fortaleza e, se o snapshot der certo, a carga), `convites.yml` (envio dos convites da Gestão), `deploy-api.yml` (publica a API no Azure a cada push na `main`) e `pr-automacao.yml` (merge automático depois da aprovação) |
| [docs/](docs/) | [documentação técnica](docs/DOCUMENTACAO.md), [registro de mudanças](docs/MUDANCAS.md) e estudos de opções |

Para subir local, veja [supabase/README.md](supabase/README.md) e depois [api/README.md](api/README.md).
