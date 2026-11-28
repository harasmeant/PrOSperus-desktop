"""Project files, Markdown links, and explicit edits without an Obsidian dependency."""
# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
import json
import re
import os
import stat
import tempfile
import time
import unicodedata
from urllib.parse import quote, unquote, urlsplit


# Búsquedas insensibles a mayúsculas y acentos
def searchable(value):
    # Normalizar consulta y texto del mismo modo permite buscar sin tildes ni
    # distinguir mayúsculas, conservando intacto el contenido de los archivos.
    return ''.join(c for c in unicodedata.normalize('NFD', str(value).casefold())
                   if unicodedata.category(c) != 'Mn')


ORIGINS = '.origen.json'  # dentro de .papelera: de dónde venía cada elemento


# Escrito por qwen2.5-coder (local) con dos correcciones: prefijo de carpeta y sufijo .md.
WIKILINK = re.compile(r'\[\[([^\]\n|#]+)((?:#[^\]\n|]*)?)((?:\|[^\]\n]*)?)\]\]')
# group(1) = target (may contain folders, may end in .md), group(2) = '#heading' or '', group(3) = '|label' or ''

NAMES_XATTR = 'user.prosperus.names'


# Historial de nombres en un atributo extendido: viaja con el archivo al moverlo, sin índice aparte.
def previous_names(path):
    try:
        names = json.loads(os.getxattr(path, NAMES_XATTR))
        return [n for n in names if isinstance(n, str)] if isinstance(names, list) else []
    except (OSError, ValueError):
        return []


def remember_name(path, old_name):
    try:
        os.setxattr(path, NAMES_XATTR, json.dumps(previous_names(path) + [old_name], ensure_ascii=False).encode())
    except OSError:
        pass  # sistema de archivos sin xattr (p. ej. FAT): el renombrado vale igual, sin historial


def rename_wikilinks(text, old, new):
    """Point wikilinks to note `old` at `new`. Returns (new_text, count)."""
    count = 0

    def replace(match):
        nonlocal count
        target, heading, label = match.group(1), match.group(2), match.group(3)
        # Split target into folder prefix and name at the LAST '/' (prefix keeps its trailing '/', may be '').
        cut = target.rfind('/') + 1
        prefix, name = target[:cut], target[cut:]
        # If name (stripped) ends with '.md' (case-insensitive), remove it and remember suffix = the original 4 chars, else suffix = ''.
        suffix = name[-3:] if name.lower().endswith('.md') else ''
        name = name[:-3] if suffix else name
        # If name.strip().casefold() != old.strip().casefold(): return match.group(0) unchanged.
        if name.strip().casefold() != old.strip().casefold():
            return match.group(0)
        # Count += 1 and return '[[' + prefix + new + suffix + heading + label + ']]'
        count += 1
        return f'[[{prefix}{new}{suffix}{heading}{label}]]'

    chunks = re.split(r'(```[\s\S]*?```|~~~[\s\S]*?~~~|`[^`\n]+`)', text)
    # Apply WIKILINK.sub(replace, chunk) ONLY to chunks with an EVEN index (index 0, 2, 4...); keep odd (code) chunks unchanged.
    new_chunks = [WIKILINK.sub(replace, chunk) if i % 2 == 0 else chunk for i, chunk in enumerate(chunks)]
    return ''.join(new_chunks), count


# Borrador de qwen2.5-coder; corregido (lo aplicaba dentro del código) y ampliado a carpetas.
MDLINK = re.compile(r'(\[[^\]\n]*\]\()(<[^>\n]+>|[^)\s]+)((?:\s+"[^"\n]*")?\))')
# group(1) = '[label](' ; group(2) = destination, maybe wrapped in <...>, maybe URL-encoded (%20) ; group(3) = optional title and ')'

def rename_markdown_links(text, note_dir, old_path, new_path, new_note_dir=None):
    """Rewrite relative Markdown links (also links into a renamed folder) in a note located in folder `note_dir` that point to `old_path`
    so they point to `new_path`. All three are absolute path strings. If the note itself moved to `new_note_dir`, every
    other relative link is rewritten from there too. Returns (new_text, count)."""
    count = 0

    def replace(match):
        nonlocal count
        head, dest, tail = match.group(1), match.group(2), match.group(3)
        wrapped = dest.startswith('<') and dest.endswith('>')
        raw = dest[1:-1] if wrapped else dest
        if '://' in raw or raw.startswith(('mailto:', '#', '/')):
            return match.group(0)
        path_part, sep, fragment = raw.partition('#')
        target = os.path.normpath(os.path.join(note_dir, unquote(path_part)))
        old = os.path.normpath(old_path)
        if target == old:
            moved = new_path
        elif target.startswith(old + os.sep):  # carpeta renombrada: enlaces a lo que hay dentro
            moved = os.path.normpath(new_path) + target[len(old):]
        elif new_note_dir is not None:  # la propia nota se ha movido: el enlace sale desde otra carpeta
            moved = target
        else:
            return match.group(0)
        rel = os.path.relpath(moved, new_note_dir or note_dir).replace(os.sep, '/')
        if wrapped:
            new_dest = '<' + rel + sep + fragment + '>'
        else:
            new_dest = quote(rel, safe='/') + sep + fragment
        if new_dest == dest:
            return match.group(0)
        count += 1
        return head + new_dest + tail

    # Do not touch code: apply MDLINK.sub only to even chunks of
    # re.split(r'(```[\s\S]*?```|~~~[\s\S]*?~~~|`[^`\n]+`)', text)
    chunks = re.split(r'(```[\s\S]*?```|~~~[\s\S]*?~~~|`[^`\n]+`)', text)
    for i in range(0, len(chunks), 2):
        chunks[i] = MDLINK.sub(replace, chunks[i])
    return (''.join(chunks), count)



def is_wallpaper_name(stem):
    """wallpaper y wallpaper-07 (fondos por horas) son configuración, no documentos."""
    stem = stem.lower()
    return stem == 'wallpaper' or (stem.startswith('wallpaper-') and stem[10:].isdigit())

def _changes_files(method):
    """Los métodos que crean, mueven o borran notas descartan el índice de nombres (note_index)."""
    def wrapper(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        finally:
            self._index = None
    wrapper.__name__, wrapper.__doc__ = method.__name__, method.__doc__
    return wrapper


class Vault:
    MAX_NOTE_BYTES = 2 * 1024 * 1024

    # Valida que el proyecto sea una carpeta válida
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError('El proyecto debe ser una carpeta.')
        self._index = None  # (instante, {nombre: [notas]}) para los wikilinks por nombre

    # Valida rutas dentro de proyectos sin carpetas ocultas
    def checked(self, path):
        path = Path(path)
        path = path if path.is_absolute() else self.root / path
        result = path.resolve(strict=True)
        if not result.is_relative_to(self.root):
            result = self._mounted(path, result)
        if any(part.startswith('.') for part in result.relative_to(self.root).parts):
            raise ValueError('Las carpetas ocultas no forman parte de esta vista.')
        return result

    MOUNTS = (Path('/run/media'), Path('/media'))  # donde udisks monta los USB

    def _mounted(self, path, result):
        """Un USB que prosperus-usb enlazó en la raíz o en un proyecto (<raíz>/Proyecto/USB X -> /run/media/…):
        se devuelve la ruta vista desde la raíz. Cualquier otro enlace que salga de la carpeta de proyectos se rechaza."""
        lexical = Path(os.path.normpath(path))
        if lexical.is_relative_to(self.root) and lexical != self.root:
            parts = lexical.relative_to(self.root).parts
            link = self.root / parts[0]
            if not link.is_symlink() and len(parts) > 1:
                link = link / parts[1]
            if link.is_symlink():
                target = link.resolve(strict=True)
                if any(target.is_relative_to(base) and target != base for base in self.MOUNTS) \
                        and os.path.ismount(target) and result.is_relative_to(target):
                    return link / result.relative_to(target)
        raise ValueError('La ruta queda fuera de la carpeta de proyectos.')

    # Lista archivos visibles no carpetas ni wallpapers
    def entries(self, folder):
        folder = self.checked(folder)
        entries = []
        for candidate in folder.iterdir():
            if candidate.name.startswith('.'):
                continue
            try:
                path = self.checked(candidate)
                # El fondo de la carpeta es configuración, no un documento del mapa.
                if path.is_dir() or not is_wallpaper_name(path.stem):
                    entries.append(path)
            except (OSError, ValueError):
                continue
        return sorted(set(entries), key=lambda p: (not p.is_dir(), searchable(p.name)))

    def notes(self, folder=None):
        return (path for path in self.files(folder) if path.suffix.lower() == '.md')

    # Listar archivos sin ocultos ni enlaces
    def files(self, folder=None, dirs=None):
        # Do not follow directory symlinks or descend hidden directories. `dirs` recoge las carpetas recorridas.
        pending = [self.checked(folder or self.root)]
        seen = set()
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            try:
                entries = self.entries(current)
            except (OSError, ValueError):
                # A missing/unreadable branch must not hide other search results.
                continue
            for path in entries:
                if path.is_dir():
                    pending.append(path)
                    if dirs is not None:
                        dirs.append(path)
                else:
                    yield path

    def search(self, query, folder=None):
        """Match every term across a note's relative path and saved Markdown.

        Name matches come first. Unreadable/oversized notes can still match by
        name, and never prevent searching the remaining files. Read one note
        at a time without keeping a second copy of the vault in memory.
        """
        terms = searchable(query).split()
        by_name, by_content = [], []
        for path in self.files(folder):
            name = searchable(path.relative_to(self.root))
            missing = [term for term in terms if term not in name]
            if not missing:
                by_name.append(path)
                continue
            if path.suffix.lower() != '.md':
                continue  # Otros archivos solo coinciden por nombre.
            try:
                content = searchable(self.read(path))
            except (OSError, ValueError, UnicodeError):
                continue
            if all(term in content for term in missing):
                by_content.append(path)
        return by_name + by_content

    def search_projects(self, query):
        """Find project covers by name or by matching notes inside them."""
        # El resultado es la portada del proyecto, aunque la coincidencia esté
        # en una nota de varios niveles más abajo (p. ej. «impresora» en Cursos 3D).
        terms = searchable(query).split()
        return [path for path in self.entries(self.root) if path.is_dir() and
                (all(term in searchable(path.name) for term in terms) or self.search(query, path))]

    # Lee notas Markdown hasta 2 MiB
    def read(self, path):
        path = self.checked(path)
        if path.suffix.lower() != '.md' or not path.is_file():
            raise ValueError('Esta vista admite notas Markdown (.md).')
        with path.open('rb') as handle:
            data = handle.read(self.MAX_NOTE_BYTES + 1)
        if len(data) > self.MAX_NOTE_BYTES:
            raise ValueError('La nota supera el límite de lectura de 2 MiB.')
        return data.decode('utf-8-sig')

    # Valida rutas únicas y válidas
    def child_path(self, folder, name, note=False):
        folder = self.checked(folder)
        name = name.strip()
        if not folder.is_dir():
            raise ValueError('El destino debe ser una carpeta.')
        if not name or name.startswith('.') or any(c in '/\\' or ord(c) < 32 for c in name):
            raise ValueError('Escribe un nombre sin rutas ni caracteres de control.')
        if note and not name.lower().endswith('.md'):
            name += '.md'
        path = folder / name
        if path.exists() or path.is_symlink():
            raise FileExistsError('Ya existe un elemento con ese nombre.')
        return path

    # Crear notas con título automático
    @_changes_files
    def create_note(self, folder, name):
        path = self.child_path(folder, name, note=True)
        with path.open('x', encoding='utf-8') as handle:
            handle.write('# ' + path.stem + '\n\n')
        return path

    # Crea carpetas para proyectos
    @_changes_files
    def create_folder(self, folder, name):
        path = self.child_path(folder, name)
        path.mkdir()
        return path

    def folders(self):
        """Todas las carpetas visibles, la raíz primero; destinos para crear o mover."""
        found = [self.root]
        for current, names, _ in os.walk(self.root):
            names[:] = sorted((n for n in names if not n.startswith('.')), key=str.lower)
            found += [Path(current) / n for n in names]
        return sorted(found, key=lambda p: str(p.relative_to(self.root)).lower() if p != self.root else '')

    @_changes_files
    def move(self, path, folder):
        """Mueve una nota o carpeta a otra carpeta conservando el nombre; nunca sobrescribe."""
        path, folder = self.checked(path), self.checked(folder)
        if path == self.root:
            raise ValueError('No se puede mover la carpeta de proyectos.')
        if not folder.is_dir():
            raise ValueError('El destino debe ser una carpeta.')
        if path.parent == folder:
            raise ValueError('Ya está en esa carpeta.')
        if folder.is_relative_to(path):
            raise ValueError('No se puede mover una carpeta dentro de sí misma.')
        target = folder / path.name
        if target.exists() or target.is_symlink():
            raise FileExistsError('Ya existe un elemento con ese nombre en el destino.')
        # Mismo sistema de archivos: rename es atómico y no deja copias a medias.
        os.rename(path, target)
        # Enlaces relativos: los que apuntan a lo movido y los que salen de las notas movidas.
        for other in list(self.notes()):
            inside = other == target or other.is_relative_to(target)
            old_dir = (path / other.relative_to(target)).parent if inside else other.parent
            try:
                text = self.read(other)
                changed, count = rename_markdown_links(text, str(old_dir), str(path), str(target),
                                                       str(other.parent) if inside else None)
                if count:
                    self.save_note(other, changed, text)
            except (OSError, ValueError):
                continue  # una nota ilegible no impide mover
        return target

    TRASH = '.papelera'

    @_changes_files
    def rename(self, path, name):
        """Renombra una nota o carpeta en su sitio. Al renombrar una nota, los wikilinks que la
        nombran se actualizan en todas las notas. Devuelve (nueva ruta, notas actualizadas)."""
        path = self.checked(path)
        if path == self.root:
            raise ValueError('No se puede renombrar la carpeta de proyectos.')
        note = path.is_file() and path.suffix.lower() == '.md'
        target = self.child_path(path.parent, name, note=note)
        os.rename(path, target)
        remember_name(target, path.name)
        updated = []
        for other in list(self.notes()):
            try:
                text = self.read(other)
                changed, count = rename_markdown_links(text, str(other.parent), str(path), str(target))
                if note and target.stem.casefold() != path.stem.casefold():
                    changed, more = rename_wikilinks(changed, path.stem, target.stem)
                    count += more
                if count:
                    self.save_note(other, changed, text); updated.append(other)
            except (OSError, ValueError):
                continue  # una nota ilegible no impide renombrar
        return target, updated

    @_changes_files
    def trash(self, path):
        """Mueve a .papelera (oculta, en la raíz) sin borrar nada; nunca sobrescribe."""
        path = self.checked(path)
        bin_ = self.root / self.TRASH
        if path == self.root or path == bin_ or path.is_relative_to(bin_):
            raise ValueError('Esto no se puede mover a la papelera.')
        bin_.mkdir(exist_ok=True)
        target, number = bin_ / path.name, 2
        while target.exists() or target.is_symlink():
            target = bin_ / f'{path.stem} ({number}){path.suffix}'; number += 1
        os.rename(path, target)
        # Se recuerda de dónde venía para poder devolverlo a su sitio.
        origins = self._origins()
        origins[target.name] = str(path.relative_to(self.root))
        self._save_origins(origins)
        return target

    # Obtiene orígenes almacenados en JSON
    def _origins(self):
        try:
            data = json.loads((self.root / self.TRASH / ORIGINS).read_text(encoding='utf-8'))
            return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    # Guardar orígenes en JSON seguro
    def _save_origins(self, origins):
        file = self.root / self.TRASH / ORIGINS
        temporary = file.with_name(ORIGINS + '.tmp')
        temporary.write_text(json.dumps(origins, ensure_ascii=False, indent=1), encoding='utf-8')
        temporary.replace(file)

    def trashed(self):
        """Elementos de la papelera: [(ruta en la papelera, ruta original relativa o None)], recientes primero."""
        bin_ = self.root / self.TRASH
        if not bin_.is_dir():
            return []
        origins = self._origins()
        items = [p for p in bin_.iterdir() if p.name != ORIGINS and not p.name.startswith(ORIGINS) and not p.is_symlink()]
        items.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return [(p, origins.get(p.name)) for p in items]

    @_changes_files
    def restore(self, name):
        """Devuelve un elemento de la papelera a su carpeta (o a la raíz si ya no existe); nunca sobrescribe."""
        bin_ = self.root / self.TRASH
        item = bin_ / Path(name).name
        if not item.exists() or item.is_symlink() or item.name.startswith(ORIGINS):
            raise FileNotFoundError('Ya no está en la papelera.')
        origins = self._origins()
        original = origins.get(item.name)
        folder = self.root
        if original:
            candidate = (self.root / original).parent
            if candidate.is_dir() and candidate.resolve().is_relative_to(self.root) and not candidate.resolve().is_relative_to(bin_):
                folder = candidate.resolve()
        base = Path(original).name if original else item.name
        stem, suffix = (Path(base).stem, Path(base).suffix) if item.is_file() else (base, '')
        target, number = folder / base, 2
        while target.exists() or target.is_symlink():
            target = folder / f'{stem} ({number}){suffix}'; number += 1
        os.rename(item, target)
        origins.pop(item.name, None)
        self._save_origins(origins)
        return target

    # Evitar sobrescribir archivos modificados al guardar
    @_changes_files
    def save_note(self, path, text, expected):
        path = self.checked(path)
        if self.read(path) != expected:
            raise ValueError('La nota cambió fuera de esta ventana. Copia tus cambios antes de volver a abrirla; no se ha sobrescrito el archivo.')
        data = text.encode('utf-8')
        if len(data) > self.MAX_NOTE_BYTES:
            raise ValueError('La nota supera el límite de 2 MiB.')
        mode = stat.S_IMODE(path.stat().st_mode)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.prosperus-', delete=False) as handle:
                temporary = handle.name
                os.fchmod(handle.fileno(), mode)
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            # Check again after preparing the replacement, before committing it.
            if self.read(path) != expected:
                raise ValueError('La nota cambió mientras se guardaba; el archivo no se ha sobrescrito.')
            os.replace(temporary, path)
        finally:
            if temporary and os.path.exists(temporary):
                os.unlink(temporary)

    INDEX_SECONDS = 10.0

    def note_index(self):
        """Todas las notas (en el orden de files()) y las mismas por nombre. Recorrer la bóveda cuesta
        ~0,2 s (cada archivo pasa por realpath) y el mapa lo hacía por cada carpeta y por cada wikilink
        sin ruta: 10 s con la interfaz congelada. Se reutiliza unos segundos; forget_index() lo descarta
        cuando cambian los archivos (vigilante, F5 y las órdenes del propio escritorio)."""
        now = time.monotonic()
        if self._index is None or now - self._index[0] > self.INDEX_SECONDS:
            folders = []
            notes = [path for path in self.files(dirs=folders) if path.suffix.lower() == '.md']
            by_name, folders_by_name = {}, {}
            for note in notes:
                by_name.setdefault(note.name, []).append(note)
            for folder in folders:
                folders_by_name.setdefault(folder.name, []).append(folder)
            self._index = (now, notes, by_name, set(notes), folders_by_name)
        return self._index[1], self._index[2]

    def known_note(self, candidate):
        """La nota del índice en esa ruta, sin realpath (la mayoría de los enlaces); None si hay que mirar en disco."""
        self.note_index()
        path = Path(os.path.normpath(candidate))
        return path if path in self._index[3] else None

    def notes_under(self, folder):
        folder = self.checked(folder)
        prefix = os.path.join(str(folder), '')  # comparar texto: is_relative_to es lento con miles de notas
        return [note for note in self.note_index()[0] if str(note).startswith(prefix)]

    def forget_index(self):
        self._index = None

    def resolve_note(self, target, source, any_kind=False):
        """Resolve relative Markdown links and unique wikilink names, within root.
        Con any_kind también vale una carpeta o un archivo que no sea nota (la nota gana si se llaman igual)."""
        source = self.known_note(source) or self.checked(source)
        parsed = urlsplit(target)
        if parsed.scheme not in ('', 'file') or parsed.netloc:
            raise ValueError('Este lector no abre enlaces externos.')
        name = unquote(parsed.path)
        if not name:
            return source
        raw = Path(name)
        path = raw if raw.suffix else raw.with_suffix('.md')
        if path.suffix.lower() != '.md' and not any_kind:
            raise ValueError('El enlace no apunta a una nota Markdown.')
        for target in [path] + ([raw] if any_kind and raw != path else []):
            candidates = [target] if target.is_absolute() else [source.parent / target, self.root / target]
            for candidate in candidates:
                known = self.known_note(candidate)
                if known is not None:
                    return known
                if not os.path.lexists(candidate):
                    continue  # no existe: realpath solo hace falta con enlaces simbólicos o rutas raras
                try:
                    result = self.checked(candidate)
                    if result.is_file() or any_kind:
                        return result
                except FileNotFoundError:
                    continue
        if len(path.parts) == 1 and path.suffix.lower() == '.md':
            matches = self.note_index()[1].get(path.name, [])
            if not matches and any_kind and raw != path:
                matches = self._index[4].get(raw.name, [])  # [[Laboratorio]] → la carpeta con ese nombre
            if len(matches) == 1:
                return matches[0]
            if len(matches) > 1:
                raise ValueError('Hay varias notas con ese nombre; utiliza su ruta.')
        raise FileNotFoundError('No se encontró la nota enlazada.')

    # Convertir enlaces wikilink a enlaces normales en Markdown
    def markdown(self, path):
        text = self.read(path)
        if text.startswith('---\n'):
            parts = text.split('\n---', 1)
            if len(parts) == 2:
                text = parts[1].lstrip('\r\n')
        # Preserve fenced and inline code; turn wikilinks into regular local links.
        from urllib.parse import quote
        def replace(match):
            target, _, label = match.group(1).partition('|')
            label = (label or target).replace('[', '\\[').replace(']', '\\]')
            return f'[{label}]({quote(target, safe="/#")})'
        chunks = re.split(r'(```[\s\S]*?```|~~~[\s\S]*?~~~|`[^`\n]+`)', text)
        return ''.join(chunk if i % 2 else re.sub(r'\[\[([^\]\n]+)\]\]', replace, chunk)
                       for i, chunk in enumerate(chunks))

    def links(self, path):
        """Notas, carpetas y archivos a los que enlaza `path` (wikilinks y enlaces Markdown locales, no imágenes incrustadas)."""
        # shortcut: un wikilink por nombre recorre todas las notas; añadir índice si la bóveda crece.
        text = self.read(path)
        chunks = re.split(r'(```[\s\S]*?```|~~~[\s\S]*?~~~|`[^`\n]+`)', text)
        targets = set()
        for chunk in chunks[::2]:
            found = re.findall(r'\[\[([^\]\n|#]+)', chunk) + re.findall(r'(?<!!)\[[^\]\n]*\]\(([^)\s#]+)', chunk)
            for target in found:
                target = target.strip()
                if re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:', target):
                    continue  # enlace con esquema: no es una nota local
                try:
                    resolved = self.resolve_note(target, path, any_kind=True)
                except (OSError, ValueError):
                    continue
                if resolved != path:
                    targets.add(resolved)
        return targets
