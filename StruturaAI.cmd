@echo off
rem Abre o StruturaAI (ambiente de desenvolvimento) sem janela de console.
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Preparando o ambiente pela primeira vez...
    uv sync || (echo Instale o uv: https://docs.astral.sh/uv/ & pause & exit /b 1)
)
start "" ".venv\Scripts\pythonw.exe" -m struturaai.entrypoints.ui_main
