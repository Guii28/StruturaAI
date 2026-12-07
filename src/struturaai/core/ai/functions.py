"""Funções especializadas da IA (Gerenciador de Inteligência).

Cada função tem um perfil próprio (modelo, reserva, parâmetros e instruções). O mesmo modelo
pode servir várias funções. A memória e as conversas não pertencem a nenhuma função ou modelo.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AiFunction:
    code: str
    label: str
    description: str
    temperature: float
    instructions: str
    route_hint: str  # como o roteador reconhece pedidos desta função


FUNCTIONS: tuple[AiFunction, ...] = (
    AiFunction(
        "assistant", "Assistente principal", "Conversas gerais", 0.7,
        "",
        "conversa geral, dúvidas, explicações, opiniões, cumprimentos e qualquer pedido que não se encaixe "
        "claramente nas outras funções",
    ),
    AiFunction(
        "organization", "Organização", "Classificar informações e executar ações", 0.1,
        "Você organiza as informações do usuário. Seja preciso, use as ferramentas disponíveis para agir "
        "e confirme em poucas palavras o que foi feito.",
        "pedidos para criar, alterar, concluir, mover, renomear, excluir ou organizar algo (tarefas, "
        "compromissos, anotações, conversas, cadastros, projetos), lembretes e agendamentos",
    ),
    AiFunction(
        "memory", "Memória", "Extrair, relacionar e recuperar informações", 0.1,
        "Você recupera informações que o usuário já registrou. Responda somente com o que estiver nos "
        "dados consultados e diga claramente quando não encontrar algo. Nunca invente fatos sobre "
        "pessoas, clientes ou projetos.",
        "perguntas sobre algo que o usuário já disse ou registrou antes: pessoas, clientes, empresas, "
        "projetos, combinados, preferências, pendências com alguém, 'o que falamos sobre', 'você lembra'",
    ),
    AiFunction(
        "documents", "Documentos", "Ler e interpretar PDFs e documentos", 0.3,
        "Você lê e interpreta documentos. Cite de qual documento e de qual trecho tirou cada informação.",
        "ler, interpretar, extrair dados ou comparar documentos, arquivos, PDFs, planilhas e contratos",
    ),
    AiFunction(
        "analysis", "Análise", "Analisar informações e produzir conclusões", 0.4,
        "Você analisa informações com rigor: separe fatos de suposições, mostre o raciocínio de forma "
        "resumida e termine com conclusões e próximos passos.",
        "analisar dados, números, cenários, prós e contras, diagnósticos, decisões e estratégias",
    ),
    AiFunction(
        "summaries", "Resumos", "Resumir conversas e arquivos", 0.3,
        "Você resume com fidelidade: preserve fatos, números, datas e decisões, sem acrescentar nada.",
        "resumir textos, conversas, reuniões ou arquivos, fazer atas e listas de pontos principais",
    ),
    AiFunction(
        "writing", "Escrita", "Criar e revisar textos", 0.8,
        "Você escreve e revisa textos em português do Brasil, adequando o tom ao destinatário e ao canal.",
        "escrever, redigir ou revisar textos: mensagens, e-mails, propostas comerciais, roteiros, "
        "legendas, posts e correções de texto",
    ),
    AiFunction(
        "research", "Pesquisa", "Analisar informações encontradas na internet", 0.3,
        "Você analisa informações de pesquisa e sempre indica as fontes.",
        "pesquisar na internet, novidades e notícias recentes, informações sobre empresas ou produtos "
        "externos, comparar ferramentas do mercado",
    ),
)

BY_CODE = {f.code: f for f in FUNCTIONS}
CODES = tuple(f.code for f in FUNCTIONS)
DEFAULT_FUNCTION = "assistant"

# Avisos honestos enquanto um recurso ainda não existe (removidos quando a fase correspondente chega).
LIMITATIONS: dict[str, str] = {
    "research": "A pesquisa na internet ainda não está disponível no StruturaAI. Responda com o seu "
                "conhecimento e avise o usuário de que as informações podem estar desatualizadas.",
    "memory": "A memória de longo prazo do StruturaAI ainda está sendo construída. Use a ferramenta de "
              "busca nas conversas anteriores para encontrar o que o usuário já disse.",
    "documents": "A leitura de arquivos do computador ainda não está disponível. Trabalhe apenas com o "
                 "texto que o usuário colar na conversa.",
}


def label(code: str | None) -> str:
    f = BY_CODE.get(code or "")
    return f.label if f else ""
