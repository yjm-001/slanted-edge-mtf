"""Validation and one-factor experiments on synthetic linear grayscale data."""

import argparse
import csv
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.io import savemat

from measure_edge import measure_edge
from simulate_edge import DARK, BRIGHT, edge_intensity, reference_mtf, write_table


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "synthetic"
TABLES = ROOT / "results" / "tables"
FIGURES = ROOT / "results" / "figures"
SEED = 41000
REPEATS = 30


def simulate_point_edge(angle, shift_px):
    axis = np.arange(256) - 127.5
    rad = np.deg2rad(angle)
    distance = np.cos(rad) * axis[None, :] + np.sin(rad) * axis[:, None]
    return edge_intensity(distance - shift_px, 1.0)


def record(image, reference, experiment, setting, seed=None, **options):
    row = dict(
        experiment=experiment,
        setting=setting,
        seed=seed,
        reference=reference,
        estimate=None,
        error_pct=None,
        status="ok",
        reason="",
    )
    try:
        result = measure_edge(image, **options)
    except ValueError as exc:
        row.update(status="rejected", reason=str(exc))
    else:
        row.update(estimate=result.mtf50, error_pct=100 * (result.mtf50 / reference - 1))
    return row


def baseline():
    with (TABLES / "theory_mtf50.csv").open(encoding="utf-8-sig") as stream:
        references = list(csv.DictReader(stream))
    with (TABLES / "baseline_mtf50.csv").open(encoding="utf-8-sig") as stream:
        prior = {r["file"]: float(r["estimated_mtf50_cyc_per_px"]) for r in csv.DictReader(stream)}
    curves, summary = [], []
    for row in references:
        name = row["file"]
        m = measure_edge(np.load(DATA / name))
        sigma = float(row["sigma_px"])
        ref50 = float(row["theory_mtf50_cycles_per_pixel"])
        ref_curve = reference_mtf(m.frequency, sigma, row["model"])
        residual = m.mtf - ref_curve
        # Guard the original default behavior during future refactors.
        if not np.isclose(m.mtf50, prior[name], rtol=0, atol=1e-10):
            raise ValueError(f"Baseline measurement changed for {name}")
        summary.append(
            dict(
                file=name,
                model=row["model"],
                sigma_px=sigma,
                reference=ref50,
                estimate=m.mtf50,
                error_pct=100 * (m.mtf50 / ref50 - 1),
                curve_rmse=np.sqrt(np.mean(residual**2)),
                curve_max_abs=np.max(np.abs(residual)),
                worst_frequency=m.frequency[np.argmax(np.abs(residual))],
            )
        )
        for f, measured, expected in zip(m.frequency, m.mtf, ref_curve):
            curves.append(
                dict(
                    file=name,
                    cycles_per_pixel=f,
                    measured=measured,
                    theory=expected,
                    residual=measured - expected,
                )
            )
    return summary, curves


def experiments(image, ref50):
    rows = []
    for offset in (0, 0.25, 0.5, 0.75):
        rows.append(record(simulate_point_edge(5, offset), ref50, "position_px", offset))
    for angle in (0, 2, 5, 10, 15):
        rows.append(record(simulate_point_edge(angle, 0), ref50, "angle_deg", angle))
    for side in (32, 64, 128, 256):
        start = (image.shape[0] - side) // 2
        roi = image[start : start + side, start : start + side]
        rows.append(record(roi, ref50, "roi_side_px", side))
    for bins in (2, 4, 8, 16):
        rows.append(record(image, ref50, "bins_per_pixel", bins, bins_per_pixel=bins))
    for enabled in (0, 1):
        rows.append(
            record(image, ref50, "difference_correction", enabled, correct_difference=bool(enabled))
        )
    for alpha in (0, 0.5, 1):
        rows.append(record(image, ref50, "tukey_alpha", alpha, taper=alpha))
    rows.append(record(image, ref50, "noise_pct_contrast", 0))
    # Paired noise fields across levels; independent realizations within a level.
    for pct in (0.125, 0.25, 0.5, 0.55, 1, 2):
        for seed in range(SEED, SEED + REPEATS):
            noise = np.random.default_rng(seed).standard_normal(image.shape)
            noisy = image + noise * ((BRIGHT - DARK) * pct / 100)
            rows.append(record(noisy, ref50, "noise_pct_contrast", pct, seed))
            if pct == 1:
                for side in (64, 128):
                    start = (image.shape[0] - side) // 2
                    crop = noisy[start : start + side, start : start + side]
                    rows.append(record(crop, ref50, "roi_at_1pct_noise", side, seed))
    return rows


def summarize(rows):
    groups = {}
    for row in rows:
        groups.setdefault((row["experiment"], row["setting"]), []).append(row)
    summary = []
    for (experiment, setting), group in groups.items():
        valid = [r for r in group if r["status"] == "ok"]
        estimates = np.array([r["estimate"] for r in valid])
        errors = np.array([r["error_pct"] for r in valid])
        summary.append(
            dict(
                experiment=experiment,
                setting=setting,
                total=len(group),
                accepted=len(valid),
                rejected=len(group) - len(valid),
                mean_estimate=estimates.mean() if valid else None,
                sd_estimate=estimates.std(ddof=1) if len(valid) > 1 else None,
                mean_error_pct=errors.mean() if valid else None,
                sd_error_pp=errors.std(ddof=1) if len(valid) > 1 else None,
            )
        )
    return summary


def cross_check(summary, executable):
    # MAT v5 preserves the double arrays bit for bit; no PNG or gamma conversion.
    with TemporaryDirectory() as temp:
        directory = Path(temp)
        stack = np.stack([np.load(DATA / row["file"]) for row in summary], axis=2)
        savemat(directory / "images.mat", {"images": stack})
        script = str(ROOT / "src" / "crosscheck_matlab.m").replace("'", "''")
        # Keep MATLAB and its helpers in a stable working directory on Windows.
        work = str(directory).replace("'", "''")
        command = f"addpath(fileparts('{script}')); crosscheck_matlab('{work}')"
        subprocess.run([executable, "-batch", command], cwd=ROOT, check=True)
        with (directory / "cross.csv").open() as stream:
            external = list(csv.DictReader(stream))
    if len(external) != len(summary):
        raise RuntimeError("Unexpected MATLAB result count.")
    checked = []
    for own, other in zip(summary, external):
        if int(other["index"]) != len(checked) + 1:
            raise RuntimeError("MATLAB image order changed.")
        value = float(other["matlab50"])
        if not np.isfinite(value) or value <= 0:
            raise ValueError(f"Invalid MATLAB MTF50 for {own['file']}")
        checked.append(
            dict(
                file=own["file"],
                reference=own["reference"],
                python50=own["estimate"],
                matlab50=value,
                python_error_pct=own["error_pct"],
                matlab_error_pct=100 * (value / own["reference"] - 1),
                python_minus_matlab_pct=100 * (own["estimate"] / value - 1),
                matlab_angle_deg=other["angle"],
                matlab_confidence=other["confidence"],
            )
        )
    return checked


def plot_summary(summary, curves):
    plt.rcParams["font.sans-serif"] = [
        "Microsoft YaHei",
        "Noto Sans CJK SC",
        "PingFang SC",
        "DejaVu Sans",
    ]
    fig, axes = plt.subplots(2, 3, figsize=(14.5, 7.6), layout="constrained")
    items = [
        ("position_px", "① 边缘位置", "沿法向平移（像素）"),
        ("bins_per_pixel", "② 分箱密度", "每像素的箱数"),
        ("angle_deg", "③ 边缘倾角", "相对竖直方向（度）"),
        ("roi_side_px", "④ 裁剪区域", "正方形边长（像素）"),
        ("noise_pct_contrast", "⑤ 噪声与重复性", "噪声标准差 / 亮暗差（%）"),
    ]
    for ax, (name, title, xlabel) in zip(axes.flat, items):
        group = [r for r in summary if r["experiment"] == name]
        valid = [r for r in group if r["accepted"]]
        positions = {
            r["setting"]: (i if name == "noise_pct_contrast" else r["setting"])
            for i, r in enumerate(group)
        }
        ax.plot(
            [positions[r["setting"]] for r in valid],
            [r["mean_error_pct"] for r in valid],
            "o-",
            color="#176778",
        )
        for row in group:
            x = positions[row["setting"]]
            if row["sd_error_pp"] is not None:
                ax.errorbar(
                    x, row["mean_error_pct"], yerr=row["sd_error_pp"], color="#176778", capsize=4
                )
            if not row["accepted"]:
                ax.plot(x, 0.10, "x", transform=ax.get_xaxis_transform(), color="#ad432a", ms=8)
            if row["rejected"]:
                ax.annotate(
                    f"{row['accepted']}/{row['total']}",
                    (x, 0.18),
                    xycoords=ax.get_xaxis_transform(),
                    ha="center",
                    fontsize=8,
                    color="#ad432a",
                )
        ax.axhline(0, color="0.55", lw=0.8)
        ax.set(
            title=title,
            xlabel=xlabel,
            ylabel="MTF50 相对误差（%）",
            xticks=list(positions.values()),
            xticklabels=list(positions),
        )
    ax = axes.flat[-1]
    for model, style in (("A", "-"), ("B", "--")):
        selected = [r for r in curves if r["file"] == f"edge_{model}_sigma1.0.npy"]
        ax.plot(
            [r["cycles_per_pixel"] for r in selected],
            [r["residual"] for r in selected],
            style,
            label=f"模型 {model}",
        )
    ax.axhline(0, color="0.55", lw=0.8)
    ax.set(
        title="⑥ 整条曲线的偏差（σ = 1）",
        xlabel="空间频率（cycles/pixel）",
        ylabel="估计 MTF − 理论 MTF",
    )
    ax.legend()
    for ax in axes.flat:
        ax.grid(alpha=0.18)
    fig.suptitle(
        "斜边量测的误差来源  |  噪声误差棒为有效读数 ±1 个样本标准差；叉号表示全部拒绝", fontsize=14
    )
    fig.savefig(FIGURES / "measurement_errors.png", dpi=145)
    plt.close(fig)


def plot_baseline(summary, curves):
    fig, axes = plt.subplots(1, 2, figsize=(10.2, 4.3), layout="constrained", sharey=True)
    for model, ax in zip(("A", "B"), axes):
        for case in (r for r in summary if r["model"] == model):
            values = [r for r in curves if r["file"] == case["file"]]
            freq = [r["cycles_per_pixel"] for r in values]
            (line,) = ax.plot(
                freq, [r["theory"] for r in values], lw=1.3, label=f"σ = {case['sigma_px']:g}"
            )
            ax.plot(
                freq[::8],
                [r["measured"] for r in values[::8]],
                "o",
                markersize=3.2,
                markerfacecolor="none",
                markeredgecolor=line.get_color(),
            )
        ax.set(
            title="A · 点采样" if model == "A" else "B · 像素面积平均",
            xlabel="空间频率（cycles/pixel）",
            xlim=(0, 0.5),
            ylim=(-0.02, 1.02),
        )
        ax.grid(alpha=0.18)
    axes[0].set_ylabel("归一化 MTF")
    axes[1].legend()
    fig.suptitle("十组基准的完整响应  |  实线为理论，空心圆为估计（每八个频点显示一个）")
    fig.savefig(FIGURES / "baseline_curves.png", dpi=145)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--matlab", metavar="EXE", help="Also validate with MATLAB measureSharpness."
    )
    args = parser.parse_args()
    base, curves = baseline()
    ref = next(r["reference"] for r in base if r["model"] == "A" and r["sigma_px"] == 1)
    image = np.load(DATA / "edge_A_sigma1.0.npy")
    rows = experiments(image, ref)
    summary = summarize(rows)
    write_table(TABLES / "baseline_curve_errors.csv", base)
    write_table(TABLES / "baseline_curves.csv", curves)
    write_table(TABLES / "sensitivity_trials.csv", rows)
    write_table(TABLES / "sensitivity_summary.csv", summary)
    plot_summary(summary, curves)
    plot_baseline(base, curves)
    if args.matlab:
        write_table(TABLES / "matlab_comparison.csv", cross_check(base, args.matlab))
    print(f"{len(base)} baseline images; {len(rows)} sensitivity trials; {len(summary)} settings.")


if __name__ == "__main__":
    main()
