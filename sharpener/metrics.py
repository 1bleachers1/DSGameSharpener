"""Perceptual accuracy of a scaled frame versus the ideal "perfect square pixels" image.

Both images are rendered at M sub-samples per 3DS pixel, blurred by a Gaussian
model of the eye's point-spread function (sigma given in 3DS pixels), and
compared with SSIM on luma (window sigma = 1.5 3DS pixels) and PSNR on RGB.

* ideal   : every DS pixel is an exact (sx x sy)-sized square of its colour
* display : every 3DS pixel is an exact 1x1 square of the scaler's output

Typical eye blur at handheld distance (~30 cm) is about 0.2-0.3 3DS pixels
(3DS: 0.19 mm pitch, 3DS XL: 0.27 mm; eye PSF ~1 arcmin FWHM).
"""
from __future__ import annotations

import numpy as np


def _gauss1d(sigma: float) -> np.ndarray:
    r = max(1, int(np.ceil(4 * sigma)))
    x = np.arange(-r, r + 1)
    g = np.exp(-0.5 * (x / sigma) ** 2)
    return g / g.sum()


def gaussian_blur(img: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian blur over axes 0 and 1 (symmetric padding, FFT; numpy only)."""
    img = np.asarray(img, np.float64)
    if sigma <= 0:
        return img
    r = int(np.ceil(4 * sigma))
    pad = [(r, r), (r, r)] + [(0, 0)] * (img.ndim - 2)
    p = np.pad(img, pad, mode='symmetric')
    H, W = p.shape[:2]
    fy = np.fft.fftfreq(H)[:, None]
    fx = np.fft.rfftfreq(W)[None, :]
    G = np.exp(-2 * (np.pi * sigma) ** 2 * (fy ** 2 + fx ** 2))
    if img.ndim == 3:
        G = G[:, :, None]
    out = np.fft.irfft2(np.fft.rfft2(p, axes=(0, 1)) * G, s=(H, W), axes=(0, 1))
    return out[r:r + img.shape[0], r:r + img.shape[1]]


def upsample(img: np.ndarray, fy: int, fx: int) -> np.ndarray:
    return np.repeat(np.repeat(img, fy, axis=0), fx, axis=1)


def luma(rgb: np.ndarray) -> np.ndarray:
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def ssim_map(a: np.ndarray, b: np.ndarray, win_sigma: float, data_range: float = 255.0):
    """SSIM map of a vs b plus the local standard deviation of a (same window)."""
    c1, c2 = (0.01 * data_range) ** 2, (0.03 * data_range) ** 2
    mu_a, mu_b = gaussian_blur(a, win_sigma), gaussian_blur(b, win_sigma)
    saa = gaussian_blur(a * a, win_sigma) - mu_a ** 2
    sbb = gaussian_blur(b * b, win_sigma) - mu_b ** 2
    sab = gaussian_blur(a * b, win_sigma) - mu_a * mu_b
    m = ((2 * mu_a * mu_b + c1) * (2 * sab + c2)) / ((mu_a ** 2 + mu_b ** 2 + c1) * (saa + sbb + c2))
    return m, np.sqrt(np.maximum(saa, 0.0))


def ssim(a: np.ndarray, b: np.ndarray, win_sigma: float, data_range: float = 255.0) -> float:
    return float(ssim_map(a, b, win_sigma, data_range)[0].mean())


def perceived_pair(frame: np.ndarray, out: np.ndarray, eye_sigma: float, M: int = 4):
    """Return (ideal, displayed) hi-res float images after the eye blur."""
    ih, iw = frame.shape[:2]
    oh, ow = out.shape[:2]
    sx, sy = ow / iw, oh / ih
    if abs(sx * M - round(sx * M)) > 1e-9 or abs(sy * M - round(sy * M)) > 1e-9:
        raise ValueError('choose M so that scale*M is an integer')
    ideal = upsample(frame.astype(np.float64), int(round(sy * M)), int(round(sx * M)))
    disp = upsample(out.astype(np.float64), M, M)
    s = eye_sigma * M
    return gaussian_blur(ideal, s), gaussian_blur(disp, s)


def evaluate(frame: np.ndarray, out: np.ndarray, eye_sigma: float = 0.25, M: int = 4,
             detail_std: float = 4.0) -> dict:
    """Perceptual accuracy of `out` (3DS pixels) against the ideal enlargement of `frame`.

    ssim        : SSIM over the whole picture (flat areas included)
    detail_ssim : SSIM averaged only where the ideal picture has detail (local std of luma
                  above `detail_std` levels): edges, text, sprites, textures. Flat areas are
                  reproduced perfectly by every kernel, so this is where kernels differ.
    psnr        : PSNR in dB over RGB.
    """
    ideal, disp = perceived_pair(frame, out, eye_sigma, M)
    mse = float(np.mean((ideal - disp) ** 2))
    m, std = ssim_map(luma(ideal), luma(disp), win_sigma=1.5 * M)
    mask = std > detail_std
    return {
        'ssim': float(m.mean()),
        'detail_ssim': float(m[mask].mean()) if mask.any() else float(m.mean()),
        'detail_n': int(mask.sum()),
        'mse': mse,
        'psnr': 10 * np.log10(255.0 ** 2 / max(mse, 1e-12)),
    }


def pixel_geometry(kernel_h, in_len: int = 64):
    """Where a single isolated DS pixel lands, for every sub-pixel phase.

    Returns (position_error, width_spread) in 3DS pixels: the largest distance between
    the centre of the pixel's light on screen and where its centre should be, and the
    largest difference in apparent width (2x the standard deviation of the light)
    between phases. Both are 0 for a perfect, uniformly sized grid; nearest-neighbour
    pixels jump by up to half a screen pixel and alternate between 1 and 2 pixels wide.

    The width is taken from the light only (output above the background): a sharpening
    kernel's dark ring around the pixel is reported by `edge_profile` as halo, and left
    in, its negative weight would shrink the variance and make widths look uneven.
    """
    from .lgyfb import scale_float, Kernel
    ident = Kernel(1, 1, np.array([[0], [0], [0], [0x4000], [0], [0]]))
    s = kernel_h.scale
    pos_err, widths = 0.0, []
    for src in range(in_len // 4, in_len // 4 + kernel_h.inputs_per_cycle):
        line = np.zeros((1, in_len, 1))
        line[0, src] = 1.0
        o = scale_float(line, kernel_h, ident)[0, :, 0]
        x = np.arange(len(o)) + 0.5
        w = o / o.sum()
        c = float((w * x).sum())
        pos_err = max(pos_err, abs(c - (src + 0.5) * s))
        light = np.clip(o, 0.0, None)
        lw = light / light.sum()
        lc = float((lw * x).sum())
        widths.append(2 * np.sqrt(float((lw * (x - lc) ** 2).sum())))
    return pos_err, float(max(widths) - min(widths))


def edge_profile(kernel_h, in_len: int = 64, level_lo: int = 64, level_hi: int = 192,
                 tol: float = 0.03):
    """1D response of a kernel to a single dark->bright step at every sub-pixel phase.

    Mid-grey levels are used so that ringing is not hidden by the hardware's 0..255 clamp.
    Returns (blend_px, halo_pct):
      blend_px : mean number of output pixels per edge whose level is visibly between the
                 two plateaus (more than `tol` of the step away from both);
      halo_pct : largest overshoot/undershoot beyond the plateaus, in percent of the step.
    The plateaus are measured from the output itself, so a kernel that is slightly off
    unity gain (Nintendo's loses up to 1 level) is not mistaken for a blurry one.
    """
    from .lgyfb import scale, Kernel
    ident = Kernel(1, 1, np.array([[0], [0], [0], [0x4000], [0], [0]]))
    step_h = float(level_hi - level_lo)
    widths, over = [], 0.0
    for step in range(in_len // 4, in_len // 4 + kernel_h.inputs_per_cycle):
        line = np.full((1, in_len, 1), level_lo, np.uint8)
        line[0, step:] = level_hi
        o = scale(line, kernel_h, ident)[0, :, 0].astype(float)
        lo_ref, hi_ref = o[2], o[-3]
        t = tol * step_h
        widths.append(int(np.sum((o > lo_ref + t) & (o < hi_ref - t))))
        over = max(over, o.max() - hi_ref, lo_ref - o.min())
    return float(np.mean(widths)), 100.0 * over / step_h
