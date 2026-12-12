#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# Prueba una rama del escritorio en la sesión de PrOSperus que tienes abierta,
# sin instalar nada ni tocar el sistema (/usr): baja la rama a ~/.cache y
# reinicia solo la interfaz con ese código. Tus proyectos son los de siempre.
#
# Probar (desde una terminal de PrOSperus, Super+Intro):
#   curl -fsSL https://raw.githubusercontent.com/harasmeant/PrOSperus-desktop/main/scripts/probar-rama.sh | sh
# Volver a la versión instalada (o simplemente cerrar sesión o reiniciar):
#   curl -fsSL https://raw.githubusercontent.com/harasmeant/PrOSperus-desktop/main/scripts/probar-rama.sh | sh -s -- volver
# Otra rama: PROSPERUS_RAMA=nombre-de-rama antes de «sh».
# Tu copia local sin subir: scripts/probar-rama.sh local
set -eu

rama=${PROSPERUS_RAMA:-main}
dir=${XDG_CACHE_HOME:-$HOME/.cache}/prosperus-prueba
bucle=$dir/prosperus-prueba-bucle

if [ -z "${SWAYSOCK:-}" ]; then
    echo 'Ejecútalo desde una terminal dentro de la sesión de PrOSperus (Super+Intro).' >&2
    exit 1
fi

parar_interfaz() {
    # Primero los bucles que la relanzan; después la interfaz.
    pkill -f '/usr/libexec/prosperus-client' 2>/dev/null || true
    pkill -f 'prosperus-prueba-bucle' 2>/dev/null || true
    sleep .3
    pkill -f 'python3 -m prosperus --root' 2>/dev/null || true
}

if [ "${1:-}" = volver ]; then
    parar_interfaz
    swaymsg -q exec /usr/libexec/prosperus-client
    echo 'Vuelves a la versión instalada de PrOSperus.'
    exit 0
fi

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
if [ "${1:-}" = local ]; then
    # Tu copia sin subir: el código de desktop/prosperus junto a este script.
    rama=local
    src=$(cd "$(dirname "$0")/../desktop/prosperus" && pwd)
else
    echo "Bajando la rama «$rama»…"
    curl -fsSL "https://codeload.github.com/harasmeant/PrOSperus-desktop/tar.gz/refs/heads/$rama" | tar xz -C "$tmp"
    src=$(find "$tmp" -mindepth 3 -maxdepth 3 -type d -path '*/desktop/prosperus' | head -n 1)
fi
[ -n "$src" ] || { echo 'La descarga no trae desktop/prosperus.' >&2; exit 1; }

# Comprobar que arranca antes de quitarte la interfaz que funciona.
if ! PYTHONPATH="$(dirname "$src")" python3 -c 'import prosperus.shell' 2>"$tmp/error"; then
    echo 'Esa rama no carga; no cambio nada:' >&2; cat "$tmp/error" >&2; exit 1
fi

mkdir -p "$dir"
rm -rf "$dir/prosperus"
cp -R "$src" "$dir/prosperus"
cat > "$bucle" <<EOF
#!/bin/sh
# Igual que /usr/libexec/prosperus-client, pero con el código de la rama «$rama».
# Solo mientras viva el Sway que lo lanzó: si no, al reiniciarse la sesión quedaría huérfano y
# abriría un segundo escritorio en el Sway nuevo.
while swaymsg -t get_version >/dev/null 2>&1; do
    PYTHONPATH="$dir" /usr/bin/python3 -m prosperus --root "\$HOME/Proyectos" --kiosk --system-session
    echo 'PrOSperus (prueba) se ha cerrado; vuelve en tres segundos.' >&2
    sleep 3
done
EOF
chmod +x "$bucle"

echo 'Reiniciando la interfaz con la rama (guarda antes lo que tengas sin guardar)…'
sleep 2
parar_interfaz
swaymsg -q exec "$bucle"
echo "Listo: PrOSperus funciona con «$rama»."
echo 'Para volver: cierra sesión, reinicia, o ejecuta este mismo comando con «sh -s -- volver».'
