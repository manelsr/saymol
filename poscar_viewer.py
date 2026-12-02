"""Interactive orthographic preview for the POSCAR renderer."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import tempfile
import tkinter as tk
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from queue import Empty, SimpleQueue
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk
from weakref import WeakKeyDictionary

import numpy as np
from ase.data import atomic_numbers
from PIL import Image, ImageTk

if __package__:
    from .viewer_language import LANGUAGES, load_language, save_language, set_language, tr
    from .render_poscar_tachyon import (
        CELL_COLOR, FALLBACK_COLOR, LIGHTING_PRESETS, QUALITY_PRESETS, UNIT_REPEAT, Camera, CameraOrientation,
        DirectionalLight, Lighting, camera_frame, elevation_orientation, hex_rgb, original_lighting,
        raster_frame, read_structure, repeat_suffix, unit_cell_edges, validate_repeat,
    )
else:
    from viewer_language import LANGUAGES, load_language, save_language, set_language, tr
    from render_poscar_tachyon import (
        CELL_COLOR, FALLBACK_COLOR, LIGHTING_PRESETS, QUALITY_PRESETS, UNIT_REPEAT, Camera, CameraOrientation,
        DirectionalLight, Lighting, camera_frame, elevation_orientation, hex_rgb, original_lighting,
        raster_frame, read_structure, repeat_suffix, unit_cell_edges, validate_repeat,
    )


FRAME_SURROUND = "#e3e7ed"
AXIS_COLORS = ("#b5293e", "#267647", "#235fba")
DEFAULT_DOCK_ICON = Path(__file__).with_name("poscar_icon.png")
PROGRESS_LABELS = {"color": "Color", "mask": "Máscara de transparencia", "save": "Guardando PNG…"}
MODEL_NAMES = {"space-filling": "CPK (espacio lleno)", "ball-stick": "Bolas y varillas"}
LIGHT_CHOICES = ("Original", *LIGHTING_PRESETS, "Personalizada")
QUALITY_CHOICES = (*QUALITY_PRESETS, "Personalizada")
BACKGROUND_CHOICES = ("Transparente", "Sólido")


def plane_orientation(plane: str, cell: np.ndarray) -> CameraOrientation:
    if plane == "XY":
        return elevation_orientation(0)
    if plane == "XZ":
        return elevation_orientation(90)
    if plane == "YZ":
        return CameraOrientation(np.array([-1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0]))
    if plane == "Lateral AB":
        up = np.cross(*cell[:2])
        length = np.linalg.norm(up)
        if length <= 1e-12:
            raise ValueError(tr("El plano de celda AB no tiene una normal definida."))
        if up @ cell[2] < 0:
            up = -up
        return CameraOrientation(cell[1] / np.linalg.norm(cell[1]), up / length)

    axis = ("a*", "b*", "c*").index(plane)
    first, second = cell[(axis + 1) % 3], cell[(axis + 2) % 3]
    normal = np.cross(first, second)
    length = float(np.linalg.norm(normal))
    if length <= 1e-12:
        raise ValueError(tr("El plano de celda de {plane} no tiene una normal definida.", plane=plane))
    if normal @ cell[axis] < 0:
        normal = -normal
    up = cell[1] if axis == 2 else cell[2]
    return CameraOrientation(-normal / length, up / np.linalg.norm(up))


def rotate_camera(camera: CameraOrientation, dx: int, dy: int) -> CameraOrientation:
    yaw, pitch = dx * 0.01, -dy * 0.01
    view = math.cos(yaw) * camera.view + math.sin(yaw) * camera.right
    up = math.cos(pitch) * camera.up - math.sin(pitch) * view
    view = math.cos(pitch) * view + math.sin(pitch) * camera.up
    view /= np.linalg.norm(view)
    right = np.cross(up, view)
    right /= np.linalg.norm(right)
    return CameraOrientation(view, np.cross(view, right))


def light_angles(right: float, up: float, behind: bool) -> tuple[float, float]:
    """Map a position on a unit disk to a source on the chosen hemisphere."""
    distance = math.hypot(right, up)
    if distance > 1:
        right, up = right / distance, up / distance
    front = math.sqrt(max(0.0, 1 - right**2 - up**2))
    return math.degrees(math.atan2(right, -front if behind else front)), math.degrees(math.asin(up))


def rgb_hex(color: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*color)


def number(value, label, low=-math.inf, high=math.inf) -> float:
    try:
        result = float(str(value).replace(",", "."))
    except ValueError:
        raise ValueError(tr("{label} debe ser un número.", label=tr(label))) from None
    if not math.isfinite(result) or not low <= result <= high:
        raise ValueError(tr("{label} está fuera del intervalo permitido.", label=tr(label)))
    return result


def positive(value, label) -> float:
    result = number(value, label)
    if result <= 0:
        raise ValueError(tr("{label} debe ser mayor que cero.", label=tr(label)))
    return result


def integer(value, label, low, high) -> int:
    result = number(value, label, low, high)
    if not result.is_integer():
        raise ValueError(tr("{label} debe ser un número entero.", label=tr(label)))
    return int(result)


@dataclass(frozen=True)
class ExportSettings:
    pixels: int
    aa: int
    ao: int
    margin: float
    density: float | None
    reference: tuple[str, float] | None
    background: tuple[int, int, int] | None
    title: str | None
    legend: bool

    def options(self):
        return dict(
            longest_edge=self.pixels, aa_samples=self.aa, ao_samples=self.ao, margin=self.margin,
            pixels_per_angstrom=self.density, background=self.background,
            show_title=self.title is not None, show_legend=self.legend,
        )


def is_lateral(camera, geometry) -> bool:
    normal = np.cross(*geometry.cell[:2])
    length = np.linalg.norm(normal)
    return length > 1e-12 and abs(normal @ camera.orientation.up) >= (1 - 1e-6) * length


def structure_frame(geometry, camera, show_cell, settings, *, align=False):
    return camera_frame(
        geometry, camera.orientation, orbit=True, frame_zoom=camera.zoom,
        cell_edges=unit_cell_edges(geometry.cell) if show_cell else [],
        pan=camera.pan, pivot_offset=camera.pivot, margin=settings.margin,
        reference=settings.reference if align else None,
    )


def batch_frames(geometries, cameras, show_cell, settings):
    frames = {}
    aligned = False
    for name, camera in cameras.items():
        lateral = [is_lateral(camera, geometry) for geometry in geometries] if settings.reference else []
        align = any(lateral)
        if align and not all(lateral):
            raise ValueError(tr("La cámara «{name}» debe ser lateral al plano AB en todos los POSCAR.", name=name))
        aligned |= align
        views = [
            structure_frame(geometry, camera, show_cell, settings, align=align)
            for geometry in geometries
        ]
        if align:
            common_span = np.max([span for _, span in views], axis=0)
            views = [(target, common_span) for target, _ in views]
        frames[name] = views
    if settings.reference and not aligned:
        raise ValueError(tr("Para alinear el lote, incluye una cámara lateral al plano AB."))
    return frames


def file_label(label: str) -> str:
    return re.sub(r"[^\w.-]+", "_", label).strip("._") or "Vista"


def render_batch(sources, destination, cameras, load, render, appearance, settings, suffix, updates):
    geometries = []
    model, geometry_options, render_options = appearance
    for source in sources:
        try:
            geometries.append(load(source, **geometry_options))
        except Exception as exc:
            raise ValueError(f"{source}: {exc}") from exc
    frames = batch_frames(geometries, cameras, render_options["show_cell"], settings)
    for views in frames.values():
        for _, span in views:
            raster_frame(span, settings.pixels, settings.density)

    total = len(sources) * len(cameras)
    written = []
    source_stems = [source.stem for source in sources]
    repeats = repeat_suffix(geometry_options.get("repetitions", UNIT_REPEAT))
    model_suffix = "_ball-stick" if model == "ball-stick" else ""
    for index, (source, geometry) in enumerate(zip(sources, geometries)):
        source_label = source.stem
        if source_stems.count(source_label) > 1:
            source_label = f"{source.parent.name}_{source_label}"
        for name, camera in cameras.items():
            stem = file_label(f"{source_label}{suffix}_{name}{repeats}{model_suffix}")
            counter = 1
            while True:
                disambiguator = f"_{counter}" if counter > 1 else ""
                png = destination / f"{stem}{disambiguator}.png"
                if not png.exists() and not png.is_symlink():
                    try:
                        render(
                            source, png, settings.title or png.stem, camera=camera, geometry=geometry,
                            frame=frames[name][index], overwrite=False, **render_options, **settings.options(),
                            progress=lambda phase, percent: updates.put((phase, percent, len(written) + 1, total)),
                        )
                    except FileExistsError:
                        pass  # Another process claimed this name while it was rendering.
                    except Exception as exc:
                        raise RuntimeError(tr("{name} · {written}/{total} PNG guardados. {error}", name=png.name, written=len(written), total=total, error=exc)) from exc
                    else:
                        written.append(png)
                        break
                counter += 1
    return written


class PoscarViewer:
    def __init__(
        self, root, output_dir, model, suffix, initial_camera, colors, bond_color, load, render,
        *, bond_radius, pixels, aa_samples, ao_samples, original_light_options,
        show_cell=False, radius_defaults=None, repetitions=UNIT_REPEAT,
    ):
        self.root, self.output_dir, self.model, self.suffix = root, output_dir, model, suffix
        self.language = load_language()
        set_language(self.language)
        self.labels = WeakKeyDictionary()
        self.choices = {}
        self.initial_camera = Camera(initial_camera)
        self.cameras = {"Inicial": self.initial_camera}
        self.active_camera = "Inicial"
        self.scene_cameras = {}
        self.view_label = ""
        self.colors, self.initial_colors = colors.copy(), colors.copy()
        self.sphere_scales = dict.fromkeys(MODEL_NAMES, 1.0)
        self.radii = {key: {} for key in MODEL_NAMES}
        self.radius_defaults = dict(radius_defaults or {})
        self.repetitions = validate_repeat(repetitions)
        self.drop_enabled = False
        self.radius_fields = {}
        self.bond_radius, self.bond_color = bond_radius, rgb_hex(bond_color)
        self.original_light_options = original_light_options
        self.lighting = self.custom_lighting = None
        self.light_name = "Original"
        self.background_color = (255, 255, 255)
        self.show_cell = tk.BooleanVar(master=root, value=show_cell)
        self.load, self.render = load, render
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.job: Future | None = None
        self.source = self.atoms = self.geometry = self.drag_origin = None
        self.preview_window = None
        self.frame_settings = ExportSettings(pixels, aa_samples, ao_samples, .55, None, None, None, "", True)

        root.title("SayMOL!")
        root.geometry("1160x760")
        root.minsize(840, 510)
        toolbar = ttk.Frame(root, padding=10)
        toolbar.pack(fill="x")
        self.button(toolbar, "Abrir POSCAR…", self.open_file).pack(side="left")
        self.localized(ttk.Label, toolbar, "Cámara").pack(side="left", padx=(18, 5))
        self.camera_choice = ttk.Combobox(toolbar, state="readonly", width=18)
        self.camera_choice.pack(side="left")
        self.camera_choice.bind("<<ComboboxSelected>>", self.switch_camera)
        self.render_button = self.button(toolbar, "Renderizar PNG…", self.save_render)
        self.render_button.pack(side="right")
        self.preview_button = self.button(toolbar, "Vista previa rápida", self.preview_render)
        self.preview_button.pack(side="right", padx=8)

        self.status = tk.StringVar()
        self.set_status("Abre un POSCAR para empezar.")
        ttk.Label(root, textvariable=self.status, padding=(10, 8)).pack(side="bottom", fill="x")
        body = ttk.Frame(root)
        body.pack(fill="both", expand=True)
        sidebar = ttk.Frame(body)
        sidebar.pack(side="right", fill="y")
        self.scroll = tk.Canvas(sidebar, width=378, highlightthickness=0)
        scrollbar = ttk.Scrollbar(sidebar, command=self.scroll.yview)
        scrollbar.pack(side="right", fill="y")
        self.scroll.pack(side="left", fill="y")
        self.scroll.configure(yscrollcommand=scrollbar.set)
        controls = ttk.Frame(self.scroll, padding=(8, 2, 8, 10))
        panel_window = self.scroll.create_window(0, 0, window=controls, anchor="nw")
        controls.bind("<Configure>", lambda _: self.scroll.configure(scrollregion=self.scroll.bbox("all")))
        self.scroll.bind("<Configure>", lambda event: self.scroll.itemconfigure(panel_window, width=event.width))
        root.bind("<MouseWheel>", self.scroll_options)
        root.bind("<Button-4>", self.scroll_options)
        root.bind("<Button-5>", self.scroll_options)

        presets = ttk.Frame(controls)
        presets.pack(fill="x", pady=(1, 7))
        language_bar = ttk.Frame(presets)
        language_bar.pack(fill="x", pady=(0, 5))
        self.localized(ttk.Label, language_bar, "Idioma").pack(side="left")
        languages = ttk.Combobox(language_bar, values=tuple(LANGUAGES.values()), state="readonly", width=13)
        languages.current(tuple(LANGUAGES).index(self.language))
        languages.pack(side="left", padx=6)
        languages.bind("<<ComboboxSelected>>", lambda _: self.change_language(tuple(LANGUAGES)[languages.current()]))
        preset_buttons = ttk.Frame(presets)
        preset_buttons.pack(fill="x")
        self.button(preset_buttons, "Cargar preset…", self.load_preset).pack(side="left")
        self.button(preset_buttons, "Guardar preset…", self.save_preset).pack(side="left", padx=5)
        self.build_cameras(self.section(controls, "Cámaras", opened=True))
        self.build_cell(self.section(controls, "Celda", opened=True))
        self.build_lighting(self.section(controls, "Iluminación"))
        self.build_atoms(self.section(controls, "Átomos", opened=True))
        self.build_export(self.section(controls, "Exportación"), self.frame_settings)

        viewport = ttk.Frame(body)
        viewport.pack(side="left", fill="both", expand=True)
        views = ttk.Frame(viewport, padding=(8, 0, 8, 6))
        views.pack(fill="x")
        for plane in ("XY", "XZ", "YZ", "a*", "b*", "c*"):
            self.button(views, plane, lambda plane=plane: self.select_plane(plane), width=3).pack(side="left")
        self.button(views, "−", lambda: self.change_zoom(-1), width=2).pack(side="left", padx=(6, 0))
        self.button(views, "+", lambda: self.change_zoom(1), width=2).pack(side="left")
        self.current_view = ttk.Label(views)
        self.current_view.pack(side="right")
        self.mouse_mode = tk.StringVar(value="rotate")
        gestures = ttk.Frame(viewport, padding=(8, 0, 8, 6))
        gestures.pack(fill="x")
        for mode, label in (("rotate", "Girar"), ("pan", "Mover")):
            self.localized(ttk.Radiobutton, gestures, label, variable=self.mouse_mode, value=mode).pack(side="left", padx=(0, 8))
        self.localized(ttk.Label, gestures, "Arrastre derecho o Mayús + arrastre para mover").pack(side="left")

        self.canvas = tk.Canvas(viewport, background="#f2f4f7", highlightthickness=0, cursor="fleur")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.draw)
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<Shift-B1-Motion>", lambda event: self.drag(event, pan=True))
        self.canvas.bind("<ButtonRelease-1>", self.release)
        for button in (2, 3):
            self.canvas.bind(f"<ButtonPress-{button}>", self.press)
            self.canvas.bind(f"<B{button}-Motion>", lambda event: self.drag(event, pan=True))
            self.canvas.bind(f"<ButtonRelease-{button}>", self.release)
        self.canvas.bind("<MouseWheel>", self.wheel_zoom)
        if root.tk.call("tk", "windowingsystem") == "x11":
            self.canvas.bind("<Button-4>", lambda _: self.wheel_zoom_step(1))
            self.canvas.bind("<Button-5>", lambda _: self.wheel_zoom_step(-1))
        self.sync_camera()
        self.refresh_lights()
        self.set_render_buttons()
        root.protocol("WM_DELETE_WINDOW", self.close)

    def enable_drop(self):
        try:
            from tkinterdnd2 import COPY, DND_FILES, REFUSE_DROP, TkinterDnD
            require = getattr(TkinterDnD, "require", None) or TkinterDnD._require
            require(self.root)

            def drop(event):
                try:
                    paths = self.root.tk.splitlist(event.data)
                except tk.TclError:
                    return REFUSE_DROP
                if len(paths) != 1:
                    self.set_status("Arrastra un archivo POSCAR o CONTCAR cada vez.")
                    return REFUSE_DROP
                self.root.after_idle(lambda: self.act(lambda: self.open_source(Path(paths[0]))))
                return COPY

            self.canvas.drop_target_register(DND_FILES)
            self.canvas.dnd_bind("<<Drop>>", drop)
        except (ImportError, RuntimeError, tk.TclError) as exc:
            print(tr("Arrastrar archivos no disponible: {error}", error=exc), file=sys.stderr)
            return
        self.drop_enabled = True
        self.draw()

    def act(self, callback):
        try:
            callback()
            return True
        except (ValueError, OSError, TypeError, KeyError, OverflowError, argparse.ArgumentTypeError) as exc:
            messagebox.showerror(tr("Visor POSCAR"), str(exc), parent=self.root)
            return False

    def button(self, parent, label, callback, **options):
        return self.localized(ttk.Button, parent, label, command=lambda: self.act(callback), **options)

    def localized(self, widget_type, parent, label, **options):
        widget = widget_type(parent, text=tr(label), **options)
        self.labels[widget] = label
        return widget

    def choice(self, parent, keys, selected, **options):
        keys = tuple(keys)
        widget = ttk.Combobox(parent, values=tuple(map(tr, keys)), state="readonly", **options)
        self.choices[widget] = keys
        widget.current(keys.index(selected))
        return widget

    def choice_key(self, widget):
        return self.choices[widget][widget.current()]

    def set_choice(self, widget, key):
        widget.current(self.choices[widget].index(key))

    def set_status(self, message, **values):
        self.status_message = message, values
        translated = {key: tr(value) if key == "model" else value for key, value in values.items()}
        self.status.set(values.get("prefix", "") + tr(message, **translated) + values.get("suffix", ""))

    def change_language(self, language):
        selected = [(widget, widget.current()) for widget in self.choices]
        self.language = language
        set_language(language)
        save_language(language)
        for widget, label in self.labels.items():
            widget.configure(text=tr(label))
        for widget, index in selected:
            widget.configure(values=tuple(map(tr, self.choices[widget])))
            widget.current(index)
        self.sync_camera_choice()
        self.refresh_lights()
        message, values = self.status_message
        self.set_status(message, **values)
        self.draw()

    def section(self, parent, label, *, opened=False):
        section = ttk.Frame(parent)
        section.pack(fill="x", pady=(0, 4))
        frame = ttk.Frame(section, padding=(6, 5, 6, 7))
        header = ttk.Button(section)
        header.pack(fill="x")

        def title():
            return ("▾  " if frame.winfo_manager() else "▸  ") + tr(label)

        def toggle():
            if frame.winfo_manager():
                frame.pack_forget()
            else:
                frame.pack(fill="x")
            self.labels[header] = ("▾  " if frame.winfo_manager() else "▸  ") + label
            header.configure(text=title())

        self.labels[header] = "▸  " + label
        header.configure(text=title(), command=toggle)
        if opened:
            toggle()
        return frame

    def scroll_options(self, event):
        widget = event.widget
        while widget is not None and widget is not self.scroll:
            widget = widget.master
        if widget is None:
            return
        delta = -1 if event.num == 4 or event.delta > 0 else 1
        self.scroll.yview_scroll(delta * 2, "units")

    def field(self, parent, row, label, value, *, width=9, callback=None):
        self.localized(ttk.Label, parent, label).grid(row=row, column=0, sticky="w", pady=2)
        variable = tk.StringVar(value=str(value))
        entry = ttk.Entry(parent, textvariable=variable, width=width)
        entry.grid(row=row, column=1, sticky="w", padx=5)
        if callback is not None:
            entry.bind("<Return>", lambda _: self.act(callback))
        return variable, entry

    @property
    def camera(self):
        return self.cameras[self.active_camera]

    def build_cameras(self, panel):
        actions = ttk.Frame(panel)
        actions.pack(fill="x")
        for label, callback in (
            ("Nueva", self.add_camera), ("Duplicar", lambda: self.add_camera(duplicate=True)),
            ("Renombrar", self.rename_camera), ("Eliminar", self.remove_camera),
        ):
            self.button(actions, label, callback).pack(side="left")
        fields = ttk.Frame(panel, padding=(0, 6))
        fields.pack(fill="x")
        self.localized(ttk.Label, fields, "Encuadre (Å)").grid(row=0, column=0, sticky="w")
        self.localized(ttk.Label, fields, "Centro de giro (Å)").grid(row=1, column=0, sticky="w")
        self.camera_fields = []
        for row, axes in enumerate(("HV", "XYZ")):
            for column, axis in enumerate(axes, 1):
                cell = ttk.Frame(fields)
                cell.grid(row=row, column=column, sticky="w", padx=(4, 0), pady=2)
                ttk.Label(cell, text=axis).pack(side="left")
                value = tk.StringVar(value="0")
                entry = ttk.Entry(cell, textvariable=value, width=5)
                entry.pack(side="left")
                entry.bind("<Return>", lambda _: self.act(self.apply_camera))
                self.camera_fields.append(value)
        buttons = ttk.Frame(panel)
        buttons.pack(fill="x")
        self.button(buttons, "Lateral AB", lambda: self.select_plane("Lateral AB")).pack(side="left")
        self.button(buttons, "Restablecer", self.reset_view).pack(side="left")
        self.button(buttons, "Aplicar", self.apply_camera).pack(side="right")

    def camera_values(self):
        return tuple(number(field.get(), "Desplazamiento de cámara (Å)") for field in self.camera_fields)

    def apply_camera(self, *, redraw=True):
        values = self.camera_values()
        self.cameras[self.active_camera] = replace(self.camera, pan=values[:2], pivot=values[2:])
        if redraw:
            self.draw()

    def sync_camera_choice(self):
        names = tuple(self.cameras)
        initial = tr("Inicial")
        # A user-created camera may already have the translated default name.
        if initial in self.cameras:
            initial = "Inicial"
        self.camera_choice.configure(values=tuple(initial if name == "Inicial" else name for name in names))
        self.camera_choice.current(names.index(self.active_camera))

    def sync_camera(self):
        self.sync_camera_choice()
        for field, value in zip(self.camera_fields, (*self.camera.pan, *self.camera.pivot)):
            field.set(f"{value:.8g}")

    def activate_camera(self, name):
        self.active_camera = name
        self.view_label = ""
        self.drag_origin = None
        self.sync_camera()
        self.refresh_lights()
        self.draw()

    def switch_camera(self, _event):
        choice = tuple(self.cameras)[self.camera_choice.current()]
        if self.act(lambda: self.apply_camera(redraw=False)):
            self.activate_camera(choice)
        else:
            self.sync_camera_choice()

    def camera_name(self, title, initial):
        value = simpledialog.askstring(tr(title), tr("Nombre de cámara"), initialvalue=initial, parent=self.root)
        if value is None:
            return None
        name = value.strip()
        if not name or (name in self.cameras and name != self.active_camera):
            raise ValueError(tr("Usa un nombre de cámara único y no vacío."))
        return name

    def add_camera(self, *, duplicate=False):
        self.apply_camera(redraw=False)
        initial = tr("{name} copia", name=self.active_camera) if duplicate else tr("Cámara")
        candidate, counter = initial, 2
        while candidate in self.cameras:
            candidate = f"{initial} {counter}"
            counter += 1
        name = self.camera_name("Duplicar cámara" if duplicate else "Nueva cámara", candidate)
        if name is not None:
            if name in self.cameras:
                raise ValueError(tr("Ya existe una cámara con ese nombre."))
            self.cameras[name] = self.camera if duplicate else self.initial_camera
            self.activate_camera(name)

    def rename_camera(self):
        self.apply_camera(redraw=False)
        name = self.camera_name("Renombrar cámara", self.active_camera)
        if name is not None and name != self.active_camera:
            self.cameras = {name if key == self.active_camera else key: camera for key, camera in self.cameras.items()}
            self.activate_camera(name)

    def remove_camera(self):
        if len(self.cameras) == 1:
            raise ValueError(tr("La escena necesita al menos una cámara."))
        del self.cameras[self.active_camera]
        self.activate_camera(next(iter(self.cameras)))

    def reset_view(self):
        self.cameras[self.active_camera] = self.initial_camera
        self.activate_camera(self.active_camera)

    def change_zoom(self, steps):
        if self.geometry is not None:
            self.cameras[self.active_camera] = replace(
                self.camera, zoom=min(4.0, max(0.25, self.camera.zoom * 1.2**steps)),
            )
            self.draw()

    def wheel_zoom(self, event):
        if event.delta:
            steps = event.delta / 120 if abs(event.delta) >= 120 else event.delta / 4
            self.change_zoom(max(-4.0, min(4.0, steps)))
        return "break"

    def wheel_zoom_step(self, step):
        self.change_zoom(step)
        return "break"

    def select_plane(self, plane):
        if self.geometry is None:
            return
        self.apply_camera(redraw=False)
        self.cameras[self.active_camera] = replace(
            self.camera, orientation=plane_orientation(plane, self.geometry.cell),
        )
        self.view_label = plane
        self.refresh_lights()
        self.draw()

    def press(self, event):
        if self.geometry is not None and self.act(lambda: self.apply_camera(redraw=False)):
            self.drag_origin = event.x, event.y

    def drag(self, event, *, pan=False):
        if self.drag_origin is None:
            return
        x, y = self.drag_origin
        self.drag_origin = event.x, event.y
        dx, dy = event.x - x, event.y - y
        if dx == dy == 0:
            return
        if pan or self.mouse_mode.get() == "pan":
            if self.display_scale is None:
                return
            horizontal, vertical = self.camera.pan
            self.cameras[self.active_camera] = replace(
                self.camera, pan=(horizontal - dx / self.display_scale, vertical + dy / self.display_scale),
            )
            self.sync_camera()
        else:
            self.cameras[self.active_camera] = replace(
                self.camera, orientation=rotate_camera(self.camera.orientation, dx, dy),
            )
            self.view_label = "Libre"
        self.draw()

    def release(self, _event):
        self.drag_origin = None
        if self.lighting is None:
            self.refresh_lights()

    def build_lighting(self, panel):
        header = ttk.Frame(panel)
        header.pack(fill="x")
        self.localized(ttk.Label, header, "Iluminación").pack(side="left")
        self.light_choice = self.choice(header, LIGHT_CHOICES, self.light_name, width=16)
        self.light_choice.pack(side="left", padx=6)
        self.light_choice.bind("<<ComboboxSelected>>", lambda _: self.select_lighting())
        self.light_note = ttk.Label(panel, wraplength=325)
        self.light_note.pack(anchor="w", pady=5)

        table = ttk.Frame(panel)
        table.pack(fill="x")
        self.light_columns = dict(light="Luz", on="Activa", side="Lado", power="Potencia", color="Color")
        self.light_table = ttk.Treeview(table, columns=tuple(self.light_columns), show="headings", height=4, selectmode="browse")
        for column, width in zip(self.light_columns, (44, 49, 80, 68, 67)):
            self.light_table.column(column, width=width, minwidth=30, anchor="center")
        scroll = ttk.Scrollbar(table, command=self.light_table.yview)
        self.light_table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.light_table.pack(side="left", fill="x", expand=True)
        self.light_table.bind("<Double-Button-1>", lambda _: self.act(self.edit_light))
        self.light_table.bind("<<TreeviewSelect>>", lambda _: self.update_light_actions())

        actions = ttk.Frame(panel)
        actions.pack(fill="x", pady=(4, 0))
        self.button(actions, "Añadir", lambda: self.edit_light(add=True)).pack(side="left")
        self.edit_light_button = self.button(actions, "Editar", self.edit_light)
        self.edit_light_button.pack(side="left")
        self.toggle_light_button = self.button(actions, "Desactivar", self.toggle_light)
        self.toggle_light_button.pack(side="left")
        self.remove_light_button = self.button(actions, "Eliminar", self.remove_light)
        self.remove_light_button.pack(side="left")
        self.light_preview_button = self.button(panel, "Vista previa rápida", self.preview_render)
        self.light_preview_button.pack(anchor="w", pady=(5, 0))

    def effective_lighting(self):
        return self.lighting if self.lighting is not None else original_lighting(
            self.camera.orientation, *self.original_light_options,
        )

    def refresh_lights(self, select=None):
        selection = self.light_table.selection()
        self.set_choice(self.light_choice, self.light_name)
        notes = {
            "Original": "Iluminación original de SayMOL.",
            "Suave": "Luz principal y relleno para suavizar las sombras.",
            "Contraste": "Una luz oblicua para marcar el relieve.",
            "Uniforme": "Varias luces para reducir las zonas oscuras.",
            "Personalizada": "Las luces se orientan respecto a la pantalla y siguen a la cámara.",
        }
        self.light_note.configure(text=tr(notes[self.light_name]))
        for column, label in self.light_columns.items():
            self.light_table.heading(column, text=tr(label))
        self.light_table.delete(*self.light_table.get_children())
        lights = self.effective_lighting().lights
        for index, light in enumerate(lights):
            depth = light.screen_source()[2]
            side = "Lateral" if abs(depth) < 1e-6 else "Frontal" if depth > 0 else "Trasera"
            self.light_table.insert("", "end", iid=str(index), values=(
                index + 1, tr("Sí") if light.enabled else tr("No"), tr(side),
                f"{light.intensity:.0%}", rgb_hex(light.color),
            ))
        current = int(selection[0]) if select is None and selection else select or 0
        if lights:
            selected = str(min(current, len(lights) - 1))
            self.light_table.selection_set(selected)
            self.light_table.see(selected)
        self.update_light_actions()

    def update_light_actions(self):
        index = self.selected_light()
        for button in (self.edit_light_button, self.toggle_light_button, self.remove_light_button):
            button.state(["disabled" if index is None else "!disabled"])
        enabled = index is not None and self.effective_lighting().lights[index].enabled
        self.toggle_light_button.configure(text=tr("Desactivar" if enabled else "Activar"))

    def select_lighting(self):
        name = self.choice_key(self.light_choice)
        if name == "Personalizada":
            self.lighting = self.custom_lighting or self.effective_lighting()
        else:
            self.lighting = LIGHTING_PRESETS.get(name)
        self.light_name = name
        self.refresh_lights()

    def selected_light(self):
        selected = self.light_table.selection()
        return int(selected[0]) if selected else None

    def modify_light(self, index, light):
        lighting = self.effective_lighting()
        lights = list(lighting.lights)
        if index is None:
            index = len(lights)
            lights.append(light)
        elif light is None:
            del lights[index]
        else:
            lights[index] = light
        self.custom_lighting = self.lighting = replace(lighting, lights=tuple(lights))
        self.light_name = "Personalizada"
        self.refresh_lights(select=index)

    def toggle_light(self):
        index = self.selected_light()
        if index is not None:
            light = self.effective_lighting().lights[index]
            self.modify_light(index, replace(light, enabled=not light.enabled))

    def remove_light(self):
        index = self.selected_light()
        if index is not None:
            self.modify_light(index, None)

    def edit_light(self, *, add=False):
        index = None if add else self.selected_light()
        if index is None and not add:
            return
        light = DirectionalLight(-35, 40) if add else self.effective_lighting().lights[index]
        popup = tk.Toplevel(self.root)
        popup.title(tr("Añadir luz" if add else "Editar luz"))
        popup.transient(self.root)
        frame = ttk.Frame(popup, padding=14)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=tr("Arrastra el punto para orientar la luz respecto a la cámara.")).grid(
            row=0, column=0, columnspan=2, sticky="w",
        )
        dial = tk.Canvas(frame, width=210, height=184, background="#f2f4f7", highlightthickness=0, cursor="crosshair")
        dial.grid(row=1, column=0, columnspan=2, pady=6)
        x, y, radius = 105, 92, 63
        dial.create_oval(x-radius, y-radius, x+radius, y+radius, outline="#65748a")
        dial.create_line(x-radius, y, x+radius, y, fill="#b9c3cf")
        dial.create_line(x, y-radius, x, y+radius, fill="#b9c3cf")
        for dx, dy, label in ((0, -76, "Arriba"), (0, 76, "Abajo"), (-83, 0, "Izq."), (83, 0, "Der.")):
            dial.create_text(x+dx, y+dy, text=tr(label), fill="#344255")
        marker = dial.create_oval(x-6, y-6, x+6, y+6, fill="#fff", outline="#263549", width=2)
        az = tk.StringVar(value=f"{light.azimuth:.8g}")
        el = tk.StringVar(value=f"{light.elevation:.8g}")
        power = tk.StringVar(value=f"{light.intensity * 100:.8g}")
        color = tk.StringVar(value=rgb_hex(light.color))
        enabled = tk.BooleanVar(value=light.enabled)
        behind = tk.BooleanVar(value=light.screen_source()[2] < -1e-6)

        def angles():
            return number(az.get(), tr("Azimut"), -180, 180), number(el.get(), tr("Elevación"), -90, 90)

        def refresh_dial(*_):
            try:
                right, up, depth = DirectionalLight(*angles()).screen_source()
            except ValueError:
                return
            if abs(depth) > 1e-6:
                behind.set(depth < 0)
            px, py = x + radius * right, y - radius * up
            dial.coords(marker, px-7, py-7, px+7, py+7)
            dial.itemconfigure(marker, fill=color.get(), dash=(2, 2) if behind.get() else ())

        def set_angles(new_az, new_el):
            # Setting the two inputs separately fires their traces in between.
            rear = behind.get()
            az.set(f"{new_az:.8g}")
            el.set(f"{new_el:.8g}")
            behind.set(rear)
            refresh_dial()

        def move(event):
            set_angles(*light_angles((event.x - x) / radius, (y - event.y) / radius, behind.get()))

        def flip():
            try:
                right, up, _ = DirectionalLight(*angles()).screen_source()
            except ValueError:
                return
            set_angles(*light_angles(right, up, behind.get()))

        dial.bind("<Button-1>", move)
        dial.bind("<B1-Motion>", move)
        for value in (az, el, color):
            value.trace_add("write", refresh_dial)
        sides = ttk.Frame(frame)
        sides.grid(row=2, column=0, columnspan=2)
        ttk.Radiobutton(sides, text=tr("Delante"), variable=behind, value=False, command=flip).pack(side="left")
        ttk.Radiobutton(sides, text=tr("Detrás"), variable=behind, value=True, command=flip).pack(side="left")

        for row, (label, value, low, high, step) in enumerate((
            ("Azimut (°)", az, -180, 180, 5), ("Elevación (°)", el, -90, 90, 5), ("Potencia (%)", power, 0, 200, 5),
        ), start=3):
            ttk.Label(frame, text=tr(label)).grid(row=row, column=0, sticky="w", pady=2)
            ttk.Spinbox(
                frame, textvariable=value, from_=low, to=high, increment=step, width=9,
            ).grid(row=row, column=1, sticky="w", padx=8)

        def choose():
            _, selected = colorchooser.askcolor(color.get(), parent=popup, title=tr("Color de la luz"))
            if selected:
                color.set(selected)

        def apply(_event=None, *, preview=False):
            try:
                azimuth, elevation = angles()
                intensity = number(power.get(), tr("Potencia (%)"), 0, 200) / 100
            except ValueError as exc:
                messagebox.showerror(tr("Luz direccional"), str(exc), parent=popup)
                return
            self.modify_light(index, DirectionalLight(azimuth, elevation, intensity, hex_rgb(color.get()), enabled.get()))
            popup.destroy()
            if preview:
                self.act(self.preview_render)

        ttk.Label(frame, text=tr("Color")).grid(row=6, column=0, sticky="w")
        ttk.Button(frame, textvariable=color, command=choose).grid(row=6, column=1, sticky="w")
        ttk.Checkbutton(frame, text=tr("Activa"), variable=enabled).grid(row=7, column=0, sticky="w", pady=4)
        actions = ttk.Frame(frame)
        actions.grid(row=8, column=0, columnspan=2, sticky="e")
        ttk.Button(actions, text=tr("Cancelar"), command=popup.destroy).pack(side="left")
        ttk.Button(actions, text=tr("Aplicar"), command=apply).pack(side="left")
        preview_button = ttk.Button(actions, text=tr("Aplicar y previsualizar"), command=lambda: apply(preview=True))
        preview_button.pack(side="left")
        if self.geometry is None or self.job is not None:
            preview_button.state(["disabled"])
        popup.bind("<Return>", apply)
        popup.bind("<Escape>", lambda _: popup.destroy())
        refresh_dial()
        popup.wait_visibility()
        popup.grab_set()

    def build_atoms(self, panel):
        fields = ttk.Frame(panel)
        fields.pack(fill="x")
        self.localized(ttk.Label, fields, "Modelo").grid(row=0, column=0, sticky="w")
        self.model_choice = self.choice(fields, MODEL_NAMES.values(), MODEL_NAMES[self.model], width=19)
        self.model_choice.grid(row=0, column=1, sticky="w", padx=5)
        self.model_choice.bind("<<ComboboxSelected>>", self.switch_model)
        self.sphere_input, _ = self.field(fields, 1, "Escala global (×)", 1, callback=self.apply_appearance)
        self.bond_input, self.bond_entry = self.field(
            fields, 2, "Radio de enlace (Å)", self.bond_radius, callback=self.apply_appearance,
        )
        self.localized(ttk.Label,
            panel, "La tabla muestra el radio efectivo con la escala actual.", wraplength=320,
        ).pack(anchor="w", pady=(6, 4))
        self.atom_table = ttk.Frame(panel)
        self.atom_table.pack(fill="x")
        self.button(panel, "Aplicar radios y escala", self.apply_appearance).pack(anchor="e", pady=(5, 0))
        self.refresh_atoms()

    def refresh_atoms(self):
        for widget in self.atom_table.winfo_children():
            widget.destroy()
        self.sphere_input.set(f"{self.sphere_scales[self.model]:.8g}")
        self.bond_input.set(f"{self.bond_radius:.8g}")
        self.set_choice(self.model_choice, MODEL_NAMES[self.model])
        self.bond_entry.configure(state="normal" if self.model == "ball-stick" else "disabled")
        self.radius_fields = {}
        for column, heading in enumerate(("Elemento", "Color", "Radio (Å)", "")):
            self.localized(ttk.Label, self.atom_table, heading).grid(row=0, column=column, sticky="w", padx=3)
        if self.geometry is None:
            return
        effective_radii = dict(zip(self.geometry.symbols, self.geometry.radii))
        for row, symbol in enumerate(sorted(effective_radii), 1):
            ttk.Label(self.atom_table, text=symbol).grid(row=row, column=0, sticky="w", padx=3)
            color = rgb_hex(self.colors.get(symbol, FALLBACK_COLOR))
            swatch = tk.Canvas(self.atom_table, width=17, height=17, bg=color, highlightthickness=1,
                               highlightbackground="#6d7480", cursor="hand2", takefocus=True)
            swatch.grid(row=row, column=1, pady=3)
            for event in ("<Button-1>", "<Return>", "<space>"):
                swatch.bind(event, lambda _, symbol=symbol: self.act(lambda: self.choose_atom_color(symbol)))
            initial = f"{effective_radii[symbol]:.8g}"
            field = tk.StringVar(value=initial)
            self.radius_fields[symbol] = field, initial
            entry = ttk.Entry(self.atom_table, textvariable=field, width=8)
            entry.grid(row=row, column=2, padx=3)
            entry.bind("<Return>", lambda _: self.act(self.apply_appearance))
            self.button(self.atom_table, "Restablecer", lambda symbol=symbol: self.reset_atom(symbol)).grid(
                row=row, column=3, sticky="w", padx=3,
            )

    def build_cell(self, panel):
        row = ttk.Frame(panel)
        row.pack(fill="x")
        self.repeat_fields = []
        for axis, copies in zip("ABC", self.repetitions):
            ttk.Label(row, text=axis).pack(side="left")
            value = tk.StringVar(value=str(copies))
            entry = ttk.Spinbox(row, from_=1, to=float("inf"), increment=1, width=4, textvariable=value)
            entry.pack(side="left", padx=(3, 8))
            entry.bind("<Return>", lambda _: self.act(self.apply_appearance))
            self.repeat_fields.append(value)
        self.button(row, "Aplicar", self.apply_appearance).pack(side="left")
        self.localized(ttk.Checkbutton, panel, "Mostrar contorno de celda", variable=self.show_cell, command=self.draw).pack(anchor="w")

    def geometry_options(self):
        return dict(model=self.model, sphere_scale=self.sphere_scales[self.model], bond_radius=self.bond_radius,
                    radius_overrides=self.radii[self.model].copy(), repetitions=self.repetitions, **self.radius_defaults)

    def apply_appearance(self, *, new_model=None, reset=None, redraw=True):
        repetitions = validate_repeat(tuple(integer(field.get(), tr("Réplicas en {axis}", axis=axis), 1, math.inf)
                                            for field, axis in zip(self.repeat_fields, "ABC")))
        model = new_model if new_model is not None else self.model
        scales = self.sphere_scales.copy()
        radii = {key: values.copy() for key, values in self.radii.items()}
        scales[self.model] = positive(self.sphere_input.get(), "La escala global")
        bond = positive(self.bond_input.get(), "El radio de enlace")
        for symbol, (field, initial) in self.radius_fields.items():
            if field.get().strip() != initial and symbol != reset:
                # The typed value is effective at the newly entered global scale.
                radii[self.model][symbol] = positive(field.get(), tr("El radio de {symbol}", symbol=symbol)) / scales[self.model]
        if reset is not None:
            radii[self.model].pop(reset, None)
        changed = (model, scales, radii, bond, repetitions) != (
            self.model, self.sphere_scales, self.radii, self.bond_radius, self.repetitions,
        )
        if changed and self.atoms is not None:
            self.geometry = self.load(self.atoms, model=model, sphere_scale=scales[model], bond_radius=bond,
                                      radius_overrides=radii[model], repetitions=repetitions, **self.radius_defaults)
        self.repetitions = repetitions
        self.model, self.sphere_scales, self.radii, self.bond_radius = model, scales, radii, bond
        if changed or reset is not None:
            self.refresh_atoms()
            self.show_structure_status()
        if redraw:
            self.draw()

    def switch_model(self, _event):
        choice = tuple(MODEL_NAMES)[self.model_choice.current()]
        if not self.act(lambda: self.apply_appearance(new_model=choice)):
            self.set_choice(self.model_choice, MODEL_NAMES[self.model])

    def choose_atom_color(self, symbol):
        self.apply_appearance(redraw=False)
        _, selected = colorchooser.askcolor(
            rgb_hex(self.colors.get(symbol, FALLBACK_COLOR)), parent=self.root, title=tr("Color de {symbol}", symbol=symbol),
        )
        if selected:
            self.colors[symbol] = hex_rgb(selected)
            self.refresh_atoms()
        self.draw()

    def reset_atom(self, symbol):
        self.apply_appearance(reset=symbol, redraw=False)
        if symbol in self.initial_colors:
            self.colors[symbol] = self.initial_colors[symbol]
        else:
            self.colors.pop(symbol, None)
        self.refresh_atoms()
        self.draw()

    def build_export(self, panel, defaults):
        fields = ttk.Frame(panel)
        fields.pack(fill="x")
        self.pixel_input, _ = self.field(fields, 0, "Lado mayor (px)", defaults.pixels, callback=self.apply_export)
        quality = next((name for name, pair in QUALITY_PRESETS.items() if pair == (defaults.aa, defaults.ao)), "Personalizada")
        self.quality_choice = self.choice(fields, QUALITY_CHOICES, quality, width=14)
        self.localized(ttk.Label, fields, "Calidad").grid(row=1, column=0, sticky="w")
        self.quality_choice.grid(row=1, column=1, sticky="w", padx=5)
        self.quality_choice.bind("<<ComboboxSelected>>", self.select_quality)
        self.margin_input, _ = self.field(fields, 2, "Margen (Å por lado)", defaults.margin, callback=self.apply_export)
        self.background_choice = self.choice(fields, BACKGROUND_CHOICES, "Transparente", width=14)
        self.localized(ttk.Label, fields, "Fondo").grid(row=3, column=0, sticky="w")
        self.background_choice.grid(row=3, column=1, sticky="w", padx=5)
        self.background_button = self.button(fields, "Color…", self.choose_background)
        self.background_button.grid(row=3, column=2, sticky="w")
        self.background_button.state(["disabled"])
        self.background_choice.bind("<<ComboboxSelected>>", self.change_background)

        self.title_input = tk.StringVar()
        self.title_on = tk.BooleanVar(value=True)
        self.legend_on = tk.BooleanVar(value=True)
        self.localized(ttk.Checkbutton, fields, "Título", variable=self.title_on).grid(row=4, column=0, sticky="w")
        ttk.Entry(fields, textvariable=self.title_input, width=20).grid(row=4, column=1, columnspan=2, sticky="ew", padx=5)
        self.localized(ttk.Checkbutton, fields, "Leyenda de elementos", variable=self.legend_on).grid(
            row=5, column=0, columnspan=2, sticky="w",
        )

        advanced = self.section(panel, "Avanzado")
        self.aa_input, _ = self.field(advanced, 0, "Antialiasing (muestras)", defaults.aa, callback=self.apply_export)
        self.ao_input, _ = self.field(advanced, 1, "Oclusión ambiental (muestras)", defaults.ao, callback=self.apply_export)
        self.localized(ttk.Label, advanced, "0 desactiva el ajuste.").grid(row=2, column=0, columnspan=2, sticky="w")

        batch = self.section(panel, "Escala fija y alineación")
        self.fixed_on = tk.BooleanVar()
        self.align_on = tk.BooleanVar()
        self.localized(ttk.Checkbutton, batch, "Escala fija", variable=self.fixed_on, command=self.draw).grid(
            row=0, column=0, columnspan=2, sticky="w",
        )
        self.density_input, _ = self.field(batch, 1, "Píxeles por Å", "100", callback=self.apply_export)
        self.localized(ttk.Checkbutton, batch, "Alinear las cámaras laterales", variable=self.align_on, command=self.draw).grid(
            row=2, column=0, columnspan=2, sticky="w",
        )
        self.reference_input, _ = self.field(batch, 3, "Elemento de la capa superior", "Pt", callback=self.apply_export)
        self.tolerance_input, _ = self.field(batch, 4, "Tolerancia de capa (Å)", "0.30", callback=self.apply_export)
        self.localized(ttk.Label,
            batch, "Con escala fija, el encuadre y los píxeles por Å determinan el tamaño del PNG.", wraplength=310,
        ).grid(row=5, column=0, columnspan=2, sticky="w", pady=4)
        actions = ttk.Frame(panel)
        actions.pack(fill="x", pady=(5, 0))
        self.button(actions, "Aplicar encuadre", self.apply_export).pack(side="left")
        self.batch_button = self.button(actions, "Exportar lote…", self.choose_batch)
        self.batch_button.pack(side="right")

    def change_background(self, _event):
        self.background_button.state(["!disabled" if self.choice_key(self.background_choice) == "Sólido" else "disabled"])
        self.draw()

    def choose_background(self):
        _, selected = colorchooser.askcolor(
            rgb_hex(self.background_color), parent=self.root, title=tr("Fondo sólido del PNG"),
        )
        if selected:
            self.background_color = hex_rgb(selected)
            self.draw()

    def select_quality(self, _event):
        quality = QUALITY_PRESETS.get(self.choice_key(self.quality_choice))
        if quality:
            self.aa_input.set(str(quality[0]))
            self.ao_input.set(str(quality[1]))

    def export_settings(self):
        density = positive(self.density_input.get(), "La escala fija") if self.fixed_on.get() else None
        reference = None
        if self.align_on.get():
            element = self.reference_input.get().strip().capitalize()
            if element not in atomic_numbers:
                raise ValueError(tr("Indica un símbolo químico válido para la capa de referencia."))
            reference = element, number(self.tolerance_input.get(), "La tolerancia de capa", 0)
        return ExportSettings(
            integer(self.pixel_input.get(), "El lado mayor (px)", 64, 65535),
            integer(self.aa_input.get(), "El antialiasing", 0, 256),
            integer(self.ao_input.get(), "La oclusión ambiental", 0, 1024),
            number(self.margin_input.get(), "El margen", 0), density, reference,
            self.background_color if self.choice_key(self.background_choice) == "Sólido" else None,
            self.title_input.get() if self.title_on.get() else None, self.legend_on.get(),
        )

    def apply_export(self, *, validate_current=True):
        settings = self.export_settings()
        if validate_current and self.geometry is not None:
            _, span = structure_frame(self.geometry, self.camera, self.show_cell.get(), settings,
                                      align=is_lateral(self.camera, self.geometry))
            raster_frame(span, settings.pixels, settings.density)
        self.frame_settings = settings
        self.set_choice(self.quality_choice, next(
            (key for key, samples in QUALITY_PRESETS.items() if samples == (settings.aa, settings.ao)), "Personalizada",
        ))
        self.draw()

    def open_file(self):
        source = filedialog.askopenfilename(parent=self.root, title=tr("Abrir POSCAR"))
        if source:
            self.open_source(Path(source))

    def open_source(self, source):
        self.apply_appearance(redraw=False)
        self.apply_camera(redraw=False)
        try:
            atoms = read_structure(source)
            geometry = self.load(atoms, **self.geometry_options())
        except Exception as exc:
            raise ValueError(tr("No se pudo abrir {name}: {error}", name=source.name, error=exc)) from exc
        new_scene = self.source is not None
        if new_scene:
            self.scene_cameras[self.source.resolve()] = self.cameras, self.active_camera
            self.cameras, active = self.scene_cameras.get(
                source.resolve(), ({"Inicial": self.initial_camera}, "Inicial"),
            )
        self.source, self.atoms, self.geometry = source, atoms, geometry
        if new_scene:
            self.activate_camera(active)
        self.refresh_atoms()
        self.set_render_buttons()
        self.show_structure_status()
        self.draw()

    def show_structure_status(self):
        if self.source is not None and self.job is None:
            copies = " × ".join(map(str, self.repetitions))
            self.set_status("{source}  ·  {count} átomos  ·  {copies}  ·  {model}",
                            source=self.source.name, count=len(self.geometry.symbols), copies=copies, model=MODEL_NAMES[self.model])

    def set_render_buttons(self):
        for button in (self.preview_button, self.light_preview_button, self.render_button):
            button.state(["!disabled" if self.geometry is not None and self.job is None else "disabled"])
        self.batch_button.state(["!disabled" if self.job is None else "disabled"])

    def draw(self, _event=None):
        self.canvas.delete("all")
        geometry = self.geometry
        if geometry is None:
            hint = "Arrastra aquí un POSCAR o CONTCAR" if self.drop_enabled else "Abre un POSCAR o CONTCAR"
            self.canvas.create_text(
                self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2, text=tr(hint), fill="#495562",
                font=("TkDefaultFont", 14),
            )
            return
        try:
            settings = self.export_settings()
        except ValueError:
            settings = self.frame_settings
        camera = self.camera
        orientation = camera.orientation
        description = f"{tr(self.view_label)} · " if self.view_label else ""
        self.current_view.configure(text=f"{description}{camera.zoom:.0%}")
        cell_edges = unit_cell_edges(geometry.cell) if self.show_cell.get() else []
        try:
            pivot, span = structure_frame(
                geometry, camera, self.show_cell.get(), settings, align=is_lateral(camera, geometry),
            )
            pixel_width, pixel_height, density = raster_frame(span, settings.pixels, settings.density)
        except (ValueError, OverflowError) as exc:
            self.canvas.create_text(
                20, 20, anchor="nw", justify="left", text=str(exc), width=max(100, self.canvas.winfo_width() - 40),
            )
            self.display_scale = None
            return
        span = np.array((pixel_width, pixel_height)) / density
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        scale = min(max(1, width - 24) / span[0], max(1, height - 24) / span[1])
        self.display_scale = scale
        basis = np.stack((orientation.right, -orientation.up, orientation.view))
        bg = rgb_hex(settings.background) if settings.background is not None else "#f2f4f7"
        self.canvas.configure(background=bg)

        def project(points):
            return (points - pivot) @ basis.T

        def screen(point):
            return width / 2 + scale * point[0], height / 2 + scale * point[1]

        projected = project(geometry.xyz)
        styles = {}
        for symbol in set(geometry.symbols):
            red, green, blue = self.colors.get(symbol, FALLBACK_COLOR)
            brightness = (red * 299 + green * 587 + blue * 114) / 1000
            outline = "#c4cbd5" if brightness < 85 else "#343b45"
            styles[symbol] = (rgb_hex((red, green, blue)), outline)
        primitives = [
            (point[2], False, point, radius, symbol)
            for point, radius, symbol in zip(projected, geometry.radii, geometry.symbols)
        ]
        line_colors = {"bond": self.bond_color, "cell-edge": rgb_hex(CELL_COLOR)}
        for cylinders, tag in ((geometry.bonds, "bond"), (cell_edges, "cell-edge")):
            for start, end, radius in cylinders:
                sections = np.linspace(*project(np.stack((start, end))), 5)
                for a, b in zip(sections[:-1], sections[1:]):
                    primitives.append(((a[2] + b[2]) / 2, True, (a, b), radius, tag))

        for _, is_bond, points, radius, symbol in sorted(primitives, key=lambda item: -item[0]):
            pixels = scale * radius
            if is_bond:
                start, end = points
                self.canvas.create_line(
                    *screen(start), *screen(end), width=max(1, 2 * pixels),
                    fill=line_colors[symbol], capstyle="round", tags=(symbol,),
                )
            else:
                x, y = screen(points)
                color, outline = styles[symbol]
                self.canvas.create_oval(
                    x - pixels, y - pixels, x + pixels, y + pixels,
                    fill=color, outline=outline, width=1, tags=("atom", symbol),
                )

        half_width, half_height = span * scale / 2
        left, right = width / 2 - half_width, width / 2 + half_width
        top, bottom = height / 2 - half_height, height / 2 + half_height
        for area in (
            (0, 0, left, height), (right, 0, width, height),
            (left, 0, right, top), (left, bottom, right, height),
        ):
            self.canvas.create_rectangle(*area, fill=FRAME_SURROUND, width=0)
        self.draw_axes(height, basis)

    def draw_axes(self, height: int, basis: np.ndarray):
        x, y = 57, height - 57
        aligned = None
        for index in np.argsort(-basis[2]):
            direction = basis[:2, index]
            length = float(np.linalg.norm(direction))
            label, color = "XYZ"[index], AXIS_COLORS[index]
            if length < 0.12:
                aligned = (label, color, basis[2, index] < 0)
                continue
            tip_x, tip_y = (x, y) + 32 * direction
            self.canvas.create_line(
                x, y, tip_x, tip_y, fill=color, width=2, arrow=tk.LAST,
                arrowshape=(6, 8, 3), tags=("axes",),
            )
            text_x, text_y = (tip_x, tip_y) + 9 * direction / length
            self.canvas.create_text(
                text_x, text_y, text=label, fill=color, font=("TkDefaultFont", 10, "bold"), tags=("axes",),
            )
        if aligned is not None:
            label, color, towards_viewer = aligned
            self.canvas.create_text(
                x, y, text="⊙" if towards_viewer else "⊗", fill=color,
                font=("TkDefaultFont", 14, "bold"), tags=("axes",),
            )
            self.canvas.create_text(
                x + 12, y + 12, text=label, fill=color, font=("TkDefaultFont", 10, "bold"), tags=("axes",),
            )

    def snapshot(self, *, validate_current=True):
        self.apply_appearance(redraw=False)
        self.apply_camera(redraw=False)
        self.apply_export(validate_current=validate_current)
        ambient, intensity, direct = self.original_light_options
        return self.model, self.geometry_options(), dict(
            model=self.model, colors=self.colors.copy(), show_cell=self.show_cell.get(), lighting=self.lighting,
            ao_brightness=ambient, direct_brightness=intensity, direct_rescale=direct,
        )

    def save_render(self):
        if self.source is None or self.job is not None:
            return
        _, _, appearance = self.snapshot()
        source, geometry, camera = self.source, self.geometry, self.camera
        settings = self.frame_settings
        frame = structure_frame(geometry, camera, appearance["show_cell"], settings, align=is_lateral(camera, geometry))
        model_suffix = "_ball-stick" if self.model == "ball-stick" else ""
        view = (self.view_label or "inicial").lower().replace("*", "_normal")
        camera_label = view if self.active_camera == "Inicial" else self.active_camera
        stem = file_label(f"{source.stem}{self.suffix}_{camera_label}{repeat_suffix(self.repetitions)}{model_suffix}")
        selected = filedialog.asksaveasfilename(
            parent=self.root, title=tr("Guardar render"), initialdir=self.initial_directory(),
            initialfile=f"{stem}.png", defaultextension=".png", filetypes=[("PNG", "*.png")],
        )
        if not selected:
            return
        destination = Path(selected)
        if destination.suffix.lower() != ".png":
            raise ValueError(tr("Usa la extensión .png."))
        self.output_dir = destination.parent

        def work(updates):
            self.render(
                source, destination, settings.title or destination.stem, camera=camera, geometry=geometry, frame=frame,
                **appearance, **settings.options(), progress=lambda phase, percent: updates.put((phase, percent, 1, 1)),
            )
            return [destination]

        self.start_job(work)

    def preview_render(self):
        if self.source is None or self.job is not None:
            return
        _, _, appearance = self.snapshot()
        source, geometry, camera = self.source, self.geometry, self.camera
        settings = self.frame_settings
        frame = structure_frame(geometry, camera, appearance["show_cell"], settings, align=is_lateral(camera, geometry))
        options = settings.options()
        options.update(aa_samples=min(settings.aa, 2), ao_samples=min(settings.ao, 8),
                       show_title=False, show_legend=False, preview_limit=540)

        def work(updates):
            with tempfile.TemporaryDirectory(prefix="tachyon_preview_") as folder:
                destination = Path(folder) / "preview.png"
                self.render(
                    source, destination, "", camera=camera, geometry=geometry, frame=frame, **appearance, **options,
                    progress=lambda phase, percent: updates.put((phase, percent, 1, 1)),
                )
                with Image.open(destination) as image:
                    return image.copy()

        self.start_job(work)

    def choose_batch(self):
        if self.job is not None:
            return
        appearance = self.snapshot(validate_current=False)
        paths = filedialog.askopenfilenames(
            parent=self.root, title=tr("Seleccionar POSCAR para el lote"),
            initialdir=self.source.parent if self.source is not None else None,
        )
        if not paths:
            return
        sources = tuple(Path(path) for path in paths)
        popup = tk.Toplevel(self.root)
        popup.title(tr("Cámaras del lote"))
        popup.transient(self.root)
        frame = ttk.Frame(popup, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=tr("{count} estructuras · selecciona las cámaras", count=len(sources))).pack(anchor="w", pady=(0, 6))
        cameras = self.cameras.copy()
        names = list(cameras)
        listing = tk.Listbox(frame, selectmode="multiple", exportselection=False, height=min(len(names), 8))
        listing.pack(fill="both", expand=True)
        listing.insert("end", *(tr(name) if name == "Inicial" else name for name in names))
        listing.selection_set(0, "end")

        def export():
            selected = {names[index]: cameras[names[index]] for index in listing.curselection()}
            if not selected:
                messagebox.showerror(tr("Exportar lote"), tr("Selecciona al menos una cámara."), parent=popup)
                return
            directory = filedialog.askdirectory(parent=popup, title=tr("Carpeta de salida"), initialdir=self.initial_directory())
            if not directory:
                return
            popup.destroy()
            self.output_dir = Path(directory)
            self.start_batch(sources, self.output_dir, selected, appearance, self.frame_settings)

        self.button(frame, "Elegir carpeta y exportar…", export).pack(anchor="e", pady=(6, 0))
        popup.wait_visibility()
        popup.grab_set()

    def start_batch(self, sources, directory, cameras, appearance, settings):
        def work(updates):
            return render_batch(sources, directory, cameras, self.load, self.render,
                                appearance, settings, self.suffix, updates)

        self.start_job(work)

    def initial_directory(self):
        return self.output_dir if self.output_dir.is_dir() else self.output_dir.parent

    def start_job(self, work):
        updates = SimpleQueue()
        self.set_status("Preparando escenas de Tachyon…")
        self.job = self.executor.submit(work, updates)
        self.set_render_buttons()
        self.root.after(70, self.check_render, updates)

    def check_render(self, updates):
        while True:
            try:
                phase, percent, index, total = updates.get_nowait()
            except Empty:
                break
            label = PROGRESS_LABELS[phase]
            prefix = f"{index}/{total} · " if total > 1 else ""
            suffix = "" if percent is None else f" · {percent} %"
            self.set_status(label, prefix=prefix, suffix=suffix)
        if not self.job.done():
            self.root.after(70, self.check_render, updates)
            return
        finished, self.job = self.job, None
        self.set_render_buttons()
        try:
            result = finished.result()
        except Exception as exc:
            self.set_status("El render se interrumpió.")
            messagebox.showerror(tr("Error de renderizado"), str(exc), parent=self.root)
            return
        if isinstance(result, Image.Image):
            self.show_preview(result)
            self.set_status("Vista previa Tachyon lista.")
        elif len(result) == 1:
            self.set_status("PNG guardado en {path}", path=result[0])
        else:
            self.set_status("{count} PNG guardados en {path}", count=len(result), path=result[0].parent)

    def show_preview(self, image):
        if self.preview_window is not None and self.preview_window.winfo_exists():
            self.preview_window.destroy()
        popup = self.preview_window = tk.Toplevel(self.root)
        popup.title(tr("Vista previa rápida · Tachyon"))
        backdrop = Image.new("RGBA", image.size, "#f2f4f7")
        backdrop.alpha_composite(image)
        photo = ImageTk.PhotoImage(backdrop, master=popup)
        label = ttk.Label(popup, image=photo, padding=8)
        label.image = photo
        label.pack()

    def save_preset(self):
        self.apply_appearance(redraw=False)
        self.apply_camera()
        path = filedialog.asksaveasfilename(
            parent=self.root, title=tr("Guardar preset de escena"), defaultextension=".json",
            filetypes=[(tr("Preset JSON"), "*.json")],
        )
        if not path:
            return
        data = {
            "version": 1,
            "active_camera": self.active_camera,
            "cameras": {
                name: dict(view=camera.orientation.view.tolist(), up=camera.orientation.up.tolist(),
                           zoom=camera.zoom, pan=camera.pan, pivot=camera.pivot)
                for name, camera in self.cameras.items()
            },
            "lighting": asdict(self.lighting) if self.lighting is not None else None,
            "original_light": self.original_light_options,
            "model": self.model,
            "colors": {symbol: rgb_hex(color) for symbol, color in self.colors.items()},
            "scales": self.sphere_scales,
            "radii": self.radii,
            "radius_defaults": self.radius_defaults,
            "repetitions": self.repetitions,
            "bond_radius": self.bond_radius,
        }
        destination = Path(path)
        # Keep a valid earlier preset if the new save is interrupted.
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent, delete=False) as handle:
            staged = Path(handle.name)
            try:
                json.dump(data, handle, indent=2, ensure_ascii=False, allow_nan=False)
                handle.write("\n")
                handle.flush()
                staged.replace(destination)
            finally:
                staged.unlink(missing_ok=True)
        self.set_status("Preset guardado en {path}", path=destination)

    def load_preset(self):
        path = filedialog.askopenfilename(parent=self.root, title=tr("Cargar preset de escena"), filetypes=[(tr("Preset JSON"), "*.json")])
        if not path:
            return
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("version") != 1:
            raise ValueError(tr("Este archivo no contiene un preset de escena compatible."))

        def table(item, label):
            if not isinstance(item, dict):
                raise ValueError(tr("{label} debe ser un objeto JSON.", label=tr(label)))
            return item

        def vector(values, size, label, low=-math.inf, high=math.inf):
            if not isinstance(values, list) or len(values) != size:
                raise ValueError(tr("{label} debe tener {size} valores.", label=tr(label), size=size))
            return tuple(number(value, label, low, high) for value in values)

        cameras = {}
        for name, value in table(data["cameras"], "Cámaras").items():
            if not name.strip():
                raise ValueError(tr("El preset contiene una cámara sin nombre."))
            item = table(value, tr("Cámara «{name}»", name=name))
            view = np.array(vector(item["view"], 3, "Dirección"))
            up = np.array(vector(item["up"], 3, "Vertical"))
            if not np.isclose(np.linalg.norm(view), 1) or not np.isclose(np.linalg.norm(up), 1) or abs(view @ up) > 1e-6:
                raise ValueError(tr("Orientación inválida para la cámara «{name}».", name=name))
            cameras[name] = Camera(
                CameraOrientation(view, up), number(item["zoom"], "Zoom", 0.25, 4),
                vector(item["pan"], 2, "Encuadre"), vector(item["pivot"], 3, "Centro de giro"),
            )
        active = data["active_camera"]
        model = data["model"]
        if active not in cameras or model not in MODEL_NAMES:
            raise ValueError(tr("La cámara activa o el modelo del preset no son válidos."))
        lighting = None
        name = "Original"
        original = vector(data["original_light"], 3, "Iluminación actual", 0, 2)
        if data["lighting"] is not None:
            item = table(data["lighting"], "Iluminación")
            lights = tuple(
                DirectionalLight(
                    number(light["azimuth"], "Azimut", -180, 180),
                    number(light["elevation"], "Elevación", -90, 90),
                    number(light["intensity"], "Intensidad", 0, 2),
                    tuple(integer(channel, "Color de luz", 0, 255) for channel in vector(light["color"], 3, "Color de luz")),
                    bool(light["enabled"]),
                )
                for light in item["lights"]
            )  # Each light is validated before replacing the current scene.
            lighting = Lighting(lights, number(item["ambient"], "Luz ambiental", 0, 1),
                                number(item["direct"], "Luz directa", 0, 2))
            name = next((key for key, preset in LIGHTING_PRESETS.items() if preset == lighting), "Personalizada")
        colors = {symbol: hex_rgb(str(color)) for symbol, color in table(data["colors"], "Colores").items()}
        scales = {key: positive(data["scales"][key], "Escala global") for key in MODEL_NAMES}
        radii = {
            key: {symbol: positive(value, tr("Radio de {symbol}", symbol=symbol))
                  for symbol, value in table(data["radii"][key], "Radios").items()}
            for key in MODEL_NAMES
        }
        bond = positive(data["bond_radius"], "Radio de enlace")
        repetitions = validate_repeat(data.get("repetitions", UNIT_REPEAT))
        defaults = table(data.get("radius_defaults", {}), "Radios de partida")
        radius_defaults = dict(self.radius_defaults)
        if "ball_scale" in defaults:
            radius_defaults["ball_scale"] = positive(defaults["ball_scale"], "Escala CPK inicial")
        if "ball_stick_atom_scale" in defaults:
            radius_defaults["ball_stick_atom_scale"] = positive(defaults["ball_stick_atom_scale"], "Escala inicial de bolas")
        if self.atoms is not None:
            self.geometry = self.load(self.atoms, model=model, sphere_scale=scales[model], bond_radius=bond,
                                      radius_overrides=radii[model], repetitions=repetitions, **radius_defaults)

        self.cameras, self.lighting, self.light_name = cameras, lighting, name
        self.custom_lighting = lighting if name == "Personalizada" else None
        self.radius_defaults = radius_defaults
        self.repetitions = repetitions
        for field, value in zip(self.repeat_fields, repetitions):
            field.set(str(value))
        self.original_light_options = original
        self.colors, self.model, self.sphere_scales, self.radii, self.bond_radius = colors, model, scales, radii, bond
        self.refresh_atoms()
        self.activate_camera(active)
        self.set_status("Preset cargado desde {path}", path=path)

    def close(self):
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


def run_viewer(
    source, output_dir, model, suffix, initial_camera, colors, bond_color, load, render,
    *, bond_radius, pixels, aa_samples, ao_samples, original_light_options,
    show_cell=False, dock_icon=None, radius_defaults=None, repetitions=UNIT_REPEAT,
):
    try:
        root = tk.Tk(baseName="SayMOL!", className="SayMOL!")
    except tk.TclError as exc:
        print(tr("No se pudo abrir la ventana del visor: {error}", error=exc))
        return 1
    try:
        root.iconphoto(True, tk.PhotoImage(master=root, file=str(dock_icon or DEFAULT_DOCK_ICON)))
    except tk.TclError as exc:
        print(tr("No se pudo cargar el icono del visor: {error}", error=exc), file=sys.stderr)
    viewer = PoscarViewer(
        root, output_dir, model, suffix, initial_camera, colors, bond_color, load, render,
        bond_radius=bond_radius, show_cell=show_cell, pixels=pixels,
        aa_samples=aa_samples, ao_samples=ao_samples, original_light_options=original_light_options,
        radius_defaults=radius_defaults,
        repetitions=repetitions,
    )
    viewer.enable_drop()
    if source is not None:
        viewer.act(lambda: viewer.open_source(source))
    root.mainloop()
    return 0
