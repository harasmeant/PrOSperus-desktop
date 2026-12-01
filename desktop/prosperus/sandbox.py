# SPDX-License-Identifier: GPL-3.0-only
"""Sandbox por carpeta: cada programa con permiso ve solo su carpeta raíz y lo que hay debajo.

Los permisos viven fuera de ~/Proyectos (permisos.json), donde ningún programa aislado llega,
para que nadie pueda ampliarse el suyo. La configuración del programa va en <raíz>/.prosperus/<id>,
que hace de $HOME dentro del sandbox. Uso a mano: «python3 -m prosperus.sandbox dar <app> <carpeta> [red]».
"""
import json
import os
import shlex
import sys
from pathlib import Path

PERMISOS = Path.home() / '.local/share/prosperus/permisos.json'


def load(path=PERMISOS):
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def save(permisos, path=PERMISOS):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(permisos, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)


def _valid(perm):
    return isinstance(perm, dict) and isinstance(perm.get('app'), str) and isinstance(perm.get('raiz'), str)


def has_permissions(permisos, app_id):
    """¿El programa tiene algún permiso? Sin ninguno se lanza como antes (transición)."""
    return any(_valid(p) and p['app'] == app_id for p in permisos)


AUTO = 'auto'  # raíz «automática»: el proyecto donde se abre (visores de PDF, imágenes...)


# Borrador de qwen2.5-coder:3b; no servía (no miraba si folder está dentro de projects), reescrita.
def auto_root(folder, projects, home, permisos_file=PERMISOS):
    """Raíz de un programa automático abierto desde folder: su proyecto, o la propia carpeta si
    está fuera de Proyectos. None si vería demasiado (Proyectos, la carpeta personal o más arriba)
    o el archivo de permisos (podría ampliarse el suyo)."""
    if projects in folder.parents:
        return projects / folder.relative_to(projects).parts[0]
    if folder in (projects, home) or folder in home.parents or folder in Path(permisos_file).parents:
        return None
    return folder


# Borrador de qwen2.5-coder:7b; corregido para que gane la raíz más interior.
def permission_for(permisos, app_id, folder, projects=None, home=None):
    """El permiso de app_id cuya raíz contiene folder; con varios, el de la raíz más interior.
    Si no hay ninguno pero el programa es automático, el de su proyecto (ver auto_root)."""
    folder = Path(folder)
    mine = [p for p in permisos if _valid(p) and p['app'] == app_id]
    matches = [p for p in mine if p['raiz'] != AUTO
               and (Path(p['raiz']) == folder or Path(p['raiz']) in folder.parents)]
    best = max(matches, key=lambda p: len(Path(p['raiz']).parts), default=None)
    auto = next((p for p in mine if p['raiz'] == AUTO), None)
    if best or not auto:
        return best
    home = home or Path.home()
    root = auto_root(folder, projects or home / 'Proyectos', home)
    return {**auto, 'raiz': str(root)} if root else None


# Borrador de qwen2.5-coder:7b; simplificado.
def expand_exec(command, files):
    """Exec de un .desktop → argumentos, con %f/%F/%u/%U sustituidos por los archivos."""
    args = []
    for arg in shlex.split(command):
        if arg in ('%f', '%u'):
            args += files[:1]
        elif arg in ('%F', '%U'):
            args += files
        elif arg not in ('%i', '%c', '%k'):
            for code in ('%d', '%D', '%n', '%N', '%v', '%m'):
                arg = arg.replace(code, '')
            args.append(arg.replace('%%', '%'))
    return args


def config_home(perm):
    return str(Path(perm['raiz']) / '.prosperus' / perm['app'].removesuffix('.desktop'))


def bwrap_argv(perm, command, folder, env, root_links=('bin', 'lib', 'lib64', 'sbin')):
    """Orden de bwrap: el sistema en solo lectura, la raíz con permiso y nada más de la carpeta personal."""
    root, home = perm['raiz'], config_home(perm)
    runtime = env.get('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')
    argv = ['bwrap', '--die-with-parent', '--new-session', '--unshare-all']
    if perm.get('red'):
        argv += ['--share-net', '--ro-bind-try', '/run/systemd/resolve', '/run/systemd/resolve',
                 '--ro-bind-try', '/run/NetworkManager', '/run/NetworkManager']
    argv += ['--ro-bind', '/usr', '/usr', '--ro-bind', '/etc', '/etc']
    for name in root_links:  # Debian: /bin, /lib… son enlaces a /usr
        link = Path('/' + name)
        if link.is_symlink():
            argv += ['--symlink', os.readlink(link), '/' + name]
        elif link.exists():
            argv += ['--ro-bind', str(link), '/' + name]
    argv += ['--proc', '/proc', '--dev', '/dev', '--dev-bind-try', '/dev/dri', '/dev/dri']
    for name in ('block', 'bus', 'class', 'dev', 'devices'):  # la GPU (Mesa) mira aquí
        argv += ['--ro-bind-try', f'/sys/{name}', f'/sys/{name}']
    # /home y /run vacíos: ni los demás proyectos ni /run/media (USB) existen dentro.
    argv += ['--tmpfs', '/tmp', '--tmpfs', '/home', '--dir', runtime, '--chmod', '0700', runtime]
    wayland = env.get('WAYLAND_DISPLAY', 'wayland-0')
    wayland = wayland if wayland.startswith('/') else f'{runtime}/{wayland}'
    argv += ['--ro-bind', wayland, wayland]
    for socket in ('pipewire-0', 'pulse/native'):
        argv += ['--ro-bind-try', f'{runtime}/{socket}', f'{runtime}/{socket}']
    # shortcut: sin X11 (Xwayland deja espiar las demás ventanas); añadir 'x11' al permiso si hace falta.
    if perm.get('x11') and env.get('DISPLAY'):
        argv += ['--ro-bind', '/tmp/.X11-unix', '/tmp/.X11-unix', '--setenv', 'DISPLAY', env['DISPLAY']]
    else:
        argv += ['--unsetenv', 'DISPLAY']
    for device in perm.get('dispositivos') or []:
        if isinstance(device, str) and device.startswith('/dev/') and '..' not in device:
            argv += ['--dev-bind-try', device, device]
    argv += ['--bind', root, root, '--setenv', 'HOME', home, '--chdir', str(folder),
             # shortcut: sin bus de sesión aún (ni portales); el paso de D-Bus filtrado lo añadirá.
             '--unsetenv', 'DBUS_SESSION_BUS_ADDRESS']
    for name in ('XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME', 'XDG_STATE_HOME'):
        argv += ['--unsetenv', name]  # que salgan de $HOME, es decir, de la carpeta
    return argv + ['--', *command]


# Borrador de qwen2.5-coder:7b inservible (leía la línea [Context] y perdía el orden); reescrita.
def granted_filesystems(texts):
    """Carpetas de usuario o del sistema que un Flatpak tiene concedidas (manifiesto + overrides)."""
    found = []
    for text in texts:
        section = None
        for line in text.splitlines():
            line = line.strip()
            if line.startswith('['):
                section = line
            elif section == '[Context]' and line.startswith('filesystems='):
                for item in line.removeprefix('filesystems=').split(';'):
                    item = item.removesuffix(':ro').removesuffix(':rw').removesuffix(':create')
                    if (item and not item.startswith('!') and item not in found
                            and (item in ('host', 'host-os', 'host-etc', 'home') or item.startswith(('~', '/home/'))
                                 or (item.startswith('xdg-') and item != 'xdg-download' and not item.startswith('xdg-run/')))):
                        found.append(item)
    return found


# Nombres de D-Bus por los que un Flatpak sale del sandbox o llega a archivos de fuera.
ESCAPES = ('org.freedesktop.Flatpak', 'org.gtk.vfs.*', 'org.freedesktop.FileManager1', 'org.freedesktop.secrets')


def flatpak_argv(perm, flatpak_id, files, granted, general):
    """flatpak run con los permisos de la carpeta: fuera lo concedido, dentro solo la raíz."""
    # Con «~/…» Flatpak no quita lo concedido por un override; con la ruta completa, sí (probado).
    argv = ['flatpak', 'run', *(f'--nofilesystem={os.path.expanduser(item)}' for item in granted),
            '--nofilesystem=host', '--nofilesystem=home', f'--filesystem={perm["raiz"]}',
            *(f'--no-talk-name={name}' for name in ESCAPES), '--nosocket=ssh-auth']
    if not perm.get('red'):
        argv.append('--unshare=network')
    if not perm.get('x11'):
        argv += ['--nosocket=x11', '--nosocket=fallback-x11']
    # shortcut: Flatpak no da un dispositivo suelto; con alguno elegido se dan todos.
    argv += ['--device=all'] if perm.get('dispositivos') else ['--nodevice=all', '--device=dri']
    if not general:
        # shortcut: Flatpak monta siempre ~/.var/app/<id> (la configuración general); la de la carpeta va por $HOME.
        home = config_home(perm)
        argv += [f'--env=HOME={home}', *(f'--env=XDG_{name}_HOME={home}/{sub}' for name, sub in
                 (('CONFIG', '.config'), ('DATA', '.local/share'), ('CACHE', '.cache'), ('STATE', '.local/state')))]
    return argv + [flatpak_id, *files]


def grant(app_id, folder, red=False, path=PERMISOS, dispositivos=()):
    """Da (o sustituye) el permiso de app_id en folder (o AUTO: el proyecto donde se abra)."""
    folder = folder if folder == AUTO else str(Path(folder).resolve())
    permisos = [p for p in load(path) if not (_valid(p) and p['app'] == app_id and p['raiz'] == folder)]
    permisos.append({'app': app_id, 'raiz': folder, 'red': red, 'dispositivos': list(dispositivos), 'tipos': None})
    save(permisos, path)


def revoke(app_id, folder, path=PERMISOS):
    folder = folder if folder == AUTO else str(Path(folder).resolve())
    save([p for p in load(path) if not (_valid(p) and p['app'] == app_id and p['raiz'] == folder)], path)


if __name__ == '__main__':
    match sys.argv[1:]:
        case ['dar', app, folder, *rest]:
            grant(app, folder, red=rest == ['red'])
        case ['quitar', app, folder]:
            revoke(app, folder)
        case ['lista']:
            print(json.dumps(load(), ensure_ascii=False, indent=2))
        case _:
            sys.exit('Uso: sandbox dar <app.desktop> <carpeta|auto> [red] | quitar <app.desktop> <carpeta|auto> | lista')
