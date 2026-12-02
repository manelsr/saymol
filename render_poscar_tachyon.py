#!/usr/bin/env python3
"""Render POSCAR files with the standalone Tachyon ray tracer.

Needs ASE, NumPy, Pillow, and the Tachyon executable. On macOS, the archived
open-source Tachyon source can be built with:

    git clone --depth 1 https://github.com/thesketh/Tachyon.git tachyon-src
    make -C tachyon-src/unix macosx

Then run `python3 render_poscar_tachyon.py`, or pass `--tachyon-bin PATH`.
"""

from __future__ import annotations

import argparse
import glob
import math
import os
import plistlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from importlib import import_module
from itertools import product
from operator import index
from pathlib import Path

import numpy as np
from ase import Atoms
from ase.data import covalent_radii
from ase.io import read
from PIL import Image, ImageDraw, ImageFont, PngImagePlugin
from scipy.spatial import cKDTree


DEFAULT_COLORS = {
    "C": "#90908F",
    "Ti": "#8E98BF",
    "S": "#E07676",
    "Ni": "#CD9351",
    "O": "#DD3B3B",
    "H": "#F0F1F3",
    "Pt": "#A8B3BF",
}
FALLBACK_COLOR = (130, 145, 160)
CELL_COLOR = (76, 96, 116)

# Van der Waals radii in Angstrom (OVITO defaults, ASE for H, O and Pt).
VDW_RADII = {
    "C": 1.70, "S": 1.80, "Ti": 2.00, "Ni": 1.63,
    "H": 1.20, "O": 1.52, "Pt": 1.75,
}
# Match the relative visual sizes in the supplied Tachyon/OVITO reference.
DISPLAY_FACTORS = {"C": 0.65, "S": 0.80, "Ti": 1.00, "Ni": 1.03}
DEFAULT_BALL_SCALE = 0.65
UNIT_REPEAT = (1, 1, 1)
INK = (48, 57, 69)
OUTPUT_DIR = Path(__file__).resolve().parent / "renders_tachyon"
TRANSITION_METALS = {
    "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
    "Y", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd",
    "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
}
TACHYON_PROGRESS = re.compile(r"Rendering Progress:\s+(\d{1,3})% complete")
RenderProgress = Callable[[str, int | None], None]
Cylinder = tuple[np.ndarray, np.ndarray, float]


@dataclass(frozen=True)
class CameraOrientation:
    view: np.ndarray
    up: np.ndarray

    @property
    def right(self) -> np.ndarray:
        # Camera raster convention in Tachyon's camera_init().
        return np.cross(self.up, self.view)


@dataclass(frozen=True)
class Camera:
    orientation: CameraOrientation
    zoom: float = 1.0
    pan: tuple[float, float] = (0.0, 0.0)
    pivot: tuple[float, float, float] = (0.0, 0.0, 0.0)


@dataclass(frozen=True)
class DirectionalLight:
    azimuth: float
    elevation: float
    intensity: float = 1.0
    color: tuple[int, int, int] = (255, 255, 255)
    enabled: bool = True

    def screen_source(self) -> tuple[float, float, float]:
        """Return source components along screen right, up and toward the viewer."""
        azimuth, elevation = map(math.radians, (self.azimuth, self.elevation))
        return (
            math.cos(elevation) * math.sin(azimuth),
            math.sin(elevation),
            math.cos(elevation) * math.cos(azimuth),
        )

    def direction(self, camera: CameraOrientation) -> np.ndarray:
        # Tachyon takes the direction the light travels, away from the source.
        right, up, front = self.screen_source()
        return -right * camera.right - up * camera.up + front * camera.view


@dataclass(frozen=True)
class Lighting:
    lights: tuple[DirectionalLight, ...]
    ambient: float
    direct: float


LIGHTING_PRESETS = {
    "Suave": Lighting((DirectionalLight(-35, 40, 0.85), DirectionalLight(45, 15, 0.30)), 1.0, 0.40),
    "Contraste": Lighting((DirectionalLight(-60, 35, 1.0),), 0.65, 0.80),
    "Uniforme": Lighting((
        DirectionalLight(-55, 35, 0.50), DirectionalLight(55, 35, 0.50),
        DirectionalLight(0, -40, 0.45), DirectionalLight(165, 20, 0.30),
    ), 1.0, 0.33),
}
QUALITY_PRESETS = {"Borrador": (2, 8), "Estándar": (8, 64), "Alta": (16, 128)}
MAC_VIEWER_LAUNCH = "SAYMOL_MAC_VIEWER_LAUNCH"


def launch_macos_viewer(argv: Sequence[str]) -> int:
    # macOS gets the Dock name from the running executable's app bundle.
    # Use this environment's own interpreter, keeping its packages and Tk.
    with tempfile.TemporaryDirectory(prefix="saymol-") as directory:
        contents = Path(directory) / "SayMOL!.app" / "Contents"
        executable = contents / "MacOS" / "SayMOL!"
        executable.parent.mkdir(parents=True)
        executable.symlink_to(Path(sys.executable).absolute())
        with (contents / "Info.plist").open("wb") as stream:
            plistlib.dump({
                "CFBundleExecutable": executable.name,
                "CFBundleDisplayName": "SayMOL!",
                "CFBundleName": "SayMOL!",
                "CFBundleIdentifier": "local.saymol.viewer",
                "CFBundlePackageType": "APPL",
            }, stream)
        env = dict(os.environ, __PYVENV_LAUNCHER__=sys.executable)
        env[MAC_VIEWER_LAUNCH] = "1"
        entry = ["-m", f"{__package__}.render_poscar_tachyon"] if __package__ else [str(Path(__file__).resolve())]
        return subprocess.call([str(executable), *entry, *argv], env=env)


def original_light(camera: CameraOrientation) -> np.ndarray:
    if camera.view[2] < -0.999:
        direction = np.array([-0.38, 0.48, 0.79])
    else:
        direction = -0.55 * camera.view + 0.65 * camera.up + 0.25 * camera.right
    return direction / np.linalg.norm(direction)


def original_lighting(camera: CameraOrientation, ambient: float, intensity: float, direct: float) -> Lighting:
    source = -original_light(camera)
    azimuth = math.degrees(math.atan2(source @ camera.right, -source @ camera.view))
    elevation = math.degrees(math.asin(np.clip(source @ camera.up, -1.0, 1.0)))
    return Lighting((DirectionalLight(azimuth, elevation, intensity),), ambient, direct)


@dataclass(frozen=True)
class StructureGeometry:
    xyz: np.ndarray
    cell: np.ndarray
    symbols: list[str]
    radii: np.ndarray
    bonds: list[Cylinder]


def hex_rgb(value: str) -> tuple[int, int, int]:
    value = value.strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", value):
        raise argparse.ArgumentTypeError(f"Color {value!r}: se esperaba #RRGGBB")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))


def parse_colors(overrides: list[str]) -> dict[str, tuple[int, int, int]]:
    colors = {element: hex_rgb(value) for element, value in DEFAULT_COLORS.items()}
    for override in overrides:
        if "=" not in override:
            raise ValueError(f"Color inválido {override!r}; formato: Elemento=#RRGGBB")
        element, value = override.split("=", 1)
        if not re.fullmatch(r"[A-Z][a-z]?$", element.strip()):
            raise ValueError(f"Símbolo químico inválido en {override!r}")
        colors[element.strip()] = hex_rgb(value)
    return colors


def tachyon_executable(requested: Path | None) -> Path:
    if requested is not None:
        if requested.is_file() and os.access(requested, os.X_OK):
            return requested.resolve()
        raise FileNotFoundError(f"Tachyon no es ejecutable en la ruta indicada: {requested}")

    which = shutil.which("tachyon") or shutil.which("tachyon-bin")
    script_dir = Path(__file__).resolve().parent
    candidates = [Path(which)] if which else []
    candidates.append(script_dir / "tachyon")
    if not __package__:
        candidates.extend(script_dir / f"tachyon-src/compile/{target}/tachyon"
                          for target in ("macosx", "macosx-thr", "linux-64-thr"))
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate.resolve()
    raise FileNotFoundError(
        "No encuentro Tachyon. Instálalo con «conda install -c conda-forge tachyon» "
        "y activa ese entorno, o indica la ruta al ejecutable con --tachyon-bin."
    )


def find_bonds(
    atoms,
    xyz: np.ndarray,
    atom_radii: list[float],
    factor: float,
    include_metal_metal: bool,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Find covalent neighbors explicitly present inside this POSCAR cell."""
    if len(atoms) < 2:
        return []
    symbols = atoms.get_chemical_symbols()
    cov_radii = covalent_radii[atoms.numbers]
    bonds: list[tuple[np.ndarray, np.ndarray]] = []
    # Query only direct, nearby pairs even for large visual supercells.
    # The per-element covalent cutoff below still decides which pairs bond.
    cutoff_max = np.nextafter(2 * factor * float(cov_radii.max()), np.inf)
    pairs = cKDTree(xyz).query_pairs(cutoff_max)
    for i, j in sorted(pairs):
        if (
            not include_metal_metal
            and symbols[i] in TRANSITION_METALS
            and symbols[j] in TRANSITION_METALS
        ):
            continue
        # Use the direct in-cell separation, not a minimum-image distance:
        # ball-and-stick must not invent atoms or bonds across boundaries.
        displacement = np.asarray(xyz[j] - xyz[i], dtype=float)
        distance = float(np.linalg.norm(displacement))
        cutoff = factor * (cov_radii[i] + cov_radii[j])
        if distance <= 1e-6 or distance > cutoff:
            continue
        direction = displacement / distance
        # End rods just inside each ball, avoiding deep cylinder/sphere
        # intersections that produce unnaturally dark AO pinholes.
        trim_i = min(atom_radii[i] * 0.80, distance * 0.40)
        trim_j = min(atom_radii[j] * 0.80, distance * 0.40)
        start = xyz[i] + direction * trim_i
        end = xyz[i] + displacement - direction * trim_j
        if np.linalg.norm(end - start) > 1e-5:
            bonds.append((start, end))
    return bonds


def unit_cell_edges(cell: np.ndarray) -> list[Cylinder]:
    """Return each of the twelve edges of the POSCAR cell once."""
    radius = 0.003 * float(np.linalg.norm(cell, axis=1).min())
    edges = []
    for corner in product((0, 1), repeat=3):
        start = np.array(corner) @ cell
        for axis, vector in enumerate(cell):
            if corner[axis] == 0:
                edges.append((start, start + vector, radius))
    return edges


def cylinder_text(start: np.ndarray, end: np.ndarray, radius: float, material: str) -> list[str]:
    axis = end - start
    axis_length = float(np.linalg.norm(axis))
    if axis_length <= 1e-8:
        return []
    normal = axis / axis_length
    lines = [
        "  FCYLINDER",
        f"    BASE {start[0]:.10f} {start[1]:.10f} {start[2]:.10f}",
        f"    APEX {end[0]:.10f} {end[1]:.10f} {end[2]:.10f}",
        f"    RAD {radius:.10f}",
        f"    {material}",
    ]
    # Tachyon's finite cylinders are open shells; close them with disks.
    for center in (start, end):
        lines.extend(
            [
                "  RING",
                f"    CENTER {center[0]:.10f} {center[1]:.10f} {center[2]:.10f}",
                f"    NORMAL {normal[0]:.10f} {normal[1]:.10f} {normal[2]:.10f}",
                "    INNER 0.0",
                f"    OUTER {radius:.10f}",
                f"    {material}",
            ]
        )
    return lines


def scene_text(
    symbols: list[str],
    sphere_instances: list[tuple[str, np.ndarray, float]],
    bond_instances: list[Cylinder],
    color_map: dict[str, tuple[int, int, int]],
    bond_color: tuple[int, int, int],
    model: str,
    width: int,
    height: int,
    zoom: float,
    camera_center: np.ndarray,
    view_direction: np.ndarray,
    up_direction: np.ndarray,
    aa_samples: int,
    ao_samples: int,
    ao_brightness: float,
    direct_brightness: float,
    direct_rescale: float,
    specular_amount: float,
    mask_only: bool = False,
    *,
    cell_edges: Sequence[Cylinder] = (),
    lighting: Lighting | None = None,
) -> str:
    lines = [
        "BEGIN_SCENE",
        f"  RESOLUTION {width} {height}",
        "  BACKGROUND 0.0 0.0 0.0",
    ]
    if lighting is not None:
        ao_brightness, direct_rescale = lighting.ambient, lighting.direct
    if not mask_only:
        lines.extend(
            [
                "  SHADER_MODE FULL",
                "    AMBIENT_OCCLUSION",
                f"      AMBIENT_COLOR {ao_brightness:.5f} {ao_brightness:.5f} {ao_brightness:.5f}",
                f"      RESCALE_DIRECT {direct_rescale:.5f}",
                f"      SAMPLES {ao_samples}",
                "  END_SHADER_MODE",
            ]
        )
    lines.extend(
        [
            "  CAMERA",
            "    PROJECTION ORTHOGRAPHIC",
            f"    ZOOM {zoom:.14g}",
            "    ASPECTRATIO 1.0",
            f"    ANTIALIASING {aa_samples}",
            "    RAYDEPTH 8",
            f"    CENTER {camera_center[0]:.10f} {camera_center[1]:.10f} {camera_center[2]:.10f}",
            f"    VIEWDIR {view_direction[0]:.10f} {view_direction[1]:.10f} {view_direction[2]:.10f}",
            f"    UPDIR {up_direction[0]:.10f} {up_direction[1]:.10f} {up_direction[2]:.10f}",
            "  END_CAMERA",
        ]
    )

    if not mask_only:
        camera = CameraOrientation(view_direction, up_direction)
        if lighting is None:
            lights = [(original_light(camera), (direct_brightness,) * 3)]
        else:
            lights = [
                (light.direction(camera), tuple(light.intensity * channel / 255 for channel in light.color))
                for light in lighting.lights if light.enabled and light.intensity > 0
            ]
        for direction, rgb in lights:
            lines.extend([
                "  DIRECTIONAL_LIGHT",
                "    DIRECTION " + " ".join(f"{value:.7f}" for value in direction),
                "    COLOR " + " ".join(f"{value:.5f}" for value in rgb),
            ])

    texture_colors = {
        symbol: color_map.get(symbol, FALLBACK_COLOR)
        for symbol in sorted(set(symbols))
    }
    if bond_instances:
        texture_colors["BondMaterial"] = bond_color
    if cell_edges:
        texture_colors["CellMaterial"] = CELL_COLOR
    for symbol, element_color in texture_colors.items():
        rgb = (255, 255, 255) if mask_only else element_color
        normalized = [channel / 255.0 for channel in rgb]
        if mask_only or symbol == "CellMaterial":
            ambient, diffuse, specular = 1.0, 0.0, 0.0
        elif model == "ball-stick":
            ambient, specular = 0.40, specular_amount
            diffuse = 0.60 - specular
        else:
            ambient, specular = 0.20, specular_amount
            diffuse = 0.80 - specular
        lines.extend(
            [
                f"  TEXDEF {symbol}",
                f"    AMBIENT {ambient:.4f} DIFFUSE {diffuse:.4f} SPECULAR {specular:.4f} OPACITY 1.0",
                f"    COLOR {normalized[0]:.7f} {normalized[1]:.7f} {normalized[2]:.7f}",
                "    TEXFUNC 0",
            ]
        )

    for symbol, center, radius in sphere_instances:
        lines.extend(
            [
                "  SPHERE",
                f"    CENTER {center[0]:.10f} {center[1]:.10f} {center[2]:.10f}",
                f"    RAD {radius:.10f}",
                f"    {symbol}",
            ]
        )
    for cylinders, material in ((bond_instances, "BondMaterial"), (cell_edges, "CellMaterial")):
        for start, end, radius in cylinders:
            lines.extend(cylinder_text(start, end, radius, material))
    lines.append("END_SCENE")
    return "\n".join(lines) + "\n"


def run_tachyon(
    executable: Path, scene: str, destination: Path, workdir: Path, *,
    mask_only: bool = False, progress: RenderProgress | None = None,
) -> Image.Image:
    # Keep user filenames out of Tachyon's temporary filenames.
    pass_name = "mask" if mask_only else "color"
    scene_path = workdir / f"{pass_name}.dat"
    targa_path = workdir / f"{pass_name}.tga"
    scene_path.write_text(scene, encoding="ascii")
    percent = 0
    if progress is not None:
        progress(pass_name, percent)
    messages = []
    with subprocess.Popen(
        [str(executable), scene_path.name, "-o", targa_path.name, "-format", "TARGA", "-V"],
        cwd=workdir,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    ) as process:
        # Text mode also splits the carriage returns used by this progress meter.
        assert process.stdout is not None
        for line in process.stdout:
            match = TACHYON_PROGRESS.search(line)
            if match is None:
                messages.append(line)
            elif progress is not None:
                reported = int(match[1])
                if percent < reported <= 100:
                    percent = reported
                    progress(pass_name, percent)
        returncode = process.wait()
    if returncode or not targa_path.is_file():
        detail = "".join(messages).strip()
        raise RuntimeError(f"Tachyon no pudo renderizar {destination.name}:\n{detail}")
    with Image.open(targa_path) as image:
        return image.convert("RGB")


def read_structure(source: Path) -> Atoms:
    atoms = read(source, format="vasp")
    if len(atoms) == 0:
        raise ValueError("el POSCAR no contiene átomos")
    return atoms


def model_radius(symbol: str, *, model: str, ball_scale: float, ball_stick_atom_scale: float) -> float:
    radius = VDW_RADII.get(symbol, 1.35) * DISPLAY_FACTORS.get(symbol, 1.0) * ball_scale
    return radius * ball_stick_atom_scale if model == "ball-stick" else radius


def validate_repeat(values: Sequence[int]) -> tuple[int, int, int]:
    try:
        a, b, c = map(index, values)
        if min(a, b, c) >= 1:
            return a, b, c
    except (TypeError, ValueError):
        pass
    raise ValueError("Las réplicas A, B y C deben ser enteros mayores o iguales a 1.")


def repeat_suffix(repetitions: tuple[int, int, int]) -> str:
    return "_" + "x".join(map(str, repetitions)) if repetitions != UNIT_REPEAT else ""


def load_geometry(
    source: Path | Atoms,
    *,
    ball_scale: float,
    model: str,
    bond_factor: float,
    include_metal_metal: bool,
    ball_stick_atom_scale: float,
    bond_radius: float,
    sphere_scale: float = 1.0,
    radius_overrides: Mapping[str, float] | None = None,
    repetitions: Sequence[int] = UNIT_REPEAT,
) -> StructureGeometry:
    atoms = source if isinstance(source, Atoms) else read_structure(source)
    repetitions = validate_repeat(repetitions)
    if repetitions != UNIT_REPEAT:
        atoms = atoms.repeat(repetitions)
    cell = np.asarray(atoms.cell, dtype=float)
    # Keep the original coordinates and translated copies outside [0, 1).
    xyz = atoms.get_scaled_positions(wrap=False) @ cell
    symbols = atoms.get_chemical_symbols()
    overrides = radius_overrides or {}
    by_element = {
        symbol: overrides[symbol] if symbol in overrides else model_radius(
            symbol, model=model, ball_scale=ball_scale, ball_stick_atom_scale=ball_stick_atom_scale,
        )
        for symbol in set(symbols)
    }
    radii = np.array([by_element[symbol] * sphere_scale for symbol in symbols])
    if not np.all(np.isfinite(radii) & (radii > 0)):
        raise ValueError("Los radios efectivos deben ser positivos y finitos.")
    bonds = []
    if model == "ball-stick":
        bonds = [
            (start, end, bond_radius)
            for start, end in find_bonds(atoms, xyz, radii, bond_factor, include_metal_metal)
        ]
    return StructureGeometry(xyz, cell, symbols, radii, bonds)


def elevation_orientation(degrees: float) -> CameraOrientation:
    elevation = math.radians(degrees)
    sin_elev, cos_elev = math.sin(elevation), math.cos(elevation)
    return CameraOrientation(
        np.array([0.0, sin_elev, -cos_elev]),
        np.array([0.0, cos_elev, sin_elev]),
    )


def camera_frame(
    geometry: StructureGeometry, orientation: CameraOrientation, *, orbit: bool,
    frame_zoom: float = 1.0, cell_edges: Sequence[Cylinder] = (),
    pan: tuple[float, float] = (0.0, 0.0),
    pivot_offset: tuple[float, float, float] = (0.0, 0.0, 0.0),
    margin: float = 0.55,
    reference: tuple[str, float] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Return the target point and visible span along the raster axes."""
    basis = np.stack((orientation.right, orientation.up))
    projected = geometry.xyz @ basis.T
    radii = geometry.radii[:, None]
    lower = np.min(projected - radii, axis=0)
    upper = np.max(projected + radii, axis=0)
    cylinders = [*geometry.bonds, *cell_edges] if orbit else cell_edges
    if cylinders:
        starts, ends, cylinder_radii = zip(*cylinders)
        starts, ends = np.stack(starts), np.stack(ends)
        axes = ends - starts
        axes /= np.linalg.norm(axes, axis=1, keepdims=True)
        radial_span = np.sqrt(np.clip(1 - (axes @ basis.T)**2, 0, 1))
        radial_span *= np.asarray(cylinder_radii)[:, None]
        projected_starts, projected_ends = starts @ basis.T, ends @ basis.T
        lower = np.minimum(lower, (np.minimum(projected_starts, projected_ends) - radial_span).min(axis=0))
        upper = np.maximum(upper, (np.maximum(projected_starts, projected_ends) + radial_span).max(axis=0))

    if orbit:
        pivot = geometry.xyz.mean(axis=0) + pivot_offset
        if reference is not None:
            normal = np.cross(*geometry.cell[:2])
            length = np.linalg.norm(normal)
            if length <= 1e-12 or abs((normal / length) @ orientation.up) < 1 - 1e-6:
                raise ValueError("Para alinear el plano AB, usa una cámara lateral con su normal en vertical.")
            if normal @ geometry.cell[2] < 0:
                normal = -normal
            normal /= length
            element, tolerance = reference
            heights = geometry.xyz[np.array(geometry.symbols) == element] @ normal
            if not len(heights):
                raise ValueError(f"No hay átomos de {element} para definir el plano de referencia.")
            level = heights[heights >= max(heights) - tolerance].mean()
            pivot += normal * (level - pivot @ normal)
        center = basis @ pivot
        span = 2 * (np.maximum(center - lower, upper - center) + margin)
        return pivot + np.asarray(pan) @ basis, span / frame_zoom

    # Retain the CLI's in-plane cell footprint for the legacy elevation views.
    if not cell_edges:
        a, b = geometry.cell[:2]
        footprint = np.array([np.zeros(3), a, b, a + b])
        footprint[:, 2] = geometry.xyz[:, 2].mean()
        projected_cell = footprint @ basis.T
        lower = np.minimum(lower, projected_cell.min(axis=0))
        upper = np.maximum(upper, projected_cell.max(axis=0))
    lower -= margin
    upper += margin
    return ((lower + upper) * 0.5) @ basis, (upper - lower) / frame_zoom


def raster_frame(
    span: Sequence[float], longest_edge: int, pixels_per_angstrom: float | None = None,
    preview_limit: int | None = None,
) -> tuple[int, int, float]:
    """Return raster width, height and actual orthographic density."""
    scale = pixels_per_angstrom if pixels_per_angstrom is not None else (longest_edge - 2) / max(span)
    if preview_limit is not None:
        scale = min(scale, (preview_limit - 2) / max(span))
    width, height = (round(length * scale) + 2 for length in span)
    if max(width, height) >= 65536:
        raise ValueError("La resolución supera el tamaño máximo de Tachyon/TGA. Reduce los píxeles por Å.")
    return width, height, scale


def append_footer(
    art: Image.Image, title: str, legend: bool, symbols: Sequence[str],
    colors: Mapping[str, tuple[int, int, int]], longest_edge: int,
    background: tuple[int, int, int] | None,
) -> Image.Image:
    if not title and not legend:
        if background is None:
            return art
        canvas = Image.new("RGBA", art.size, (*background, 255))
        canvas.alpha_composite(art)
        return canvas

    width, height = art.size
    font_size = max(10, min(int(longest_edge * 0.020), width // 8))
    small_size = max(9, int(font_size * 0.68))
    try:
        font = ImageFont.truetype("Arial.ttf", font_size)
        small_font = ImageFont.truetype("Arial.ttf", small_size)
    except OSError:
        font = ImageFont.load_default(size=font_size)
        small_font = ImageFont.load_default(size=small_size)
    margin = min(max(4, font_size), width // 6)
    available = width - 2 * margin
    title_lines = []
    for paragraph in title.splitlines():
        line = ""
        for word in paragraph.split():
            candidate = f"{line} {word}" if line else word
            if line and font.getlength(candidate) > available:
                title_lines.append(line)
                line = word
            else:
                line = candidate
            while len(line) > 1 and font.getlength(line) > available:
                cut = max(1, int(len(line) * available / font.getlength(line)))
                title_lines.append(line[:cut])
                line = line[cut:]
        if line:
            title_lines.append(line)

    dot = max(6, small_size * 2 // 3)
    gap = max(3, small_size // 3)
    legend_rows: list[list[tuple[str, int]]] = []
    x = margin
    if legend:
        legend_rows.append([])
        for symbol in sorted(set(symbols), key=lambda symbol: (symbol not in colors, symbol)):
            item_width = dot + gap + math.ceil(small_font.getlength(symbol))
            if x + item_width > width - margin and legend_rows[-1]:
                legend_rows.append([])
                x = margin
            legend_rows[-1].append((symbol, x))
            x += item_width + gap * 3

    line_height, row_height = font_size + gap * 2, small_size + gap * 2
    footer_height = max(
        min(max(150, int(longest_edge * 0.085)), max(28, width // 2)),
        len(title_lines) * line_height + len(legend_rows) * row_height + 2 * margin,
    )
    bg = (*background, 255) if background is not None else (0, 0, 0, 0)
    ink = (245, 246, 248) if background and np.dot(background, (0.299, 0.587, 0.114)) < 125 else INK
    canvas = Image.new("RGBA", (width, height + footer_height), bg)
    canvas.alpha_composite(art)
    draw = ImageDraw.Draw(canvas)
    y = height + (footer_height - len(title_lines) * line_height - len(legend_rows) * row_height) // 2
    for line in title_lines:
        draw.text((margin, y + line_height // 2), line, fill=ink, font=font, anchor="lm")
        y += line_height
    for row in legend_rows:
        center = y + row_height // 2
        for symbol, x in row:
            draw.ellipse((x, center - dot // 2, x + dot, center + dot // 2), fill=colors.get(symbol, FALLBACK_COLOR))
            draw.text((x + dot + gap, center), symbol, fill=ink, font=small_font, anchor="lm")
        y += row_height
    return canvas


def render_structure(
    source: Path,
    destination: Path,
    image_label: str,
    executable: Path,
    colors: dict[str, tuple[int, int, int]],
    longest_edge: int,
    ball_scale: float,
    model: str,
    bond_factor: float,
    include_metal_metal: bool,
    ball_stick_atom_scale: float,
    bond_radius: float,
    bond_color: tuple[int, int, int],
    aa_samples: int,
    ao_samples: int,
    ao_brightness: float,
    direct_brightness: float,
    direct_rescale: float,
    specular_amount: float,
    elevation_degrees: float,
    *,
    orientation: CameraOrientation | None = None,
    geometry: StructureGeometry | None = None,
    frame_zoom: float = 1.0,
    progress: RenderProgress | None = None,
    show_cell: bool = False,
    camera: Camera | None = None,
    frame: tuple[np.ndarray, np.ndarray] | None = None,
    lighting: Lighting | None = None,
    margin: float = 0.55,
    pixels_per_angstrom: float | None = None,
    preview_limit: int | None = None,
    background: tuple[int, int, int] | None = None,
    show_title: bool = True,
    show_legend: bool = True,
    overwrite: bool = True,
    repetitions: Sequence[int] = UNIT_REPEAT,
) -> None:
    if destination.resolve() == source.resolve() or (
        destination.exists() and source.exists() and destination.samefile(source)
    ):
        raise ValueError("el PNG de salida coincide con el POSCAR de entrada")

    if geometry is None:
        geometry = load_geometry(
            source, ball_scale=ball_scale, model=model, bond_factor=bond_factor,
            include_metal_metal=include_metal_metal, ball_stick_atom_scale=ball_stick_atom_scale,
            bond_radius=bond_radius, repetitions=repetitions,
        )
    orbit = camera is not None or orientation is not None
    view = camera or Camera(orientation or elevation_orientation(elevation_degrees), frame_zoom)
    cell_edges = unit_cell_edges(geometry.cell) if show_cell else []
    target, span = frame if frame is not None else camera_frame(
        geometry, view.orientation, orbit=orbit, frame_zoom=view.zoom, cell_edges=cell_edges,
        pan=view.pan, pivot_offset=view.pivot, margin=margin,
    )
    view_direction, up_direction = view.orientation.view, view.orientation.up
    padding = max(geometry.radii) + 0.55
    sphere_instances = list(zip(geometry.symbols, geometry.xyz, geometry.radii))
    width, art_height, scale = raster_frame(span, longest_edge, pixels_per_angstrom, preview_limit)
    # Tachyon's vertical span is 1/zoom. Use the actual, integer raster height
    # so both axes have exactly the requested density after pixel rounding.
    zoom = scale / art_height
    if orbit:
        depth = float(np.max(np.abs((geometry.xyz - target) @ view_direction))) + padding
    else:
        depth = float(np.ptp(geometry.xyz[:, 2]))
    if cell_edges:
        depth = max(
            depth,
            max(abs((point - target) @ view_direction) + radius
                for start, end, radius in cell_edges for point in (start, end)),
        )
    camera_distance = max(30.0, depth + max(span) * 3.0)
    camera_center = target - view_direction * camera_distance

    color_scene = scene_text(
        geometry.symbols, sphere_instances, geometry.bonds, colors, bond_color, model,
        width, art_height, zoom, camera_center, view_direction, up_direction,
        aa_samples, ao_samples, ao_brightness, direct_brightness, direct_rescale, specular_amount,
        cell_edges=cell_edges, lighting=lighting,
    )
    mask_scene = scene_text(
        geometry.symbols, sphere_instances, geometry.bonds, colors, bond_color, model,
        width, art_height, zoom, camera_center, view_direction, up_direction,
        aa_samples, 0, 1.0, 0.0, 0.0, 0.0, mask_only=True, cell_edges=cell_edges,
    )

    with tempfile.TemporaryDirectory(prefix="tachyon_render_") as temp_name:
        temp_dir = Path(temp_name)
        rgb_image = run_tachyon(executable, color_scene, destination, temp_dir, progress=progress)
        mask_image = run_tachyon(
            executable, mask_scene, destination, temp_dir, mask_only=True, progress=progress
        )

    if progress is not None:
        progress("save", None)
    rgb = np.asarray(rgb_image, dtype=np.float32)
    mask_rgb = np.asarray(mask_image, dtype=np.float32)
    coverage = mask_rgb.max(axis=2)
    alpha = coverage / 255.0

    # Tachyon writes RGB/Targa, so a second solid-white pass supplies the exact
    # antialiased silhouette. Unpremultiply the color pass to retain clean edges.
    unpremultiplied = np.zeros_like(rgb)
    visible = alpha > (0.5 / 255.0)
    unpremultiplied[visible] = rgb[visible] / alpha[visible, None]
    rgba = np.dstack(
        (np.clip(unpremultiplied, 0, 255).astype(np.uint8), np.rint(alpha * 255).astype(np.uint8))
    )
    art = Image.fromarray(rgba, mode="RGBA")

    canvas = append_footer(
        art, image_label if show_title else "", show_legend, geometry.symbols, colors,
        max(art.size), background,
    )
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("Pixels per Angstrom", f"{scale:.12g}")
    metadata.add_text("Structure raster", f"{width}x{art_height}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".tachyon-", delete=False) as output:
        staged = Path(output.name)
    try:
        canvas.save(staged, format="PNG", optimize=preview_limit is None, dpi=(300, 300), pnginfo=metadata)
        if overwrite:
            # Replace atomically and leave an earlier render intact if encoding fails.
            os.replace(staged, destination)
        else:
            os.link(staged, destination)
    finally:
        staged.unlink(missing_ok=True)


def viewer_main() -> int:
    return main(["--viewer", *sys.argv[1:]])


def main(argv: Sequence[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        description="Renderiza POSCAR con el motor Tachyon: AO, sombras y supersampling."
    )
    parser.add_argument("-i", "--input", action="append", type=Path, help="POSCAR; se puede repetir")
    parser.add_argument("--viewer", action="store_true", help="abre el visor interactivo")
    parser.add_argument("--show-cell", action="store_true", help="muestra la celda unidad")
    parser.add_argument("--repeat", type=int, nargs=3, metavar=("A", "B", "C"), default=UNIT_REPEAT,
                        help="réplicas en los vectores de celda (default 1 1 1)")
    parser.add_argument("--dock-icon", type=Path, metavar="PNG", help="icono personalizado del visor")
    default_output = Path.cwd() / "renders_tachyon" if __package__ else OUTPUT_DIR
    parser.add_argument("-o", "--output-dir", type=Path, default=default_output)
    parser.add_argument("--tachyon-bin", type=Path, help="ruta al ejecutable Tachyon")
    parser.add_argument("--pixels", type=int, default=3600, help="lado más largo (default 3600)")
    parser.add_argument("--model", choices=("space-filling", "ball-stick"), default="space-filling",
                        help="representación atómica (default: space-filling)")
    parser.add_argument("--ball-scale", type=float, default=DEFAULT_BALL_SCALE)
    parser.add_argument("--ball-stick-atom-scale", type=float, default=0.42,
                        help="factor de radio de esfera en ball-stick (default 0.42)")
    parser.add_argument("--bond-factor", type=float, default=1.20,
                        help="corte de enlace: factor por suma de radios covalentes (default 1.20)")
    parser.add_argument("--bond-radius", type=float, default=0.095,
                        help="radio de varillas en Angstrom (default 0.095)")
    parser.add_argument("--bond-color", type=hex_rgb, default=hex_rgb("#7C8490"),
                        help="color de los enlaces (default #7C8490)")
    parser.add_argument("--exclude-metal-metal", action="store_true",
                        help="omite enlaces metal-metal si la red queda demasiado densa")
    parser.add_argument("--aa-samples", type=int, default=8, help="supersampling de Tachyon (default 8)")
    parser.add_argument("--ao-samples", type=int, default=64, help="muestras de ambient occlusion (default 64)")
    parser.add_argument("--ao-brightness", type=float, default=1.0, help="luz ambiental AO, 0-1")
    parser.add_argument("--direct-brightness", type=float, default=1.0, help="luz direccional, 0-1")
    parser.add_argument("--direct-rescale", type=float, default=0.35,
                        help="factor de luz directa en Tachyon (default 0.35; menor=menos sombra dura)")
    parser.add_argument("--specular", type=float, default=0.0,
                        help="reflejo especular, 0 lo elimina (default 0)")
    parser.add_argument("--elevation", type=float, default=0.0,
                        help="inclinación desde XY: 0=cenital, 90=lateral (default 0)")
    parser.add_argument("--suffix", default="", help="sufijo para el nombre del PNG (p. ej. _side)")
    parser.add_argument("--color", action="append", default=[], metavar="ELEMENTO=#RRGGBB")
    args = parser.parse_args(argv)

    if args.pixels < 800 or args.ball_scale <= 0:
        parser.error("--pixels debe ser >=800 y --ball-scale >0")
    if not 0 < args.ball_stick_atom_scale <= 1 or args.bond_factor <= 0 or args.bond_radius <= 0:
        parser.error("--ball-stick-atom-scale debe estar en (0,1], --bond-factor y --bond-radius >0")
    if args.aa_samples < 0 or args.ao_samples < 1:
        parser.error("--aa-samples debe ser >=0 y --ao-samples >=1")
    if not 0 <= args.ao_brightness <= 1 or not 0 <= args.direct_brightness <= 1:
        parser.error("--ao-brightness y --direct-brightness deben estar entre 0 y 1")
    if not 0 <= args.direct_rescale <= 2:
        parser.error("--direct-rescale debe estar entre 0 y 2")
    if not 0 <= args.specular <= 0.3:
        parser.error("--specular debe estar entre 0 y 0.3")
    if not 0 <= args.elevation <= 90:
        parser.error("--elevation debe estar entre 0 y 90 grados")

    try:
        repetitions = validate_repeat(args.repeat)
        colors = parse_colors(args.color)
        executable = tachyon_executable(args.tachyon_bin)
    except (ValueError, argparse.ArgumentTypeError, FileNotFoundError) as exc:
        parser.error(str(exc))

    geometry_options = dict(
        ball_scale=args.ball_scale,
        model=args.model,
        bond_factor=args.bond_factor,
        include_metal_metal=not args.exclude_metal_metal,
        ball_stick_atom_scale=args.ball_stick_atom_scale,
        bond_radius=args.bond_radius,
        repetitions=repetitions,
    )
    render = partial(
        render_structure, executable=executable, colors=colors, longest_edge=args.pixels,
        bond_color=args.bond_color, aa_samples=args.aa_samples, ao_samples=args.ao_samples,
        ao_brightness=args.ao_brightness, direct_brightness=args.direct_brightness,
        direct_rescale=args.direct_rescale, specular_amount=args.specular,
        elevation_degrees=args.elevation, show_cell=args.show_cell, **geometry_options,
    )
    if args.viewer:
        if args.input and len(args.input) > 1:
            parser.error("--viewer admite un POSCAR inicial")
        if sys.platform == "darwin" and os.environ.pop(MAC_VIEWER_LAUNCH, None) is None:
            result = launch_macos_viewer(argv)
            if result != -signal.SIGABRT:
                return result
            print("macOS interrumpió el lanzador de SayMOL!. Abriendo el visor directamente.", file=sys.stderr)
        try:
            viewer = import_module(".poscar_viewer", __package__) if __package__ else import_module("poscar_viewer")
        except ImportError as exc:
            parser.error(f"el visor necesita un intérprete Python con Tkinter ({exc})")
        return viewer.run_viewer(
            args.input[0] if args.input else None, args.output_dir, args.model, args.suffix,
            elevation_orientation(args.elevation), colors, args.bond_color,
            partial(load_geometry, **geometry_options), render, bond_radius=args.bond_radius,
            show_cell=args.show_cell, dock_icon=args.dock_icon,
            pixels=args.pixels, aa_samples=args.aa_samples, ao_samples=args.ao_samples,
            original_light_options=(args.ao_brightness, args.direct_brightness, args.direct_rescale),
            radius_defaults=dict(ball_scale=args.ball_scale, ball_stick_atom_scale=args.ball_stick_atom_scale),
            repetitions=repetitions,
        )

    inputs = args.input or [Path(name) for name in sorted(glob.glob("POSCAR*")) if Path(name).is_file()]
    if not inputs:
        parser.error("no encontré POSCAR*; indica uno o más archivos con -i")

    failed = False
    for source in inputs:
        if not source.is_file():
            print(f"ERROR: no existe {source}", file=sys.stderr)
            failed = True
            continue
        model_suffix = "_ball-stick" if args.model == "ball-stick" else ""
        suffix = args.suffix + repeat_suffix(repetitions) + model_suffix
        image_label = f"{source.name}{suffix}"
        destination = args.output_dir / f"{source.stem}{suffix}.png"
        try:
            render(source, destination, image_label)
            print(f"Render Tachyon guardado: {destination}")
        except Exception as exc:
            print(f"ERROR al renderizar {source}: {exc}", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
