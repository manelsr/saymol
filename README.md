# Renderizador de estructuras POSCAR con Tachyon

SayMOL! abre archivos VASP (`POSCAR` y `CONTCAR`), explora su geometría
y genera PNG con el motor de trazado de rayos Tachyon. El visor incluye
réplicas de celda, presets de escena y exportación por lotes.

## Instalación con Conda o Miniforge

Esta vía prepara Python, Tk y Tachyon en un entorno dedicado. Si ya tienes
Conda, ejecuta:

```bash
git clone https://github.com/manelsr/saymol.git
cd saymol
conda env create -f environment.yml
conda activate saymol
python -m pip install .
```

La instalación del paquete añade ASE, NumPy, Pillow, SciPy y
`tkinterdnd2` para el arrastre de archivos. A partir de ahí, puedes abrir
SayMOL! desde cualquier carpeta tras ejecutar `conda activate saymol`:

```bash
saymol
saymol -i "/ruta/al/POSCAR"
saymol-render -i "/ruta/al/POSCAR" --model ball-stick
```

## Instalación con pipx

Si ya tienes Python 3.10 o superior con Tkinter, y Tachyon está en tu
`PATH`, también puedes instalar el comando directamente desde GitHub:

```bash
pipx install "git+https://github.com/manelsr/saymol.git"
pipx ensurepath
```

Abre una Terminal nueva para usar `saymol` y `saymol-render`. Si tienes
Tachyon fuera del `PATH`, indica su ruta con `--tachyon-bin`. Puedes comprobar
Tkinter con `python3 -m tkinter`. Si tienes varios intérpretes, puedes indicarle
a pipx cuál usar con la opción `--python /ruta/a/python3`.

Si ya creaste un lanzador manual `~/.local/bin/saymol`, muévelo o renómbralo
antes de instalar con pipx. Para ver qué lanzador usa tu Terminal, ejecuta
`type -a saymol`.

## Desarrollo desde el código fuente

También puedes usar un entorno virtual con Python 3.10 o superior:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
```

El paquete de Python incluye el icono. Tk y el ejecutable Tachyon se
instalan por separado, o juntos en el entorno de Conda anterior.
La copia local del proyecto también puede ejecutar
`python3 render_poscar_tachyon.py` y, si está disponible, detectar Tachyon
en `tachyon-src/compile/macosx-thr/tachyon`.

## Uso

### Visor interactivo

Abre el visor con un entorno de Python que tenga Tkinter. Compruébalo con
`python3 -m tkinter`. En macOS también puedes usar el Python de un entorno
Conda con Tk instalado.

```bash
saymol -i "/ruta/al/POSCAR"
saymol --model ball-stick
```

En macOS la aplicación se llama **SayMOL!** en el Dock y en la ventana. Usa
`--dock-icon "/ruta/al/logo.png"` para sustituir el icono. Sin `-i`, elige el
archivo con **Abrir POSCAR…**. En la barra principal están el selector de
cámara, **Vista previa rápida** y **Renderizar PNG…**.

También puedes arrastrar un POSCAR o CONTCAR desde el gestor de archivos al
área de la estructura. La instalación del paquete incluye `tkinterdnd2`
para recibir estos archivos.

Cambia el **Idioma** del visor en el panel derecho. Puedes elegir español,
inglés o catalán y la elección se recuerda al volver a abrir SayMOL!.

#### Réplicas de celda

En **Celda**, indica cuántas copias quieres en cada vector de red con **A**,
**B** y **C** y pulsa **Aplicar**. El valor inicial es **1 × 1 × 1**. Para
ampliar una lámina en su plano, usa por ejemplo **2 × 2 × 1**. En una
estructura con vacío, replicar en C también replica esa separación.
**Mostrar contorno de celda** dibuja las aristas exteriores del conjunto.
El visor, la vista previa y la exportación usan el mismo ajuste, que también
se guarda en los presets de escena. El POSCAR de origen queda intacto.

#### Cámaras

En el visor, selecciona **Girar** o **Mover** para elegir qué hace el arrastre
con el botón izquierdo. También puedes desplazar el encuadre con el botón
derecho, el central o **Mayús + arrastre**. La rueda, **+** y **−** ajustan el
zoom ortográfico.
Los botones **XY**, **XZ** e **YZ** usan los planos cartesianos. **a\***,
**b\*** y **c\*** miran perpendicularmente a las caras BC, CA y AB,
respectivamente. El indicador XYZ usa la misma proyección que la estructura
y Tachyon. Un punto indica el eje positivo hacia ti y una cruz, hacia el
fondo. En la vista XY predeterminada, +X apunta a la izquierda y +Y hacia
arriba, según la proyección de Tachyon.

En el panel **Cámaras**, puedes crear, duplicar, renombrar y eliminar vistas.
Cada una recuerda su orientación, zoom, desplazamiento H/V y centro de giro.
Los campos H/V desplazan el centro del encuadre en los ejes de la imagen. Los
campos XYZ desplazan, en Å, el centro de giro respecto al centro de los átomos.
Pulsa **Aplicar** o Enter. **Restablecer** recupera la vista inicial. Al volver
a abrir una estructura de esta sesión recuperas sus cámaras. Para reutilizarlas
en otra sesión o estructura, guarda y carga un preset de escena.

#### Átomos e iluminación

En **Átomos**, elige **CPK (espacio lleno)** o **Bolas y varillas**. Pulsa
la muestra de color de un elemento para cambiarla. La tabla muestra radios
**efectivos** en Å, que son los usados tanto en el visor como en el PNG.
Si escribes un radio y una escala a la vez, el radio escrito es el efectivo
para esa escala. Si después cambias solo la escala global, se vuelven a
escalar los radios de partida, incluidos los personalizados. Cada modelo
conserva sus propios radios y escala. **Restablecer** recupera el color inicial
del elemento y el radio predeterminado del modelo a la escala actual.
En bolas y varillas puedes ajustar también el radio de enlace en Å.

**Iluminación** ofrece **Original**, **Suave**, **Contraste** y **Uniforme**.
Selecciona una luz y pulsa **Editar**. Arrastra el punto en el disco para
colocarla arriba, abajo, a la izquierda o a la derecha de la imagen. Elige
**Delante** o **Detrás** para cambiar de lado respecto a la cámara. El centro
del disco representa una luz que apunta de frente o desde atrás, y el borde
representa una luz lateral. Los campos de azimut y elevación permiten un ajuste
numérico. Puedes regular la potencia, elegir un color y activar o desactivar
cada luz. Al volver a **Personalizada**, se recuperan tus últimos ajustes
durante la sesión.

Usa **Aplicar y previsualizar** para ver el efecto en Tachyon. La vista previa se
calcula en segundo plano a un máximo de 540 px y con menos muestras. La vista
interactiva sirve para encuadrar la geometría.

**Guardar preset…** y **Cargar preset…** guardan y recuperan en JSON el conjunto
de cámaras, la iluminación, el modelo, la paleta, las escalas y los radios por
modelo.

#### Exportación

En **Exportación**, especifica el lado mayor del área estructural en píxeles
y la calidad por separado. **Borrador**, **Estándar** y **Alta** seleccionan
las muestras de antialiasing y oclusión ambiental. En **Avanzado** puedes
editarlas individualmente. Ajusta el margen en Å por lado, el fondo (transparente
por defecto o un color sólido) y el pie de figura. Si habilitas
el título y dejas el campo vacío, se usa el nombre del archivo. Título y leyenda
se dibujan debajo del área estructural. El encuadre y el zoom pueden recortar
la estructura. La barra de estado muestra el progreso del color, la máscara y
el guardado.

**Exportar lote…** permite seleccionar varios POSCAR y las cámaras que quieras
aplicar a todos. Los nombres incorporan la cámara y se desambiguarán sin pisar
los PNG existentes. Con **Escala fija**, el encuadre y los píxeles por Å elegidos
determinan las dimensiones del PNG. Puedes consultar la densidad real en el campo
de metadatos `Pixels per Angstrom`.

Para una serie lateral de Pt(111), crea una cámara con el botón **Lateral AB** y
activa **Alinear las cámaras laterales** en **Escala fija y alineación**. Indica
`Pt` y la tolerancia de la capa. El plano de referencia es la altura media de
los átomos de Pt dentro de esa tolerancia respecto del Pt más alto, medida en la
normal al plano AB. Las imágenes de una misma cámara lateral comparten encuadre
y la capa queda en la misma fila. Puedes incluir cámaras cenitales en el mismo
lote. Para comparar cámaras y estructuras a una única densidad, activa además
**Escala fija**.

### Render directo por terminal

Indica la ruta del POSCAR. `space-filling` es el modelo predeterminado; elige
`ball-stick` para mostrar esferas CPK y cilindros de enlace:

```bash
saymol-render -i "/ruta/al/POSCAR" --elevation 0 --suffix _top
saymol-render -i "/ruta/al/POSCAR" --elevation 90 --suffix _side
saymol-render -i "/ruta/al/POSCAR" --model ball-stick --elevation 0 --suffix _top
saymol-render -i "/ruta/al/POSCAR" --model ball-stick --elevation 90 --suffix _side
```

Con los comandos instalados, los PNG transparentes se guardan en
`renders_tachyon/` dentro de la carpeta de trabajo. Usa `-o` para elegir
otra salida. Por
defecto se muestran los átomos enumerados en el POSCAR. Ball-stick detecta
enlaces por distancia directa con el factor covalente `1.2`. Sus radios por defecto
son `--ball-stick-atom-scale 0.42` y `--bond-radius 0.095` Å. Todos los enlaces detectados,
incluidos los metal-metal, se muestran por defecto; `--exclude-metal-metal` permite
ocultarlos si la red queda demasiado densa. Consulta `saymol-render --help`
para ver todas las opciones.

Añade `--show-cell` para incluir la celda unidad en el PNG o abrir el visor con
la casilla activada.

Para renderizar una celda replicada, añade `--repeat 2 2 1`. El PNG lleva el
sufijo `_2x2x1` para distinguirlo del render de la celda original.
