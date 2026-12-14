"""Bit-exact software model of the Nintendo 3DS "LgyFb" hardware scaler.

In DS/DSi mode the 3DS ARM11 process TwlBg feeds each DS screen (256x192)
through the LgyFb block, which upscales it with a polyphase FIR filter
("matrix") before it reaches the LCD. This module reproduces that filter so
kernels can be designed and judged on a PC.

Hardware model (per axis), following profi200's reverse engineering
(open_agb_firm/tools/lgyFbScaler) and Sono's TWPatch:

* A 6-tap window slides over the input line. Tap 5 is the newest pixel.
* A pattern of ``length`` (1..8) output phases repeats. After producing the
  output for phase p, the window advances by one input pixel iff bit p of
  ``pattern`` is set. Scale factor = length / popcount(pattern).
* The very first advance loads three pixels at once (window index 0 -> 3);
  reads outside the line are clamped to the first/last pixel.
* Coefficients are signed 16-bit, 0x4000 = 1.0, bits 0-3 ignored.
* out = clamp(sum(coef * pixel), 0, 255 * 0x4000) // 0x4000, per channel,
  truncated to 8 bits after the horizontal pass and again after the vertical.
* The horizontal pass runs first. Its phase counter is NOT reset between
  lines (only the window is); the vertical pass resets both per column.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import numpy as np

ONE = 0x4000          # 1.0 in hardware coefficient units
TAPS = 6
MAX_PHASES = 8


@dataclass
class Kernel:
    """One axis of the scaler: pattern bits, pattern length and a 6x8 matrix."""
    pattern: int
    length: int
    coeffs: np.ndarray = field(default_factory=lambda: np.zeros((TAPS, MAX_PHASES), np.int32))
    name: str = ''

    def __post_init__(self):
        if not 1 <= self.length <= MAX_PHASES:
            raise ValueError('pattern length must be 1..8')
        self.pattern &= (1 << self.length) - 1
        c = np.zeros((TAPS, MAX_PHASES), np.int64)
        src = np.asarray(self.coeffs, np.int64)
        c[:src.shape[0], :src.shape[1]] = src
        # Hardware ignores bits 0-3 (two's-complement mask == floor to a multiple of 16)
        c = (c.astype(np.int64) & ~0xF)
        c = ((c + 0x8000) & 0xFFFF) - 0x8000          # wrap to s16 like the register
        self.coeffs = c.astype(np.int32)

    @property
    def inputs_per_cycle(self) -> int:
        return bin(self.pattern).count('1')

    @property
    def scale(self) -> float:
        return self.length / self.inputs_per_cycle

    def out_size(self, in_size: int) -> int:
        return int(in_size * self.length / self.inputs_per_cycle)

    @classmethod
    def from_twpatch(cls, table, length: int, pattern: int, name: str = '') -> 'Kernel':
        """TWPatch/TwlBg table layout: 6 rows (taps) x `length` phases, row-major s16."""
        t = np.asarray(table, np.int64).reshape(TAPS, length)
        t = np.where(t >= 0x8000, t - 0x10000, t)
        return cls(pattern, length, t, name)

    def to_twpatch(self) -> list[int]:
        """Row-major 6 x length s16 table (as stored inside TwlBg's code)."""
        return [int(v) for v in self.coeffs[:, :self.length].reshape(-1)]


# Coefficient range of each tap, and other rules measured on hardware by profi200
# (libn3ds, source/arm11/drivers/lgycap.c, "Scaler matrix limitations").
TAP_LIMITS = [(-1024, 1023), (-4096, 4095), (-32768, 32767), (-32768, 32767), (-4096, 4095), (-1024, 1023)]


def hardware_problems(k: Kernel) -> list:
    """Return the documented hardware rules a kernel breaks (empty list = safe)."""
    problems = []
    bits = [(k.pattern >> p) & 1 for p in range(k.length)]
    if bits[0] != 1 or bits[-1] != 0:
        problems.append('first pattern bit must be 1 and the last 0')
    if np.count_nonzero(k.coeffs[:, 0]) > 1:
        problems.append('the first column (phase 0) may hold only one non-zero entry')
    for t, (lo, hi) in enumerate(TAP_LIMITS):
        c = k.coeffs[t, :k.length]
        if c.min() < lo or c.max() > hi:
            problems.append(f'tap {t} outside {lo}..{hi}')
    if (k.coeffs[:, :k.length].sum(0) > ONE).any():
        problems.append('a phase sums above 0x4000 (bright colours clip)')
    return problems


def _window_indices(in_len: int, out_len: int, kernel: Kernel, start_phase: int = 0):
    """Return (phase[n], tap_index[n, 6]) for one line, exactly like the hardware."""
    phase = np.empty(out_len, np.int64)
    idx = np.empty((out_len, TAPS), np.int64)
    pos, p = 0, start_phase
    for n in range(out_len):
        phase[n] = p
        idx[n] = np.clip(pos - 5 + np.arange(TAPS), 0, in_len - 1)
        if kernel.pattern >> p & 1:
            pos = 3 if pos == 0 else pos + 1
        p += 1
        if p == kernel.length:
            p = 0
    return phase, idx, p


def _filter_lines(lines: np.ndarray, out_len: int, kernel: Kernel, carry_phase: bool) -> np.ndarray:
    """Filter along axis 1 of `lines` (N, in_len, C) -> (N, out_len, C) uint8."""
    n_lines, in_len, _ = lines.shape
    out = np.empty((n_lines, out_len, lines.shape[2]), np.uint8)
    p = 0
    cache = {}
    src = lines.astype(np.int64)
    for li in range(n_lines):
        start = p if carry_phase else 0
        if start not in cache:
            cache[start] = _window_indices(in_len, out_len, kernel, start)
        phase, idx, end_phase = cache[start]
        w = kernel.coeffs[:, phase].T.astype(np.int64)           # (out_len, 6)
        acc = np.einsum('ot,otc->oc', w, src[li][idx])           # (out_len, C)
        np.clip(acc, 0, 255 * ONE, out=acc)
        out[li] = (acc // ONE).astype(np.uint8)
        p = end_phase
    return out


def scale(img: np.ndarray, h: Kernel, v: Kernel) -> np.ndarray:
    """Scale an HxWxC uint8 image exactly like LgyFb (horizontal pass, then vertical)."""
    img = np.asarray(img)
    if img.ndim == 2:
        img = img[:, :, None]
    ih, iw = img.shape[:2]
    ow, oh = h.out_size(iw), v.out_size(ih)
    tmp = _filter_lines(img, ow, h, carry_phase=True)                      # (ih, ow, C)
    out = _filter_lines(tmp.transpose(1, 0, 2), oh, v, carry_phase=False)  # (ow, oh, C)
    return out.transpose(1, 0, 2)


def scale_float(img: np.ndarray, h: Kernel, v: Kernel) -> np.ndarray:
    """Same filter without integer rounding/clamping (for optimisation and analysis)."""
    img = np.asarray(img, np.float64)
    if img.ndim == 2:
        img = img[:, :, None]

    def axis(lines, out_len, k, carry):
        n_lines, in_len, _ = lines.shape
        res = np.empty((n_lines, out_len, lines.shape[2]))
        p = 0
        for li in range(n_lines):
            phase, idx, endp = _window_indices(in_len, out_len, k, p if carry else 0)
            w = k.coeffs[:, phase].T / ONE
            res[li] = np.einsum('ot,otc->oc', w, lines[li][idx])
            p = endp
        return res
    ih, iw = img.shape[:2]
    tmp = axis(img, h.out_size(iw), h, True)
    out = axis(tmp.transpose(1, 0, 2), v.out_size(ih), v, False)
    return out.transpose(1, 0, 2)


def write_matrix_txt(path: str, h: Kernel, v: Kernel):
    """Write the matrix file format read by open_agb_firm's lgyFbScaler tool."""
    def block(k: Kernel):
        lines = [f'{k.pattern:08b}, {k.length},']
        for t in range(TAPS):
            row = ', '.join(f'{int(c):#x}' if c >= 0 else f'-{-int(c):#x}' for c in k.coeffs[t])
            lines.append(row + ',')
        return '\n'.join(lines)
    with open(path, 'w') as f:
        f.write(block(h) + '\n' + block(v).rstrip(','))
