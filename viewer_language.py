"""Language preference and text catalog for the Tk viewer."""

import os
import sys
from pathlib import Path


LANGUAGES = {"es": "Español", "en": "English", "ca": "Català"}
_language = "es"

_TRANSLATIONS = {
    "Idioma": ("Language", "Idioma"),
    "Abrir POSCAR…": ("Open POSCAR…", "Obre POSCAR…"),
    "Abrir POSCAR": ("Open POSCAR", "Obre POSCAR"),
    "Cámara": ("Camera", "Càmera"),
    "Cámaras": ("Cameras", "Càmeres"),
    "Renderizar PNG…": ("Render PNG…", "Renderitza PNG…"),
    "Vista previa rápida": ("Quick preview", "Previsualització ràpida"),
    "Abre un POSCAR para empezar.": ("Open a POSCAR to get started.", "Obre un POSCAR per començar."),
    "Cargar preset…": ("Load preset…", "Carrega un preajust…"),
    "Guardar preset…": ("Save preset…", "Desa el preajust…"),
    "Celda": ("Cell", "Cel·la"),
    "Iluminación": ("Lighting", "Il·luminació"),
    "Átomos": ("Atoms", "Àtoms"),
    "Exportación": ("Export", "Exportació"),
    "Girar": ("Rotate", "Gira"),
    "Mover": ("Pan", "Desplaça"),
    "Arrastre derecho o Mayús + arrastre para mover": (
        "Right-drag or Shift-drag to pan", "Arrossega amb el botó dret o amb Maj per desplaçar",
    ),
    "Arrastra un archivo POSCAR o CONTCAR cada vez.": (
        "Drop one POSCAR or CONTCAR file at a time.", "Arrossega un sol fitxer POSCAR o CONTCAR cada vegada.",
    ),
    "Arrastrar archivos no disponible: {error}": (
        "File drop is unavailable: {error}", "No es poden arrossegar fitxers: {error}",
    ),
    "Visor POSCAR": ("POSCAR viewer", "Visor POSCAR"),
    "Nueva": ("New", "Nova"),
    "Duplicar": ("Duplicate", "Duplica"),
    "Renombrar": ("Rename", "Canvia el nom"),
    "Eliminar": ("Delete", "Elimina"),
    "Encuadre (Å)": ("Pan (Å)", "Enquadrament (Å)"),
    "Centro de giro (Å)": ("Pivot (Å)", "Centre de gir (Å)"),
    "Lateral AB": ("AB side", "Lateral AB"),
    "Restablecer": ("Reset", "Restableix"),
    "Aplicar": ("Apply", "Aplica"),
    "Desplazamiento de cámara (Å)": ("Camera offset (Å)", "Desplaçament de la càmera (Å)"),
    "Nombre de cámara": ("Camera name", "Nom de la càmera"),
    "Usa un nombre de cámara único y no vacío.": (
        "Enter a unique, nonempty camera name.", "Introdueix un nom de càmera únic i no buit.",
    ),
    "{name} copia": ("{name} copy", "{name} còpia"),
    "Nueva cámara": ("New camera", "Càmera nova"),
    "Duplicar cámara": ("Duplicate camera", "Duplica la càmera"),
    "Renombrar cámara": ("Rename camera", "Canvia el nom de la càmera"),
    "Ya existe una cámara con ese nombre.": ("A camera with that name already exists.", "Ja existeix una càmera amb aquest nom."),
    "La escena necesita al menos una cámara.": ("The scene needs at least one camera.", "L’escena necessita com a mínim una càmera."),
    "Inicial": ("Initial", "Inicial"),
    "Libre": ("Free view", "Vista lliure"),
    "Suave": ("Soft", "Suau"),
    "Contraste": ("Contrast", "Contrast"),
    "Uniforme": ("Even", "Uniforme"),
    "Personalizada": ("Custom", "Personalitzada"),
    "Iluminación original de SayMOL.": ("SayMOL’s original lighting.", "Il·luminació original de SayMOL."),
    "Luz principal y relleno para suavizar las sombras.": (
        "Key and fill lights for softer shadows.", "Llum principal i de farciment per suavitzar les ombres.",
    ),
    "Una luz oblicua para marcar el relieve.": ("One angled light to emphasize depth.", "Una llum obliqua per remarcar el relleu."),
    "Varias luces para reducir las zonas oscuras.": ("Several lights to reduce dark areas.", "Diversos llums per reduir les zones fosques."),
    "Las luces se orientan respecto a la pantalla y siguen a la cámara.": (
        "Light directions are relative to the screen and follow the camera.",
        "Els llums s’orienten respecte a la pantalla i segueixen la càmera.",
    ),
    "Luz": ("Light", "Llum"),
    "Activa": ("On", "Activa"),
    "Lado": ("Side", "Costat"),
    "Potencia": ("Power", "Potència"),
    "Color": ("Color", "Color"),
    "Añadir": ("Add", "Afegeix"),
    "Editar": ("Edit", "Edita"),
    "Activar": ("Enable", "Activa"),
    "Desactivar": ("Disable", "Desactiva"),
    "Sí": ("Yes", "Sí"),
    "No": ("No", "No"),
    "Frontal": ("Front", "Frontal"),
    "Trasera": ("Back", "Posterior"),
    "Lateral": ("Side", "Lateral"),
    "Añadir luz": ("Add light", "Afegeix una llum"),
    "Editar luz": ("Edit light", "Edita la llum"),
    "Arrastra el punto para orientar la luz respecto a la cámara.": (
        "Drag the point to aim the light relative to the camera.",
        "Arrossega el punt per orientar la llum respecte a la càmera.",
    ),
    "Arriba": ("Top", "Dalt"),
    "Abajo": ("Bottom", "Baix"),
    "Izq.": ("Left", "Esq."),
    "Der.": ("Right", "Dreta"),
    "Delante": ("Front", "Davant"),
    "Detrás": ("Behind", "Darrere"),
    "Azimut": ("Azimuth", "Azimut"),
    "Elevación": ("Elevation", "Elevació"),
    "Azimut (°)": ("Azimuth (°)", "Azimut (°)"),
    "Elevación (°)": ("Elevation (°)", "Elevació (°)"),
    "Intensidad": ("Intensity", "Intensitat"),
    "Potencia (%)": ("Power (%)", "Potència (%)"),
    "Color de la luz": ("Light color", "Color de la llum"),
    "Luz direccional": ("Directional light", "Llum direccional"),
    "Cancelar": ("Cancel", "Cancel·la"),
    "Aplicar y previsualizar": ("Apply and preview", "Aplica i previsualitza"),
    "Modelo": ("Model", "Model"),
    "CPK (espacio lleno)": ("CPK (space-filling)", "CPK (espai ple)"),
    "Bolas y varillas": ("Ball-and-stick", "Boles i varetes"),
    "Escala global (×)": ("Overall scale (×)", "Escala global (×)"),
    "Radio de enlace (Å)": ("Bond radius (Å)", "Radi d’enllaç (Å)"),
    "La tabla muestra el radio efectivo con la escala actual.": (
        "The table shows effective radii at the current scale.",
        "La taula mostra els radis efectius amb l’escala actual.",
    ),
    "Aplicar radios y escala": ("Apply radii and scale", "Aplica radis i escala"),
    "Elemento": ("Element", "Element"),
    "Radio (Å)": ("Radius (Å)", "Radi (Å)"),
    "Mostrar contorno de celda": ("Show cell outline", "Mostra el contorn de la cel·la"),
    "Réplicas en {axis}": ("Repeats along {axis}", "Rèpliques en {axis}"),
    "La escala global": ("Overall scale", "L’escala global"),
    "El radio de enlace": ("Bond radius", "El radi d’enllaç"),
    "El radio de {symbol}": ("{symbol} radius", "El radi de {symbol}"),
    "Color de {symbol}": ("{symbol} color", "Color de {symbol}"),
    "Lado mayor (px)": ("Longest side (px)", "Costat més llarg (px)"),
    "Calidad": ("Quality", "Qualitat"),
    "Borrador": ("Draft", "Esborrany"),
    "Estándar": ("Standard", "Estàndard"),
    "Alta": ("High", "Alta"),
    "Margen (Å por lado)": ("Margin (Å per side)", "Marge (Å per costat)"),
    "Fondo": ("Background", "Fons"),
    "Transparente": ("Transparent", "Transparent"),
    "Sólido": ("Solid", "Sòlid"),
    "Color…": ("Color…", "Color…"),
    "Título": ("Title", "Títol"),
    "Leyenda de elementos": ("Element legend", "Llegenda d’elements"),
    "Avanzado": ("Advanced", "Avançat"),
    "Antialiasing (muestras)": ("Antialiasing (samples)", "Antialiàsing (mostres)"),
    "Oclusión ambiental (muestras)": ("Ambient occlusion (samples)", "Oclusió ambiental (mostres)"),
    "0 desactiva el ajuste.": ("Set to 0 to disable the setting.", "0 desactiva l’ajust."),
    "Escala fija y alineación": ("Fixed scale and alignment", "Escala fixa i alineació"),
    "Escala fija": ("Fixed scale", "Escala fixa"),
    "Píxeles por Å": ("Pixels per Å", "Píxels per Å"),
    "Alinear las cámaras laterales": ("Align side cameras", "Alinea les càmeres laterals"),
    "Elemento de la capa superior": ("Top-layer element", "Element de la capa superior"),
    "Tolerancia de capa (Å)": ("Layer tolerance (Å)", "Tolerància de capa (Å)"),
    "Con escala fija, el encuadre y los píxeles por Å determinan el tamaño del PNG.": (
        "At fixed scale, the frame and pixels per Å determine the PNG size.",
        "Amb escala fixa, l’enquadrament i els píxels per Å determinen la mida del PNG.",
    ),
    "Aplicar encuadre": ("Apply framing", "Aplica l’enquadrament"),
    "Exportar lote…": ("Batch export…", "Exporta el lot…"),
    "Fondo sólido del PNG": ("Solid PNG background", "Fons sòlid del PNG"),
    "La escala fija": ("Fixed scale", "L’escala fixa"),
    "La tolerancia de capa": ("Layer tolerance", "La tolerància de capa"),
    "El lado mayor (px)": ("Longest side (px)", "El costat més llarg (px)"),
    "El antialiasing": ("Antialiasing", "L’antialiàsing"),
    "La oclusión ambiental": ("Ambient occlusion", "L’oclusió ambiental"),
    "El margen": ("Margin", "El marge"),
    "Indica un símbolo químico válido para la capa de referencia.": (
        "Enter a valid element symbol for the reference layer.", "Introdueix un símbol químic vàlid per a la capa de referència.",
    ),
    "No se pudo abrir {name}: {error}": ("Could not open {name}: {error}", "No s’ha pogut obrir {name}: {error}"),
    "{source}  ·  {count} átomos  ·  {copies}  ·  {model}": (
        "{source}  ·  {count} atoms  ·  {copies}  ·  {model}", "{source}  ·  {count} àtoms  ·  {copies}  ·  {model}",
    ),
    "Arrastra aquí un POSCAR o CONTCAR": ("Drop a POSCAR or CONTCAR here", "Arrossega aquí un POSCAR o CONTCAR"),
    "Abre un POSCAR o CONTCAR": ("Open a POSCAR or CONTCAR", "Obre un POSCAR o CONTCAR"),
    "Guardar render": ("Save render", "Desa el renderitzat"),
    "Usa la extensión .png.": ("Use the .png extension.", "Fes servir l’extensió .png."),
    "Seleccionar POSCAR para el lote": ("Select POSCAR files for the batch", "Selecciona els POSCAR del lot"),
    "Cámaras del lote": ("Batch cameras", "Càmeres del lot"),
    "{count} estructuras · selecciona las cámaras": (
        "{count} structures · select the cameras", "{count} estructures · selecciona les càmeres",
    ),
    "Exportar lote": ("Batch export", "Exporta el lot"),
    "Selecciona al menos una cámara.": ("Select at least one camera.", "Selecciona com a mínim una càmera."),
    "Carpeta de salida": ("Output folder", "Carpeta de sortida"),
    "Elegir carpeta y exportar…": ("Choose folder and export…", "Tria una carpeta i exporta…"),
    "Preparando escenas de Tachyon…": ("Preparing Tachyon scenes…", "S’estan preparant les escenes de Tachyon…"),
    "Máscara de transparencia": ("Transparency mask", "Màscara de transparència"),
    "Guardando PNG…": ("Saving PNG…", "S’està desant el PNG…"),
    "El render se interrumpió.": ("Rendering was interrupted.", "S’ha interromput el renderitzat."),
    "Error de renderizado": ("Rendering error", "Error de renderitzat"),
    "Vista previa Tachyon lista.": ("Tachyon preview is ready.", "La previsualització de Tachyon està a punt."),
    "PNG guardado en {path}": ("PNG saved to {path}", "S’ha desat el PNG a {path}"),
    "{count} PNG guardados en {path}": ("{count} PNGs saved to {path}", "S’han desat {count} PNG a {path}"),
    "{name} · {written}/{total} PNG guardados. {error}": (
        "{name} · {written}/{total} PNGs saved. {error}", "{name} · {written}/{total} PNG desats. {error}",
    ),
    "Vista previa rápida · Tachyon": ("Quick preview · Tachyon", "Previsualització ràpida · Tachyon"),
    "Guardar preset de escena": ("Save scene preset", "Desa el preajust de l’escena"),
    "Cargar preset de escena": ("Load scene preset", "Carrega un preajust d’escena"),
    "Preset JSON": ("JSON preset", "Preajust JSON"),
    "Preset guardado en {path}": ("Preset saved to {path}", "S’ha desat el preajust a {path}"),
    "Preset cargado desde {path}": ("Preset loaded from {path}", "S’ha carregat el preajust des de {path}"),
    "Este archivo no contiene un preset de escena compatible.": (
        "This file does not contain a compatible scene preset.", "Aquest fitxer no conté cap preajust d’escena compatible.",
    ),
    "El preset contiene una cámara sin nombre.": ("The preset contains an unnamed camera.", "El preajust conté una càmera sense nom."),
    "Cámara «{name}»": ("Camera “{name}”", "Càmera «{name}»"),
    "Dirección": ("Direction", "Direcció"),
    "Vertical": ("Up vector", "Vertical"),
    "Orientación inválida para la cámara «{name}».": (
        "Invalid orientation for camera “{name}”.", "L’orientació de la càmera «{name}» no és vàlida.",
    ),
    "Encuadre": ("Pan", "Enquadrament"),
    "Centro de giro": ("Pivot", "Centre de gir"),
    "La cámara activa o el modelo del preset no son válidos.": (
        "The active camera or the preset model is invalid.", "La càmera activa o el model del preajust no són vàlids.",
    ),
    "Iluminación actual": ("Current lighting", "Il·luminació actual"),
    "Color de luz": ("Light color", "Color de la llum"),
    "Luz ambiental": ("Ambient light", "Llum ambiental"),
    "Luz directa": ("Direct light", "Llum directa"),
    "Colores": ("Colors", "Colors"),
    "Escala global": ("Overall scale", "Escala global"),
    "Radio de {symbol}": ("{symbol} radius", "Radi de {symbol}"),
    "Radios": ("Radii", "Radis"),
    "Radio de enlace": ("Bond radius", "Radi d’enllaç"),
    "Radios de partida": ("Base radii", "Radis inicials"),
    "Escala CPK inicial": ("Initial CPK scale", "Escala CPK inicial"),
    "Escala inicial de bolas": ("Initial ball scale", "Escala inicial de les boles"),
    "{label} debe ser un número.": ("{label} must be a number.", "{label} ha de ser un nombre."),
    "{label} está fuera del intervalo permitido.": (
        "{label} is outside the allowed range.", "{label} és fora de l’interval permès.",
    ),
    "{label} debe ser mayor que cero.": ("{label} must be greater than zero.", "{label} ha de ser superior a zero."),
    "{label} debe ser un número entero.": ("{label} must be an integer.", "{label} ha de ser un nombre enter."),
    "{label} debe ser un objeto JSON.": ("{label} must be a JSON object.", "{label} ha de ser un objecte JSON."),
    "{label} debe tener {size} valores.": ("{label} must have {size} values.", "{label} ha de tenir {size} valors."),
    "El plano de celda AB no tiene una normal definida.": (
        "The AB cell plane has no defined normal.", "El pla AB de la cel·la no té una normal definida.",
    ),
    "El plano de celda de {plane} no tiene una normal definida.": (
        "The cell plane for {plane} has no defined normal.", "El pla de la cel·la de {plane} no té una normal definida.",
    ),
    "La cámara «{name}» debe ser lateral al plano AB en todos los POSCAR.": (
        "Camera “{name}” must be an AB side view in every POSCAR.",
        "La càmera «{name}» ha de ser lateral al pla AB en tots els POSCAR.",
    ),
    "Para alinear el lote, incluye una cámara lateral al plano AB.": (
        "To align the batch, include an AB side camera.", "Per alinear el lot, inclou una càmera lateral al pla AB.",
    ),
    "No se pudo abrir la ventana del visor: {error}": (
        "Could not open the viewer: {error}", "No s’ha pogut obrir la finestra del visor: {error}",
    ),
    "No se pudo cargar el icono del visor: {error}": (
        "Could not load the viewer icon: {error}", "No s’ha pogut carregar la icona del visor: {error}",
    ),
}


def set_language(language: str) -> None:
    global _language
    _language = language if language in LANGUAGES else "es"


def tr(message: str, **values: object) -> str:
    if message[:3] in ("▾  ", "▸  "):
        return message[:3] + tr(message[3:], **values)
    if _language != "es" and message in _TRANSLATIONS:
        message = _TRANSLATIONS[message][0 if _language == "en" else 1]
    return message.format(**values) if values else message


def _settings_path() -> Path:
    config = os.environ.get("XDG_CONFIG_HOME") or os.environ.get("APPDATA")
    if config:
        directory = Path(config)
    elif sys.platform == "darwin":
        directory = Path.home() / "Library" / "Application Support"
    else:
        directory = Path.home() / ".config"
    return directory / "SayMOL" / "language"


def load_language() -> str:
    try:
        language = _settings_path().read_text(encoding="utf-8").strip()
    except OSError:
        return "es"
    return language if language in LANGUAGES else "es"


def save_language(language: str) -> None:
    try:
        path = _settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(language + "\n", encoding="utf-8")
    except OSError:
        pass  # The language remains active for this session.
