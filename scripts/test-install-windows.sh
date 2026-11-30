#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Prueba del instalador a disco con un disco virtual que imita el PC del trabajo:
# ESP 100 MiB con EFI/Microsoft, MSR, C: NTFS, hueco libre EN MEDIO y Recovery al final.
# Nunca toca discos reales. La VM finge la CPU del PC del trabajo (i7-10700) para probar el microcódigo.
# Uso: bash scripts/test-install-windows.sh   (antes: bash scripts/build-iso-debian.sh)
set -euo pipefail
cd "$(dirname "$0")/.."
iso=out/iso-debian/prosperus-live-x86_64.iso
dir=out/iso-debian/prueba-windows
test -f "$iso" && test -w /dev/kvm
rm -rf "$dir" && mkdir -p "$dir"
podman run --rm --network=none --security-opt label=disable -v "$PWD/$dir:/o" \
    localhost/prosperus-debian-live:dev cp /boot/vmlinuz-prosperus /boot/initramfs-prosperus.img /o/
podman run -i --rm --device /dev/kvm --cpus=2 --memory=2560m --memory-swap=2560m \
    --security-opt label=disable -v "$PWD/$dir:/o" -v "$PWD/$iso:/iso/live.iso:ro" \
    localhost/prosperus-debian-tools:dev bash -s <<'EOF'
set -euo pipefail
apt-get update -qq && apt-get install -y -qq fdisk mtools dosfstools ntfs-3g python3 >/dev/null
cd /o
fail() { echo "PRUEBA FALLIDA: $*"; exit 1; }
mib=$((1024 * 1024))

# 62 GiB: ESP 100 MiB, MSR 16 MiB, C: 10 GiB, hueco ~50 GiB, Recovery 700 MiB al final.
truncate -s 62G disco.raw
printf '%s\n' 'label: gpt' \
  'size=100MiB, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name="EFI system partition"' \
  'size=16MiB, type=E3C9E316-0B5C-4DB8-817D-F92DF00215AE, name="Microsoft reserved partition"' \
  'size=10GiB, type=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7, name="Basic data partition"' \
  'start=61GiB, size=700MiB, type=DE94BBA4-06D1-4D40-A16A-BFD50179D6AC, name="Recovery"' \
  | sfdisk -q disco.raw
sfdisk --dump disco.raw | grep '^disco' > tabla-antes.txt
off() { sfdisk --dump disco.raw | awk -F'[=, ]+' -v p="disco.raw$1" '$1 == p {print $4}'; }
# ESP con ~32 MiB ocupados, como una real de Windows.
mkfs.vfat -F 32 --offset="$(off 1)" disco.raw $((100 * 1024)) >/dev/null
esp="disco.raw@@$(( $(off 1) * 512 ))"
mmd -i "$esp" ::/EFI ::/EFI/Microsoft ::/EFI/Microsoft/Boot ::/EFI/Boot
head -c 2000000 /dev/urandom > bootmgfw.efi; head -c 30000000 /dev/urandom > relleno.bin
mcopy -i "$esp" bootmgfw.efi ::/EFI/Microsoft/Boot/bootmgfw.efi
mcopy -i "$esp" bootmgfw.efi ::/EFI/Boot/bootx64.efi
mcopy -i "$esp" relleno.bin ::/EFI/Microsoft/Boot/Fonts.bin
echo "ESP libre antes: $(minfo -i "$esp" :: | grep -i 'free' || true)"
for p in 3 4; do
    size=$(sfdisk --dump disco.raw | awk -F'[=, ]+' -v p="disco.raw$p" '$1 == p {print $6}')
    truncate -s $((size * 512)) ntfs$p.img
    mkntfs -q -F -Q -L "W$p" ntfs$p.img
    dd if=ntfs$p.img of=disco.raw bs=1M seek=$(( $(off $p) * 512 / mib )) conv=notrunc,sparse status=none
    rm ntfs$p.img
done
part_sum() { dd if=disco.raw bs=1M skip=$(( $1 * 512 / mib )) count=$(( $2 * 512 / mib )) status=none | sha256sum | cut -d' ' -f1; }
sums() { awk -F'[=, ]+' 'NR > 1 {print $4, $6}' tabla-antes.txt | while read -r s n; do part_sum "$s" "$n"; done; }
sums > sumas-antes.txt
cp /usr/share/OVMF/OVMF_VARS_4M.fd vars.fd

qemu() {
    timeout "$1" qemu-system-x86_64 -machine q35,accel=kvm -cpu "${CPU:-host}" -smp 2 -m 2048 \
        -drive if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd \
        -drive if=pflash,format=raw,file=vars.fd -device virtio-vga \
        -display none -nic none -no-reboot "${@:2}"
}

echo '== Fase 1: instalar desde la Live'
CPU=Skylake-Client,vendor=GenuineIntel,family=6,model=165,stepping=5 qemu 40m -kernel vmlinuz-prosperus -initrd initramfs-prosperus.img \
    -drive file=disco.raw,format=raw,if=virtio -cdrom /iso/live.iso -serial file:serie-1.log \
    -append 'root=live:CDLABEL=PROSPERUS_LIVE rd.live.image rd.live.overlay.overlayfs=1 rw console=tty0 console=ttyS0,115200 selinux=0 systemd.setenv=PROSPERUS_INSTALL_PASSWORD=prueba systemd.run="/usr/bin/prosperus-instalar-disco --disco /dev/vda --si" systemd.unit=kernel-command-line.target systemd.run_success_action=poweroff systemd.run_failure_action=poweroff' \
    || true
grep -a -E '==>|ERROR|Boot|Se hará|partición nueva' serie-1.log | tail -25
grep -aq 'PrOSperus instalado en' serie-1.log || fail 'la instalación no terminó (mira serie-1.log).'
echo "ESP después: $(minfo -i "$esp" :: | grep -i 'free' || true)"
mdir -/ -b -i "$esp" ::/EFI | sed 's/^/  /'
mcopy -o -i "$esp" ::/EFI/prosperus/prosperus.efi prosperus.efi
ls -l prosperus.efi

echo '== Fase 2: arrancar el sistema instalado'
CPU=Skylake-Client,vendor=GenuineIntel,family=6,model=165,stepping=5 qemu 6m -kernel prosperus.efi -drive file=disco.raw,format=raw,if=virtio \
    -serial file:serie-2.log -qmp unix:/o/qmp.sock,server=on,wait=off &
vm=$!
ok=0
for _ in $(seq 90); do
    sleep 4
    if grep -q 'PROSPERUS_READY' serie-2.log 2>/dev/null; then ok=1; break; fi
done
sleep 15
python3 - <<'PY'
import json, socket, struct, zlib
s = socket.socket(socket.AF_UNIX); s.connect('/o/qmp.sock'); f = s.makefile('rwb', buffering=0)
f.readline()
for cmd in ({'execute': 'qmp_capabilities'}, {'execute': 'screendump', 'arguments': {'filename': '/o/escritorio.ppm'}}):
    f.write(json.dumps(cmd).encode() + b'\n')
    while b'return' not in (line := f.readline()) and b'error' not in line: pass
f.write(b'{"execute": "quit"}\n')
data = open('/o/escritorio.ppm', 'rb').read()
parts = data.split(b'\n', 3); w, h = map(int, parts[1].split()); px = parts[3]
raw = b''.join(b'\0' + px[y * w * 3:(y + 1) * w * 3] for y in range(h))
chunk = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
open('/o/escritorio.png', 'wb').write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
    + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))
PY
wait "$vm" || true
[ "$ok" = 1 ] || fail 'el sistema instalado no llegó al escritorio (mira serie-2.log y escritorio.png).'

echo '== Fase 3: Windows intacto'
sfdisk --dump disco.raw | grep '^disco' > tabla-despues.txt
cat tabla-despues.txt
grep -vxF -f tabla-despues.txt tabla-antes.txt && fail 'una partición existente ha cambiado.'
sums > sumas-despues.txt
[ "$(tail -3 sumas-antes.txt)" = "$(tail -3 sumas-despues.txt)" ] || fail 'MSR, C: o Recovery han cambiado.'
for f in Microsoft/Boot/bootmgfw.efi Boot/bootx64.efi; do
    mcopy -o -i "$esp" "::/EFI/$f" despues.efi
    cmp -s bootmgfw.efi despues.efi || fail "EFI/$f ha cambiado."
done
echo 'PRUEBA SUPERADA: instala junto a «Windows», arranca y no toca nada de Windows.'
EOF
