# StruturaAI — Manual de uso

O StruturaAI é o seu segundo cérebro no Windows 11. Ele conversa com modelos de IA que rodam no seu computador (Ollama), lembra do que você conta, organiza clientes, projetos, tarefas, agenda, conteúdos e documentos. Nada sai do seu computador sem a sua permissão.

## 1. Primeiros passos

1. Instale o **Ollama** (grátis, ollama.com) e um modelo de conversa, por exemplo `ollama pull qwen3.5:4b`. Para a busca por significado, instale também `nomic-embed-text`.
2. Instale o StruturaAI pelo `STRUTURAAI-Setup.exe`. Não precisa de administrador.
3. Abra o app. Se o Ollama estiver fechado, um aviso mostra como resolver.

Seus dados ficam em `%LOCALAPPDATA%\StruturaAI`. Reinstalar, atualizar ou desinstalar não apaga nada; a desinstalação pergunta antes.

## 2. As telas

| Tela | Para que serve |
|---|---|
| **Visão geral** | O seu dia: tarefas de hoje e atrasadas, compromissos da semana, prazos de projetos, conteúdos para aprovar e o que a IA aprendeu. |
| **Assistente** | Conversas com a IA. No topo, escolha o **espaço** da conversa: dentro do espaço de um cliente, a IA não mistura com outros clientes. |
| **Memória** | Tudo o que a IA sabe, em grafo e em lista. Você corrige, apaga ou junta duplicados; o que você corrige a IA não muda. |
| **Setores** | Organize a vida em setores (Clientes, Pessoal, Estudos…) e espaços. A IA sugere espaços para clientes e projetos novos. |
| **Pessoas** | Pessoas e empresas, com vários telefones e e-mails, campos personalizados, projetos, pendências e histórico. |
| **Projetos** | Lista, kanban (arraste para mudar o status) e calendário. Status, prioridade, prazos, cliente e responsáveis. |
| **Tarefas** | Hoje, amanhã, semana, atrasadas e sem data. Escreva "ligar para o Deivis amanhã às 10h" que a data é entendida. |
| **Conteúdo** | Calendário editorial e kanban de produção: roteiro, legenda, aprovação, anexos. |
| **Calendário** | Agenda própria com repetições e lembretes do Windows. O Google Agenda é opcional. |
| **Documentos** | Pastas que você autoriza. PDFs, Word, Excel, textos e imagens (com leitura de texto do Windows) são indexados; a IA cita de onde tirou cada resposta. |
| **Configurações** | Modelos, funções da IA, permissões, histórico de ações, backup, voz, assistente de desktop, calendário, documentos e atualizações. |

## 3. Atalhos

| Atalho | Ação |
|---|---|
| **Ctrl+K** | Buscar em tudo (pessoas, projetos, tarefas, agenda, conteúdos, documentos, conversas, memória) |
| **Ctrl+N** | Nova conversa |
| **Ctrl+,** | Configurações |
| Atalho global (padrão em Configurações > Assistente de desktop) | Abre a janela flutuante sobre qualquer programa, mesmo com a janela principal fechada |

## 4. Falando com a IA

- Conte coisas normalmente: "o Deivis é dono da Clínica Sorriso e prefere reuniões de manhã". A IA guarda em Memória e cadastra a pessoa e a empresa.
- Peça ações: "crie o projeto Site da Padaria para o cliente Padaria Trigo com prazo dia 20", "me lembre de mandar o orçamento sexta às 9h", "abra a pasta de contratos".
- Para buscar em todos os clientes ao mesmo tempo dentro de um espaço, diga "em todos os meus espaços".
- A **voz** fica no botão do microfone (a transcrição é local; o modelo de voz só é baixado com a sua autorização).

## 5. Permissões e desfazer

Em Configurações > Permissões você decide, por tipo de ação, se a IA pode fazer sozinha, precisa confirmar ou está bloqueada. Padrões: consultar memória e criar tarefas são livres; excluir, abrir programas e mexer em arquivos pedem confirmação; executar comandos do Windows está bloqueado. Toda ação fica em Configurações > Histórico de ações, e quase todas podem ser desfeitas por lá.

A IA só mexe em arquivos dentro das pastas que você autorizou em Documentos, nunca sobrescreve nada e nunca abre executáveis ou scripts.

## 6. Pesquisa na internet

Desligada por padrão. Ao ligar (Configurações > Documentos), usa o DuckDuckGo, gratuito e sem cadastro. A IA só pesquisa quando a pergunta pede, e a permissão é confirmada antes.

## 7. Backup e atualizações

- Backup automático diário (com rotação) e manual em Configurações > Backup. Antes de qualquer atualização o app faz um backup sozinho.
- Atualizações em Configurações > Sobre: o app confere a assinatura digital do pacote antes de instalar, instala em silêncio e reabre. Também dá para atualizar a partir de um arquivo baixado.

## 8. Problemas comuns

| Sintoma | O que fazer |
|---|---|
| "Ollama não está acessível" | Abra o Ollama (ícone na bandeja) ou ajuste o endereço em Configurações > Modelos Ollama. |
| "Nenhum modelo instalado" | No terminal: `ollama pull qwen3.5:4b`. O modelo aparece sozinho. |
| A busca por significado não funciona | Instale `ollama pull nomic-embed-text`; sem ele a busca é por palavras. |
| O atalho global não responde | Outro programa usa a mesma combinação; troque em Configurações > Assistente de desktop. |
| Algo deu errado depois de mudar dados | Configurações > Histórico de ações > Desfazer, ou restaure um backup. |
