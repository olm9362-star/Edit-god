# entrega/ — o que você quer compartilhar

Diferente de `entrada/` (sua caixa de entrada, ignorada pelo Git), **esta pasta
vai para o repositório**. Use para deixar o vídeo de referência e a trilha
disponíveis para outra pessoa — ou para um agente (Claude Code, Cursor) — baixar
junto com o código.

```
entrega/
  referencia.mp4      # a edit cujo estilo você quer copiar
  footage.mp4         # o material que vai ser editado
  musica.mp3          # a trilha (ex.: "Are you Lonely")
  pedido.txt          # opcional: a frase do que você quer, em português
```

Depois:

```bash
git add entrega/ && git commit -m "mídia da edit" && git push
```

Limite do GitHub: 100 MB por arquivo. Vídeo maior que isso precisa ser
compactado antes (`.mp4` H.264, ~8 Mbps já sobra para edição vertical):

```bash
python scripts/render_video.py --help   # ou qualquer compressor; a ferramenta
                                        # lê o resultado normalmente
```
