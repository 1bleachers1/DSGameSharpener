#!/usr/bin/env python3
"""Design the sharp DS-mode scaler kernels from real game frames.

    python3 tools/design_kernels.py                # writes kernels/*.json (+ .txt, .h)
    python3 tools/design_kernels.py --sigma 0.3 --ring 0.03

Kernels written to kernels/:

* ``sharp_125`` - 1.25x (256->320, 192->240), the table TwlBg uses for both axes of
                  both screens in normal mode and for the vertical axis in widescreen.
                  Perceptual least squares (default eye blur sigma 0.25 screen px,
                  ringing penalty 0.05): area coverage plus the small amount of edge
                  contrast that makes blended pixels read as crisp edges.
* ``pure_125``  - 1.25x exact area coverage (sigma = 0): every DS pixel the same size,
                  at most two DS pixels blended per screen pixel, no halo at all.
* ``wide_150``  - 1.5x horizontal (256->384) for TWPatch's 384x240 widescreen mode.

Hardware rules (profi200's LgyFb notes, libn3ds lgycap.c) are hard constraints:
the first phase may hold only one non-zero entry, so phase 0 passes its pixel
through unchanged, as in Nintendo's own tables. Kernels are also kept mirror-
symmetric so the left and right edge of every DS pixel are treated alike. Under
these rules the best 1.5x kernel is exactly area coverage - the same table Nintendo
ships for GBA games - so wide_150 needs no optimisation.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from sharpener.design import PerceptualDesigner, area_kernel, quantize  # noqa: E402
from sharpener.kernels import (PATTERN_125, LENGTH_125, PATTERN_150, LENGTH_150,  # noqa: E402
                               kernel_to_json, widen_period)
from sharpener.lgyfb import write_matrix_txt, hardware_problems  # noqa: E402


def load_lines(paths):
    frames = [np.asarray(Image.open(p).convert('RGB'), np.float64) for p in paths]
    rows = np.concatenate([f.transpose(2, 0, 1).reshape(-1, f.shape[1]) for f in frames])
    cols = np.concatenate([f.transpose(2, 1, 0).reshape(-1, f.shape[0]) for f in frames])
    return rows, cols


def design(rows, cols, pattern, length, sigma, ring):
    """Least-squares design on rows (and columns, if given) for one pattern."""
    dh = PerceptualDesigner(rows.shape[1], pattern, length, sigma)
    dh.add_lines(rows)
    if cols is not None:
        dv = PerceptualDesigner(cols.shape[1], pattern, length, sigma)
        dv.add_lines(cols)
        w = dh.n_lines / dv.n_lines          # give both axes equal weight
        dh.H += dv.H * w
        dh.g += dv.g * w
    return dh.solve(ringing_penalty=ring)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--samples', default='samples', help='folder of native 256x192 DS frames (PNG)')
    ap.add_argument('--out', default='kernels')
    ap.add_argument('--sigma', type=float, default=0.25, help='eye blur in 3DS pixels (0 = pure area)')
    ap.add_argument('--ring', type=float, default=0.05, help='penalty on taps outside the 2-tap core')
    args = ap.parse_args()

    paths = sorted(glob.glob(os.path.join(args.samples, '*.png')))
    if not paths:
        sys.exit(f'no PNG frames in {args.samples}')
    os.makedirs(args.out, exist_ok=True)
    rows, cols = load_lines(paths)
    print(f'{len(paths)} frames: {len(rows)} rows, {len(cols)} columns')
    meta = {'sigma': args.sigma, 'ringing_penalty': args.ring, 'frames': [os.path.basename(p) for p in paths]}

    out = {}
    t = time.time()
    w125 = design(rows, cols, PATTERN_125, LENGTH_125, args.sigma, args.ring)
    out['sharp_125'] = quantize(w125, PATTERN_125, LENGTH_125, 'DSGameSharpener sharp 1.25x')
    out['pure_125'] = area_kernel(PATTERN_125, LENGTH_125, name='DSGameSharpener pure 1.25x (area)')
    # 1.5x geometry repeats every 3 outputs (pattern 011): design on the period, then
    # write it twice into TWPatch's 6-phase layout (pattern 011011).
    w150 = design(rows, None, 0b011, 3, args.sigma, args.ring)
    q150 = quantize(w150, 0b011, 3, 'DSGameSharpener widescreen 1.5x (area)')
    area150 = area_kernel(0b011, 3, name=q150.name)
    if not (q150.coeffs == area150.coeffs).all():
        print('note: the 1.5x optimum differs from area coverage; using the optimum')
    out['wide_150'] = widen_period(q150, PATTERN_150, LENGTH_150)
    print(f'designed in {time.time() - t:.0f}s')

    for key, k in out.items():
        bad = hardware_problems(k)
        if bad:
            sys.exit(f'{key} breaks hardware rules: {bad}')
        info = {'sigma': 0.0, 'ringing_penalty': 0.0} if key == 'pure_125' else dict(meta)
        with open(os.path.join(args.out, key + '.json'), 'w') as f:
            json.dump(kernel_to_json(k, info), f, indent=1)
        print(f'\n{key}: {k.name}  pattern {k.pattern:0{k.length}b}  length {k.length}')
        for t_ in range(6):
            print('  tap', t_, ' '.join(f'{v / 0x4000:+.4f}' for v in k.coeffs[t_, :k.length]))

    # Matrix files for profi200's lgyFbScaler simulator (open_agb_firm/tools/lgyFbScaler)
    write_matrix_txt(os.path.join(args.out, 'matrix_normal_sharp.txt'), out['sharp_125'], out['sharp_125'])
    write_matrix_txt(os.path.join(args.out, 'matrix_wide_sharp.txt'), out['wide_150'], out['sharp_125'])
    write_matrix_txt(os.path.join(args.out, 'matrix_normal_pure.txt'), out['pure_125'], out['pure_125'])
    write_matrix_txt(os.path.join(args.out, 'matrix_wide_pure.txt'), out['wide_150'], out['pure_125'])

    # TWPatch-style tables (krnlist_all.h layout: 6 rows x 5 phases, u16)
    with open(os.path.join(args.out, 'twpatch_kernels.h'), 'w') as f:
        f.write('// DS-mode 1.25x kernels for TWPatch (soos/krnlist_all.h layout: 6 taps x 5 phases)\n')
        f.write('// generated by tools/design_kernels.py\n')
        for key in ('sharp_125', 'pure_125'):
            tab = [v & 0xFFFF for v in out[key].to_twpatch()]
            f.write(f'static const uint16_t dsgs_{key}[30] =\n{{\n')
            for r in range(6):
                f.write('    ' + ', '.join(f'0x{v:04X}' for v in tab[r * 5:(r + 1) * 5]) + ',\n')
            f.write('};\n')
    print(f'\nwrote {args.out}/')


if __name__ == '__main__':
    main()
