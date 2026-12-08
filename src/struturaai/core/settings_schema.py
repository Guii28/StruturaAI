"""Configurações conhecidas, com valores padrão e validação.

Toda configuração gravada passa por aqui: chaves desconhecidas e valores inválidos são recusados.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from struturaai.shared.hotkeys import DEFAULT_HOTKEY, parse_hotkey


class AppSettings(BaseModel):
    # Geral
    general_user_name: str = Field("", max_length=80)
    # Aparência
    ui_theme: Literal["system", "light", "dark"] = "system"
    ui_sidebar_collapsed: bool = False
    # Ollama
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_default_model: str = ""
    ollama_temperature: float = Field(0.7, ge=0.0, le=2.0)
    ollama_top_p: float = Field(0.9, ge=0.0, le=1.0)
    ollama_num_ctx: int = Field(8192, ge=512, le=262144)
    ollama_keep_alive_minutes: int = Field(5, ge=0, le=1440)
    ollama_request_timeout_s: int = Field(300, ge=10, le=3600)
    # Assistente
    chat_system_prompt: str = Field(
        "Você é o StruturaAI, um assistente pessoal local. Responda em português do Brasil, "
        "de forma clara e objetiva.",
        max_length=8000,
    )
    # Gerenciador de Inteligência
    ai_fallback_model: str = ""               # reserva geral, usada quando o modelo de uma função falha
    ai_auto_routing: bool = True              # escolher a função pela intenção da mensagem
    ai_router_min_confidence: float = Field(0.5, ge=0.0, le=1.0)
    ai_tools_enabled: bool = True             # permitir que a IA use as ferramentas internas
    # Memória
    memory_auto_extract: bool = True           # aprender automaticamente com as mensagens do usuário
    memory_min_confidence: float = Field(0.6, ge=0.0, le=1.0)
    memory_use_in_chat: bool = True            # consultar a memória antes de responder
    memory_context_items: int = Field(6, ge=1, le=20)
    memory_semantic_threshold: float = Field(0.5, ge=0.0, le=1.0)
    memory_embedding_model: str = ""           # vazio = primeiro modelo de embeddings instalado
    # Voz
    voice_model: Literal["base", "small", "medium"] = "small"
    voice_device: Literal["auto", "cpu", "cuda"] = "auto"
    voice_auto_send: bool = False              # enviar a transcrição sem revisão
    voice_input_device: str = Field("", max_length=300)   # vazio = microfone padrão do Windows
    voice_idle_unload_s: int = Field(120, ge=5, le=3600)  # libera a memória após esse tempo parado
    # Assistente de desktop (janela flutuante, atalho global, bandeja)
    assistant_hotkey_enabled: bool = True
    assistant_hotkey: str = Field(DEFAULT_HOTKEY, max_length=40)
    assistant_close_to_tray: bool = True        # fechar o painel mantém o assistente na bandeja
    assistant_remember_position: bool = True
    assistant_window_position: str = Field("", pattern=r"^(-?\d{1,6},-?\d{1,6})?$")  # "x,y"; vazio = topo
    # Tarefas e calendário
    tasks_remind_timed: bool = True            # tarefa com horário ganha lembrete na hora
    calendar_default_view: Literal["day", "week", "month", "agenda"] = "week"
    calendar_default_reminder_minutes: int = Field(15, ge=-1, le=40320)   # -1 = sem lembrete
    calendar_notifications: bool = True        # notificações do Windows nos lembretes
    calendar_google_client_id: str = Field("", max_length=200)
    calendar_sync_minutes: int = Field(10, ge=0, le=1440)                  # 0 = só manual
    # Documentos
    documents_use_in_chat: bool = True         # consultar os arquivos quando o pedido for sobre eles
    documents_context_chunks: int = Field(5, ge=1, le=12)
    documents_max_file_mb: int = Field(50, ge=1, le=500)
    documents_rescan_minutes: int = Field(30, ge=0, le=1440)   # 0 = só quando pedir
    # Pesquisa na internet
    research_enabled: bool = False
    research_provider: str = Field("duckduckgo", max_length=40)
    research_max_results: int = Field(5, ge=1, le=10)
    # Atualizações
    update_manifest_url: str = Field("", max_length=500)   # vazio = não verifica; só https (ou file:// em testes)
    update_check_on_start: bool = True
    # Backup
    backup_auto_enabled: bool = True
    backup_auto_keep: int = Field(7, ge=1, le=90)

    @field_validator("assistant_hotkey")
    @classmethod
    def _hotkey(cls, v: str) -> str:
        return parse_hotkey(v).text

    @field_validator("update_manifest_url")
    @classmethod
    def _update_url(cls, v: str) -> str:
        v = v.strip()
        if v and not (v.startswith("https://") or v.startswith("file://")):
            raise ValueError("o endereço das atualizações deve começar com https://")
        return v

    @field_validator("ollama_base_url")
    @classmethod
    def _url(cls, v: str) -> str:
        v = v.strip().rstrip("/")
        if not (v.startswith("http://") or v.startswith("https://")):
            raise ValueError("o endereço deve começar com http:// ou https://")
        return v


# chave pública (com ponto) <-> campo do modelo
def key_to_field(key: str) -> str:
    return key.replace(".", "_")


def field_to_key(field: str) -> str:
    prefix, _, rest = field.partition("_")
    return f"{prefix}.{rest}"


KNOWN_KEYS = {field_to_key(f) for f in AppSettings.model_fields}


def validate_value(key: str, value: Any) -> Any:
    if key not in KNOWN_KEYS:
        raise KeyError(key)
    field = key_to_field(key)
    data = AppSettings().model_dump()
    data[field] = value
    try:
        return AppSettings.model_validate(data).model_dump()[field]
    except ValidationError as exc:
        msg = exc.errors()[0].get("msg", "valor inválido")
        raise ValueError(msg) from exc


def defaults() -> dict[str, Any]:
    return {field_to_key(k): v for k, v in AppSettings().model_dump().items()}
