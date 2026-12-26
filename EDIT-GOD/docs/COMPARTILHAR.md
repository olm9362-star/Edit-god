# Como me mandar a edit para eu copiar o estilo

O agente roda num sandbox com **acesso de rede restrito**. Isso muda o que
funciona e o que não funciona na hora de compartilhar um vídeo.

## O que funciona

### 1. Anexar o arquivo direto na conversa (melhor opção)

Arraste o `.mp4` na janela do chat. O arquivo cai no workspace da sessão e eu
analiso com `scripts/analyze_video.py` — sem upload externo, sem link.

```bash
python scripts/analyze_video.py <arquivo_anexado>.mp4 --out workspace/refs/edit --summary
python scripts/edit_god.py profile --analyze workspace/refs/edit/analysis.json \
    --name "editor X" --dir profiles/creators
```

### 2. Um repositório no GitHub

Se preferir link, use GitHub: eu consigo clonar via `https://github.com/...`.

* repositório público (ou privado que a conta conectada enxergue);
* o vídeo **commitado no repo** (limite do GitHub: 100 MB por arquivo);
* me mande a URL e o caminho, ex.: `https://github.com/usuario/edits` →
  `referencias/edit_arthur.mp4`.

```bash
git clone --depth 1 https://github.com/usuario/edits /tmp/edits
```

## O que NÃO funciona

Testado neste sandbox (2026-12-26): só `github.com`, `api.github.com`,
`codeload.github.com`, `registry.npmjs.org`, `pypi.org` e
`files.pythonhosted.org` respondem. Todo o resto falha na conexão:

| Site | Resultado |
| --- | --- |
| YouTube / Shorts (`youtu.be`) | bloqueado |
| TikTok / Instagram / Reels | bloqueado |
| Google Drive / Dropbox | bloqueado |
| Streamable / Catbox / 0x0.st / tmpfiles / transfer.sh | bloqueado |
| *assets* de release do GitHub (`objects.githubusercontent.com`) | bloqueado |

Ou seja: link de "assistir" não serve (mesmo do GitHub Releases). Precisa ser um
**arquivo** — anexo aqui ou commitado num repo.

## Diagnóstico de link que não abre

Testado em 2026-12-26 com a conta conectada:

| URL | Resultado |
| --- | --- |
| `github.com/olm9362-star/Edit-god` | 200 — acessível |
| `github.com/olm9362-star/Edits` | 404 na página + 403 na API — não existe com esse nome, ou é privado sem autorização do app |
| `repos/olm9362-star/Editgod` | existe, mas **vazio** (sem arquivos) |

`python scripts/olhar.py <url>` responde com o motivo exato e o que fazer. Para um
repositório privado: GitHub → Settings → Applications → (app da Arena) →
Configure → Repository access → adicionar o repo. Para um repositório público sem
acesso do app: subir o arquivo num repo que o app já enxerga (ex.: `Editgod`).

## Depois que eu recebo

1. `analyze_video.py` mede cortes, duração dos planos, shake, flashes, transições,
   cor/paleta, tipografia (se houver OCR) e sincronia com o beat.
2. `edit_god.py profile --analyze …` transforma a medição em DNA do editor
   (`profiles/creators/*.json`, `verified: true` com o caminho da fonte).
3. A sua edição usa esse DNA: mesmas cadências de corte, mesmas famílias de
   transição, mesma paleta — **sem copiar frames** do vídeo (direito autoral:
   técnica é estudada, mídia não é reutilizada).
4. O relatório de qualidade compara o resultado com o alvo medido.

Se o vídeo tiver trechos com fala/canto específicos ("na parte do *you my
brother*"), mande também o segundo aproximado (`--musica-de 62`, `--frase-em 4.2`):
eu **não** identifico letra — só meço energia, beats e cortes.
