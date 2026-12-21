# Historial

## Sin publicar

- Los diálogos de las aplicaciones se abren encima, con su tamaño, en vez de entrar en Fibonacci; tampoco
  entran al arrastrarlos ni con el botón Patrón.
- El vídeo en imagen en imagen de Zen/Firefox flota encima, en todos los escritorios, en vez de entrar
  en el patrón.
- Icono propio para cada tipo de archivo (impresora 3D para 3MF, las letras para PDF…) en el mapa, las
  listas, la papelera y el buscador. Se cambian en `colores-archivos.json`.
- Actualizaciones con apt: PrOSperus es el paquete `prosperus-desktop` de un repositorio apt firmado
  (GitHub Pages) y el botón Actualizar lo instala junto con el resto del sistema. «Volver a la versión
  anterior» instala la publicada justo antes. Elegir una rama de GitHub queda en las opciones avanzadas.
  Los equipos instalados antes reciben la fuente y la clave del repositorio en su primer Actualizar.
- Núcleo actualizable: ya no está retenido en los equipos instalados en disco. Al instalarse uno nuevo
  se rehace la imagen de arranque y la anterior queda como «PrOSperus (anterior)» en el menú de
  arranque del equipo, por si el nuevo no arranca (si la partición EFI tiene sitio para las dos).
  Sway, que ya es el de Debian, también se actualiza.
- Bandeja del sistema: los iconos de Discord, Steam, Telegram… en el dock, con su menú.
- Sway en lugar de SwayFX: con AMD + NVIDIA, al mover el ratón quedaban huecos que dejaban ver el
  fondo. Se pierden las esquinas redondeadas, las sombras y el apagado de las ventanas sin foco.
  En Debian ya no se compila nada: es el `sway` del sistema. La consola pasa al 90 % de opacidad.
- Ventanas propias sin línea de borde (queda la filigrana de las esquinas) y franja para
  cambiar el tamaño de 10 a 18 px.
- El brillo se puede cambiar sin root: una regla de udev da permiso de escritura al grupo `video`
  (en Debian, brightnessctl no la trae y el panel daba «Permission denied»).

## 0.5.1 — 2026-11-06 · Salvapantallas y arrastrar al patrón

- Salvapantallas: a los 5 min sin uso, los fondos de los proyectos en bucle en cada pantalla (zoom
  lento, fundidos, luz y reloj) con el brillo bajado; al volver, pide la contraseña si han pasado
  otros 5 min. La pantalla se apaga a la hora.
- Arrastrar una ventana al centro de la pantalla la mete en la siguiente posición de Fibonacci y la
  de al lado se reduce para hacerle sitio; también si se lanza hacia el centro. Soltada fuera, queda
  libre donde está y las demás cierran el hueco. Mientras se puede soltar, se ve translúcida.
- Con «nvidia» en `~/.config/prosperus/graficas`, la NVIDIA dibuja y va primero (el HDMI parpadeaba).
- Mismos cambios en las ISO de Fedora, Arch y Debian.

## 0.5.0 — 2026-11-04 · Ventanas deformables y segunda pantalla

- Buscar (Super) con botón de cerrar (✕, también Esc).
- Panel Ramas explicado: «Geométrica» (art déco), «Ondulada» (art nouveau) y «Brotes», cada una con
  una línea que dice qué dibuja; «Trazo» aparte; en automático las barras muestran lo medido en el fondo.
- Arrastrar el hueco entre aplicaciones mueve el borde compartido; doble clic en el fondo las minimiza.
  Super+arrastrar ya no abre Buscar; Super+Alt+flechas cambian el tamaño con el teclado.
- Pantallas secundarias: al arrancar abren una consola sobre el fondo del proyecto, y lo que se abre en
  cualquier pantalla se reparte en Fibonacci en esa pantalla (antes, en la enfocada).
- Nueva nota y nueva carpeta proponen la carpeta en la que estás (antes, siempre la raíz).
- La raíz «Tus proyectos» pasa a llamarse Inicio; el tarjetero, Proyectos.
- Mismos cambios en las ISO de Fedora, Arch y Debian (comparten `desktop/` e `image/rootfs/`).

## 0.4.0-dev — 2026-10-30 · Desarrollo, sin nueva ISO

- 2026-11-04: instalador a disco para dual boot en la ISO de Arch (`prosperus-instalar-disco`,
  `docs/DUAL-BOOT.md`): solo usa espacio libre, no toca las particiones existentes y deja
  el sistema por defecto como estaba. Probado en QEMU con `scripts/test-install-arch.sh`.
- 2026-11-04: ISO Live sobre Debian 13 (`scripts/build-iso-debian.sh`, `docs/DEBIAN.md`),
  con SwayFX compilado en la receta. El escritorio detecta también Debian y usa apt.
- 2026-11-04: ISO Live sobre Arch Linux (`scripts/build-iso-arch.sh`, `docs/ARCH.md`).
  El escritorio detecta Arch o Fedora (`distro.py`) para instalar programas y controladores.
- Fibonacci, columnas y principal centrada, perfiles ultrawide y vista previa.
- Organización reversible de notas sin alterar contenido.
- Adaptador experimental Sway para aplicaciones reales, con validación de tamaños.
- 69 pruebas locales y laboratorio Wayland con dos pantallas. Detalles en `docs/WINDOW-LAYOUTS.md`.

## 0.3.2-dev — 2026-10-29 · Arranque único en Fedora Live

- `iniciar.sh` comprueba el Python del sistema y, si no puede importar Qt,
  reutiliza automáticamente `/tmp/prosperus-runtime` cuando pertenece al usuario
  y contiene PySide6 funcional. Se conserva la selección explícita mediante
  `PROSPERUS_PYTHON` y los argumentos `--root`.
- Si falta el entorno tras reiniciar el Live, el diagnóstico explica cómo
  reconstruirlo. El lanzador no instala paquetes automáticamente.
- Lanzador disponible también como archivo suelto para sustituir el de v3.1
  sin reemplazar notas ni volver a importar proyectos.

## 0.3.1-dev — 2026-10-29 · Búsqueda de contenido y diagnóstico de arranque

- Búsqueda por nombre, ruta y texto guardado de los Markdown en mapa y
  explorador. El tarjetero también encuentra proyectos por el contenido de
  sus notas. Mantiene coincidencias sin tildes/mayúsculas y prioriza nombres.
- Una nota ilegible, demasiado grande o eliminada durante la búsqueda no
  impide encontrar las demás. Se mantienen los límites de carpetas y lectura.
- El lanzador conserva el error de importación y muestra el espacio en `/`.
  Explica los límites de Fedora Live y el fallo de DNF por falta de espacio.
- Paquete `prosperus-demo-v3.1.tar.gz`, separado del anterior; no cambia el
  tamaño del sistema Live ni instala dependencias automáticamente.

## 0.3.0-dev — 2026-10-29 · Proyectos, portapapeles y teclado

- Nuevo proyecto explícito en la cabecera y el tarjetero; importar proyectos
  existentes conserva originales, subcarpetas y adjuntos.
- Selección simple/múltiple, doble clic e Intro para abrir, menú contextual,
  copiar/pegar/duplicar y arrastrar archivos locales al mapa. Copias en segundo
  plano, nombres alternativos ante colisiones y retirada de copias incompletas.
- Atajos de archivos respetando los editores de texto, navegación por historial,
  F1, F5, F11 y Ctrl+Espacio. Super y sus combinaciones responden cuando el
  compositor las entrega; la demo no modifica los atajos globales de GNOME.
- Controles de volumen, reproducción y brillo mediante herramientas de la
  sesión, con capacidades ausentes desactivadas. Teclas multimedia atendidas
  por PrOSperus solo en su sesión propia.
- Paquete Fedora v3 separado de v2. Sigue pendiente la paridad completa con
  un escritorio: gestión global de ventanas, renombrar/mover/eliminar con
  actualización de enlaces, persistencia y validación de la imagen de sistema.

## 0.2.0-dev — 2026-10-28 · Escritorio independiente

- Recuperación de la referencia de Obsidian: fondos y paletas por proyecto,
  tarjetero vertical superpuesto, mapa con tarjetas y conexiones curvas,
  notas flotantes con fondo heredado y barra contextual desplazable.
- Edición Markdown con vista previa y guardado explícito; detección de cambios
  externos y aviso al cerrar con modificaciones sin guardar.
- Creación de notas y carpetas; explorador con búsqueda de notas.
- Catálogo y lanzamiento de aplicaciones mediante GIO con favoritos globales.
- Paquete de prueba para Fedora con ejemplos, sin datos personales ni cambios
  en la sesión de escritorio. 27 pruebas locales y verificación del paquete.
- No incluye todavía paridad del gestor de archivos de Obsidian, recuperación
  de sesiones ni aplicaciones como nodos del proyecto. Prueba manual en la VM
  pendiente. Detalles en `docs/WORKLOG.md` y `docs/FEDORA-DEMO.md`.

## 2026-10-28 — Licencia y contribuciones

- Adopción de GNU GPLv3 exclusivamente (`GPL-3.0-only`) para el código y material original, incluido el prototipo propio de `v0.0`.
- Política de contribuciones: modificaciones libres y selección de aportaciones por el responsable del repositorio oficial.
- Se conserva la etiqueta histórica `v0.0`; el texto de licencia se incorpora a la rama principal.

## 0.0 — 2026-10-27

Primera referencia pública del proyecto de distribución Linux.

- Prototipo de escritorio por carpetas en Obsidian.
- Mapas, notas flotantes, explorador y lanzador de aplicaciones Linux.
- Código Python/JavaScript/CSS, cuatro pruebas del lanzador y evidencia histórica de interfaz.
- Documentación de instalación, límites y evolución hacia el escritorio independiente.
- Ejemplos ficticios y nombres de paletas preparados para publicación.

Esta versión no incluye una imagen Linux arrancable. El plugin conserva su manifiesto interno `0.1.0`.
