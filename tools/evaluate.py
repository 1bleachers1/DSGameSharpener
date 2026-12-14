#!/usr/bin/env python3
"""Score scaler kernels on real DS frames through the bit-exact 3DS scaler model.

    python3 tools/evaluate.py                         # prints the tables
    python3 tools/evaluate.py --report docs/results.md --images docs/img

Every candidate is run through ``sharpener.lgyfb.scale`` (bit-exact with the
LgyFb hardware model), then compared with the ideal picture - every DS pixel a
perfect, uniformly sized rectangle - after both are blurred by a model of the
eye at handheld distance (sharpener.metrics).
"""
from __future__ import annotations

import argparse
import glob
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from sharpener.kernels import (load_kernel, nintendo_default, twpatch_presets,  # noqa: E402
                               twpatch_wide_nearest)
from sharpener.lgyfb import hardware_problems, scale  # noqa: E402
from sharpener.metrics import edge_profile, evaluate, pixel_geometry  # noqa: E402

SIGMAS = (0.15, 0.25, 0.35)


def flat_error(h, v) -> int:
    """Largest error (in 8-bit levels) on flat colours: a unity-gain kernel gives 0."""
    worst = 0
    for level in (64, 128, 192, 255):
        img = np.full((48, 64, 3), level, np.uint8)
        o = scale(img, h, v).astype(int)
        worst = max(worst, int(np.abs(o[8:-8, 8:-8] - level).max()))
    return worst


def score(frames, h, v):
    acc = {s: {'mse': 0.0, 'ssim': 0.0, 'dsum': 0.0, 'dn': 0} for s in SIGMAS}
    for f in frames:
        o = scale(f, h, v)
        for s in SIGMAS:
            r = evaluate(f, o, eye_sigma=s)
            a = acc[s]
            a['mse'] += r['mse'] / len(frames)
            a['ssim'] += r['ssim'] / len(frames)
            a['dsum'] += r['detail_ssim'] * r['detail_n']
            a['dn'] += r['detail_n']
    blend, halo = edge_profile(h)
    pos, width = pixel_geometry(h)
    return {
        'ssim': acc[0.25]['ssim'] * 100,
        'detail': {s: acc[s]['dsum'] / acc[s]['dn'] * 100 for s in SIGMAS},
        'psnr': 10 * np.log10(255.0 ** 2 / acc[0.25]['mse']),
        'blend': blend, 'halo': halo, 'pos': pos, 'width': width,
        'flat': flat_error(h, v),
        'hw': not (hardware_problems(h) or hardware_problems(v)),
    }


def table(rows, title):
    out = [f'### {title}', '',
           '| Kernel | Detail SSIM, eye σ 0.15 / **0.25** / 0.35 | SSIM | PSNR | Edge blend | Halo '
           '| Pixel position error | Pixel width variation | Flat-colour error | Hardware rules |',
           '|---|---|---|---|---|---|---|---|---|---|']
    for name, r in rows:
        d = r['detail']
        out.append(f"| {name} | {d[0.15]:.2f} / **{d[0.25]:.2f}** / {d[0.35]:.2f} % | {r['ssim']:.2f} % | "
                   f"{r['psnr']:.2f} dB | {r['blend']:.2f} px | {r['halo']:.1f} % | {r['pos']:.2f} px | "
                   f"{r['width']:.2f} px | {r['flat']} | {'ok' if r['hw'] else '**breaks**'} |")
    return '\n'.join(out) + '\n'


# ----------------------------------------------------------------------------
# Pictures
# ----------------------------------------------------------------------------

def zoom(a, z):
    return np.repeat(np.repeat(a, z, 0), z, 1)


def label_strip(width, text, h=18):
    im = Image.new('RGB', (width, h), (32, 32, 32))
    ImageDraw.Draw(im).text((4, 3), text, fill=(240, 240, 240))
    return np.asarray(im)


def crop_grid(items, crops, sx, sy, z, path):
    """items: [(label, h, v)], crops: [(frame, (x, y, w, h) in DS px)] -> PNG grid."""
    cols = []
    for label, h, v in items:
        tiles = []
        for f, (x, y, w, hh) in crops:
            o = scale(f, h, v)
            X, Y, W, H = int(x * sx), int(y * sy), int(w * sx), int(hh * sy)
            tiles.append(zoom(o[Y:Y + H, X:X + W], z))
            tiles.append(np.full((6, tiles[-1].shape[1], 3), 32, np.uint8))
        col = np.concatenate([label_strip(tiles[0].shape[1], label)] + tiles[:-1], 0)
        cols.append(col)
        cols.append(np.full((col.shape[0], 6, 3), 32, np.uint8))
    Image.fromarray(np.concatenate(cols[:-1], 1)).save(path, optimize=True)


def screen(top_out, bottom_out=None):
    """Place scaler output on 3DS screens (400x240 top, 320x240 bottom), centred like TwlBg."""
    top = np.zeros((240, 400, 3), np.uint8)
    x0 = (400 - top_out.shape[1]) // 2
    top[:, x0:x0 + top_out.shape[1]] = top_out
    if bottom_out is None:
        return top
    bot = np.zeros((240, 400, 3), np.uint8)
    bot[:, 40:360] = bottom_out
    return np.concatenate([top, np.zeros((8, 400, 3), np.uint8), bot], 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--samples', default='samples')
    ap.add_argument('--report', help='write the markdown tables here')
    ap.add_argument('--images', help='write comparison PNGs into this folder')
    args = ap.parse_args()

    load = lambda p: np.asarray(Image.open(p).convert('RGB'))  # noqa: E731
    normal = [load(p) for p in sorted(glob.glob(os.path.join(args.samples, '*_normal_top.png'))) +
              sorted(glob.glob(os.path.join(args.samples, '*_bottom.png')))]
    wide = [load(p) for p in sorted(glob.glob(os.path.join(args.samples, '*_wide_top.png')))]

    nin = nintendo_default()
    pre = {k.name.replace('TWPatch: ', ''): k for k in twpatch_presets()}
    sharp, pure, w150 = load_kernel('sharp_125'), load_kernel('pure_125'), load_kernel('wide_150')
    wnear = twpatch_wide_nearest()
    lsharp = pre['Linear sharpen 1']

    normal_rows = [('3DS default (Nintendo)', nin, nin),
                   ('TWPatch "Linear sharpen 1" (TWPatch\'s default choice)', lsharp, lsharp)]
    normal_rows += [('TWPatch "' + n + '"', k, k) for n, k in pre.items() if n != 'Linear sharpen 1']
    normal_rows += [('**DSGameSharpener pure**', pure, pure),
                    ('**DSGameSharpener sharp** (default)', sharp, sharp)]
    wide_rows = [('TWPatch widescreen, default table (nearest H, "Linear sharpen 1" V)', wnear, lsharp),
                 ('TWPatch widescreen, Nintendo table (nearest H, Nintendo V)', wnear, nin),
                 ('**DSGameSharpener widescreen pure** (area H, pure V)', w150, pure),
                 ('**DSGameSharpener widescreen sharp** (area H, sharp V, default)', w150, sharp)]

    report = ['## Results', '',
              f'Normal mode: {len(normal)} frames (top + bottom, 256x192 -> 320x240). '
              f'Widescreen: {len(wide)} top frames rendered with the 16:10 camera codes (256x192 -> 384x240).', '']
    res = []
    for name, h, v in normal_rows:
        r = score(normal, h, v)
        res.append((name, r))
        print(f"{name:70s} detail {r['detail'][0.25]:6.2f}  psnr {r['psnr']:5.2f}  blend {r['blend']:.2f} "
              f"halo {r['halo']:4.1f}% pos {r['pos']:.2f} width {r['width']:.2f} flat {r['flat']} hw {r['hw']}",
              flush=True)
    report.append(table(res, 'Normal mode (1.25x, both screens)'))
    res = []
    for name, h, v in wide_rows:
        r = score(wide, h, v)
        res.append((name, r))
        print(f"{name:70s} detail {r['detail'][0.25]:6.2f}  psnr {r['psnr']:5.2f}  blend {r['blend']:.2f} "
              f"halo {r['halo']:4.1f}% pos {r['pos']:.2f} width {r['width']:.2f} flat {r['flat']} hw {r['hw']}",
              flush=True)
    report.append(table(res, 'Widescreen top screen (1.5x horizontal, 1.25x vertical)'))
    text = '\n'.join(report)
    if args.report:
        os.makedirs(os.path.dirname(args.report) or '.', exist_ok=True)
        with open(args.report, 'w') as f:
            f.write(text)
    print('\n' + text)

    if args.images:
        os.makedirs(args.images, exist_ok=True)
        S = lambda n: load(os.path.join(args.samples, n + '.png'))  # noqa: E731
        crops = [(S('dialogue_normal_top'), (8, 150, 64, 20)),
                 (S('battle_normal_top'), (158, 56, 64, 40)),
                 (S('bedroom_normal_top'), (120, 64, 64, 40))]
        near = pre['Zero interpolation (double pixel)']
        crop_grid([('3DS default', nin, nin), ('TWPatch default', lsharp, lsharp), ('TWPatch nearest', near, near),
                   ('DSGameSharpener sharp', sharp, sharp)],
                  crops, 1.25, 1.25, 4, os.path.join(args.images, 'compare_normal.png'))
        wcrops = [(S('dialogue_wide_top'), (8, 150, 64, 20)),
                  (S('battle_wide_top'), (148, 56, 64, 40)),
                  (S('town_wide_top'), (96, 70, 64, 40))]
        crop_grid([('TWPatch widescreen', wnear, lsharp), ('DSGameSharpener widescreen', w150, sharp)],
                  wcrops, 1.5, 1.25, 4, os.path.join(args.images, 'compare_wide.png'))
        # Whole screens: stock 3DS vs. DSGameSharpener widescreen (more of the world, sharp)
        for scene in ('town', 'battle', 'bedroom'):
            n_top, w_top, bot = S(scene + '_normal_top'), S(scene + '_wide_top'), S(scene + '_bottom')
            a = screen(scale(n_top, nin, nin), scale(bot, nin, nin))
            b = screen(scale(w_top, w150, sharp), scale(bot, sharp, sharp))
            gap = np.full((a.shape[0], 12, 3), 255, np.uint8)
            Image.fromarray(np.concatenate([a, gap, b], 1)).save(
                os.path.join(args.images, f'screens_{scene}.png'), optimize=True)
        print(f'wrote images to {args.images}/')


if __name__ == '__main__':
    main()
