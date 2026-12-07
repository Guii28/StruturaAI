# StruturaAI — Modelo de Dados (FASE 0)

> Status: **aprovado em 07/12/2026** · complementa [00-PLANO-TECNICO-FASE-0.md](00-PLANO-TECNICO-FASE-0.md)

## 1. Convenções

- **Identificadores estáveis:** ULID em texto (26 caracteres, ordenável por tempo). Nunca reutilizados, sobrevivem a backup, exportação e importação.
- **Datas:** instantes em UTC (ISO 8601) + nome do fuso IANA quando a intenção do usuário depende do fuso (ex.: tarefas "até sexta", eventos).
- **Exclusão:** lógica (`deleted_at`) para tudo que é exibido; limpeza definitiva só por ação explícita do usuário.
- **Autoria:** `created_by` / `updated_by` ∈ `user | ai | sync | import`. `locked_fields` (JSON) lista campos corrigidos manualmente que a IA não pode sobrescrever.
- **Histórico:** toda escrita gera uma linha em `change_log` (antes/depois em JSON) ligada a uma `operation`.
- **Integridade:** `PRAGMA foreign_keys=ON`, WAL, `busy_timeout`, todas as escritas em transação no Core.

## 2. Ideia central: registro de nós + tabelas tipadas

Todo objeto que pode aparecer no grafo (pessoa, empresa, espaço, projeto, tarefa, evento, conteúdo, documento, conversa, memória, ideia, decisão) tem **uma linha em `node`** com o mesmo ID usado na sua tabela específica (herança por tabela). Relações são linhas em **`edge`** entre IDs de `node`.

Resultado: uma pessoa existe uma única vez e se liga a quantos projetos, espaços e tarefas forem necessários, sem duplicação de cadastro; o grafo enxerga tudo; cada módulo mantém colunas próprias e índices eficientes.

```
                       ┌──────────── sector ─────────────┐
                       │                                  │ 1..n
user_profile           ▼                                  ▼
setting          ┌──────────┐   edge (src,dst,rel_type)  ┌──────────┐
                 │   node   │◄──────────────────────────►│   node   │
                 └────┬─────┘                            └──────────┘
   mesmo ID (1:1)     │
 ┌──────┬──────┬──────┼───────┬────────┬─────────┬──────────┬───────────┬──────────────┐
 space person organization project task  event  content_item document conversation memory_item
```

## 3. Tabelas

### 3.1 Identidade, preferências e configuração
| Tabela | Colunas principais |
|---|---|
| `user_profile` | id, display_name, timezone, locale, preferences (JSON) |
| `setting` | key (PK), value (JSON), updated_at — configurações por categoria (`ui.theme`, `ollama.base_url`, `hotkey.floating`…) |
| `schema_migration` | version (PK), name, applied_at, checksum |

### 3.2 Núcleo do grafo
| Tabela | Colunas principais |
|---|---|
| `node` | id (PK), type, title, summary, space_id (FK space, nulo = global), status, created_at, updated_at, deleted_at, created_by, updated_by, verified (bool), locked_fields (JSON) |
| `edge` | id, src_id (FK node), dst_id (FK node), rel_type (FK rel_type), props (JSON), weight, confidence, source_node_id (origem da informação), valid_from, valid_to, created_by, created_at, deleted_at · **UNIQUE**(src_id, dst_id, rel_type) entre arestas ativas |
| `rel_type` | code (PK), label_pt, inverse_code, allowed_src_types, allowed_dst_types — ex.: `works_at`/`employs`, `participates_in`, `client_of`, `assigned_to`, `related_to`, `mentions`, `about`, `attached_to`, `derived_from` |
| `alias` | node_id, alias_normalized, kind — apelidos e grafias ("Deivis", "Deivis CG") para resolução de entidades |

Índices: `edge(src_id, rel_type)`, `edge(dst_id, rel_type)`, `node(type, space_id)`, `alias(alias_normalized)`.

### 3.3 Organização
| Tabela | Colunas principais |
|---|---|
| `sector` | id, name, description, color, icon, sort_order, archived |
| `space` (node) | node_id (PK/FK), sector_id, kind (`client`, `company`, `project`, `personal`, `study`…), parent_space_id, description |
| `person` (node) | node_id, given_name, family_name, description, category, notes |
| `organization` (node) | node_id, legal_name, trade_name, description, category, is_client, notes |
| `contact_point` | id, owner_id (FK node: pessoa ou organização), kind (`phone`, `email`, `address`, `site`…), value, label, is_primary, created_by, locked |
| `custom_field_def` | id, applies_to_type, key, label, data_type, options (JSON), sort_order |
| `custom_field_value` | node_id, field_id, value (JSON) |

Vínculos pessoa↔empresa, pessoa↔espaço, cliente↔projeto são **arestas**, não colunas — permitem "N para N" sem duplicar.

### 3.4 Projetos, tarefas e fluxos configuráveis
| Tabela | Colunas principais |
|---|---|
| `workflow` | id, applies_to (`project`, `content`, `task`), name, is_default |
| `workflow_stage` | id, workflow_id, code, label, color, sort_order, is_terminal — status de projeto (Planejamento…Arquivado) e etapas de conteúdo (Ideia…Publicado) editáveis |
| `project` (node) | node_id, workflow_id, stage_id, priority, start_date, due_date, description, client_org_id (atalho indexado; a relação canônica também existe em `edge`) |
| `task` (node) | node_id, parent_task_id (subtarefas), project_id, priority (`low`,`normal`,`high`,`urgent`), status (`pending`,`in_progress`,`waiting`,`done`,`cancelled`), due_at, due_tz, due_is_date_only, completed_at, recurrence_rule, description |

### 3.5 Agenda
| Tabela | Colunas principais |
|---|---|
| `calendar` | id, name, color, source (`local`, `google`), account_id, sync_enabled |
| `event` (node) | node_id, calendar_id, starts_at, ends_at, all_day, tz, rrule, exdates (JSON), location, category, description |
| `reminder` | id, target_id (FK node: evento ou tarefa), fire_at, channel (`toast`), status, snoozed_until |
| `ext_account` | id, provider (`google`), label, credential_ref (nome no Gerenciador de Credenciais — **o token nunca fica no banco**), status, last_error |
| `ext_sync_state` | calendar_id, sync_token, last_full_sync_at, last_incremental_at, last_error |
| `ext_mapping` | local_id, provider, remote_id, remote_etag, remote_updated_at, local_version |
| `sync_conflict` | id, local_id, remote_snapshot (JSON), local_snapshot (JSON), detected_at, resolution |

### 3.6 Conteúdo
| Tabela | Colunas principais |
|---|---|
| `content_item` (node) | node_id, client_org_id, project_id, platform, format, content_type, description, script, caption, planned_at, publish_at, published_at, owner_person_id, workflow_id, stage_id, notes |
| `content_stage_history` | content_id, from_stage, to_stage, at, by |

### 3.7 Documentos e arquivos
| Tabela | Colunas principais |
|---|---|
| `authorized_root` | id, path, recursive, include_globs, exclude_globs, watch, added_at |
| `document` (node) | node_id, root_id (nulo = anexo gerenciado), path, file_hash (SHA-256), mime, size, mtime, page_count, index_status, index_error, indexed_at |
| `doc_chunk` | id, document_id, ord, text, page_from, page_to, char_start, char_end, token_count |
| `managed_file` | hash (PK), relative_path em `files\`, size, mime, ref_count — anexos sem duplicação |
| `attachment` | owner_id (FK node), document_id, label |

### 3.8 Conversas e memória
| Tabela | Colunas principais |
|---|---|
| `conversation` (node) | node_id, space_id, title, pinned, last_message_at |
| `message` | id, conversation_id, role (`user`, `assistant`, `tool`, `system`), content, function_used, model_used, routed_by (`auto`/`manual`), token_in, token_out, created_at, parent_message_id |
| `message_source` | message_id, source_node_id, source_chunk_id, score — de onde a resposta tirou cada informação |
| `memory_item` (node) | node_id, kind (`fact`, `preference`, `decision`, `idea`, `note`, `contact_info`), text, subject_id (FK node), predicate, object_value (JSON), confidence, status (`active`, `superseded`, `rejected`, `suggested`), supersedes_id, source_message_id, source_document_id, valid_from, valid_to |
| `merge_suggestion` | id, node_a, node_b, score, reason, status |

### 3.9 Índices de busca (derivados, reconstruíveis)
| Estrutura | Conteúdo |
|---|---|
| `fts_node` (FTS5, external content) | title, summary, aliases, campos textuais por tipo |
| `fts_chunk` (FTS5) | texto dos `doc_chunk` |
| `fts_message` (FTS5) | conteúdo das mensagens |
| `embedding` | id, owner_kind (`node`, `chunk`, `message`), owner_id, model, dim, content_hash, vector (BLOB float32) — **fonte canônica dos vetores** |
| `vec_<model>_<dim>` (sqlite-vec `vec0`) | rowid → embedding.id, vetor — um índice por modelo de embedding; descartável |

Triggers mantêm as tabelas FTS sincronizadas; embeddings são gerados por jobs.

### 3.10 IA, permissões, auditoria e jobs
| Tabela | Colunas principais |
|---|---|
| `ai_function_profile` | function (PK: `assistant`, `organization`, `memory`, `documents`, `analysis`, `summaries`, `writing`, `research`, `embeddings`), model, fallback_model, temperature, num_ctx, top_p, extra_params (JSON), system_prompt, last_test_at, last_test_result |
| `permission_policy` | action_category (PK), mode (`allow`, `confirm`, `block`), updated_at, updated_by |
| `operation` | id, tool, category, args (JSON), requested_by (`user`/`ai`), conversation_id, message_id, decision (`allowed`, `confirmed`, `denied`, `blocked`), status, result (JSON), undo_payload (JSON), undone_at, created_at — **auditoria + desfazer** |
| `change_log` | id, operation_id, table_name, row_id, op (`insert`/`update`/`delete`), before (JSON), after (JSON), actor, at |
| `job` | id, kind (`index_document`, `extract_memory`, `embed`, `gcal_sync`, `backup`…), payload (JSON), priority, status, attempts, run_after, last_error, created_at |
| `notification` | id, kind, title, body, target_id, created_at, read_at |
| `error_log` | id, component, code, message (sem dados pessoais), at |

## 4. Mapa da especificação (§16 "Estrutura lógica") → tabelas

| Item da especificação | Tabelas |
|---|---|
| 1. Identidade e preferências | `user_profile`, `setting` |
| 2. Setores | `sector` |
| 3. Espaços e projetos | `space`, `project`, `workflow*` |
| 4. Pessoas e empresas | `person`, `organization`, `contact_point`, `alias`, `custom_field_*` |
| 5. Conversas | `conversation`, `message`, `message_source` |
| 6. Memórias | `memory_item`, `merge_suggestion` |
| 7. Entidades | `node` |
| 8. Relações | `edge`, `rel_type` |
| 9. Tarefas | `task` |
| 10. Eventos | `calendar`, `event`, `reminder`, `ext_*`, `sync_conflict` |
| 11. Conteúdos | `content_item`, `content_stage_history` |
| 12. Documentos | `authorized_root`, `document`, `doc_chunk`, `managed_file`, `attachment` |
| 13. Permissões | `permission_policy` |
| 14. Histórico de operações | `operation`, `change_log`, `job`, `error_log` |

## 5. Consultas de exemplo que o modelo precisa suportar

- **"O que tenho para resolver com Deivis?"** → `alias` → `node(person)` → `edge` (1–2 níveis) → `task` abertas, `event` futuros, `project` ativos, `memory_item` recentes, ordenados por prazo e prioridade.
- **"Quais vídeos estão aguardando aprovação?"** → `content_item` × `workflow_stage.code = 'awaiting_approval'`, filtrado pelo espaço atual.
- **"Encontre aquele PDF que eu li semana passada"** → `document` por `mime` + `message_source`/`operation` dos últimos 7–14 dias + busca semântica.
