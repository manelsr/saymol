# Contexto del proyecto: renderizado POSCAR con Tachyon

## Objetivo

Programa Python para representar estructuras atómicas leídas de archivos VASP
(`POSCAR`, `CONTCAR`) usando el ejecutable Tachyon. Produce PNG transparentes con
vista cenital XY o lateral y permite elegir entre espacio lleno y bolas-y-varillas.

## Archivos principales

- `render_poscar_tachyon.py`: programa principal.
- `poscar_viewer.py`: ventana Tkinter para elegir la orientación y guardar el PNG.
- `poscar_icon.png`: icono predeterminado del visor, reemplazable con `--dock-icon`.
- `AGENTS.md`: instrucciones de desarrollo que Codex debe leer antes de modificarlo.
- `requirements.txt`: dependencias Python: ASE, NumPy y Pillow.
- `README.md`: preparación y comandos de uso.
- `PROMPT_PARA_AGENTE.md`: plantilla de prompt para solicitar renders a un agente.
- `PROMPT_CODEX_DESARROLLO.md`: prompt reutilizable para pedir cambios de código a Codex.
- `tachyon-src/`: código fuente Tachyon, su licencia y el ejecutable compilado
  `tachyon-src/compile/macosx-thr/tachyon` para macOS Apple Silicon.
- `renders_tachyon/`: salida PNG predeterminada; se crea al renderizar.

Usar la carpeta actual como proyecto. El `renders.zip` que pueda estar en ella es
una copia anterior y puede no contener los últimos cambios; no usarlo como paquete
actual.

## Uso del CLI

```bash
python3 render_poscar_tachyon.py -i "/ruta/al/POSCAR" --model space-filling --elevation 0
python3 render_poscar_tachyon.py -i "/ruta/al/POSCAR" --model ball-stick --elevation 0
```

- `--model space-filling` es el predeterminado.
- `--model ball-stick` crea cilindros de enlace además de las esferas.
- `--elevation 0` es top view XY; `--elevation 90` es side view.
- `--suffix _top` y `--suffix _side` añaden etiquetas al nombre del PNG.
- `--color C=#5077b5` sobrescribe el color C solo para esa ejecución.
- `--output-dir` cambia la carpeta de salida.

Los renders tienen fondo RGBA transparente y Tachyon aplica antialiasing por
supersampling, luz direccional, sombras y ambient occlusion.

## Visor interactivo

- `python3 render_poscar_tachyon.py --viewer -i "/ruta/al/POSCAR"` abre el visor.
- El visor necesita Tkinter y permite abrir otro POSCAR desde la ventana.
- El arrastre orbita alrededor del centro de los átomos. Los botones XY, XZ,
  YZ y las normales a*, b*, c* ajustan la orientación de la cámara.
- El indicador XYZ proyecta los ejes cartesianos con la misma orientación.
  La casilla Mostrar celda unidad y la opción `--show-cell` incluyen las 12
  aristas de la celda real del POSCAR en la vista previa y el render.
- El visor perfila las esferas. Los botones + y − y el desplazamiento ajustan
  el zoom, y Restablecer vista recupera la orientación y el zoom iniciales.
- El selector de elemento y Cambiar color… actualizan la paleta de la sesión.
- El selector de modelo alterna entre CPK (espacio lleno) y bolas y varillas.
  Cada modelo tiene una escala de esferas propia. El radio de enlace se ajusta
  en Å en bolas y varillas.
- La vista previa y el render comparten la geometría, los ejes de cámara y el
  encuadre. El botón de render captura el modelo, los radios, la orientación,
  el zoom y los colores actuales y permite elegir la ruta del PNG.
- El visor lee en directo los porcentajes de Tachyon para el color y la
  máscara de transparencia. Después muestra el estado de guardado del PNG.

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

- Se deben renderizar exactamente los átomos cuyas coordenadas aparecen en el
  archivo; no añadir réplicas periódicas de la celda.
- Las coordenadas fraccionarias se conservan como están (`wrap=False`). Algunos
  archivos pueden tener coordenadas fuera del intervalo [0, 1); no envolverlas,
  pues eso las superpone y hace parecer que faltan o se repiten átomos.
- Ball-stick detecta pares dentro de la celda mediante radios covalentes de ASE y
  el factor `--bond-factor` (predeterminado 1.2). Conecta coordenadas directas,
  sin enlaces mínimo-imagen hacia átomos no listados.
- Los enlaces metal-metal se incluyen por defecto. `--exclude-metal-metal` los
  omite opcionalmente si la red resulta demasiado densa.
- La pasada de máscara incluye esferas, enlaces y, si se activa, las aristas
  de la celda para mantener los bordes antialiasados y el fondo transparente.
- No cambiar la paleta CPK ni los valores de espacio lleno al ajustar ball-stick,
  salvo petición explícita; el modelo space-filling debe seguir siendo compatible.

## Preparación del entorno

Python 3.10 o superior. Crear un virtualenv e instalar `requirements.txt` según
`README.md`. El Tachyon incluido está compilado para macOS Apple Silicon; para otra
arquitectura, recompilar Tachyon desde `tachyon-src` y pasarlo con `--tachyon-bin` si
el script no lo detecta automáticamente.

## Verificación

- Sintaxis: `python3 -m py_compile render_poscar_tachyon.py`.
- Render smoke test: POSCAR de entrada, `--pixels 800`, cada modelo y una pasada de
  máscara transparente; confirmar que se crea un PNG RGBA con alfa 0 en las esquinas.
- Revisar siempre que ball-stick mantiene el número de átomos del POSCAR y no añade
  copias periódicas.
