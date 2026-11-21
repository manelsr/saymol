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
