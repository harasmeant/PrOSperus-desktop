#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Publica HEAD como paquete prosperus-desktop en el repositorio apt firmado de GitHub Pages
# (rama gh-pages, carpeta apt/): https://harasmeant.github.io/PrOSperus-desktop/apt
# Los equipos lo reciben con Actualizar (apt). Se guardan las últimas KEEP versiones para poder volver atrás.
# Firma con la clave cuya parte pública va en image/rootfs/usr/share/keyrings (la privada solo en este equipo).
# Uso: scripts/publicar-apt.sh
set -euo pipefail
cd "$(dirname "$0")/.."
KEEP=3
KEYRING=image/rootfs/usr/share/keyrings/prosperus-archive-keyring.gpg
key=$(gpg --show-keys --with-colons "$KEYRING" | awk -F: '/^fpr/ {print $10; exit}')
gpg --list-secret-keys "$key" >/dev/null 2>&1 || { echo "Falta la clave privada $key en este equipo."; exit 1; }
git fetch -q origin main
git merge-base --is-ancestor HEAD origin/main || { echo 'Haz push de HEAD a main antes de publicar (Actualizar enseña sus commits).'; exit 1; }

deb=$(scripts/build-deb.sh out/deb | tail -1)
site=out/gh-pages
git worktree prune
if [ ! -d "$site" ]; then
    if git ls-remote --exit-code --heads origin gh-pages >/dev/null; then
        git fetch -q origin gh-pages && git worktree add -q "$site" -B gh-pages origin/gh-pages
    else
        git worktree add -q --detach "$site" && git -C "$site" checkout -q --orphan gh-pages && git -C "$site" rm -rqf .
    fi
fi
git -C "$site" pull -q --ff-only origin gh-pages 2>/dev/null || true
mkdir -p "$site/apt"
touch "$site/.nojekyll"  # que Pages sirva los archivos tal cual
cp "$deb" "$site/apt/"
# shortcut: se ordena por nombre (sort -V), que coincide con el orden de dpkg para VERSION+fecha.commit
ls "$site"/apt/prosperus-desktop_*.deb | sort -V | head -n -"$KEEP" | xargs -r rm -f

(
    cd "$site/apt"
    dpkg-scanpackages --multiversion . /dev/null 2>/dev/null > Packages
    gzip -9kf Packages
    {
        echo 'Origin: PrOSperus'
        echo 'Label: PrOSperus'
        echo 'Architectures: all amd64'
        echo "Date: $(LC_ALL=C date -Ru)"
        echo 'SHA256:'
        for f in Packages Packages.gz; do printf ' %s %s %s\n' "$(sha256sum < "$f" | cut -d' ' -f1)" "$(stat -c %s "$f")" "$f"; done
    } > Release
    rm -f InRelease Release.gpg
    gpg -q --batch --yes -u "$key" --clearsign -o InRelease Release
    gpg -q --batch --yes -u "$key" -abs -o Release.gpg Release
)
git rev-parse HEAD > "$site/apt/commit"  # Actualizar compara con esto para enseñar las novedades

git -C "$site" add -A
git -C "$site" commit -q -m "apt: $(basename "$deb")"
git -C "$site" push -q -u origin gh-pages
echo "Publicado: $(basename "$deb")"
echo 'GitHub Pages tarda un par de minutos en servirlo.'
