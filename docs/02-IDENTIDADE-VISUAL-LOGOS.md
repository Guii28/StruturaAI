# StruturaAI — Inventário de Logotipos e Aplicação da Marca (FASE 0)

> Fonte oficial e única: `LOGOS STRUTURA AI\capacete`. Nenhum arquivo foi alterado, redesenhado ou criado.
> Status: **aprovado em 07/12/2026**. Conversões autorizadas pelo Gui: logo principal é a capacete; pode ser convertida para qualquer formato; fonte da interface: Inter.

## 1. Inventário da pasta `capacete` (44 arquivos = 22 variantes × SVG + PNG)

Todos os SVG são vetoriais puros (sem imagem embutida, textos convertidos em curvas) e usam somente as cores do guia oficial. Todos os PNG têm transparência (RGBA).

| Pasta | Variante | Tamanho PNG | O que é |
|---|---|---|---|
| `01-sem-fundo` | `sem-fundo_claro` | 1024×1024 | Avatar com capacete laranja e rosto **claro** — para fundos escuros |
| | `sem-fundo_marinho` | 1024×1024 | Avatar com rosto **marinho** — para fundos claros |
| | `sem-fundo_mono-branco` | 1024×1024 | Monocromático branco — para fundos escuros/coloridos |
| | `sem-fundo_mono-marinho` | 1024×1024 | Monocromático marinho — para fundos claros |
| `02-com-fundo` | `circulo-laranja` | 1024×1024 | Avatar (capacete branco) em círculo laranja |
| | `circulo-marinho` | 1024×1024 | Avatar (rosto claro) em círculo marinho |
| | `quadrado-claro` | 1024×1024 | Quadrado arredondado Névoa, rosto marinho |
| | `quadrado-laranja` | 1024×1024 | Quadrado arredondado laranja, capacete branco |
| | `quadrado-marinho` | 1024×1024 | Quadrado arredondado marinho, rosto claro |
| `03-com-nome` | `nome_claro` | 2400×669 | Marca horizontal: avatar + "STRUTURA.AI" em **marinho** — para fundos claros |
| | `nome_escuro` | 2400×669 | Marca horizontal com texto **branco** — para fundos escuros |
| | `nome_icone-com-fundo` | 2400×661 | Marca horizontal com o avatar dentro de quadrado marinho |
| `04-estados` | `estado-repouso` (+ `_circulo`) | 512×512 | Sorriso — ocioso |
| | `estado-trabalhando` (+ `_circulo`) | 512×512 | Olhar de lado, boca neutra — processando |
| | `estado-esperando` (+ `_circulo`) | 512×512 | Olhos semicerrados — aguardando o usuário |
| | `estado-concluido` (+ `_circulo`) | 512×512 | Olhos fechados sorrindo — concluído |
| | `estado-bloqueado` (+ `_circulo`) | 512×512 | Boca ondulada — bloqueado/erro |

Os estados sem círculo têm rosto marinho (para fundos claros); as versões `_circulo` têm círculo marinho com rosto claro (para fundos escuros).

**Outros materiais na pasta-mãe** (não usados como logotipo, por regra): `headset/` e `oculos/` (mesma estrutura, outros acessórios) e `05-guia-de-cores/` (usado como referência de cores).

## 2. Paleta oficial (do `05-guia-de-cores`) → tokens da interface

| Cor | HEX | Uso no guia | Token no app |
|---|---|---|---|
| Marinho | `#142B4A` | 60% · texto, fundos escuros | Texto principal (claro) · superfícies (escuro) |
| Névoa | `#F5F7FA` | 25% · fundo claro | Fundo (claro) · texto principal (escuro) |
| Laranja | `#F26A38` | 10% · acento, status ativo, **nunca texto longo** | Acento: item ativo, foco, indicador de gravação/IA trabalhando |
| Branco | `#FFFFFF` | apoio | Superfícies elevadas (claro) |
| Marinho profundo | `#0B1A2E` | 5% · telas escuras e rodapés | Fundo (escuro) |

Observação de acessibilidade: laranja sobre branco tem contraste de ~3:1, insuficiente para texto pequeno. Isso confirma a regra do guia — o laranja será usado só em elementos gráficos, ícones e rótulos curtos em negrito. Tons intermediários (bordas, texto secundário) serão derivados por transparência das cores oficiais, sem criar novas cores de marca.

## 3. Mapeamento por aplicação

| Aplicação | Tema claro | Tema escuro | Observação |
|---|---|---|---|
| **Ícone do aplicativo** (exe, barra de tarefas, menu Iniciar, notificações) | `02-com-fundo/quadrado-marinho` | o mesmo | Funciona sobre barra de tarefas clara e escura; o formato quadrado arredondado combina com o Windows 11 |
| **Bandeja do Windows** | `04-estados/*_circulo` | `04-estados/*_circulo` | O avatar muda conforme o estado do assistente (repouso, trabalhando, esperando, concluído, bloqueado) |
| **Menu lateral, expandido** | `03-com-nome/nome_claro` | `03-com-nome/nome_escuro` | Marca horizontal no topo da navegação |
| **Menu lateral, recolhido** | `01-sem-fundo/sem-fundo_marinho` | `01-sem-fundo/sem-fundo_claro` | Só o avatar |
| **Tela inicial (splash)** | `03-com-nome/nome_claro` centralizado sobre Névoa | `03-com-nome/nome_escuro` sobre Marinho profundo | Usa a marca horizontal existente (ver §4, item 3) |
| **Assistente flutuante** | `04-estados/estado-*` (24–32 px no cabeçalho) | `04-estados/estado-*_circulo` | O avatar comunica o estado em tempo real |
| **Avatar das respostas da IA no chat** | `02-com-fundo/circulo-marinho` | `02-com-fundo/circulo-marinho` | — |
| **Instalador** (ícone do Setup e do desinstalador) | `02-com-fundo/quadrado-marinho` | — | Requer `.ico` (ver §4) |
| **Imagens internas do instalador** | `03-com-nome/nome_claro` / `quadrado-marinho` | — | Formatos inexistentes (ver §4) |
| **Uso monocromático** (marca d'água, impressão, estados vazios) | `sem-fundo_mono-marinho` | `sem-fundo_mono-branco` | — |

## 4. Formatos necessários que **não existem** na pasta

Nada abaixo foi criado. Cada item depende da autorização do Gui.

1. **Ícone `.ico` multi-resolução** (16, 20, 24, 32, 40, 48, 64, 256 px) — exigido pelo Windows para o executável, o instalador e a bandeja. Proposta: **converter** os SVG oficiais (`quadrado-marinho` e os 5 `estado-*_circulo`) sem nenhuma alteração de desenho, cor ou proporção.
2. **Versões otimizadas para tamanhos muito pequenos (16–24 px).** Não existem. Na conversão direta, o friso do capacete e as pupilas podem ficar pouco nítidos a 16 px. Proposta: testar a conversão direta e mostrar o resultado antes de qualquer decisão; não simplificar o desenho sem aprovação.
3. **Marca vertical/empilhada** (avatar acima do nome) — não existe. A tela inicial usará a marca horizontal existente. Montar uma versão empilhada seria uma composição nova e só será feita se aprovada.
4. **Imagens do assistente do instalador** (Inno Setup: painel lateral e cabeçalho, ex.: 164×314 e 55×55 px a 100%, mais múltiplos para telas de alta resolução) — não existem. Proposta: compor o `nome_claro` ou o `quadrado-marinho` sobre fundo Névoa, sem alterar o logotipo.
5. **Fonte da interface** — o guia não define tipografia (os textos dos logos estão em curvas). Proposta: Segoe UI Variable (nativa do Windows 11) ou Inter.

## 5. Regras aplicadas no build

- Um script copia os arquivos oficiais para `src/struturaai/ui/assets/brand/` no momento do build; a pasta original nunca é alterada.
- O SVG é a fonte preferencial (escala perfeita em qualquer DPI); o PNG é usado onde o Qt ou o Windows exigem bitmap.
- Proporções preservadas sempre (`preserveAspectRatio`), sem recolorir via código.

## 6. Tema escuro (decisão do Gui, 07/12/2026)

O fundo e as superfícies do tema escuro usam `#202734` (grafite) e `#36415A` (ardósia) no lugar dos tons de marinho. As cores do guia continuam valendo para os logotipos, o tema claro e o acento laranja.
