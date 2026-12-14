"""The Pokemon Black widescreen code file: its .bin, its structure, and the battle sprite fix.

The sprite fix is a Thumb routine written by an E (block write) code and called from the
game's sprite matrix setup. The last test runs it, with the hook, on an emulated ARM.
"""
import importlib.util
import os
import struct

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
TXT = os.path.join(ROOT, 'widescreen', 'IRBO-8485.txt')
BIN = os.path.join(ROOT, 'widescreen', 'IRBO-8485.bin')

HOOK_AT = 0x02015070       # ldr r0, [sp, #0x30] / cmp r0, #0 in the sprite matrix setup
ROUTINE_AT = 0x02005060    # unused SDK version string
MTX_TRANS, MTX_SCALE, POWCNT1 = 0x04000470, 0x0400046C, 0x04000304


def load_tool():
    spec = importlib.util.spec_from_file_location('make_widescreen_bin',
                                                  os.path.join(ROOT, 'tools', 'make_widescreen_bin.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def code_lines():
    with open(TXT) as f:
        words = load_tool().parse(f.read())
    return list(zip(words[::2], words[1::2]))


def blocks(lines):
    """Split into (kind, address, value or data) entries; E blocks carry their bytes."""
    out, i = [], 0
    while i < len(lines):
        a, b = lines[i]
        if a >> 28 == 0xE:
            n = (b + 7) // 8
            data = b''.join(struct.pack('<II', *lines[i + 1 + j]) for j in range(n))
            out.append(('E', a & 0x0FFFFFFF, data[:b]))
            i += 1 + n
        else:
            out.append((a >> 28, a & 0x0FFFFFFF, b))
            i += 1
    return out


def thumb_bl_target(at, word):
    hi, lo = word & 0xFFFF, word >> 16
    assert hi >> 11 == 0b11110 and lo >> 11 == 0b11111, 'not a Thumb BL'
    off = ((hi & 0x7FF) << 12) | ((lo & 0x7FF) << 1)
    off -= (off & 0x400000) << 1                       # sign-extend 23 bits
    return at + 4 + off


def test_bin_matches_txt():
    words = [w for line in code_lines() for w in line]
    with open(BIN, 'rb') as f:
        assert f.read() == struct.pack(f'<{len(words)}I', *words)


def test_every_condition_is_closed():
    open_if = False
    for kind, addr, val in blocks(code_lines()):
        if kind in (5, 9):
            assert not open_if, 'nested condition'
            open_if = True
        elif kind == 0xD:
            assert addr == 0x2000000 and val == 0      # D2000000 00000000
            open_if = False
    assert not open_if


def test_sprite_hook_calls_routine_only_over_original_code():
    entries = blocks(code_lines())
    routine = [e for e in entries if e[0] == 'E' and e[1] == ROUTINE_AT]
    assert len(routine) == 1 and len(routine[0][2]) == 40
    i = next(k for k, e in enumerate(entries) if e[:2] == (0, HOOK_AT))
    ldr_r0_sp_30, cmp_r0_0 = 0x9800 | 0x30 >> 2, 0x2800
    assert entries[i - 1] == (5, HOOK_AT, cmp_r0_0 << 16 | ldr_r0_sp_30)    # if still original
    assert thumb_bl_target(HOOK_AT, entries[i][2]) == ROUTINE_AT
    assert entries.index(routine[0]) < i                                    # routine written first


@pytest.mark.parametrize('flag30, powcnt, path, scale', [
    (1, 0x820F, '2d', [0xD55, 0x1000, 0x1000]),   # 2D view, 3D on the top screen: squeeze x by 1/1.2
    (1, 0x020F, '2d', []),                        # 3D on the bottom screen: the 3DS does not stretch it
    (0, 0x820F, '3d', []),                        # sprite in the 3D world: the wide camera narrows it
])
def test_sprite_fix_runs_in_the_hooked_code(flag30, powcnt, path, scale):
    unicorn = pytest.importorskip('unicorn')
    from unicorn import arm_const as R
    entries = blocks(code_lines())
    routine = next(e[2] for e in entries if e[0] == 'E' and e[1] == ROUTINE_AT)
    hook = next(e[2] for e in entries if e[:2] == (0, HOOK_AT))

    mu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
    mu.mem_map(0x02000000, 0x100000)
    mu.mem_map(0x04000000, 0x1000)
    mu.mem_write(ROUTINE_AT, routine)
    # The hooked game code: bl routine; bne 0x0201507C; add r0, sp, #0x148; (billboard call)
    bne_4, add_r0_sp_148 = 0xD100 | (0x0201507C - (HOOK_AT + 8)) >> 1, 0xA800 | 0x148 >> 2
    mu.mem_write(HOOK_AT, struct.pack('<IHH', hook, bne_4, add_r0_sp_148))
    sp = 0x02080000
    mu.mem_write(sp + 0x30, struct.pack('<I', flag30))
    mu.mem_write(POWCNT1, struct.pack('<H', powcnt))
    mu.reg_write(R.UC_ARM_REG_SP, sp)
    mu.reg_write(R.UC_ARM_REG_R0, MTX_TRANS)       # the game's r0 after sending the anchor
    saved = {r: 0x1111 * k for k, r in enumerate((R.UC_ARM_REG_R2, R.UC_ARM_REG_R3, R.UC_ARM_REG_R4, R.UC_ARM_REG_R5,
                                                  R.UC_ARM_REG_R6, R.UC_ARM_REG_R7, R.UC_ARM_REG_R12), 1)}
    for r, v in saved.items():
        mu.reg_write(r, v)

    writes, stopped = [], []
    mu.hook_add(unicorn.UC_HOOK_MEM_WRITE, lambda uc, acc, addr, size, val, ud: writes.append((addr, size, val)))

    def stop_at(uc, addr, size, ud):
        if addr in (0x02015078, 0x0201507C):       # billboard call / 2D path
            stopped.append(addr)
            uc.emu_stop()
    mu.hook_add(unicorn.UC_HOOK_CODE, stop_at)
    mu.emu_start(HOOK_AT | 1, 0x02015100, count=100)

    assert stopped == [0x0201507C if path == '2d' else 0x02015078]
    assert writes == [(MTX_SCALE, 4, v) for v in scale]
    assert all(mu.reg_read(r) == v for r, v in saved.items())
    assert mu.reg_read(R.UC_ARM_REG_SP) == sp
    if path == '3d':
        assert mu.reg_read(R.UC_ARM_REG_R0) == sp + 0x148       # billboard matrix pointer
