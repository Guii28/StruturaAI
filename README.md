# StruturaAI

Segundo cérebro local para Windows 11: conversas com modelos do Ollama, memória, setores, tarefas, calendário, conteúdo e documentos — tudo rodando no seu computador.

Status: **Fase 4 concluída**: além da conversa com o Ollama, do Gerenciador de IA e da memória inteligente, há setores e espaços com separação de contexto entre clientes, cadastro de pessoas e empresas e projetos em lista, kanban e calendário. As próximas fases estão em [docs/00-PLANO-TECNICO-FASE-0.md](docs/00-PLANO-TECNICO-FASE-0.md).

## Abrir o app (desenvolvimento)

Requisitos: [uv](https://docs.astral.sh/uv/) e o [Ollama](https://ollama.com) instalado e aberto.

```powershell
uv sync
```

Depois, dê dois cliques em `StruturaAI.cmd` ou rode:

```powershell
uv run struturaai
```

O app usa somente os modelos que já estão instalados no Ollama; ele nunca baixa modelos sozinho. A busca por significado da memória usa um modelo de embeddings instalado (por exemplo, `nomic-embed-text`); sem ele, a busca funciona por palavras e nomes.

## Onde ficam os dados

`%LOCALAPPDATA%\StruturaAI` (banco `data\struturaai.db`, `backups\`, `logs\`). Para testar com uma pasta separada, defina a variável `STRUTURAAI_DATA_DIR`.

## Testes

```powershell
uv run pytest
```

Os testes usam um servidor Ollama falso e não precisam de rede. Para testar também com o Ollama real e o menor modelo de conversa instalado:

```powershell
uv run pytest -m live
```

## Recursos de marca

Os logotipos vêm somente de `LOGOS STRUTURA AI\capacete`. Para regenerar as cópias e os ícones `.ico` usados pelo app:

```powershell
uv run python scripts/build_brand_assets.py
```
