# StruturaAI — Frente do assistente de desktop (Fase 8)

> Branch `frente/assistente-desktop`. Em andamento, alterações ainda não commitadas.

## O que funciona

| Área | Situação |
|---|---|
| Janela flutuante | `FloatingWindow.qml`: janela sem borda, sempre acima, arrastável pelo cabeçalho, fecha com Esc. Usa uma conversa própria (`ChatController` separado), sem trocar a conversa aberta no painel. Mostra confirmações de ações pendentes e avisos. |
| Atalho global | Padrão Ctrl+Alt+Espaço (`DEFAULT_HOTKEY`), registrado com `RegisterHotKey` (`ui/floating/hotkey.py`). Alterável em Configurações > Assistente de desktop: clique no botão e aperte a combinação. Se outro programa já usa a combinação, aparece aviso e nada fica registrado. Pode ser desligado. |
| Posição | Abre no topo, centralizada no monitor do cursor. Lembra a última posição, se ela ainda cabe em um monitor. Botão "Voltar ao topo". |
| Menu da bandeja | `ui/floating/tray.py`: Abrir StruturaAI, Abrir assistente, Nova conversa, Configurações, Iniciar com o Windows, Encerrar. O ícone muda de estado (pronto, pensando, aguardando, resposta pronta, erro). Com a opção ligada, fechar o painel mantém o app na bandeja. |
| Iniciar com o Windows | Grava `HKCU\...\CurrentVersion\Run` com `--minimized`, sem administrador. Aberto assim, o painel começa oculto. |
| Comandos rápidos "/" | `ui/floating/commands.py`: /anotar, /ideia, /pendencias, /entrega, /buscar, /abrir, /nova, /config. Sugestões aparecem ao digitar "/", e Tab completa. Os comandos só abrem telas do painel ou enviam mensagens ao chat; texto sem "/" vai direto ao chat. |

## Mudanças em arquivos compartilhados (para o integrador)

| Arquivo | Mudança |
|---|---|
| `ui/app.py` | Cria `AssistantController`, `GlobalHotkey`, o `ChatController` próprio (`FloatingChat`) e carrega `FloatingWindow.qml` como segunda janela raiz. Usa `QApplication` no lugar de `QGuiApplication`, pois a bandeja precisa de QtWidgets. Com bandeja disponível, `setQuitOnLastWindowClosed(False)`. |
| `ui/qml/StruturaAI/Main.qml` | `visible: !StartHidden`: sem janela ao iniciar com o Windows (`--minimized`). |
| `ui/qml/StruturaAI/SettingsScreen.qml` | Nova página "Assistente de desktop" (seção 10), que usa o `SettingsAssistantPage.qml` (novo). |
| `core/settings_schema.py` | Campos `assistant_hotkey_enabled`, `assistant_hotkey` (validado por `parse_hotkey`), `assistant_close_to_tray`, `assistant_remember_position` e `assistant_window_position`. |
| `ui/platform_win.py` | `force_foreground`, `startup_command` e a entrada de inicialização (`RunRegistry`, `MemoryRegistry`). |
| `shared/hotkeys.py` (novo) | Lê e escreve atalhos sem Qt. Usado pela validação no Core e pela interface. |

Sem migração de banco. O app agora usa `QApplication`.

## Pendências

- **Botão de voz**: incluído na janela flutuante (`VoiceButton` com dono `floating`): transcreve no campo do assistente, respeita o envio direto, Esc cancela a gravação, esconder a janela também, e a bandeja mostra "ouvindo". Falta testar com microfone real.
- **Tarefas, calendário, projetos e documentos pelo chat**: só funcionam quando as outras frentes registrarem suas ferramentas. Os comandos /pendencias e /entrega dependem disso.
- **Conflito nesta máquina**: o Ctrl+Alt+Espaço já está ocupado por outro programa (erro 1409 do Windows, `ERROR_HOTKEY_ALREADY_REGISTERED`). O aviso de conflito aparece e a combinação deve ser trocada em Configurações > Assistente de desktop.
- **Atalho global e bandeja**: ainda não testados manualmente no Windows real. Os testes automatizados usam tela virtual, e nesse modo o atalho e a inicialização não são registrados no sistema.

## Testes

- `uv run pytest`: 101 passando, 4 testes live desmarcados.
