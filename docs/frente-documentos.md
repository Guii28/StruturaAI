# Frente B — Documentos e pesquisa (Fase 7)

Branch `frente/documentos`, já sobre a `main` com Voz, Assistente desktop e Fase 4 (parte 2).

## O que foi entregue
- Pastas autorizadas só pelo usuário (disco inteiro, pasta do usuário, pastas do sistema e de dados são recusadas).
- Varredura incremental (tamanho, data e SHA-256) em segundo plano, com intervalo configurável e botão para atualizar.
  Arquivo renomeado ou movido mantém as associações. Pasta indisponível não apaga o índice.
- Extração de PDF, DOCX, XLSX/XLSM, CSV/TSV, TXT e MD. Os arquivos não são copiados nem alterados.
- Busca por texto, significado e nome, com citação de arquivo e página ou seção.
- Comparação de dois documentos.
- Chat: trechos citados como [D1], gravados em `message_source`. Conversa de um espaço não traz documentos de outro.
- Ferramentas `buscar_documentos`, `ler_documento`, `comparar_documentos`, `associar_documento`.
- Pesquisa na internet: interface `SearchProvider`, leitura com trafilatura, ferramentas `pesquisar_internet`
  (Confirmar) e `salvar_pesquisa`. Provedor DuckDuckGo: grátis, sem chave, sem conta, nada rodando no computador.
  A pesquisa vem desligada; o usuário liga em Configurações > Documentos.
- OCR nativo do Windows (local, sem download de modelo) para imagens e PDFs digitalizados.
- Tela Documentos e página de configurações "Documentos".

## Decisões do usuário (08/12/2026)
- Tudo grátis, sem API paga: pesquisa pelo DuckDuckGo. Um SearXNG local pode entrar depois pela mesma interface.
- OCR do Windows.

## Para o integrador: arquivos compartilhados alterados
- `core/app.py`, `ui/app.py`, `Main.qml` (índice 9), `SettingsScreen.qml` (página no índice 11), `settings_schema.py`.
- `pyproject.toml` e `uv.lock`: pypdfium2, python-docx, openpyxl, trafilatura, lxml, winrt-*.
- `core/services/chat_service.py` (fontes de documentos e web), `core/ai/functions.py` (limitações).
- `core/memory/search.py` e `service.py`: parâmetro `exclude_types`.
- `core/memory/store.py`: a visão geral do grafo esconde documentos sem ligação.
- `MessageDelegate.qml`: referências [D1]/[W1] e clique nas fontes.
- Migração `0008_documentos.sql` (inclui `message_source.source_chunk_id` e a relação `attached_to`).
- Para anexos da Frente E: `DocumentService.link(document_id, node_id)` ou RPC `documents.link`.

## Limitações conhecidas
- Sem observador de pastas em tempo real: as mudanças entram na próxima varredura.
- O DuckDuckGo é lido pela página HTML, que não é uma API oficial: pode mudar ou pedir verificação. Nesse
  caso a pesquisa avisa que falhou; o app não tenta contornar.
- O OCR usa os idiomas instalados no Windows (nesta máquina, pt-BR). Documentos já indexados como
  "Precisa de OCR" são lidos na próxima varredura.
- Anexos copiados para dentro do app (`managed_file`) não foram feitos.
- `message_source` guarda um trecho por documento em cada resposta (a lista completa fica em `meta.sources`).
- Seletor de pastas nativo e clique nas fontes do chat não foram testados com o mouse.
