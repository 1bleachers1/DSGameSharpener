#!/usr/bin/env python3
"""Put the sharp DS-mode scaler kernels into a TwlBg.cxi made by TWPatch.

    python3 tools/patch_twlbg.py TwlBg.cxi --info
    python3 tools/patch_twlbg.py TwlBg.cxi -o TwlBg_sharp.cxi
    python3 tools/patch_twlbg.py TwlBg.cxi --kernel pure -o TwlBg_pure.cxi
    python3 tools/patch_twlbg.py TwlBg.cxi --kernel nintendo     # undo the table swap

Input: the /luma/sysmodules/TwlBg.cxi that TWPatch writes (normal or widescreen).
Nintendo's TwlBg code is copyrighted, so it never leaves your console: TWPatch
reads it from your NAND, and this script only edits the file TWPatch made.

What changes:
  * the 1.25x scaler table (both screens in normal mode, vertical axis in
    widescreen) -> the chosen kernel (default "sharp");
  * if the file has TWPatch's widescreen payload: its nearest-neighbour 1.5x
    horizontal matrix -> area coverage (--wide area, default), in place.
Everything else in the file stays byte-for-byte the same.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from sharpener import blz  # noqa: E402
from sharpener.kernels import (NINTENDO_DEFAULT_TABLE, kernel_from_json, load_kernel,  # noqa: E402
                               twpatch_tables)
from sharpener.twlbg import TwlBg, table_bytes  # noqa: E402


def known_tables() -> dict:
    t = {'TWPatch ' + k if k != 'Nintendo default' else k: v for k, v in twpatch_tables(True).items()}
    for key in ('sharp_125', 'pure_125'):
        try:
            k = load_kernel(key)
        except FileNotFoundError:
            continue
        t['DSGameSharpener ' + key.split('_')[0]] = [v & 0xFFFF for v in k.to_twpatch()]
    return t


def choose_kernel(arg: str):
    if arg in ('sharp', 'pure'):
        return load_kernel(arg + '_125')
    with open(arg) as f:
        return kernel_from_json(json.load(f))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cxi', help='TwlBg.cxi from TWPatch')
    ap.add_argument('-o', '--output', help='output file (default: <input>_sharp.cxi)')
    ap.add_argument('--kernel', default='sharp', help='sharp | pure | nintendo | path/to/kernel.json')
    ap.add_argument('--wide', default='area', choices=('area', 'nearest', 'keep'),
                    help='horizontal 1.5x kernel for the widescreen payload')
    ap.add_argument('--info', action='store_true', help='only report what the file contains')
    args = ap.parse_args()

    with open(args.cxi, 'rb') as f:
        tw = TwlBg(f.read())
    tables = tw.find_tables(known_tables())
    woff, wkind = tw.find_wide()
    print(f'{args.cxi}: TwlBg, .code {len(tw.code):#x} bytes '
          f'({"compressed " + hex(tw.code_len) if tw.compressed else "uncompressed"}, slot {tw.slot:#x})')
    for off, name in tables:
        print(f'  1.25x table at {off:#07x}: {name}')
    if not tables:
        print('  1.25x table: not recognised')
    print(f'  widescreen payload: {wkind}' + (f' (matrix code at {woff:#07x})' if woff >= 0 else ''))
    if args.info:
        return

    if not tables:
        sys.exit('No known scaler table found. Is this a TwlBg from TWPatch (or an unpatched TwlBg)?')
    offsets = sorted({off for off, _ in tables})
    if len(offsets) > 1:
        sys.exit(f'Found {len(offsets)} candidate tables; refusing to guess which one TwlBg uses.')
    if args.kernel == 'nintendo':
        tw.set_table_raw(offsets[0], NINTENDO_DEFAULT_TABLE)
        new_table = struct.pack('<30H', *NINTENDO_DEFAULT_TABLE)
        print('  -> table: Nintendo default (restored bit for bit)')
    else:
        k = choose_kernel(args.kernel)
        tw.set_table(offsets[0], k)
        new_table = table_bytes(k)
        print(f'  -> table: {k.name}')
    if woff >= 0 and args.wide != 'keep':
        tw.set_wide(woff, args.wide)
        print(f'  -> widescreen 1.5x horizontal: {args.wide}')

    out = tw.build()
    # Verify: re-open the result, check the code and in-place decompression
    check = TwlBg(out)
    assert bytes(check.code) == bytes(tw.code), 'round trip mismatch'
    if check.compressed:
        blob = out[check.code_off:check.code_off + check.code_len]
        assert blz.decompress_in_place(blob, len(check.code)) == bytes(tw.code), 'in-place mismatch'
    assert check.code[offsets[0]:offsets[0] + 60] == new_table

    path = args.output or os.path.splitext(args.cxi)[0] + '_sharp.cxi'
    with open(path, 'wb') as f:
        f.write(out)
    print(f'wrote {path} (.code {check.code_len:#x} bytes in a {check.slot:#x} slot, verified)')
    print('Copy it to the SD card as /luma/sysmodules/TwlBg.cxi'
          + (' or /_nds/TWiLightMenu/TwlBg/Widescreen.cxi' if woff >= 0 else '') + '.')


if __name__ == '__main__':
    main()
