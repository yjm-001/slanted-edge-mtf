"""Generate synthetic slanted edges and presampling MTF references."""

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image
from scipy.optimize import brentq
from scipy.special import ndtr


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "synthetic"
FIGURES = ROOT / "results" / "figures"
TABLES = ROOT / "results" / "tables"
SIZE = 256
ANGLE_DEG = 5.0
COS, SIN = np.cos(np.deg2rad(ANGLE_DEG)), np.sin(np.deg2rad(ANGLE_DEG))
DARK, BRIGHT = 0.1, 0.9
SIGMAS = (0.8, 1.0, 1.5, 2.0, 3.0)
FREQ = np.linspace(0, 0.5, 501)


def edge_intensity(distance, sigma):
    """Gaussian-blurred step at signed normal distance (in pixel pitches)."""
    return DARK + (BRIGHT - DARK) * ndtr(distance / sigma)


def pixel_average(distance, sigma, subdivisions):
    """Midpoint quadrature over a unit-width square, with 100% fill factor."""
    offsets = (np.arange(subdivisions) + 0.5) / subdivisions - 0.5
    intensity = np.zeros_like(distance, dtype=float)
    for dx in offsets:
        for dy in offsets:
            intensity += edge_intensity(distance + dx * COS + dy * SIN, sigma)
    return intensity / subdivisions**2


def reference_mtf(frequency, sigma, model):
    gaussian = np.exp(-2 * np.pi**2 * sigma**2 * frequency**2)
    if model == "A":
        return gaussian
    # Fourier transform of a unit square evaluated along the edge normal.
    return gaussian * np.abs(np.sinc(frequency * COS) * np.sinc(frequency * SIN))


def write_table(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def render_figures(images):
    colors = plt.cm.viridis(np.linspace(0.12, 0.85, len(SIGMAS)))
    region = slice(SIZE // 2 - 12, SIZE // 2 + 12)

    def draw_crop(ax, data):
        ax.imshow(
            data[region, region],
            origin="lower",
            cmap="gray",
            interpolation="nearest",
            vmin=DARK,
            vmax=BRIGHT,
        )
        ax.set_xticks([])
        ax.set_yticks([])

    gallery, axes = plt.subplots(2, 5, figsize=(10, 4.4), layout="constrained")
    for col, sigma in enumerate(SIGMAS):
        axes[0, col].set_title(f"σ = {sigma:g} px")
        for row, model in enumerate(("A", "B")):
            draw_crop(axes[row, col], images[sigma, model])
    axes[0, 0].set_ylabel("A · point")
    axes[1, 0].set_ylabel("B · area")
    gallery.suptitle("Central 24 × 24 pixels · common intensity scale")
    gallery.savefig(FIGURES / "edge_gallery.png", dpi=160)
    plt.close(gallery)

    example, axes = plt.subplots(2, 2, figsize=(8.5, 6.9), layout="constrained")
    distance = np.linspace(-4, 4, 401)
    for ax, model, caption in zip(axes[0], ("A", "B"), ("Point sampling", "Pixel-area averaging")):
        draw_crop(ax, images[1.0, model])
        ax.set_title(f"{model} · {caption}")
    for model, response, style in (
        ("A", edge_intensity(distance, 1), "-"),
        ("B", pixel_average(distance, 1, 8), "--"),
    ):
        axes[1, 0].plot(distance, response, style, label=model)
        axes[1, 1].plot(FREQ, reference_mtf(FREQ, 1, model), style, label=model)
    axes[1, 0].set(
        xlabel="Distance normal to edge (pixels)",
        ylabel="Linear intensity",
        title="Model edge profiles",
    )
    axes[1, 1].set(
        xlabel="Spatial frequency (cycles/pixel)",
        ylabel="Reference MTF",
        title="Presampling response",
        ylim=(0, 1.02),
    )
    axes[1, 1].axhline(0.5, color="0.6", linewidth=0.8)
    for ax in axes[1]:
        ax.legend()
        ax.grid(alpha=0.2)
    example.suptitle("Same optical blur (σ = 1 pixel), two detector models")
    example.savefig(FIGURES / "sigma1_walkthrough.png", dpi=160)
    plt.close(example)

    curves, axes = plt.subplots(1, 2, figsize=(10.2, 4), layout="constrained")
    for sigma, color in zip(SIGMAS, colors):
        for model, style in (("A", "-"), ("B", "--")):
            esf = (
                edge_intensity(distance, sigma)
                if model == "A"
                else pixel_average(distance, sigma, 8)
            )
            label = f"σ = {sigma:g}" if model == "A" else None
            axes[0].plot(distance, esf, style, color=color, label=label)
            axes[1].plot(FREQ, reference_mtf(FREQ, sigma, model), style, color=color)
    axes[0].set(xlabel="Distance normal to edge (pixels)", ylabel="Linear intensity")
    axes[1].set(xlabel="Spatial frequency (cycles/pixel)", ylabel="Reference MTF")
    axes[0].legend(fontsize=8)
    axes[1].axhline(0.5, color="0.6", linewidth=0.8)
    curves.suptitle("Model edge profiles and theoretical MTF · A solid, B dashed")
    curves.savefig(FIGURES / "reference_curves.png", dpi=160)
    plt.close(curves)


def main():
    for folder in (DATA, FIGURES, TABLES):
        folder.mkdir(parents=True, exist_ok=True)
    # Array coordinates increase with column and row indices.
    axis = np.arange(SIZE) - (SIZE - 1) / 2
    distance = axis[None, :] * COS + axis[:, None] * SIN
    rows, images = [], {}
    for sigma in SIGMAS:
        for model in ("A", "B"):
            intensity = (
                edge_intensity(distance, sigma)
                if model == "A"
                else pixel_average(distance, sigma, 8)
            )
            images[sigma, model] = intensity
            name = f"edge_{model}_sigma{sigma:.1f}"
            np.save(DATA / f"{name}.npy", intensity)
            # Both outputs have the same row order when loaded as arrays.
            preview = np.rint(255 * intensity).astype(np.uint8)
            Image.fromarray(preview).save(DATA / f"{name}.png")
            f50 = brentq(lambda f: reference_mtf(f, sigma, model) - 0.5, 0, 0.5)
            rows.append(
                dict(
                    file=f"{name}.npy",
                    model=model,
                    sigma_px=sigma,
                    size_px=SIZE,
                    tilt_deg=ANGLE_DEG,
                    dark=DARK,
                    bright=BRIGHT,
                    pixel_pitch_px=1,
                    aperture_width_px=int(model == "B"),
                    subdivisions_per_axis=1 if model == "A" else 8,
                    theory_mtf50_cycles_per_pixel=f50,
                )
            )
    write_table(TABLES / "theory_mtf50.csv", rows)
    delta = np.abs(pixel_average(distance, SIGMAS[0], 16) - images[SIGMAS[0], "B"])
    maximum = float(delta.max())
    write_table(
        TABLES / "integration_check.csv",
        [
            dict(
                sigma_px=SIGMAS[0],
                coarse=8,
                fine=16,
                max_abs_intensity_diff=maximum,
                percent_of_edge_contrast=100 * maximum / (BRIGHT - DARK),
            )
        ],
    )
    render_figures(images)
    for row in rows:
        print(
            f"{row['file']}  theory MTF50 = {row['theory_mtf50_cycles_per_pixel']:.6f} cycles/pixel"
        )
    print(f"8x8 vs 16x16: max intensity difference = {maximum:.8g}")


if __name__ == "__main__":
    main()
