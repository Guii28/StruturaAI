# Frente C: voz (Fase 9, parte de voz)

Branch `frente/voz`. Sem migração (`0010_voz.sql` não foi necessária). Sem identificação de voz e sem leitura em voz alta.

## O que faz

- Botão de microfone no campo de mensagem, com indicador de gravação (tempo e nível), limite de 2 minutos e cancelamento (botão ou Esc).
- Transcrição em português com faster-whisper, num processo separado que só existe quando há uso e é encerrado após um tempo parado (padrão: 120 s).
- O texto aparece no campo para revisão. Com "Enviar direto" ligado, é enviado na hora, desde que o campo estivesse vazio e a conversa seja a mesma. Permissões e confirmações continuam valendo.
- Página Configurações > Voz: modelo, microfone, processamento (automático, processador, placa de vídeo), envio direto e tempo ocioso.
- A gravação fica em `cache/voice` e é apagada depois do uso, do cancelamento ou na próxima abertura. O texto transcrito não vai para os logs.

## Modelo

Nada é baixado sozinho. Instalação feita pelo usuário, com confirmação:

    uv run python -m struturaai.core.voice.download small

Origem: `huggingface.co/Systran/faster-whisper-small`, cerca de 485 MB, destino `<pasta de dados>/models/`.

## Placa de vídeo e processador

Em "Automático" a GPU é tentada quando existe; se falhar (por exemplo, sem as DLLs CUDA 12 / cuDNN 9, ou com a VRAM ocupada pelo Ollama), a transcrição segue no processador. As DLLs CUDA não são instaladas pelo projeto.

## Para o integrador

Arquivos compartilhados alterados:

- `pyproject.toml`, `uv.lock`: dependência `faster-whisper>=1.2`.
- `core/app.py`: criação e registro do `VoiceService`; `await self.voice.close()` no encerramento.
- `core/settings_schema.py`: chaves `voice.*`.
- `ui/app.py`: controlador `Voice`.
- `SettingsScreen.qml`: página "Voz" no fim (índice 9 nesta branch). `tests/ui/test_interface.py` não foi alterado.
- `Composer.qml`: apenas a inclusão do `VoiceButton`.
- Novo ícone `ui/assets/icons/mic.svg`.

Contratos e pendências:

- A transcrição não passa pela `JobQueue`: é interativa e a fila pausa enquanto o chat responde. O trabalho pesado roda fora do laço do Core.
- Frente A: usar `VoiceButton { target: campo; owner: "flutuante"; onSubmitRequested: ... }`. O botão usa `Chat.currentId` para não enviar direto em outra conversa e cancela a gravação quando fica invisível.
- Fase 10 (empacotamento): `worker_command()` usa `python -m`; no executável congelado precisará de uma entrada própria.
- Testado com o modelo `small` real no processador (fala sintetizada em pt-BR transcrita sem erros, cerca de 2 s). A GPU não é usada nesta máquina: falta `cublas64_12.dll`.
- `av` limitado a `<19`: a versão 19 quebra a decodificação do faster-whisper 1.2.1.
- Não testado com microfone real.
