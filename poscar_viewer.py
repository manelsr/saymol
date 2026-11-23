"""Interactive orthographic preview for the POSCAR renderer."""

from __future__ import annotations

import math
import sys
import tkinter as tk
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from queue import Empty, SimpleQueue
from tkinter import colorchooser, filedialog, messagebox, ttk

import numpy as np

from render_poscar_tachyon import (
    CELL_COLOR, FALLBACK_COLOR, CameraOrientation, camera_frame, elevation_orientation,
    hex_rgb, read_structure, unit_cell_edges,
)


FRAME_SURROUND = "#e3e7ed"
AXIS_COLORS = ("#b5293e", "#267647", "#235fba")
DEFAULT_DOCK_ICON = Path(__file__).with_name("poscar_icon.png")
PROGRESS_LABELS = {"color": "Color", "mask": "Máscara de transparencia", "save": "Guardando PNG…"}
MODEL_NAMES = {"space-filling": "CPK (espacio lleno)", "ball-stick": "Bolas y varillas"}
MODEL_KEYS = {label: model for model, label in MODEL_NAMES.items()}


def plane_orientation(plane: str, cell: np.ndarray) -> CameraOrientation:
    if plane == "XY":
        return elevation_orientation(0)
    if plane == "XZ":
        return elevation_orientation(90)
    if plane == "YZ":
        return CameraOrientation(np.array([-1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0]))

    axis = ("a*", "b*", "c*").index(plane)
    first, second = cell[(axis + 1) % 3], cell[(axis + 2) % 3]
    normal = np.cross(first, second)
    length = float(np.linalg.norm(normal))
    if length <= 1e-12:
        raise ValueError(f"El plano de celda de {plane} no tiene una normal definida.")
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


def rgb_hex(color: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*color)


class PoscarViewer:
    def __init__(
        self, root, output_dir, model, suffix, initial_camera, colors, bond_color, load, render,
        *, bond_radius: float, show_cell: bool = False,
    ):
        self.root = root
        self.output_dir = output_dir
        self.model = model
        self.sphere_scales = dict.fromkeys(MODEL_NAMES, 1.0)
        self.bond_radius = bond_radius
        self.suffix = suffix
        self.initial_camera = initial_camera
        self.camera = initial_camera
        self.view_label = "Inicial"
        self.zoom = 1.0
        self.colors = colors.copy()
        self.bond_color = rgb_hex(bond_color)
        self.show_cell = tk.BooleanVar(master=root, value=show_cell)
        self.load = load
        self.render = render
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.job: Future | None = None
        self.source = None
        self.atoms = None
        self.geometry = None
        self.drag_origin = None

        root.title("Visor POSCAR")
        root.geometry("900x690")
        root.minsize(790, 400)
        toolbar = ttk.Frame(root, padding=10)
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="Abrir POSCAR…", command=self.open_file).pack(side="left")
        self.render_button = ttk.Button(toolbar, text="Renderizar PNG…", command=self.save_render)
        self.render_button.pack(side="right")
        self.render_button.state(["disabled"])

        ttk.Label(toolbar, text="Elemento").pack(side="left", padx=(18, 5))
        self.element = ttk.Combobox(toolbar, width=4, state="disabled")
        self.element.pack(side="left")
        self.element.bind("<<ComboboxSelected>>", self.update_color_sample)
        self.color_sample = tk.Frame(toolbar, width=16, height=16, background=rgb_hex(FALLBACK_COLOR))
        self.color_sample.pack(side="left", padx=(7, 4))
        self.color_button = ttk.Button(toolbar, text="Cambiar color…", command=self.choose_color)
        self.color_button.pack(side="left")
        self.color_button.state(["disabled"])
        ttk.Checkbutton(
            toolbar, text="Mostrar celda unidad", variable=self.show_cell, command=self.draw,
        ).pack(side="right", padx=(0, 10))

        geometry_controls = ttk.Frame(root, padding=(10, 0, 10, 8))
        geometry_controls.pack(fill="x")
        ttk.Label(geometry_controls, text="Modelo").pack(side="left", padx=(0, 5))
        self.model_choice = ttk.Combobox(
            geometry_controls, values=tuple(MODEL_NAMES.values()), width=21, state="disabled",
        )
        self.model_choice.set(MODEL_NAMES[model])
        self.model_choice.pack(side="left")
        self.model_choice.bind("<<ComboboxSelected>>", self.apply_geometry)
        ttk.Label(geometry_controls, text="Escala de esferas (×)").pack(side="left", padx=(14, 5))
        self.sphere_input = tk.StringVar(value="1.0")
        self.sphere_entry = ttk.Entry(
            geometry_controls, textvariable=self.sphere_input, width=7, state="disabled",
        )
        self.sphere_entry.pack(side="left")
        self.sphere_entry.bind("<Return>", self.apply_geometry)
        ttk.Label(geometry_controls, text="Radio de enlaces (Å)").pack(side="left", padx=(14, 5))
        self.bond_input = tk.StringVar(value=str(bond_radius))
        self.bond_entry = ttk.Entry(
            geometry_controls, textvariable=self.bond_input, width=7, state="disabled",
        )
        self.bond_entry.pack(side="left")
        self.bond_entry.bind("<Return>", self.apply_geometry)
        self.apply_button = ttk.Button(geometry_controls, text="Aplicar", command=self.apply_geometry)
        self.apply_button.pack(side="left", padx=(9, 0))
        self.apply_button.state(["disabled"])

        views = ttk.Frame(root, padding=(10, 0, 10, 8))
        views.pack(fill="x")
        ttk.Label(views, text="Vista").pack(side="left", padx=(0, 7))
        for plane in ("XY", "XZ", "YZ", "a*", "b*", "c*"):
            ttk.Button(
                views, text=plane, width=4, command=lambda plane=plane: self.select_plane(plane)
            ).pack(side="left", padx=(0, 3))
        ttk.Button(views, text="−", width=2, command=lambda: self.change_zoom(-1)).pack(
            side="left", padx=(10, 2)
        )
        ttk.Button(views, text="+", width=2, command=lambda: self.change_zoom(1)).pack(side="left")
        ttk.Button(views, text="Restablecer vista", command=self.reset_view).pack(
            side="left", padx=(7, 0)
        )
        self.current_view = ttk.Label(views)
        self.current_view.pack(side="right")

        self.canvas = tk.Canvas(root, background="#f2f4f7", highlightthickness=0, cursor="fleur")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.draw)
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<MouseWheel>", self.wheel_zoom)
        if root.tk.call("tk", "windowingsystem") == "x11":
            self.canvas.bind("<Button-4>", lambda _event: self.change_zoom(1))
            self.canvas.bind("<Button-5>", lambda _event: self.change_zoom(-1))
        self.status = tk.StringVar(value="Abre un POSCAR para empezar.")
        ttk.Label(root, textvariable=self.status, padding=(10, 8)).pack(fill="x")
        root.protocol("WM_DELETE_WINDOW", self.close)

    def open_file(self):
        source = filedialog.askopenfilename(parent=self.root, title="Abrir POSCAR")
        if source:
            self.open_source(Path(source))

    def open_source(self, source: Path):
        try:
            atoms = read_structure(source)
            geometry = self.load(
                atoms, model=self.model, sphere_scale=self.sphere_scales[self.model],
                bond_radius=self.bond_radius,
            )
        except Exception as exc:
            messagebox.showerror("No se pudo abrir el POSCAR", str(exc), parent=self.root)
            return
        self.source, self.atoms, self.geometry = source, atoms, geometry
        self.element.configure(state="readonly", values=sorted(set(geometry.symbols)))
        self.element.current(0)
        self.update_color_sample()
        self.color_button.state(["!disabled"])
        self.model_choice.configure(state="readonly")
        self.sphere_entry.state(["!disabled"])
        if self.model == "ball-stick":
            self.bond_entry.state(["!disabled"])
        self.apply_button.state(["!disabled"])
        self.show_structure_status()
        if self.job is None:
            self.render_button.state(["!disabled"])
        self.reset_view()

    def show_structure_status(self):
        if self.job is None:
            self.status.set(
                f"{self.source.name}  ·  {len(self.geometry.symbols)} átomos"
                f"  ·  {MODEL_NAMES[self.model]}  ·  Arrastra para girar"
            )

    def apply_geometry(self, _event=None) -> bool:
        if self.atoms is None:
            return False
        model = MODEL_KEYS[self.model_choice.get()]
        try:
            edited_scale = float(self.sphere_input.get().replace(",", "."))
            bond_radius = float(self.bond_input.get().replace(",", "."))
            if not (math.isfinite(edited_scale) and edited_scale > 0
                    and math.isfinite(bond_radius) and bond_radius > 0):
                raise ValueError
        except ValueError:
            self.model_choice.set(MODEL_NAMES[self.model])
            messagebox.showerror(
                "Radios de la estructura", "La escala y el radio deben ser números positivos.",
                parent=self.root,
            )
            return False

        if (model, edited_scale, bond_radius) == (self.model, self.sphere_scales[self.model], self.bond_radius):
            return True
        scale = edited_scale if model == self.model else self.sphere_scales[model]
        try:
            geometry = self.load(self.atoms, model=model, sphere_scale=scale, bond_radius=bond_radius)
        except Exception as exc:
            self.model_choice.set(MODEL_NAMES[self.model])
            messagebox.showerror("No se pudo actualizar la estructura", str(exc), parent=self.root)
            return False

        self.sphere_scales[self.model] = edited_scale
        self.model, self.bond_radius, self.geometry = model, bond_radius, geometry
        self.sphere_input.set(str(scale))
        self.bond_input.set(str(bond_radius))
        self.bond_entry.configure(state="normal" if model == "ball-stick" else "disabled")
        self.show_structure_status()
        self.draw()
        return True

    def update_color_sample(self, _event=None):
        color = self.colors.get(self.element.get(), FALLBACK_COLOR)
        self.color_sample.configure(background=rgb_hex(color))

    def choose_color(self):
        symbol = self.element.get()
        if not symbol:
            return
        initial = rgb_hex(self.colors.get(symbol, FALLBACK_COLOR))
        _, selected = colorchooser.askcolor(initial, parent=self.root, title=f"Color de {symbol}")
        if selected:
            self.colors[symbol] = hex_rgb(selected)
            self.update_color_sample()
            self.draw()

    def reset_view(self):
        self.camera = self.initial_camera
        self.view_label = "Inicial"
        self.zoom = 1.0
        self.drag_origin = None
        self.draw()

    def change_zoom(self, steps: float):
        if self.geometry is None:
            return
        self.zoom = min(4.0, max(0.25, self.zoom * 1.2**steps))
        self.draw()

    def wheel_zoom(self, event):
        if event.delta:
            steps = event.delta / 120 if abs(event.delta) >= 120 else event.delta / 4
            self.change_zoom(max(-4.0, min(4.0, steps)))
        return "break"

    def select_plane(self, plane: str):
        if self.geometry is None:
            return
        try:
            self.camera = plane_orientation(plane, self.geometry.cell)
        except ValueError as exc:
            messagebox.showerror("Vista de celda", str(exc), parent=self.root)
            return
        self.view_label = plane
        self.draw()

    def press(self, event):
        self.drag_origin = event.x, event.y

    def drag(self, event):
        if self.geometry is None or self.drag_origin is None:
            return
        x, y = self.drag_origin
        self.drag_origin = event.x, event.y
        if (x, y) != self.drag_origin:
            self.camera = rotate_camera(self.camera, event.x - x, event.y - y)
            self.view_label = "Libre"
            self.draw()

    def release(self, _event):
        self.drag_origin = None

    def draw(self, _event=None):
        self.canvas.delete("all")
        geometry = self.geometry
        if geometry is None:
            return
        self.current_view.configure(text=f"{self.view_label} · {self.zoom:.0%}")
        cell_edges = unit_cell_edges(geometry.cell) if self.show_cell.get() else []
        pivot, span = camera_frame(
            geometry, self.camera, orbit=True, frame_zoom=self.zoom, cell_edges=cell_edges,
        )
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        scale = min(max(1, width - 24) / span[0], max(1, height - 24) / span[1])
        basis = np.stack((self.camera.right, -self.camera.up, self.camera.view))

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
                # Short sections let nearer atoms cover the appropriate part of a line.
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
                    fill=color, outline=outline, width=1,
                )

        # Cover the area outside the PNG framing, including cropped atoms at high zoom.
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
        self.canvas.create_oval(
            x - 47, y - 47, x + 47, y + 47, fill="#f2f4f7", outline="#cbd3dd", tags=("axes",),
        )
        aligned = None
        for index in np.argsort(-basis[2]):
            direction = basis[:2, index]
            length = float(np.linalg.norm(direction))
            label, color = "XYZ"[index], AXIS_COLORS[index]
            if length < 0.17:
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

    def save_render(self):
        if self.source is None or self.job is not None or not self.apply_geometry():
            return
        source, geometry, camera = self.source, self.geometry, self.camera
        model, zoom, colors = self.model, self.zoom, self.colors.copy()
        show_cell = self.show_cell.get()
        view_suffix = self.view_label.lower().replace("*", "_normal")
        model_suffix = "_ball-stick" if model == "ball-stick" else ""
        stem = f"{source.stem}{self.suffix}_{view_suffix}{model_suffix}"
        initial_dir = self.output_dir if self.output_dir.is_dir() else self.output_dir.parent
        selected = filedialog.asksaveasfilename(
            parent=self.root, title="Guardar render", initialdir=initial_dir,
            initialfile=f"{stem}.png", defaultextension=".png", filetypes=[("PNG", "*.png")],
        )
        if not selected:
            return
        destination = Path(selected)
        if destination.suffix.lower() != ".png":
            messagebox.showerror("Guardar render", "Usa la extensión .png.", parent=self.root)
            return
        self.output_dir = destination.parent
        self.render_button.state(["disabled"])
        self.status.set("Color · 0 %")
        updates: SimpleQueue[tuple[str, int | None]] = SimpleQueue()
        self.job = self.executor.submit(
            self.render, source, destination, destination.stem,
            orientation=camera, geometry=geometry, model=model, frame_zoom=zoom, colors=colors,
            show_cell=show_cell,
            progress=lambda phase, percent: updates.put((phase, percent)),
        )
        self.root.after(100, self.check_render, destination, updates)

    def check_render(self, destination: Path, updates: SimpleQueue[tuple[str, int | None]]):
        while True:
            try:
                phase, percent = updates.get_nowait()
            except Empty:
                break
            label = PROGRESS_LABELS[phase]
            self.status.set(label if percent is None else f"{label} · {percent} %")
        if not self.job.done():
            self.root.after(100, self.check_render, destination, updates)
            return
        error = self.job.exception()
        self.job = None
        self.render_button.state(["!disabled"])
        if error is not None:
            self.status.set("No se pudo guardar el PNG.")
            messagebox.showerror("Error de renderizado", str(error), parent=self.root)
        else:
            self.status.set(f"PNG guardado en {destination}")

    def close(self):
        self.executor.shutdown(wait=False)
        self.root.destroy()


def run_viewer(
    source, output_dir, model, suffix, initial_camera, colors, bond_color, load, render,
    *, bond_radius: float, show_cell: bool = False, dock_icon: Path | None = None,
):
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        print(f"No se pudo abrir la ventana del visor: {exc}")
        return 1
    try:
        root.iconphoto(True, tk.PhotoImage(master=root, file=str(dock_icon or DEFAULT_DOCK_ICON)))
    except tk.TclError as exc:
        print(f"No se pudo cargar el icono del visor: {exc}", file=sys.stderr)
    viewer = PoscarViewer(
        root, output_dir, model, suffix, initial_camera, colors, bond_color, load, render,
        bond_radius=bond_radius, show_cell=show_cell,
    )
    if source is not None:
        viewer.open_source(source)
    root.mainloop()
    return 0
