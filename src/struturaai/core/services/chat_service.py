"""Conversas com roteamento, ferramentas, streaming, interrupção, reserva e persistência.

Fluxo de uma mensagem:
  roteador (função) → Gerenciador de Inteligência (modelo e parâmetros) → modelo responde em
  streaming e pode chamar ferramentas internas (sujeitas à central de permissões) → resposta
  salva com função, modelo e ferramentas usadas.

Os dados da conversa não dependem do modelo: trocar de modelo ou de função no meio da conversa
mantém todo o histórico, que é reenviado ao novo modelo.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import replace
from typing import Any

from struturaai.core.ai.functions import CODES, DEFAULT_FUNCTION, LIMITATIONS
from struturaai.core.ai.functions import label as function_label
from struturaai.core.ai.ollama.client import OllamaError, OllamaUnavailable
from struturaai.core.ai.router import RouteDecision, Router
from struturaai.core.ai.tools.base import ToolContext, ToolExecutor
from struturaai.core.events import EventBus
from struturaai.core.repositories.conversations import DEFAULT_TITLE, ConversationRepository, NotFoundError
from struturaai.core.repositories.settings import SettingsRepository
from struturaai.core.services.ai_manager import AiManager, NoModelError, Resolved
from struturaai.core.services.ollama_service import OllamaService
from struturaai.shared.ipc import protocol as p
from struturaai.shared.timeutil import describe_now_pt

log = logging.getLogger(__name__)

DELTA_INTERVAL_S = 0.04      # agrupa pedaços para não inundar a interface
PERSIST_INTERVAL_S = 2.0     # salva o texto parcial periodicamente (segurança contra quedas)
CHARS_PER_TOKEN = 3.5        # estimativa conservadora para português
TOOL_CHARS_PER_TOKEN = 3.0   # JSON das ferramentas vira mais tokens por caractere
MAX_TOOL_STEPS = 8
ANSWER_RESERVE = 2048        # tokens guardados para a resposta e as idas e vindas das ferramentas
AUTO_CTX_CAP = 32768         # teto do contexto aumentado sozinho (memória da placa de vídeo)
CTX_STEP = 4096

# Ferramentas que cada função recebe. Enviar todas sempre ocupa ~8 mil tokens e estoura o contexto de
# modelos pequenos; "Organização" (quem age) recebe todas, as demais só o que o trabalho delas pede.
_BASIC = frozenset({"consultar_memoria", "salvar_memoria", "criar_tarefa", "criar_compromisso"})
FUNCTION_TOOLS: dict[str, frozenset[str] | None] = {
    "organization": None,
    "assistant": _BASIC | {"consultar_sistema", "abrir_programas", "abrir_arquivos", "pesquisar_documentos"},
    "memory": frozenset({"consultar_memoria", "salvar_memoria", "pesquisar_documentos"}),
    "documents": frozenset({"consultar_memoria", "salvar_memoria", "pesquisar_documentos", "abrir_arquivos",
                            "organizar_arquivos", "criar_documentos", "organizar_projetos"}),
    "analysis": _BASIC | {"pesquisar_documentos"},
    "summaries": frozenset({"consultar_memoria", "salvar_memoria", "pesquisar_documentos"}),
    "writing": frozenset({"consultar_memoria", "salvar_memoria"}),
    "research": frozenset({"consultar_memoria", "salvar_memoria", "pesquisar_internet"}),
}
# se nem no maior contexto couber tudo, estas ficam (o essencial para agir sobre o dia a dia)
ESSENTIAL_TOOLS = _BASIC | {"alterar_tarefa", "atualizar_calendario"}

CONTEXT_ERROR_HINT = ("A conversa e os dados consultados ficaram maiores do que o modelo '{model}' consegue ler "
                      "de uma vez. Tente uma conversa nova ou aumente o contexto em Configurações > "
                      "Funções da IA.")

TOOL_GUIDANCE = (
    "Você tem ferramentas para consultar e alterar dados do StruturaAI. Use-as quando o pedido "
    "depender desses dados. Nunca diga que realizou uma ação sem ter chamado a ferramenta e recebido "
    "sucesso. Se uma ação for bloqueada ou recusada pelo usuário, informe isso e não tente contornar. "
    "Se uma ferramenta der erro, corrija os argumentos e chame de novo. No fim, responda em poucas "
    "palavras o que foi feito."
)


def estimate_tokens(text: str) -> int:
    return int(len(text) / CHARS_PER_TOKEN) + 4


def estimate_tool_tokens(tools: list[dict[str, Any]] | None) -> int:
    if not tools:
        return 0
    return int(len(json.dumps(tools, ensure_ascii=False)) / TOOL_CHARS_PER_TOKEN) + 10 * len(tools)


def plan_context(fixed_tokens: int, last_user_tokens: int, num_ctx: int, max_ctx: int | None,
                 auto: bool = True) -> int:
    """Contexto pedido ao Ollama: o configurado, aumentado (em degraus) quando instruções + ferramentas +
    a última mensagem + a reserva da resposta não cabem, sem passar do que o modelo aceita."""
    need = fixed_tokens + last_user_tokens + ANSWER_RESERVE
    ceiling = min(max_ctx, AUTO_CTX_CAP) if max_ctx else AUTO_CTX_CAP
    if auto and need > num_ctx and ceiling > num_ctx:
        num_ctx = min(ceiling, -(-need // CTX_STEP) * CTX_STEP)
    return min(num_ctx, max_ctx) if max_ctx else num_ctx


def is_context_error(exc: BaseException) -> bool:
    text = str(exc).lower()
    return "context length" in text or "context window" in text or "exceeds the context" in text


_CLAIM = re.compile(r"\b(criei|adicionei|salvei|cadastrei|agendei|registrei|marquei|atualizei|alterei|"
                    r"exclu[ií]|removi|apaguei|movi|renomeei|relacionei|conclu[ií]|anotei|guardei|"
                    r"(criad|adicionad|cadastrad|agendad|registrad|atualizad|alterad|salv|exclu[ií]d|removid|"
                    r"apagad|marcad|vinculad|relacionad)[ao]s?\b)",
                    re.IGNORECASE)
NUDGE = ("(Mensagem do sistema StruturaAI) Sua resposta diz que fez algo que não aconteceu. {note} "
         "Chame agora a ferramenta certa com os dados do pedido (corrigindo o que falhou). Se não for "
         "possível, diga claramente o que não foi feito.")
_WRITE = re.compile(r"^(criar|alterar|atualizar|excluir|salvar|corrigir|mover|renomear|relacionar|adicionar|"
                    r"associar|mesclar)_")


def honesty_note(content: str, tools: list[dict[str, Any]]) -> str:
    """Modelos pequenos às vezes dizem "criei a tarefa" sem chamar a ferramenta (ou depois de ela falhar).
    O app não deixa isso passar calado: avisa o que de fato aconteceu."""
    writes = [t for t in tools if _WRITE.match(str(t.get("name", "")))]
    done = [t for t in writes if t.get("status") == "done"]
    # uma falha corrigida depois (a mesma ferramenta deu certo numa chamada seguinte) não conta
    failed = [t for i, t in enumerate(writes) if t.get("status") != "done"
              and not any(u["name"] == t["name"] and u.get("status") == "done" for u in writes[i + 1:])]
    why = {"denied": "recusado por você", "blocked": "bloqueado nas permissões", "pending": "sem confirmação"}

    def names(items: list[dict[str, Any]], with_error: bool = False) -> str:
        return "; ".join(t["name"].replace("_", " ") + (
            f": {t.get('error') or why.get(t.get('status'), 'falhou')}" if with_error else "") for t in items)

    if not (content or "").strip() and writes:
        parts = []
        if done:
            parts.append(f"feito: {names(done)}")
        if failed:
            parts.append(f"não feito: {names(failed, True)}")
        return "⚠ Aviso do StruturaAI: a IA não escreveu uma resposta final. " + " — ".join(parts)
    if not _CLAIM.search(content or ""):
        return ""
    if not writes:
        return ("\n\n⚠ Aviso do StruturaAI: nenhuma ação foi executada nesta resposta (a IA não chamou "
                "nenhuma ferramenta). Nada foi criado ou alterado. Peça de novo ou faça pela tela.")
    if failed:
        return f"\n\n⚠ Aviso do StruturaAI: nem tudo foi feito. Falhou: {names(failed, True)}"
    return ""


def _cut(text: str, max_chars: int) -> str:
    """Encurta o bloco de memória/documentos no fim de uma linha (nunca no meio de um fato)."""
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rsplit("\n", 1)[0] if max_chars > 0 else ""


def cfg_tools_on(settings: SettingsRepository) -> bool:
    return bool(settings.get_all()["ai.tools_enabled"])


def build_context(system_prompt: str, history: list[dict[str, Any]], num_ctx: int,
                  extra_tokens: int = 0) -> list[dict[str, str]]:
    """Mensagens enviadas ao modelo, cortando as mais antigas para caber no contexto.

    Reserva 25% do contexto (mín. 512 tokens) para a resposta. `extra_tokens` é o que vai junto e
    não é mensagem (as definições das ferramentas). A última mensagem do usuário sempre entra.
    Mensagens com erro ficam de fora; respostas interrompidas entram com o que foi gerado.
    """
    budget = num_ctx - max(512, num_ctx // 4)
    msgs: list[dict[str, str]] = []
    used = (estimate_tokens(system_prompt) if system_prompt else 0) + extra_tokens
    usable = [m for m in history if m["role"] in ("user", "assistant") and m["status"] != "error"
              and m["content"].strip()]
    for m in reversed(usable):
        cost = estimate_tokens(m["content"])
        if msgs and used + cost > budget:
            break
        msgs.append({"role": m["role"], "content": m["content"]})
        used += cost
    msgs.reverse()
    if system_prompt:
        msgs.insert(0, {"role": "system", "content": system_prompt})
    return msgs


def compose_system_prompt(base: str, resolved: Resolved, with_tools: bool, memory_block: str = "",
                          available: tuple[str, ...] = ()) -> str:
    parts = [base.strip()] if base.strip() else []
    if resolved.instructions.strip():
        parts.append(resolved.instructions.strip())
    if resolved.function in LIMITATIONS and resolved.function not in available:
        parts.append(LIMITATIONS[resolved.function])
    parts.append(f"Data e hora atual: {describe_now_pt()}.")
    if with_tools:
        parts.append(TOOL_GUIDANCE)
    if memory_block:
        parts.append(memory_block)
    return "\n\n".join(parts)


class _Attempt:
    """Estado acumulado de uma resposta (sobrevive à troca para o modelo de reserva)."""

    def __init__(self) -> None:
        self.content: list[str] = []
        self.thinking: list[str] = []
        self.tools: list[dict[str, Any]] = []
        self.tokens_in: int | None = None
        self.tokens_out: int | None = None

    @property
    def produced_anything(self) -> bool:
        return bool(self.content or self.tools)


class ChatService:
    def __init__(self, bus: EventBus, conversations: ConversationRepository, settings: SettingsRepository,
                 ollama: OllamaService, ai: AiManager, router: Router, tools: ToolExecutor, memory: Any = None,
                 documents: Any = None, research: Any = None) -> None:
        self._bus = bus
        self._conv = conversations
        self._settings = settings
        self._ollama = ollama
        self._ai = ai
        self._router = router
        self._tools = tools
        self._memory = memory   # MemoryService (opcional)
        self._documents = documents   # DocumentService (opcional)
        self._research = research     # ResearchService (opcional)
        self._streams: dict[str, asyncio.Task] = {}

    @property
    def active_streams(self) -> list[str]:
        return list(self._streams)

    def is_streaming(self, cid: str | None) -> bool:
        return bool(cid) and any(sid.startswith(f"{cid}:") for sid in self._streams)

    async def send(self, params: dict[str, Any]) -> dict[str, Any]:
        text = str(params.get("text", "")).strip()
        if not text:
            raise p.RpcError(p.INVALID_PARAMS, "A mensagem está vazia")
        manual = params.get("function") or None
        if manual and manual not in CODES:
            raise p.RpcError(p.INVALID_PARAMS, f"Função desconhecida: {manual}")
        override = params.get("model") or None
        if self._ollama.state != "connected":
            raise p.RpcError(p.OLLAMA_UNAVAILABLE, self._ollama.error or "O Ollama não está conectado")
        if override:
            if not self._ollama.has_model(override):
                raise p.RpcError(p.APP_ERROR, f"O modelo '{override}' não está instalado no Ollama")
            if not self._ollama.can_chat(override):
                raise p.RpcError(p.APP_ERROR, f"O modelo '{override}' não conversa (é um modelo de embeddings)")
        else:
            try:  # a função escolhida (ou o Assistente, destino de qualquer falha do roteador) precisa de modelo
                self._ai.resolve(manual or DEFAULT_FUNCTION)
            except NoModelError as exc:
                raise p.RpcError(p.APP_ERROR, str(exc)) from exc

        cid = params.get("conversation_id")
        if cid:
            conv = self._conv.get(cid)
        else:
            try:
                conv = self._conv.create(space_id=params.get("space_id") or None)
            except NotFoundError as exc:
                raise p.RpcError(p.NOT_FOUND, "Espaço não encontrado") from exc
            cid = conv["id"]
        if self.is_streaming(cid):
            raise p.RpcError(p.APP_ERROR, "Aguarde a resposta atual terminar ou interrompa-a")

        user_msg = self._conv.add_message(cid, "user", text)
        if conv["title"] == DEFAULT_TITLE and conv["message_count"] == 0:
            if self._conv.set_auto_title(cid, text):
                self._bus.emit("conversation.changed", {"conversation": self._conv.get(cid)})
        assistant = self._conv.add_message(cid, "assistant", "", status="streaming")
        stream_id = f"{cid}:{assistant['id']}"
        task = asyncio.get_running_loop().create_task(
            self._run(stream_id, cid, assistant["id"], text, manual, override, user_msg["id"]))
        self._streams[stream_id] = task
        task.add_done_callback(lambda _t: self._streams.pop(stream_id, None))
        self._bus.emit("conversation.changed", {"conversation": self._conv.get(cid)})
        return {"stream_id": stream_id, "conversation_id": cid,
                "user_message": user_msg, "assistant_message": assistant}

    async def cancel(self, params: dict[str, Any]) -> dict[str, Any]:
        sid = str(params.get("stream_id", ""))
        task = self._streams.get(sid)
        if task is None:
            return {"cancelled": False}
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return {"cancelled": True}

    async def cancel_all(self) -> None:
        for sid in list(self._streams):
            await self.cancel({"stream_id": sid})

    # ------------------------------------------------------------------ execução
    async def _run(self, stream_id: str, cid: str, mid: str, text: str, manual: str | None,
                   override: str | None, user_mid: str | None = None) -> None:
        started = time.monotonic()
        att = _Attempt()
        status, error = "complete", None
        meta: dict[str, Any] = {}
        model = ""
        base = {"stream_id": stream_id, "conversation_id": cid, "message_id": mid}
        self._bus.emit("chat.started", {**base, "phase": "routing"})
        try:
            history = [m for m in self._conv.messages(cid) if m["id"] != mid]
            decision = await self._router.route(text, manual=manual, recent=history[:-1][-2:])
            try:
                resolved = self._ai.resolve(decision.function, override)
            except NoModelError:
                if decision.function == DEFAULT_FUNCTION:
                    raise
                decision = RouteDecision(DEFAULT_FUNCTION, "fallback",
                                         reason=f"Sem modelo para '{function_label(decision.function)}'")
                resolved = self._ai.resolve(DEFAULT_FUNCTION, override)
            meta["route"] = decision.to_dict()
            model = resolved.model
            if resolved.is_fallback:
                meta["fallback"] = {"reason": resolved.fallback_reason}
            self._conv.update_message(mid, function_used=decision.function, routed_by=decision.routed_by,
                                      model_used=model)
            self._emit_routed(base, decision, resolved)

            memory_block = ""
            if self._memory is not None:
                self._bus.emit("chat.started", {**base, "phase": "memory"})
                # documentos têm fonte própria, com a página; ficam fora do bloco para o [n] bater com as fontes
                skip = ("document",) if self._documents is not None else ()
                memory_block, hits = await self._memory.context_for(text, cid, exclude_types=skip)
                if hits:
                    meta["sources"] = self._memory.record_sources(mid, hits)
                    self._bus.emit("chat.sources", {**base, "sources": meta["sources"]})

            if self._documents is not None:
                block = await self._documents.context_for(text, decision.function, mid, cid)
                if block:
                    memory_block = f"{memory_block}\n\n{block}".strip()
                    found = self._documents.sources.list(mid)
                    if found:
                        self._bus.emit("chat.sources", {**base, "sources": meta.get("sources", []) + found})

            tried = {resolved.model}
            lean = False
            while True:
                try:
                    await self._answer(base, cid, mid, resolved, history, att, memory_block, lean)
                    note = honesty_note("".join(att.content), att.tools)
                    if note:
                        att.content.append(note)
                        self._emit_delta(base, [note], [])
                    break
                except OllamaUnavailable:
                    raise
                except OllamaError as exc:
                    if att.produced_anything:
                        raise
                    if is_context_error(exc):
                        # não coube: tentar outro modelo não resolve; tenta de novo enxuto no mesmo
                        if lean:
                            raise OllamaError(CONTEXT_ERROR_HINT.format(model=resolved.model)) from exc
                        log.info("pedido não coube no contexto; tentando de novo com menos dados")
                        lean = True
                        continue
                    # Falha do modelo (ex.: não cabe na memória) antes de produzir algo → reserva.
                    reserves = [m for m in resolved.reserves if m not in tried]
                    if resolved.supports_tools and cfg_tools_on(self._settings):
                        # quem precisa agir não cai num modelo que não usa ferramentas
                        reserves = [m for m in reserves if "tools" in self._ai.capabilities(m)] or reserves
                    if not reserves:
                        raise
                    failed = resolved.model
                    log.info("modelo falhou; usando reserva")
                    resolved = self._ai.resolve(decision.function, reserves[0])
                    tried.add(resolved.model)
                    resolved.reserves = [m for m in reserves[1:] + resolved.reserves if m not in tried]
                    resolved.is_fallback = True
                    resolved.fallback_reason = f"O modelo '{failed}' falhou ({exc}); respondido pela reserva."
                    meta["fallback"] = {"reason": resolved.fallback_reason, "failed_model": failed}
                    model = resolved.model
                    self._conv.update_message(mid, model_used=model)
                    self._emit_routed(base, decision, resolved)
        except asyncio.CancelledError:
            status = "cancelled"
        except NoModelError as exc:
            status, error = "error", str(exc)
        except OllamaUnavailable as exc:
            status, error = "error", str(exc)
            self._ollama.wake()
        except OllamaError as exc:
            status, error = "error", str(exc)
        except Exception as exc:  # noqa: BLE001
            log.exception("falha inesperada no streaming")
            status, error = "error", f"Erro inesperado: {type(exc).__name__}"
        finally:
            meta["duration_ms"] = int((time.monotonic() - started) * 1000)
            if att.thinking:
                meta["thinking"] = "".join(att.thinking)
            if att.tools:
                meta["tools"] = att.tools
            if self._documents is not None:
                extra = self._documents.sources.take(mid)
                if extra:
                    meta["sources"] = meta.get("sources", []) + extra
                    try:
                        self._documents.record_sources(mid, extra)
                    except Exception:  # noqa: BLE001 - a fonte nunca derruba o chat
                        log.exception("falha ao registrar as fontes")
            final = self._conv.update_message(
                mid, content="".join(att.content), status=status, error=error, model_used=model or None,
                token_in=att.tokens_in, token_out=att.tokens_out, meta=meta)
            log.info("resposta %s: status=%s função=%s tokens_out=%s duração=%sms", mid, status,
                     final.get("function"), att.tokens_out, meta["duration_ms"])
            self._bus.emit("chat.done", {"stream_id": stream_id, "conversation_id": cid, "message": final})
            self._bus.emit("conversation.changed", {"conversation": self._conv.get(cid)})
            if self._memory is not None and user_mid and status == "complete":
                try:
                    self._memory.after_turn(user_mid)
                except Exception:  # noqa: BLE001 - a memória nunca derruba o chat
                    log.exception("falha ao agendar a extração de memória")

    def _emit_routed(self, base: dict[str, Any], decision: RouteDecision, r: Resolved) -> None:
        self._bus.emit("chat.routed", {
            **base, "function": decision.function, "function_label": function_label(decision.function),
            "routed_by": decision.routed_by, "intent": decision.intent, "confidence": decision.confidence,
            "model": r.model, "fallback": r.is_fallback, "fallback_reason": r.fallback_reason,
        })

    def _fit(self, r: Resolved, cfg: dict[str, Any], history: list[dict[str, Any]], memory_block: str,
             lean: bool = False) -> tuple[list[dict[str, Any]] | None, str, Resolved]:
        """Escolhe as ferramentas da função e o tamanho do contexto para o pedido caber no modelo.

        Ordem: ferramentas da função → aumenta o contexto (até o máximo do modelo) → só as ferramentas
        essenciais → encurta o bloco de memória. `lean` (nova tentativa após "não coube") já começa enxuto.
        """
        tools: list[dict[str, Any]] | None = None
        allowed = FUNCTION_TOOLS.get(r.function, _BASIC)
        if cfg["ai.tools_enabled"] and r.supports_tools:
            cats = allowed
            if lean:
                cats = ESSENTIAL_TOOLS if allowed is None else ESSENTIAL_TOOLS & allowed
            tools = self._tools.registry.for_model(cats) or None
        if lean and len(memory_block) > 3000:
            memory_block = _cut(memory_block, 3000)
        last_user = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
        last_tokens = estimate_tokens(last_user)

        def compose() -> tuple[str, int]:
            available = ("research",) if tools and self._research is not None and self._research.available() else ()
            text = compose_system_prompt(cfg["chat.system_prompt"], r, bool(tools), memory_block, available)
            return text, estimate_tokens(text) + estimate_tool_tokens(tools)

        system, fixed = compose()
        num_ctx = plan_context(fixed, last_tokens, r.options["num_ctx"], r.context_length)
        if tools and fixed + last_tokens + ANSWER_RESERVE > num_ctx:
            essentials = ESSENTIAL_TOOLS if allowed is None else ESSENTIAL_TOOLS & allowed
            tools = self._tools.registry.for_model(essentials) or None
            system, fixed = compose()
        room = num_ctx - (fixed + last_tokens + ANSWER_RESERVE)
        if room < 0 and memory_block:
            keep = max(0, int((len(memory_block) / CHARS_PER_TOKEN + room) * CHARS_PER_TOKEN))
            memory_block = _cut(memory_block, keep)
            system, fixed = compose()
        if num_ctx != r.options["num_ctx"]:
            log.info("contexto ajustado para %d tokens (modelo aceita até %s)", num_ctx, r.context_length or "?")
            r = replace(r, options={**r.options, "num_ctx": num_ctx})
        return tools, system, r

    async def _answer(self, base: dict[str, Any], cid: str, mid: str, r: Resolved,
                      history: list[dict[str, Any]], att: _Attempt, memory_block: str = "",
                      lean: bool = False) -> None:
        cfg = self._settings.get_all()
        tools, system, r = self._fit(r, cfg, history, memory_block, lean)
        tool_tokens = estimate_tool_tokens(tools)
        convo: list[dict[str, Any]] = build_context(system, history[-1:] if lean else history,
                                                    r.options["num_ctx"], tool_tokens)
        ctx = ToolContext(conversation_id=cid, message_id=mid, requested_by="ai")

        nudged = False
        for step in range(MAX_TOOL_STEPS + 1):
            use_tools = tools if step < MAX_TOOL_STEPS else None
            before = len(att.content)
            step_content, calls = await self._stream_step(base, mid, r, convo, use_tools, att)
            if not calls:
                note = honesty_note(step_content, att.tools) if step_content.strip() else ""
                if use_tools and not nudged and note:
                    # disse que fez sem chamar a ferramenta: apaga a frase e pede uma vez para agir de verdade
                    nudged = True
                    del att.content[before:]
                    self._bus.emit("chat.delta", {**base, "content": "".join(att.content), "thinking": "",
                                                  "replace": True})
                    convo.append({"role": "assistant", "content": step_content})
                    why = note.replace("⚠ Aviso do StruturaAI: ", "").strip()
                    convo.append({"role": "user", "content": NUDGE.format(note=why)})
                    continue
                return
            convo.append({"role": "assistant", "content": step_content, "tool_calls": calls})
            for call in calls:
                fn = call.get("function") or {}
                name = str(fn.get("name", ""))
                args = fn.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except ValueError:
                        args = {}
                self._bus.emit("chat.tool", {**base, "name": name, "status": "running"})
                rec = await self._tools.execute(name, args, ctx)
                att.tools.append(rec.to_dict())
                self._bus.emit("chat.tool", {**base, **rec.to_dict()})
                payload = rec.result if rec.status == "done" else {"erro": rec.error, "status": rec.status}
                convo.append({"role": "tool", "tool_name": name,
                              "content": json.dumps(payload, ensure_ascii=False)})

    async def _stream_step(self, base: dict[str, Any], mid: str, r: Resolved, convo: list[dict[str, Any]],
                           tools: list[dict[str, Any]] | None, att: _Attempt) -> tuple[str, list[dict]]:
        step_content: list[str] = []
        calls: list[dict[str, Any]] = []
        pending, pending_thinking = [], []
        last_emit = last_persist = time.monotonic()
        agen = self._ollama.client.chat_stream(r.model, convo, options=r.options, keep_alive=r.keep_alive,
                                               tools=tools)
        try:
            async for chunk in agen:
                if chunk.content:
                    att.content.append(chunk.content)
                    step_content.append(chunk.content)
                    pending.append(chunk.content)
                if chunk.thinking:
                    att.thinking.append(chunk.thinking)
                    pending_thinking.append(chunk.thinking)
                if chunk.tool_calls:
                    calls.extend(chunk.tool_calls)
                if chunk.done:
                    att.tokens_in = (att.tokens_in or 0) + (chunk.prompt_tokens or 0)
                    att.tokens_out = (att.tokens_out or 0) + (chunk.output_tokens or 0)
                now = time.monotonic()
                if (pending or pending_thinking) and (now - last_emit >= DELTA_INTERVAL_S or chunk.done):
                    self._emit_delta(base, pending, pending_thinking)
                    pending, pending_thinking = [], []
                    last_emit = now
                if now - last_persist >= PERSIST_INTERVAL_S:
                    self._conv.update_message(mid, content="".join(att.content))
                    last_persist = now
        finally:
            try:
                await agen.aclose()  # fecha a conexão HTTP: o Ollama para de gerar
            except Exception:  # noqa: BLE001
                pass
            if pending or pending_thinking:
                self._emit_delta(base, pending, pending_thinking)
        return "".join(step_content), calls

    def _emit_delta(self, base: dict[str, Any], content: list[str], thinking: list[str]) -> None:
        self._bus.emit("chat.delta", {**base, "content": "".join(content), "thinking": "".join(thinking)})
