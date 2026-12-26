# Edit-god

**Ferramenta de edição de vídeo que imita o estilo de uma referência.** Você
manda uma edit que gostou (link, arquivo ou pasta), ela mede corte, flashes, cor,
transição e BPM, salva o "DNA" daquele criador e reproduz o mesmo estilo no seu
material — com uma frase em português.

O código mora em [`EDIT-GOD/`](EDIT-GOD/) — leia [`EDIT-GOD/README.md`](EDIT-GOD/README.md).

## Começar em 4 passos

```bash
git clone -b arena/661538ec-edit-god https://github.com/olm9362-star/Edit-god.git
cd Edit-god/EDIT-GOD
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/get_ffmpeg.py --check     # ffmpeg sem root, via PyPI
```

## Os dois comandos que importam

```bash
# 1) OLHAR: mede a edit de referência e salva o DNA do criador
.venv/bin/python scripts/olhar.py caminho/para/referencia.mp4 --nome meu-editor

# 2) FAZER: uma frase → edit pronta, no estilo daquela referência
.venv/bin/python scripts/faz.py "Faz uma edit rápida com clima dark do mesmo jeito \
da referência, texto 'Are you Lonely' no clímax" \
  --perfil profiles/creators/meu-editor.json --clipe meu_video.mp4 --musica are_you_lonely.mp3
```

O render sai em `workspace/sessions/<data>/`. O mesmo se faz em português natural
— a ferramenta entende "rápido", "dark", "clímax", "whip pan", "texto tal".

## Onde colocar seus arquivos

| Pasta | Para quê | Vai para o Git? |
| --- | --- | --- |
| `EDIT-GOD/entrada/` | sua caixa de entrada local (vídeo, música) | não (ignorada) |
| `EDIT-GOD/entrega/` | mídia que você **quer** compartilhar com outra pessoa/agente | sim |
| `EDIT-GOD/workspace/` | saída gerada (render, análise, timeline) | não |

## Para outro agente (Claude Code, Cursor, etc.)

O arquivo [`CLAUDE.md`](CLAUDE.md) na raiz tem o passo a passo exato — instalar,
medir, editar e as regras de honestidade (nunca inventar métrica nem BPM).

## Estado

Versão 1.0.0 · 232 testes passando (`pytest --run-render`) · 11 CLIs ·
ffmpeg instalável sem `sudo`. Limites conhecidos em
[`EDIT-GOD/docs/LIMITATIONS.md`](EDIT-GOD/docs/LIMITATIONS.md).
