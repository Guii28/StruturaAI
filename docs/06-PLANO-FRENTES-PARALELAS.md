# StruturaAI — Divisão das Fases 5 a 9 em frentes paralelas

> 07/12/2026 · base: `main` em 2bdc112 (Fases 0 a 3 concluídas)

Cada frente trabalha numa branch própria, numa pasta própria (git worktree dentro do projeto) e só toca nos arquivos listados para ela. O integrador (thread da Fase 4) faz os merges em `main`, roda a suíte completa e cuida da Fase 10.

## 1. Frentes

| Frente | Fase | Branch | Pode começar | Migração reservada |
|---|---|---|---|---|
| **A. Assistente desktop** | 8 | `frente/assistente-desktop` | Agora | `0009_assistente.sql` (só se precisar) |
| **B. Documentos e pesquisa** | 7 | `frente/documentos` | Agora | `0008_documentos.sql` |
| **C. Voz** | 9 (parte voz) | `frente/voz` | Agora | `0010_voz.sql` (só se precisar) |
| **D. Produtividade** | 5 | `frente/produtividade` | Depois do commit do esquema da Fase 4 | `0006_produtividade.sql` |
| **E. Conteúdo** | 6 | `frente/conteudo` | Depois do commit do esquema da Fase 4 | `0007_conteudo.sql` |
| Integrador | 4, 9 (Visão geral, busca global, ações no Windows), 10 | `main` | — | `0005_organizacao.sql`, `0011+` |

D e E dependem das tabelas `space`, `project`, `organization`, `workflow` e `workflow_stage` da Fase 4 (`0005_organizacao.sql`). O integrador avisa quando esse commit estiver em `main`.

### A. Assistente desktop (Fase 8, §11 da especificação)
- Janela flutuante (QML, segunda janela do mesmo processo da interface), sempre visível acima, arrastável, que lembra posição; atalho global configurável (padrão Ctrl+Alt+Espaço, `RegisterHotKey` via ctypes) com aviso se o atalho já estiver em uso; bandeja do Windows (`QSystemTrayIcon`) com estados do avatar (pronto, ouvindo, pensando, erro) usando somente os logos oficiais da pasta `capacete`; iniciar com o Windows (opcional, `HKCU\...\Run`); fechar a janela principal mantém a bandeja e o atalho.
- Conversa pela mesma API do chat (`chat.send`, eventos `chat.*`); nenhuma regra nova no Core.
- Arquivos: `src/struturaai/ui/floating/**` (novo), `ui/qml/StruturaAI/Floating*.qml` (novos), `ui/platform_win.py` (adições), `ui/app.py` (registrar controlador e bandeja), `SettingsAssistantPage.qml` (nova página), chaves `assistant.*` em `settings_schema.py`.
- Testes: `tests/ui/test_floating.py` (janela abre/fecha pelo controlador, envia mensagem com o Ollama simulado, estados da bandeja), `tests/unit/test_hotkey.py` (registro e conflito, com a API do Windows simulada).

### B. Documentos e pesquisa (Fase 7, §13 e §14)
- Pastas autorizadas (`authorized_root`), varredura incremental por hash/mtime em jobs, extração de PDF (pypdfium2), DOCX, XLSX/CSV, TXT/MD, imagens com OCR (motor a definir; sem download sem autorização), `doc_chunk` + `fts_chunk` + vetores pelo `EmbeddingService` existente, busca com citação (arquivo, página), comparação de documentos, ferramenta `buscar_documentos` (categoria `pesquisar_documentos`), remover a limitação de "documentos" em `core/ai/functions.py`.
- Pesquisa na internet: interface `SearchProvider` + leitura com trafilatura; ferramenta `pesquisar_internet` (categoria `pesquisar_internet`, padrão Confirmar); salvar resultado na memória. **O provedor depende da escolha do Gui** (ex.: Brave Search com chave dele no Cofre do Windows, ou SearXNG local); até lá, construir a interface e deixar a pesquisa desligada nas configurações.
- Arquivos: `src/struturaai/core/documents/**`, `src/struturaai/core/research/**`, `core/ai/tools/document_tools.py`, `core/ai/tools/research_tools.py`, `ui/documents_controller.py`, `DocumentsScreen.qml` e componentes `Doc*.qml`, `SettingsDocumentsPage.qml`, chaves `documents.*` e `research.*`.
- Fontes no chat: gravar em `message_source` com o `node_id` do documento; a coluna do trecho (`source_chunk_id`) entra em `0008`.

### C. Voz (Fase 9, §12)
- Gravação (`QAudioSource`/sounddevice), transcrição pt-BR com faster-whisper em processo/thread separado para não travar o Core, revisão do texto antes de enviar, botão de microfone no `Composer.qml` e componente reutilizável `VoiceButton.qml` (a Frente A usa na janela flutuante depois do merge).
- **Baixar o modelo do Whisper exige autorização do Gui** (tamanho e origem informados antes). Sem modelo, o botão mostra como instalar e o app segue funcionando.
- Arquivos: `src/struturaai/core/voice/**`, `ui/voice_controller.py`, `VoiceButton.qml`, `SettingsVoicePage.qml`, chaves `voice.*`, e no `Composer.qml` só a inclusão do botão.

### D. Produtividade (Fase 5, §9 e §10)
- Tarefas e subtarefas (prioridade, status, prazo com fuso local, datas relativas em português resolvidas por código e testadas), visões Hoje / Semana / Atrasadas / Por projeto, agenda local com repetições (RRULE), lembretes e notificações do Windows, ferramentas `criar_tarefa`, `alterar_tarefa`, `criar_compromisso`, `atualizar_calendario`.
- Google Agenda bidirecional via OAuth com o ID de cliente criado pelo Gui (guia passo a passo), token no Cofre do Windows (keyring), conflitos em `sync_conflict`. O app funciona sem ele.
- Arquivos: `src/struturaai/core/tasks/**`, `src/struturaai/core/calendar/**`, ferramentas em `core/ai/tools/task_tools.py` e `calendar_tools.py`, `ui/tasks_controller.py`, `ui/calendar_controller.py`, `TasksScreen.qml`, `CalendarScreen.qml`, componentes `Task*.qml`/`Cal*.qml`, `SettingsCalendarPage.qml`, chaves `tasks.*`, `calendar.*`.

### E. Conteúdo (Fase 6, §8)
- `content_item`, histórico de etapas, etapas configuráveis usando `workflow` (applies_to `content`) com as 10 etapas da especificação, calendário editorial, kanban de produção, roteiros, legendas, aprovações, anexos (anexos de arquivo só depois do merge de B; até lá, link para caminho), ferramenta de conteúdo (categoria `gerenciar_conteudos`), respostas às perguntas da §8.3 a partir dos dados.
- Arquivos: `src/struturaai/core/content/**`, `core/ai/tools/content_tools.py`, `ui/content_controller.py`, `ContentScreen.qml`, componentes `Content*.qml`, chaves `content.*`.

## 2. Regras comuns (contratos)

1. **Pasta e branch.** Trabalhar em `git worktree add .worktrees/<frente> -b frente/<frente> main` dentro da pasta do projeto, com `uv sync` próprio. Nunca trocar a branch da pasta principal nem fazer commit em `main`.
2. **Banco.** O Core é o único que escreve no SQLite. SQL novo só no arquivo de migração reservado da frente; nunca alterar migrações existentes (têm checksum).
3. **Nós e relações.** Todo objeto visível no grafo tem uma linha em `node` (criada com `MemoryStore.create_entity(tipo, ...)`, que aceita qualquer tipo) mais a tabela própria, na mesma `transaction()` (reentrante). Relações só por `MemoryStore.add_edge`; tipos de relação novos entram na migração da frente. Depois de mudar título/descrição, chamar `MemoryStore.reindex(node_id)`.
4. **Espaços.** Registros que pertencem a um espaço usam `node.space_id`. A Fase 4 entrega `OrgService.scope(space_id)`; até lá, gravar o `space_id` quando ele vier no pedido.
5. **IA.** Ferramentas registradas no `ToolRegistry` com categoria existente em `core/ai/permissions.py`, `describe` em português e `undo` sempre que possível. Toda escrita passa pelo `ToolExecutor` (auditoria em `operation`). Nada de ação autônoma fora das permissões.
6. **Trabalho em segundo plano.** `JobQueue.register(kind, handler)`; trabalho pesado nunca no laço do Core.
7. **RPC e eventos.** Métodos `<modulo>.<verbo>` registrados por uma função `register(server, ...)` no módulo da frente; eventos `<modulo>.changed`. Em `core/app.py` e `ui/app.py`, só as linhas de criação e registro.
8. **Interface.** Um controlador Python por módulo; a tela substitui a linha `PlaceholderScreen` correspondente em `Main.qml`; página nova de configurações acrescentada ao fim de `SettingsScreen.qml`. Cores e fontes só via `Theme.qml` (tema escuro #202734/#36415A, destaque laranja, Inter). Logos só os oficiais da pasta `capacete`, sem modificar. Ícones novos em `ui/assets/icons` no mesmo traço dos existentes.
9. **Privacidade e downloads.** Nada sai do computador sem autorização. Nenhum modelo (Ollama, Whisper, OCR) é baixado sem o Gui aprovar. Credenciais só no Cofre do Windows (keyring). Logs sem dados pessoais.
10. **Testes.** Testes da frente em `tests/unit`, `tests/integration` e `tests/ui`, usando `tests/fixtures/fake_ollama.py`. Antes de entregar: `uv run pytest` inteiro passando na branch. Testes `live` opcionais.
11. **Entrega.** Commit(s) na branch da frente, `docs/NN-<FRENTE>-ENTREGA.md` (número dado pelo integrador na hora do merge; usar `docs/frente-<nome>.md` na branch) e aviso ao integrador com o que mudou nos arquivos compartilhados.

## 3. Arquivos compartilhados (conflitos esperados e resolvidos pelo integrador)

`core/app.py`, `ui/app.py`, `Main.qml`, `SettingsScreen.qml`, `settings_schema.py`, `pyproject.toml`/`uv.lock`, `ui/qml/StruturaAI/qmldir` (se usado), `tests/ui/test_interface.py` (contagem de páginas de configurações), `README.md` e `docs/README.md`. Cada frente mexe nesses arquivos o mínimo possível e em blocos próprios.

## 4. Decisões que dependem do Gui

- Frente B: provedor de pesquisa na internet (Brave Search com chave própria ou SearXNG local) e motor de OCR.
- Frente C: autorização para baixar o modelo do Whisper (sugestão: `small`, cerca de 480 MB, bom para português numa RTX 4050).
- Frente D: criar o ID de cliente OAuth no Google Cloud quando quiser sincronizar o Google Agenda.
