import numpy as np

from sharpener.kernels import (PATTERN_125, LENGTH_125, load_kernel, nintendo_default,
                               twpatch_tables)
from sharpener.lgyfb import Kernel, hardware_problems, scale
from sharpener.twlbg import table_bytes

# Nintendo's GBA-mode 1.5x table (AgbBg; "scale2" in TWPatch's krnlist_all.h)
NINTENDO_GBA_150 = [0x0000] * 12 + [0x0000, 0x2000, 0x4000, 0x0000, 0x2000, 0x4000,
                                    0x4000, 0x2000, 0x0000, 0x4000, 0x2000, 0x0000] + [0x0000] * 12


def test_designed_kernels_obey_hardware_rules():
    for key in ('sharp_125', 'pure_125', 'wide_150'):
        assert hardware_problems(load_kernel(key)) == [], key


def test_unity_gain_every_phase():
    for key in ('sharp_125', 'pure_125', 'wide_150'):
        k = load_kernel(key)
        assert (k.coeffs[:, :k.length].sum(0) == 0x4000).all(), key


def test_flat_colours_are_exact():
    for key in ('sharp_125', 'pure_125'):
        k = load_kernel(key)
        for level in (0, 1, 127, 128, 254, 255):
            img = np.full((24, 32, 3), level, np.uint8)
            assert (scale(img, k, k) == level).all(), (key, level)


def test_mirror_symmetric():
    for key in ('sharp_125', 'pure_125', 'wide_150'):
        k = load_kernel(key)
        c = k.coeffs[:, :k.length]
        assert np.array_equal(c, c[::-1, ::-1]), key


def test_widescreen_kernel_is_nintendos_gba_kernel():
    gba = Kernel.from_twpatch(NINTENDO_GBA_150, 6, 0b011011)
    assert np.array_equal(load_kernel('wide_150').coeffs, gba.coeffs)


def test_table_bytes_round_trip():
    k = load_kernel('sharp_125')
    raw = table_bytes(k)
    back = Kernel.from_twpatch(list(np.frombuffer(raw, '<u2')), LENGTH_125, PATTERN_125)
    assert np.array_equal(back.coeffs, k.coeffs)


def test_nintendo_default_table_matches_twpatch():
    t = Kernel.from_twpatch(twpatch_tables()['Nintendo default'], LENGTH_125, PATTERN_125)
    assert np.array_equal(t.coeffs, nintendo_default().coeffs)
