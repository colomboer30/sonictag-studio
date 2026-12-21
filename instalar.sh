#!/usr/bin/env bash
# Instalador do SonicTag Studio para Linux (Zorin OS, Ubuntu, Debian e derivados)
set -e
cd "$(dirname "$0")"
PASTA="$(pwd)"

echo "== SonicTag Studio: instalação =="

if ! command -v python3 >/dev/null 2>&1; then
    echo "Python 3 não encontrado. Instale com: sudo apt install python3 python3-venv"
    exit 1
fi

if ! python3 -c "import venv" >/dev/null 2>&1; then
    echo "O módulo venv do Python não está instalado."
    echo "Instale com: sudo apt install python3-venv"
    exit 1
fi

echo "Criando ambiente isolado em .venv ..."
python3 -m venv .venv

echo "Instalando dependências (pode demorar alguns minutos na primeira vez) ..."
.venv/bin/pip install --upgrade pip --quiet
.venv/bin/pip install -r requirements.txt --quiet

echo "Criando atalho no menu de aplicativos ..."
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/sonictag-studio.desktop" << DESKTOP
[Desktop Entry]
Type=Application
Name=SonicTag Studio
Comment=Editor de tags de música
Exec=$PASTA/.venv/bin/python -m sonictag
Path=$PASTA
Icon=$PASTA/sonictag.svg
Terminal=false
Categories=AudioVideo;Audio;Music;
StartupWMClass=SonicTag Studio
DESKTOP
chmod +x "$HOME/.local/share/applications/sonictag-studio.desktop"

# Verificação (só aviso, sem sudo) das bibliotecas de sistema que o
# player de áudio do Qt usa. Sem elas o app abre e edita tags, mas o
# duplo clique para tocar pode falhar.
echo "Verificando tocador externo e bibliotecas de áudio/vídeo ..."
# A reprodução roda em processo externo isolado (nunca no backend
# interno do Qt, que já travou um computador inteiro em teste real).
if command -v ffplay >/dev/null 2>&1 || command -v mpv >/dev/null 2>&1 \
   || command -v vlc >/dev/null 2>&1 || command -v cvlc >/dev/null 2>&1; then
    echo "Tocador externo (ffplay/mpv/vlc): ok."
else
    echo ""
    echo "AVISO: nenhum tocador externo encontrado (ffplay, mpv ou vlc)."
    echo "Sem ele, o duplo clique para tocar não vai funcionar"
    echo "(editar tags funciona normalmente). Para instalar, rode:"
    echo "  sudo apt install ffmpeg"
    echo ""
fi
FALTANDO=""
for lib in libpulse.so.0 libasound.so.2 libEGL.so.1 libGL.so.1; do
    if ! ldconfig -p 2>/dev/null | grep -q "$lib"; then
        FALTANDO="$FALTANDO $lib"
    fi
done
if [ -n "$FALTANDO" ]; then
    echo ""
    echo "AVISO: não encontrei estas bibliotecas:$FALTANDO"
    echo "O app vai abrir e editar tags normalmente, mas tocar música"
    echo "pode não funcionar. Para corrigir, rode você mesmo:"
    echo "  sudo apt install libpulse0 libasound2t64 libegl1 libgl1"
    echo "(em Ubuntu/Zorin mais antigo, troque libasound2t64 por libasound2)"
    echo ""
else
    echo "Bibliotecas de áudio/vídeo: ok."
fi

echo ""
echo "Pronto! Procure por 'SonicTag Studio' no menu de aplicativos,"
echo "ou abra pelo terminal com:  $PASTA/.venv/bin/python -m sonictag"
