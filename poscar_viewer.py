"""Interactive orthographic preview for the POSCAR renderer."""

from __future__ import annotations

import math
import tkinter as tk
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import numpy as np

from render_poscar_tachyon import CameraOrientation, camera_frame, elevation_orientation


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
        self, root, output_dir, model, suffix, initial_camera, colors, bond_color, load, render
    ):
        self.root = root
        self.output_dir = output_dir
        self.model = model
        self.suffix = suffix
        self.initial_camera = initial_camera
        self.camera = initial_camera
        self.view_label = "Inicial"
        self.colors = {symbol: rgb_hex(color) for symbol, color in colors.items()}
        self.bond_color = rgb_hex(bond_color)
        self.load = load
        self.render = render
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.job: Future | None = None
        self.source = None
        self.geometry = None
        self.drag_origin = None

        root.title("Visor POSCAR")
        root.geometry("900x690")
        root.minsize(630, 400)
        toolbar = ttk.Frame(root, padding=10)
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="Abrir POSCAR…", command=self.open_file).pack(side="left")
        self.render_button = ttk.Button(toolbar, text="Renderizar PNG…", command=self.save_render)
        self.render_button.pack(side="right")
        self.render_button.state(["disabled"])

        views = ttk.Frame(root, padding=(10, 0, 10, 8))
        views.pack(fill="x")
        ttk.Label(views, text="Vista").pack(side="left", padx=(0, 7))
        for plane in ("XY", "XZ", "YZ", "a*", "b*", "c*"):
            ttk.Button(
                views, text=plane, width=4, command=lambda plane=plane: self.select_plane(plane)
            ).pack(side="left", padx=(0, 3))
        self.current_view = ttk.Label(views)
        self.current_view.pack(side="right")

        self.canvas = tk.Canvas(root, background="#f2f4f7", highlightthickness=0, cursor="fleur")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.draw)
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.status = tk.StringVar(value="Abre un POSCAR para empezar.")
        ttk.Label(root, textvariable=self.status, padding=(10, 8)).pack(fill="x")
        root.protocol("WM_DELETE_WINDOW", self.close)

    def open_file(self):
        source = filedialog.askopenfilename(parent=self.root, title="Abrir POSCAR")
        if source:
            self.open_source(Path(source))

    def open_source(self, source: Path):
        try:
            geometry = self.load(source)
        except Exception as exc:
            messagebox.showerror("No se pudo abrir el POSCAR", str(exc), parent=self.root)
            return
        self.source, self.geometry = source, geometry
        self.camera = self.initial_camera
        self.view_label = "Inicial"
        self.status.set(
            f"{source.name}  ·  {len(geometry.symbols)} átomos  ·  {self.model}"
            "  ·  Arrastra para girar"
        )
        if self.job is None:
            self.render_button.state(["!disabled"])
        self.draw()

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
        self.current_view.configure(text=f"Vista actual · {self.view_label}")
        pivot, span = camera_frame(geometry, self.camera, orbit=True)
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        scale = min(max(1, width - 24) / span[0], max(1, height - 24) / span[1])
        basis = np.stack((self.camera.right, -self.camera.up, self.camera.view))

        def project(points):
            return (points - pivot) @ basis.T

        def screen(point):
            return width / 2 + scale * point[0], height / 2 + scale * point[1]

        projected = project(geometry.xyz)
        primitives = [
            (point[2], False, point, radius, self.colors.get(symbol, "#8291a0"))
            for point, radius, symbol in zip(projected, geometry.radii, geometry.symbols)
        ]
        for start, end, radius in geometry.bonds:
            endpoints = project(np.stack((start, end)))
            # Short sections keep a tilted bond behind nearby foreground atoms.
            sections = np.linspace(*endpoints, 5)
            for a, b in zip(sections[:-1], sections[1:]):
                primitives.append(((a[2] + b[2]) / 2, True, (a, b), radius, self.bond_color))

        for _, is_bond, points, radius, color in sorted(primitives, key=lambda item: -item[0]):
            pixels = scale * radius
            if is_bond:
                start, end = points
                self.canvas.create_line(
                    *screen(start), *screen(end), width=max(1, 2 * pixels),
                    fill=color, capstyle="round",
                )
            else:
                x, y = screen(points)
                self.canvas.create_oval(
                    x - pixels, y - pixels, x + pixels, y + pixels, fill=color, outline=""
                )

    def save_render(self):
        if self.source is None or self.job is not None:
            return
        source, geometry, camera = self.source, self.geometry, self.camera
        view_suffix = self.view_label.lower().replace("*", "_normal")
        model_suffix = "_ball-stick" if self.model == "ball-stick" else ""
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
        self.status.set(f"Renderizando {destination.name}…")
        self.job = self.executor.submit(
            self.render, source, destination, destination.stem,
            orientation=camera, geometry=geometry,
        )
        self.root.after(100, self.check_render, destination)

    def check_render(self, destination: Path):
        if not self.job.done():
            self.root.after(100, self.check_render, destination)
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


def run_viewer(source, output_dir, model, suffix, initial_camera, colors, bond_color, load, render):
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        print(f"No se pudo abrir la ventana del visor: {exc}")
        return 1
    viewer = PoscarViewer(root, output_dir, model, suffix, initial_camera, colors, bond_color, load, render)
    if source is not None:
        viewer.open_source(source)
    root.mainloop()
    return 0
