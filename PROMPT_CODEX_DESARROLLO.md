# Prompt reutilizable para desarrollar el renderizador con Codex

Copia este prompt en Codex y reemplaza `[CAMBIO SOLICITADO]`:

```text
Trabaja en esta carpeta como agente de programación. Antes de editar, lee
AGENTS.md, context.md y README.md. Implementa el siguiente cambio en el proyecto:

[CAMBIO SOLICITADO]

No te limites a proponer un plan: modifica el código, ejecuta las comprobaciones y
resume qué cambiaste y cómo usarlo. Conserva las opciones space-filling y ball-stick,
los colores CPK, las coordenadas exactas de los átomos del POSCAR (sin crear réplicas
periódicas) y el fondo PNG transparente. No modifiques POSCAR ni CONTCAR.

Comprueba primero la sintaxis con `python3 -m py_compile render_poscar_tachyon.py`.
Si el cambio afecta al render, prueba ambos modelos a resolución reducida y guarda
las pruebas en `renders_test/`, sin sobrescribir imágenes del usuario.
```
