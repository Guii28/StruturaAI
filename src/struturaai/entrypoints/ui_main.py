"""Ponto de entrada do StruturaAI (interface)."""

from __future__ import annotations


def main() -> int:
    from struturaai.ui.app import main as ui_main

    return ui_main()


if __name__ == "__main__":
    raise SystemExit(main())
