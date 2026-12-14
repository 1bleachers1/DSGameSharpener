"""Reference scaler kernels (for comparison) and the pattern constants used by TwlBg.

Tables are in TwlBg/TWPatch layout: 6 rows (taps 0..5) x N phases, signed 16-bit,
0x4000 = 1.0. Sources: the 3DS TwlBg default table as found by TWPatch
(Sono, "Nintendo default") and TWPatch's preset list (krnlist_all.h).
"""
from __future__ import annotations

from .lgyfb import Kernel

# DS mode, normal size: 256 -> 320 and 192 -> 240 (5 outputs per 4 inputs)
PATTERN_125, LENGTH_125 = 0b01111, 5
# Widescreen horizontal (TWPatch "DMPGL Wide 384x240 16:10"): 256 -> 384 (6 per 4)
PATTERN_150, LENGTH_150 = 0b011011, 6

# The 60-byte table TwlBg uses for DS mode (both axes, both screens).
NINTENDO_DEFAULT_TABLE = [
    0x0000, 0x004E, 0x011D, 0x01E3, 0x01C1,
    0x0000, 0xFCA5, 0xF8D0, 0xF69D, 0xF873,
    0x0000, 0x0D47, 0x1E35, 0x2F08, 0x3B6F,
    0x4000, 0x3B6F, 0x2F08, 0x1E35, 0x0D47,
    0x0000, 0xF873, 0xF69D, 0xF8D0, 0xFCA5,
    0x0000, 0x01C1, 0x01E3, 0x011D, 0x004E,
]

# Every DS-mode table in TWPatch's menu (soos/krnlist_all.h, scalelist1), in menu order.
# TWPatch starts with "Linear sharpen 1" selected, so most TWPatch-made TwlBg.cxi files
# contain that table. The patcher recognises all of them.
_TWPATCH_TABLES = {
    'Nintendo default': NINTENDO_DEFAULT_TABLE,
    "Sono's crisp (original patch)": [0] * 14 + [0x2000, 0x4000, 0x4000, 0x4000, 0x4000, 0x2000] + [0] * 10,
    "Sono's crisp (tweaked)": [0] * 14 + [0x1A00, 0x4000, 0x4000, 0x4000, 0x4000, 0x2000] + [0] * 4 + [0x0600] + [0] * 5,
    'Zero interpolation (double pixel)': [0] * 14 + [0x4000] * 5 + [0] * 11,
    'Linear interpolation 1': [0] * 11 + [0x0CCC, 0x199A, 0x2666, 0x3334, 0x4000, 0x3334, 0x2666, 0x199A, 0x0CCC] + [0] * 10,
    'Linear interpolation 2': [0] * 11 + [0x3000, 0x2000, 0x1000, 0x4000, 0x4000, 0x1000, 0x2000, 0x3000] + [0] * 11,
    'Sharpen test 1': [0] * 9 + [0xF400, 0xF800, 0xF800, 0xF800, 0xF800, 0x3000, 0x5000, 0x5000, 0x5000, 0x5000,
                                 0x2000, 0xF800, 0xF800, 0xF800, 0xF800, 0xFC00] + [0] * 5,
    'Linear sharpen 1': [0] * 6 + [0xF800] * 5 + [0x1000, 0x2000, 0x3000, 0x4000, 0x5000, 0x4000, 0x3000, 0x2000,
                                                  0x1000] + [0xF800] * 5 + [0] * 5,
    'Darken crisp': [0] * 14 + [0x1000, 0x2000, 0x2000, 0x2000, 0x2000, 0x1000] + [0] * 10,
    'Darken Nintendo': [0x0000, 0x002F, 0x008E, 0x00F1, 0x00E0, 0x0000, 0xFE52, 0xFC68, 0xFB4E, 0xFC39,
                        0x0000, 0x06A3, 0x0F1A, 0x1784, 0x1DB7, 0x2000, 0x1DB7, 0x1784, 0x0F1A, 0x06A3,
                        0x0000, 0xFC39, 0xFB4E, 0xFC68, 0xFE52, 0x0000, 0x00E0, 0x00F1, 0x008E, 0x002F],
}
# Debug tables also present in the menu (recognised by the patcher, not compared)
_TWPATCH_DEBUG_TABLES = {
    'DEBUG PAT 0': [0] * 16 + [0x1000, 0x2000, 0x3000, 0x4000] + [0] * 10,
    'DEBUG PAT 0 REV': [0] * 15 + [0x4000, 0x3000, 0x2000, 0x1000] + [0] * 11,
    'DEBUG INT 0': [0] * 15 + [0x4000, 0x1000, 0x3000, 0x0000, 0x2000] + [0] * 10,
    'DEBUG INT 0 REV': [0] * 15 + [0x2000, 0x0000, 0x3000, 0x1000, 0x4000] + [0] * 10,
    'DEBUG INC TEST': [0] * 7 + [0x6000, 0x7000, 0, 0, 0x5000, 0, 0, 0, 0x4000, 0, 0, 0, 0x1000] + [0] * 10,
}


def twpatch_tables(include_debug: bool = False) -> dict:
    """name -> 30 u16 values (6 taps x 5 phases) for every TWPatch DS-mode table."""
    t = dict(_TWPATCH_TABLES)
    if include_debug:
        t.update(_TWPATCH_DEBUG_TABLES)
    return t


def nintendo_default() -> Kernel:
    return Kernel.from_twpatch(NINTENDO_DEFAULT_TABLE, LENGTH_125, PATTERN_125, '3DS default (Nintendo)')


def twpatch_presets() -> list[Kernel]:
    """TWPatch's DS-mode tables except Nintendo's default and the two 50%-brightness ones."""
    skip = ('Nintendo default', 'Darken crisp', 'Darken Nintendo')
    return [Kernel.from_twpatch(t, LENGTH_125, PATTERN_125, 'TWPatch: ' + n)
            for n, t in _TWPATCH_TABLES.items() if n not in skip]


def twpatch_wide_nearest() -> Kernel:
    """Horizontal kernel TWPatch's widescreen payload writes: tap 3 = 1.0 in every phase."""
    c = [[0] * 8 for _ in range(6)]
    c[3] = [0x4000] * 8
    return Kernel(PATTERN_150, LENGTH_150, c, 'TWPatch widescreen (nearest 1.5x)')


# ----------------------------------------------------------------------------
# Designed kernels (kernels/*.json, produced by tools/design_kernels.py)
# ----------------------------------------------------------------------------
import json as _json
import os as _os

import numpy as _np

KERNEL_DIR = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..', 'kernels')


def widen_period(k: Kernel, pattern: int, length: int) -> Kernel:
    """Repeat a kernel's phases to fill a longer pattern with the same geometry.

    e.g. the 1.5x kernel is designed on pattern 011 (3 phases) and written to the
    hardware as pattern 011011 (6 phases), the layout TWPatch's widescreen mode uses.
    """
    if length % k.length or pattern != int(f'{k.pattern:0{k.length}b}' * (length // k.length), 2):
        raise ValueError('target pattern is not a repetition of the kernel pattern')
    c = _np.zeros((6, 8), _np.int64)
    for p in range(length):
        c[:, p] = k.coeffs[:, p % k.length]
    return Kernel(pattern, length, c, k.name)


def kernel_to_json(k: Kernel, design: dict | None = None) -> dict:
    return {
        'name': k.name,
        'pattern': f'{k.pattern:0{k.length}b}',
        'length': k.length,
        'scale': k.scale,
        'one': 0x4000,
        'taps': [[int(v) for v in k.coeffs[t, :k.length]] for t in range(6)],
        'design': design or {},
    }


def kernel_from_json(d: dict) -> Kernel:
    return Kernel(int(d['pattern'], 2), int(d['length']), _np.asarray(d['taps'], _np.int64), d.get('name', ''))


def load_kernel(key: str) -> Kernel:
    """Load a designed kernel by key: sharp_125, pure_125 or wide_150."""
    with open(_os.path.join(KERNEL_DIR, key + '.json')) as f:
        return kernel_from_json(_json.load(f))
