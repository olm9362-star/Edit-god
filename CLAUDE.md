# Instruções para um agente de código (Claude Code, Cursor, Codex…)

Este repositório é uma ferramenta de edição de vídeo em Python puro + ffmpeg.
Seu trabalho, quando o usuário pedir "faz uma edit parecida com essa", é:
**medir a referência → salvar o DNA → gerar a edição**. Nessa ordem, sem pular
etapas e sem inventar número.

## 0. Instalação (uma vez, sem `sudo`)

```bash
cd EDIT-GOD
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/get_ffmpeg.py --check     # se faltar:
.venv/bin/python scripts/get_ffmpeg.py             # baixa o ffmpeg do PyPI (~165 MB)
.venv/bin/python scripts/doctor.py --selftest      # precisa terminar em PASS
```

`get_ffmpeg.py` instala em `tools/ffmpeg/bin/ffmpeg` (fora do Git). Não use
`apt-get`; não é necessário root. Se `--from github` falhar, use o padrão
(`auto`), que cai no wheel do PyPI.

## 1. Achar a mídia do usuário

Procure antes de perguntar, nesta ordem: `EDIT-GOD/entrega/`, `EDIT-GOD/entrada/`,
raiz do repo, `~/Downloads`. Vídeo de referência e trilha costumam vir em `.mp4`,
`.mov`, `.mp3`, `.wav`. Se não houver **trilha**, pergunte — não há como baixar
música daqui (as APIs de música/streaming não são alcançáveis), e BPM inventado
estraga o resultado.

## 2. Medir a referência

```bash
.venv/bin/python scripts/olhar.py "entrega/referencia.mp4" --nome <slug>
# link do GitHub também funciona (clona):
.venv/bin/python scripts/olhar.py https://github.com/usuario/repo --nome <slug>
```

Isso imprime métricas reais (cortes/s, flashes/min, paleta, transição dominante,
BPM), grava `profiles/creators/<slug>.json` e sugere o comando `faz.py`
correspondente. **Copie os números medidos** para a sua resposta; nunca estime.

## 3. Fazer a edição

```bash
.venv/bin/python scripts/faz.py "<frase em português do usuário>" \
  --perfil profiles/creators/<slug>.json \
  --clipe entrega/footage.mp4 --musica entrega/musica.mp3 \
  --frase "texto na tela" --personagem "Fulano"
```

Saída em `workspace/sessions/<timestamp>-faz/` (`timeline.json`, `render.mp4`).
Para só planejar, acrescente `--plano`.

## 4. Regras de honestidade (não negociáveis)

- Nunca invente métrica, BPM, offset de batida, nome de artista ou letra.
- Se algo for impossível (música ausente, ffmpeg ausente, vídeo ilegível),
  diga o motivo exato e o que fazer — não simule sucesso.
- Só relate um render como pronto se o arquivo existir e `ffprobe`/`doctor.py`
  confirmar duração > 0.
- Letra cantada **não** é detectada. Texto na tela vem de `--frase` ou do próprio
  usuário.

## 5. Testes, se você mexer no código

```bash
.venv/bin/python -m pytest tests -q              # rápido
.venv/bin/python -m pytest tests -q --run-render # inclui render real
```

## Mapa rápido

- `core/` — 22 módulos (análise, timeline, render, NLU em pt-BR, perfis).
- `scripts/` — 11 CLIs; `faz.py` (uma frase), `olhar.py` (medir referência),
  `edit_god.py` (hub), `doctor.py` (diagnóstico).
- `config/` — presets de efeito, grades de cor, settings.
- `modules/` + `profiles/` — documentação dos módulos e DNAs salvos.
