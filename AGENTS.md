# Instrucciones para Codex

Antes de cambiar código, lee `context.md` y `README.md`. El programa principal es
`render_poscar_tachyon.py`; el motor es el Tachyon incluido en `tachyon-src/`.

## Funcionalidad que debe conservarse

- Mantener los dos modelos seleccionables con `--model`: `space-filling` y
  `ball-stick`. El valor predeterminado es `space-filling`.
- Mantener la paleta CPK predeterminada y permitir sobrescrituras por CLI con
  `--color ELEMENTO=#RRGGBB`.
- Mantener vistas XY cenital (`--elevation 0`) y lateral (`--elevation 90`).
- Mantener PNG RGBA con fondo transparente, AO, sombras Tachyon y antialiasing.
- Mantener el pie de figura separado del área estructural y los sufijos de salida.
- No alterar el contenido de POSCAR/CONTCAR de entrada.

## Geometría y materiales

- Respetar las coordenadas fraccionarias escritas en el archivo. Se usa `wrap=False`
  intencionalmente: algunos archivos contienen coordenadas fuera de [0,1), y envolverlas
  superpone átomos o los hace desaparecer visualmente.
- Replicar átomos únicamente cuando se solicite mediante A × B × C o `--repeat`.
  Ball-stick conecta por distancia directa los átomos presentes en la escena.
- Ball-stick detecta enlaces con radios covalentes de ASE y `--bond-factor` (default
  1.2). Los enlaces metal-metal se incluyen salvo que se pida `--exclude-metal-metal`.
- Mantener los CPK de los átomos en ambos modelos. Los enlaces ball-stick tienen
  material/color propios y deben estar presentes tanto en la escena de color como en la
  escena de máscara blanca usada para calcular el alfa.
- Tachyon no debe producir reflejos por defecto (`--specular 0`).

## Dependencias y ejecutables

- Python 3.10 o superior; dependencias Python en `pyproject.toml`.
  `environment.yml` proporciona Tk y Tachyon para el entorno Conda.
- El script busca Tachyon en `tachyon-src/compile/macosx-thr/tachyon` junto a sí mismo,
  además de `PATH` y `--tachyon-bin`.
- No copies ni incorpores código de otro renderizador; usa la sintaxis de escena y el
  ejecutable Tachyon existentes.

## Verificación de cambios

1. Ejecuta `python3 -m py_compile render_poscar_tachyon.py`.
2. Haz renders rápidos de ambos modelos con un POSCAR de prueba:

   ```bash
   python3 render_poscar_tachyon.py -i "/ruta/a/POSCAR" --model space-filling \
     --pixels 900 --aa-samples 2 --ao-samples 8 --suffix _test -o renders_test
   python3 render_poscar_tachyon.py -i "/ruta/a/POSCAR" --model ball-stick \
     --pixels 900 --aa-samples 2 --ao-samples 8 --suffix _test -o renders_test
   ```

3. Comprueba que los PNG existen, son RGBA, tienen alfa 0 en las esquinas y que
   ball-stick conserva el número de átomos del POSCAR.
4. No sobrescribas ni borres renders anteriores como parte de pruebas; usa una carpeta
   temporal o `renders_test/`.
5. Si cambia el uso o las opciones, actualiza `README.md` y `context.md`.
