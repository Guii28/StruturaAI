# StruturaAI — Entrega da Fase 3 (Memória inteligente)

> Concluída em 07/12/2026

## O que está funcionando

| Área | Situação |
|---|---|
| Grafo de conhecimento | Pessoas, empresas, projetos, locais e assuntos como nós; relações tipadas com rótulo nos dois sentidos ("trabalha em" / "emprega", "é dono de" / "pertence a"…). Informações (fatos, preferências, decisões, ideias, contatos, pendências, compromissos) são nós ligados ao assunto. Tudo no SQLite, sem serviço externo. |
| Aprendizado automático | Depois de cada resposta, a mensagem do usuário entra numa fila em segundo plano. O modelo da função Memória extrai entidades, fatos e relações com saída estruturada (JSON Schema). A fila espera o chat terminar (a GPU fica com a resposta), sobrevive a reinícios e tenta de novo se o Ollama cair. |
| Sem duplicatas | Nomes comparados sem acento e sem caixa, por apelidos e por semelhança (inclusive erros de digitação). "Deivis" vira apelido de "Deivis Souza". Nomes só parecidos geram uma **sugestão de mesclagem** para o usuário decidir; nada é mesclado sozinho. Fatos repetidos reforçam o existente; uma versão mais completa substitui a mais curta. Em segundo plano, cadastros com significado quase idêntico também viram sugestão. |
| Versões e prioridade do usuário | Um atributo que muda (telefone, cargo, prazo…) gera nova versão e a anterior fica como "versão antiga". O que o usuário corrigiu fica travado: a IA não altera mais; se ela encontrar um valor diferente, ele vira sugestão para revisar. |
| Origem | Cada informação guarda a mensagem de onde veio; a tela mostra o trecho e abre a conversa. |
| Busca híbrida | Texto (FTS5, sem acento) + significado (vetores do `nomic-embed-text`, com os prefixos de consulta/documento) + nomes citados + vizinhança no grafo, combinados por Reciprocal Rank Fusion. Sem modelo de embeddings, a busca continua por texto e nomes. |
| Memória nas respostas | Antes de responder, o assistente consulta a memória; os itens usados entram no contexto numerados e aparecem abaixo da resposta em "Memória consultada" (clique abre o item). O modelo é instruído a citar [n] e a dizer quando não sabe. |
| Ferramentas da IA | `buscar_memoria`, `obter_cadastro`, `salvar_memoria`, `relacionar`, `corrigir_memoria`, `excluir_memoria` (exige confirmação), todas na central de permissões, auditadas e desfazíveis. |
| Permissões | "Salvar memórias" Permitido grava; Confirmar grava como sugestão para revisar; Bloqueado não grava nada. |
| Tela Memória | Grafo interativo (arrastar, aproximar, clique seleciona, clique duplo mostra a vizinhança de 1 ou 2 níveis), filtros por tipo, lista, busca, aba Revisar (mesclagens e sugestões da IA) e painel de detalhes com edição de nome, descrição, apelidos, informações, relações, origem e histórico. O grafo carrega só o subgrafo pedido (até 250 itens), nunca tudo. |
| Auditoria e desfazer | Cada extração automática aparece no Histórico de ações e pode ser desfeita (remove o que criou e reativa versões substituídas). Exclusões e mesclagens pela tela também. Toda alteração fica no histórico do item, com autor (você ou IA). |
| Configurações > Memória | Aprender com as conversas, usar nas respostas, certeza mínima, itens por resposta, modelo de embeddings, sensibilidade e reconstrução do índice. |

## Medições com o Ollama real (RTX 4050 6 GB)

Teste `live` (`uv run pytest -m live -k memoria`), qwen3.5:4b para extração e nomic-embed-text para vetores:

- Extração de "o Deivis Souza é dono da Clínica Sorriso, em Curitiba. Ele prefere reuniões pela manhã e o telefone dele é (41) 99876-5432": 2 cadastros, 4 informações, relação "é dono de", em ~9 s (modelo já carregado).
- Pergunta em outra conversa "Em que horário o Deivis prefere fazer reuniões?": resposta "pela manhã [1]" com as fontes exibidas.
- Busca por significado sem palavras em comum ("melhor horário para marcar com ele") encontra a preferência entre os 5 primeiros.

## Decisões

- **Grafo desenhado em QML nativo**, com o layout calculado em Python (força dirigida em numpy). Sem WebEngine: o instalador fica ~150 MB menor, a tela segue o tema do app e funciona nos testes automatizados.
- **Vetores na tabela `embedding`** (fonte canônica) e comparação pelo `sqlite-vec` (`vec_distance_cosine`), com numpy como reserva. Os vetores são derivados: trocar de modelo gera novos em segundo plano sem apagar nada.
- **Extração depois da resposta**, não antes: o usuário não espera, e a GPU não é disputada.
- **Nada é mesclado ou sobrescrito por inferência**: semelhança gera sugestão; correção do usuário trava o campo.

## Testes

- `uv run pytest`: 79 testes offline passando (15 unitários de memória, 8 de integração da memória no Core, 1 de interface da tela Memória).
- `uv run pytest -m live -k memoria`: extração, vetores, busca e resposta com o Ollama real.
