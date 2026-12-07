"""Batch optical metrology from image files, a camera or a video."""

import argparse
import csv
from datetime import datetime
import json
from pathlib import Path
import sys
from tempfile import mkdtemp

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageDraw

from measure_edge import measure_edge
from metrology_io import acquire, auto_roi, linear_roi, read_frame, thumbnail


ROOT = Path(__file__).resolve().parents[1]
EXTENSIONS = {".jpg", ".jpeg", ".png", ".npy"}
FIELDS = (
    "source",
    "status",
    "reason",
    "encoding",
    "image_w",
    "image_h",
    "roi_x",
    "roi_y",
    "roi_w",
    "roi_h",
    "tilt_deg",
    "fit_rms_px",
    "mtf50_cycles_per_pixel",
    "preview",
)


def report_path(path):
    """Use portable paths for repository inputs and absolute paths elsewhere."""
    path = path.resolve()
    return (path.relative_to(ROOT) if path.is_relative_to(ROOT) else path).as_posix()


def find_inputs(items):
    paths = []
    for path in items:
        if path.is_dir():
            files = sorted(
                p for p in path.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONS
            )
            # Synthetic PNGs are 8-bit previews of the corresponding float arrays.
            arrays = {p.stem.casefold() for p in files if p.suffix.lower() == ".npy"}
            paths.extend(
                p for p in files if p.suffix.lower() != ".png" or p.stem.casefold() not in arrays
            )
        elif path.is_file() and path.suffix.lower() in EXTENSIONS:
            paths.append(path)
        else:
            raise ValueError(f"Missing or unsupported input: {path}")
    if not paths:
        raise ValueError("No supported input images.")
    return list(dict.fromkeys(p.resolve() for p in paths))


def save_preview(small, shape, box, dest, accepted):
    canvas = Image.fromarray(small).convert("RGB")
    if box is not None:
        x, y, w, h = box
        sx, sy = canvas.width / shape[1], canvas.height / shape[0]
        rect = (round(x * sx), round(y * sy), round((x + w - 1) * sx), round((y + h - 1) * sy))
        ImageDraw.Draw(canvas).rectangle(
            rect, outline="#11cc82" if accepted else "#ff632d", width=2
        )
    canvas.save(dest)


def analyze(path, args, folder, index):
    row = dict.fromkeys(FIELDS, "")
    row.update(source=report_path(path), status="rejected")
    box = small = measured = None
    try:
        pixels, response = read_frame(path, args.encoding)
        h, w = pixels.shape[:2]
        row.update(image_w=w, image_h=h, encoding=response)
        small = thumbnail(pixels)
        box = args.roi or auto_roi(small, pixels.shape, args.auto_size)
        x, y, bw, bh = box
        row.update(roi_x=x, roi_y=y, roi_w=bw, roi_h=bh)
        if min(x, y) < 0 or min(bw, bh) < 32 or x + bw > w or y + bh > h:
            box = None
            raise ValueError("Manual ROI is out of bounds or smaller than 32 pixels.")
        crop = linear_roi(pixels[y : y + bh, x : x + bw], response, path.suffix.lower() == ".npy")
        measured = measure_edge(crop)
        row.update(
            status="ok",
            tilt_deg=measured.angle_deg,
            fit_rms_px=measured.fit_rms_px,
            mtf50_cycles_per_pixel=measured.mtf50,
        )
    except (ValueError, OSError, EOFError, cv2.error) as exc:
        row["reason"] = str(exc)
    if small is not None:
        dest = folder / "previews" / f"{index:03}_{path.stem}.png"
        save_preview(small, (h, w), box, dest, row["status"] == "ok")
        row["preview"] = dest.relative_to(folder).as_posix()
    return row, measured


def batch(args):
    paths = find_inputs(args.inputs) if args.inputs else []
    if args.out:
        folder = args.out.resolve()
        folder.mkdir(parents=True, exist_ok=False)
    else:
        parent = ROOT / "results" / "runs"
        parent.mkdir(parents=True, exist_ok=True)
        folder = Path(mkdtemp(prefix=datetime.now().strftime("%Y%m%d_%H%M%S_"), dir=parent))
    (folder / "previews").mkdir()
    capture_error = ""
    if args.camera is not None or args.video:
        live = args.camera is not None
        source = args.camera if live else str(args.video.resolve())
        try:
            paths = acquire(source, folder / "frames", args.count, args.interval, live)
        except OSError as exc:
            capture_error = str(exc)
            paths = sorted((folder / "frames").glob("frame_*.png"))
    stats = []
    sizes = set()
    figure, axis = plt.subplots(figsize=(7, 4), layout="constrained")
    with (folder / "measurements.csv").open("w", encoding="utf-8-sig", newline="") as out, (
        folder / "mtf_curves.csv"
    ).open("w", encoding="utf-8-sig", newline="") as curve_file:
        writer = csv.DictWriter(out, fieldnames=FIELDS)
        writer.writeheader()
        curves = csv.writer(curve_file)
        curves.writerow(("source", "frequency_cycles_per_pixel", "mtf"))
        for i, path in enumerate(paths, 1):
            row, measured = analyze(path, args, folder, i)
            writer.writerow(row)
            if measured is not None:
                if len(stats) < 10:
                    axis.plot(measured.frequency, measured.mtf, label=f"{i:03}  {path.stem[:28]}")
                stats.append(measured.mtf50)
                sizes.add(
                    (row["image_w"], row["image_h"], row["roi_w"], row["roi_h"], row["encoding"])
                )
                curves.writerows(
                    (row["source"], f, m) for f, m in zip(measured.frequency, measured.mtf)
                )
    if stats:
        axis.set(
            xlabel="Spatial frequency (cycles/pixel)",
            ylabel="Normalized MTF",
            title=f"Slanted-edge MTF | showing {min(10,len(stats))} of {len(stats)} valid curves",
        )
        axis.axhline(0.5, color="0.65", lw=0.8)
        axis.grid(alpha=0.2)
        axis.legend(fontsize=7)
        figure.savefig(folder / "mtf.png", dpi=150)
    plt.close(figure)
    if args.inputs:
        mode, source = "files", [report_path(p) for p in args.inputs]
    elif args.camera is not None:
        mode, source = "camera", args.camera
    else:
        mode, source = "video", report_path(args.video)
    info = dict(
        software="Slanted-edge metrology",
        input_mode=mode,
        source=source,
        roi_mode="manual" if args.roi else "auto",
        requested_roi=args.roi,
        auto_size=args.auto_size,
        encoding_option=args.encoding,
        input_frames=len(paths),
        accepted=len(stats),
        rejected=len(paths) - len(stats),
        capture_error=capture_error,
        requested_count=args.count if not args.inputs else None,
        camera_interval_s=args.interval if args.camera is not None else None,
    )
    if args.repeat_series:
        if len(stats) >= 2 and len(sizes) == 1:
            mean = float(np.mean(stats))
            sd = float(np.std(stats, ddof=1))
            info["repeat_series"] = dict(
                valid=len(stats), mean_mtf50=mean, sample_sd=sd, rsd_percent=100 * sd / mean
            )
        else:
            info["repeat_series"] = (
                "Requires at least two valid readings with matching image/ROI dimensions and encoding."
            )
    (folder / "summary.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Report: {folder}\nAccepted {len(stats)}/{len(paths)}")
    if capture_error:
        print(capture_error, file=sys.stderr)
        return 1
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--inputs", type=Path, nargs="+", help="Image files or directories, non-recursive"
    )
    group.add_argument("--camera", type=int, help="Local camera index, e.g. 0")
    group.add_argument("--video", type=Path, help="Analyze the first frames of an existing video")
    roi = parser.add_mutually_exclusive_group()
    roi.add_argument(
        "--roi",
        type=int,
        nargs=4,
        metavar=("X", "Y", "W", "H"),
        help="Fixed ROI in display orientation, origin at top left",
    )
    roi.add_argument(
        "--auto-size", type=int, default=128, help="Automatic square ROI side in original pixels"
    )
    parser.add_argument("--count", type=int, default=10, help="Number of camera/video frames")
    parser.add_argument("--interval", type=float, default=1, help="Seconds between live frames")
    parser.add_argument("--encoding", choices=("auto", "srgb", "linear"), default="auto")
    parser.add_argument(
        "--repeat-series",
        action="store_true",
        help="User designates homogeneous repeated exposures",
    )
    parser.add_argument(
        "--out", type=Path, help="New report directory; default creates a unique folder"
    )
    args = parser.parse_args()
    if args.count < 1 or args.auto_size < 32 or not np.isfinite(args.interval) or args.interval < 0:
        parser.error("Require count >= 1, auto-size >= 32 and a finite nonnegative interval.")
    try:
        return batch(args)
    except (ValueError, OSError) as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
