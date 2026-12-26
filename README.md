# SonicTag Studio

Versão 1.1.0.

Editor de tags de música para Linux, inspirado no TagScanner: organize sua
biblioteca, edite tags em lote, renomeie arquivos com máscaras, busque capa
e informações no MusicBrainz e ouça as faixas sem sair do app.

Formatos: MP3, FLAC, OGG, Opus, M4A/MP4, WAV e WMA.

## Instalação pelo pacote .deb (recomendado no Zorin OS / Ubuntu / Debian)

Baixe o arquivo `sonictag-studio_1.1.0_all.deb` (na página de releases do
projeto) e instale com dois cliques, ou pelo terminal:

```bash
sudo apt install ./sonictag-studio_1.1.0_all.deb
```

O `apt` baixa sozinho as dependências (Python, PyQt6, mutagen, Pillow,
requests e o ffmpeg para tocar música). Depois é só procurar
**SonicTag Studio** no menu de aplicativos.

Para **atualizar**, baixe o `.deb` da versão nova e rode o mesmo comando
por cima — suas configurações e o tema escolhido são mantidos. Para
**desinstalar**: `sudo apt remove sonictag-studio`.

Quem quiser gerar o `.deb` a partir do código-fonte roda `./build-deb.sh`
na pasta do projeto; o pacote sai em `dist/`.

## Instalação alternativa pelo zip (sem instalar no sistema)

1. Extraia o arquivo `sonictag-studio.zip` numa pasta qualquer
   (por exemplo, `~/sonictag-studio`).
2. Abra um terminal nessa pasta e rode:

   ```bash
   ./instalar.sh
   ```

3. Pronto: procure **SonicTag Studio** no menu de aplicativos.

O instalador cria um ambiente isolado (`.venv`) dentro da própria pasta —
nada é instalado no sistema inteiro, e para desinstalar basta apagar a pasta
e o atalho em `~/.local/share/applications/sonictag-studio.desktop`.

Requisitos: Python 3.10 ou mais novo (já vem no Zorin OS). Se o instalador
reclamar do módulo `venv`, rode `sudo apt install python3-venv` e tente de novo.

## Antes de mexer no seu acervo: teste com uma cópia

Na primeira vez, copie uma pasta de músicas para uma pasta de teste e
experimente nela. Confira se as tags, capas e renomeações ficaram do seu
jeito. Só depois use no acervo de verdade. (O app salva de forma segura —
escreve numa cópia temporária e só substitui o arquivo se der tudo certo —
mas testar antes é sempre melhor.)

## Como usar

- **Abrir pasta** (Ctrl+O): carrega a pasta e as subpastas sem travar a tela.
- **Editar na tabela**: clique duas vezes numa célula para editar. Selecione
  várias faixas com Ctrl ou Shift e edite pelo painel da direita — quando os
  valores são diferentes, aparece `<vários>`.
- **Tocar**: duplo clique numa faixa toca; o mini player embaixo tem
  anterior/próxima e barra de progresso.
- **Tema claro/escuro**: no canto inferior direito, o seletor **Tema**
  vem em **Automático** (acompanha o tema do sistema) e pode ser forçado
  para **Claro** ou **Escuro**; a escolha fica lembrada. Os ícones são
  desenhados pelo próprio app e mudam de cor com o tema e ao passar o
  mouse.
- **Ordem manual**: botões Subir / Descer, ou clique no cabeçalho de uma
  coluna para ordenar por ela.
- **Auto-numerar**: numera 1, 2, 3… na ordem da tabela (selecione tudo
  com Ctrl+A, ou só o trecho que quiser).
- **Tags do nome**: gera tags a partir do nome do arquivo com máscaras
  como `%track% - %artist% - %title%`.
- **Renomear**: renomeia os arquivos a partir das tags, mostrando a prévia
  e avisando colisões antes de fazer qualquer coisa. **F2** renomeia um
  arquivo só, dentro do app.
- **Editor de tags em abas**: **Básico** (título, artista, álbum, ano,
  faixa, gênero, compositor, avaliação em estrelas, letra), **Avançado**
  (ISRC, BPM, tonalidade, agrupamento, humor, gravadora, catálogo, código
  de barras, tipo/país de lançamento, data original, nomes de ordenação,
  IDs do MusicBrainz, ReplayGain, idioma, arranjador, produtor, letrista,
  maestro, editora, copyright, codificador, subtítulo e letra
  sincronizada em LRC) e **Ano Letivo** (código da coletânea,
  trimestre/período e medalhas do Prêmio Legítimo, gravados dentro
  do arquivo).
  O mapeamento segue as convenções do MusicBrainz Picard e do Rufin:
  as estrelas são gravadas como `FMPS_RATING`/`POPM` (o Rufin lê de
  volta), valores múltiplos se separam com `;` e viram valores múltiplos
  de verdade, e ao salvar só os campos alterados são reescritos — tags
  de outros programas nunca são apagadas.
- **Capa**: adicionar, extrair, remover e redimensionar pelo painel direito.
- **Utilitários**: MAIÚSCULAS/minúsculas/Título, localizar e substituir,
  e corrigir acentos quebrados (mojibake, tipo "MÃºsica").
- **MusicBrainz**: busca artista/álbum/ano e capa na internet, mostrando
  os resultados para você conferir antes de aplicar. A busca tenta do mais
  exato ao mais relaxado (sem o álbum, título sem "feat.", sem aspas e,
  por fim, o álbum inteiro por artista+álbum); com várias faixas
  selecionadas, ela prioriza o álbum inteiro e casa os títulos faixa a
  faixa. Se nada aparecer, pode ser que o álbum — comum em lançamentos
  recentes — ainda não esteja cadastrado no MusicBrainz; confira a grafia
  nos campos da janela e busque de novo, ou tente só artista+álbum.
- **Verificar qualidade** (Ctrl+Shift+Q): confere as faixas selecionadas
  (ou todas) antes de entrarem no acervo — por exemplo, músicas vindas de
  amigos. Para cada arquivo, um selo **aprovado / suspeito / reprovado**,
  com os motivos: falso FLAC ou falso 320 (análise do corte de frequências
  altas: conversor que regrava fonte já comprimida não cria qualidade, mas
  deixa essa assinatura), formato/bitrate reais, volume estourado
  (clipping), silêncio ou corte nas pontas, tags com propaganda de site,
  capa com resolução baixa e duplicatas na pasta. A análise roda em
  segundo plano, sem travar a tela, e usa o `ffmpeg` para decodificar —
  sem ele, o app avisa e confere só formato e tags. O selo é uma
  estimativa pela assinatura do áudio; quem decide é você.
- **Configurações** (Ctrl+,): tema (automático/claro/escuro), versão ID3
  padrão ao salvar, pasta inicial e lembrar a última pasta, player externo
  preferido (ffplay/mpv/VLC), rigor e limiares do verificador, mostrar ou
  ocultar a aba Ano Letivo, idioma (português por enquanto) e informações
  sobre o app. Tudo fica salvo e é aplicado na hora.
- **Ferramentas**: tags a partir do nome do arquivo, auto-numeração,
  utilitários de texto (caixa, localizar/substituir, corrigir acentos),
  exportar playlist `.m3u8`/planilha `.csv` e a versão ID3 ao salvar.
  A barra de cima só mostra os botões essenciais, para Qualidade e
  Config. ficarem sempre visíveis, mesmo em janela estreita.
- **Salvar** (Ctrl+S): grava as alterações nos arquivos. **Desfazer**
  (Ctrl+Z) e **Refazer** (Ctrl+Y) funcionam para as edições. Se fechar com
  alterações pendentes, o app pergunta antes.
- **ID3 v2.3/v2.4**: em Ferramentas (ou nas Configurações) você escolhe a versão
  das tags MP3/WAV. A v2.3 é a mais compatível (carros, aparelhos antigos);
  a v2.4 é a que o Rufin grava e a que guarda valores múltiplos de verdade
  (vários artistas/gêneros separados por `;`).

## A aba "Ano Letivo" é o projeto pessoal do criador (e opcional)

Os campos da aba **Ano Letivo** do editor — código da coletânea,
trimestre/período e medalhas do Prêmio Legítimo — são do **Ano
Letivo**, o projeto pessoal do criador do SonicTag: desde 2007
(código AL) ele monta coletâneas trimestrais das músicas que ouviu,
classifica cada uma de 1 a 5 estrelas e faz o **Prêmio Legítimo** de
fim de ano com as de 5 estrelas (por exemplo, Prêmio Legítimo
2026). Esses campos ficam gravados
dentro do arquivo de música (tags customizadas do SonicTag), viajam com
ele para qualquer computador e não atrapalham nenhum outro programa —
quem não conhece os campos simplesmente os ignora, e o SonicTag nunca
apaga tags de outros programas ao salvar.

Se você só quer um editor de tags comum, pode ocultar a aba em
**Configurações → Mostrar a aba Ano Letivo**. Ocultar não apaga nada dos
arquivos; é só a aba que some da tela.

## Solução de problemas

**A janela abriu grande demais / atrás da barra de tarefas?**
A janela inicial é de no máximo 1100x700 e sempre dentro da área útil
da tela; o tamanho e a posição que você deixar ao fechar são lembrados
na próxima abertura (sempre ajustados à tela atual). O painel do
editor de tags rola com a rodinha do mouse se a janela estiver baixa.

**Duplo clique não toca / aparece "Não consegui tocar"?**
A reprodução roda num **processo externo isolado** (ffplay, mpv ou vlc,
o que estiver instalado) — de propósito: o backend de áudio interno do
Qt travou um computador inteiro num teste real, então o SonicTag não o
usa. Se o tocador externo travar, trava só ele; o app continua de pé.

Se nenhum tocador externo estiver instalado, o app avisa na barra de
status. Para instalar (recomendado: o `ffmpeg`, que traz o `ffplay`):

```bash
sudo apt install ffmpeg
# alternativas: sudo apt install mpv   ou   sudo apt install vlc
```

Se o tocador existe mas nenhuma música sai som, podem faltar as
bibliotecas de áudio do sistema:

```bash
sudo apt install libpulse0 libasound2t64 libegl1 libgl1
```

(Em versões mais antigas do Ubuntu/Zorin, o pacote de som pode se chamar
`libasound2` em vez de `libasound2t64`.) O `instalar.sh` verifica o
tocador externo e essas bibliotecas, e avisa se faltar algo — ele nunca
usa `sudo` sozinho. Mesmo sem som, o restante do app (tags, capas,
renomear) funciona normalmente.

## Para desenvolvedores

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt pytest
.venv/bin/python -m pytest tests/ -q   # precisa do ffmpeg para gerar os áudios de teste
.venv/bin/python -m sonictag
```

Estrutura: `sonictag/core.py` (tags, máscaras, renomeação, exportação,
MusicBrainz), `sonictag/quality.py` (verificador de qualidade) e
`sonictag/settings.py` (configurações) — todos sem interface — e
`sonictag/app.py` (interface PyQt6).

## Licença

MIT — use, copie, modifique e distribua à vontade. Veja o arquivo `LICENSE`.
