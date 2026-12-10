# SPDX-License-Identifier: GPL-3.0-only
"""Buscar la letra de una página web con la IA local (Ollama) y descargarla de Google Fonts.

La página (dirección o archivo .html) solo aporta los nombres de letra que aparecen en su CSS;
la IA elige cuál es la del texto, y solo vale una de esas (el HTML es ajeno: no se le hace caso
a lo que diga). Las letras van a ~/.local/share/fonts/prosperus/<letra>/."""
import json
import os
import re
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

from .wallpaper_schedule import font_name

OLLAMA = os.environ.get('PROSPERUS_OLLAMA', 'http://localhost:11434')
GENERIC = {'serif', 'sans-serif', 'monospace', 'cursive', 'fantasy', 'system-ui', 'ui-sans-serif', 'ui-serif',
           'ui-monospace', 'inherit', 'initial', 'unset', 'emoji', 'math', '-apple-system', 'blinkmacsystemfont'}
MAX_BYTES = 2 * 1024 * 1024


class NoLocalAI(Exception):
    """No hay Ollama escuchando o no tiene ningún modelo."""


def fonts_dir():
    return Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share') / 'fonts' / 'prosperus'


def _get(url, timeout=20, data=None):
    request = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'} if data else {})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read(MAX_BYTES)


def local_model():
    """Primer modelo de Ollama (o PROSPERUS_IA_MODELO)."""
    try:
        models = [m['name'] for m in json.loads(_get(OLLAMA + '/api/tags', timeout=3)).get('models', [])]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise NoLocalAI(str(error)) from error
    if not models:
        raise NoLocalAI('Ollama no tiene ningún modelo')
    wanted = os.environ.get('PROSPERUS_IA_MODELO')
    return wanted if wanted in models else models[0]


def start_ollama(wait=30):
    """Arranca el servicio de Ollama (sudo pide la contraseña en una ventana) y espera a que responda."""
    from .installer import ASKPASS
    if not shutil.which('ollama'):
        raise NoLocalAI('Ollama no está instalado')
    env = {**os.environ, 'SUDO_ASKPASS': os.environ.get('SUDO_ASKPASS', ASKPASS)}
    try:
        started = subprocess.run(['sudo', '-A', 'systemctl', 'start', 'ollama'], env=env,
                                 capture_output=True, timeout=120).returncode == 0
    except (OSError, subprocess.SubprocessError):
        started = False
    if not started:
        raise NoLocalAI('No se pudo arrancar Ollama (¿se canceló la contraseña?)')
    for _ in range(wait):  # el servicio tarda un poco en escuchar
        try:
            return local_model()
        except NoLocalAI:
            time.sleep(1)
    return local_model()


def read_page(source):
    """HTML de la página y de sus hojas de estilo enlazadas (hasta 5)."""
    source = source.strip()
    if not source.startswith(('http://', 'https://')):
        path = Path(urllib.parse.unquote(source.removeprefix('file://'))).expanduser()
        return path.read_bytes()[:MAX_BYTES].decode('utf-8', 'replace')
    html = _get(source).decode('utf-8', 'replace')
    sheets = re.findall(r'<link[^>]+rel=["\']?stylesheet[^>]*>', html, re.I)
    for tag in sheets[:5]:
        href = re.search(r'href=["\']?([^"\' >]+)', tag)
        if href:
            try:
                html += '\n' + _get(urllib.parse.urljoin(source, href[1]), timeout=10).decode('utf-8', 'replace')
            except (OSError, ValueError):
                pass  # una hoja que no carga no impide mirar las demás
    return html


def candidates(html):
    """Letras que nombra el CSS, de la más usada a la menos (sin las genéricas ni variables)."""
    found = Counter()
    for value in re.findall(r'font-family\s*:\s*([^;}{]+)', html, re.I):
        first = value.split(',')[0].strip().strip('\'"').strip()
        if first and first.lower() not in GENERIC and not first.startswith('var('):
            found[first] += 1
    for family in re.findall(r'fonts\.googleapis\.com/css2?\?[^"\')\s]*?family=([^:&"\')\s]+)', html):
        found[urllib.parse.unquote_plus(family)] += 1
    return [name for name, _ in found.most_common(20) if font_name(name)]


def rules(html, limit=40):
    """Reglas CSS que fijan letra (selector + valor), para que la IA vea dónde se usa cada una."""
    found = re.findall(r'([^{}]{1,120})\{[^{}]*?font-family\s*:\s*([^;}]+)', html, re.I)
    return '\n'.join(f'{s.strip()[-80:]} → {v.strip()[:80]}' for s, v in found[:limit])


def choose(model, html, names):
    """La letra del texto principal según la IA; siempre una de `names`."""
    prompt = ('Estas son reglas CSS de una página web y las letras que aparecen en ellas.\n'
              f'Letras: {json.dumps(names, ensure_ascii=False)}\nReglas:\n{rules(html)}\n\n'
              'Di cuál es la letra del texto principal (body, p, artículos), no la de iconos ni código. '
              'Responde solo JSON: {"letra": "<una de la lista>"}')
    body = json.dumps({'model': model, 'prompt': prompt, 'stream': False, 'format': 'json'}).encode()
    try:
        answer = json.loads(json.loads(_get(OLLAMA + '/api/generate', timeout=180, data=body))['response'])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise NoLocalAI(str(error)) from error
    letra = answer.get('letra') if isinstance(answer, dict) else None
    return letra if letra in names else names[0]  # la IA no puede colar una que no está en la página


def download(family):
    """Baja la letra de Google Fonts (normal y negrita si la hay) y avisa a fontconfig. Devuelve los archivos."""
    query = urllib.parse.quote_plus(family)
    for spec in (f'{query}:wght@400;700', query):  # sin negrita, Google rechaza wght@400;700
        try:
            css = _get(f'https://fonts.googleapis.com/css2?family={spec}').decode()
            break
        except OSError:
            css = ''
    urls = [u for u in re.findall(r'url\((https://[^)]+\.ttf)\)', css)
            if urllib.parse.urlparse(u).hostname == 'fonts.gstatic.com']
    if not urls:
        raise ValueError(f'«{family}» no está en Google Fonts (puede que no sea libre).')
    folder = fonts_dir() / family; folder.mkdir(parents=True, exist_ok=True)
    files = []
    for index, url in enumerate(urls):
        target = folder / f'{family.replace(" ", "")}-{index}.ttf'
        target.write_bytes(_get(url, timeout=60)); files.append(target)
    subprocess.run(['fc-cache', '-f', str(folder)], capture_output=True, timeout=60, check=False)
    return files


def find_font(source, model=None):
    """Dirección o archivo → nombre de la letra ya descargada. NoLocalAI si no hay IA; ValueError si no hay letra."""
    model = model or local_model()  # primero la IA: sin ella no se descarga nada
    html = read_page(source)
    names = candidates(html)
    if not names:
        raise ValueError('La página no dice qué letra usa (o la pone desde código).')
    family = choose(model, html, names)
    download(family)
    return family


def ensure_font(family):
    """Carga en este programa una letra bajada después de arrancarlo (Qt no relee fontconfig)."""
    from PySide6.QtGui import QFontDatabase
    from .accessibility import installed
    if family and not installed(family):
        for path in sorted((fonts_dir() / family).glob('*.ttf')):
            QFontDatabase.addApplicationFont(str(path))
