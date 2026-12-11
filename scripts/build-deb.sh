#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Paquete prosperus-desktop (.deb) con lo que hay en git en HEAD: el escritorio (desktop/prosperus)
# y image/rootfs, menos lo propio del USB Live o de cada equipo. Lo publica scripts/publicar-apt.sh.
# Uso: scripts/build-deb.sh [CARPETA_DE_SALIDA]   (por defecto out/deb)
set -euo pipefail
cd "$(dirname "$0")/.."
out=${1:-out/deb}
[ -z "$(git status --porcelain desktop/prosperus image/rootfs)" ] \
    || { echo 'Hay cambios sin commit en desktop/prosperus o image/rootfs: haz commit antes.'; exit 1; }

# Versión: la de VERSION + fecha del commit, para que cada commit publicado sea mayor que el anterior.
version="$(cat VERSION)+$(TZ=UTC git log -1 --format=%cd --date=format-local:%Y%m%d%H%M).g$(git rev-parse --short=7 HEAD)"
stage=$(mktemp -d); trap 'rm -rf "$stage"' EXIT
pkg=$stage/pkg

# Solo lo versionado (git archive): nada de fondos ni sonidos con derechos sin aclarar.
mkdir -p "$pkg/usr/lib/prosperus"
git archive HEAD desktop/prosperus | tar -x -C "$stage"
mv "$stage/desktop/prosperus" "$pkg/usr/lib/prosperus/prosperus"
git archive HEAD image/rootfs | tar -x -C "$stage"
# Fuera: lo que escribe el instalador en cada equipo, lo solo del USB Live y lo que es de otro paquete.
for f in etc/fstab etc/hostname etc/locale.conf etc/vconsole.conf etc/sudoers.d etc/prosperus-vm \
         etc/polkit-1/rules.d/49-prosperus-vm.rules etc/systemd/system/prosperus-persistence.service \
         etc/greetd/config.toml etc/xdg/user-dirs.conf; do
    rm -rf "${stage:?}/image/rootfs/$f"
done
cp -a "$stage/image/rootfs/." "$pkg/"
install -Dm644 LICENSE "$pkg/usr/share/doc/prosperus-desktop/copyright"
git rev-parse HEAD > "$pkg/usr/share/prosperus/commit"  # Actualizar lo compara con lo publicado
chmod 0755 "$pkg"/usr/bin/prosperus* "$pkg"/usr/libexec/prosperus* "$pkg"/etc/kernel/post*.d/*

mkdir -p "$pkg/DEBIAN"
# shortcut: lo de /etc no va como conffiles; se sobrescribe al actualizar, como hacía prosperus-actualizar
# (si no, dpkg pregunta por cada uno en los equipos que ya lo tienen de la ISO). Los ajustes de cada
# usuario van en ~/.config. Pasar a conffiles si algún día se quiere respetar lo editado a mano en /etc.
cat > "$pkg/DEBIAN/control" <<EOF
Package: prosperus-desktop
Version: $version
Architecture: all
Maintainer: PrOSperus <https://github.com/harasmeant/PrOSperus-desktop>
Depends: python3, python3-pyside6.qtcore, python3-pyside6.qtgui, python3-pyside6.qtwidgets, python3-gi, sway, dracut, systemd-ukify, efibootmgr, cpio
Section: x11
Priority: optional
Homepage: https://github.com/harasmeant/PrOSperus-desktop
Description: Escritorio PrOSperus
 El escritorio por proyectos de PrOSperus sobre Sway, sus programas y los ganchos
 que rehacen la imagen de arranque al actualizar el núcleo.
EOF
cat > "$pkg/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
[ "$1" = configure ] || exit 0
python3 -m compileall -q /usr/lib/prosperus/prosperus >/dev/null || true
command -v dconf >/dev/null && dconf update || true
udevadm control --reload 2>/dev/null || true
/usr/libexec/prosperus-uki preparar || true  # el hold lo suelta Actualizar: aquí dpkg tiene el bloqueo
EOF
cat > "$pkg/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
[ "$1" = remove ] || [ "$1" = purge ] || exit 0
find /usr/lib/prosperus -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
EOF
chmod 0755 "$pkg/DEBIAN/postinst" "$pkg/DEBIAN/postrm"

mkdir -p "$out"
dpkg-deb --root-owner-group -Zxz --build "$pkg" "$out/prosperus-desktop_${version}_all.deb" >/dev/null
echo "$out/prosperus-desktop_${version}_all.deb"
