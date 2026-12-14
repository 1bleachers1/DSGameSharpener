"""End-to-end TwlBg patching on a synthetic TwlBg.cxi.

Nintendo's TwlBg cannot be shipped, so the test builds an NCCH with the same
structure: compressed .code holding a scaler table and a widescreen payload.
"""
import os
import random
import struct
import subprocess
import sys

import numpy as np
import pytest

from sharpener import blz
from sharpener.kernels import load_kernel, twpatch_tables
from sharpener.twlbg import WIDE_AREA_CODE, WIDE_NEAREST_CODE, TwlBg, table_bytes

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')

# A stand-in for TWPatch's widescreen payload (TWPatch is not redistributable):
# fixtures/wide_standin.s, assembled with armips. It programs the same scaler registers
# and contains the nearest-neighbour store loops that the patcher looks for.
WIDE_PAYLOAD = bytes.fromhex(
    '0f4908228a610f4aca610f490f4a4a600f48052303601b234360021c4032'
    '0021182302c2013bfcd140210902082302c2013bfcd10021102302c2013bfcd109e0'
    '0022d01e870100000010c11e7f01ef000013c11e')
WIDE_AT = 0x1E          # offset of the store loops in WIDE_PAYLOAD
TABLE_AT, PAYLOAD_AT = 0x6000, 0x9000


def _u16(tab):
    return struct.pack('<30H', *[v & 0xFFFF for v in tab])


def make_code(table, wide=True, size=0x10000):
    rnd = random.Random(3)
    # code-like filler: recurring instruction sequences (compresses like real code)
    snippets = [bytes(rnd.getrandbits(8) for _ in range(2 * rnd.randint(2, 12))) for _ in range(300)]
    code = bytearray()
    while len(code) < size:
        code += rnd.choice(snippets)
    code = code[:size]
    code[TABLE_AT:TABLE_AT + 60] = _u16(table)
    if wide:
        code[PAYLOAD_AT:PAYLOAD_AT + len(WIDE_PAYLOAD)] = WIDE_PAYLOAD
    return bytes(code)


def make_cxi(code):
    comp = blz.compress(code)
    slot = (len(comp) + 0x1FF) & ~0x1FF
    exefs, exefs_size = 0xA00, 0x200 + slot
    d = bytearray(exefs + exefs_size)
    d[0x100:0x104] = b'NCCH'
    struct.pack_into('<I', d, 0x104, len(d) // 0x200)
    struct.pack_into('<III', d, 0x1A0, exefs // 0x200, exefs_size // 0x200, 1)
    d[0x200:0x208] = b'TwlBg\0\0\0'
    d[0x20D] = 1                                    # .code is compressed
    d[exefs:exefs + 8] = b'.code\0\0\0'
    struct.pack_into('<II', d, exefs + 8, 0, len(comp))
    d[exefs + 0x200:exefs + 0x200 + len(comp)] = comp
    return bytes(d)


def known():
    t = dict(twpatch_tables(True))
    for key in ('sharp_125', 'pure_125'):
        t[key] = [v & 0xFFFF for v in load_kernel(key).to_twpatch()]
    return t


def test_patch_widescreen_twpatch_file():
    tables = twpatch_tables()
    code = make_code(tables['Linear sharpen 1'])
    tw = TwlBg(make_cxi(code))
    assert tw.find_tables(known()) == [(TABLE_AT, 'Linear sharpen 1')]
    woff, kind = tw.find_wide()
    assert kind == 'nearest' and woff == PAYLOAD_AT + WIDE_AT
    tw.set_table(TABLE_AT, load_kernel('sharp_125'))
    tw.set_wide(woff, 'area')
    out = TwlBg(tw.build())
    expect = bytearray(code)
    expect[TABLE_AT:TABLE_AT + 60] = table_bytes(load_kernel('sharp_125'))
    expect[woff:woff + 32] = WIDE_AREA_CODE
    assert bytes(out.code) == bytes(expect)
    blob = out.data[out.code_off:out.code_off + out.code_len]
    assert blz.decompress_in_place(bytes(blob), len(code)) == bytes(expect)
    assert out.code_len <= out.slot
    # re-running recognises its own work
    assert out.find_tables(known()) == [(TABLE_AT, 'sharp_125')]
    assert out.find_wide() == (woff, 'area')


def test_patch_normal_file_without_payload():
    code = make_code(twpatch_tables()['Nintendo default'], wide=False)
    tw = TwlBg(make_cxi(code))
    assert tw.find_wide() == (-1, 'absent')
    tw.set_table(TABLE_AT, load_kernel('pure_125'))
    out = TwlBg(tw.build())
    assert out.code[TABLE_AT:TABLE_AT + 60] == table_bytes(load_kernel('pure_125'))


def test_rejects_non_twlbg():
    d = bytearray(make_cxi(make_code(twpatch_tables()['Nintendo default'])))
    d[0x200:0x208] = b'AgbBg\0\0\0'
    with pytest.raises(ValueError):
        TwlBg(bytes(d))


def test_command_line(tmp_path):
    src = tmp_path / 'TwlBg.cxi'
    src.write_bytes(make_cxi(make_code(twpatch_tables()['Nintendo default'])))
    dst = tmp_path / 'out.cxi'
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'patch_twlbg.py'), str(src), '-o', str(dst)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    out = TwlBg(dst.read_bytes())
    assert out.code[TABLE_AT:TABLE_AT + 60] == table_bytes(load_kernel('sharp_125'))
    assert out.find_wide()[1] == 'area'


def test_payload_writes_area_matrix():
    """Run the patched payload on an emulated ARM11 and read back the scaler registers."""
    unicorn = pytest.importorskip('unicorn')
    payload = bytearray(WIDE_PAYLOAD)
    i = payload.find(WIDE_NEAREST_CODE)
    payload[i:i + 32] = WIDE_AREA_CODE
    mu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
    base = 0x00300000
    for addr in (base, 0x1EC11000, 0x1ED02000):
        mu.mem_map(addr, 0x1000)
    mu.mem_write(0x1EC11000, bytes([0xAB]) * 0x1000)
    mu.mem_write(base, bytes(payload))
    mu.emu_start(base | 1, base + len(payload))
    rd = lambda a: struct.unpack('<i', mu.mem_read(a, 4))[0]  # noqa: E731
    assert (rd(0x1ED02218), rd(0x1ED0221C)) == (8, 391)           # 384 px window, centred
    assert rd(0x1EC11004) == (383 | 239 << 16)                     # 384 x 240
    assert (rd(0x1EC11300), rd(0x1EC11304)) == (5, 0b011011)       # 6 phases, 4 inputs
    mtx = np.array([[rd(0x1EC11340 + (t * 8 + p) * 4) for p in range(6)] for t in range(6)])
    assert np.array_equal(mtx, load_kernel('wide_150').coeffs[:, :6])
    assert mu.mem_read(0x1EC11400, 0x100) == bytes([0xAB]) * 0x100
