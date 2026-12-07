# StruturaAI — Entrega da Fase 1

> Concluída em 07/12/2026 · versão 0.1.0

## O que está funcionando

| Área | Situação |
|---|---|
| Estrutura desktop | Processo de interface (PySide6 + QML) e processo Core separados, ligados por JSON-RPC em named pipe autenticado (HMAC). O Core reinicia sozinho se cair (até 5 vezes por minuto) e se encerra se a interface fechar (Job Object + vigia do processo pai). Só uma instância do app abre por vez. |
| Identidade visual | Paleta oficial, fonte Inter embutida, temas claro, escuro e do sistema, barra de título escura no Windows 11. Logotipos copiados da pasta `capacete` sem alteração. `.ico` do app e da bandeja gerados por conversão direta dos SVG (autorizado). |
| Navegação | Menu lateral com as 11 seções, recolhível. Seções das próximas fases mostram em qual fase chegam, sem telas falsas. Atalhos: Ctrl+N (nova conversa), Ctrl+, (configurações). |
| Configurações | Geral (nome, prompt do sistema, pasta de dados), Aparência, Modelos Ollama (URL com teste, modelos instalados com capacidades, modelo padrão, descarregar da memória, temperatura, top_p, contexto, keep_alive, tempo limite), Backup e Sobre. Validação no Core (Pydantic). |
| Banco de dados | SQLite em WAL, migrações numeradas com checksum e backup antes de migrar, busca FTS5 sem acentos, tabelas de grafo (`node`/`edge`) já prontas para a Fase 3, backup automático diário com rotação, backup manual e restauração. |
| Ollama | Detecção de versão, modelos instalados, modelos carregados (GPU/RAM) e capacidades (`/api/show`). Reconexão automática. Só modelos com capacidade de conversa aparecem no seletor (modelos de embedding ficam de fora). Nenhum modelo é baixado pelo app. |
| Conversas | Criação, histórico, renomear, excluir, busca. Respostas em streaming, botão parar, troca de modelo no meio da conversa mantendo o histórico, título automático, raciocínio dos modelos "thinking" em bloco recolhível, contagem de tokens. Respostas interrompidas por queda do Core ficam marcadas, nunca somem. |

## Decisões tomadas durante a fase

- **Python gerenciado pelo uv (3.12) em vez do Python da Microsoft Store.** O Python da Store não carregava os plugins QML do Qt. O projeto fixa `python-preference = "only-managed"` e `.python-version`.
- **Filtro por capacidades.** O seletor de modelos usa `capabilities` do Ollama; o `nomic-embed-text` fica reservado para a busca semântica da Fase 3.
- **Pasta de dados** em `%LOCALAPPDATA%\StruturaAI`, com `STRUTURAAI_DATA_DIR` para testes.
- **Logs sem conteúdo**: registram eventos e erros, nunca o texto das conversas.

## Testes

- `uv run pytest` — 35 testes: unidade (IDs, banco, migrações, backups, repositórios, contexto do chat, cliente Ollama), integração com o processo Core real e um Ollama falso (streaming, persistência, reinício, cancelamento, Ollama caindo e voltando, validação, processo órfão), e interface offscreen (navegação de todas as seções, tema, streaming, parar, troca de modelo, queda do Core). Os testes de interface falham em qualquer erro de QML.
- `uv run pytest -m live` — conversa completa com o menor modelo real instalado (validado com `qwen3.5:4b`).

## Limitações conhecidas

- A 16 px o rosto do ícone fica pequeno (conversão direta, sem redesenho). Se incomodar, uma versão simplificada só seria feita com aprovação.
- Instalador e atualização automática ficam para a fase de distribuição.
