# Frente E — Central de Conteúdo (Fase 6)

Branch `frente/conteudo`, com rebase sobre `main` em e1ef7cb; `uv run pytest`: 145 passando, 4 `live` fora.

## O que funciona
- Conteúdos com todos os campos da §8.1 (cliente, projeto, plataforma, formato, tipo, descrição, roteiro, legenda, datas, responsável, arquivos, observações).
- Fluxo configurável com as 10 etapas da §8.2 (renomear, reordenar, adicionar e remover). “Aguardando aprovação”, “Aprovado” e “Publicado” não podem ser removidas porque as visões dependem delas.
- Visões da §8.3: calendário editorial (filtro por cliente), kanban com arrastar, lista, aguardando aprovação (aprovar / pedir ajustes), atrasados, publicados e histórico por mês.
- IA: `consultar_conteudos` (categoria `consultar_memoria`), `criar_conteudo`, `alterar_conteudo`, `mover_conteudo` (`gerenciar_conteudos`) e `excluir_conteudo` (`excluir_dados`), todas com desfazer nas escritas.
- Arquivos por referência de caminho: nada é copiado, lido ou apagado. Programas e scripts não são abertos pelo app.
- Nada é publicado em rede social; “Publicado” só registra.

## Regras adotadas
- **Atrasado:** a data de publicação já passou e a etapa não é final. Sem data de publicação, não atrasa.
- **Esta semana:** segunda a domingo, pela data de publicação.

## Arquivos compartilhados alterados
- `core/app.py`: imports, criação do `ContentStore`, `content_tools.register`, `content_rpc.register` e o método `_content_changed`.
- `ui/app.py`: `ContentController` (nome QML `Content`).
- `Main.qml`: `ContentScreen {}` no lugar do placeholder.
- Não há página de configurações nem chaves `content.*` (o índice 12 ficou sem uso).
- `Sidebar.qml`, `settings_schema.py` e dependências: sem mudanças.

## Para o integrador
- `OrgStore.archive_stage` só move projetos: para o fluxo `wf_content` use `ContentStore.archive_stage`.
- `ContentStore.project_files(project_id)` e o RPC `content.project_files` listam os arquivos de um projeto, para a tela de Projetos.
- Mesclar cadastros na Memória não atualiza `content_item.client_org_id` / `owner_person_id` (o mesmo acontece com `project.client_org_id`).
- Depois do merge de documentos (frente B), `content_file` pode passar a apontar para documentos indexados.
