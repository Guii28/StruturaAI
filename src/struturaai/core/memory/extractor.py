"""Extração de memória: o modelo da função Memória lê uma mensagem do usuário e devolve, em
saída estruturada (JSON Schema), as entidades, os fatos e as relações que ela contém.

Só mensagens do usuário são analisadas (o que a IA respondeu não vira memória). Cumprimentos e
mensagens curtas são ignorados sem chamar o modelo.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from struturaai.core.memory.text import normalize
from struturaai.core.services.ai_manager import AiManager
from struturaai.core.services.ollama_service import OllamaService
from struturaai.shared.timeutil import describe_now_pt

log = logging.getLogger(__name__)

EXTRACT_TIMEOUT_S = 180.0
MIN_CHARS = 12

ENTITY_TYPES_PT = {"pessoa": "person", "empresa": "organization", "projeto": "project", "local": "place",
                   "assunto": "topic"}
FACT_KINDS_PT = {"fato": "fact", "preferencia": "preference", "decisao": "decision", "ideia": "idea",
                 "contato": "contact_info", "pendencia": "task", "compromisso": "event", "anotacao": "note"}
RELATIONS_PT = {"trabalha_em": "works_at", "dono_de": "owns", "socio_de": "partner_of", "cliente_de": "client_of",
                "participa_de": "participates_in", "parte_de": "part_of", "fica_em": "located_in",
                "parente_de": "family_of", "conhece": "knows", "responsavel_por": "responsible_for",
                "relacionado_a": "related_to"}

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "relevante": {"type": "boolean"},
        "entidades": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "nome": {"type": "string"},
                "tipo": {"type": "string", "enum": list(ENTITY_TYPES_PT)},
                "descricao": {"type": "string"},
            },
            "required": ["nome", "tipo", "descricao"],
        }},
        "fatos": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "tipo": {"type": "string", "enum": list(FACT_KINDS_PT)},
                "sujeito": {"type": "string"},
                "texto": {"type": "string"},
                "chave": {"type": "string"},
                "confianca": {"type": "number"},
                "data": {"type": "string"},
            },
            "required": ["tipo", "sujeito", "texto", "chave", "confianca", "data"],
        }},
        "relacoes": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "origem": {"type": "string"},
                "relacao": {"type": "string", "enum": list(RELATIONS_PT)},
                "destino": {"type": "string"},
            },
            "required": ["origem", "relacao", "destino"],
        }},
    },
    "required": ["relevante", "entidades", "fatos", "relacoes"],
}

SYSTEM_PROMPT = """Você extrai memórias para o segundo cérebro do usuário. Leia a MENSAGEM DO USUÁRIO e registre \
somente informações duradouras e úteis no futuro que estejam ditas nela.

Regras:
- Não invente nem deduza nada que não esteja escrito. Na dúvida, deixe de fora.
- Ignore perguntas, pedidos de tarefa para a IA, cumprimentos e conhecimento geral. Nesses casos, relevante=false e listas vazias.
- entidades: pessoas, empresas, projetos, locais e assuntos citados pelo nome. "nome" exatamente como o usuário escreveu. \
"descricao": uma frase curta com o que a mensagem diz sobre ela (ou vazio).
- fatos: cada um é uma frase completa e independente, em terceira pessoa, que faça sentido sozinha \
(ex.: "Deivis é dono da Clínica Sorriso."). "sujeito": o nome da entidade a que o fato se refere, ou "usuário" \
quando é sobre o próprio usuário (preferências, decisões, hábitos). "chave": nome curto do atributo em snake_case \
quando o fato é um valor que pode mudar (telefone, email, cargo, empresa, prazo, orcamento, endereco, preferencia_horario); \
senão vazio. "confianca": de 0 a 1, o quanto a mensagem afirma isso claramente. "data": AAAA-MM-DD quando o fato tem \
data (converta datas relativas usando a data atual), senão vazio.
- relacoes: ligações entre duas entidades citadas, usando os nomes das entidades.
- Não salve senhas, números de cartão, documentos pessoais ou dados de saúde de terceiros."""


class XEntity(BaseModel):
    nome: str = Field(..., min_length=1, max_length=120)
    tipo: str
    descricao: str = Field("", max_length=400)

    @field_validator("tipo")
    @classmethod
    def _tipo(cls, v: str) -> str:
        v = normalize(v).replace(" ", "_")
        if v not in ENTITY_TYPES_PT:
            raise ValueError("tipo")
        return v


class XFact(BaseModel):
    tipo: str = "fato"
    sujeito: str = Field("", max_length=120)
    texto: str = Field(..., min_length=3, max_length=600)
    chave: str = Field("", max_length=60)
    confianca: float = Field(0.8, ge=0.0, le=1.0)
    data: str = ""

    @field_validator("tipo")
    @classmethod
    def _tipo(cls, v: str) -> str:
        v = normalize(v).replace(" ", "_")
        return v if v in FACT_KINDS_PT else "fato"

    @field_validator("chave")
    @classmethod
    def _chave(cls, v: str) -> str:
        return re.sub(r"[^a-z0-9_]", "", normalize(v).replace(" ", "_"))[:60]

    @field_validator("data")
    @classmethod
    def _data(cls, v: str) -> str:
        return v if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v or "") else ""


class XRelation(BaseModel):
    origem: str = Field(..., min_length=1, max_length=120)
    relacao: str
    destino: str = Field(..., min_length=1, max_length=120)

    @field_validator("relacao")
    @classmethod
    def _rel(cls, v: str) -> str:
        v = normalize(v).replace(" ", "_")
        return v if v in RELATIONS_PT else "relacionado_a"


class Extraction(BaseModel):
    relevante: bool = False
    entidades: list[XEntity] = Field(default_factory=list)
    fatos: list[XFact] = Field(default_factory=list)
    relacoes: list[XRelation] = Field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not (self.entidades or self.fatos or self.relacoes)


def _lenient(raw: dict[str, Any]) -> Extraction:
    """Valida item a item: um item malformado não descarta os demais."""
    def items(key: str, model: type[BaseModel]) -> list[Any]:
        out = []
        for it in raw.get(key) or []:
            try:
                out.append(model.model_validate(it))
            except ValidationError:
                continue
        return out

    return Extraction(relevante=bool(raw.get("relevante")), entidades=items("entidades", XEntity),
                      fatos=items("fatos", XFact), relacoes=items("relacoes", XRelation))


_SMALL = {"oi", "ola", "bom dia", "boa tarde", "boa noite", "obrigado", "obrigada", "valeu", "ok", "certo",
          "beleza", "tudo bem", "perfeito", "show", "blz", "tchau", "sim", "nao"}


def worth_extracting(text: str) -> bool:
    t = normalize(text)
    return len(t) >= MIN_CHARS and t not in _SMALL


class MemoryExtractor:
    def __init__(self, ai: AiManager, ollama: OllamaService) -> None:
        self._ai = ai
        self._ollama = ollama

    async def extract(self, text: str, previous_reply: str | None = None) -> tuple[Extraction, str]:
        """Devolve a extração e o modelo usado. Lança NoModelError / OllamaError."""
        r = self._ai.resolve("memory")
        system = f"{SYSTEM_PROMPT}\n\nData atual: {describe_now_pt()}."
        user = ""
        if previous_reply:
            user += f"(Contexto: a última resposta da IA foi: \"{previous_reply[:600]}\")\n\n"
        user += f"MENSAGEM DO USUÁRIO:\n{text[:6000]}"
        options = {**r.options, "temperature": 0, "num_predict": 1200}
        reply = await self._ollama.client.chat(
            r.model, [{"role": "system", "content": system}, {"role": "user", "content": user}],
            format=SCHEMA, options=options, think=False if r.thinks else None, keep_alive=r.keep_alive,
            timeout=EXTRACT_TIMEOUT_S)
        content = reply["content"].strip()
        try:
            raw = json.loads(content)
        except ValueError:
            m = re.search(r"\{.*\}", content, re.S)
            raw = json.loads(m.group(0)) if m else {}
        return _lenient(raw if isinstance(raw, dict) else {}), r.model
