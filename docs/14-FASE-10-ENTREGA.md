# Fase 10 — Finalização

## Empacotamento

`packaging/struturaai.spec` (PyInstaller, pasta única): `StruturaAI.exe` (interface) e `struturaai-core.exe` (Core) na mesma pasta, sem console, com ícone e versão. O Qt WebEngine e outros módulos que o app não usa ficam de fora (o pacote caiu de 747 MB para ~525 MB antes da compressão do instalador). `scripts/build_release.py` gera o pacote e o **testa**: abre o executável com uma pasta de dados vazia, espera o Core aplicar todas as migrações e conectar, e reprova se houver erro nos registros.

## Instalador

`packaging/struturaai.iss` (Inno Setup 6, grátis): instalação por usuário em `%LOCALAPPDATA%\Programs\StruturaAI`, sem administrador; atalho na área de trabalho e inicialização com o Windows opcionais; aviso com link do Ollama se ele não estiver instalado. A pasta de dados `%LOCALAPPDATA%\StruturaAI` nunca é tocada pela instalação nem pela atualização; a desinstalação pergunta se mantém os dados (padrão: manter). Na atualização silenciosa o app reabre sozinho.

## Atualizador

- Manifesto JSON (`version`, `url`, `sha256`, `size`, `notes`, `published_at`) assinado com **Ed25519**; a chave pública fica embutida em `core/updates/manifest.py` e a privada só no Gerenciador de Credenciais do Windows (`scripts/sign_release.py keygen` / `sign`).
- Fluxo: verificar (só https ou arquivo local) → baixar com limite de tamanho → conferir SHA-256 e tamanho → **backup do banco** (`pre-atualizacao`) → instalador silencioso → o app reabre e aplica as migrações (que também fazem backup e são transacionais). Qualquer falha de verificação ou de backup impede a instalação. Não aceita versão igual ou mais antiga.
- Também dá para atualizar a partir de um instalador e manifesto baixados (Configurações > Sobre).
- Hospedagem gratuita sugerida: GitHub Releases (`.../releases/latest/download/manifest.json`).

## Desempenho (`uv run pytest -m perf`)

- Busca global com 100 mil registros: pior consulta ~150 ms, média ~70 ms (meta < 200 ms). Prefixos curtos procuram só nos títulos, sem ordenar por relevância.
- App empacotado em repouso: interface ~265 MB e Core ~80 MB de memória (meta da interface sem o grafo < 350 MB).

## Revisão de segurança

- Ações no Windows: só dentro das pastas autorizadas (caminho real, links e junções que escapam recusados), nunca sobrescrevem, lista ampliada de tipos bloqueados (executáveis, scripts, atalhos, instaladores de pacote, imagens de disco, `.search-ms`, `.settingcontent-ms` etc.), nenhuma ferramenta de comando.
- Pesquisa: leitor de páginas fixado no IP público conferido (sem DNS rebinding), desligada por padrão.
- Atualizações: assinatura obrigatória, https, limites de tamanho, backup antes.
- Credenciais só no Gerenciador de Credenciais do Windows; registros sem conteúdo pessoal.

## Testes

339 testes na suíte normal, mais o de desempenho e o teste do pacote. Unidade e integração do atualizador em `tests/unit/test_updates.py` e `tests/integration/test_updates_core.py`.

**Ponta a ponta** (`uv run python scripts/e2e_install_update.py`, aprovado): gera os instaladores 0.1.0 e 0.1.1, cria dados reais, instala a 0.1.0 em silêncio numa pasta temporária, abre sobre os dados, inicia o Core instalado dentro de um Job Object (como a interface) e atualiza pelo RPC com manifesto assinado; fecha o app no meio, e o instalador sobrevive (sai do Job Object), instala a 0.1.1 e reabre o app. Confere o backup `pre-atualizacao`, os dados intactos e registros sem erro; desinstala em silêncio e confere que os dados ficaram.

Correções que esse teste revelou: o instalador da atualização morria junto com o app (agora sai do Job Object), e uma segunda instância com outra pasta de dados se confundia com o app aberto do usuário (agora a instância única é por pasta de dados).

## Situação

- Inno Setup 6 instalado; `build/installer/STRUTURAAI-Setup-0.1.0.exe` gerado (~155 MB).
- Chave de assinatura criada (no Gerenciador de Credenciais do Windows) e chave pública em `manifest.py`. Falta só escolher onde publicar o manifesto (`update.manifest_url`).
