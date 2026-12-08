# Fase 9 — Visão geral, busca global e ações no Windows

A voz (gravação, transcrição em pt-BR e revisão antes de enviar) está em [12-VOZ-ENTREGA.md](12-VOZ-ENTREGA.md).

## Visão geral

A tela inicial mostra o dia: tarefas de hoje e atrasadas, compromissos dos próximos 7 dias, projetos com prazo nas próximas duas semanas, conteúdos aguardando aprovação e os da semana, o que a memória aprendeu por último e avisos de cadastros duplicados ou espaços sugeridos. Cada linha abre o item na tela dele. Os dados vêm de uma só chamada ao Core (`overview.get`), que reaproveita tarefas, agenda (com repetições), projetos e conteúdos, e se atualizam sozinhos quando algo muda.

## Busca global (Ctrl+K)

Uma caixa só procura em pessoas, empresas, espaços, projetos, tarefas, compromissos, conteúdos, documentos (inclusive o texto dos arquivos), conversas (inclusive as mensagens) e fatos da memória. Usa apenas os índices textuais locais (FTS5, sem acento, com plural), então responde a cada letra digitada; o teste mede menos de 200 ms por consulta. ↑ ↓ e Enter abrem o resultado; um fato da memória leva ao cadastro de quem ele fala. RPC: `search.global {query, types?, limit?}`.

## Ações no Windows

Ferramentas da IA, todas passando pela central de permissões, com auditoria e confirmação:

| Ferramenta | Permissão (padrão) | Desfazer |
|---|---|---|
| `abrir_arquivo` | Abrir arquivos (confirmar) | não se aplica |
| `abrir_site` | Abrir programas (confirmar) | não se aplica |
| `abrir_programa` | Abrir programas (confirmar) | não se aplica |
| `criar_pasta` | Criar documentos (confirmar) | sim, se a pasta continuar vazia |
| `mover_arquivo`, `renomear_arquivo` | Mover e renomear (confirmar) | sim, se nada ocupou o lugar |

Regras: arquivos só dentro das pastas autorizadas na tela Documentos (caminho real resolvido, links e junções que saem da pasta são recusados); nunca sobrescreve; executáveis, scripts e atalhos não são abertos nem criados; programas só pelos atalhos do Menu Iniciar ou uma lista curta do Windows (Bloco de Notas, Calculadora, Explorador, Paint), sem caminho nem argumentos; nome ambíguo vira pergunta. Não existe ferramenta que execute comandos: "Executar comandos no Windows" continua bloqueado, e o teste garante que uma ação bloqueada nunca executa.

## Testes

- `tests/integration/test_overview_core.py`: Visão geral com dados de várias fases, busca global em tudo, filtro por tipo e tempo de resposta.
- `tests/unit/test_windows_tools.py`, `tests/integration/test_windows_actions.py`: validação de caminhos, programas, mover/renomear/desfazer, confirmação, auditoria, bloqueio.
- `tests/ui/test_interface.py::test_visao_geral_e_busca_global`: tela inicial e Ctrl+K abrindo o cadastro.
