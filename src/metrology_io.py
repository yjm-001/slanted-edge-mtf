"""Image import, automatic slanted-edge ROI selection and camera acquisition."""

from pathlib import Path
import time

import cv2
import numpy as np
from PIL import Image, ImageOps


def read_frame(path, encoding):
    """Return native pixels in display orientation and the assumed response."""
    if path.suffix.lower() == ".npy":
        pixels = np.load(path, allow_pickle=False)
        if pixels.ndim != 2 or pixels.dtype.kind not in "uif":
            raise ValueError("NPY input must be a real 2-D grayscale array.")
        if not np.isfinite(pixels).all():
            raise ValueError("Non-finite grayscale input.")
        if encoding == "srgb":
            raise ValueError("Use linear encoding for NPY arrays.")
        return pixels, "linear"
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "L"):
            raise ValueError(f"Unsupported image mode {im.mode}; supply 8-bit RGB or grayscale.")
        return np.array(im), ("srgb" if encoding == "auto" else encoding)


def linear_roi(crop, response, is_npy):
    a = np.asarray(crop, dtype=float)
    if not is_npy:
        a /= 255
    if response == "srgb":
        a = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    return a if a.ndim == 2 else a @ np.array([0.2126, 0.7152, 0.0722])


def thumbnail(pixels):
    h, w = pixels.shape[:2]
    size = (max(1, round(w * min(1, 800 / max(h, w)))), max(1, round(h * min(1, 800 / max(h, w)))))
    if pixels.dtype == np.uint8:
        small = cv2.resize(pixels, size, interpolation=cv2.INTER_AREA)
    else:
        small = cv2.resize(pixels.astype(np.float32), size, interpolation=cv2.INTER_AREA)
        small = cv2.normalize(small, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    return small


def auto_roi(small, shape, side):
    """Choose a long, slightly tilted straight line close to the image center."""
    h, w = shape[:2]
    sh, sw = small.shape[:2]
    if side > min(w, h):
        raise ValueError("Automatic ROI does not fit the image.")
    gray = small if small.ndim == 2 else cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    detect = cv2.GaussianBlur(gray, (5, 5), 1)
    lines = cv2.createLineSegmentDetector().detect(detect)[0]
    best = None
    for x0, y0, x1, y1 in [] if lines is None else lines[:, 0, :]:
        p = np.array([x0 * w / sw, y0 * h / sh])
        v = np.array([(x1 - x0) * w / sw, (y1 - y0) * h / sh])
        length = np.linalg.norm(v)
        tilt = np.degrees(np.arctan2(min(abs(v)), max(abs(v))))
        if length < side or not 1 <= tilt <= 20:
            continue
        # Put the ROI on the part of the segment nearest the frame center,
        # leaving room along the segment to avoid including its endpoints.
        margin = min(0.5, side / (2 * length))
        center = np.array([(w - 1) / 2, (h - 1) / 2])
        t = np.clip((center - p) @ v / length**2, margin, 1 - margin)
        point = p + t * v
        x, y = np.rint(point - side / 2).astype(int)
        if x < 0 or y < 0 or x + side > w or y + side > h:
            continue
        score = np.linalg.norm((point - center) / [w, h])
        if best is None or score < best[0]:
            best = score, (int(x), int(y), side, side)
    if best is None:
        raise ValueError(
            "No suitable long slanted line in the preview; inspect the image or specify --roi."
        )
    return best[1]


def acquire(source, folder, count, interval, live):
    """Save each acquired frame losslessly; video input exercises the same path."""
    folder.mkdir()
    stream = cv2.VideoCapture(source)
    paths = []
    try:
        if not stream.isOpened():
            raise OSError("Could not open the selected camera or video.")
        for index in range(count):
            if index and live:
                # Read continuously during the spacing interval to discard stale frames.
                deadline = time.monotonic() + interval
                while time.monotonic() < deadline:
                    if not stream.grab():
                        raise OSError("Camera stopped during acquisition.")
            success, frame = stream.read()
            if not success:
                raise OSError(f"Stream ended after {len(paths)} of {count} frames.")
            path = folder / f"frame_{index+1:03}.png"
            ok, encoded = cv2.imencode(".png", frame)
            if not ok:
                raise OSError("PNG encoding failed.")
            path.write_bytes(encoded.tobytes())
            paths.append(path)
    finally:
        stream.release()
    return paths
