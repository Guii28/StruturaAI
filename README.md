# StruturaAI

Segundo cérebro local para Windows 11: conversas com modelos do Ollama, memória, setores, tarefas, calendário, conteúdo e documentos — tudo rodando no seu computador.

> **Projeto encerrado em dezembro de 2026.** O código fica aqui como está, completo e funcionando; o instalador da última versão está em [Releases](https://github.com/Guii28/StruturaAI/releases).

Status: **Fases 0 a 10 concluídas**: conversa com o Ollama, Gerenciador de IA, memória inteligente, setores e espaços com separação entre clientes, pessoas e projetos, tarefas e agenda, conteúdo, documentos com pesquisa grátis, assistente de desktop, voz, Visão geral, busca global, ações no Windows, empacotamento e atualizador assinado. Como usar: [docs/MANUAL-DE-USO.md](docs/MANUAL-DE-USO.md).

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

## Gerar a versão para instalar

```powershell
uv run python scripts/build_release.py
```

Gera `build\dist\StruturaAI` (PyInstaller), abre o pacote com uma pasta de dados vazia para conferir que tudo sobe sem erro e, se o Inno Setup 6 estiver instalado, cria `build\installer\STRUTURAAI-Setup-<versão>.exe`. Para publicar uma atualização: `uv run python scripts/sign_release.py sign <instalador> --version X --url <endereço>` (a chave fica no Gerenciador de Credenciais do Windows). Teste de desempenho: `uv run pytest -m perf`.

## Recursos de marca

Os logotipos vêm somente de `LOGOS STRUTURA AI\capacete`. Para regenerar as cópias e os ícones `.ico` usados pelo app:

```powershell
uv run python scripts/build_brand_assets.py
```
