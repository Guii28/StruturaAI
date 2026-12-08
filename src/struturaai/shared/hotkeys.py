"""Leitura e escrita de atalhos de teclado ("Ctrl+Alt+Space").

Sem dependência de Qt nem do Windows: é usado pela validação das configurações (Core)
e pelo registro do atalho global (interface). Os códigos são os da API do Windows.
"""

from __future__ import annotations

from dataclasses import dataclass

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008

DEFAULT_HOTKEY = "Ctrl+Alt+Space"

_MODIFIERS = (("Ctrl", MOD_CONTROL), ("Alt", MOD_ALT), ("Shift", MOD_SHIFT), ("Win", MOD_WIN))
_MODIFIER_ALIASES = {"ctrl": "Ctrl", "control": "Ctrl", "alt": "Alt", "shift": "Shift", "win": "Win",
                     "meta": "Win"}
_NAMED_KEYS = {
    "Space": 0x20, "PageUp": 0x21, "PageDown": 0x22, "End": 0x23, "Home": 0x24, "Left": 0x25, "Up": 0x26,
    "Right": 0x27, "Down": 0x28, "Insert": 0x2D, "Delete": 0x2E, "Enter": 0x0D, "Tab": 0x09,
}
_KEYS = {
    **_NAMED_KEYS,
    **{chr(c): c for c in range(ord("A"), ord("Z") + 1)},
    **{str(d): ord(str(d)) for d in range(10)},
    **{f"F{n}": 0x6F + n for n in range(1, 25)},
}
_KEY_ALIASES = {**{k.lower(): k for k in _KEYS}, "espaço": "Space", "espaco": "Space", "return": "Enter",
                "ins": "Insert", "del": "Delete", "pgup": "PageUp", "pgdown": "PageDown"}
_LABELS = {"Space": "Espaço", "Left": "Seta esquerda", "Right": "Seta direita", "Up": "Seta acima",
           "Down": "Seta abaixo", "PageUp": "Page Up", "PageDown": "Page Down"}


@dataclass(frozen=True)
class Hotkey:
    modifiers: int
    vk: int
    key: str

    def parts(self) -> list[str]:
        return [name for name, bit in _MODIFIERS if self.modifiers & bit] + [self.key]

    @property
    def text(self) -> str:
        """Forma guardada nas configurações."""
        return "+".join(self.parts())

    @property
    def label(self) -> str:
        """Forma mostrada ao usuário."""
        return "+".join(_LABELS.get(p, p) for p in self.parts())


def parse_hotkey(text: str) -> Hotkey:
    modifiers, key = 0, ""
    for raw in str(text).split("+"):
        part = raw.strip().lower()
        if part in _MODIFIER_ALIASES:
            modifiers |= dict(_MODIFIERS)[_MODIFIER_ALIASES[part]]
        elif part in _KEY_ALIASES and not key:
            key = _KEY_ALIASES[part]
        else:
            raise ValueError(f"atalho inválido: {text!r}")
    if not key:
        raise ValueError("o atalho precisa de uma tecla além de Ctrl, Alt, Shift ou Win")
    function_key = key.startswith("F") and len(key) > 1
    if not function_key and not modifiers & (MOD_CONTROL | MOD_ALT | MOD_WIN):
        raise ValueError("use Ctrl, Alt ou Win junto com a tecla, para não atrapalhar a digitação")
    return Hotkey(modifiers, _KEYS[key], key)


def key_name_from_vk(vk: int) -> str:
    return next((name for name, code in _KEYS.items() if code == vk), "")
