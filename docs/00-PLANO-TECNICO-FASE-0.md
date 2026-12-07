# StruturaAI — Plano Técnico (FASE 0)

> Status: **aguardando aprovação** · Versão 0.1 · 07/12/2026
> Documentos complementares: [01-MODELO-DE-DADOS.md](01-MODELO-DE-DADOS.md) · [02-IDENTIDADE-VISUAL-LOGOS.md](02-IDENTIDADE-VISUAL-LOGOS.md)

Este documento define a arquitetura, as tecnologias (com justificativa), a estrutura de diretórios, a comunicação entre serviços, a estratégia de testes e a estratégia de distribuição. Nenhum código de aplicação será escrito antes da aprovação deste plano.

---

## 1. Ambiente de referência verificado

Verificado nesta máquina em 07/12/2026:

| Item | Encontrado | Impacto no plano |
|---|---|---|
| Sistema | Windows 11 Home 64 bits | Alvo único da v1 |
| GPU | NVIDIA RTX 4050 Laptop, 6 GB VRAM | Um modelo LLM médio por vez; Whisper divide a VRAM com o Ollama |
| Python | 3.12.10 | Versão-base do projeto |
| Ollama | cliente 0.40.19 instalado, **servidor não estava rodando** | O app precisa detectar, orientar e reconectar |
| Pasta do projeto | Apenas os logotipos, sem repositório git | Proponho iniciar um repositório git privado (ver §13) |

---

## 2. Princípios de arquitetura

1. **Local primeiro.** Tudo funciona offline; Google Calendar e pesquisa web são opcionais e desligados por padrão.
2. **Uma fonte de verdade.** Um único banco SQLite contém dados estruturados, grafo, texto completo e vetores. Índices são derivados e podem ser reconstruídos.
3. **A memória não pertence a modelo nenhum.** O texto canônico fica no banco; embeddings guardam o nome do modelo que os gerou e podem ser regenerados quando o modelo mudar.
4. **A interface nunca espera.** Toda operação de IA, indexação, transcrição e sincronização ocorre fora da thread da interface, com streaming e cancelamento.
5. **Toda ação passa pela central de permissões** e gera registro de auditoria com dados para desfazer quando possível.
6. **Correção do usuário vence a IA.** Campos corrigidos manualmente ficam travados; a IA só pode propor alterações.
7. **Módulos independentes**, com contratos explícitos (schemas Pydantic), sem arquivo único gigante.

---

## 3. Visão geral da arquitetura

```
┌──────────────────────────── Processo 1: struturaai.exe (Interface) ────────────────────────────┐
│  Janela principal (Qt Quick/QML)   Assistente flutuante (pré-carregado, oculto)   Bandeja      │
│  Atalho global (RegisterHotKey)    Tela de Memória (QtWebEngine + Sigma.js, sob demanda)       │
│  CoreClient  ── JSON-RPC 2.0 sobre named pipe autenticado ──┐                                  │
│  Supervisor: inicia/reinicia o Core; Job Object do Windows  │                                  │
└─────────────────────────────────────────────────────────────┼──────────────────────────────────┘
                                                              │
┌──────────────────────────── Processo 2: Core (struturaai-core) ────────────────────────────────┐
│  Servidor RPC · Orquestrador de IA (roteador + agente) · Gerenciador de Inteligência           │
│  Memória (extração, resolução de entidades, recuperação híbrida, grafo)                        │
│  Domínio: setores, espaços, pessoas/empresas, projetos, tarefas, agenda, conteúdo, documentos  │
│  Permissões + auditoria + desfazer · Fila persistente de jobs · Lembretes · Backup             │
│  Integrações opcionais: Google Calendar, pesquisa web                                          │
│  Único processo que ESCREVE no SQLite (WAL)                                                    │
└───────────────┬─────────────────────────────┬──────────────────────────────┬───────────────────┘
                │ HTTP localhost              │ JSON-RPC (pipe)              │ JSON-RPC (pipe)
         ┌──────▼──────┐              ┌───────▼────────┐             ┌───────▼────────┐
         │   Ollama    │              │ Worker Indexador│             │  Worker Voz    │
         │ (externo)   │              │ extração de texto│            │ faster-whisper │
         └─────────────┘              │ OCR, observador │             │ sob demanda    │
                                      └────────────────┘             └────────────────┘
```

### Por que 2 processos fixos + 2 sob demanda (e não 6 processos)

A especificação pede para avaliar processos separados para interface, backend, memória, indexação, assistente flutuante e voz. A decisão:

| Componente | Processo | Justificativa |
|---|---|---|
| Interface + assistente flutuante + bandeja + atalho | **Interface** | Os três precisam do Qt. Manter o assistente no mesmo processo, já instanciado e oculto, é o que faz ele aparecer em menos de 100 ms. Um processo separado só para ele duplicaria o Qt na RAM (~80–120 MB). |
| Backend + memória | **Core** | Memória e domínio compartilham transações no mesmo banco (ex.: criar tarefa + relação + auditoria precisa ser atômico). Separá-los exigiria transações distribuídas sem ganho real. |
| Indexação | **Worker Indexador** | Usa bibliotecas nativas (PDF, OCR) que podem travar ou vazar memória em arquivos corrompidos. Se cair, o Core reinicia e retoma da fila. Roda em prioridade baixa. |
| Voz | **Worker Voz** | O faster-whisper ocupa VRAM. Encerrar o processo após inatividade é a única forma confiável de devolver a VRAM ao Ollama numa GPU de 6 GB. |

Recuperação automática: a Interface supervisiona o Core (reinício com backoff exponencial, máx. 5 tentativas/min, depois aviso ao usuário). O Core supervisiona os workers. Um **Job Object** do Windows garante que nenhum processo filho fique órfão se a interface for encerrada à força.

---

## 4. Tecnologias e justificativas

| Área | Escolha | Por que | Alternativas descartadas |
|---|---|---|---|
| Linguagem | **Python 3.12** | Já instalado; melhor ecossistema para IA local, documentos e voz; preferência da especificação | — |
| Interface | **PySide6 (Qt 6.12) com Qt Quick/QML** | QML permite a linguagem visual pedida (animações suaves, tema claro/escuro, aparência premium) com GPU; PySide6 é a binding oficial (LGPL) | Qt Widgets: visual datado e animações trabalhosas. Electron/Tauri: dois runtimes (JS + Python) e 200–400 MB a mais de RAM, ruim numa máquina de 16 GB que já roda LLM |
| Grafo visual | **QtWebEngine + Sigma.js + graphology** (empacotados localmente, sem CDN) | Sigma.js renderiza dezenas de milhares de nós via WebGL; graphology tem ForceAtlas2 em Web Worker (o layout não trava a tela) | QGraphicsView próprio: viável até ~2 mil nós, muito esforço para zoom/filtros/clusters. Custo aceito: +~150 MB no instalador; o WebEngine só é carregado quando a tela de Memória é aberta e é liberado depois |
| Banco estruturado | **SQLite (modo WAL)** via `sqlite3` + camada de repositórios própria | Arquivo único, transacional, offline, backup online nativo, zero administração | PostgreSQL: serviço extra para o usuário manter |
| Migrações | **Executor próprio** de migrações numeradas (SQL + passos Python) | FTS5, sqlite-vec e triggers exigem SQL bruto; o Alembic no SQLite usa "batch mode" com recriação de tabelas, frágil com tabelas virtuais | Alembic/SQLAlchemy ORM |
| Grafo de conhecimento | **Tabelas `node` e `edge` no SQLite** + consultas recursivas (CTE) por níveis; **NetworkX só sob demanda** em subgrafos (agrupamento/comunidades, centralidade) | NetworkX é só em memória: usá-lo como armazenamento exigiria carregar o grafo inteiro, o que a especificação proíbe. No SQLite, expandir 1–2 níveis a partir de um nó usa índices e carrega só o necessário | Neo4j/Kùzu: servidor ou motor extra; o volume pessoal (até centenas de milhares de nós) não justifica |
| Busca textual | **SQLite FTS5** com `unicode61 remove_diacritics 2` | Busca "Deivis", "proposta", "California" com e sem acento, ranking BM25, no mesmo arquivo e mesma transação | Whoosh/Tantivy: segundo índice para sincronizar |
| Busca vetorial | **sqlite-vec** (0.1.9, extensão do SQLite) atrás de uma interface `VectorIndex` | Vetores ficam no mesmo arquivo e na mesma transação dos dados: sem dessincronização, backup único. Busca exata com SIMD: ~dezenas de ms para 100 mil vetores | ChromaDB: muitas dependências (onnxruntime etc.), persistência própria com histórico de migrações quebradas, segundo banco para fazer backup. **Risco aceito:** sqlite-vec é pré-1.0. **Mitigação:** os vetores também ficam como BLOB em tabela canônica, então o índice pode ser reconstruído ou trocado (LanceDB, ou o `vec1` oficial do SQLite) sem perda |
| Embeddings | **Modelos de embedding via Ollama** (`/api/embed`), escolhidos pelo usuário no Gerenciador de Inteligência (sugestões multilíngues: `bge-m3`, `embeddinggemma`) | Um único runtime de IA; nada é baixado sem autorização | sentence-transformers: traria PyTorch (+2 GB) |
| Ollama | **httpx** assíncrono direto na API HTTP | Controle total de streaming, cancelamento, `keep_alive` (descarregar modelo), timeouts e reconexão | Biblioteca `ollama` oficial: possível, mas esconde detalhes de erro que precisamos tratar |
| Saída estruturada | `format` com JSON Schema do Ollama + validação Pydantic | Funciona com qualquer modelo, inclusive os sem suporte a tools; o roteador e a extração de memória dependem disso | Parsing de texto livre |
| PDF | **pypdfium2** (Apache/BSD) | Extração de texto e renderização de páginas, rápido | **PyMuPDF é AGPL**: distribuir o app junto obrigaria a abrir todo o código-fonte ou comprar licença comercial |
| DOCX / XLSX / CSV / TXT / MD | python-docx, openpyxl (somente leitura, modo streaming), `csv`, leitura direta | Maduros, licença MIT, sem dependências nativas pesadas | — |
| OCR de imagens | **OCR nativo do Windows** (`Windows.Media.Ocr` via pacotes `winrt`) | Já vem no Windows 11, suporta pt-BR, local, sem modelo extra. Descrição de imagem opcional por modelo de visão do Ollama | Tesseract: instalação nativa adicional |
| Observação de pastas | **watchdog** (ReadDirectoryChangesW) + varredura periódica de reconciliação (mtime/tamanho/hash) | Observadores perdem eventos (pendrive, rede, hibernação); a varredura garante consistência | Só observador ou só varredura |
| Voz | **faster-whisper** (CTranslate2) com VAD Silero embutido; captura com **sounddevice** | Mais rápido que o Whisper original; `int8_float16` na GPU, `int8` na CPU; modelo padrão sugerido `small` ou `large-v3-turbo` conforme a VRAM livre | Whisper.cpp: binding Python menos madura |
| Datas relativas | Extração pela IA (trecho de data) + resolução **determinística** com `dateparser` (pt) e fuso do Windows via `tzlocal` | O modelo não "calcula" datas; o código calcula. Ambiguidades ("sexta" numa sexta) viram pergunta | Deixar o LLM calcular a data |
| Credenciais | **keyring** (Gerenciador de Credenciais do Windows, protegido por DPAPI) | Mecanismo nativo de proteção do Windows, exigido pela especificação | Arquivo criptografado próprio |
| Google Calendar | `google-api-python-client` + `google-auth-oauthlib` (fluxo para app instalado com PKCE e redirecionamento loopback) | Integração oficial OAuth 2.0; sincronização incremental com `syncToken` e `etag` | — |
| Pesquisa web | Interface `SearchProvider` + extração de conteúdo com **trafilatura** | O provedor (ex.: API Brave Search ou SearXNG local) será escolhido na Fase 7; nenhuma integração será declarada antes de existir | Scraping não oficial de buscadores |
| Validação/contratos | **Pydantic v2** | Mesmos schemas para RPC, ferramentas da IA e saída estruturada | — |
| Logs | `logging` + `structlog`, arquivos rotativos, **redação de dados pessoais** (conteúdo de mensagens só em nível DEBUG explícito) | Exigência de não registrar dados pessoais desnecessariamente | — |
| Ferramentas de dev | **uv** (ambiente e lock), ruff, pyright, pytest, pre-commit | Builds reproduzíveis e rápidos | pip + requirements soltos |
| Empacotamento | **PyInstaller, modo onedir** (Nuitka avaliado na Fase 10) | Hooks maduros para PySide6 e QtWebEngine. O modo onefile foi descartado: extrai tudo para a pasta temporária a cada abertura (lento) e gera falsos positivos de antivírus | — |
| Instalador | **Inno Setup 6** → `STRUTURAAI-Setup.exe`, instalação por usuário (sem precisar de administrador) | Gratuito, maduro, suporta desinstalação, atalhos opcionais, inicialização com o Windows, atualização silenciosa | MSI/WiX: mais complexo sem ganho para uso pessoal |

---

## 5. Estrutura de diretórios

### 5.1 Código-fonte (pasta do projeto)

```
StruturaAI/
├─ LOGOS STRUTURA AI/              ← fonte oficial da marca (nunca editada pelo build)
├─ docs/
│  ├─ 00-PLANO-TECNICO-FASE-0.md
│  ├─ 01-MODELO-DE-DADOS.md
│  ├─ 02-IDENTIDADE-VISUAL-LOGOS.md
│  └─ adr/                         ← uma decisão técnica por arquivo (ADR-0001, ...)
├─ src/struturaai/
│  ├─ entrypoints/                 ← ui_main.py, core_main.py, worker_main.py
│  ├─ shared/                      ← contratos usados por todos os processos
│  │  ├─ ipc/                      ← protocolo JSON-RPC, framing, autenticação, cliente/servidor
│  │  ├─ schemas/                  ← modelos Pydantic (DTOs, eventos, ferramentas)
│  │  ├─ ids.py  timeutil.py  paths.py  config.py  logging.py
│  ├─ core/
│  │  ├─ server.py  supervisor.py  jobs/  scheduler/
│  │  ├─ db/                       ← conexão, executor de migrações, migrations/0001_*.sql, repositórios
│  │  ├─ ai/
│  │  │  ├─ ollama/                ← cliente HTTP, detecção de modelos, saúde, streaming
│  │  │  ├─ intelligence/          ← Gerenciador de Inteligência (perfis por função, reserva)
│  │  │  ├─ router/                ← classificação de intenção, regras, override manual
│  │  │  ├─ agent/                 ← laço de raciocínio + chamada de ferramentas
│  │  │  └─ prompts/               ← instruções por função (versionadas)
│  │  ├─ memory/                   ← extração, resolução de entidades, deduplicação,
│  │  │                               recuperação híbrida, consultas de grafo, versões
│  │  ├─ domain/                   ← sectors, spaces, people, projects, tasks, calendar,
│  │  │                               content, documents, conversations
│  │  ├─ tools/                    ← registro de ferramentas da IA (internas e do Windows)
│  │  ├─ permissions/              ← políticas, confirmações, auditoria, desfazer
│  │  ├─ integrations/             ← google_calendar/, websearch/
│  │  └─ backup/                   ← backup, restauração, exportação, importação
│  ├─ workers/
│  │  ├─ indexer/                  ← extratores por formato, chunking, OCR, observador
│  │  └─ voice/                    ← captura de áudio, VAD, transcrição
│  └─ ui/
│     ├─ app.py  core_client.py  supervisor.py
│     ├─ platform/                 ← atalho global, bandeja, inicialização com Windows, foco
│     ├─ models/                   ← QAbstractListModel expostos ao QML
│     ├─ qml/
│     │  ├─ theme/                 ← tokens de cor/tipografia/espaçamento (claro e escuro)
│     │  ├─ components/            ← botões, campos, listas, kanban, calendário...
│     │  ├─ screens/               ← Visão geral, Assistente, Memória, Setores, Pessoas,
│     │  │                            Projetos, Tarefas, Conteúdo, Calendário, Documentos, Configurações
│     │  └─ floating/              ← assistente flutuante
│     └─ web/graph/                ← graph.html + Sigma.js/graphology empacotados
├─ tests/  unit/ integration/ ui/ e2e/ eval/ perf/ fixtures/
├─ packaging/  pyinstaller/ (struturaai.spec)  inno/ (struturaai.iss)  update/
├─ scripts/                        ← build, release, copiar assets da marca
├─ pyproject.toml  uv.lock  README.md
```

### 5.2 Dados do usuário (separados do programa)

```
%LOCALAPPDATA%\Programs\StruturaAI\     ← programa (substituído a cada atualização)
%LOCALAPPDATA%\StruturaAI\              ← dados (NUNCA tocados pelo instalador/atualizador)
├─ data\struturaai.db (+ -wal, -shm)
├─ files\        ← anexos gerenciados, endereçados por hash (sem duplicar)
├─ models\whisper\
├─ backups\      ← automáticos (rotação) e pré-migração
├─ logs\
└─ cache\        ← miniaturas, texto extraído; pode ser apagado a qualquer momento
```

Documentos de pastas autorizadas **não são copiados**: o banco guarda o caminho, o hash e o texto extraído.

---

## 6. Comunicação entre serviços

**Protocolo:** JSON-RPC 2.0 sobre *named pipes* do Windows, usando `multiprocessing.connection` (biblioteca padrão, família `AF_PIPE`) com **autenticação HMAC por chave de sessão** gerada a cada inicialização. As mensagens são enviadas com `send_bytes`/`recv_bytes` em JSON (`orjson`), **nunca pickle**.

Por que não HTTP local: abriria uma porta TCP acessível a qualquer processo da máquina. O named pipe tem ACL do usuário atual e não aparece na rede.

**Tipos de mensagem:**

| Tipo | Uso | Exemplo |
|---|---|---|
| Requisição/resposta | Operações CRUD e consultas | `tasks.create`, `memory.search`, `models.list` |
| Stream | Respostas da IA token a token | `chat.send` → notificações `chat.delta` … `chat.done` |
| Cancelamento | Interromper geração ou job | `chat.cancel {stream_id}` |
| Evento | Core avisa a interface sobre mudanças | `entity.changed`, `ollama.status`, `job.progress`, `action.confirm_required`, `reminder.due` |

**Confiabilidade:** cada requisição tem `id` e timeout; reconexão automática com backoff; eventos têm número de sequência e, após reconectar, a interface pede `events.since(seq)` para não perder nada. Operações de escrita aceitam chave de idempotência (repetir após queda não duplica).

**Ollama:** HTTP em `http://127.0.0.1:11434` (configurável). Verificação de saúde a cada 10 s quando desconectado; `/api/tags` para listar modelos, `/api/ps` para modelos carregados, `/api/show` para capacidades e contexto máximo, `/api/chat` com streaming, `/api/embed`. Uso de `keep_alive` para descarregar modelos ociosos e de "um modelo grande por vez" na GPU de 6 GB.

---

## 7. Fluxo central de comandos

```
Mensagem (texto ou voz transcrita) + contexto (espaço atual, tela, anexos)
  1. Roteador
     a. Regras rápidas determinísticas: anexo → Documentos; espaço atual; seleção manual do usuário
     b. Classificação de intenção pelo modelo de "Organização" com saída JSON validada:
        {intenção, função, entidades citadas, escopo: espaço|global, confiança}
     c. Confiança baixa → Assistente principal; ambiguidade → pergunta ao usuário
  2. Recuperação de contexto (sempre antes de responder sobre pessoas/clientes/projetos)
     resolução de entidades → FTS5 + vetores + expansão no grafo (1–2 níveis)
     + consultas estruturadas (tarefas/eventos por data) → fusão RRF com bônus de
     espaço atual, recência e "verificado pelo usuário" → corte pelo contexto do modelo
  3. Agente: o modelo da função escolhida responde ou propõe chamadas de ferramenta
  4. Central de permissões: permitido | pedir confirmação (cartão na interface) | bloqueado
  5. Execução em transação: alteração + relações + change_log + operation (auditoria e desfazer)
  6. Resposta em streaming, citando as fontes (documento, memória, registro)
  7. Em segundo plano: extração de memória da conversa (job na fila)
```

**Exemplo "Preciso entregar o vídeo do Deivis sexta-feira":** intenção `criar_tarefa` → entidade "Deivis" resolvida para `person:01H…` → projeto ligado a Deivis no espaço "California Garden" → busca de tarefa semelhante aberta (texto + vetor + mesmo projeto) → "sexta-feira" resolvida pelo código no fuso local → `tasks.create` (permitido sem confirmação por padrão) → arestas `task→person`, `task→project` → registro em `operation` → confirmação ao usuário com botão **Desfazer**.

**Reserva (fallback):** se o modelo de uma função estiver indisponível, usa o modelo de reserva configurado e informa na interface qual modelo respondeu.

---

## 8. Memória inteligente — pipeline

1. **Extração** (modelo de Memória, saída JSON): fatos candidatos `{sujeito, predicado, objeto/valor, tipo (preferência, fato, decisão, tarefa, evento, contato), trecho de origem, confiança, validade temporal}`.
2. **Filtro de relevância:** pontuação mínima + regras configuráveis (ex.: ignorar conversa casual, sempre guardar contatos e decisões). Frases casuais não viram memória.
3. **Resolução de entidades:** apelido/nome exato → FTS aproximado → similaridade vetorial → contexto do espaço. Empate → criar "sugestão de mesclagem", nunca mesclar sozinho.
4. **Deduplicação e atualização:** fato equivalente reforça o existente; fato conflitante cria nova versão e marca a anterior como substituída. **Campo travado pelo usuário → a IA só cria sugestão.**
5. **Proveniência:** todo fato aponta para mensagem, documento ou ação de origem, com data de criação e atualização.
6. **Indexação:** FTS5 e embeddings gerados em job assíncrono; troca de modelo de embedding dispara reindexação em segundo plano sem perder nada (o texto é a fonte).

**Isolamento por espaço:** todo registro tem `space_id` (ou é global, como pessoas e empresas, ligadas aos espaços por arestas). A busca padrão filtra pelo espaço atual mais entidades globais diretamente ligadas a ele. A busca transversal só acontece quando o roteador detecta pedido explícito ("em todos os meus espaços").

**Grafo visual:** a tela carrega primeiro um nó e seus vizinhos (ou o espaço atual), expande por clique, filtra por tipo/setor, agrupa por comunidade (NetworkX no subgrafo carregado) e pagina acima de ~2 mil nós visíveis.

---

## 9. Agente e permissões

- Cada ferramenta da IA declara: nome, schema de argumentos (Pydantic), **categoria de permissão**, efeito (leitura/escrita/externo) e, quando possível, uma função de **desfazer**.
- Padrões iniciais: consultar memória **permitido**; criar tarefa/evento/anotação **permitido**; excluir memória **confirmar**; mover/renomear arquivos **confirmar**; abrir programas **confirmar**; executar comandos do Windows **bloqueado**.
- A verificação de permissão acontece no Core, fora do modelo: a IA não tem como contorná-la. Pedido ambíguo nunca conta como autorização.
- Ações de arquivo só valem dentro das pastas autorizadas (caminhos normalizados e verificados contra *path traversal* e links simbólicos).
- Não haverá ferramentas de programação autônoma ou execução de código arbitrário.

---

## 10. Desempenho (RTX 4050 6 GB / 16 GB RAM)

- Coordenação de VRAM: Whisper só carrega quando o microfone é usado e é descarregado após 2 min sem uso; antes de transcrever, o Core pode pedir ao Ollama para descarregar modelos ociosos (`keep_alive: 0`).
- Funciona sem GPU: Ollama e Whisper em CPU (Whisper `int8`).
- Indexação incremental em prioridade baixa, com pausa automática enquanto o usuário conversa com a IA.
- Interface: listas virtualizadas no QML; grafo sob demanda; nenhuma chamada bloqueante na thread da interface.
- Metas mensuráveis (testes de desempenho na §11): abrir assistente flutuante < 150 ms; busca global < 200 ms com 100 mil registros; primeiro token da IA limitado apenas pelo Ollama; uso de RAM do app sem a tela de grafo < 350 MB.

---

## 11. Estratégia de testes

| Camada | Ferramentas | O que cobre |
|---|---|---|
| Unitários | pytest, hypothesis | Repositórios, migrações, resolução de datas (propriedades: "sexta" sempre no futuro, fusos, horário de verão), deduplicação, permissões, roteamento por regras |
| Integração | pytest-asyncio, **servidor Ollama simulado** (respostas gravadas, streaming, quedas, timeouts) | RPC entre processos, reinício do Core, troca de modelo sem perda de dados, memória persistindo após reiniciar, isolamento de espaços, indexação de cada formato com arquivos reais de exemplo |
| Testes com Ollama real | marcador `live` (rodam na máquina com modelos instalados) | Saída estruturada, streaming, cancelamento, embeddings |
| Avaliação de IA | conjuntos "dourados" em pt-BR (frases → intenção/entidades/datas esperadas) | Precisão do roteador e da extração **por modelo**, para orientar a escolha no Gerenciador de Inteligência |
| Interface | pytest-qt | Navegação, formulários, cartões de confirmação, tema claro/escuro |
| Ponta a ponta | pywinauto contra o app empacotado | Atalho global, bandeja, segundo plano, inicialização com Windows, instalador e atualização **sem perda de dados** |
| Migrações | banco de cada versão anterior em `fixtures/` | Atualizar de qualquer versão para a atual mantendo os dados |
| Desempenho | pytest-benchmark | Metas da §10, grafo com 50 mil nós, busca com 100 mil registros |

Regra de fase: uma fase só termina com os testes dela passando e os das fases anteriores sem regressão. Nenhuma funcionalidade usa dados fictícios para parecer pronta.

---

## 12. Distribuição e atualização

- **Build:** PyInstaller onedir → `dist/StruturaAI/` (struturaai.exe, struturaai-core.exe, worker.exe).
- **Instalador:** Inno Setup → `STRUTURAAI-Setup.exe`, por usuário em `%LOCALAPPDATA%\Programs\StruturaAI`, atalho na área de trabalho opcional, inicialização com Windows opcional (chave `HKCU\…\Run`), verificação do Ollama ao final com link para instalação caso ausente, assistente de configuração inicial no primeiro uso.
- **Pacote de voz separado:** as bibliotecas CUDA do CTranslate2 (~1 GB) e o modelo Whisper são baixados apenas quando o usuário ativa a voz e confirma.
- **Atualizações:** manifesto JSON (versão, SHA-256, **assinatura Ed25519** com chave pública embutida no app) → download → verificação → **backup do banco** → instalação silenciosa → migrações → reinício. Se a migração falhar, restaura o backup automaticamente. Assinatura Authenticode do executável é opcional (requer certificado pago) e fica para a Fase 10.
- **Dados preservados:** o instalador e o desinstalador nunca tocam em `%LOCALAPPDATA%\StruturaAI`. A desinstalação pergunta se o usuário quer manter os dados (padrão: manter).
- **Backup:** API de backup online do SQLite + anexos → arquivo `.zip` com manifesto; automático diário com rotação; manual; exportação/importação em JSON + arquivos; restauração verificada.

---

## 13. Plano de execução por fases

| Fase | Entregas reais | Critério de saída (testado) |
|---|---|---|
| **1. Fundação** | Estrutura de processos e RPC; supervisor; banco + migrações + backup básico; tema claro/escuro com a marca; navegação das 11 seções; Configurações (Geral, Aparência, Ollama); detecção e seleção de modelos; conversa com streaming e interromper; conversas persistidas | Reiniciar o app mantém conversas; Ollama desligado/ligado é detectado; nova instalação de modelo aparece na lista |
| **2. Gerenciador de IA** | Perfis por função (modelo, temperatura, contexto, instruções, teste, status), modelo de reserva, roteador, registro de ferramentas, tratamento de falhas | Conjunto dourado de roteamento acima da meta; troca de modelo sem perda de contexto |
| **3. Memória** | Entidades, relações, extração automática, deduplicação, versões, proveniência, busca híbrida, tela de grafo, edição | Memória recuperada após reiniciar; correção manual nunca sobrescrita; duplicatas detectadas |
| **4. Organização** | Setores, espaços, pessoas, empresas, clientes, campos personalizados, isolamento e busca transversal, criação assistida de espaços | Testes de separação de contexto entre clientes |
| **5. Produtividade** | Tarefas e subtarefas, agenda local com repetições, lembretes, notificações do Windows, Google Calendar bidirecional, Visão geral | Datas relativas corretas no fuso local; sincronização com resolução de conflitos |
| **6. Conteúdo** | Calendário editorial, kanban de produção com etapas configuráveis, roteiros, aprovações, anexos | Perguntas da §8.3 da especificação respondidas a partir dos dados reais |
| **7. Documentos e pesquisa** | Pastas autorizadas, indexação incremental, OCR, busca semântica com citação de origem, comparação, pesquisa web opcional | Cada formato indexado e citado; nenhuma pesquisa externa sem necessidade |
| **8. Assistente desktop** | Janela flutuante, atalho global configurável, bandeja com estados do avatar, inicialização opcional | Atalho funciona sobre outros programas e com a janela principal fechada |
| **9. Voz e autonomia** | Gravação, transcrição pt-BR, revisão antes de enviar, ações no Windows com permissões, confirmações, auditoria, desfazer | Ação bloqueada nunca executa; desfazer funciona onde declarado |
| **10. Finalização** | Testes completos, otimização, revisão de segurança, empacotamento, instalador, atualizador, documentação de uso | Instalar → usar → atualizar → nenhum dado perdido |

---

## 14. Riscos principais

| Risco | Mitigação |
|---|---|
| Modelos pequenos (que cabem em 6 GB) erram na extração e no roteamento | Saída estruturada com schema, validação, regras determinísticas antes do LLM, conjunto de avaliação por modelo, confirmação em baixa confiança |
| sqlite-vec ainda pré-1.0 | Interface `VectorIndex` + vetores canônicos em BLOB, índice reconstruível |
| Disputa de VRAM entre Ollama e Whisper | Carregamento sob demanda e descarregamento explícito; fallback para CPU |
| Tamanho do instalador (Qt + WebEngine) | onedir comprimido pelo Inno; pacote de voz separado |
| Atalho Ctrl+Alt+Espaço já usado por outro programa | Detecção de falha no registro e aviso para escolher outro |
| Google Calendar exige um projeto no Google Cloud (ID de cliente OAuth) criado pelo usuário | Guia passo a passo na Fase 5; o app funciona normalmente sem ele |

---

## 15. Decisões que dependem do Gui

1. **Aprovação deste plano** para iniciar a Fase 1.
2. **Logotipos:** autorizar as conversões e composições listadas em [02-IDENTIDADE-VISUAL-LOGOS.md](02-IDENTIDADE-VISUAL-LOGOS.md) §4 (ícone `.ico`, imagens do instalador, tela inicial).
3. **Tipografia da interface:** o guia de cores não define fonte. Proposta: **Segoe UI Variable** (nativa do Windows 11, sem arquivo extra). Alternativa: **Inter** (licença livre, empacotada).
4. **Controle de versão:** iniciar repositório git nesta pasta (e, se quiser, um repositório privado no GitHub para histórico e backup do código).

---

*Fontes consultadas para versões: [PySide6 6.12 (Qt blog)](https://www.qt.io/blog/qt-for-python-release-6.12-is-here?hsLang=en), [sqlite-vec no piwheels](https://www.piwheels.org/project/sqlite-vec/), [vec1 no fórum do SQLite](https://sqlite.org/forum/forumpost/9fea7e0fbb6ddd2f), [faster-whisper no PyPI](https://pypi.org/project/faster-whisper), [saída estruturada do Ollama](https://docs.ollama.com/capabilities/structured-outputs).*
