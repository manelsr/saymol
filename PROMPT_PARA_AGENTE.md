# Prompt para pedir un render a un agente

Copia este prompt y completa la ruta y el estilo que necesites:

```text
Usa el renderizador Tachyon de esta carpeta. Lee README.md y trabaja con
render_poscar_tachyon.py; no escribas otro renderizador ni modifiques los archivos
POSCAR de entrada.

POSCAR de entrada: /ruta/completa/al/POSCAR
Modelo: [space-filling o ball-stick]
Vistas: [top, side o ambas]
Colores personalizados: [ninguno o ELEMENTO=#RRGGBB]

Genera los PNG transparentes en renders_tachyon/ junto al programa. Para top usa
--elevation 0; para side usa --elevation 90. Conserva la paleta CPK predeterminada,
salvo que indique otros colores. En ball-stick muestra solo los átomos enumerados en
el POSCAR, sin réplicas periódicas. Al terminar, comprueba que los PNG existen y
devuélveme sus rutas exactas.
```

Ejemplo breve:

```text
Renderiza /Users/ana/calculos/CONTCAR en ball-stick, vistas top y side, manteniendo
los colores CPK. Guarda los PNG en renders_tachyon/ y dime las rutas generadas.
```
