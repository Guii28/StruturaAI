# Fase 4 — Organização: setores, espaços, pessoas, empresas e projetos

## O que foi entregue

**Setores e espaços.** Setores livres (com sugestões da especificação: Clientes, Empresas, Projetos, Pessoal, Estudos…) agrupam espaços. Um espaço é de cliente, empresa, projeto, pessoal, estudo, grupo ou outro; pode representar um cadastro (a Clínica Sorriso tem o espaço dela) e ter subespaços. A criação procura nomes iguais ou parecidos (similaridade ≥ 0,92 é o mesmo; ≥ 0,8 pede confirmação), para a IA não duplicar.

**Separação de contexto.** Uma conversa pode pertencer a um espaço. Ali, a busca da memória só traz o que é do espaço (cadastros membros, registros dele, vizinhos diretos, subespaços) e fatos gerais; o que pertence a outro espaço fica de fora. Frases como "em todos os meus espaços" liberam a busca geral. Fatos aprendidos numa conversa de espaço ficam marcados com ele, e as pessoas, empresas e projetos citados entram como membros (o desfazer cobre isso).

**Pessoas e empresas.** O cadastro é o mesmo item do grafo da memória. Tem categoria, cliente sim/não, vários contatos (telefone, e-mail, endereço, site, rede social) com um principal e histórico, campos personalizados (texto, número, data, escolha, sim/não, link), projetos, espaços, pendências, relações, observações e histórico de interações. Edição feita pelo usuário trava o campo contra mudanças da IA.

**Projetos.** Status configuráveis (Planejamento, Não iniciado, Em andamento, Aguardando terceiros, Em aprovação, Concluído, Arquivado), prioridade, início, prazo, cliente, responsáveis, espaço, campos personalizados, decisões e histórico de mudanças de status. Visões em lista (filtros e ordenação), kanban com arrastar e soltar e calendário mensal.

**IA.** Ferramentas `criar_cadastro`, `atualizar_cadastro`, `criar_espaco`, `adicionar_ao_espaco`, `criar_projeto`, `atualizar_projeto` e `listar_projetos`, todas com permissão, auditoria e desfazer. `obter_cadastro` agora traz contatos, projetos e pendências. A extração sugere espaços para projetos novos e empresas que são clientes.

**Interface.** Telas Setores, Pessoas e Projetos; no chat, um seletor mostra e muda o espaço da conversa.

## Banco

Migração `0005_organizacao.sql`: `sector`, `space`, `person`, `organization`, `contact_point`, `custom_field_def`, `custom_field_value`, `workflow`, `workflow_stage`, `project`, `space_suggestion`; relações `space_of`/`in_space`; gatilhos que criam a linha tipada quando um nó vira pessoa, empresa ou projeto.

## Testes

- `tests/unit/test_org.py` (9): linhas tipadas, setores, espaços parecidos, contatos, travas, campos, projetos e kanban, separação entre clientes, sugestões.
- `tests/integration/test_org_core.py` (4): separação no chat com busca transversal, ferramentas com desfazer, criação de espaço pela IA sem duplicar, sugestões.
- `tests/ui/test_interface.py::test_setores_pessoas_e_projetos`: telas com Core real (setor, espaço, cadastro, contatos, projeto, kanban, calendário e conversa dentro de um espaço).

## Limitações conhecidas

- Arquivar um status move só os projetos; conteúdos (Fase 6) ligados ao projeto não mudam.
- Mesclar cadastros ainda não atualiza itens de conteúdo.
