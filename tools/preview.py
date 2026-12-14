#!/usr/bin/env python3
"""See how a DS screenshot will look on a 3DS, through the bit-exact scaler model.

    python3 tools/preview.py top.png                          # sharp kernel, normal mode
    python3 tools/preview.py top.png --mode wide              # 384x240 widescreen
    python3 tools/preview.py top.png --kernel nintendo -o stock.png
    python3 tools/preview.py top.png --compare --zoom 3       # stock 3DS | sharp, side by side

Input: a native 256x192 DS screen (e.g. an emulator screenshot of one screen).
Output: the 3DS screen (400x240, black bars where TwlBg leaves them), enlarged
with nearest neighbour by --zoom so the real screen pixels stay visible.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from sharpener.kernels import (kernel_from_json, load_kernel, nintendo_default,  # noqa: E402
                               twpatch_presets, twpatch_wide_nearest)
from sharpener.lgyfb import scale  # noqa: E402


def kernel_by_name(name):
    if name == 'nintendo':
        return nintendo_default()
    if name in ('sharp', 'pure'):
        return load_kernel(name + '_125')
    for k in twpatch_presets():
        if k.name.lower().endswith(name.lower()):
            return k
    with open(name) as f:
        return kernel_from_json(json.load(f))


def render(frame, kernel, mode):
    if mode == 'wide':
        h = twpatch_wide_nearest() if kernel.name == '3DS default (Nintendo)' else load_kernel('wide_150')
        out = scale(frame, h, kernel)
    else:
        out = scale(frame, kernel, kernel)
    screen = np.zeros((240, 400, 3), np.uint8)
    x0 = (400 - out.shape[1]) // 2
    screen[:, x0:x0 + out.shape[1]] = out
    return screen


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('image', help='256x192 DS screen (PNG)')
    ap.add_argument('--kernel', default='sharp',
                    help='sharp | pure | nintendo | a TWPatch preset name | kernel.json')
    ap.add_argument('--mode', choices=('normal', 'wide'), default='normal')
    ap.add_argument('--zoom', type=int, default=2)
    ap.add_argument('--compare', action='store_true', help='stock 3DS on the left, --kernel on the right')
    ap.add_argument('-o', '--output')
    args = ap.parse_args()

    frame = np.asarray(Image.open(args.image).convert('RGB'))
    if frame.shape[:2] != (192, 256):
        sys.exit(f'expected a 256x192 DS screen, got {frame.shape[1]}x{frame.shape[0]}')
    img = render(frame, kernel_by_name(args.kernel), args.mode)
    if args.compare:
        stock = render(frame, nintendo_default(), args.mode)
        img = np.concatenate([stock, np.full((240, 8, 3), 255, np.uint8), img], 1)
    img = np.repeat(np.repeat(img, args.zoom, 0), args.zoom, 1)
    out = args.output or os.path.splitext(args.image)[0] + f'_3ds_{args.mode}.png'
    Image.fromarray(img).save(out)
    print(f'wrote {out}')


if __name__ == '__main__':
    main()
