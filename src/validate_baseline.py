"""Measure synthetic images before loading their reference values."""

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

import numpy as np

from measure_edge import measure_edge


ROOT = Path(__file__).resolve().parents[1]


def plot_results(cases, results, destination):

    plt.rcParams["font.sans-serif"] = [
        "Microsoft YaHei",
        "Noto Sans CJK SC",
        "PingFang SC",
        "DejaVu Sans",
    ]
    fig, axes = plt.subplots(2, 2, figsize=(10, 7), layout="constrained")
    esf_ax, lsf_ax, mtf_ax, error_ax = axes.flat
    for model, color, style in (("A", "#12677a", "-"), ("B", "#c25121", "--")):
        examples = [row for row in cases if row["model"] == model]
        example = next(row for row in examples if float(row["sigma_px"]) == 1.0)
        m = results[example["file"]]
        for ax, x, y in (
            (esf_ax, m.distance, m.esf),
            (lsf_ax, m.distance[1:-1], m.lsf),
            (mtf_ax, m.frequency, m.mtf),
        ):
            ax.plot(x, y, style, lw=1.8, color=color, label=model)
        mtf_ax.scatter(m.mtf50, 0.5, color=color, s=28)
        error_ax.plot(
            [float(row["sigma_px"]) for row in examples],
            [row["signed_error_pct"] for row in examples],
            style,
            color=color,
            marker="o",
            label=model,
        )
    esf_ax.set(
        title="①  从图像重建边缘扩展函数 ESF",
        xlabel="沿边缘法向的距离（像素）",
        ylabel="线性灰度",
        xlim=(-4, 4),
    )
    lsf_ax.set(
        title="②  对 ESF 求导得到线扩展函数 LSF",
        xlabel="沿边缘法向的距离（像素）",
        ylabel="灰度变化率（每像素）",
        xlim=(-4, 4),
    )
    mtf_ax.set(
        title="③  用 LSF 估计 MTF，读取半高交点",
        xlabel="空间频率（cycles/pixel）",
        ylabel="归一化 MTF",
        xlim=(0, 0.5),
        ylim=(0, 1.05),
    )
    mtf_ax.axhline(0.5, color="0.65", lw=1, zorder=0)
    error_ax.set(
        title="④  十组图像的 MTF50 相对误差",
        xlabel="光学模糊宽度 σ（像素）",
        ylabel="（估计值 − 理论值）/ 理论值（%）",
    )
    error_ax.axhline(0, color="0.65", lw=1)
    for ax in axes.flat:
        ax.grid(alpha=0.18)
        ax.legend()
    fig.suptitle("斜边法量测验证  ·  前三图为 σ = 1  ·  A 点采样，B 像素面积平均", fontsize=14)
    fig.savefig(destination, dpi=160)
    plt.close(fig)


def main():
    files = sorted((ROOT / "data" / "synthetic").glob("*.npy"))
    if not files:
        raise ValueError("No arrays found in data/synthetic. Run simulate_edge.py first.")
    # Finish all measurements before opening the answer table.
    results = {path.name: measure_edge(np.load(path, allow_pickle=False)) for path in files}
    tables = ROOT / "results" / "tables"
    with (tables / "theory_mtf50.csv").open(encoding="utf-8-sig", newline="") as stream:
        references = list(csv.DictReader(stream))
    if len(references) != len(results) or {r["file"] for r in references} != set(results):
        raise ValueError("Image files and reference table do not match one-to-one.")
    cases = []
    for row in references:
        measured = results[row["file"]]
        theory = float(row["theory_mtf50_cycles_per_pixel"])
        cases.append(
            dict(
                file=row["file"],
                model=row["model"],
                sigma_px=row["sigma_px"],
                estimated_tilt_deg=measured.angle_deg,
                fit_rms_px=measured.fit_rms_px,
                reference_mtf50_cyc_per_px=theory,
                estimated_mtf50_cyc_per_px=measured.mtf50,
                difference_cyc_per_px=measured.mtf50 - theory,
                signed_error_pct=100 * (measured.mtf50 - theory) / theory,
            )
        )
    figures = ROOT / "results" / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    plot_results(cases, results, figures / "slanted_edge_measurement.png")
    with (tables / "baseline_mtf50.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=cases[0])
        writer.writeheader()
        writer.writerows(cases)
    for row in cases:
        print(
            f"{row['file']:24} MTF50={row['estimated_mtf50_cyc_per_px']:.6f}  "
            f"error={row['signed_error_pct']:+.3f}%"
        )
    errors = [abs(row["signed_error_pct"]) for row in cases]
    print(f"Mean absolute relative error: {np.mean(errors):.3f}%   maximum: {max(errors):.3f}%")


if __name__ == "__main__":
    main()
