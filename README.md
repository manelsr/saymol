# Renderizador de estructuras POSCAR con Tachyon

Este directorio incluye `render_poscar_tachyon.py`, las dependencias de Python y el
código fuente del motor Tachyon. El ejecutable incluido es para **macOS Apple Silicon**;
el script lo localiza automáticamente en `tachyon-src/compile/macosx-thr/tachyon`.
Tachyon es software libre; su código y licencia están dentro de `tachyon-src/`.
Para contexto del proyecto y prompts reutilizables, consulta `context.md`,
`PROMPT_PARA_AGENTE.md` y `PROMPT_CODEX_DESARROLLO.md`. Codex debe leer también
`AGENTS.md` antes de implementar cambios.

## Preparación

Se necesita Python 3.10 o superior. En macOS/Linux, abre Terminal en este directorio y crea un entorno:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

El Tachyon incluido funciona en Mac Apple Silicon. En otro Mac, recompila desde el código
fuente con `make -C tachyon-src/unix macosx-thr`. En Linux x86-64, compila con
`make -C tachyon-src/unix linux-64-thr` y pasa el ejecutable mediante `--tachyon-bin`.

## Uso

### Visor interactivo

Abre el visor con un entorno de Python que tenga Tkinter. Compruébalo con
`python3 -m tkinter`. En macOS también puedes usar el Python de un entorno
Conda con Tk instalado.

```bash
python3 render_poscar_tachyon.py --viewer -i "/ruta/al/POSCAR"
python3 render_poscar_tachyon.py --viewer --model ball-stick
```

Sin `-i`, selecciona el archivo con **Abrir POSCAR…**. Arrastra con el botón
izquierdo para girar alrededor del centro de la estructura. Los botones
**XY**, **XZ** e **YZ** usan los planos cartesianos. **a\***, **b\*** y
**c\*** miran perpendicularmente a las caras BC, CA y AB de la celda,
respectivamente, también para celdas oblicuas.
El indicador XYZ de la esquina inferior izquierda gira con la vista. Un
punto indica que el eje apunta hacia ti y una cruz que apunta hacia el fondo.
Marca **Mostrar celda unidad** para dibujar las 12 aristas del POSCAR tanto
en la vista previa como en el PNG, con la altura de vacío que tenga la celda.

Usa **+**, **−** o el desplazamiento del ratón o trackpad sobre la estructura
para acercar o alejar el encuadre. **Restablecer vista** recupera la orientación
con la que abriste el POSCAR y el zoom al 100 %. Para cambiar el color de una
especie, selecciónala en **Elemento** y pulsa **Cambiar color…**. Los cambios de
color se mantienen durante la sesión.

En **Modelo** puedes alternar entre **CPK (espacio lleno)** y **Bolas y
varillas**. **Escala de esferas (×)** multiplica los radios de partida del
modelo. Cada modelo conserva su escala durante la sesión. En **Bolas y
varillas**, **Radio de enlaces (Å)** ajusta el grosor de los cilindros. Pulsa
**Aplicar** o Enter para ver los cambios en el visor.

Pulsa **Renderizar PNG…** y elige una carpeta y un nombre de archivo. Tachyon
usa el modelo, los radios, el ángulo, el zoom y los colores que tengas al
pulsar el botón. El zoom
puede recortar átomos en el borde del encuadre. Las esferas del visor llevan
contornos para distinguir los átomos que se superponen. El PNG conserva la
iluminación, las sombras y la transparencia de Tachyon. Las opciones de CLI
como `--model`, `--color`,
`--pixels` y `--output-dir` también se pueden pasar con `--viewer`.

La barra de estado muestra el porcentaje de cada pasada de Tachyon, primero
el color y después la máscara de transparencia. A continuación indica que
se está guardando el PNG.

En macOS, el visor muestra su icono en el Dock mientras está abierto. Usa
`--dock-icon` con un PNG si quieres mostrar tu propio logo.

```bash
python3 render_poscar_tachyon.py --viewer --dock-icon "/ruta/al/logo.png"
```

### Render directo por terminal

Indica la ruta del POSCAR. `space-filling` es el modelo predeterminado; elige
`ball-stick` para mostrar esferas CPK y cilindros de enlace:

```bash
python3 render_poscar_tachyon.py -i "/ruta/al/POSCAR" --elevation 0 --suffix _top
python3 render_poscar_tachyon.py -i "/ruta/al/POSCAR" --elevation 90 --suffix _side
python3 render_poscar_tachyon.py -i "/ruta/al/POSCAR" --model ball-stick --elevation 0 --suffix _top
python3 render_poscar_tachyon.py -i "/ruta/al/POSCAR" --model ball-stick --elevation 90 --suffix _side
```

Los PNG transparentes se guardan en `renders_tachyon/` junto al programa. Ball-stick
muestra exactamente los átomos enumerados en el POSCAR, sin réplicas periódicas, y
detecta enlaces dentro de la celda con el factor covalente `1.2`. Sus radios por defecto
son `--ball-stick-atom-scale 0.42` y `--bond-radius 0.095` Å. Todos los enlaces detectados,
incluidos los metal-metal, se muestran por defecto; `--exclude-metal-metal` permite
ocultarlos si la red queda demasiado densa. Consulta `python3 render_poscar_tachyon.py --help`
para ver todas las opciones.

Añade `--show-cell` para incluir la celda unidad en el PNG o abrir el visor con
la casilla activada.
