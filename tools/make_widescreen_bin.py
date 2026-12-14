#!/usr/bin/env python3
"""Convert an Action Replay text file (two hex words per line, # comments) to the
binary format TWiLight Menu++ reads from sd:/_nds/TWiLightMenu/extras/widescreen/.

    python3 tools/make_widescreen_bin.py widescreen/IRBO-8485.txt   # -> widescreen/IRBO-8485.bin

The .bin is every code word as a little-endian u32, in file order. Name it
GAMECODE-HEADERCRC.bin (e.g. IRBO-8485.bin: game code IRBO, header CRC16 0x8485);
tools/ndsrom.py prints both for a ROM.
"""
import argparse
import os
import re
import struct


def parse(text):
    words = []
    for n, line in enumerate(text.splitlines(), 1):
        line = line.split('#', 1)[0].strip()
        if not line:
            continue
        m = re.fullmatch(r'([0-9A-Fa-f]{8})\s+([0-9A-Fa-f]{8})', line)
        if not m:
            raise SystemExit(f'line {n}: expected two 8-digit hex words, got {line!r}')
        words += [int(m.group(1), 16), int(m.group(2), 16)]
    return words


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('txt', nargs='+', help='code text file(s); each writes <name>.bin next to it')
    args = ap.parse_args()
    for path in args.txt:
        with open(path) as f:
            words = parse(f.read())
        out = os.path.splitext(path)[0] + '.bin'
        with open(out, 'wb') as f:
            f.write(struct.pack(f'<{len(words)}I', *words))
        print(f'{out}: {len(words) // 2} code lines, {len(words) * 4} bytes')


if __name__ == '__main__':
    main()
