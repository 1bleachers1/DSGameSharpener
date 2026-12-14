#!/usr/bin/env python3
"""List likely 3D-camera aspect-ratio constants in a DS ROM (static, read-only).

    python3 tools/find_camera_aspect.py game.nds
    python3 tools/find_camera_aspect.py game.nds --all       # also literals without a FOV pair

How widescreen codes for DS games work: NitroSDK games build the 3D projection
from a field-of-view (sine, cosine) and an aspect ratio, all in fx32 (1.0 =
0x1000). A 4:3 camera uses 0x1555. Compiled Thumb/ARM code loads these numbers
from literal pools, so the aspect usually sits a few words away from the FOV's
sine/cosine pair. Raising the aspect by 1.2 (= 16:10 / 4:3) makes the game render
a wider view into the same 256x192 frame; the 3DS widescreen TwlBg then shows that
frame 384 pixels wide, so the world keeps its proportions and you see more of it.

For each candidate the script checks what every other overlay loaded at the same
address contains, and prints a conditional Action Replay code (write only if the
expected value is there), the format TWiLight Menu++ widescreen cheats use.
Candidates are only candidates: test each in an emulator (or on hardware) before use.
Cameras built at run time from computed values, or kept on the heap, need a
debugger (see README: "How the Pokemon Black codes were found").
"""
from __future__ import annotations

import argparse
import math
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ndsrom import NDSRom  # noqa: E402

WIDEN = 1.2   # 16:10 / 4:3
ASPECT_4_3 = 0x1555


def trig_pair_near(words, i, radius=4):
    """(half-angle degrees, sin, cos) if a plausible FOV (sin, cos) pair sits within `radius` words.

    A camera's half field of view is between about 5 and 60 degrees; in fx32 its sine
    and cosine form a unit vector (sin^2 + cos^2 = 0x1000^2)."""
    lo, hi = max(0, i - radius), min(len(words), i + radius + 1)
    smin, smax = int(math.sin(math.radians(5)) * 0x1000), int(math.sin(math.radians(60)) * 0x1000)
    cand = [w for w in words[lo:hi] if 0 < w <= 0x1000]
    for s in cand:
        if not smin <= s <= smax:
            continue
        for c in cand:
            if c >= 0x800 and abs(s * s + c * c - 0x1000 * 0x1000) < 0x1000 * 0x1000 * 0.004:
                return math.degrees(math.atan2(s, c)), s, c
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('rom')
    ap.add_argument('--min', type=float, default=1.25, help='smallest aspect to report (default 1.25)')
    ap.add_argument('--max', type=float, default=1.45, help='largest aspect to report (default 1.45)')
    ap.add_argument('--all', action='store_true',
                    help='list every literal in the range (default: those next to a FOV pair, '
                         'plus every exact 4:3 value 0x1555)')
    args = ap.parse_args()

    rom = NDSRom(args.rom)
    print(f'{rom.title} {rom.game_code} rev{rom.rom_version} header CRC {rom.header_crc:04X} '
          f'-> TWiLight Menu++ widescreen file: {rom.game_code}-{rom.header_crc:04X}.bin')
    modules = [('arm9', rom.arm9_ram, rom.arm9_data())]
    cache = {}
    for o in rom.overlays:
        cache[o.ovl_id] = rom.overlay_data(o)
        modules.append((f'overlay {o.ovl_id}', o.ram_addr, cache[o.ovl_id]))
    lo, hi = int(args.min * 0x1000), int(args.max * 0x1000)

    found = 0
    for name, base, data in modules:
        n = len(data) // 4
        words = list(struct.unpack_from(f'<{n}I', data))
        for i, w in enumerate(words):
            if not lo <= w <= hi:
                continue
            fov = trig_pair_near(words, i)
            if fov is None and w != 0x1555 and not args.all:
                continue
            addr = base + 4 * i
            others = []
            for o in rom.overlays_covering(addr):
                if f'overlay {o.ovl_id}' == name:
                    continue
                v = struct.unpack_from('<H', cache[o.ovl_id], addr - o.ram_addr)[0]
                others.append((o.ovl_id, v))
            clash = [oid for oid, v in others if v == (w & 0xFFFF)]
            # exact 4:3 -> exact 16:10 (0x199A, as TWiLight Menu++'s codes use); else x1.2
            new = 0x199A if w == ASPECT_4_3 else round(w * WIDEN)
            found += 1
            fov_s = (f'FOV {2 * fov[0]:.1f} deg (sin {fov[1]:#x}, cos {fov[2]:#x})' if fov
                     else 'exact 4:3, FOV not in the literal pool')
            print(f'\n0x{addr:08X} {name}: aspect {w:#06x} = {w / 0x1000:.4f} ({fov_s})')
            if others:
                print('  also mapped there: ' + ', '.join(f'ovl {oid}={v:#06x}' for oid, v in others))
            if clash:
                print(f'  WARNING: overlays {clash} hold the same value here; the code cannot tell them apart')
            print(f'  {0x90000000 | (addr & 0x0FFFFFFF):08X} {w & 0xFFFF:08X}\n'
                  f'  {0x10000000 | (addr & 0x0FFFFFFF):08X} {new & 0xFFFF:08X}\n'
                  f'  D2000000 00000000')
    print(f'\n{found} candidate(s).')


if __name__ == '__main__':
    main()
