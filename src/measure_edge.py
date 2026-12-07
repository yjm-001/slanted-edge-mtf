"""Slanted-edge SFR of a linear, single straight-edge grayscale ROI."""

from dataclasses import dataclass

import numpy as np
from scipy.signal.windows import tukey


@dataclass
class EdgeMeasurement:
    angle_deg: float  # unsigned tilt from the nearest image axis
    fit_rms_px: float
    distance: np.ndarray
    esf: np.ndarray
    lsf: np.ndarray
    frequency: np.ndarray
    mtf: np.ndarray
    mtf50: float


def measure_edge(image, *, bins_per_pixel=4, taper=0.5, correct_difference=True):
    """Estimate MTF from intensities only, up to 0.5 cycles per pixel.

    Assumes square pixels, a single near-axial edge, flat plateaus and a
    linear response. Intended for clean, already cropped grayscale inputs.
    """
    if bins_per_pixel not in (2, 4, 8, 16):
        raise ValueError("Choose 2, 4, 8 or 16 ESF bins per pixel.")
    if not 0 <= taper <= 1:
        raise ValueError("Tukey taper must be between zero and one.")
    pixels = np.asarray(image, dtype=float)
    if pixels.ndim != 2 or min(pixels.shape) < 32 or not np.isfinite(pixels).all():
        raise ValueError("Expected a finite 2-D edge ROI at least 32 x 32 pixels.")

    # Work along rows. Transposition also handles near-horizontal edges.
    if np.abs(np.diff(pixels, axis=0)).mean() > np.abs(np.diff(pixels, axis=1)).mean():
        pixels = pixels.T
    height, width = pixels.shape
    row, col = np.indices(pixels.shape)
    contrast = np.median(pixels[:, -4:]) - np.median(pixels[:, :4])
    if abs(contrast) < max(np.ptp(pixels) * 0.1, np.finfo(float).tiny):
        raise ValueError("A single edge with two flat plateaus is required.")
    if contrast < 0:
        pixels = -pixels

    # First differences live halfway between columns. Their centroid locates
    # the transition independently in each row, including subpixel positions.
    diff = np.diff(pixels, axis=1)
    step = diff.sum(axis=1)
    usable = step > 0.5 * abs(contrast)
    if usable.sum() < max(16, height // 2):
        raise ValueError("Too few rows cross the edge.")
    centers = diff[usable] @ (np.arange(width - 1) + 0.5) / step[usable]
    rows = np.flatnonzero(usable)
    slope, intercept = np.polyfit(rows, centers, 1)
    fitted = slope * rows + intercept
    fit_rms = np.sqrt(np.mean((fitted - centers) ** 2))
    if abs(slope) * np.ptp(rows) < 1:
        raise ValueError("Edge spans less than one pixel of lateral motion.")
    if fit_rms > 1:
        raise ValueError("Row centers deviate from the fitted line by more than 1 pixel RMS.")

    # Signed normal distance, in units of the original pixel pitch.
    normal_scale = np.hypot(1, slope)
    offset = (col[usable] - slope * row[usable] - intercept) / normal_scale
    half_width = min(32, int(min(fitted.min(), width - 1 - fitted.max()) / normal_scale))
    if half_width < 8:
        raise ValueError("The edge is too close to the ROI boundary.")

    dx = 1.0 / bins_per_pixel
    edges = np.arange(-half_width, half_width + dx, dx)
    counts = np.histogram(offset, bins=edges)[0]
    if np.any(counts == 0):
        raise ValueError("Empty ESF bins; choose a different edge angle or a larger ROI.")
    sums = np.histogram(offset, bins=edges, weights=pixels[usable])[0]
    distance = (edges[:-1] + edges[1:]) / 2
    esf = sums / counts

    # Use only interior central differences. Taper the tails before the FFT.
    lsf = (esf[2:] - esf[:-2]) / (2 * dx)
    windowed = lsf * tukey(lsf.size, alpha=taper)
    nfft = 2 ** int(np.ceil(np.log2(8 * lsf.size)))
    frequency = np.fft.rfftfreq(nfft, d=dx)
    keep = frequency <= 0.5
    frequency = frequency[keep]
    spectrum = np.abs(np.fft.rfft(windowed, n=nfft))[keep]
    if spectrum[0] <= np.finfo(float).eps * np.abs(windowed).sum():
        raise ValueError("Near-zero DC response.")
    # Correct the central-difference response only. Preserve sensor blur.
    mtf = spectrum / spectrum[0]
    if correct_difference:
        mtf = mtf / np.sinc(2 * dx * frequency)
    below = np.flatnonzero(mtf <= 0.5)
    if below.size == 0:
        raise ValueError("MTF50 lies outside the evaluated band (0 to 0.5 cycles/pixel).")
    k = below[0]
    f50 = frequency[k - 1] + (0.5 - mtf[k - 1]) * (frequency[k] - frequency[k - 1]) / (
        mtf[k] - mtf[k - 1]
    )
    return EdgeMeasurement(
        np.degrees(np.arctan(abs(slope))), fit_rms, distance, esf, lsf, frequency, mtf, float(f50)
    )
