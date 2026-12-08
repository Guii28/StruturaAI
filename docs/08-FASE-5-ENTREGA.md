# Frente D: Produtividade (Fase 5)

Branch `frente/produtividade`. Tarefas, calendário local, lembretes, datas em português e sincronização
opcional com o Google Agenda.

## O que entrou

- **Tarefas:** subtarefas, prioridade, status, repetição, lembrete, projeto, pessoas e empresas, espaço.
  Visões Hoje, Amanhã, Semana, Atrasadas, Sem prazo, Todas e Concluídas; agrupamento por data, projeto,
  cliente ou prioridade. Criação rápida em linguagem natural ("ligar para o João amanhã às 14h").
- **Calendário:** Dia, Semana, Mês e Agenda; repetição (inclusive alterar ou excluir uma única data);
  dia inteiro; vínculos com pessoas, projetos e tarefas.
- **Lembretes:** laço no Core; a interface mostra um aviso no aplicativo e a notificação do Windows pela
  bandeja. Só disparam com o StruturaAI aberto; atrasos de mais de 24 h são descartados.
- **IA:** `criar_tarefa`, `listar_tarefas`, `alterar_tarefa`, `excluir_tarefa`, `criar_compromisso`,
  `ver_agenda`, `atualizar_compromisso`, `excluir_compromisso`. Permissões, auditoria e desfazer.
  Datas são resolvidas por código no fuso do Windows, não pelo modelo.
- **Google Agenda (opcional):** OAuth 2.0 com PKCE e retorno em `127.0.0.1`, sincronização nos dois
  sentidos por calendário, conflitos guardados para o usuário escolher. Chave secreta e token no
  Gerenciador de Credenciais do Windows. Compromissos do calendário local nunca são enviados.

## Para o integrador

- Migração `0006_produtividade.sql` (tabelas `task`, `calendar`, `event`, `reminder`, `ext_sync_state`,
  `sync_conflict`; relações `involves`/`involved_in`).
- Arquivos compartilhados alterados: `core/app.py`, `core/settings_schema.py`, `ui/app.py`, `Main.qml`
  (seções 6 e 8, `CalReminders`), `SettingsScreen.qml` (página no índice **11**),
  `tests/ui/test_interface.py` (`range(12)`), `pyproject.toml`, `uv.lock`.
- Dependências novas: `python-dateutil`, `keyring`. O Google é acessado por REST com `httpx`, sem
  `google-api-python-client`.
- RPC: `tasks.*` e `calendar.*` (`core/tasks/rpc.py`). Eventos: `tasks.changed`, `calendar.changed`,
  `calendar.reminder`.
- Para a Visão geral: `tasks.list {"view": "today"|"overdue"}` (devolve `counts`) e
  `calendar.agenda {"first", "last"}`.

## Como o Gui conecta o Google Agenda

1. Em <https://console.cloud.google.com>, crie um projeto.
2. Em "APIs e serviços", ative a **Google Calendar API**.
3. Configure a tela de consentimento (público "Externo") e adicione o seu e-mail como usuário de teste.
4. Crie uma credencial "ID do cliente OAuth", tipo **App para computador**.
5. No StruturaAI, em Configurações > Calendário e tarefas, cole o ID, guarde a chave secreta e clique em
   Conectar.

Com a tela de consentimento em "Teste", o Google encerra a autorização depois de 7 dias e é preciso
conectar de novo. Publicar o app ("Em produção") evita isso.

## Custo

Nada nesta frente usa API paga. Tarefas, calendário, lembretes e datas rodam no computador. O Google Agenda é
opcional e hoje é gratuito; o Google anunciou cobrança, a partir de abril de 2027, apenas para o que passar de
1 milhão de requisições por dia
(<https://developers.google.com/workspace/calendar/api/guides/quotas>). Não é preciso ativar faturamento nem
cadastrar cartão para conectar.

## Limitações

- A sincronização foi testada apenas contra um servidor simulado; falta testar com uma conta real.
- Convidados e lembretes do Google não são sincronizados.
- Um compromisso já sincronizado não muda de calendário.
- Mesclar dois projetos na Memória não atualiza o projeto de tarefas e compromissos.
