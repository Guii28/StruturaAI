# StruturaAI — Entrega da Fase 2 (Gerenciador de IA)

> Concluída em 07/12/2026

## O que está funcionando

| Área | Situação |
|---|---|
| Funções especializadas | Assistente principal, Organização, Memória, Documentos, Análise, Resumos, Escrita e Pesquisa. Cada uma tem modelo, reserva própria, temperatura, contexto máximo, instruções, status de disponibilidade e botão **Testar** (Configurações > Inteligência artificial). O mesmo modelo pode servir várias funções. |
| Modelo de reserva | Ordem: modelo escolhido na conversa → modelo da função (ou o padrão) → reserva da função → reserva geral. Se o modelo não está instalado, a reserva é usada e a interface avisa. Se o modelo falha ao carregar (ex.: falta de memória de vídeo) antes de responder, a resposta é refeita com a reserva e marcada como "Modelo de reserva". |
| Roteamento | Regras determinísticas primeiro (escolha manual, roteamento desligado, cumprimentos curtos), depois classificação pelo modelo da função Organização com saída estruturada (JSON Schema validado). Considera a última troca da conversa. Falha, demora ou confiança baixa → Assistente principal. O usuário pode escolher a função na conversa. |
| Ferramentas internas | Registro com schema Pydantic, categoria de permissão, efeito e desfazer. Ferramentas desta fase: buscar e listar conversas, renomear e excluir conversa, consultar modelos e funções. Usadas automaticamente por modelos com suporte a ferramentas. |
| Central de permissões | 20 categorias (internas e externas) com Permitido / Confirmar / Bloqueado. Padrões da especificação: consultar memória e criar tarefas permitidos, excluir exige confirmação, comandos do Windows bloqueados. A verificação acontece no Core, fora do modelo. Categoria desconhecida é sempre bloqueada. |
| Confirmação | Ação em "Confirmar" mostra um cartão no chat (Permitir / Recusar). Sem clique, nada acontece; interromper a resposta recusa a ação; confirmações pendentes expiram se o Core reiniciar. |
| Auditoria e desfazer | Toda ação (da IA ou do usuário) fica em Configurações > Histórico de ações, com quem pediu, decisão, resultado e erro. Renomear e excluir conversa podem ser desfeitos. |
| Tratamento de falhas | Ollama fora do ar, modelo ausente, modelo que falha ao carregar, roteador lento ou com resposta inválida, ferramenta inexistente ou com argumentos inválidos, ação bloqueada ou recusada: cada caso tem comportamento definido e testado. |

## Medições com o Ollama real (RTX 4050 6 GB)

Conjunto dourado de roteamento: 40 frases em português (`tests/golden/roteamento_ptbr.jsonl`), meta de 80%.

| Modelo do roteador | Acerto | Tempo mediano |
|---|---|---|
| qwen3.5:4b | 40/40 (100%) | 0,8 s |
| qwen2.5:7b | 40/40 (100%) | 1,4 s |
| lfm3-vl:2b | 35/40 (88%) | 0,4 s |

O qwen3.5:4b também chamou corretamente a ferramenta de renomear conversa em português (teste `live`).

## Decisões

- **Roteamento pelo modelo da Organização com saída estruturada**, não por palavras-chave, como pede a especificação. Cumprimentos curtos não passam pelo modelo, para não gastar tempo.
- **Ferramentas nativas do Ollama** (`tools`) para modelos com essa capacidade; modelos sem ela conversam normalmente, sem ferramentas.
- **Ações do usuário na interface também são auditadas**, pela mesma via das ferramentas, mas não passam pela central de permissões (o clique é a autorização).
- **Avisos honestos**: enquanto a pesquisa na internet, a leitura de arquivos e a memória de longo prazo não existem, as funções correspondentes avisam o modelo para não fingir esses recursos.

## Testes

- `uv run pytest`: 55 testes (17 novos de integração da Fase 2 e 3 novos de interface).
- `uv run pytest -m live`: conjunto dourado do roteador e ferramentas com o modelo real.
