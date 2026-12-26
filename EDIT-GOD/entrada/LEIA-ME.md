# entrada/ — joga os arquivos aqui

Coloca os arquivos aqui e roda **um** comando. O nome do arquivo diz o que ele é:

| Nome do arquivo | Vira | Exemplos |
| --- | --- | --- |
| contém `referencia`, `ref`, `estilo`, `style`, `original` | **referência de estilo** | `referencia_edit.mp4`, `estilo_do_editor.mov` |
| extensão de áudio (`.mp3 .wav .m4a .aac .flac .ogg`) | **música** | `musica.mp3`, `som.mp3` |
| qualquer outro vídeo | **clipe para cortar** | `arthur_1.mp4`, `john_close.mp4` |

```bash
python scripts/faz.py "Faz uma edit do Arthur Morgan com o John Marston, essa música, do mesmo jeito da referência, na parte do 'you my brother'"
```

Nada aqui é enviado para lugar nenhum: só é lido pelo ffmpeg na sua máquina.
Os arquivos de mídia desta pasta são ignorados pelo git.
