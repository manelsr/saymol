# Contexto del proyecto: renderizado POSCAR con Tachyon

## Objetivo

Programa Python para representar estructuras atómicas leídas de archivos VASP
(`POSCAR`, `CONTCAR`) usando el ejecutable Tachyon. Produce PNG transparentes con
vista cenital XY o lateral y permite elegir entre espacio lleno y bolas-y-varillas.

## Archivos principales

- `render_poscar_tachyon.py`: programa principal.
- `poscar_viewer.py`: ventana Tkinter para elegir la orientación y guardar el PNG.
- `viewer_language.py`: interfaz en español, inglés y catalán, con preferencia local.
- `poscar_icon.png`: icono predeterminado del visor, reemplazable con `--dock-icon`.
- `AGENTS.md`: instrucciones de desarrollo que Codex debe leer antes de modificarlo.
- `pyproject.toml`: paquete de Python, comandos instalables y dependencias,
  incluido `tkinterdnd2` para el arrastre. `requirements.txt` instala ese paquete
  desde el directorio del proyecto.
- `environment.yml`: entorno Conda con Python, Tk y Tachyon.
- `README.md`: preparación y comandos de uso.
- `PROMPT_PARA_AGENTE.md`: plantilla de prompt para solicitar renders a un agente.
- `PROMPT_CODEX_DESARROLLO.md`: prompt reutilizable para pedir cambios de código a Codex.
- `tachyon-src/`: copia local del código fuente, licencia y ejecutable compilado de Tachyon
  `tachyon-src/compile/macosx-thr/tachyon` para macOS Apple Silicon.
- `renders_tachyon/`: salida predeterminada en el directorio de trabajo con
  los comandos instalados, o junto al script si se ejecuta directamente.

Usar la carpeta actual como proyecto. El `renders.zip` que pueda estar en ella es
una copia anterior y puede no contener los últimos cambios; no usarlo como paquete
actual.

## Uso del CLI

```bash
saymol-render -i "/ruta/al/POSCAR" --model space-filling --elevation 0
saymol-render -i "/ruta/al/POSCAR" --model ball-stick --elevation 0
```

- `--model space-filling` es el predeterminado.
- `--model ball-stick` crea cilindros de enlace además de las esferas.
- `--elevation 0` es top view XY; `--elevation 90` es side view.
- `--suffix _top` y `--suffix _side` añaden etiquetas al nombre del PNG.
- `--color C=#5077b5` sobrescribe el color C solo para esa ejecución.
- `--output-dir` cambia la carpeta de salida.
- `--repeat A B C` genera una réplica visual en los tres vectores de red.

Los renders tienen fondo RGBA transparente y Tachyon aplica antialiasing por
supersampling, luz direccional, sombras y ambient occlusion.

## Visor SayMOL!

- `saymol -i "/ruta/al/POSCAR"` abre el visor
  Tkinter. En macOS se inicia con el nombre de aplicación SayMOL! y permite
  sustituir el icono con `--dock-icon`.
  Se puede abrir un archivo arrastrándolo al área de la estructura.
- El visor ortográfico y Tachyon usan la misma geometría. `load_geometry` calcula
  radios de partida por modelo, sustituye los de los elementos personalizados
  y aplica la escala global una vez. La edición en Å del visor introduce el
  radio efectivo y guarda su equivalente antes de escalar.
- Las cámaras guardan orientación, zoom, centro de giro XYZ y desplazamiento
  H/V. El selector Girar/Mover, el arrastre secundario y Mayús + arrastre
  permiten desplazar el encuadre con el ratón. El indicador XYZ proyecta los
  ejes con la misma base que la geometría y Tachyon. El visor conserva las cámaras por POSCAR durante la sesión. La casilla
  **Mostrar contorno de celda** incluye las 12 aristas exteriores tanto en
  el visor como en el render. El panel **Celda** permite elegir las réplicas
  A × B × C, compartidas por el visor, la vista previa y el lote.
- Los presets de iluminación Original, Suave, Contraste y Uniforme usan Tachyon.
  **Original** conserva la dirección y los ajustes de la CLI anterior.
  Se orienta la fuente arrastrando en un disco y eligiendo delante o detrás.
  Los valores de azimut, elevación e intensidad se guardan en el mismo formato
  de presets. **Aplicar y previsualizar** ejecuta Tachyon en segundo plano con
  resolución y muestras reducidas.
- Los presets de escena son archivos JSON versionados que guardan cámaras,
  iluminación, modelo, colores, réplicas, escalas y radios de átomos y enlaces.
- La exportación separa resolución y muestras de calidad. Permite fondo sólido
  o transparente (predeterminado), margen, título y leyenda. El proceso
  informa del color, la máscara y el guardado. El lote combina todos los POSCAR
  con las cámaras seleccionadas y crea destinos únicos sin sobrescribir.
- En **Escala fija** la cámara ortográfica usa la altura real del raster para
  calcular `ZOOM`, de modo que el redondeo de los píxeles conserva la densidad
  elegida en ambos ejes. El PNG guarda `Pixels per Angstrom` y `Structure raster`.
  La alineación lateral usa la altura media de la capa superior de un elemento
  respecto al plano AB y un encuadre común por cámara lateral del lote.

## Colores y radios

Paleta CPK predeterminada, en hexadecimal:

- C `#90908F`
- Ti `#8E98BF`
- S `#E07676`
- Ni `#CD9351`
- O `#DD3B3B`
- H `#F0F1F3`
- Pt `#A8B3BF`

Radios VdW en Å: C 1.70, S 1.80, Ti 2.00, Ni 1.63, H 1.20, O 1.52 y Pt 1.75.
Para space-filling se aplican
los factores visuales C 0.65, S 0.80, Ti 1.00, Ni 1.03 y `--ball-scale` 0.65.
Ball-stick reduce esos radios con `--ball-stick-atom-scale 0.42`; cilindros con
`--bond-radius 0.095 Å`, color neutro `#7C8490` por defecto.

## Reglas geométricas importantes

- Por defecto se renderizan los átomos del archivo. Si se piden réplicas, se
  trasladan copias de esos átomos por múltiplos de los vectores de red y se
  amplía la celda visual. El POSCAR se conserva sin cambios.
- Las coordenadas fraccionarias se conservan como están (`wrap=False`). Algunos
  archivos pueden tener coordenadas fuera del intervalo [0, 1); no envolverlas,
  pues eso las superpone y hace parecer que faltan o se repiten átomos.
- Ball-stick detecta pares dentro de la celda mediante radios covalentes de ASE y
  el factor `--bond-factor` (predeterminado 1.2). Conecta coordenadas directas,
  entre átomos presentes en la escena, incluidas las réplicas explícitas.
- Los enlaces metal-metal se incluyen por defecto. `--exclude-metal-metal` los
  omite opcionalmente si la red resulta demasiado densa.
- La pasada de máscara incluye esferas, enlaces y, si se activa, las aristas
  de la celda para mantener los bordes antialiasados y el fondo transparente.
- No cambiar la paleta CPK ni los valores de espacio lleno al ajustar ball-stick,
  salvo petición explícita; el modelo space-filling debe seguir siendo compatible.

## Preparación del entorno

El paquete requiere Python 3.10 o superior. `python -m pip install .`
instala el icono, las dependencias Python y los comandos `saymol`
(visor) y `saymol-render` (render directo). Conda proporciona Tk y Tachyon
con `environment.yml`. También se puede elegir un ejecutable con
`--tachyon-bin`. La vía directa desde el script sigue disponible.

## Verificación

- Sintaxis: `python3 -m py_compile render_poscar_tachyon.py poscar_viewer.py`.
- En una carpeta temporal, renderiza ambos modelos a 900 px con
  `--aa-samples 2 --ao-samples 8`. Comprueba RGBA, alfa cero en las esquinas
  y el mismo número de átomos que en el POSCAR.
- Comprueba radios de ambos modelos al cambiar la escala y compara un diámetro
  de esfera en el PNG con el radio efectivo del visor y la densidad exportada.
- Prueba con Tachyon varias luces y dos cámaras en un lote de dos estructuras.
  En escala fija, comprueba los metadatos y la misma fila de referencia en las
  imágenes laterales alineadas. Repite con un nombre de salida ocupado y
  verifica que se conserva el archivo existente.
