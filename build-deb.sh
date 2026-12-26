#!/usr/bin/env bash
# Gera dist/sonictag-studio_<versão>_all.deb a partir do código atual.
# Não precisa de debhelper nem de sudo: monta a árvore do pacote numa
# pasta temporária e chama o dpkg-deb. Uso: ./build-deb.sh
set -euo pipefail
cd "$(dirname "$0")"

VERSAO="$(python3 -c "from sonictag import __version__; print(__version__)")"
PACOTE="sonictag-studio_${VERSAO}_all.deb"
RAIZ="$(mktemp -d)"
trap 'rm -rf "$RAIZ"' EXIT

echo "== SonicTag Studio $VERSAO: gerando $PACOTE =="

# Código do app (sem venv: as dependências vêm dos pacotes do sistema)
install -d "$RAIZ/usr/lib/sonictag-studio/sonictag"
install -m 0644 sonictag/__init__.py sonictag/__main__.py \
    sonictag/app.py sonictag/core.py sonictag/quality.py \
    sonictag/settings.py \
    "$RAIZ/usr/lib/sonictag-studio/sonictag/"
install -m 0644 sonictag.svg "$RAIZ/usr/lib/sonictag-studio/sonictag.svg"

# Lançador, atalho do menu e ícone do tema hicolor
install -d "$RAIZ/usr/bin"
install -m 0755 debian/sonictag-studio.launcher "$RAIZ/usr/bin/sonictag-studio"
install -d "$RAIZ/usr/share/applications"
install -m 0644 debian/sonictag-studio.desktop \
    "$RAIZ/usr/share/applications/sonictag-studio.desktop"
install -d "$RAIZ/usr/share/icons/hicolor/scalable/apps"
install -m 0644 sonictag.svg \
    "$RAIZ/usr/share/icons/hicolor/scalable/apps/sonictag-studio.svg"

# Documentação e licença
install -d "$RAIZ/usr/share/doc/sonictag-studio"
install -m 0644 README.md "$RAIZ/usr/share/doc/sonictag-studio/README.md"
install -m 0644 debian/copyright "$RAIZ/usr/share/doc/sonictag-studio/copyright"
gzip -9cn debian/changelog > "$RAIZ/usr/share/doc/sonictag-studio/changelog.gz"
chmod 0644 "$RAIZ/usr/share/doc/sonictag-studio/changelog.gz"

# Metadados do pacote (a partir de debian/control, sem os campos de fonte)
install -d "$RAIZ/DEBIAN"
python3 - "$VERSAO" > "$RAIZ/DEBIAN/control" <<'PY'
import sys
versao = sys.argv[1]
campos = []
guardar = False
for linha in open("debian/control", encoding="utf-8"):
    if linha.startswith(("Section:", "Priority:", "Maintainer:", "Homepage:")):
        campos.append(linha.rstrip())
        continue
    if linha.startswith("Package:"):
        guardar = True
    if not guardar:
        continue
    if linha.startswith(("Build-Depends:", "Standards-Version:", "Source:")):
        continue
    campos.append(linha.replace("${misc:Depends}", "").rstrip())
texto = "\n".join(c for c in campos if c.strip() or c.startswith(" "))
texto = texto.replace(",\nRecommends:", "\nRecommends:")
# Insere Version/Installed-Size logo após Architecture
linhas = []
for linha in texto.splitlines():
    linhas.append(linha)
    if linha.startswith("Architecture:"):
        linhas.append(f"Version: {versao}")
print("\n".join(linhas))
PY

mkdir -p dist
dpkg-deb --root-owner-group --build "$RAIZ" "dist/$PACOTE"
echo ""
echo "Pronto: dist/$PACOTE"
echo "Instalar:  sudo apt install ./dist/$PACOTE"
echo "Desinstalar: sudo apt remove sonictag-studio"
